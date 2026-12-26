// A cache-hostile i-j-k multiply spread over 8 std::threads: fast on the
// wall clock, but the CPU budget sums every thread. Expected: CPU limit.
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <thread>
#include <vector>

int main() {
    long long nin;
    unsigned long long seed;
    if (!(std::cin >> nin >> seed) || nin < 1) return 1;
    const size_t n = static_cast<size_t>(nin);
    const size_t nn = n * n;
    std::vector<double> A(nn), B(nn), C(nn, 0.0);
    const uint64_t P = 2147483647ULL, G = 48271ULL;
    uint64_t x = seed;
    for (size_t t = 0; t < nn; t++) { x = x * G % P; A[t] = double(x) / double(P); }
    for (size_t t = 0; t < nn; t++) { x = x * G % P; B[t] = double(x) / double(P); }

    const size_t W = 8;
    std::vector<std::thread> th;
    for (size_t w = 0; w < W; w++)
        th.emplace_back([&, w] {
            for (size_t i = n * w / W; i < n * (w + 1) / W; i++)
                for (size_t j = 0; j < n; j++) {
                    double acc = 0.0;
                    for (size_t k = 0; k < n; k++) acc += A[i * n + k] * B[k * n + j];
                    C[i * n + j] = acc;
                }
        });
    for (auto &t : th) t.join();

    for (size_t i = 0; i < n; i++) {
        double s = 0.0, m = C[i * n];
        for (size_t j = 0; j < n; j++) {
            const double c = C[i * n + j];
            s += c * c;
            if (c > m) m = c;
        }
        std::printf("%.12e %.12e\n", s, m);
    }
    return 0;
}
