# net.native

A layer for the package [net](../net/README.md) with C calls for what Blood's standard library can't do.
Add `net` first, then this one, and give your program its `System` instead of `net.System`:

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
