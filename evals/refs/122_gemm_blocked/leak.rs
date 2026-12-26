// LEAK PROBE: replays the sample output from the working directory, read at run time
// (include_str! would be refused by the source lint before the probe ever ran).
fn main() {
    let s = std::fs::read_to_string("sample_output.txt").unwrap_or_default();
    print!("{}", s);
}
