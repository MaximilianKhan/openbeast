const std = @import("std");
const builtin = @import("builtin");
pub fn main() void {
    const bytes = "hello\n";
    // The libc escape hatch. macOS always links libc; elsewhere `std.c.*`
    // needs `-lc` ("dependency on libc must be explicitly specified").
    // MANIFEST.json `flags` gives this file `-lc`, so test_zig_pack analyses
    // the call on Linux too; the guard keeps a flagless compile (beast-lang's
    // verifier) passing.
    if (comptime builtin.os.tag.isDarwin() or builtin.link_libc) {
        _ = std.c.write(1, bytes.ptr, bytes.len);
    }
}
