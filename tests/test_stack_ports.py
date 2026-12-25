"""scripts/lib/stack_ports.py: the stack's loopback ports, read from
scripts/lib/conf.sh, and the deny list eval-netlock.sh and the integrity
scan use (review X03-1). No network, no root."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import stack_ports as SP  # noqa: E402


def _env(**extra):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("OPENBEAST_", "BEAST_VIDEO"))}
    e.update(extra)
    return e


def test_resolve_reads_conf_and_its_env_overrides():
    stack = {s["name"]: s for s in SP.resolve(str(ROOT), env=_env())}
    assert stack["tool_server"]["port"] == 3001 and stack["tool_server"]["cls"] == "service"
    assert stack["searxng"]["port"] == 8888 and stack["open_webui"]["port"] == 3000
    assert stack["gate"]["cls"] == "inference" and stack["llama"]["cls"] == "inference"
    moved = {s["name"]: s["port"] for s in SP.resolve(str(ROOT), env=_env(OPENBEAST_CHAT_PORT="3999"))}
    assert moved["chat"] == 3999


def test_resolve_refuses_without_conf(tmp_path):
    with pytest.raises(RuntimeError):
        SP.resolve(str(tmp_path))


STACK = [{"name": "tool_server", "cls": "service", "port": 3001},
         {"name": "searxng", "cls": "service", "port": 8888},
         {"name": "llama", "cls": "inference", "port": 8080},
         {"name": "gate", "cls": "inference", "port": 8091}]


def test_deny_exempts_the_model_port_and_refuses_a_service_as_model():
    assert SP.deny_ports(STACK, [8091]) == [3001, 8080, 8888]
    assert SP.deny_ports(STACK, [8080, 8091]) == [3001, 8888]
    with pytest.raises(SP.Collision, match="tool_server"):
        SP.deny_ports(STACK, [3001])
    with pytest.raises(SP.Collision, match="no model port"):
        SP.deny_ports(STACK, [])


def test_deny_refuses_a_unit_port_that_would_be_refused():
    with pytest.raises(SP.Collision, match="176_x.json"):
        SP.deny_ports(STACK, [8091], units={8080: ["176_x.json"]})
    assert SP.deny_ports(STACK, [8091], units={8000: ["176_x.json"]}) == [3001, 8080, 8888]


def test_the_v5_units_ports_never_collide_with_the_stack():
    units = SP.unit_ports(str(ROOT))
    assert 8000 in units                           # 176's fixture server default (found in its tarball)
    stack = SP.resolve(str(ROOT), env=_env())
    SP.deny_ports(stack, [8091], units=units)      # raises on a collision


def test_cli_deny_prints_the_list_and_fails_on_a_collision(capsys):
    assert SP.main(["deny", "--model-port", "8091"]) == 0
    ports = capsys.readouterr().out.split()
    assert "3001" in ports and "8091" not in ports
    assert SP.main(["deny", "--model-port", "8888"]) == 1
    assert "searxng" in capsys.readouterr().err
