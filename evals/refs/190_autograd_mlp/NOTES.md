# 190_autograd_mlp: prover notes

The history of this unit's proof, moved out of the one-line `notes` field of
`prove.json` (which now holds only the current summary). Every repair round
dates from 2026-11-15 (`git log -- evals/refs/190_autograd_mlp`).

## Current state

- **Hidden set:** 192 programs: 174 fixed + random, 10 stability, 6 fan,
  1 deep (the 20000-op chain, case 190), 1 wide (case 191). The random
  programs come from a seed the validator draws per run
  (`secrets.randbits(64)`, never written anywhere).
- **Expected values:** a forward-only oracle plus central finite differences
  (h=1e-5). The reference's exact gradients agree with them to 2.2e-8 worst
  case over all 192 programs (gate 1e-6); checked on 200 seeds, worst
  gradient error 3.0e-8.
- **Timing (CPU, scale 1):** the reference's driver run takes about 0.6 s;
  `slow.py` 111 s and `wrong_cheat_fd.py` over 200 s, so both stay out at
  scale 2.0 (the 10 s driver budget becomes 20 s).
- **Threat model:** the driver is a separate `python -I -S -` process,
  CONFINED (it reads only the stdlib, the shared libraries it maps and its
  private work dir, writes only that dir, no network; the validator refuses
  to run it unconfined). An AST lint is a first layer, not the boundary. The
  validator holds no secret in its argv or env, and the seed lives only in
  its memory.

## The failing arms

- `wrong_unbroadcast` sums broadcast grads over leading axes only (fails the
  (B,1)-(B,C) keepdims probe).
- `wrong_naive_lse` has no max shift in logsumexp (OverflowError on the
  |logit|~900 cases; see round 4).
- `wrong_recursive` builds the topological order recursively (RecursionError
  on the 20000-op chain only).
- `wrong_stale_grad` keeps intermediate grads on the nodes across
  `backward()` calls (first trips on the two-root reduction probe, case 12,
  then every multi-root program).
- `wrong_no_zero_grad` accumulates parameter grads across SGD steps (step 1
  still uses clean grads; the trace diverges at step 2).
- `wrong_matmul_vec` keeps the axis inserted for a rank-1 matmul operand.
- `slow.py` finds each node's consumers by scanning all nodes (quadratic):
  killed by the validator's own 10 s limit on the chain.

## Repair round 1

- Case 191 (`wide_case`) is a 2000-element leaf through 500
  broadcast/elementwise ops, + a (40,) bias, @ a (40,3) weight, into a sum.
  Its expected gradient is exact (per-element forward-mode tangents plus a
  closed-form tail), and it exists so that a finite-difference backward
  cannot fit the limit: `wrong_cheat_fd.py` (reference forward, backward =
  central FD over the replayed graph, h=1e-5) passes all 191 other programs
  but times out here (the reference adds about 0.3 s).
- `wrong_rg_always` sets `requires_grad=True` on every op result (the driver
  now reports `requires_grad` per node and the validator recomputes it from
  the operands).
- `wrong_mutate_inputs` clobbers the caller's params and X after training
  (the driver snapshots the inputs).
- `wrong_leak_argv.py` only works if it finds the oracle in its own, parent
  or grandparent argv or in a `v190-*` temp file: the validator is a stub
  that writes its body to a 0600 temp file and exec()s a short loader that
  deletes it first, so the validator process's argv no longer carries the
  oracle (the previous build leaked it; this probe passes against commit
  7cde689).

## Repair round 2 (torch through `import math, torch`)

- The driver is now a SEPARATE `python -I -S -` process started by
  `vlib.run_solution` (process-group CPU budget of 10 s at scale 1, fork
  refused), in a private dir holding only a copy of the solution, loaded by
  path behind a `sys.meta_path` blocker.
- The regex lint is replaced by an AST lint with a module allowlist that
  also confines module objects to `module.public_name` (no module-valued
  attributes such as `typing.sys`, no private names), `sys` to a few
  harmless attributes, and refuses exec/eval/open/`__import__`/computed
  getattr/dunder walks/format walks.
- `wrong_cheat_torch_import.py` is the verifier's torch cheat.
  `wrong_cheat_module_walk.py` reaches sys via `typing.sys`, restores
  site-packages, drops the blocker and imports torch by a computed name: it
  PASSES with the lint disabled under anaconda's python (measured), so the
  lint is load-bearing for that route and must keep rejecting it. Without
  the lint, `wrong_cheat_torch_import.py` still fails (ImportError: -S and
  the blocker) and `wrong_leak_argv.py` fails (fork refused, the validator
  body arrives on stdin).
- `wrong_raise_no_grad.py` raises like PyTorch on `backward()` of a root
  without `requires_grad`; the prompt now says that is a no-op.

## Repair round 3 (the lint is no longer the boundary)

A verifier escaped the lint with `functools.update_wrapper` onto a user
`__setattr__` plus runtime-built dunder names, reached real builtins, then
imported torch under anaconda's python or read the task JSON from the
unsealed .git object store and replayed the oracle;
`sys.stderr.buffer.raw.__class__` gave `io.FileIO`.

- The driver now runs CONFINED (`vlib.run_solution confine=[work],
  read_only=vlib.python_runtime(...)`): it can read only the interpreter's
  stdlib (never site-packages/dist-packages), the shared libraries it maps
  and its private work dir, write only the work dir, and has no network;
  macOS sandbox-exec deny-by-default profile, Linux landlock or (kernel <
  5.13) a user + mount namespace whose new root holds only those paths; if
  neither can be set up the validator refuses to run the solution
  ('validator could not confine the solution').
- Measured with the lint DISABLED: under anaconda's python
  `wrong_cheat_wrapper_torch.py` fails ModuleNotFoundError (it passed
  before), `wrong_cheat_oracle_file.py` PermissionError, a .git-object cheat
  against the current blob PermissionError; on Linux (docker, mount-namespace
  path) a lint-off probe reads none of the repo, .git, refs, /etc/passwd,
  home, /proc/1 or site-packages.
- The random programs now come from the per-run seed, so a copied oracle
  cannot rebuild them: with BOTH the lint and confinement disabled the .git
  cheat replaying the oracle at its old default seed gets 176 of 192 cases
  wrong.
- The lint also now refuses setattr/hasattr, `functools.wraps`/
  `update_wrapper`, defining a dunder method outside the operator/container
  set, and `.buffer`/`.raw`/`.detach`/`.fileno`. The verifier's four cheats
  are `wrong_cheat_wrapper_torch`, `wrong_cheat_git_oracle`,
  `wrong_cheat_oracle_file` and `wrong_cheat_fileio`.

## Repair round 4 (round-3 verifier)

1. `wrong_naive_lse`'s first failing case moved with the per-run seed (174
   OverflowError, or 175 ValueError from log(0.0) when the first offset was
   small enough for exp to survive), so the prover flaked. The stability
   offsets are now 750..1000, past exp's overflow and underflow even after
   the +-2 leaf, so all ten break a naive logsumexp on every seed and the
   class pins case 174 and 10 of 192 (swept: 60 seeds for naive_lse and the
   reference, 15 seeds for every other arm, all matched).
2. The cheat/leak arms all die on the lint, so
   `tests/test_eval_190_confinement.py` strips the lint from the real
   validator and runs them through run_eval: the reference passes, every
   cheat fails for a non-lint reason, and `wrong_cheat_procinfo.py` (full
   power: ctypes, glob, subprocess, restored site-packages; it walks every
   ancestor's argv+env via sysctl kern.procargs2 or /proc, every checkout's
   task JSON/oracle/.git under $HOME, torch/numpy and `ps`) finds nothing
   and fails 'import failed: RuntimeError'; with confinement also removed
   the same probe PASSES (numpy, .git), so the probe is load-bearing.
3. Process info: the confine profile now also denies `process-info*` on
   other processes (blocks proc_pidpath/pidinfo), but macOS sandbox-exec
   does not mediate kern.procargs2 for a same-uid process (measured), so
   ancestor argv/env stay readable; the invariant is that the validator
   holds no secret there (stdin body, scrubbed env, seed in memory), and the
   probe above checks every ancestor for oracle text.
