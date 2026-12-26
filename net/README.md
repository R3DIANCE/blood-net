# net

TCP and UDP for Blood: an event loop for servers and clients, message framing, limits against slow and
greedy peers, a client that waits, and UDP sessions.

```sh
blood pkg add github:R3DIANCE/blood-net@v0.1.1 --path net --caps Clock,Net,Random
```

A TCP server that sends every line back:

```blood
namespace app

fn main() needs { net.System } fails { net.Error } {
    let l = net.Loop.open(net.Config { framing: .Lines, max_message: 4096 })?
    defer { l.close() }
    let _ = l.listen(std.sys.SocketAddr.localhost(7000))?
    l.run { c, event, line =>
        if event is .Message {
            let _ = c.send(line) ?? .Refused
            if line == b"stop" { c.stop() }
        }
    }?
}
```

A client for it:

```blood
namespace app

fn main() needs { net.System, std.sys.Stdio } fails { net.Error } {
    let s = net.Stream.dial("127.0.0.1", 7000, net.StreamConfig { framing: .Lines, read_ms: 2000 })?
    defer { s.close() }
    s.send("hello")?
    if s.next()? is .Some(line) { std.sys.Stdio.eprintln(std.text.from_utf8_lossy(line)) }
}
```

Your project's own manifest needs `caps: [.Clock, .Net, .Random]` too, and `.Stdio` for the client.

## What it adds

Blood's `std.sys.Net`, `std.sys.Poll` and `std.sys.Uring` open sockets, move bytes and tell what is
ready. This package is built on them and adds what lies between that and a protocol:

| | |
|---|---|
| `Loop` | one thread, any number of listeners and connections, on epoll, kqueue, WSAPoll or io_uring |
| `Framing` | bytes, lines, a delimiter, a fixed size, or a length in front (1, 2 or 4 bytes, or a varint) |
| `Config` | time limits, size limits, rates, limits for each address, high and low water marks |
| `Stream` | a TCP client that waits, with one time limit for each call; it races IPv6 and IPv4 addresses |
| `Udp` | datagrams in batches; one that is too long is dropped and counted, never cut |
| `UdpServer` | a session for each peer, with the same events and ids as TCP |
| `net.native` | an optional second package with C calls for what the standard library can't do |

## Limits

They are on from the start, for a server that strangers can reach:

| | |
|---|---|
| connections | 10,000; more wait in the system's queue |
| one message | 1 MiB; a length that is announced is checked before anything is stored |
| a message must be whole | 15 seconds after its first byte, however steadily it trickles |
| a silent connection | closed after 60 seconds |
| a peer that takes nothing | closed after 30 seconds |
| waiting for one peer, for all | 4 MiB, 256 MiB |
| from one IPv4 address or IPv6 /64 network | 1024 connections, only with `net.native` |

Off unless you set them: `messages_per_s`, `bytes_per_s` and `connects_per_address`. A peer over its
rate is read more slowly, and loses nothing.

`l.stats()` counts connections, messages, bytes, what was cut off by a limit, and what is held in
memory now.

## UDP

```blood
namespace app

fn main() needs { net.System } fails { net.Error } {
    let s = net.UdpServer.bind(std.sys.SocketAddr.localhost(7002), net.PeersConfig { idle_ms: 10_000 })?
    defer { s.close() }
    s.run { p, event, data =>
        if event is .Message {
            p.set_tag(p.tag() + 1)
            let _ = p.send(std.text.show(p.tag()))
            if data == b"stop" { p.stop() }
        }
    }?
}
```

Anybody can send a datagram in somebody else's name. So until you call `p.confirm()`, for example
after the peer has repeated a random number that you sent it, a session gets at most three times the
bytes that came from its address, and unconfirmed sessions fill only half of the table.

The [full readme](../README.md) has the events of the loop, backends, clients, memory and limits of
each system. [BENCHMARKS.md](../BENCHMARKS.md) compares epoll, io_uring, a bare loop and Go.
