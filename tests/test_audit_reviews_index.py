"""The sealed reviews index (evals/audit/reviews/INDEX.md, review U033-18).

Every review file is listed, every listed file exists, and every board row
id the index names is a run of the v5 board, so a new review cannot land
unmapped and a renamed row cannot leave a stale entry.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEWS = ROOT / "evals" / "audit" / "reviews"
INDEX = REVIEWS / "INDEX.md"
BOARD = ROOT / "evals" / "boards" / "v5" / "board.json"


def _index_text():
    return INDEX.read_text()


def test_every_review_file_is_in_the_index_and_every_link_exists():
    text = _index_text()
    linked = set(re.findall(r"\]\(([\w.-]+\.md)\)", text))
    on_disk = {p.name for p in REVIEWS.glob("*.md") if p.name != "INDEX.md"}
    assert on_disk - linked == set(), f"reviews missing from INDEX.md: {sorted(on_disk - linked)}"
    assert linked - on_disk == set(), f"INDEX.md links to missing files: {sorted(linked - on_disk)}"


def test_every_row_id_in_the_index_is_a_board_run():
    runs = {r["id"] for r in json.loads(BOARD.read_text())["runs"]}
    text = _index_text()
    table = text.split("## Board rows and their reviews", 1)[1].split("\n## ", 1)[0]
    ids = re.findall(r"^\| `([A-Za-z0-9-]+)` \|", table, re.M)
    assert ids, "the board-row table moved: update this test"
    assert set(ids) <= runs, f"INDEX.md names rows the board does not have: {sorted(set(ids) - runs)}"
    assert len(ids) == len(set(ids)), "a board row is listed twice in INDEX.md"
    # the list of rows without a review names board rows too
    none = text.split("with no sealed review file", 1)[1].split("\n## ", 1)[0]
    unreviewed = set(re.findall(r"`([A-Z][A-Za-z0-9-]+)`", none))
    assert unreviewed <= runs, f"unknown rows in the no-review list: {sorted(unreviewed - runs)}"
    assert not unreviewed & set(ids), "a row is both reviewed and unreviewed in INDEX.md"


def test_a_board_row_that_cites_a_review_is_in_the_index():
    ids = set(re.findall(r"^\| `([A-Za-z0-9-]+)` \|", _index_text(), re.M))
    citing = [r["id"] for r in json.loads(BOARD.read_text())["runs"]
              if "audit/reviews/" in json.dumps(r)]
    assert citing, "no board row cites a review any more: update this test"
    missing = [i for i in citing if i not in ids]
    assert not missing, f"board rows that cite a review but are not in INDEX.md: {missing}"
