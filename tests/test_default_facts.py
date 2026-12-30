"""The Spark default's served recipe, as README.md and AGENTS.md state it, matches the board.

board.json "defaults" (the spark-pair entry) is the record of which Mia 1214 recipe revision
the pair serves ("serves on Mia's two-Spark recipe vX.Y.Z since ..."). Hand-kept prose in
README.md and AGENTS.md drifted from it once (2026-12-24: v1.6.1 served while both files still
said the default "serves on" v1.5.2). Generated <!-- v5-* --> blocks are left to
tests/test_v5_board.py and `evals/v5_board.py --check`; this pins the prose around them.
"""

import json
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCK = re.compile(r"<!-- (v5-[a-z-]+):start -->.*?<!-- \1:end -->", re.S)
VER = r"v\d+\.\d+\.\d+"
# "serves on Mia's two-Spark recipe vX", "serves on Mia's 1214 recipe vX", "it serves on ... recipe vX"
SERVES_ON = re.compile(r"\bserves on Mia's (?:two-Spark |1214 )*recipe (" + VER + r")")
# "recipe vX (sha), the recipe the pair serves" in the present tense, without a closing date
PAIR_SERVES = re.compile(r"recipe (" + VER + r") \([0-9a-f]{7}\), the recipe the pair serves\b")


def served_recipe() -> str:
    with open(os.path.join(REPO, "evals", "boards", "v5", "board.json"), encoding="utf-8") as f:
        board = json.load(f)
    note = next(d for d in board["defaults"] if d["platform"] == "spark-pair")["note"]
    m = re.search(r"serves on Mia's two-Spark recipe (" + VER + r") since", note)
    assert m, "the spark-pair defaults note no longer names the served recipe"
    return m.group(1)


def prose(name: str) -> str:
    with open(os.path.join(REPO, name), encoding="utf-8") as f:
        return BLOCK.sub("", f.read())


def stale_claims(text: str, served: str) -> list:
    bad = []
    for rx in (SERVES_ON, PAIR_SERVES):
        for m in rx.finditer(text):
            if m.group(1) != served:
                line = text.count("\n", 0, m.start()) + 1
                bad.append(f"line ~{line}: {m.group(0)!r}")
    return bad


def test_board_names_a_served_recipe():
    assert re.fullmatch(VER, served_recipe())


def test_readme_and_agents_name_the_served_recipe():
    served = served_recipe()
    # docs/RESULTS.md holds the per-model notes README.md carried until 2026-12-25
    for name in ("README.md", "HANDBOOK.md", "AGENTS.md", "docs/RESULTS.md"):
        assert not stale_claims(prose(name), served), (name, served, stale_claims(prose(name), served))


def test_agents_intro_names_the_served_recipe():
    """The opening paragraph is what every agent reads first (AGENTS.md is auto-loaded)."""
    intro = prose("AGENTS.md").split("\n\n")[1]
    m = re.search(r"Mia's 1214 recipe (" + VER + r")", intro)
    assert m and m.group(1) == served_recipe(), intro[:400]


def test_the_check_catches_the_old_wording():
    old = ("it serves on Mia's two-Spark recipe v1.5.2, whose v5 reading is 65/71; "
           "Its T2 on Mia's recipe v1.5.2 (f8a3630), the recipe the pair serves, read 65/71")
    assert len(stale_claims(old, "v1.6.1")) == 2
    dated = ("it serves on Mia's two-Spark recipe v1.6.1 since 2026-12-24; recipe v1.5.2 (f8a3630), "
             "the recipe the pair served from 2026-12-20 to 2026-12-24")
    assert stale_claims(dated, "v1.6.1") == []
