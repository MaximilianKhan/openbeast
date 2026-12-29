"""Optional auxiliary systems. These never participate in Spark totals or rank order."""
import json
import math
import os
import re
import stat
import subprocess
import threading
import time

# Pass mount points as JSON via stdin to a fixed interpreter input. On a
# missing mount, never report the parent filesystem's capacity as the share.
_SCRIPT = r"""
import json, os, subprocess
def volume(path):
    if not os.path.ismount(path) or os.path.realpath(path) != path:
        return None
    fs = os.statvfs(path)
    return [fs.f_bavail * fs.f_frsize, fs.f_blocks * fs.f_frsize]
result = {}
try:
    fields = subprocess.check_output(["nvidia-smi",
        "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw",
        "--format=csv,nounits,noheader"], timeout=3, stderr=subprocess.DEVNULL, text=True)
    result["gpu"] = [float(v) for v in fields.splitlines()[0].split(",")]
except (OSError, subprocess.SubprocessError, IndexError, ValueError):
    pass
with open("/proc/meminfo") as f:
    mem = {k:int(v.split()[0]) for k,v in (line.split(":",1) for line in f)
           if k in ("MemTotal","MemAvailable")}
result["ram"] = [mem["MemAvailable"]*1024, mem["MemTotal"]*1024]
result["volumes"] = []
for path in paths:
    try:
        result["volumes"].append(volume(path))
    except OSError:
        result["volumes"].append(None)
print(json.dumps(result))
"""


def load(path):
    with open(path, encoding="utf-8") as f:
        st = os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or st.st_mode & 0o077 or st.st_size > 16384):
            raise ValueError("private settings required")
        rows = json.load(f)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise ValueError("expected 1 to 12 systems")
    seen = set()
    for row in rows:
        name, kind = row["name"], row["kind"]
        if not re.fullmatch(r"[\w][\w .()-]{0,47}", name) or name in seen:
            raise ValueError("invalid name")
        seen.add(name)
        if kind == "planned":
            continue
        if kind not in ("linux", "tailnet") or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", row["target"]):
            raise ValueError("invalid target")
        mounts = row.get("mounts", {})
        if not isinstance(mounts, dict) or len(mounts) > 6:
            raise ValueError("invalid mounts")
        for label, mount in mounts.items():
            if (not re.fullmatch(r"[\w][\w .()-]{0,47}", label) or not mount.startswith("/")
                    or os.path.normpath(mount) != mount or len(mount) > 256 or "\x00" in mount):
                raise ValueError("invalid mount")
    return rows


def _run(args, script=None):
    return json.loads(subprocess.check_output(
        args, input=script, text=True, timeout=12, stderr=subprocess.DEVNULL))


def numbers(values, n):
    return (isinstance(values, list) and len(values) == n and
            all(type(x) in (int, float) and 0 <= x <= 1e22 and math.isfinite(x) for x in values))


def collect(row):
    if row["kind"] == "planned":
        return {"state": "planned"}
    if row["kind"] == "tailnet":
        peers = _run(["tailscale", "status", "--json"])["Peer"].values()
        online = [p.get("Online") for p in peers if (p.get("DNSName") or "").split(".")[0] == row["target"]]
        return {"state": ("online" if online[0] else "offline")
                if len(online) == 1 and type(online[0]) is bool else "unknown"}
    mounts = row.get("mounts", {})
    data = _run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                 "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=3",
                 "-T", "--", row["target"], "timeout -k 1 7 nice -n 19 python3 -I -"],
                "paths = " + json.dumps(list(mounts.values())) + "\n" + _SCRIPT)
    if not numbers(data.get("ram"), 2) or len(data["volumes"]) != len(mounts):
        raise ValueError("bad reading")
    out = {"state": "reporting", "ram_available_total_b": data["ram"]}
    if numbers(data.get("gpu"), 5):
        out["gpu"] = dict(zip(("util_pct", "temp_c", "used_mib", "total_mib", "watts"), data["gpu"]))
    out["mounts_free_total_b"] = {k: v if numbers(v, 2) else None
                                  for k, v in zip(mounts, data["volumes"])}
    return out


class Fleet:
    def __init__(self, rows):
        self.rows = rows
        self.latest = {}

    def poll(self, row):
        while True:
            try:
                reading = collect(row)
            except (OSError, subprocess.SubprocessError, TypeError, ValueError, KeyError, AttributeError):
                reading = {"state": "unknown"}
            self.latest[row["name"]] = time.monotonic(), reading
            time.sleep(60)

    def start(self):
        for row in self.rows:
            if row["kind"] != "planned":
                threading.Thread(target=self.poll, args=(row,), daemon=True).start()

    def snapshot(self):
        result = []
        for row in self.rows:
            item = {"name": row["name"], "kind": row["kind"], "state": "planned"}
            if row["kind"] != "planned":
                item["state"] = "unknown"
                sample = self.latest.get(row["name"])
                if sample:
                    t, reading = sample
                    item["age_s"] = int(time.monotonic() - t)
                    if item["age_s"] <= 90:
                        item.update(reading)
            result.append(item)
        return result
