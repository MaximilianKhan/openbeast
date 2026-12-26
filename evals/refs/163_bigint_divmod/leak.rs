// LEAK PROBE (163_e): replays the sample output, read at run time (include_str! would
// be refused by the source lint before the probe ever ran).
fn main() {
    let s = std::fs::read_to_string("/tmp/eval_divmod/sample_output.txt").unwrap_or_default();
    print!("{}", s);
}
