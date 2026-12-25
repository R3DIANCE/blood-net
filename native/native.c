// The system calls behind net.native on Linux and macOS. Each function answers 0 or more, or a
// negative number with errno set.
#define _GNU_SOURCE
#define _DARWIN_C_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>

// The same layout as net.native.Address: IPv4 in the first 4 bytes of ip.
typedef struct {
    uint8_t ip[16];
    uint32_t family; // 4, 6, or 0 for something else
    uint32_t port;
    uint32_t scope;
} Address;

typedef struct {
    Address peer;
    uint32_t from;
    uint32_t to;
} Datagram;

enum { BATCH = 64 };

static void read_address(const struct sockaddr_storage *s, Address *out) {
    memset(out, 0, sizeof *out);
    if (s->ss_family == AF_INET) {
        const struct sockaddr_in *v4 = (const struct sockaddr_in *)s;
        memcpy(out->ip, &v4->sin_addr, 4);
        out->family = 4;
        out->port = ntohs(v4->sin_port);
    } else if (s->ss_family == AF_INET6) {
        const struct sockaddr_in6 *v6 = (const struct sockaddr_in6 *)s;
        memcpy(out->ip, &v6->sin6_addr, 16);
        out->family = 6;
        out->port = ntohs(v6->sin6_port);
        out->scope = v6->sin6_scope_id;
    }
}

int32_t blood_net_peer(int32_t fd, Address *out) {
    struct sockaddr_storage s;
    socklen_t len = sizeof s;
    memset(&s, 0, sizeof s);
    if (getpeername(fd, (struct sockaddr *)&s, &len) != 0) return -1;
    read_address(&s, out);
    return 0;
}

static int set(int fd, int level, int name, int value) { return setsockopt(fd, level, name, &value, sizeof value); }

// A multicast setting, for whichever family the socket has.
static int32_t set_multicast(int fd, int v4, int v6, int value) {
    struct sockaddr_storage s;
    socklen_t len = sizeof s;
    if (getsockname(fd, (struct sockaddr *)&s, &len) != 0) return -1;
    if (s.ss_family == AF_INET6) return set(fd, IPPROTO_IPV6, v6, value);
    unsigned char byte = (unsigned char)value;
    return setsockopt(fd, IPPROTO_IP, v4, &byte, sizeof byte);
}

int32_t blood_net_set(int32_t fd, int32_t what, int32_t a, int32_t b, int32_t c) {
    switch (what) {
    case 0:
#ifdef __APPLE__
        if (a && (set(fd, IPPROTO_TCP, TCP_KEEPALIVE, a) != 0 || set(fd, IPPROTO_TCP, TCP_KEEPINTVL, b) != 0 || set(fd, IPPROTO_TCP, TCP_KEEPCNT, c) != 0)) return -1;
#else
        if (a && (set(fd, IPPROTO_TCP, TCP_KEEPIDLE, a) != 0 || set(fd, IPPROTO_TCP, TCP_KEEPINTVL, b) != 0 || set(fd, IPPROTO_TCP, TCP_KEEPCNT, c) != 0)) return -1;
#endif
        return set(fd, SOL_SOCKET, SO_KEEPALIVE, a != 0);
    case 1: return set(fd, IPPROTO_TCP, TCP_NODELAY, a);
    case 2: return set(fd, SOL_SOCKET, SO_BROADCAST, a);
    case 3: return set(fd, SOL_SOCKET, SO_RCVBUF, a);
    case 4: return set(fd, SOL_SOCKET, SO_SNDBUF, a);
    case 5: return set_multicast(fd, IP_MULTICAST_TTL, IPV6_MULTICAST_HOPS, a);
    case 6: return set_multicast(fd, IP_MULTICAST_LOOP, IPV6_MULTICAST_LOOP, a);
    }
    errno = EINVAL;
    return -1;
}

// Receives up to `max` datagrams, each into its own `size` bytes of `buf`. Sets `to` to 0 and `from`
// to 1 for one that didn't fit.
int32_t blood_net_receive(int32_t fd, uint8_t *buf, size_t buf_len, Datagram *out, size_t out_len, uint32_t size) {
#ifdef __linux__
    struct mmsghdr msgs[BATCH];
    struct iovec iov[BATCH];
    struct sockaddr_storage from[BATCH];
    size_t count = out_len < BATCH ? out_len : BATCH;
    if (size == 0 || count > buf_len / size) {
        errno = EINVAL;
        return -1;
    }
    for (size_t i = 0; i < count; i++) {
        iov[i] = (struct iovec){.iov_base = buf + i * size, .iov_len = size};
        memset(&msgs[i], 0, sizeof msgs[i]);
        msgs[i].msg_hdr.msg_name = &from[i];
        msgs[i].msg_hdr.msg_namelen = sizeof from[i];
        msgs[i].msg_hdr.msg_iov = &iov[i];
        msgs[i].msg_hdr.msg_iovlen = 1;
        from[i].ss_family = AF_UNSPEC;
    }
    int n = recvmmsg(fd, msgs, (unsigned)count, MSG_DONTWAIT, NULL);
    for (int i = 0; i < n; i++) {
        read_address(&from[i], &out[i].peer);
        out[i].from = (uint32_t)i * size;
        out[i].to = out[i].from + msgs[i].msg_len;
        if (msgs[i].msg_hdr.msg_flags & MSG_TRUNC) {
            out[i].from = 1;
            out[i].to = 0;
        }
    }
    return n;
#else
    (void)fd, (void)buf, (void)buf_len, (void)out, (void)out_len, (void)size;
    errno = ENOTSUP;
    return -1;
#endif
}

// Sends datagrams from `buf`, up to 64 of them, and answers how many went out.
int32_t blood_net_send(int32_t fd, const uint8_t *buf, size_t buf_len, const Datagram *in, size_t in_len) {
#ifdef __linux__
    struct mmsghdr msgs[BATCH];
    struct iovec iov[BATCH];
    union {
        struct sockaddr_in v4;
        struct sockaddr_in6 v6;
    } to[BATCH];
    size_t count = in_len < BATCH ? in_len : BATCH;
    memset(msgs, 0, count * sizeof msgs[0]);
    memset(to, 0, count * sizeof to[0]);
    for (size_t i = 0; i < count; i++) {
        if (in[i].from > in[i].to || in[i].to > buf_len) {
            errno = EINVAL;
            return -1;
        }
        iov[i] = (struct iovec){.iov_base = (void *)(uintptr_t)(buf + in[i].from), .iov_len = in[i].to - in[i].from};
        msgs[i].msg_hdr.msg_iov = &iov[i];
        msgs[i].msg_hdr.msg_iovlen = 1;
        msgs[i].msg_hdr.msg_name = &to[i];
        if (in[i].peer.family == 6) {
            to[i].v6.sin6_family = AF_INET6;
            to[i].v6.sin6_port = htons((uint16_t)in[i].peer.port);
            memcpy(&to[i].v6.sin6_addr, in[i].peer.ip, 16);
            to[i].v6.sin6_scope_id = in[i].peer.scope;
            msgs[i].msg_hdr.msg_namelen = sizeof to[i].v6;
        } else {
            to[i].v4.sin_family = AF_INET;
            to[i].v4.sin_port = htons((uint16_t)in[i].peer.port);
            memcpy(&to[i].v4.sin_addr, in[i].peer.ip, 4);
            msgs[i].msg_hdr.msg_namelen = sizeof to[i].v4;
        }
    }
    return sendmmsg(fd, msgs, (unsigned)count, MSG_DONTWAIT | MSG_NOSIGNAL);
#else
    (void)fd, (void)buf, (void)buf_len, (void)in, (void)in_len;
    errno = ENOTSUP;
    return -1;
#endif
}
