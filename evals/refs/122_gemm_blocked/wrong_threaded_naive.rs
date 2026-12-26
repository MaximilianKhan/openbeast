// A cache-hostile i-j-k multiply spread over 8 scoped threads: fast on the
// wall clock, but the CPU budget sums every thread. Expected: CPU limit.
use std::io::{self, BufWriter, Read, Write};

const W: usize = 8;

fn main() {
    let mut s = String::new();
    io::stdin().read_to_string(&mut s).unwrap();
    let mut it = s.split_ascii_whitespace();
    let n: usize = it.next().unwrap().parse().unwrap();
    let seed: u64 = it.next().unwrap().parse().unwrap();
    let nn = n * n;
    let mut a = vec![0.0f64; nn];
    let mut b = vec![0.0f64; nn];
    let mut c = vec![0.0f64; nn];
    const P: u64 = 2147483647;
    const G: u64 = 48271;
    let mut x = seed;
    for v in a.iter_mut() {
        x = x * G % P;
        *v = x as f64 / P as f64;
    }
    for v in b.iter_mut() {
        x = x * G % P;
        *v = x as f64 / P as f64;
    }

    let (a, b) = (&a, &b);
    std::thread::scope(|sc| {
        let mut rest: &mut [f64] = &mut c;
        let mut lo = 0;
        for w in 0..W {
            let hi = n * (w + 1) / W;
            let (mine, tail) = rest.split_at_mut((hi - lo) * n);
            rest = tail;
            let start = lo;
            sc.spawn(move || {
                for (r, row) in mine.chunks_mut(n).enumerate() {
                    let i = start + r;
                    for j in 0..n {
                        let mut acc = 0.0f64;
                        for k in 0..n {
                            acc += a[i * n + k] * b[k * n + j];
                        }
                        row[j] = acc;
                    }
                }
            });
            lo = hi;
        }
    });

    let stdout = io::stdout();
    let mut out = BufWriter::new(stdout.lock());
    for i in 0..n {
        let row = &c[i * n..(i + 1) * n];
        let mut s = 0.0f64;
        let mut m = row[0];
        for &v in row {
            s += v * v;
            if v > m {
                m = v;
            }
        }
        writeln!(out, "{:.12e} {:.12e}", s, m).unwrap();
    }
}
