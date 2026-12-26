# Benchmarks

Echo servers that send every byte back, with the same load against each of them. In short:

- **io_uring is the fastest here for small messages**: about 20 % over epoll with 64 or 1000 busy
  connections. With 64 KiB messages it is 10 to 15 % slower, most likely because the data comes in
  pieces of 16 KiB there. That is why `Backend.Auto` takes io_uring where it can, and why you can choose.
- **On epoll the package is 1 to 7 % slower than a bare loop** on `std.sys.Net` and `std.sys.Poll` for
  small messages, and 10 % for 64 KiB ones. That is the price of messages, limits, timeouts and
  counters, and for large messages of one more copy into the queue.
- **Go's `net` with one thread is slower on Linux** except for 64 KiB messages, where it is level with
  epoll and faster than io_uring. On Windows one Go thread is ahead with 1000 connections
  and more and with 64 KiB messages, and behind with 64 connections and small messages. Its goroutines
  use all processors without any effort, which this package can only do on Linux.

## How it is measured

- The load generator is written in Go ([bench/go/load](bench/go/load)). Each connection sends its
  messages and waits until all are back. For TCP it compares every byte, for UDP the size of each
  datagram and how many are missing. No run had a wrong byte or a lost datagram.
- Server and load have processors of their own. The servers take turns within each repetition, so a slow
  minute hits all of them. "per second" is the median of the runs, "spread" the distance from the
  slowest to the fastest run.
- "server CPU" shows what the numbers mean: 100 % is one thread that never waits, so the server is the
  limit. In the cases with one connection nobody is busy; they measure the time for one round trip.
- "load CPU" shows whether the load has room left; here 200 % is all it can get. Where it comes close to
  that, the load is a limit too, and the difference between two servers may be larger than it looks.
- The bare loop ([bench/plain.blood](bench/plain.blood)) has no limits, timeouts or messages. For UDP the
  package runs with sessions and `net.native`, the bare loop with one system call for each datagram.
- Go's server ([bench/go/goecho](bench/go/goecho/main.go)) has one goroutine for each connection. "1
  thread" is `GOMAXPROCS=1`.

Run it yourself with [bench/run.py](bench/run.py); the workflow [bench](.github/workflows/bench.yml) does
that on GitHub.

## Linux

One of GitHub's computers: AMD EPYC 9V74, two cores with two threads each, Ubuntu 24.04, kernel 7.0, Go
1.27. The server has one thread of the first core, the load both threads of the second. Five runs of 3
seconds.

**TCP, 1 connection, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 36,580 | 0 % | 27 µs | 40 µs | 48 % | 68 % |
| net, io_uring | 36,935 | 3 % | 27 µs | 40 µs | 48 % | 69 % |
| plain std loop | 37,504 | 0 % | 26 µs | 40 µs | 44 % | 71 % |
| Go, 1 thread | 33,016 | 2 % | 30 µs | 45 µs | 59 % | 69 % |

**TCP, 64 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 150,676 | 1 % | 410 µs | 926 µs | 100 % | 146 % |
| net, io_uring | 181,822 | 2 % | 328 µs | 844 µs | 100 % | 176 % |
| plain std loop | 159,438 | 1 % | 369 µs | 975 µs | 99 % | 152 % |
| Go, 1 thread | 128,864 | 0 % | 487 µs | 983 µs | 100 % | 149 % |

**TCP, 64 connections, 16 messages of 64 bytes at a time**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 2,363,192 | 1 % | 414 µs | 950 µs | 100 % | 143 % |
| net, io_uring | 2,812,979 | 1 % | 340 µs | 877 µs | 100 % | 173 % |
| plain std loop | 2,502,353 | 0 % | 377 µs | 991 µs | 99 % | 153 % |
| Go, 1 thread | 2,040,134 | 1 % | 496 µs | 999 µs | 100 % | 140 % |

**TCP, 1000 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 146,367 | 0 % | 6,816 µs | 7,668 µs | 100 % | 147 % |
| net, io_uring | 178,193 | 0 % | 5,571 µs | 6,881 µs | 100 % | 179 % |
| plain std loop | 156,582 | 0 % | 6,357 µs | 7,537 µs | 100 % | 158 % |
| Go, 1 thread | 121,926 | 1 % | 8,192 µs | 9,306 µs | 100 % | 148 % |

**TCP, 5000 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 120,907 | 0 % | 40,894 µs | 45,613 µs | 100 % | 175 % |
| net, io_uring | 137,356 | 3 % | 36,176 µs | 38,797 µs | 100 % | 167 % |
| plain std loop | 122,123 | 0 % | 40,370 µs | 44,040 µs | 100 % | 170 % |
| Go, 1 thread | 100,468 | 1 % | 49,283 µs | 52,429 µs | 100 % | 164 % |

**TCP, 1 connection, 64 KiB**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 16,273 | 2 % | 60 µs | 78 µs | 53 % | 74 % |
| net, io_uring | 14,620 | 1 % | 68 µs | 87 µs | 59 % | 78 % |
| plain std loop | 16,722 | 1 % | 58 µs | 76 µs | 50 % | 78 % |
| Go, 1 thread | 16,332 | 0 % | 60 µs | 80 µs | 62 % | 76 % |

**TCP, 64 connections, 64 KiB**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 42,993 | 1 % | 1,458 µs | 2,916 µs | 100 % | 148 % |
| net, io_uring | 36,586 | 1 % | 1,737 µs | 2,163 µs | 100 % | 135 % |
| plain std loop | 47,712 | 0 % | 1,311 µs | 2,621 µs | 100 % | 166 % |
| Go, 1 thread | 43,244 | 0 % | 1,458 µs | 2,916 µs | 100 % | 156 % |

**UDP, 1 socket, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU | lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| net sessions | 38,180 | 0 % | 26 µs | 38 µs | 52 % | 70 % | 0.00 % |
| plain std loop | 41,365 | 0 % | 23 µs | 36 µs | 40 % | 78 % | 0.00 % |
| Go, 1 thread | 36,749 | 0 % | 26 µs | 41 µs | 62 % | 67 % | 0.00 % |

**UDP, 32 sockets, 16 datagrams of 64 bytes at a time**

| | per second | spread | median | 99 % | server CPU | load CPU | lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| net sessions | 227,252 | 0 % | 2,228 µs | 2,982 µs | 100 % | 172 % | 0.00 % |
| plain std loop | 197,452 | 0 % | 2,556 µs | 2,884 µs | 100 % | 171 % | 0.00 % |
| Go, 1 thread | 165,593 | 1 % | 2,982 µs | 3,637 µs | 100 % | 111 % | 0.00 % |

**Memory of the server for each of 10,000 idle connections, and what it has before them**

| | bytes each | before, KiB |
|---|---:|---:|
| net, epoll | 86 | 144 |
| net, io_uring | 86 | 704 |
| plain std loop | 41 | 128 |
| Go, 1 thread | 3,711 | 764 |

Only memory of the process itself; what the system keeps for a socket or an io_uring isn't in it.

### Several threads

Here the server has both threads of its core, and there are three runs. "all threads" is two loops on one
port. The load is busy up to 199 % then, so these rows show at least how fast the servers are, not how
fast they could be; and two threads of one core are not two cores.

**TCP, 64 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, epoll | 150,636 | 1 % | 410 µs | 926 µs | 100 % | 143 % |
| net, io_uring | 181,852 | 1 % | 328 µs | 844 µs | 100 % | 176 % |
| net, epoll, all threads | 202,046 | 1 % | 279 µs | 811 µs | 195 % | 199 % |
| net, io_uring, all threads | 203,250 | 0 % | 274 µs | 811 µs | 194 % | 199 % |
| plain std loop | 160,105 | 1 % | 373 µs | 958 µs | 99 % | 154 % |
| Go, 1 thread | 128,730 | 0 % | 492 µs | 983 µs | 100 % | 152 % |
| Go, all threads | 182,507 | 5 % | 307 µs | 1,065 µs | 172 % | 180 % |

## Windows

Windows 11, Intel i7-14700KF, server on threads 0 to 7 and load on threads 8 to 15 (four fast cores
each), 5 runs of 2.0 seconds. This is a desktop computer in use: the spread is much larger than on
Linux, and differences below it mean nothing.

WSAPoll looks at every socket for each wait and names 64 ready ones at most. The bare loop pays for that
with many connections. The package reads all of its sockets once 64 are ready, which costs less than
another wait.

**TCP, 1 connection, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 44,457 | 24 % | 20 µs | 48 µs | 57 % | 66 % |
| plain std loop | 43,680 | 19 % | 21 µs | 51 µs | 64 % | 57 % |
| Go, 1 thread | 47,400 | 20 % | 18 µs | 46 µs | 62 % | 62 % |
| Go, all threads | 46,685 | 24 % | 18 µs | 46 µs | 63 % | 64 % |

**TCP, 64 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 127,087 | 34 % | 479 µs | 860 µs | 98 % | 176 % |
| plain std loop | 97,892 | 14 % | 614 µs | 1,032 µs | 100 % | 111 % |
| Go, 1 thread | 107,217 | 32 % | 565 µs | 1,442 µs | 99 % | 168 % |
| Go, all threads | 402,072 | 83 % | 147 µs | 385 µs | 648 % | 677 % |

**TCP, 64 connections, 16 messages of 64 bytes at a time**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 1,982,194 | 12 % | 496 µs | 868 µs | 100 % | 165 % |
| plain std loop | 1,595,320 | 8 % | 606 µs | 983 µs | 100 % | 108 % |
| Go, 1 thread | 1,865,948 | 4 % | 541 µs | 1,163 µs | 100 % | 149 % |
| Go, all threads | 7,017,729 | 7 % | 141 µs | 274 µs | 736 % | 754 % |

**TCP, 1000 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 85,007 | 32 % | 10,879 µs | 18,874 µs | 98 % | 121 % |
| plain std loop | 41,587 | 29 % | 23,593 µs | 34,603 µs | 98 % | 55 % |
| Go, 1 thread | 94,121 | 17 % | 10,224 µs | 13,631 µs | 99 % | 116 % |
| Go, all threads | 416,766 | 30 % | 2,359 µs | 2,949 µs | 748 % | 765 % |

**TCP, 5000 connections, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 49,787 | 63 % | 73,400 µs | 182,452 µs | 93 % | 89 % |
| plain std loop | 3,040 | 32 % | 1,426,063 µs | 1,677,722 µs | 95 % | 6 % |
| Go, 1 thread | 76,726 | 36 % | 62,915 µs | 78,643 µs | 100 % | 106 % |
| Go, all threads | 351,372 | 24 % | 13,107 µs | 30,933 µs | 710 % | 731 % |

**TCP, 1 connection, 64 KiB**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 10,228 | 22 % | 86 µs | 213 µs | 64 % | 57 % |
| plain std loop | 8,725 | 46 % | 94 µs | 244 µs | 65 % | 57 % |
| Go, 1 thread | 9,983 | 34 % | 81 µs | 244 µs | 57 % | 62 % |
| Go, all threads | 9,827 | 31 % | 80 µs | 219 µs | 58 % | 59 % |

**TCP, 64 connections, 64 KiB**

| | per second | spread | median | 99 % | server CPU | load CPU |
|---|---:|---:|---:|---:|---:|---:|
| net, WSAPoll | 13,829 | 28 % | 4,522 µs | 8,651 µs | 98 % | 93 % |
| plain std loop | 13,225 | 54 % | 4,719 µs | 6,423 µs | 98 % | 94 % |
| Go, 1 thread | 17,427 | 37 % | 3,539 µs | 8,651 µs | 99 % | 122 % |
| Go, all threads | 83,687 | 34 % | 729 µs | 1,688 µs | 720 % | 725 % |

**UDP, 1 socket, 64 bytes**

| | per second | spread | median | 99 % | server CPU | load CPU | lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| net sessions | 41,172 | 28 % | 22 µs | 52 µs | 49 % | 58 % | 0.00 % |
| plain std loop | 47,311 | 19 % | 18 µs | 46 µs | 45 % | 69 % | 0.00 % |
| Go, 1 thread | 40,516 | 29 % | 22 µs | 51 µs | 52 % | 61 % | 0.00 % |

**UDP, 32 sockets, 16 datagrams of 64 bytes at a time**

| | per second | spread | median | 99 % | server CPU | load CPU | lost |
|---|---:|---:|---:|---:|---:|---:|---:|
| net sessions | 179,598 | 24 % | 2,654 µs | 3,932 µs | 96 % | 143 % | 0.00 % |
| plain std loop | 160,065 | 36 % | 2,785 µs | 6,488 µs | 97 % | 144 % | 0.00 % |
| Go, 1 thread | 138,652 | 43 % | 3,146 µs | 13,107 µs | 95 % | 108 % | 0.00 % |

**Memory of the server for each of 10,000 idle connections, and what it has before them**

| | bytes each | before, KiB |
|---|---:|---:|
| net, WSAPoll | 698 | 3,812 |
| plain std loop | 667 | 2,988 |
| Go, 1 thread | 14,783 | 12,204 |
| Go, all threads | 15,007 | 12,760 |

The bare loop needs almost as much memory for an idle connection, so most of it is the standard library's.

## Timers

Each connection has a deadline that moves back with every message. The standard library has a timer heap
(`std.sys.TimerHeap`); the package has a timer wheel of its own, which leaves an earlier deadline in place
and looks again when it comes. [bench/timers.blood](bench/timers.blood) moves one of 10,000 deadlines
for each of 5 million messages:

| | EPYC 9V74 | i7-14700KF |
|---|---:|---:|
| timer wheel | 2.6 ns | 1.7 ns |
| `std.sys.TimerHeap` | 19 ns | 12 to 13 ns |

For the same reason of speed or size there are two more parts that Blood has in another form:

- **Places of connections** are not a `std.slot_map`. It moves its values when one is removed, but epoll,
  io_uring and the wheel refer to a connection by a number that has to stay the same.
- **Buffers** come from a small pool of the package, because it empties them, limits what is kept, and
  gives back what nobody used for some seconds. Blood's `pool` hands out things by time and count.
