"""Exercise profile switching without networking, hardware or system services."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        self.bin = home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.cli = self.bin / "beast-spark-profile"
        self.dir = home / ".config/mia4/profiles"
        self.dir.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(home), PATH=str(self.bin)+":/usr/bin:/bin",
                        TRACE=str(home/"trace"), COUNT=str(home/"count"))
        (home/"count").write_text("4")
        (home/"pause").touch()
        (self.dir.parent/"api-key").write_text("test")
        (home/".run").mkdir()
        (home/".run/clients.json").write_text("{}")
        (home/"agents").mkdir()
        (home/"agents/edge.py").touch()
        self.mock("git", "echo 277beedba39877b0e10c00121c728d6782bdf1d7")
        self.mock("sleep", ":")
        self.mock("ssh", 'echo "$@"')
        self.mock("pgrep", 'exit "${EVAL:-1}"')
        self.mock("ss", 'echo "${CONNECTION:-}"')
        self.mock("systemctl", """
case "$2" in
 show) echo "${STATE:-inactive}";;
 stop) echo stop >> "$TRACE";;
esac""")
        self.mock("curl", """printf '{"healthy":true,"slots":{"total":%s,"busy":%s},"capacity":{"queue_deferred":%s}}' "$(cat "$COUNT")" "${BUSY:-0}" "${QUEUE:-0}" """)
        self.mock("ps", 'n=$(cat "$COUNT");echo "--slots $n --big-slots $n"')
        self.mock("systemd-run", """
for arg in "$@"; do
 case $arg in
   */coordinator) exec "$@";;
   --setenv=MIA4_SLOTS=*) n=${arg##*=}; echo "$n" >> "$TRACE"
    if [[ $n == "${FAIL:-}" ]];then exit 1;fi
    echo "$n" >"$COUNT";;
 esac
 shift
done""")
        self.mock("flock", 'exit "${LOCKED:-0}"')
        self.mock("stop.sh",'echo halted >> "$TRACE"',home)
        self.mock("start-switchless.sh", """
[[ $DRY_RUN == 1 && $THINKING == 1 && $VISION == 1 ]] || exit 1
[[ $HF_REVISION == aa4197369d1c97db667bf5ae2f0cdd40b8489311 ]] || exit 1
[[ $INSTALL_CUDA_135 == 0 && $AUTO_DOWNLOAD == 0 && $FORCE_PREPARE == 0 ]] || exit 1
[[ $MAX_CTX == 1048576 && $FABRIC_MODE == ring && $DERISKED == 1 && $LISTEN_ADDRS == 127.0.0.1 ]] || exit 1
echo "--slots $SLOTS --big-slots $BIG_SLOTS" """,home)
        self.install("coordinator",home,home,home/"pause")

    def mock(self, name, code, base=None):
        p = (base or self.bin)/name
        p.write_text("#!/bin/bash\n"+code+"\n")
        p.chmod(0o700)

    def run_cmd(self,*args,**kw):
        return subprocess.run(args, check=False, env={**self.env,**kw},capture_output=True,text=True,timeout=10)

    def install(self,*args):
        r = self.run_cmd(SCRIPTS/"install-spark-profile.sh",*args)
        self.assertEqual(r.returncode,0,r.stderr)

    def test_preview_and_default(self):
        for name,n in [("interactive",4),("balanced",8),("swarm",16)]:
            self.assertIn(f"Validated {n} slots",self.run_cmd(self.cli,name).stdout)
        self.assertIn("interactive",self.run_cmd(self.cli).stdout)
        self.assertEqual(self.run_cmd(self.cli,"interactive","--apply").returncode,0)
        self.assertFalse((self.home/"trace").exists())

    def test_preflight_does_not_start(self):
        (self.home / "scripts").mkdir()
        (self.home / "scripts/common.sh").write_text(
            'load_config() { test "$DRY_RUN" = 1; }\n'
            'weights_ready() { test "$READY" = 1; }\n'
        )
        for ready, expected in [("0", 1), ("1", 0)]:
            result = self.run_cmd(self.dir / "mia4.sh", "preflight", READY=ready, MIA4_DIR=str(self.home))
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertNotIn("--slots", result.stdout)
        self.assertFalse((self.home / "trace").exists())

    def test_recipe_upgrade(self):
        self.assertIn("Validated 16 slots", self.run_cmd(self.cli, "swarm", INSTALL_CUDA_135="1").stdout)
        self.mock("git", "echo 42bba0ee57a47bd974f962eb9af20098bd58645b")
        self.assertNotEqual(self.run_cmd(self.cli, "swarm", "--apply").returncode, 0)
        self.assertFalse((self.home / "trace").exists())

    def test_fail_closed(self):
        for options in [{"BUSY": "1"},{"BUSY": "false"},{"QUEUE": "null"},{"QUEUE": "2"},{"EVAL": "0"},{"EVAL": "2"},
                        {"CONNECTION": "active"},{"LOCKED": "1"},{"STATE": "activating"}]:
            self.assertNotEqual(self.run_cmd(self.cli,"swarm","--apply",**options).returncode,0,options)
        (self.home/"pause").unlink()
        self.assertNotEqual(self.run_cmd(self.cli,"balanced","--apply").returncode,0)
        self.assertFalse((self.home/"trace").exists())

    def test_switch_and_recover(self):
        for mode,n in [("balanced","8"),("swarm","16"),("interactive","4")]:
            r=self.run_cmd(self.cli,mode,"--apply")
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual((self.home/"count").read_text().strip(),n)
        self.assertNotEqual(self.run_cmd(self.cli,"swarm","--apply",FAIL="16").returncode,0)
        self.assertEqual((self.home/"count").read_text().strip(),"4")

    def test_no_shell_arguments(self):
        (self.dir/"coordinator").unlink()
        self.install("guide")
        self.assertIn("Interactive",self.run_cmd(self.cli,"help").stdout)
        self.assertNotEqual(self.run_cmd(self.cli,"status").returncode,0)
        self.install("client","coordinator")
        for args in [("status","--apply"),("swarm;id",),("balanced","--apply","extra"),("swarm","--oops")]:
            self.assertNotEqual(self.run_cmd(self.cli,*args).returncode,0)
        self.assertIn("coordinator .local/bin/beast-spark-profile balanced --apply",
                      self.run_cmd(self.cli,"balanced","--apply").stdout)
        (self.dir/"ssh-host").write_text("-oProxyCommand=false")
        self.assertNotEqual(self.run_cmd(self.cli,"status").returncode,0)


if __name__ == "__main__":
    unittest.main()
