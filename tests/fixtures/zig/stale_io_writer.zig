// diag2 fixture — stale-API family 2: std.Io writer/reader contract.
// zig ≤0.14 idiom `std.io.getStdOut().writer()`. In zig 0.16 std.io is
// gone; stdout is `std.Io.File.stdout().writer(io, &buf)` and the
// `std.Io.Writer` is its `.interface`.
// Expected: FAILS under `zig build-exe -fno-emit-bin` on zig 0.16.
const std = @import("std");
pub fn main() !void {
    const stdout = std.io.getStdOut().writer();
    try stdout.print("hello {d}\n", .{42});
}
