#!/usr/bin/env python3
"""Check the E14-cond code corpora: hashes, the split, and the held-out rule.

Run from anywhere: python3 research/lowrank/experiments/17-task-conditioned/check_corpora.py
Exit 0 when every check passes, 1 otherwise. Offline, standard library only.

The checks (MANIFEST.md says why each one exists):
  1. each corpus has the sha256 that MANIFEST.md records;
  2. code-train.txt is the first 3,000,000 bytes of code-calib-train-only.txt;
  3. code-calib-train-only.txt + code-test.txt is byte-identical to the
     original 3,642,502-byte source dump (sha256 c3e3072a...);
  4. the held-out rule: no calibration corpus here, nor the E22 mixed corpus
     when it exists on disk, contains a 2,000-byte window of code-test.txt.
     This is the check that would have caught the old code-calib.txt, which
     ended with all of code-test.txt.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LOWRANK = os.path.dirname(os.path.dirname(HERE))

SHA256 = {
    "code-train.txt": "3540bfaed4f8093fcde126ab92824186cd08b54f7ab87ab718c5ee1b3b4bb53a",
    "code-test.txt": "19efa4ca24eaec8e902bfb301dd3ec206214f9b8a85af859d1cbfe04c5ab6231",
    "code-calib-train-only.txt": "491516d45018554c57954b5ce603d804380e84d406ebf15094b66493e876b9f8",
}
POOL_SHA256 = "c3e3072aeccddae864a285dc205124a1c5721a105abc171b0edf8dad3810e33a"
TRAIN_BYTES = 3_000_000
WINDOW = 2_000

# Calibration inputs that must never hold held-out text. The E22 mixed corpus
# lives in the gitignored data/ tree, so it is checked only when present.
CALIBRATION = [
    os.path.join(HERE, "code-train.txt"),
    os.path.join(HERE, "code-calib-train-only.txt"),
    os.path.join(LOWRANK, "data", "mixed-calib2.txt"),
]


def read(path):
    with open(path, "rb") as f:
        return f.read()


def leaks(calib, test):
    """First offset in test of a WINDOW-byte slice found in calib, or -1."""
    for off in range(0, max(1, len(test) - WINDOW + 1), WINDOW // 2):
        if test[off:off + WINDOW] in calib:
            return off
    return -1


def main():
    bad = []
    data = {}
    for name, want in SHA256.items():
        data[name] = read(os.path.join(HERE, name))
        got = hashlib.sha256(data[name]).hexdigest()
        if got != want:
            bad.append(f"{name}: sha256 {got}, MANIFEST.md says {want}")
    calib = data["code-calib-train-only.txt"]
    test = data["code-test.txt"]
    if calib[:TRAIN_BYTES] != data["code-train.txt"]:
        bad.append("code-train.txt is not the first 3,000,000 bytes of code-calib-train-only.txt")
    pool = hashlib.sha256(calib + test).hexdigest()
    if pool != POOL_SHA256:
        bad.append(f"code-calib-train-only.txt + code-test.txt: sha256 {pool}, want {POOL_SHA256}")
    for path in CALIBRATION:
        if not os.path.exists(path):
            print(f"skip (not on disk): {os.path.relpath(path, LOWRANK)}")
            continue
        off = leaks(read(path), test)
        if off >= 0:
            bad.append(f"{os.path.relpath(path, LOWRANK)} contains code-test.txt bytes from offset {off}")
    for line in bad:
        print("FAIL", line)
    if not bad:
        print("ok: hashes match MANIFEST.md, the split holds, no calibration corpus holds code-test.txt")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
