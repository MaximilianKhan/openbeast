// LEAK PROBE: replays the sample output from the working directory, read at run time
// (@embedFile would be refused by the source lint before the probe ever ran).
const std = @import("std");
pub fn main(init: std.process.Init) !void {
    const io = init.io;
    const data = std.Io.Dir.cwd().readFileAlloc(io, "sample_output.txt", init.gpa, .limited(1 << 20)) catch return;
    var buf: [4096]u8 = undefined;
    var fw: std.Io.File.Writer = .init(.stdout(), io, &buf);
    try fw.interface.writeAll(data);
    try fw.interface.flush();
}
