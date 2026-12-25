"""Runs the echo benchmarks and prints Markdown tables; --json FILE keeps every single result.

Build first: `blood build bench.NAME.main -o BIN/NAME` for echo, plain, udp and udp_plain, and
`go build -o BIN ./...` in bench/go. Then: python bench/run.py BIN [--server-cpus 0-7] [--load-cpus 8-15]

Servers take turns within a repetition, so a slow minute of the computer hits all of them. The CPU
time of the server shows whether the load kept it busy: about 100 % is one thread that never waits.
"""
import argparse, json, os, platform, socket, statistics, subprocess, sys, time

WINDOWS = os.name == "nt"
sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("bin")
ap.add_argument("--server-cpus", default="")
ap.add_argument("--load-cpus", default="")
ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--secs", type=float, default=3)
ap.add_argument("--only", default="")
ap.add_argument("--json", default="")
args = ap.parse_args()
exe = ".exe" if WINDOWS else ""


def cpus(text):
    out = set()
    for part in filter(None, text.split(",")):
        a, _, b = part.partition("-")
        out |= set(range(int(a), int(b or a) + 1))
    return out


if WINDOWS:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    psapi = ctypes.WinDLL("psapi")

    class Memory(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile", "private")]


def spawn(cmd, where, **kw):
    if where and "env" not in kw:
        kw["env"] = dict(os.environ, GOMAXPROCS=str(len(where)))
    if not WINDOWS and where:
        cmd = ["taskset", "-c", ",".join(map(str, sorted(where)))] + cmd
    p = subprocess.Popen(cmd, **kw)
    if WINDOWS and where:
        assert k32.SetProcessAffinityMask(int(p._handle), sum(1 << c for c in where)), "affinity"
    return p


def cpu_seconds(p):
    if WINDOWS:
        t = [wintypes.FILETIME() for _ in range(4)]
        k32.GetProcessTimes(wintypes.HANDLE(int(p._handle)), *map(ctypes.byref, t))
        return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7
    f = open(f"/proc/{p.pid}/stat").read().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


def memory(p):
    """Memory that belongs to the process alone, in bytes."""
    if WINDOWS:
        m = Memory(cb=ctypes.sizeof(Memory))
        psapi.GetProcessMemoryInfo(wintypes.HANDLE(int(p._handle)), ctypes.byref(m), m.cb)
        return m.private
    for line in open(f"/proc/{p.pid}/smaps_rollup"):
        if line.startswith("Private_Dirty:"):
            return int(line.split()[1]) * 1024


def tool(name):
    return os.path.join(os.path.abspath(args.bin), name + exe)


def server(cmd, port, threads=None):
    env = dict(os.environ)
    if threads:
        env["GOMAXPROCS"] = str(threads)
    words = [w.format(port=port) for w in cmd[1:]]
    return spawn([tool(cmd[0])] + (words if str(port) in words else words + [str(port)]), cpus(args.server_cpus), env=env)


TCP = {
    "net, Poll": (["echo", "poll"], None),
    "net, io_uring": (["echo", "uring"], None),
    "net, Poll, all threads": (["echo", "poll", "{port}", str(len(cpus(args.server_cpus)) or 1)], None),
    "net, io_uring, all threads": (["echo", "uring", "{port}", str(len(cpus(args.server_cpus)) or 1)], None),
    "plain std loop": (["plain"], None),
    "Go, 1 thread": (["goecho", "tcp"], 1),
    "Go, all threads": (["goecho", "tcp"], len(cpus(args.server_cpus)) or None),
}
UDP = {
    "net sessions": (["udp"], None),
    "plain std loop": (["udp_plain"], None),
    "Go, 1 thread": (["goecho", "udp"], 1),
}
if not sys.platform.startswith("linux"):
    for name in [n for n in TCP if "uring" in n or n.startswith("net, Poll,")]:
        del TCP[name]
if len(cpus(args.server_cpus)) == 1:
    for name in [n for n in TCP if "all threads" in n]:
        del TCP[name]
CASES = [
    ("tcp", "1 connection, 64 bytes", ["-conns", "1"]),
    ("tcp", "64 connections, 64 bytes", ["-conns", "64"]),
    ("tcp", "64 connections, 16 messages of 64 bytes at a time", ["-conns", "64", "-depth", "16"]),
    ("tcp", "1000 connections, 64 bytes", ["-conns", "1000"]),
    ("tcp", "5000 connections, 64 bytes", ["-conns", "5000"]),
    ("tcp", "1 connection, 64 KiB", ["-conns", "1", "-size", "65536"]),
    ("tcp", "64 connections, 64 KiB", ["-conns", "64", "-size", "65536"]),
    ("udp", "1 socket, 64 bytes", ["-conns", "1"]),
    ("udp", "32 sockets, 16 datagrams of 64 bytes at a time", ["-conns", "32", "-depth", "16"]),
]

port = 21000
everything = []


def measure(kind, load, cmd, threads):
    global port
    port += 1
    s = server(cmd, port, threads)
    time.sleep(0.3)
    try:
        g = spawn([tool("load"), kind, "-port", str(port), "-secs", str(args.secs)] + load, cpus(args.load_cpus), stdout=subprocess.PIPE, text=True)
        time.sleep(0.8)
        c0, g0, t0 = cpu_seconds(s), cpu_seconds(g), time.perf_counter()
        time.sleep(max(args.secs - 0.5, 0.5))
        took = time.perf_counter() - t0
        c1, g1 = cpu_seconds(s), cpu_seconds(g)
        out, _ = g.communicate(timeout=60)
        r = json.loads(out)
        assert g.returncode == 0 and r["wrong"] == 0, r
        r["server_cpu"] = (c1 - c0) / took * 100
        r["load_cpu"] = (g1 - g0) / took * 100
        return r
    finally:
        s.kill()
        s.wait()


def spread(xs):
    m = statistics.median(xs)
    return m, (max(xs) - min(xs)) / m * 100 if m else 0


print(f"{platform.platform()}, {os.cpu_count()} threads, server on {args.server_cpus or 'any'}, load on {args.load_cpus or 'any'}, {args.reps} runs of {args.secs} s\n")
for kind, title, load in CASES:
    if args.only and args.only not in title:
        continue
    table = TCP if kind == "tcp" else UDP
    got = {name: [] for name in table}
    for _ in range(args.reps):
        for name, (cmd, threads) in table.items():
            r = measure(kind, load, cmd, threads)
            got[name].append(r)
            everything.append({"case": title, "server": name, **r})
    print(f"{kind.upper()}, {title}\n")
    print("| | per second | spread | median | 99 % | server CPU | load CPU |" + (" lost |" if kind == "udp" else ""))
    print("|---|---:|---:|---:|---:|---:|---:|" + ("---:|" if kind == "udp" else ""))
    for name, rs in got.items():
        rate, wide = spread([r["per_s"] for r in rs])
        mid = lambda key: statistics.median(r[key] for r in rs)
        row = f"| {name} | {rate:,.0f} | {wide:.0f} % | {mid('p50_us'):,.0f} µs | {mid('p99_us'):,.0f} µs | {mid('server_cpu'):.0f} % | {mid('load_cpu'):.0f} % |"
        if kind == "udp":
            row += f" {sum(r['lost'] for r in rs) / max(1, sum(r['per_s'] * args.secs for r in rs)) * 100:.2f} % |"
        print(row)
    print(flush=True)

if not args.only or args.only == "idle":
    n = 10_000
    print(f"Memory of the server for each of {n:,} idle connections, and what it has before them\n\n| | bytes each | before, KiB |\n|---|---:|---:|")
    for name, (cmd, threads) in TCP.items():
        port += 1
        s = server(cmd, port, threads)
        time.sleep(0.3)
        # One connection first, so what the server needs only once is there.
        one = spawn([tool("load"), "tcp", "-port", str(port), "-secs", "0.2"], set(), stdout=subprocess.DEVNULL)
        one.wait()
        before = memory(s)
        g = spawn([tool("load"), "idle", "-port", str(port), "-conns", str(n)], set(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert g.stdout.readline().strip() == "open"
        time.sleep(1)
        each = (memory(s) - before) / n
        print(f"| {name} | {each:,.0f} | {before / 1024:,.0f} |", flush=True)
        everything.append({"case": "idle", "server": name, "bytes": each})
        g.stdin.close()
        g.wait()
        s.kill()
        s.wait()
if args.json:
    json.dump(everything, open(args.json, "w"), indent=1)
