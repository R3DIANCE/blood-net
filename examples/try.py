"""Builds every example, runs it, and checks what it does: python examples/try.py [BLOOD]"""
import os, socket, subprocess, sys, tempfile, time

blood = sys.argv[1] if len(sys.argv) > 1 else "blood"
out = tempfile.mkdtemp()
exe = ".exe" if os.name == "nt" else ""


def start(name):
    return subprocess.Popen([os.path.join(out, name + exe)], stdout=subprocess.PIPE, text=True)


def dial(port, kind=socket.SOCK_STREAM):
    for _ in range(50):
        s = socket.socket(socket.AF_INET, kind)
        s.settimeout(3)
        try:
            s.connect(("127.0.0.1", port))
            return s
        except OSError:
            s.close()
            time.sleep(0.1)
    raise SystemExit(f"nobody listens on {port}")


def read(s, n):
    got = b""
    while len(got) < n:
        part = s.recv(n - len(got))
        assert part, "closed early"
        got += part
    return got


names = ["echo", "client", "files", "udp", "reconnect", "pooled", "workers"]
for name in names:
    done = subprocess.run([blood, "build", f"examples.{name}.main", "-o", os.path.join(out, name + exe)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr

running = []
try:
    # Begins before its server is there. Windows itself tries for two seconds before it says no.
    again = start("reconnect")
    time.sleep(3)
    echo = start("echo")
    running += [again, echo]
    said = again.communicate(timeout=30)[0]
    assert said.startswith("hello again after ") and " 0 failures" not in said, said
    assert start("client").communicate(timeout=10)[0] == "hello\n"
    assert start("pooled").communicate(timeout=10)[0].startswith("100 answers over 1 connection")
    s = dial(7000)
    s.sendall(b"one\r\ntwo\nstop\n")
    assert read(s, 13) == b"one\ntwo\nstop\n" and s.recv(1) == b""
    s.close()
    assert echo.wait(5) == 0

    files = start("files")
    running.append(files)
    a, b = dial(7001), dial(7001)
    for c in (a, b):
        c.sendall(b"HELLO\n")
        assert read(c, 8) == b"WELCOME\n"
    a.sendall(b"\x00\x00\x00\x03a\nb")
    assert read(b, 7) == b"\x00\x00\x00\x03a\nb"
    c = dial(7001)
    c.sendall(b"WHO?\n")
    assert c.recv(1) == b""

    udp = start("udp")
    running.append(udp)
    time.sleep(0.5)
    u, v = dial(7002, socket.SOCK_DGRAM), dial(7002, socket.SOCK_DGRAM)
    for want in (b"1", b"2"):
        u.send(b"x")
        assert u.recv(10) == want
    v.send(b"stop")
    assert v.recv(10) == b"1" and udp.wait(5) == 0

    if sys.platform.startswith("linux"):
        running.append(start("workers"))
        seen = set()
        for _ in range(100):
            w = dial(7003)
            w.sendall(b"who\n")
            seen.add(w.recv(10))
            w.close()
        assert len(seen) > 1, seen
finally:
    for p in running:
        if p.poll() is None:
            p.kill()
print("all examples work")
