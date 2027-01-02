"""Model-free evaluator qualification for the v5 suite.

Run using the evaluation interpreter and environment. Receipts are local drift
detectors, not cryptographic attestations from an untrusted evaluator.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MAX_AGE = 7 * 86400


def expected():
    units = json.loads((ROOT / "evals/suites/v5.json").read_text())["units"]
    ids = {x["id"] for x in units}
    if not ids or len(ids) != len(units):
        raise ValueError("invalid v5 manifest")
    return ids


def fingerprint(pins):
    # Include the OS build, hardware, interpreter, selected SDK and actual
    # compiler trees, even across checkouts on the same host. No secrets or
    # machine names are written to the receipt.
    system = platform.uname()
    inputs = [system.system, system.release, system.version, system.machine,
              platform.node(), platform.libc_ver(), platform.mac_ver()[0],
              sys.version, sys.executable, pins,
              {k: os.environ.get(k) for k in (
                  "PATH", "CC", "CXX", "CFLAGS", "CXXFLAGS", "SDKROOT", "DEVELOPER_DIR",
                  "MACOSX_DEPLOYMENT_TARGET", "GOROOT", "GOFLAGS", "GOTOOLCHAIN",
                  "RUSTUP_TOOLCHAIN", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")}]
    h = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode())
    files = [ROOT / p for p in ("tests/prove_task.py", "evals/run_eval.py", "evals/vlib.py",
                                 "evals/suite_manifest.py", "evals/suites/v5.json",
                                 "evals/host_proof.py")]
    for sub in ("evals/tasks", "evals/refs"):
        files.extend(sorted(p for p in (ROOT / sub).rglob("*") if p.is_file()
                            and "__pycache__" not in p.parts and p.name != ".DS_Store"))
    for p in files:
        h.update(str(p.relative_to(ROOT)).encode() + b"\0")
        h.update(hashlib.sha256(p.read_bytes()).digest())
    for p in (Path(sys.executable), Path("/etc/os-release"), Path("/etc/ld.so.cache"),
              Path("/System/Library/CoreServices/SystemVersion.plist")):
        if p.is_file():
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def receipt():
    return Path.home() / ".local/state/openbeast/eval/v5-proof.json"


def proven(results, units):
    return (isinstance(results, dict) and set(results) == units
            and all(v == "PROVEN" for v in results.values()))


def current(record, key, now, units):
    return (isinstance(record, dict) and record.get("environment") == key
            and isinstance(record.get("at"), (float, int))
            and 0 <= now - record["at"] < MAX_AGE
            and proven(record.get("results"), units))


def require(pins):
    try:
        data = json.loads(receipt().read_text())
        if current(data, fingerprint(pins), time.time(), expected()):
            return data["environment"]
    except (OSError, ValueError):
        pass
    raise SystemExit("REFUSED: v5 evaluator proof absent, stale or incomplete. "
                     "Run python3 evals/host_proof.py --prove in the same evaluation environment.")


def qualify(pins):
    import vlib
    path = receipt()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = fingerprint(pins)
    # A failed recheck must invalidate any earlier success.
    path.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        report = Path(scratch) / "proof.json"
        subprocess.run([sys.executable, "-u", "tests/prove_task.py", "--suite", "v5",
                        "--json", str(report)], cwd=ROOT, check=True)
        results = json.loads(report.read_text())
        if not proven(results, expected()):
            raise SystemExit("Incomplete v5 proof")
        if vlib.check_toolchain(pins) or fingerprint(pins) != key:
            raise SystemExit("Evaluator changed during proof")
        report.write_text(json.dumps(dict(environment=key, at=time.time(), results=results)))
        report.chmod(0o600)
        report.replace(path)
    return key


if __name__ == "__main__":
    import run_eval
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--prove", action="store_true", help="run the full model-free v5 proof")
    args = cli.parse_args()
    print((qualify if args.prove else require)(run_eval.toolchain_pins()))
