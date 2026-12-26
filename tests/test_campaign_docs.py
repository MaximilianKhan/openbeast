"""docs/MODEL_CAMPAIGN.md keeps up with the campaign files.

Every arm in evals/campaigns/*.json must be named in the runbook, so a reader
who meets an arm id on the board (its `campaign_arm`) can find its flags. The
arm tables drifted once by 25 arms (review 2026-12-25, U019-10); this pins it.

And the runbook must never tell an operator to leave the Spark pair on the
rollback: the "after the last arm" step names `beast-spark dsd`, the default.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "MODEL_CAMPAIGN.md"
CAMPAIGNS = sorted((ROOT / "evals" / "campaigns").glob("*.json"))


def _arm_ids():
    for path in CAMPAIGNS:
        for arm in json.loads(path.read_text()).get("arms", []):
            yield path.name, arm["id"]


def test_campaign_files_exist():
    assert CAMPAIGNS, "no campaign files under evals/campaigns/"


def test_every_arm_is_named_in_the_runbook():
    doc = DOC.read_text()
    missing = [f"{name}: {aid}" for name, aid in _arm_ids()
               if not re.search(r"(?<![\w])" + re.escape(aid) + r"(?![\w])", doc)]
    assert not missing, ("arms with no mention in docs/MODEL_CAMPAIGN.md "
                         "(add a row to the arm tables in §5b): " + ", ".join(missing))


def test_after_the_last_arm_leaves_the_default_serving():
    doc = DOC.read_text()
    m = re.search(r"\*\*After the last arm.*?(?=\n- \[|\n## |\Z)", doc, re.S)
    assert m, "the 'After the last arm' step is gone from MODEL_CAMPAIGN.md"
    assert "beast-spark dsd" in m.group(0)
    # the step names the current default, not 1017, as what serves afterwards
    assert "1214-DERISKED" in m.group(0)
