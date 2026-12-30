"""README.md stays readable for a newcomer, and its hand-kept counts and release list stay true.

- No prose line of README.md runs past MAX_LINE characters. Generated <!-- v5-* --> blocks
  (evals/v5_board.py writes them) and table rows are exempt: a table row is one line by
  Markdown's rules. The v5 section once held single paragraphs of 12,000 characters of
  per-arm history before the board (review 2026-12-25, U001-10); that detail lives in
  docs/RESULTS.md now.
- The number of worked examples HANDBOOK.md and docs/ARCHITECTURE.md cite for beast-recipe is the number of recipes
  committed under recipes/ (it said seven while nine were committed), and docs/BEAST_RECIPE.md's
  table names every one of them.
- Every row of HANDBOOK.md's Releases table links a notes file that exists, and every
  docs/RELEASE_NOTES_*.md is listed there, so an offline install can read what each release
  shipped (v1.2.0 had only its GitHub release text until 2026-12-25).
"""

import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_LINE = 1500
BLOCK = re.compile(r"<!-- (v5-[a-z-]+):start -->.*?<!-- \1:end -->", re.S)
WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}


def read(rel: str) -> str:
    with open(os.path.join(REPO, rel), encoding="utf-8") as f:
        return f.read()


def long_prose_lines(text: str, limit: int = MAX_LINE) -> list:
    """(line number, length) of every prose line over `limit`, generated blocks blanked."""
    # keep line numbers: replace each generated block by as many newlines as it held
    text = BLOCK.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    out = []
    for n, line in enumerate(text.split("\n"), 1):
        if len(line) > limit and not line.lstrip().startswith("|"):
            out.append((n, len(line)))
    return out


def recipes() -> list:
    root = os.path.join(REPO, "recipes")
    return sorted(d for d in os.listdir(root) if os.path.isfile(os.path.join(root, d, "recipe.env")))


def test_readme_prose_lines_are_short():
    for name in ("README.md", "HANDBOOK.md"):
        assert long_prose_lines(read(name)) == [], name


def test_readme_keeps_the_quick_start_and_links_the_complete_handbook():
    readme = read("README.md")
    handbook = read("HANDBOOK.md")
    assert "](HANDBOOK.md)" in readme and "](README.md)" in handbook
    assert "](HANDBOOK.md#releases)" in readme
    assert "<!-- v5-" not in readme
    assert "](docs/RELEASE_NOTES_v" + read("VERSION").strip() + ".md)" in readme
    assert "](docs/BEAST_WATCH.md)" in readme
    assert readme.count("docs/images/beast-watch-overview.png") == 1
    diagram = re.search(r"```mermaid\n.*?\n```", handbook, re.S)
    assert diagram and diagram.group() in readme
    assert "<details>" in readme and readme.index("<details>") < readme.index(diagram.group()) < readme.index("</details>")


def test_the_line_check_skips_tables_and_generated_blocks():
    long = "x" * (MAX_LINE + 1)
    text = f"a\n| {long} |\n<!-- v5-board:start -->\n{long}\n<!-- v5-board:end -->\n{long}\n"
    assert long_prose_lines(text) == [(6, MAX_LINE + 1)]


def test_worked_example_count_matches_recipes():
    n = len(recipes())
    for name in ("HANDBOOK.md", "docs/ARCHITECTURE.md"):
        text = read(name)
        cited = re.findall(r"\b(" + "|".join(WORDS) + r"|\d+) worked examples\b", text, re.I)
        assert cited, f"{name} no longer cites a count of worked examples"
        for word in cited:
            assert (int(word) if word.isdigit() else WORDS[word.lower()]) == n, (name, word, n, recipes())


def test_beast_recipe_table_names_every_recipe():
    text = read("docs/BEAST_RECIPE.md")
    missing = [r for r in recipes() if f"| `{r}` |" not in text]
    assert missing == [], missing


def test_every_release_row_links_existing_notes():
    text = read("HANDBOOK.md")
    section = text.split("\n## Releases", 1)[1].split("\n## ", 1)[0]
    rows = [l for l in section.split("\n") if re.match(r"\| v\d+\.\d+\.\d+ \|", l)]
    assert rows, "no release rows found in HANDBOOK.md"
    for row in rows:
        ver = re.match(r"\| (v\d+\.\d+\.\d+) \|", row).group(1)
        m = re.search(r"\]\(docs/(RELEASE_NOTES_" + re.escape(ver) + r"\.md)\)", row)
        assert m, f"HANDBOOK.md release row {ver} links no notes file"
        assert os.path.isfile(os.path.join(REPO, "docs", m.group(1))), m.group(1)
    listed = {re.match(r"\| (v\d+\.\d+\.\d+) \|", r).group(1) for r in rows}
    files = {f[len("RELEASE_NOTES_"):-3] for f in os.listdir(os.path.join(REPO, "docs"))
             if re.fullmatch(r"RELEASE_NOTES_v\d+\.\d+\.\d+\.md", f)}
    assert files <= listed, sorted(files - listed)
