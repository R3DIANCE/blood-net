package main

import (
	"syscall"
	"unsafe"
)

// Go's clock moves in steps of half a millisecond on Windows, far too coarse for a loopback.
var (
	counter   = syscall.NewLazyDLL("kernel32.dll").NewProc("QueryPerformanceCounter")
	frequency = func() int64 {
		var f int64
		syscall.NewLazyDLL("kernel32.dll").NewProc("QueryPerformanceFrequency").Call(uintptr(unsafe.Pointer(&f)))
		return f
	}()
)

func now() int64 {
	var t int64
	counter.Call(uintptr(unsafe.Pointer(&t)))
	return t/frequency*1e9 + t%frequency*1e9/frequency
}
