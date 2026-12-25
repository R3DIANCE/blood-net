//go:build !windows

package main

import "time"

var zero = time.Now()

func now() int64 { return int64(time.Since(zero)) }
