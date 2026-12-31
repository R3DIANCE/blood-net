# blood-net

[![BloodPkg](https://bloodpkg.org/badge/r3diance/blood-net.svg)](https://bloodpkg.org/pkg/r3diance/blood-net/)

TCP and UDP for [Blood](https://blood-lang.org/): an event loop for servers and clients, message
framing, limits against slow and greedy peers, a client that waits, and UDP sessions. It is meant as
the layer below protocols; there is no HTTP and no TLS in it.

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

## The loop

Your function gets every event. `c` stands for the connection it is about, and through `c` you reach
all the others by their `Id`.

| event | |
|---|---|
| `Open` | accepted, or made with `connect` |
| `Message` | one whole message, without its frame; a view, not a copy |
| `Drained` | after `send` answered `Full`: go on |
| `Ended` | the peer stopped sending but still reads; only with `half_open` |
| `Closed(reason)` | the last event of each connection, exactly once |
| `Wake` | another thread called `Remote.wake` |

- **Sending never waits.** `send` frames the message and queues it. All that one round of your
  function queues for a peer leaves in one write. It answers `Queued`, `Full` or `Refused`.
- **A slow reader slows itself down.** Over `high_water` its connection isn't read either, until what
  waits falls to `low_water`.
- **An id outlives its connection safely.** It holds a generation, so it never reaches the next
  connection in the same place, and neither does an event that the system reports late.
- **Stopping is orderly.** `c.stop()`, or `Remote.stop` from another thread, takes no new connections,
  finishes the messages under way, and cuts off what is left after `stop_ms`.
- **Framing can change** in the middle: a greeting in lines, then messages with a length. See
  [examples/files.blood](examples/files.blood).

A protocol of your own sits on top in the same way: `Framing.Raw` gives you the bytes as they come,
and `c.keep(n)` leaves the unfinished end for the next time. `Loop.turn` runs the loop one round at a
time, inside a loop of your own.

On Linux several loops can share a port, one for each processor: `reuse_port`, shown in
[examples/workers.blood](examples/workers.blood). Windows has no such option, and macOS doesn't
spread the connections evenly.

### Backends

`Config.backend` is `.Auto`, `.Poll` or `.Uring`, and `Loop.backend()` says which one it became. `Auto`
takes io_uring where Linux allows it. Docker's default settings and some hardened systems block it;
then `Auto` takes epoll, and `.Uring` fails with `Unsupported`.

While a loop on io_uring makes outgoing connections, it wakes up every 2 ms to look at them.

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

## Clients

`Stream` is for code that waits. `dial` looks a name up and tries the addresses in turn, IPv6 and
IPv4 alternating, a quarter of a second apart, and keeps the first that answers. `connect_ms` covers
the connecting; the system's name lookup has a time limit of its own.

Inside a loop, `c.connect(address, tag)` makes outgoing connections and `c.connect_in` makes them
after a pause.

Two things that clients often need are left to Blood's own packages, so that you only carry them if
you use them:

- **Reconnecting** with growing, random pauses: `schedule`, in
  [examples/reconnect.blood](examples/reconnect.blood).
- **A connection pool** with an upper limit and expiry: `pool`, in
  [examples/pooled.blood](examples/pooled.blood). `Stream.is_fresh` says whether an idle connection
  can still be used.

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

A session is bookkeeping, not a promise: datagrams still get lost, doubled and reordered. For ordered
and reliable streams over UDP there is Blood's `quic`.

`Udp` is the plain socket, with `send_to`, `receive` and IPv4 multicast (`join`).

## net.native

A second package in this repository. Give your program its `System` instead of `net.System`:

```sh
blood pkg add github:R3DIANCE/blood-net@v0.1.1 --path native --name net.native --allow-ffi --caps Clock,Net,Random
```

```blood
namespace app

fn main() fails { net.Error } {
    provide { net.native.System } {
        let l = net.Loop.open(net.Config { framing: .Lines, per_address: 20 })?
        defer { l.close() }
        let _ = l.listen(std.sys.SocketAddr.localhost(7000))?
        l.run { c, event, line =>
            if event is .Message {
                let _ = c.send(line) ?? .Refused
                if line == b"stop" { c.stop() }
            }
        }?
    }
}
```

It adds the addresses of TCP peers (`c.peer()`, and with them the limits for each address), keepalive,
broadcast, buffer sizes and multicast settings, and on Linux 64 datagrams in one system call. On Linux
and macOS that is a small C file, so you need a C compiler and `ffi: Ffi {}` in your manifest. On
Windows it sees only IPv4 peers, without their port.

## Memory

| | bytes |
|---|---|
| idle connection, in this package | 68: a place of 56 and a timer of 12, no buffer |
| the same, measured in the whole server on Linux | 86 |
| UDP session | 56, a timer of 12, and its entry in a hash table |

A connection borrows a buffer only while a message is incomplete or waits to be sent. Buffers are
emptied before the next connection gets them, and those that nobody needs are given back. Once a loop
is warm, messages of any size cause no allocation; a test checks that.

## Speed

Echo on one of GitHub's Linux computers, server and load on two cores of their own. Messages per
second with one server thread, median of five runs:

| | io_uring | epoll | plain loop on `std` | Go `net` |
|---|---:|---:|---:|---:|
| 64 connections, 64 bytes | 181,822 | 150,676 | 159,438 | 128,864 |
| 1000 connections, 64 bytes | 178,193 | 146,367 | 156,582 | 121,926 |
| 64 connections, 64 KiB | 36,586 | 42,993 | 47,712 | 43,244 |

The plain loop has no limits, no timeouts and no messages: the difference to it is their price. All
results, those on Windows, how it was measured and where others win are in
[BENCHMARKS.md](BENCHMARKS.md).

## Systems

| | |
|---|---|
| Linux x86-64 | tested on epoll and io_uring |
| Windows | tested. WSAPoll looks at every socket for each wait, so its cost grows with idle connections |
| macOS | should work through kqueue, but nobody has tried it |

The tests run on real loopback sockets and on Blood's simulated network, which cuts, delays, loses and
breaks connections at random.

## Not in it

- **TLS.** Blood's `tls` calls itself an unaudited pre-alpha. Put a proxy in front for now.
- IPv6 multicast groups, Unix sockets, and a loop that several threads work on together.

## Licence

MIT
