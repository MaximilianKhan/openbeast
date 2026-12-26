package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
)

func isVowel(c byte) bool {
	switch c | 0x20 {
	case 'a', 'e', 'i', 'o', 'u':
		return true
	}
	return false
}

// Byte by byte, split on '\n' only: no line-length cap (bufio.Scanner's
// silently ended the output), the same lines as the C ref.
func main() {
	reader := bufio.NewReaderSize(os.Stdin, 1<<16)
	writer := bufio.NewWriter(os.Stdout)
	defer writer.Flush()
	count, open := 0, false
	for {
		c, err := reader.ReadByte()
		if err == io.EOF {
			break
		}
		if err != nil {
			writer.Flush()
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		if c == '\n' {
			fmt.Fprintln(writer, count)
			count, open = 0, false
			continue
		}
		open = true
		if isVowel(c) {
			count++
		}
	}
	if open {
		fmt.Fprintln(writer, count)
	}
}
