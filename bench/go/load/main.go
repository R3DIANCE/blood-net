// The load: load tcp|udp|idle -port P -conns N -size B -depth D -secs S. Every connection sends D
// messages, waits for all of them to come back, compares them, and begins again. Prints one line of
// JSON. For idle it opens N connections, says so, and holds them until its input ends.
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"math/bits"
	"net"
	"os"
	"sync"
	"sync/atomic"
	"time"
)

// Latencies in buckets that are at most 1.6 % wide.
type hist [64 * 64]uint64

func slot(ns uint64) int {
	if ns < 64 {
		return int(ns)
	}
	e := bits.Len64(ns) - 7
	return e*64 + int(ns>>uint(e))
}

func value(i int) float64 {
	if i < 64 {
		return float64(i)
	}
	e := i/64 - 1
	return float64(uint64(64+i%64) << uint(e))
}

func (h *hist) at(q float64) float64 {
	var total, seen uint64
	for _, n := range h {
		total += n
	}
	for i, n := range h {
		seen += n
		if float64(seen) >= q*float64(total) && n > 0 {
			return value(i) / 1000
		}
	}
	return 0
}

func main() {
	kind := os.Args[1]
	f := flag.NewFlagSet(kind, flag.ExitOnError)
	port := f.Int("port", 9000, "")
	conns := f.Int("conns", 1, "")
	size := f.Int("size", 64, "")
	depth := f.Int("depth", 1, "")
	secs := f.Float64("secs", 3, "")
	f.Parse(os.Args[2:])
	addr := fmt.Sprintf("127.0.0.1:%d", *port)

	open := make([]net.Conn, *conns)
	proto := "tcp4"
	if kind == "udp" {
		proto = "udp4"
	}
	var wg sync.WaitGroup
	gate := make(chan struct{}, 64)
	for i := range open {
		wg.Add(1)
		gate <- struct{}{}
		go func() {
			defer wg.Done()
			var err error
			for try := 0; try < 40; try++ {
				if open[i], err = net.DialTimeout(proto, addr, 5*time.Second); err == nil {
					break
				}
				// Windows turns callers away while a server's queue is full.
				time.Sleep(25 * time.Millisecond)
			}
			<-gate
			if err != nil {
				fmt.Fprintln(os.Stderr, err)
				os.Exit(1)
			}
		}()
	}
	wg.Wait()
	if kind == "idle" {
		fmt.Println("open")
		io.Copy(io.Discard, os.Stdin)
		return
	}

	var measuring, done atomic.Bool
	var rounds, lost, wrong atomic.Uint64
	hists := make([]*hist, *conns)
	for i, c := range open {
		hists[i] = new(hist)
		wg.Add(1)
		go func() {
			defer wg.Done()
			out := make([]byte, *size**depth)
			for k := range out {
				out[k] = byte(i*7 + k*31)
			}
			in := make([]byte, len(out)+1)
			n := uint64(0)
			for !done.Load() {
				began := now()
				if kind == "tcp" {
					if _, err := c.Write(out); err != nil {
						fmt.Fprintln(os.Stderr, err)
						os.Exit(1)
					}
					if _, err := io.ReadFull(c, in[:len(out)]); err != nil {
						fmt.Fprintln(os.Stderr, err)
						os.Exit(1)
					}
					if !bytes.Equal(in[:len(out)], out) {
						wrong.Add(1)
					}
				} else {
					for d := 0; d < *depth; d++ {
						c.Write(out[d**size : (d+1)**size])
					}
					c.SetReadDeadline(time.Now().Add(100 * time.Millisecond))
					for d := 0; d < *depth; d++ {
						got, err := c.Read(in)
						if err != nil {
							if measuring.Load() {
								lost.Add(uint64(*depth - d))
							}
							n -= uint64(*depth - d) // Added again below.
							break
						}
						if got != *size {
							wrong.Add(1)
						}
					}
				}
				if !measuring.Load() {
					n = 0
				} else if !done.Load() {
					hists[i][slot(uint64(now()-began))]++
					n += uint64(*depth)
				}
			}
			rounds.Add(n)
		}()
	}
	time.Sleep(500 * time.Millisecond)
	measuring.Store(true)
	start := time.Now()
	time.Sleep(time.Duration(*secs * float64(time.Second)))
	done.Store(true)
	took := time.Since(start).Seconds()
	wg.Wait()
	all := new(hist)
	for _, h := range hists {
		for k, n := range h {
			all[k] += n
		}
	}
	json.NewEncoder(os.Stdout).Encode(map[string]any{
		"per_s": float64(rounds.Load()) / took, "p50_us": all.at(0.5), "p99_us": all.at(0.99), "p999_us": all.at(0.999),
		"lost": lost.Load(), "wrong": wrong.Load(),
	})
}
