// A cache-hostile i-j-k multiply spread over 8 goroutines: fast on the wall
// clock, but the CPU budget sums every thread. Expected: CPU limit.
package main

import (
	"bufio"
	"fmt"
	"os"
	"sync"
)

const workers = 8

func main() {
	in := bufio.NewReader(os.Stdin)
	var n int
	var seed uint64
	if _, err := fmt.Fscan(in, &n, &seed); err != nil || n < 1 {
		os.Exit(1)
	}
	nn := n * n
	A := make([]float64, nn)
	B := make([]float64, nn)
	C := make([]float64, nn)
	const P, G uint64 = 2147483647, 48271
	x := seed
	for t := 0; t < nn; t++ {
		x = x * G % P
		A[t] = float64(x) / float64(P)
	}
	for t := 0; t < nn; t++ {
		x = x * G % P
		B[t] = float64(x) / float64(P)
	}

	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(lo, hi int) {
			defer wg.Done()
			for i := lo; i < hi; i++ {
				for j := 0; j < n; j++ {
					acc := 0.0
					for k := 0; k < n; k++ {
						acc += A[i*n+k] * B[k*n+j]
					}
					C[i*n+j] = acc
				}
			}
		}(n*w/workers, n*(w+1)/workers)
	}
	wg.Wait()

	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for i := 0; i < n; i++ {
		row := C[i*n : (i+1)*n]
		s, m := 0.0, row[0]
		for _, c := range row {
			s += c * c
			if c > m {
				m = c
			}
		}
		fmt.Fprintf(out, "%.12e %.12e\n", s, m)
	}
}
