#!/usr/bin/env python3
"""Review 2026-10-27 — configure-webui.sh's no-models message.

When neither the inference endpoint nor WebUI lists a model, the message
must point at the real script (./scripts/configure-webui.sh), not at a
./configure-webui.sh that does not exist. The other fixes of that review's
configure-webui round were dropped in the merge e035291c, which kept only
what main still lacked.

Reuses the stub rig from tests/test_webui_default_admin.py (a copy of the
scripts, a private openbeast.conf, stub curl and docker); the assertion is on
the script's stdout.

Run: pytest tests/test_review1027_install.py
"""

import os

import test_webui_default_admin as _wda

REPO = _wda.REPO
rig = _wda.rig          # the stub-rig fixture, re-exported for pytest


def test_no_models_message_points_at_the_real_script(rig):
    # neither the inference endpoint nor WebUI lists a model
    rig.set_state(auth=False, admin_pw="admin", served=[], webui_models=[])
    p = rig.run("configure-webui.sh")
    assert p.returncode == 0, p.stderr
    assert "No models detected yet" in p.stdout
    assert "./scripts/configure-webui.sh" in p.stdout
    assert "Re-run ./configure-webui.sh" not in p.stdout
    assert "after first chat" not in p.stdout
    assert os.path.exists(os.path.join(REPO, "scripts", "configure-webui.sh"))
