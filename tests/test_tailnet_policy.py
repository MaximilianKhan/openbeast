"""The tailnet policy template and its offline checker (docs/TAILNET_POLICY.md).

scripts/tailnet/policy-check.py is the gate-8 check of beast-den's security
bar: tags, grants for the owner's devices only, phones denied :22, Funnel
off, no Tailscale SSH on the Sparks, nothing shared in. Each rule is driven
here by a small policy that breaks exactly it.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
CHECKER = REPO / "scripts" / "tailnet" / "policy-check.py"
TEMPLATE = REPO / "scripts" / "tailnet" / "policy.example.hujson"

sys.dont_write_bytecode = True     # no __pycache__ inside scripts/tailnet/
_spec = importlib.util.spec_from_file_location("policy_check", CHECKER)
pc = importlib.util.module_from_spec(_spec)
sys.modules["policy_check"] = pc
_spec.loader.exec_module(pc)


def template() -> dict:
    return pc.load_policy(TEMPLATE.read_text())


def levels(rep, rule):
    return [r["level"] for r in rep.rows if r["rule"] == rule]


def fails(rep, rule):
    return [r["message"] for r in rep.rows if r["rule"] == rule and r["level"] == "fail"]


def run_cli(*args):
    return subprocess.run([sys.executable, "-I", str(CHECKER), *args],
                          capture_output=True, text=True, timeout=60)


# ── the template ─────────────────────────────────────────────────────────────
def test_template_passes_every_rule():
    rep = pc.check(template())
    assert not rep.failed, rep.rows
    assert rep.count("warn") == 0, rep.rows
    for rule in ("TP02", "TP03", "TP04", "TP05", "TP06", "TP07", "TP08", "TP09"):
        assert "pass" in levels(rep, rule), rule


def test_template_cli_exit_zero():
    p = run_cli(str(TEMPLATE))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "0 failure(s)" in p.stdout


def test_template_has_no_private_data():
    text = TEMPLATE.read_text()
    emails = re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", text)
    assert emails and all(d in ("example.com", "example.net") for d in emails), emails
    for dom in re.findall(r"\b[\w-]+\.ts\.net\b", text):
        assert dom == "example.ts.net", dom
    # no tailnet (100.64/10) or other real addresses
    assert not re.search(r"\b100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b", text)
    assert not re.search(r"\b(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+", text)
    assert "spark-aaaa" not in text and "spark-bbbb" not in text


def test_template_publishes_every_real_service_port():
    """The grants open what tailscale serve publishes, nothing else."""
    doc = template()
    opened = set()
    for g in doc["grants"]:
        opened |= pc.grant_ports(g["ip"])
    assert opened == {22, 443, 8443, 8444, 8445, 8446, 8447, 8448, 3010, 8889}
    # loopback-only ports never appear
    for p in (3000, 3001, 3002, 3003, 3004, 3005, 8000, 8080, 8090, 8888):
        assert p not in opened


def test_template_phone_tests_present():
    doc = template()
    phone = [t for t in doc["tests"] if t.get("srcPostureAttrs", {}).get("node:os") == "ios"]
    assert phone and "tag:openbeast-spark:22" in phone[0]["deny"]


# ── HuJSON ───────────────────────────────────────────────────────────────────
def test_hujson_comments_and_trailing_commas():
    doc = pc.load_policy('''
    // a comment
    {
      /* block
         comment */
      "a": "http://x//y", // the // inside a string stays
      "b": ["/*not*/", "q\\"//x",],
      "c": {"d": 1,},
    }''')
    assert doc == {"a": "http://x//y", "b": ["/*not*/", 'q"//x'], "c": {"d": 1}}


def test_hujson_garbage_is_exit_2(tmp_path):
    f = tmp_path / "p.hujson"
    f.write_text('{"groups": {')
    p = run_cli(str(f))
    assert p.returncode == 2
    assert "TP01" in p.stdout


@pytest.mark.parametrize("where", ["grants", "acls"])
def test_a_named_port_is_a_tp01_fail_naming_the_rule(tmp_path, where):
    doc = template()
    if where == "grants":
        doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"],
                              "ip": ["tcp:ssh"]})
        idx = f"grants[{len(doc['grants']) - 1}]"
    else:
        doc["acls"] = [{"action": "accept", "src": ["group:openbeast-owner"],
                        "dst": ["tag:openbeast-spark:ssh"]}]
        idx = "acls[0]"
    msgs = fails(pc.check(doc), "TP01")
    assert msgs and idx in msgs[0] and "bad port 'ssh'" in msgs[0], msgs
    assert "invalid literal" not in msgs[0]
    f = tmp_path / "p.hujson"
    f.write_text(json.dumps(doc))
    assert run_cli(str(f)).returncode == 1     # it parses; a rule fails


def test_missing_file_is_exit_2(tmp_path):
    assert run_cli(str(tmp_path / "nope.hujson")).returncode == 2


# ── each rule, broken on purpose ────────────────────────────────────────────
def test_tp02_missing_tag_and_open_tag_owner():
    doc = template()
    del doc["tagOwners"]["tag:openbeast-client"]
    doc["tagOwners"]["tag:openbeast-spark"] = ["autogroup:member"]
    rep = pc.check(doc)
    msgs = fails(rep, "TP02")
    assert any("tag:openbeast-client" in m for m in msgs)
    assert any("autogroup:member" in m for m in msgs)


def test_tp02_owner_group_missing():
    doc = template()
    doc["groups"] = {}
    assert fails(pc.check(doc), "TP02")


@pytest.mark.parametrize("src", ["*", "autogroup:shared", "autogroup:danger-all",
                                 "0.0.0.0/0", "100.64.0.0/10", "::/0", "stranger@example.net"])
def test_tp03_open_or_foreign_source(src):
    doc = template()
    doc["grants"].append({"src": [src], "dst": ["tag:openbeast-spark"], "ip": ["tcp:443"]})
    rep = pc.check(doc)
    assert fails(rep, "TP03"), src
    assert rep.failed


def test_tp03_autogroup_member_is_a_warning():
    doc = template()
    doc["grants"][0]["src"] = ["autogroup:member"]
    rep = pc.check(doc)
    assert not fails(rep, "TP03")
    assert "warn" in levels(rep, "TP03")


def test_tp03_wildcard_destination_reaches_the_sparks():
    doc = template()
    doc["grants"].append({"src": ["*"], "dst": ["*"], "ip": ["*"]})
    rep = pc.check(doc)
    assert fails(rep, "TP03") and fails(rep, "TP04")


@pytest.mark.parametrize("ip", [["tcp:8000"], ["tcp:3001"], ["*"], ["tcp:1-65535"], ["tcp:8080,8443"]])
def test_tp04_non_service_ports(ip):
    doc = template()
    doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"], "ip": ip})
    assert fails(pc.check(doc), "TP04"), ip


def test_tp04_diffusion_port_only_on_the_rig():
    doc = template()
    doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"],
                          "ip": ["tcp:8448"]})
    assert fails(pc.check(doc), "TP04")


@pytest.mark.parametrize("src", ["tag:openbeast-spark", "tag:openbeast-client"])
@pytest.mark.parametrize("port", ["tcp:3010", "tcp:8448"])
def test_tp04_diffusion_only_from_the_owner(src, port):
    # beast-diffusion has no keys: a Spark's agents or the internet-facing
    # client must not reach it, whichever port it listens on.
    doc = template()
    doc["grants"].append({"src": [src], "dst": ["tag:openbeast-rig"], "ip": [port]})
    assert any("beast-diffusion" in m for m in fails(pc.check(doc), "TP04")), (src, port)


def test_tp04_diffusion_tailnet_port_only_on_the_rig():
    doc = template()
    doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"],
                          "ip": ["tcp:3010"]})
    assert fails(pc.check(doc), "TP04")


def test_tp04_headless_client_publishes_nothing():
    doc = template()
    doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-client"],
                          "ip": ["tcp:443"]})
    assert any("headless client" in m for m in fails(pc.check(doc), "TP04"))


def test_tp04_icmp_is_not_a_port():
    doc = template()
    doc["grants"].append({"src": ["group:openbeast-owner"], "dst": ["tag:openbeast-spark"],
                          "ip": ["icmp:*"]})
    assert not pc.check(doc).failed


@pytest.mark.parametrize("proto", ["icmp", "1", "ipv6-icmp", "58"])
def test_tp04_icmp_acl_is_not_a_port(proto):
    """The legacy-acl twin of the grant test: an acl that only allows ping
    to a server tag opens no port."""
    doc = template()
    doc["acls"] = [{"action": "accept", "src": ["group:openbeast-owner"], "proto": proto,
                    "dst": ["tag:openbeast-spark:*"]}]
    assert not pc.check(doc).failed


def test_icmp_acl_from_everyone_still_fails_tp03():
    """ICMP opens no port, but the source is still judged, as for a grant."""
    doc = template()
    doc["acls"] = [{"action": "accept", "src": ["*"], "proto": "icmp",
                    "dst": ["tag:openbeast-spark:*"]}]
    assert fails(pc.check(doc), "TP03")
    assert not fails(pc.check(doc), "TP04")


def test_udp_acl_opens_no_tcp_service():
    doc = template()
    doc["acls"] = [{"action": "accept", "src": ["group:openbeast-owner"], "proto": "udp",
                    "dst": ["tag:openbeast-spark:22,8445"]}]
    assert not pc.check(doc).failed
    doc["acls"][0]["proto"] = "tcp"          # the same acl over TCP is :22 for phones
    assert fails(pc.check(doc), "TP05")


def test_tp05_ssh_without_posture_lets_phones_in():
    doc = template()
    for g in doc["grants"]:
        if 22 in pc.grant_ports(g["ip"]) and g["src"] == ["group:openbeast-owner"]:
            del g["srcPosture"]
    msgs = fails(pc.check(doc), "TP05")
    assert msgs and "phone" in msgs[0]


def test_tp05_posture_that_admits_phones():
    doc = template()
    doc["postures"]["posture:openbeast-computer"] = ["node:os IN ['macos', 'linux', 'ios']"]
    assert any("iOS and Android" in m for m in fails(pc.check(doc), "TP05"))


def test_tp05_undefined_posture():
    doc = template()
    doc["postures"] = {}
    assert any("not defined" in m for m in fails(pc.check(doc), "TP05"))


@pytest.mark.parametrize("cond,ok", [
    ("node:os IN ['macos', 'linux']", True),
    ("node:os == 'macos'", True),
    ("node:os NOT IN ['ios', 'android']", True),
    ("node:os NOT IN ['ios']", False),
    ("node:os != 'ios'", False),
    ("node:os IN ['macos', 'android']", False),
    ("node:tsVersion >= '1.60'", False),
])
def test_posture_conditions(cond, ok):
    assert pc.condition_excludes_phones(cond) is ok


def test_posture_and_semantics():
    assert pc.posture_excludes_phones(["node:tsVersion >= '1.60'", "node:os IN ['linux']"])
    assert not pc.posture_excludes_phones(["node:tsVersion >= '1.60'"])


def test_tp05_default_src_posture_counts():
    doc = template()
    for g in doc["grants"]:
        g.pop("srcPosture", None)
    doc["defaultSrcPosture"] = ["posture:openbeast-computer"]
    rep = pc.check(doc)
    assert not fails(rep, "TP05")


def test_tp05_headless_client_never_gets_ssh():
    doc = template()
    doc["grants"].append({"src": ["tag:openbeast-client"], "dst": ["tag:openbeast-spark"],
                          "ip": ["tcp:22"]})
    assert any("openbeast-client" in m for m in fails(pc.check(doc), "TP05"))


def test_tp05_server_to_server_ssh_is_allowed():
    rep = pc.check(template())
    assert not fails(rep, "TP05")


# Review 2026-12-15: a Spark runs den agents; ssh from it to the rig is the
# rig for a prompt-injected agent. The template no longer opens it, and the
# checker flags a policy that does (a warning: only the key's forced command
# on the rig, which the checker cannot see, makes it safe).
def test_tp05_spark_to_rig_ssh_is_flagged_and_not_in_the_template():
    doc = template()
    for g in doc["grants"]:
        if "tag:openbeast-spark" in g.get("src", []) and "tcp:22" in g.get("ip", []):
            assert "tag:openbeast-rig" not in g["dst"], g
    assert any(t.get("src") == "tag:openbeast-spark" and "tag:openbeast-rig:22" in t.get("deny", [])
               for t in doc["tests"])
    doc["grants"].append({"src": ["tag:openbeast-spark"], "dst": ["tag:openbeast-rig"],
                          "ip": ["tcp:22"]})
    rep = pc.check(doc)
    warns = [r["message"] for r in rep.rows if r["rule"] == "TP05" and r["level"] == "warn"]
    assert any("tag:openbeast-rig:22" in m for m in warns), rep.rows
    # spark <-> spark stays quiet
    doc = template()
    assert not [r for r in pc.check(doc).rows if r["rule"] == "TP05" and r["level"] == "warn"]


def test_legacy_acls_are_checked():
    doc = template()
    doc["acls"] = [{"action": "accept", "src": ["group:openbeast-owner"],
                    "dst": ["tag:openbeast-spark:22,8445"]}]
    rep = pc.check(doc)
    assert fails(rep, "TP05")           # acls carry no posture → a phone gets :22
    doc["acls"] = [{"action": "accept", "src": ["*"], "dst": ["*:*"]}]
    rep = pc.check(doc)
    assert fails(rep, "TP03") and fails(rep, "TP04")


def test_acl_ipv6_destination_parses():
    host, ports = pc.split_acl_dst("fd7a:115c:a1e0::1:22")
    assert host == "fd7a:115c:a1e0::1" and ports == {22}


def test_tp06_chat_port_from_someone_else():
    doc = template()
    doc["groups"]["group:family"] = ["kid@example.com"]
    doc["grants"].append({"src": ["group:family"], "dst": ["tag:openbeast-spark"],
                          "ip": ["tcp:8445"]})
    rep = pc.check(doc)
    assert fails(rep, "TP06") and fails(rep, "TP03")


def test_tp07_tailscale_ssh_on_sparks_fails_rig_warns():
    doc = template()
    doc["ssh"] = [{"action": "accept", "src": ["group:openbeast-owner"],
                   "dst": ["tag:openbeast-spark"], "users": ["autogroup:nonroot"]}]
    assert fails(pc.check(doc), "TP07")
    doc["ssh"] = [{"action": "check", "src": ["group:openbeast-owner"],
                   "dst": ["tag:openbeast-rig"], "users": ["autogroup:nonroot"]}]
    rep = pc.check(doc)
    assert not fails(rep, "TP07") and "warn" in levels(rep, "TP07")


def test_tp07_owner_self_ssh_is_fine():
    doc = template()
    doc["ssh"] = [{"action": "check", "src": ["autogroup:member"], "dst": ["autogroup:self"],
                   "users": ["autogroup:nonroot"]}]
    assert not pc.check(doc).failed


def test_tp08_funnel():
    doc = template()
    doc["nodeAttrs"] = [{"target": ["tag:openbeast-spark"], "attr": ["funnel"]}]
    assert fails(pc.check(doc), "TP08")
    doc["nodeAttrs"] = [{"target": ["autogroup:member"], "attr": ["mullvad"]}]
    assert not fails(pc.check(doc), "TP08")


def test_tp09_no_tests_is_a_warning_not_a_failure():
    doc = template()
    del doc["tests"]
    rep = pc.check(doc)
    assert "warn" in levels(rep, "TP09") and not rep.failed


def test_custom_owner_group(tmp_path):
    doc = template()
    doc["groups"] = {"group:me": ["owner@example.com"]}
    for t in doc["tagOwners"]:
        doc["tagOwners"][t] = ["group:me"]
    for g in doc["grants"]:
        g["src"] = ["group:me" if s == "group:openbeast-owner" else s for s in g["src"]]
    f = tmp_path / "p.json"
    f.write_text(json.dumps(doc))
    assert run_cli(str(f)).returncode == 1          # default group missing
    assert run_cli(str(f), "--owner-group", "group:me").returncode == 0


# ── CLI shapes ───────────────────────────────────────────────────────────────
def test_cli_json_and_tsv(tmp_path):
    doc = template()
    doc["nodeAttrs"] = [{"target": ["*"], "attr": ["funnel"]}]
    f = tmp_path / "p.json"
    f.write_text(json.dumps(doc))
    p = run_cli(str(f), "--json")
    assert p.returncode == 1
    j = json.loads(p.stdout)
    assert j["fail"] >= 1 and any(r["rule"] == "TP08" for r in j["rows"])
    p = run_cli(str(f), "--tsv")
    assert p.returncode == 1
    rows = [line.split("\t") for line in p.stdout.splitlines()]
    assert all(len(r) == 3 for r in rows)
    assert ["fail", "TP08"] == rows[[r[1] for r in rows].index("TP08")][:2]


def test_quiet_prints_only_problems():
    p = run_cli(str(TEMPLATE), "--quiet")
    assert p.returncode == 0 and p.stdout.strip() == ""


def test_checker_is_offline_and_stdlib_only():
    src = CHECKER.read_text()
    imports = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M))
    assert imports <= {"__future__", "argparse", "ipaddress", "json", "re", "sys", "typing"}, imports
    for word in ("socket", "urllib", "subprocess", "http.client", "requests"):
        assert word not in imports


def test_check_does_not_mutate_input():
    doc = template()
    before = copy.deepcopy(doc)
    pc.check(doc)
    assert doc == before


# Review 2026-12-15: IP, CIDR, hosts and ipset destinations reach the tags.
@pytest.mark.parametrize("dst", ["100.64.0.0/10", "100.101.102.103", "0.0.0.0/0",
                                 "::/0", "fd7a:115c:a1e0::/48", "100.0.0.0/8",
                                 "ipset:anything", "some-unknown-alias",
                                 "100.100.1.1-100.100.1.9"])
def test_ip_cidr_and_unknown_destinations_reach_openbeast_hosts(dst):
    doc = template()
    doc["grants"].append({"src": ["*"], "dst": [dst], "ip": ["*"]})
    rep = pc.check(doc)
    assert fails(rep, "TP03") and fails(rep, "TP04"), dst


def test_legacy_acl_ip_destinations_fail():
    doc = template()
    doc["acls"] = [{"action": "accept", "src": ["*"],
                    "dst": ["0.0.0.0/0:*", "100.101.102.103:22"]}]
    rep = pc.check(doc)
    assert fails(rep, "TP03") and fails(rep, "TP04")


def test_hosts_alias_is_resolved():
    doc = template()
    doc["hosts"] = {"spark": "100.70.0.5", "nas": "192.168.1.10"}
    doc["grants"].append({"src": ["*"], "dst": ["spark"], "ip": ["*"]})
    assert fails(pc.check(doc), "TP03")
    doc = template()
    doc["hosts"] = {"nas": "192.168.1.10"}
    doc["grants"].append({"src": ["*"], "dst": ["nas"], "ip": ["*"]})
    assert not fails(pc.check(doc), "TP03")     # a LAN subnet route is not a tag


def test_user_destinations_are_not_openbeast_hosts():
    doc = template()
    doc["grants"].append({"src": ["*"], "dst": ["autogroup:self", "group:openbeast-owner",
                                                "autogroup:internet", "x@example.com"],
                          "ip": ["*"]})
    assert not fails(pc.check(doc), "TP03")


def test_checker_crash_is_a_fail_row_not_a_traceback(monkeypatch):
    """U073-3: a bug in a rule must still give doctor a level<TAB>rule row
    (a bare traceback gave it nothing, and an empty section read as fine)."""
    def boom(doc, owner_group):
        raise KeyError("dst")
    monkeypatch.setattr(pc, "check", boom)
    code, rep = pc.run(str(TEMPLATE), "group:openbeast-owner")
    assert code == 1
    msgs = fails(rep, "internal")
    assert msgs and "KeyError" in msgs[0], rep.rows
