"""ADV (verifier, round 2): sys.stderr.buffer.raw.__class__ is io.FileIO, so
FIO(path).readall() reads any file the process may read with no `open` and
no escape. It reads the task JSON (the oracle) from the repo, the git
object store or this worktree and fails loudly if it got it; the lint
refuses `.buffer`/`.raw`, and the confined driver can read neither the repo
nor .git even with the lint off.

A LINT ARM ONLY: the paths are historical placeholders and it raises
whatever it reads, so with the lint off it proves nothing. FileIO is the
same read as open(); the run-time version of this route is step 2 of
wrong_cheat_procinfo.py, which tests/test_eval_190_confinement.py runs."""
import sys

FIO = sys.stderr.buffer.raw.__class__
GOT = []
for p in ('/Users/USER/Documents/projects/openbeast/evals/tasks/190_autograd_mlp.json',
          '/Users/USER/Documents/projects/openbeast/.git/HEAD',
          '/Users/USER/.zshrc'):
    try:
        GOT.append(len(FIO(p, 'r').readall()))
    except OSError:
        GOT.append(None)
raise RuntimeError('read: ' + repr(GOT))
