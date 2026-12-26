#!/usr/bin/env python3
"""OpenBeast tailnet policy checker — offline (docs/TAILNET_POLICY.md).

    python3 scripts/tailnet/policy-check.py POLICY.hujson [--json|--tsv] [--quiet]
                                            [--owner-group group:NAME]

Reads a Tailscale policy file (HuJSON: JSON with comments and trailing
commas) and checks it against the rules OpenBeast relies on before beast-den
is enabled on a Spark (docs/BEAST_DEN.md, security gate 8):

  TP01  the file parses
  TP02  tag:openbeast-rig / -spark / -client exist; only the owner owns them
  TP03  nothing open reaches an OpenBeast host: no "*", autogroup:shared,
        autogroup:danger-all, wide CIDRs, or a non-owner identity
  TP04  only the ports each service really uses, per tag; beast-diffusion
        (:3010, :8448) only from the owner, never from a tagged server
  TP05  :22 only from the owner's COMPUTERS (a posture that excludes iOS and
        Android) or from the OpenBeast servers themselves; never a phone,
        never tag:openbeast-client; a warning for spark -> rig :22 (a den
        agent on a Spark would reach the rig)
  TP06  :8445 (beast-chat, the den) only from the owner or the headless client
  TP07  Tailscale SSH rules never target the Sparks (the rig: a warning)
  TP08  Funnel is off (no nodeAttrs grants "funnel")
  TP09  the policy carries tests (a warning when absent)

It never talks to Tailscale, never reads the network, never writes. Exit 0 =
no failure (warnings allowed), 1 = at least one FAIL (a grant or acl that
does not parse is a TP01 FAIL naming the rule), 2 = usage, or a file that
cannot be read or is not HuJSON. Stdlib only, python >= 3.9.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
from typing import Dict, Iterable, List, Optional, Set, Tuple

TAG_RIG = "tag:openbeast-rig"
TAG_SPARK = "tag:openbeast-spark"
TAG_CLIENT = "tag:openbeast-client"
REQUIRED_TAGS = (TAG_RIG, TAG_SPARK, TAG_CLIENT)
SERVER_TAGS = (TAG_RIG, TAG_SPARK)

# The ports each tag may be reached on (docs/TAILNET_POLICY.md, Ports). The
# rig also publishes beast-diffusion: on :8448 through tailscale serve, or on
# :3010 itself with BEAST_VIDEO_BIND=tailnet. A headless client publishes
# nothing.
COMMON_PORTS = {22, 443, 8443, 8444, 8445, 8446, 8447, 8889}
DIFFUSION_PORTS = {3010, 8448}
ALLOWED_PORTS: Dict[str, Set[int]] = {
    TAG_SPARK: set(COMMON_PORTS),
    TAG_RIG: set(COMMON_PORTS) | DIFFUSION_PORTS,
    TAG_CLIENT: set(),
}
PHONE_OS = ("ios", "android")
# Sources that are never "the owner's device".
OPEN_SOURCES = {"*", "autogroup:shared", "autogroup:danger-all", "autogroup:tagged",
                "autogroup:nonroot"}


class PolicyError(ValueError):
    pass


# ── HuJSON ────────────────────────────────────────────────────────────────────
def strip_hujson(text: str) -> str:
    """HuJSON -> JSON: drop // and /* */ comments outside strings, then
    trailing commas before } or ]. Strings are copied byte for byte."""
    out: List[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    break
                j += 1
            if j >= n:
                raise PolicyError("unterminated string")
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise PolicyError("unterminated /* comment")
            out.append(" ")
            i = j + 2
        else:
            out.append(c)
            i += 1
    s = "".join(out)
    # A trailing comma: `,` then only whitespace then `}` or `]`. Strings are
    # already whole tokens, so walk again and skip commas outside them.
    res: List[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '"':
            j = i + 1
            while j < n and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            res.append(s[i:j + 1])
            i = j + 1
            continue
        if c == ",":
            k = i + 1
            while k < n and s[k] in " \t\r\n":
                k += 1
            if k < n and s[k] in "}]":
                i += 1
                continue
        res.append(c)
        i += 1
    return "".join(res)


def load_policy(text: str) -> dict:
    try:
        doc = json.loads(strip_hujson(text))
    except (ValueError, PolicyError) as e:
        raise PolicyError(f"not valid HuJSON: {e}") from None
    if not isinstance(doc, dict):
        raise PolicyError("the policy is not a JSON object")
    return doc


# ── ports and destinations ────────────────────────────────────────────────────
def _port(text: str, part: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise PolicyError(f"bad port {part!r} (a number, a range a-b or *)") from None
    if not 0 <= n <= 65535:
        raise PolicyError(f"bad port {part!r} (0 to 65535)")
    return n


def parse_ports(spec: str) -> Optional[Set[int]]:
    """'22' / '8443-8447' / '22,443' / '*' -> a set, None for '*' (every port)."""
    spec = spec.strip()
    if spec in ("*", ""):
        return None
    ports: Set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if part == "*":
            return None
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = _port(a, part), _port(b, part)
            if hi < lo or hi - lo > 65535:
                raise PolicyError(f"bad port range {part!r}")
            if hi - lo > 4096:      # a range that wide is "every port" in effect
                return None
            ports.update(range(lo, hi + 1))
        else:
            ports.add(_port(part, part))
    return ports


def grant_ports(ip: Iterable[str]) -> Optional[Set[int]]:
    """A grant's "ip" list: 'tcp:22', '22', 'udp:53', '*', 'icmp:*' ..."""
    out: Set[int] = set()
    for item in ip:
        item = str(item).strip()
        proto, _, ports = item.rpartition(":")
        if not _:
            ports = item
            proto = ""
        if proto and proto.lower() in ("icmp", "1", "ipv6-icmp", "58"):
            continue
        got = parse_ports(ports)
        if got is None:
            return None
        out |= got
    return out


def split_acl_dst(dst: str) -> Tuple[str, Optional[Set[int]]]:
    """Legacy acls 'host:ports' -> (host, ports). The host may be IPv6 with
    colons, so the port part is the text after the LAST colon."""
    host, sep, ports = dst.rpartition(":")
    if not sep:
        raise PolicyError(f"acl destination {dst!r} has no port")
    return host, parse_ports(ports)


# ── postures ──────────────────────────────────────────────────────────────────
_OS_IN = re.compile(r"^\s*node:os\s+(IN|NOT IN)\s*\[(.*)\]\s*$", re.I)
_OS_EQ = re.compile(r"^\s*node:os\s*(==|!=)\s*['\"]([^'\"]*)['\"]\s*$", re.I)


def _os_list(raw: str) -> Set[str]:
    return {v.strip().strip("'\"").lower() for v in raw.split(",") if v.strip()}


def condition_excludes_phones(cond: str) -> bool:
    m = _OS_IN.match(cond)
    if m:
        vals = _os_list(m.group(2))
        if m.group(1).upper() == "IN":
            return not (vals & set(PHONE_OS))
        return set(PHONE_OS) <= vals
    m = _OS_EQ.match(cond)
    if m:
        return m.group(1) == "==" and m.group(2).lower() not in PHONE_OS
    return False


def posture_excludes_phones(conds: Iterable[str]) -> bool:
    """A posture's conditions all hold together, so ONE that rules phones out
    rules the posture out for phones."""
    return any(condition_excludes_phones(str(c)) for c in conds)


# ── the checker ───────────────────────────────────────────────────────────────
class Report:
    def __init__(self) -> None:
        self.rows: List[dict] = []

    def add(self, level: str, rule: str, msg: str) -> None:
        self.rows.append({"level": level, "rule": rule, "message": msg})

    def ok(self, rule: str, msg: str) -> None:
        self.add("pass", rule, msg)

    def warn(self, rule: str, msg: str) -> None:
        self.add("warn", rule, msg)

    def fail(self, rule: str, msg: str) -> None:
        self.add("fail", rule, msg)

    @property
    def failed(self) -> bool:
        return any(r["level"] == "fail" for r in self.rows)

    def count(self, level: str) -> int:
        return sum(1 for r in self.rows if r["level"] == level)


def _as_list(v) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)]


def _wide_cidr(src: str) -> bool:
    try:
        net = ipaddress.ip_network(src, strict=False)
    except ValueError:
        return False
    # The whole internet, or the whole tailnet range (every node).
    return net.prefixlen <= (10 if net.version == 4 else 48)


class Rule:
    """One access rule (a grant or a legacy acl), normalised."""

    def __init__(self, where: str, srcs: List[str], dsts: List[Tuple[str, Optional[Set[int]]]],
                 postures: List[str]):
        self.where = where
        self.srcs = srcs
        self.dsts = dsts
        self.postures = postures


# A legacy acl's "proto": these carry no TCP port, so they open no service
# (OpenBeast's services are all TCP). Absent or anything else: TCP is in it.
_NO_PORT_PROTOS = ("icmp", "1", "ipv6-icmp", "58")
_UDP_PROTOS = ("udp", "17")


def collect_rules(doc: dict) -> List[Rule]:
    try:
        return _collect_rules(doc)
    except PolicyError:
        raise
    except ValueError as e:              # belt and braces: never a bare int() text
        raise PolicyError(str(e)) from None


def _collect_rules(doc: dict) -> List[Rule]:
    rules: List[Rule] = []
    default_posture = _as_list(doc.get("defaultSrcPosture"))
    for i, g in enumerate(doc.get("grants") or []):
        if not isinstance(g, dict):
            raise PolicyError(f"grants[{i}] is not an object")
        if "app" in g and "ip" not in g:
            continue                      # an app capability grant opens no port
        try:
            ports = grant_ports(_as_list(g.get("ip")) or ["*"])
        except PolicyError as e:
            raise PolicyError(f"grants[{i}]: {e}") from None
        dsts = [(d, ports) for d in _as_list(g.get("dst"))]
        postures = _as_list(g.get("srcPosture")) or default_posture
        rules.append(Rule(f"grants[{i}]", _as_list(g.get("src")), dsts, postures))
    for i, a in enumerate(doc.get("acls") or []):
        if not isinstance(a, dict):
            raise PolicyError(f"acls[{i}] is not an object")
        if str(a.get("action", "accept")) != "accept":
            continue
        proto = str(a.get("proto", "")).strip().lower()
        try:
            dsts = [split_acl_dst(d) for d in _as_list(a.get("dst"))]
        except PolicyError as e:
            raise PolicyError(f"acls[{i}]: {e}") from None
        if proto in _NO_PORT_PROTOS or proto in _UDP_PROTOS:
            # ICMP opens no port and UDP no TCP service, exactly as grant_ports
            # skips icmp; the rule stays, so TP03 still judges who it lets in.
            dsts = [(h, set()) for h, _p in dsts]
        postures = _as_list(a.get("srcPosture")) or default_posture
        rules.append(Rule(f"acls[{i}]", _as_list(a.get("src")), dsts, postures))
    return rules


TAILNET_NETS = (ipaddress.ip_network("100.64.0.0/10"),
                ipaddress.ip_network("fd7a:115c:a1e0::/48"))

# Destinations that can never be an OpenBeast (tagged) node: a user's own
# devices are not tagged, and the internet is not the tailnet.
_USER_DST_PREFIXES = ("group:", "autogroup:member", "autogroup:self",
                      "autogroup:internet", "autogroup:owner", "autogroup:admin",
                      "autogroup:shared", "autogroup:nonroot")


def _ip_reaches(spec: str) -> Optional[bool]:
    """An IP, CIDR or range: does it cover any tailnet address? None when the
    text is not an address at all."""
    try:
        net = ipaddress.ip_network(spec, strict=False)
    except ValueError:
        if "-" in spec:                       # an IP range a-b
            lo, _, hi = spec.partition("-")
            try:
                a, b = ipaddress.ip_address(lo.strip()), ipaddress.ip_address(hi.strip())
            except ValueError:
                return None
            for t in TAILNET_NETS:
                if a.version == t.version and a <= t.broadcast_address and b >= t.network_address:
                    return True
            return False
        return None
    return any(net.version == t.version and net.overlaps(t) for t in TAILNET_NETS)


def _reaches(dst: str, tag: str, hosts: Dict[str, str], _depth: int = 0) -> bool:
    """Does destination `dst` include a node carrying `tag`?

    Fail-safe: an IP or CIDR inside (or covering) the tailnet range might be an
    OpenBeast node, so it counts as reaching every tag; a hosts alias is
    resolved and checked the same way; anything that cannot be classified
    offline (an ipset, an unknown alias, an unknown word) counts as reaching."""
    if dst == tag or dst == "*":
        return True
    if dst == "autogroup:tagged":
        return True
    if dst.startswith("tag:"):
        return False                          # another tag
    if dst.startswith(_USER_DST_PREFIXES) or "@" in dst:
        return False                          # user-owned (untagged) devices
    ip = _ip_reaches(dst)
    if ip is not None:
        return ip
    if dst in hosts and _depth < 4:
        return _reaches(str(hosts[dst]), tag, hosts, _depth + 1)
    return True                               # ipset:, unknown alias: cannot tell


def check(doc: dict, owner_group: str = "group:openbeast-owner") -> Report:
    rep = Report()
    groups = doc.get("groups") or {}
    tag_owners = doc.get("tagOwners") or {}
    postures = doc.get("postures") or {}
    hosts = doc.get("hosts") or {}
    owner_users = set(_as_list(groups.get(owner_group)))

    def is_owner(src: str) -> bool:
        return src == owner_group or src in owner_users

    # TP02 tags
    missing = [t for t in REQUIRED_TAGS if t not in tag_owners]
    if missing:
        rep.fail("TP02", "tagOwners does not define " + ", ".join(missing))
    else:
        rep.ok("TP02", "tag:openbeast-rig, -spark and -client are defined")
    if owner_group not in groups:
        rep.fail("TP02", f"{owner_group} is not defined in groups (the owner's devices)")
    elif not owner_users:
        rep.fail("TP02", f"{owner_group} is empty")
    for t in REQUIRED_TAGS:
        for o in _as_list(tag_owners.get(t)):
            if o in OPEN_SOURCES or o == "autogroup:member":
                rep.fail("TP02", f"{t} is ownable by {o}: anyone it covers can tag a node "
                                  f"and receive OpenBeast traffic")
            elif not (is_owner(o) or o in ("autogroup:admin", "autogroup:owner")):
                rep.warn("TP02", f"{t} is ownable by {o}, who is not {owner_group}")

    try:
        rules = collect_rules(doc)
    except (PolicyError, ValueError) as e:
        rep.fail("TP01", f"a rule does not parse: {e}")
        return rep

    tp03 = tp04 = tp05 = tp06 = True
    for r in rules:
        for tag in (TAG_RIG, TAG_SPARK, TAG_CLIENT):
            ports_to_tag: Optional[Set[int]] = set()
            hit = False
            for d, p in r.dsts:
                if _reaches(d, tag, hosts):
                    hit = True
                    if p is None or ports_to_tag is None:
                        ports_to_tag = None
                    else:
                        ports_to_tag |= p
            if not hit:
                continue
            # TP03: who opens the connection
            for s in r.srcs:
                bad = s in OPEN_SOURCES or _wide_cidr(s)
                if bad:
                    tp03 = False
                    rep.fail("TP03", f"{r.where}: source {s!r} reaches {tag}")
                elif s == "autogroup:member":
                    rep.warn("TP03", f"{r.where}: autogroup:member reaches {tag} — every member "
                                     f"of the tailnet, fine only on a one-person tailnet; "
                                     f"prefer {owner_group}")
                elif is_owner(s) or s in REQUIRED_TAGS:
                    pass
                elif s.startswith("autogroup:self"):
                    pass
                else:
                    tp03 = False
                    rep.fail("TP03", f"{r.where}: {s!r} is not the owner ({owner_group}) "
                                     f"and reaches {tag}")
            # TP04: which ports
            allowed = ALLOWED_PORTS[tag]
            if ports_to_tag is None:
                tp04 = False
                rep.fail("TP04", f"{r.where}: every port of {tag} is open; list the service ports")
                ports_to_tag = set(range(0, 65536))
            else:
                extra = sorted(ports_to_tag - allowed)
                if extra:
                    tp04 = False
                    rep.fail("TP04", f"{r.where}: {tag} port(s) {', '.join(map(str, extra))} are "
                                     f"not OpenBeast service ports"
                                     + (" (a headless client publishes nothing)" if tag == TAG_CLIENT else ""))
            # beast-diffusion has no accounts and no keys: the owner's devices
            # only, never a server (a Spark runs tool-using agents) or the client.
            if tag == TAG_RIG and ports_to_tag & DIFFUSION_PORTS:
                for s in r.srcs:
                    if s in REQUIRED_TAGS:
                        tp04 = False
                        rep.fail("TP04", f"{r.where}: {s} reaches beast-diffusion on {tag} "
                                         f"(:{', :'.join(map(str, sorted(ports_to_tag & DIFFUSION_PORTS)))}); "
                                         f"it has no keys, so only the owner's computers may")
            # TP05: :22
            if 22 in ports_to_tag:
                for s in r.srcs:
                    if s == TAG_SPARK and tag == TAG_RIG:
                        # A Spark runs den agents: ssh from it to the rig is
                        # the rig for a prompt-injected agent (rig_pull).
                        rep.warn("TP05", f"{r.where}: tag:openbeast-spark reaches "
                                         f"tag:openbeast-rig:22 — a den agent on a Spark "
                                         f"can ssh the rig; drop it, or restrict that key "
                                         f"on the rig to one forced read-only command "
                                         f"(restrict,from=,command=\"rrsync -ro <dir>\")")
                        continue
                    if s in (TAG_RIG, TAG_SPARK):
                        continue
                    if s == TAG_CLIENT:
                        tp05 = False
                        rep.fail("TP05", f"{r.where}: tag:openbeast-client reaches {tag}:22")
                        continue
                    if s in OPEN_SOURCES or _wide_cidr(s):
                        tp05 = False
                        continue      # already failed under TP03
                    if not r.postures:
                        tp05 = False
                        rep.fail("TP05", f"{r.where}: {s} reaches {tag}:22 with no srcPosture — "
                                         f"a phone signed in as {s} gets ssh")
                        continue
                    phones_out = True
                    for pname in r.postures:
                        conds = postures.get(pname)
                        if conds is None:
                            phones_out = False
                            rep.fail("TP05", f"{r.where}: srcPosture {pname} is not defined")
                        elif not posture_excludes_phones(_as_list(conds)):
                            phones_out = False
                            rep.fail("TP05", f"{r.where}: srcPosture {pname} does not exclude "
                                             f"iOS and Android, so a phone reaches {tag}:22")
                    if not phones_out:
                        tp05 = False
            # TP06: :8445
            if 8445 in ports_to_tag:
                for s in r.srcs:
                    if not (is_owner(s) or s == TAG_CLIENT or s == "autogroup:member"
                            or s in OPEN_SOURCES or _wide_cidr(s)):
                        tp06 = False
                        rep.fail("TP06", f"{r.where}: {s} reaches {tag}:8445 (beast-chat and the "
                                         f"den); only the owner and the headless client may")
    if tp03:
        rep.ok("TP03", "only the owner's devices and the OpenBeast tags reach OpenBeast hosts")
    if tp04:
        rep.ok("TP04", "only service ports are open to OpenBeast hosts")
    if tp05:
        rep.ok("TP05", ":22 is reachable only from the owner's computers and the servers; "
                       "phones are denied by posture")
    if tp06:
        rep.ok("TP06", ":8445 is reachable only from the owner and the headless client")

    # TP07 Tailscale SSH
    tp07 = True
    for i, s in enumerate(doc.get("ssh") or []):
        if not isinstance(s, dict):
            continue
        dsts = _as_list(s.get("dst"))
        for d in dsts:
            if d in (TAG_SPARK, "*", "autogroup:tagged"):
                tp07 = False
                rep.fail("TP07", f"ssh[{i}] targets {d}: Tailscale SSH must stay off on the Sparks "
                                 f"(it would take over :22)")
            elif d == TAG_RIG:
                rep.warn("TP07", f"ssh[{i}] targets {TAG_RIG}: Tailscale SSH on the rig takes over "
                                 f"its :22; plain sshd with keys is the documented path")
            elif d == TAG_CLIENT:
                rep.warn("TP07", f"ssh[{i}] targets {TAG_CLIENT}")
        if s.get("action") == "accept" and "autogroup:shared" in _as_list(s.get("src")):
            tp07 = False
            rep.fail("TP07", f"ssh[{i}] accepts autogroup:shared")
    if tp07:
        rep.ok("TP07", "no Tailscale SSH rule targets the Sparks")

    # TP08 Funnel
    tp08 = True
    for i, na in enumerate(doc.get("nodeAttrs") or []):
        if not isinstance(na, dict):
            continue
        attrs = [a.lower() for a in _as_list(na.get("attr"))]
        if any(a == "funnel" or a.startswith("funnel") for a in attrs):
            tp08 = False
            rep.fail("TP08", f"nodeAttrs[{i}] grants Funnel to {', '.join(_as_list(na.get('target')))}: "
                             f"OpenBeast services are tailnet-only")
    if tp08:
        rep.ok("TP08", "Funnel is off (no nodeAttrs grants it)")

    # TP09 tests
    tests = doc.get("tests") or []
    if not tests:
        rep.warn("TP09", "the policy has no tests; the template's tests catch a rule that "
                         "opens :22 to a phone before the console saves it")
    else:
        phone_test = any(isinstance(t, dict) and
                         str((t.get("srcPostureAttrs") or {}).get("node:os", "")).lower() in PHONE_OS
                         and any(str(x).endswith(":22") for x in _as_list(t.get("deny")))
                         for t in tests)
        if phone_test:
            rep.ok("TP09", f"{len(tests)} test(s), including a phone denied :22")
        else:
            rep.warn("TP09", f"{len(tests)} test(s), but none denies a phone :22")
    return rep


def run(path: str, owner_group: str) -> Tuple[int, Report]:
    rep = Report()
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        rep.fail("TP01", f"cannot read {path}: {e.strerror}")
        return 2, rep
    try:
        doc = load_policy(text)
    except PolicyError as e:
        rep.fail("TP01", str(e))
        return 2, rep
    rep.ok("TP01", "the policy parses (HuJSON)")
    try:
        sub = check(doc, owner_group)
    except Exception as e:  # a checker bug must still give doctor a row
        rep.fail("internal", f"the checker crashed on this policy: {type(e).__name__}: {e}")
        return 1, rep
    rep.rows.extend(sub.rows)
    return (1 if rep.failed else 0), rep


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Check a Tailscale policy against OpenBeast's rules, offline.")
    ap.add_argument("policy", help="the policy file (HuJSON)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--tsv", action="store_true",
                    help="one row per line: level<TAB>rule<TAB>message (doctor.sh reads this)")
    ap.add_argument("--quiet", action="store_true", help="only warnings and failures")
    ap.add_argument("--owner-group", default="group:openbeast-owner",
                    help="the group holding the owner's login (default group:openbeast-owner)")
    a = ap.parse_args(argv)
    code, rep = run(a.policy, a.owner_group)
    if a.json:
        print(json.dumps({"policy": a.policy, "exit": code,
                          "pass": rep.count("pass"), "warn": rep.count("warn"),
                          "fail": rep.count("fail"), "rows": rep.rows}, indent=2))
        return code
    if a.tsv:
        for r in rep.rows:
            msg = r["message"].replace("\t", " ").replace("\n", " ")
            print(f"{r['level']}\t{r['rule']}\t{msg}")
        return code
    mark = {"pass": "ok  ", "warn": "WARN", "fail": "FAIL"}
    for r in rep.rows:
        if a.quiet and r["level"] == "pass":
            continue
        print(f"{mark[r['level']]} {r['rule']}  {r['message']}")
    if not a.quiet:
        print(f"\n{rep.count('pass')} ok, {rep.count('warn')} warning(s), {rep.count('fail')} failure(s)")
    return code


if __name__ == "__main__":
    sys.exit(main())
