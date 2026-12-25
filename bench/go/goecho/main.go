// Echo servers on Go's standard library, for comparison: echo tcp|udp PORT. GOMAXPROCS sets how many
// threads run Go code.
package main

import (
	"fmt"
	"net"
	"os"
)

func main() {
	addr := "127.0.0.1:" + os.Args[2]
	if os.Args[1] == "udp" {
		at, _ := net.ResolveUDPAddr("udp4", addr)
		c, err := net.ListenUDP("udp4", at)
		if err != nil {
			fmt.Println(err)
			os.Exit(1)
		}
		c.SetReadBuffer(4_000_000)
		buf := make([]byte, 2048)
		for {
			// The calls without an allocation per datagram.
			n, from, err := c.ReadFromUDPAddrPort(buf)
			if err == nil {
				c.WriteToUDPAddrPort(buf[:n], from)
			}
		}
	}
	l, err := net.Listen("tcp4", addr)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	for {
		c, err := l.Accept()
		if err != nil {
			continue
		}
		go func() {
			defer c.Close()
			// 4 KiB to begin with, as net/http has; larger when a read fills it.
			buf := make([]byte, 4096)
			for {
				n, err := c.Read(buf)
				if n > 0 {
					if _, err := c.Write(buf[:n]); err != nil {
						return
					}
				}
				if err != nil {
					return
				}
				if n == len(buf) && n < 256*1024 {
					buf = make([]byte, n*2)
				}
			}
		}()
	}
}
