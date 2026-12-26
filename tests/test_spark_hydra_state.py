"""docs/SPARK_HYDRA.md "Current state" stays in step with the repo's records (review 2026-12-25, U021-20,
X07-1, U021-4): the runbook's Quickstart, day-2 commands and client examples kept calling
DeepSeek-V4.1-Flash-1017 the default for days after the default moved, and the gate's schema-pass
statement said 1 while the recipe file said 0. The page now states the serving facts once, in a table
at the top; this test pins that table to evals/boards/v5/board.json ("defaults", the spark-pair entry)
and to the default recipe's recipe.env, so a change to either fails here until the table follows.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "SPARK_HYDRA.md"
BOARD = ROOT / "evals" / "boards" / "v5" / "board.json"
RECIPE = ROOT / "recipes" / "deepseek-v41-flash-1214-derisked-exl3-2.9-tp2" / "recipe.env"


def _recipe(key: str) -> str:
    for ln in RECIPE.read_text().splitlines():
        m = re.match(rf"^{key}=('([^']*)'|(\S*))", ln)
        if m:
            return m.group(2) if m.group(2) is not None else m.group(3)
    raise AssertionError(f"{RECIPE}: no {key}")


def _state_rows() -> dict[str, list[str]]:
    text = DOC.read_text()
    m = re.search(r"^## Current state \((\d{4}-\d{2}-\d{2})\)\n(.*?)(?=^## )", text, re.S | re.M)
    assert m, "docs/SPARK_HYDRA.md has no '## Current state (<date>)' section"
    rows = {}
    for ln in m.group(2).splitlines():
        if ln.startswith("| ") and not ln.startswith("|---"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            rows[cells[0]] = cells[1:]
    return rows


def _spark_default_model() -> str:
    b = json.loads(BOARD.read_text())
    d = next(x for x in b["defaults"] if x["platform"] == "spark-pair")
    run = next(r for r in b["runs"] if r["id"] == d["run"])
    return run["model"]


def test_current_state_is_near_the_top():
    lines = DOC.read_text().splitlines()
    first_h2 = next(i for i, ln in enumerate(lines) if ln.startswith("## "))
    assert lines[first_h2].startswith("## Current state ("), lines[first_h2]
    assert first_h2 < 5, "the Current state table must come right after the title"


def test_default_model_matches_the_board_and_the_recipe():
    rows = _state_rows()
    cell = rows["Model (served id)"][0]
    assert cell.startswith(f"**{_spark_default_model()}**"), cell
    assert f"(`{_recipe('SERVED_NAME')}`)" in cell, cell
    assert "`beast-spark dsd`" in rows["Switch to it (spark-1)"][0]


def test_default_recipe_pin_unit_image_and_streams_match_recipe_env():
    rows = _state_rows()
    assert f"`{_recipe('IMAGE')}`" == rows["Image"][0]
    unit = _recipe("LAUNCHER").split(":", 1)[1]
    assert f"`{unit}`" in rows["User unit (spark-1)"][0]
    assert rows["Streams (`INFERENCE_SLOTS`, the gate's per-device cap)"][0] == _recipe("PARALLEL")
    assert rows["Context a conversation"][0].replace(",", "") == _recipe("CONTEXT")
    pin = re.search(r"@ ([0-9a-f]{7}) \((v[0-9.]+)\)", _recipe("TITLE"))
    assert pin, _recipe("TITLE")
    assert f"tag {pin.group(2)} (`{pin.group(1)}`)" in rows["Recipe"][0]


def test_schema_pass_statement_matches_recipe_env():
    rows = _state_rows()
    cell = rows["beast-gate's tool-schema pass"][0]
    v = _recipe("GATE_SCHEMA_COMPAT")
    assert v in ("0", "1")
    assert f"`GATE_SCHEMA_COMPAT={v}`" in cell, cell
    assert cell.startswith("off" if v == "0" else "on"), cell


def test_quickstart_names_the_default_unit_and_id():
    text = DOC.read_text()
    q = text[text.index("**(a) Everyday, on the deployed pair.**"):text.index("**(b) Use it from a client.**")]
    unit = _recipe("LAUNCHER").split(":", 1)[1]
    assert f"systemctl --user status {unit}" in q
    assert f"The model ID should be `{_recipe('SERVED_NAME')}` (the default)" in q
