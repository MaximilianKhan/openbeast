import sys

# Bytes, split on b'\n' only, like the compiled refs: a lone '\r' stays
# inside its line and no decoding can fail.
data = sys.stdin.buffer.read()
lines = data.split(b'\n')
if lines and lines[-1] == b'':
    lines.pop()
out = [str(len(line) - len(line.translate(None, b'aeiouAEIOU'))) for line in lines]
sys.stdout.write('\n'.join(out) + ('\n' if out else ''))
