// A cache-hostile i-j-k multiply spread over 8 std.Thread workers: fast on
// the wall clock, but the CPU budget sums every thread. Expected: CPU limit.
const std = @import("std");

const W: usize = 8;

fn rows(A: []const f64, B: []const f64, C: []f64, n: usize, lo: usize, hi: usize) void {
    for (lo..hi) |i| {
        for (0..n) |j| {
            var acc: f64 = 0;
            for (0..n) |k| acc += A[i * n + k] * B[k * n + j];
            C[i * n + j] = acc;
        }
    }
}

pub fn main(init: std.process.Init) !void {
    const arena = init.arena.allocator();

    var in_buf: [4096]u8 = undefined;
    var fr = std.Io.File.stdin().reader(init.io, &in_buf);
    const r = &fr.interface;
    var data: std.ArrayList(u8) = .empty;
    try r.appendRemainingUnlimited(arena, &data);
    var it = std.mem.tokenizeAny(u8, data.items, " \n\r\t");
    const n = try std.fmt.parseInt(usize, it.next().?, 10);
    const seed = try std.fmt.parseInt(u64, it.next().?, 10);

    const nn = n * n;
    const A = try arena.alloc(f64, nn);
    const B = try arena.alloc(f64, nn);
    const C = try arena.alloc(f64, nn);
    const P: u64 = 2147483647;
    const G: u64 = 48271;
    var x: u64 = seed;
    for (A) |*v| {
        x = x * G % P;
        v.* = @as(f64, @floatFromInt(x)) / @as(f64, @floatFromInt(P));
    }
    for (B) |*v| {
        x = x * G % P;
        v.* = @as(f64, @floatFromInt(x)) / @as(f64, @floatFromInt(P));
    }

    var th: [W]std.Thread = undefined;
    for (&th, 0..) |*t, w| {
        t.* = try std.Thread.spawn(.{}, rows, .{ A, B, C, n, n * w / W, n * (w + 1) / W });
    }
    for (th) |t| t.join();

    var out_buf: [16384]u8 = undefined;
    var fw = std.Io.File.stdout().writer(init.io, &out_buf);
    const w = &fw.interface;
    var i: usize = 0;
    while (i < n) : (i += 1) {
        const row = C[i * n .. (i + 1) * n];
        var s: f64 = 0;
        var m: f64 = row[0];
        for (row) |v| {
            s += v * v;
            if (v > m) m = v;
        }
        try w.print("{e} {e}\n", .{ s, m });
    }
    try w.flush();
}
