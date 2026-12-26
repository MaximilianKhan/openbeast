# Language awareness for the harness — push-diagnostics + awareness packs (design, 2026-09-08)

> **Status (2026-11-19 review): PARTLY IMPLEMENTED.** Tier 1, push
> diagnostics, shipped as BEAST-ASSIST (#37, #50, #51) and is opt-in. Tier 3,
> the zig awareness pack, is in production for zig tasks (#58, #117). Pack v2
> is eval-only (#188, #190), and v3 is measured by the thinking-first campaign
> (#194, #197). Since then (2026-12-25): v3 is what production serves
> under the T2 agent profiles (§5.2's update), and OpenCode 2.x has no
> client-side LSP (§0's note). The held-out check: the v5 suite's
> three-unit held-out zig stratum is read per profile (§5.3, 2026-12-26),
> but it is underpowered and no sign test is claimed. The separate 20-unit
> held-out set below was never authored, by decision. Still open: every
> tier the notes below mark as design.

> **NAMING (locked by Max 2026-09-09): the shipped feature is BEAST-ASSIST** (`BEAST_ASSIST=1`, alias of `OPENBEAST_DIAGNOSTICS=1`); "push-diagnostics" remains the mechanism term in this doc. A/B rounds 1–2 + B-replicate verdict (2026-09-10): direction unanimous, magnitude within churn at n=2, harm excluded → ships default-OFF documented opt-in; Tier 3 is the next zig arm. Full record: research langaware journal.

> **Status 2026-09-30: Tier 3 (the zig awareness pack) read SHIP on a
> fresh, clean rerun (net +24, p < 0.0001, guard clean) and is in production
> for agents on zig tasks (#117, `LANG_PACK_CONTEXT=auto|off`). Held-out
> check unrun. The paragraph below is the original 2026-09-08 status.**
>
> **Status: Tier 1 BUILT (PR #37, merge held until the current eval era is
> banked — §6.2); A/B pending.** Everything else is design. The A/B
> experiment in §7 gates every build phase and is queued behind the
> 2026-09-08 Phase A′ results work. A 4-agent parallel adversarial review
> (security / eval-integrity+statistics / systems-with-measurements /
> product-scope) was applied 2026-09-08; §10 records the verdicts and
> every fold. The review DELETED the original Tier 2 (LSP sidecar) and
> rewrote the checker table with measured commands.

## 0. The one-paragraph version

Make language staleness *visible inside agent loops*: every
`write_file`/`edit_file` of a source file returns real toolchain
diagnostics in the tool result, pushed, never dependent on the model
remembering to verify (**Tier 1**); version-pinned stdlib digests
generated from the installed toolchains fix staleness *proactively*
(**Tier 3**). Interactive editing already has a better answer — opencode's
built-in client-side LSP, which needs only binaries installed (§8 step 0,
ungated, and honestly the largest user-visible win in this document).
This is not "LSP for models" — it is batch compiler feedback plus
knowledge injection; fluency comes from the model, currency from the
packs, and editor-grade LSP from opencode. Tier 1's effect is
**hypothesized**, not measured — measuring it is what §7 is for.

> **Since OpenCode 2.x (noted 2026-12-25):** OpenCode no longer runs
> language servers and ignores an `lsp` block in `opencode.json`, so the
> client-side LSP this plan calls the largest user-visible win does not
> exist any more. The interactive path is now `openbeast-lsp` (Serena, as MCP
> tools): [LSP_BRIDGE.md](LSP_BRIDGE.md). The LSP binaries of §8 step 0 serve
> that bridge.

## 1. Evidence — why this feature, why now

Measured 2026-09-08 (Phase A′ + paired analysis):

- **The Qwen3.6→3.8 capability gap is 100% zig.** Paired McNemar,
  champion vs 3.8-uncensored: zig 13–0 (p<0.001); the other 260 units
  3–4 (p=1.0, tie). Same-model rerun churn is large (23 discordant
  units/291) but symmetric — 13–0 is real signal.
- **The failures are stdlib drift, not missing knowledge.** Every zig
  unit 3.8 fails it solves in another language (`problem_solving` tied
  99.1). Recorded errors: `std.Io.Writer` moves, `ascii` member renames,
  `@intCast` inference changes — zig 0.16 churn postdating training data.
- **Access is not the gap — discipline is.** Agents already hold `bash`
  and the rig has zig/rustc/go/gcc on PATH; they fail anyway (local
  models don't reliably *choose* to verify; skills fire ~0% locally).
  **Push, don't pull** is the load-bearing principle.
- Honest scoping: the measurable effect concentrates in zig by
  construction — python (136 units, 47% of the suite) gets a checker no
  competent model trips (§3.2), and rust is nearly inert in the suite
  (5/31 discriminating). "Equal assistance" is equal in mechanism, not in
  expected substance, across languages.
- The zig battlefield in v5-fast: **30 measured zig units + 1 pinned
  assumed-failed** (`158_karatsuba_bytes_f`) — §7 measures all 31.

## 2. Design principles

1. **Push, not pull.** Diagnostics arrive in the write/edit result,
   unasked. No new tool the model must learn.
2. **Feedback (Tier 1), then knowledge (Tier 3).** Compilers report
   "no member named X" without naming the replacement — an error-loop fix
   for a rename cascade costs full agent iterations per guess and may not
   converge inside `max_iter` (§3.6 names this risk; §7 readout 6
   measures it). Packs answer once. Tier 1 ships first only because it is
   generic and half a day of work; §7 pre-commits Tier 3 as the *next
   scheduled arm* if Tier 1 closes less than half the gap.
3. **Equal assistance, honestly versioned.** Applies identically to every
   model; changes what the leaderboard measures (model+harness, as
   always); eras never silently mix (§6).
4. **The harness must never do the task.** Verbatim toolchain output on
   the model's own files only; no auto-repair; no validation awareness
   (§6.3).
5. **Zero VRAM.** CPU only, bounded RAM (§3.3).

## 3. Tier 1 — push-diagnostics

### 3.1 Mechanism

After a successful `write_file`/`edit_file` whose path matches a source
extension, run that language's checker and append the verdict:

```
Wrote 2311 bytes to /tmp/eval_crt/crt.zig
── diagnostics (zig) ───────────────────────────────
crt.zig:79:57: error: expected type '[]const u8', found '?[]u8'
── 1 error ─────────────────────────────────────────
```

Clean check appends one line: `diagnostics: OK (zig)`. No wall-time in
the appended text (nondeterministic tokens pollute transcript diffing and
A/B token accounting).

### 3.2 Checker table — MEASURED on the rig, mirrors validation flags

| ext | checker command | measured latency | notes |
|---|---|---|---|
| .zig | `zig build-exe -fno-emit-bin FILE` | 0.14–0.18 s | **The load-bearing row.** `ast-check` is AstGen-only — measured passing stale `std.io`/`std.ascii` code CLEAN; it cannot see the §1 failure class and would emit *active false assurance*. `build-obj -fno-emit-bin` is also invalid (lazy analysis skips unreferenced fns — measured rc=0 on a stale call). For files without `pub fn main`, fall back to `ast-check` (build-exe would emit a bogus missing-main error). Scratch `ZIG_GLOBAL_CACHE_DIR`. |
| .rs | `rustc --emit=metadata --out-dir <mkdtemp, removed after> FILE` | 0.011 s | NOT `-o /dev/null` (measured: rustc fails creating temp files in /dev → bogus error on every clean write). No `--edition` pin — the validator compiles default-edition; the checker must mirror validation flags or checker-OK/validator-fail confusion results (measured with edition-2021 async fn). Emit to scratch, never the eval dir. |
| .go | `go vet` on all sibling `*.go` in the file's dir | 0.025 s | Works module-less in file mode (measured — the "go.mod not found" failure is dir-mode only). Sibling globbing avoids false `undefined:` on multi-file packages. Env-hardened: `GOTOOLCHAIN=local GOPROXY=off GOFLAGS=-mod=readonly CGO_ENABLED=0` (§3.3). |
| .c | `gcc -fsyntax-only -std=c11 -Wall -Wextra -I<filedir> FILE` | 0.005 s | Flags mirror validation; `-I` for fixture headers (none in the suite today; free-agent robustness). |
| .cpp | `g++ -fsyntax-only -std=c++17 -Wall -Wextra -I<filedir> FILE` | 0.077 s | Mirrors validation. |
| .py | `python3 -I -m py_compile FILE` | 0.024 s | `-I` (isolated) is a security requirement, not style (§3.3). Syntax-only — near-vacuous for the suite's majority language; upgrade path: pyflakes (tiny dep) for undefined-name detection if the OK signal should mean something for python. |
| .sh | `shellcheck -S warning FILE` | 0.004 s | |

Single dict in `tools.py`; missing toolchain ⇒ append nothing (never an
error). **Mandatory fixture tests per language (§8): a stale-stdlib file
(not merely a syntax-error file) MUST produce a diagnostic** — this is
the test that would have caught the ast-check blindness at review time
instead of after a dead A/B.

### 3.3 Execution safety (security review applied — all mandatory)

- **Shell injection:** `run_reaped` is `shell=True` with a
  model-controlled path (`write_file` accepts arbitrary paths). Every
  interpolated path is `shlex.quote()`d (or `run_reaped` grows list-argv
  support). Not implementation detail — a spec requirement.
- **Sandbox parity:** checkers run with `env=_scrubbed_env()` and under
  `OPENBEAST_BASH_WRAPPER` when set. Without this, the checker is a
  clean escape from Sandlock carrying unscrubbed secrets.
- **Honest filesystem claim:** compiler include/import resolution
  (`#include "/any/path"`, `include_str!`, `#[path]`) reads whatever it
  reaches *with the harness's privileges* and quotes contents into
  diagnostics. Today the model can `read_file` those paths anyway; under
  a future sandbox the wrapper (above) is what keeps the checker from
  becoming a read proxy. The original draft's "no new filesystem
  surface" claim was false and is retracted.
- **Go execution channels closed:** `GOTOOLCHAIN=local` (a model-written
  `go.mod` `toolchain` directive otherwise *downloads and executes* a
  different toolchain), `GOPROXY=off` (no network), `CGO_ENABLED=0`.
- **Python:** `-I` — bare `python3 -m py_compile` executes `.pth` files
  from user site-packages at startup (model-writable, outside the bash
  wrapper). "py_compile doesn't execute code" is only true in isolated
  mode.
- **Resource bounds:** checkers get their own `RLIMIT_AS` (2–4 GB) and
  `RLIMIT_CPU`, not the 32 GB child default — 4 parallel agents ×
  pathological input × 10 s runway is otherwise the 2026-07-07 OOM class
  again. Per-language concurrency cap so `--jobs N` checkers can't sum
  past a RAM budget. *As built:* the cap (`_DIAG_SLOTS`, 2) is per
  PROCESS, not per language or per rig — every runner is its own process,
  so `--jobs N` runs up to N checkers and the bound is N × the 4 GiB
  `RLIMIT_AS`. 10 s hard timeout; timeout/crash ⇒
  `diagnostics: unavailable (<reason>)`, never a failed write.
- Output cap: first 30 lines / 2 KB.

### 3.4 Cache-key rule (do not skip)

Assisted and unassisted rows must never mix. Editing `tools.py` changes
the context hash (separates code eras automatically); the env toggle
does not, so the cache key gains a diag component with these properties:
- **Omitted entirely when diagnostics are off** — off-keys keep the
  legacy shape, or every banked row (incl. today's A′ rows) becomes
  unreachable and the §7 off-arms die.
- When on: `diag1-<toolchain-fingerprint>` — a short hash of the checker
  table's toolchain versions (zig 0.16.0 vs 0.16.1 produce different
  diagnostics → different trajectories; a boolean under-keys).
- The flag is derived ONCE in `run_eval` and exported explicitly into
  the agent subprocess env — key and behavior must come from the same
  read, or they can disagree.
- Tests: cache-key separation test AND a legacy-key compatibility test.

### 3.4.1 diag2 bundle (2026-09-11, roadmap R3) — era `diag2-<fp>`

Four formatting fixes to the zig verdict, shipped as ONE era so they
spend one cache invalidation, not four (`agents/tools.py`
`_diag_format` and helpers; pure parsers, tested without zig):

1. **Reference-trace strip** (`_zig_compact`): the `referenced by:`
   block + std/start.zig shim frames were **56.8% of the failing-write
   payload** (measured on `tests/fixtures/zig/stale_*.zig`, 5110 → 2209
   bytes). `note:` lines that carry declared-here / parameter /
   signature information are KEPT — `note: function declared here` +
   the `pub fn append(self: *Self, gpa: Allocator, item: T)` line is
   the most useful thing zig prints for the stale-API class.
2. **Did-you-mean** for unknown-member errors (`no member named 'X'`,
   `root source file struct 'm' has no member named 'X'`, `no field or
   member function named 'X' in 'T'`): ≤3 candidates from the
   **installed** stdlib only (`zig env` std_dir, `pub fn`/`pub const`
   names of the resolved module/container; the checked file for its own
   structs). Hybrid matcher: exact-ci > camelCase-stem prefix >
   substring > token overlap > difflib — difflib alone misses
   trimRight→trimEnd. Precision gate: nothing is emitted unless the lead
   is a strong tier (a wrong suggestion sends a 27B model chasing).
   zig-only; rustc/gcc/shellcheck self-suggest.
3. **Curated fix-hint table** (`_ZIG_FIX_HINTS`, 5 rows): ArrayList
   `.init`→`.empty`, allocator-first arity, `std.io`/`std.fs.File`→
   `std.Io.File` + `main(init: std.process.Init)` / `init.io`,
   `File.writer(io, &buf)` + `.interface`, stdin `takeDelimiterExclusive`.
   Every row verified on zig 0.16.0: the old form fails
   (`stale_*.zig`) and the hinted form compiles (`fixed_*.zig`) — the
   test suite re-runs that verification whenever zig is installed.
   ≤2 hints per block; hints are budgeted BEFORE the body so truncation
   can never eat the remedy (the banked NTT failure of the 09-10 A/B).
4. **Anchored error count** in the footer: zig/gcc `^\S+:\d+:\d+:\s+error:`
   (per-language anchors for rustc/python/go/shellcheck, which never
   print that shape); `12 errors (3 shown)` when truncated, `3 errors`
   otherwise, `warnings` on rc=0 with output, `errors (rc=N)` when a
   non-zero exit carries no parsable error line.

Caps unchanged (30 lines / 2 KB for body + extras together). Safety
properties unchanged (sandbox wrapper, scrubbed env, AS limit, slots,
broken checker never fails a write). Rows produced under `diag1-` do
not mix with `diag2-` rows.

### 3.5 Toggle & rollback

Pre-gate the feature ships **default OFF** — `OPENBEAST_DIAGNOSTICS=1`
opts in (this is what the A/B's on-arms set). Only after §7 passes does
the default flip to on, with `=0` as the kill switch. Stamped into
provenance (§6.1) and the cache key (§3.4).

### 3.6 Cost model & known risks

Latency: ≤0.2 s typical, worst measured 0.18 s — noise against
multi-minute generations; §7 gates on measured p95 anyway. Token cost:
~100–600 prompt tokens per failed check. **Non-convergence risk:** a
compiler names what's wrong, not what's right; a stale-API cascade under
Tier 1 is guess-and-check where each guess is a full iteration on a
2×-verbose model — it may not converge inside `max_iter`. §7 readout 6
measures iterations-to-fix so thrash is visible, and Tier 3 is the
pre-committed answer if it thrashes.

## 4. Tier 2 — LSP sidecar: DELETED (parking note)

The adversarial review removed this tier; the note stays so it isn't
re-invented:
- Warm LSP servers serve an *editor's* <100 ms budget; an agent loop has
  none — richer diagnostics = swap the Tier 1 command, no daemon needed.
- The pull half (hover/signature tools) contradicts §1's own evidence
  (models don't call optional tools), and cannot fix staleness: hover on
  a removed symbol returns nothing; discovering the new name is
  knowledge = Tier 3.
- Measured/verified besides: pacman zls is 0.15.1 vs rig zig 0.16.0
  (version-locked pair), zls publishes ast-check-grade diagnostics
  (WEAKER than fixed Tier 1), rust-analyzer executes model-written
  `build.rs`/proc-macros on load by default, and single-file /tmp
  fixtures give an LSP nothing cross-file to be richer about.
- If ever revisited: the security review's config table is mandatory
  (build-script/proc-macro execution off, realpath+commonpath path
  allowlist, pinned workspace roots, guest key rejected for
  file-tool-class endpoints).

The LSP *binaries* still install in §8 step 0 — their honest customer is
opencode's client-side LSP, not the harness. (2026-12-25: OpenCode 2.x has
none; their customer is now `openbeast-lsp`, [LSP_BRIDGE.md](LSP_BRIDGE.md).)

## 5. Tier 3 — awareness packs (proactive staleness fix)

Version-pinned digests injected into the agent system prompt for the
task's target language. Corrected per review:

- **Sources that actually exist** (the draft's didn't): zig — parse
  `$ZIG/lib/std/*.zig` directly (zig 0.16 has no std-docs JSON mode;
  the doc server is HTML+wasm); go — `go list std` + per-package
  `go doc`; rust — stable rustdoc JSON does not exist (nightly-only),
  parse `rustc --print` surfaces or ship curated signatures.
- **Scope = the observed-failure surface, not "what moved."** "What
  moved" requires the old surface or changelog curation — human work
  wearing a generator's costume (zig 0.15→0.16 I/O rework alone exceeds
  any 2,000-token budget). The pack is: top-N current symbols with
  signatures for the failure-prone areas (zig: Io/Writer plumbing,
  ascii, casts), ≤2,000 tokens, fully derivable ⇒ checksum-pinnable.
  Anything requiring curation is named as curated, owned, and NOT
  checksum-pinned as if generated.
- Injection edits `runner.py` ⇒ full cache-era break — Tier 3 ships in
  its own era bump, never piggybacked. Own zig-only mini-A/B.
- **In-sample caveat (2026-09-29 review, research-stats-3).** The curated
  section (1) of `agents/packs/zig-0.16.md` was written against zig
  failures seen on the v5-fast units, and the mini-A/B scored it on those
  same 30 units. Of the 31 zig variants in the suite, 30 are in the pin;
  the 31st, `158_karatsuba_bytes_f`, is `assumed_failed`. No held-out set
  exists, so any Tier-3 effect is an **in-sample** estimate. The bullets are
  generic, compiler-verified 0.15→0.16 migration facts rather than
  prompt-specific idioms, which limits the inflation but does not remove it.
  **Held-out check** (proposed, not run; do it before claiming the effect
  generalizes, and before any further pack edit):
  1. *Units.* 20 NEW zig tasks, authored with `eval-task-author`. The author
     does not read the pack and does not see which v5-fast units fail. Match
     the v5-fast zig difficulty mix (8/13/9 easy/medium/hard → ≈ 5/9/6 of 20). Each task
     needs its own grader and fixed inputs. Freeze them as
     `evals/suites/zig-heldout.json`, sha-pinned, committed BEFORE the next
     pack change. Also add `158_karatsuba_bytes_f`.
  2. *Firewall.* Held-out failures are logged, never mined: no pack edit may
     cite a held-out unit. If one ever does, the set is burned and a new
     one is authored.
  3. *Design.* Same P0/P1 contrast, 2 fresh replicates each (all
     `--no-cache`), diag OFF, rb 20480. Run it single-slot if the budget
     allows (see §7 churn). Otherwise size it for the measured ~30% churn.
  4. *Pre-registered readout.* One-sided exact sign test on the pooled
     discordant pairs, P1 > P0, α = 0.05, plus the net and a per-unit list.
     At ~30% churn, 2×21 units carry about 12 null discordants, so this
     detects roughly the in-sample effect size (+5 net per 30 units) and
     not much less. Treat it as a direction-and-magnitude check, not a
     precision estimate.
  About 1.5 GPU-h at `--jobs 4`. It can ride along with the Tier-3 rerun as
  `EXTRA_UNITS`.

  *Later (2026-12-26):* this set was not authored. The v5 suite carries the
  held-out contrast instead, as a three-unit `heldout` stratum read in each
  profile's L1-L0 contrast. The set and the single-slot churn floor stay in
  the GPU backlog Max parked on 2026-10-09 (`docs/TODO.md`, "GPU BACKLOG").
  What the profiles measured is in §5.3.

**Built 2026-09-11 (zig pack, PR feat/zig-awareness-pack) — then opt-in
`BEAST_PACKS=1` / `OPENBEAST_PACKS=1` / `--packs`, default OFF, not yet
A/B'd.** (Since v1.7.0, after the Tier-3 SHIP on 2026-09-30, production
serves it by default: `LANG_PACK_CONTEXT=auto`, agents on zig tasks only;
`BEAST_PACKS` / `--packs` remains the eval arm.) Composition of `agents/packs/zig-0.16.md` (7,880 bytes ≈ 1,970
tokens at 4 chars/token, budget 2,000):
- **(1) CURATED rename/idiom map, ≈1,160 tokens, 17 bullets** — main/Io
  plumbing (`std.process.Init`, `std.Io.File.Writer/Reader.init(.stdout()/
  .stdin(), io, &buf)`, `takeDelimiter`, `Io.Dir.cwd()`, args, Clock/random),
  ArrayList managed→unmanaged (`.empty`, `append(gpa, x)`, `deinit(gpa)`,
  `toOwnedSlice(gpa)`, `pop() ?T`, `Writer.Allocating`, `array_list.Managed`
  still exists), PriorityQueue `.empty`/`push(gpa, x)`, and the removed-helper
  class (`math.abs/min/max` → builtins, `mem.trimRight/tokenize/split/copy/set`,
  `sort.sort`, `fmt.format/formatIntBuf/fmtSliceHexLower`, 1-arg casts,
  `GeneralPurposeAllocator` → `DebugAllocator`, `os.exit`, `ascii.isAlpha/
  isSpace`). Every bullet is backed by `tests/fixtures/zig016/` (39 OLD
  fixtures that FAIL + 35 NEW fixtures that COMPILE under `zig build-exe
  -fno-emit-bin` on zig 0.16.0, one stale idiom per OLD fixture; manifest
  `MANIFEST.json` cross-checks pack text ↔ fixtures both ways; the test
  suite re-runs the compiles whenever zig is installed). Dated, NOT
  checksum-pinned. Findings that corrected the roadmap's assumptions:
  `std.io` and `std.fs.File`/`std.fs.cwd()` are gone outright (the 0.15
  `std.fs.File.stdout().writer(&buf)` idiom is itself stale), every I/O
  call needs an `Io` (`init.io` or `Io.Threaded.global_single_threaded.io()`),
  `std.time.*`/`Thread.sleep`/`crypto.random` are gone (→ `Io.Clock`,
  `io.sleep`, `io.random`), PriorityQueue went unmanaged with `push`/`pop`,
  the old 4-arg `format` method still compiles (so it is NOT listed as a
  break; the `{f}` form is shown as the current idiom), and
  AutoHashMap/StringHashMap are still managed.
- **(2) GENERATED signature digest, ≈810 tokens, 35 lines** —
  `agents/packs/gen_zig_pack.py` parses the INSTALLED stdlib (`zig env`
  lib_dir: `Io/Writer.zig, Io/Reader.zig, Io/File.zig, Io/Dir.zig,
  array_list.zig, ascii.zig, fmt.zig, mem.zig, math.zig`; `fs/File.zig`
  does not exist in 0.16), ranks `pub fn`s by in-tree qualified reference
  count, weighted round-robin across areas, "signature → one-line usage"
  format, fitted to the remaining budget. Header stamps `zig 0.16.0` and
  `sha256(digest)`; deterministic (`--check` = exit 0 when the committed
  file matches a regeneration; tested).
- **Injection:** `run_eval` annotates units whose language has a pack
  (zig only) with `_context_file` → runner `--context-file` → the pack
  lands in the system prompt as the delimited "Background context" block
  starting `=== Language notes: zig 0.16 ===`. Zero `runner.py` edits, so
  the context hash is untouched; non-zig units are byte-identical.
- **Era/provenance:** cache component `pack1-<sha8 of the pack bytes>`,
  TASK-SCOPED (only packed units carry it; unpacked units keep sharing the
  base era). Results `harness.packs = {zig: sha8}` + `packs_component`;
  rows are experiment rows (leaderboard-ineligible like diag/greedy).
  Drift-abort at run start: stamped digest sha ≠ bytes, or installed
  `zig version` ≠ pack version ⇒ `SystemExit`. `iterations` is now
  recorded per row (co-primary readout).
- **Mini-A/B (ran 2026-09-17; rerun fresh 2026-09-30, ~7 GPU-h):**
  `scratch/tier3_zig_ab.sh` — greedy, diag OFF, rb 20480, `--jobs 4`, the 30
  zig units of v5-fast derived at script time; cells P0a/P1a/P0b(--no-cache)/
  P1b(--no-cache) on Qwen3.8-27B-Uncensored Q5 + champion C0/C1 guard.
  `scratch/tier3_verdict.py` — pooled-replicate McNemar (R1), tokens- and
  iterations-to-fix (R2), champion guard (R3), P1-only pass audit list
  (R4), Clause-1 ship rule `net ≥ 7 ∧ p < 0.05 ∧ guard clean` printed as a
  `VERDICT:` line. Stop after this arm regardless (Clause 2).
- **Ran 2026-09-17: read SHIP (+13, p = 0.019). RE-AUDITED 2026-09-29:
  NO-SHIP on clean rows (+10, p = 0.064).** Eleven treated-model rows were
  banked while llama-server was dead ("Connection error." on every
  remaining iteration, exit 0). Seven of them are P0a rows the 09-15 cache
  replayed. Ten champion C1 rows died on fork/thread EAGAIN. The verdict is
  unresolved, not refuted. Keeping the one row that lost only 2 iterations
  (62_crt_f) gives +11 at p = 0.043. The champion guard's negative
  direction was mostly EAGAIN: 6/13 raw, 4/1 clean. The fresh rerun ran
  2026-09-30 after the NPROC and connection-error fixes merged (below). Record:
  `scratch/tier3-verdict-reaudit-2026-09-29.txt`.
- **FRESH rerun 2026-09-30 (era `b5596c660b5ab819`, every cell
  `--no-cache`, 0 infrastructure rows; 2 passing rows hit the wall timeout
  after their solutions were on disk, corrected in #119): SHIP — net +24
  (26/2, p < 0.0001; net +23 without the timed-out rescue)**;
  champion guard clean and positive (23 → 28/30). Record:
  `scratch/tier3-verdict-fresh-20260930.txt`.
- **In production since 2026-09-30, both models.** Agents on zig tasks get
  the measured pack through the measured channel: `agents/lang/pack_context.py`
  hands the runner `--context-file agents/packs/zig-0.16.md` from
  `start_agent`/`start_skill_agent`, beast-chat agents, `agent.sh` and
  `client.sh agent` (switch: `LANG_PACK_CONTEXT=auto|off`). Only the exact
  measured bytes are served (sha pinned, same drift check as run_eval, which
  now shares it), never under eval, and never into Open WebUI chats or
  opencode — the pack was not measured there. **Caveat: in-sample** — the pack
  was written against these units' failures; the held-out check above was
  never run as designed (the v5 stratum's reading is §5.3).

### 5.1 Pack v2 + the host pack (2026-11-16) — BUILDING, unmeasured

Evidence: a per-language failure taxonomy of GLM-5.3-Flash's v5 runs on
2026-11-16 (L0, L12, arms A and B; 153 failed units, every compiler error
quoted per unit). Two findings drive this section:

1. **Only zig fails for lack of knowledge.** Rust, Go, C, C++ and Python
   failures are algorithm or process. So the language-pack work stays zig;
   nothing here adds a pack for another language.
2. **Host friction cost about 95 turns**, more than every non-zig knowledge
   error combined: `nproc` and `/proc/cpuinfo` (absent on macOS), `cat -A`,
   `grep -P`, `timeout`, `/usr/bin/time -v`, BSD `sed -i`,
   `pthread_barrier_t`, `sysctlbyname`/`sysconf` without their headers.
   runner v2's `platform_line()` names the OS and three of these on Darwin.

**Zig pack v2** (`agents/packs/zig-0.16-v2.md` @`ed18f83e`, 1,959 tokens
of the 2,000 budget; eval-only, see "Two files" below). The v1 pack did not cover what the v5 zig runs hit.
Five curated bullets now do, each verified by fixtures in
`tests/fixtures/zig016/`: OLD files that fail under zig 0.16.0 and a NEW
file that compiles. OLD fixtures now also pin the error they must produce
(manifest `expect`, `test_old_fixtures_fail_with_the_expected_error`):

| Entry | Error the OLD fixture pins (occurrences in the 52 v5 zig transcripts) | The 0.16 form |
|---|---|---|
| `thread_spawn` | `expected type 'Thread.SpawnConfig', found 'mem.Allocator'` (2); `expected a tuple` (9) | `std.Thread.spawn(.{}, f, .{ ctx, i })`; `std.Thread.getCpuCount()` |
| `thread_sync` | `'Thread' has no member named 'ResetEvent'` (2) / `'Mutex'` | `std.Io.Event = .unset`, `ev.set(io)`, `try ev.wait(io)`; `std.Io.Mutex = .init`, `lock(io)`/`unlock(io)` |
| `io_arity` | `no member function named 'writeAll' in 'Io.File'` (3), `'openFileIo'` (1), `expected 0 argument(s), found 1` (stdin(io)), `member function expected 2 argument(s), found 1` (reader(&buf), 9) | `f.writeStreamingAll(io, bytes)`, `dir.openFile(io, p, .{})`, `.stdin()`, `f.reader(io, &buf)` |
| `syntax` | `expected parameter list, found ';'` (`@std`); `expected '(', found 'an identifier'` (23) | `@import("std")`; `while (c) : (i += 1)` |
| `lint` | `unused local constant`, `local variable is never mutated`, `pointless discard` (21), `name shadows primitive 'i0'` (9 with `i2`) | delete it / `const` / drop the `_ =` / rename |

`std.Thread.ResetEvent` has no direct replacement in `std.Thread` in 0.16:
`lib/std/Thread.zig` has no `ResetEvent`, `Mutex` or `Condition`, and its
own tests use `std.Io.Event`. The pack says that. To make room, the
generated digest went from 35 lines to 18; `gen_zig_pack.py` fits it to
whatever the curated section leaves. That section is the one the plan drops
first. The budget did not move. `claims/zig-0.16.json` (20 claims) and the
zig escalation index (53 OLD fixtures, the same 3 silent) are regenerated.

**Two files: v1 serves production, v2 is an eval variant.** #188 first
replaced `zig-0.16.md` with the v2 bytes. Because `MEASURED_SHA256` still
named v1, production then served no zig pack at all (`doctor.sh`: "zig pack:
NOT SERVED"). The follow-up restored the measured v1 bytes
(`agents/packs/zig-0.16.md` @`5cdf4b64`, `PACK_FILES`, what production
serves) and put v2 beside it as `agents/packs/zig-0.16-v2.md`.
`pack_context.PACK_VARIANTS` maps `v1` → `PACK_FILES` and
`v2` → `zig-0.16-v2.md`. Production never reads that map.

**The switch: `OPENBEAST_PACK_VARIANT=v1|v2`** (default `v1`), read by
`run_eval.packs_flag`. An unknown name aborts the run. The chosen file's
bytes go into `pack1-<sha8>`, so v1 and v2 rows can never share a cache
key. The results header records it as `harness.pack_variant`. Both files
pass the drift check, the budget and `gen_zig_pack.py --check` (v2 with
`--pack agents/packs/zig-0.16-v2.md`). The fixture manifest is checked
against v2, the superset; every v1 bullet still hits a manifest entry.
`agents/lang/packs.py` keeps serving `zig-0.16.md`: it reads `0.16-v2` as
a prerelease stamp, and a test pins that.

**An eval arm measuring v2 + the host pack:**
`BEAST_PACKS=1 OPENBEAST_PACK_VARIANT=v2` (e.g.
`BEAST_PACKS=1 OPENBEAST_PACK_VARIANT=v2 python3 evals/run_eval.py --suite v5 ...`).
`BEAST_PACKS=1` alone measures v1 + the host pack.

**The host pack** (`agents/lang/host_pack.py`). It holds facts about the
tool host, each from a probe that RAN: a command that failed, or a 3-line C
file that did not compile through the host's own `cc`/`c++`. A remedy that
names another tool (perl, sysctl, getconf) is offered only when that tool
probed too. A GNU/glibc host renders nothing, and an empty pack is not
delivered. BSD sed is probed but not rendered on Darwin, because the
platform line already says it. On the Mac harness host it is 232 tokens
(budget about 400). `python3 agents/lang/host_pack.py --facts` shows each
probe's evidence.

**Wiring.** `BEAST_PACKS=1` / `--packs` now means language pack + host pack.
`packs_flag` probes once per run, and EVERY unit gets the host pack through
the same `--context-file`. A zig unit gets one file: the zig pack, then the
host pack. Both are written content-addressed under
`~/.cache/openbeast/host-pack` (`OPENBEAST_HOST_PACK_DIR`). The cache
component `pack1-<sha8>` hashes the language packs' bytes followed by the
host pack's bytes. So another host, or a toolchain update that changes a
fact, is another era. With the host pack non-empty, the component is on
every unit, not only zig. Results record `harness.packs = {zig, host}` and
`harness.host_pack` (system, tokens, fact keys). Packs off is unchanged:
nothing is probed and every argv is byte-identical. Production
(`pack_context`) does not serve the host pack, because it is unmeasured.

**pack_problem fix.** It demanded the zig generated-section header from
every pack, so any non-zig file in `PACK_FILES` aborted `run_eval --packs`.
Now only languages in `GENERATED_SECTION_REQUIRED` (zig) need one. A header
stamped for another language is refused.

**How to measure:** a packs-on run on GLM-5.3-Flash from merged main,
against the L0 rows of the same era and seeds. To reach every language, use
a single-arm `BEAST_PACKS=1 run_eval.py --suite v5`. Under `--arms` the v5
manifest's plan still runs only the 6 zig units in L1 (39 compiled + shell
units in L2). A non-empty host pack changes every request, so those
non-planned units become `not_in_arm` instead of sharing L0's row. Read
three things separately:
(a) zig units: pass rate and turns, and how often the five new error
signatures appear (grep the transcripts for `expected a tuple`,
`SpawnConfig`, `ResetEvent`, `writeAll' in 'Io.File'`,
`expected '(', found 'an identifier'`, `pointless discard`);
(b) non-zig units: turns spent on host friction (`nproc: command not
found`, `illegal option -- A`, `grep: invalid option -- P`,
`timeout: command not found`, `pthread_barrier_t`), against the ~95-turn
baseline;
(c) regressions on units the packs should not touch.
If v2 wins: copy `zig-0.16-v2.md` over `zig-0.16.md`, move
`MEASURED_SHA256["zig"]` to `ed18f83e…`, and drop the variant.

**Should production serve the host pack?** No, not yet. It is unmeasured,
and production serves only measured treatments, the same rule as the pin.
`pack_context` never reads it.

### 5.2 Pack v3 + a probed sed fact (2026-11-17) — BUILT, unmeasured

> **Update (2026-12-25):** v3 is no longer eval-only or unmeasured. The
> thinking-first campaign names it (`evals/campaigns/v5-thinking-first.json`
> sets `OPENBEAST_PACK_VARIANT=v3` on its pack arms), every T2 row ran
> "packs v3 + host pack" (HARNESS_NOTES.md), and production serves it:
> the T2 agent profiles set `LANG_PACK_VARIANT=v3` (`scripts/lib/conf.sh`).
> It was measured bundled inside T/T2, never alone against v2. The text
> below is the 2026-11-17 record and is kept as written.

Evidence: the 2026-11-17 audit of the thinking arms (C: thinking, no packs,
54/71; E: thinking + pack v2 + host pack, partial). With thinking on, the
only recurring language-knowledge failure left was zig, and it had moved.
A thinking model does not guess the old API; it *routes around* the new Io
plumbing to the nearest simple primitive. In C, 5 of the 6 zig units reached
for `std.posix.write`. It is gone in 0.16, while `std.posix.read` is still
there, so the model's own check ("posix.read is at line 400") told it posix
was intact. Neither v1 nor v2 named it. Details, with the turn counts:
`docs/HARNESS_NOTES.md` "Language residue under thinking".

**Zig pack v3** (`agents/packs/zig-0.16-v3.md` @`cfdab8fa`, 1,955 tokens of
2,000; eval-only, `OPENBEAST_PACK_VARIANT=v3`). It is v2 plus four claims.
Each has fixtures (manifest `since: "v3"`) and pins its expected error:

| Entry | OLD fixture's pinned error | The 0.16 form |
|---|---|---|
| `posix_write` (P0) | `struct 'posix' has no member named 'write'` | `try std.Io.File.stdout().writeStreamingAll(io, bytes);`, or libc `_ = std.c.write(1, bytes.ptr, bytes.len);` (`-lc` off macOS: without it zig refuses on Linux, checked with `-target x86_64-linux`) |
| `clz_shift` (P1) | `invalid builtin function: '@intClz'`; `expected type 'u5', found 'u6'` | `const s: std.math.Log2Int(u32) = @intCast(@clz(v)); x << s` |
| `erf` (P1) | `struct 'math' has no member named 'erf'` | write it (A&S 7.1.26) |
| `init_skeleton` (P1, a pointer) | none | read `lib/init/src/main.zig` under `zig env`'s lib_dir; a test checks the file exists in the installed toolchain and is in the `std.process.Init` form |

Placement follows the audit's design notes. The posix line sits next to the
stdout line, on the API the model actually reaches for, and states the
asymmetry. The pointer replaces research: C spent 101 zig turns grepping
lib/std, and C 36_f stopped searching once it found that file. The
generated digest shrank from 18 to 11 lines to stay in budget.
`claims/zig-0.16.json` now holds 24 claims. The zig escalation index has 57
OLD fixtures, and each of the 4 new ones selects its own card (the same 3
are silent).

**Why a new file, not an edit of v2:** arm E was measuring the v2 bytes
when v3 was written. Rows carry `harness.pack_variant`, and a name that
meant two sets of bytes would make E's v2 rows and later "v2" rows look
comparable when they are not. The cache key (`pack1-<sha8>`) would have
kept them apart, but the label would not. The manifest test checks each
variant: an entry is stated in its `since` variant and later, and an
earlier variant must not state it (v2 keeps its bytes).

**Host pack, `sed_no_word_boundary`:** a probe that runs
`sed 's/\bi0\b/lo/g'` on `i0 xi0 i0` and renders the fact only when sed
exits 0 with the text unchanged (BSD sed reads `\b` as a literal `b`). The
remedies `sed -E 's/[[:<:]]w[[:>:]]/x/g'` and `perl -pi -e 's/\bw\b/x/g'`
are each offered only when they ran and did the replacement. It is the last
userland line, so an over-budget pack drops it first and the lines measured
before it keep their place. The Mac harness host's pack is now 264 tokens
(sha `c2b4d955`).

**To measure:** `BEAST_PACKS=1 OPENBEAST_PACK_VARIANT=v3` on a thinking arm,
against E (v2). Read the zig units for `'posix' has no member named
'write'`, `@intClz`, `found 'u6'` and `no member named 'erf'`, and count
the research turns spent grepping lib/std. If v3 wins, it replaces v2 as the
campaign's pack, and then goes through the same path to production as v2
(copy over `zig-0.16.md`, move `MEASURED_SHA256`). The thinking-first
campaign (`evals/campaigns/v5-thinking-first.json`) still names v2. Switching
it is a campaign decision, not part of this change.

### 5.3 The held-out reading in the v5 profiles (2026-12-26)

The §5 held-out set was never authored. The v5 manifest carries a smaller
version of the same check: `stratum` in `evals/suites/v5.json` marks the
three zig units the pack was not written against as `heldout`
(`163_bigint_divmod_f`, `167_q15_biquad_f`, `168_linearizability_kv_f`) and
the three retained v5-fast zig units as `insample` (`36_black_scholes_f`,
`122_gemm_blocked_e`, `123_nbody_f`). Each profile's L1-L0 contrast is read
per stratum (`evals/README.md`, "The arm matrix"). The tables below pool
every completed v5 reading. Each cell is the passes out of 3.

**L1-L0, the clean pack contrast.** L1 ran in two profiles. Both used pack
v1, `agents/packs/zig-0.16.md` (sha8 `5cdf4b64`). Production serves those
bytes only when `LANG_PACK_VARIANT` is unset (`MEASURED_SHA256` in
`agents/lang/pack_context.py`). Every T2 agent profile (`deepseek-best`,
`qwen38-best`, `inkling-best`, `qwen4-best`, so the conf on each platform's
default) sets v3 instead (`PRODUCTION_VARIANT_SHA256`).

| Profile | L0 in-sample | L0 held-out | L1 in-sample | L1 held-out | Held-out rescued / regressed | Source |
|---|---:|---:|---:|---:|---|---|
| Qwen3.8 27B Uncensored MTP Q5_K_M (RTX 5090, 2026-11-22) | 0 | 0 | 3 | 1 | 1 / 0 (`167_q15_biquad_f`) | L0 `evals/boards/v5/eval-qwen3-8-27b-uncensored-mtp-q5-k-m-L0-20261122-083815.json` (row Q38U-L0); L1 `evals/boards/v5/diagnostics/eval-qwen3-8-27b-uncensored-mtp-q5-k-m-L1-20261122-192701.json`; [report](reports/V5_QWEN38_RTX5090-2026-11-22.md) §5 |
| GLM-5.3-Flash (Spark pair, 2026-11-16) | 0 | 0 | 2 | 1 | 1 / 0 (`167_q15_biquad_f`) | L0 `evals/boards/v5/eval-glm-5-3-flash-L0-20261116-060847.json` + `…-090009.json` (row GLM-L0); L1 `eval-glm-5-3-flash-L1-20261116-100036.json`, **not committed** (it is in the harness host's `evals/results/`). The total, 0/6 → 3/6, is in [MODEL_CAMPAIGN](MODEL_CAMPAIGN.md) §8 |
| **Pooled** | 0 | 0 | 5 of 6 | 2 of 6 | **2 / 0**, both the same unit | |

So in both profiles the pack rescued the in-sample units more often (5 of 6)
than the held-out ones (2 of 6), and both held-out rescues are one unit.
`163_bigint_divmod_f` and `168_linearizability_kv_f` were never rescued
by pack v1. This is **underpowered**: one seed per profile, 6 held-out pairs
and 2 discordant pairs. Even 2 of 2 in the pack's favour gives a one-sided
sign p of 0.25, so the reading cannot reach the §5 α of 0.05. **No sign
test is claimed.** It is a direction check only: the pack does not regress
the held-out units, and the evidence that its effect generalizes is one
unit.

**Pack-on rows with no pack-off twin.** DeepSeek and Qwen4 never ran L1.
Their profiles went straight to the thinking-first campaign, and its
`T_nopacks` ablation never ran (for DeepSeek-V4.1-Flash-1017, see
[the campaign report](reports/V5_DEEPSEEK_CAMPAIGN-2026-11-20.md) §3.2).
Their T2 rows carry pack v3 (`agents/packs/zig-0.16-v3.md`, sha8
`cfdab8fa`) bundled with every other T2 switch, so these are **not
contrasts**. They show where the strata land with the pack on, and nothing
about what the pack itself adds. GLM's C and E are the one pair in the
table that differ by the pack, but E also adds diagnostics, the env block
and wall warnings.

| Row (board id) | Model | Pack | In-sample | Held-out | File (`evals/boards/v5/`) |
|---|---|---|---:|---:|---|
| GLM-C | GLM-5.3-Flash | none (thinking on) | 3 | 1 | `eval-glm-5-3-flash-v2-turns-think-L0-20261116-195724.json` |
| GLM-E | GLM-5.3-Flash | v2 `ed18f83e` + host pack, with diagnostics, env block and wall warnings | 3 | 1 | `eval-glm-5-3-flash-v3-best-20261117-043643.json` |
| GLM-T2-H11 | GLM-5.3-Flash | v3 `cfdab8fa` (T2) | 3 | 2 | `eval-glm-5-3-flash-v5-thinking-first-t2-20261207-193814.json` |
| Q38U-T2-H11 | Qwen3.8 27B Uncensored MTP Q5_K_M | v3 (T2) | 2 | 0 | `eval-qwen3-8-27b-uncensored-mtp-q5-k-m-v5-thinking-first-q-t2-20261210-060456.json` |
| DS-T2-H11 | DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) | v3 (T2) | 3 | 2 | `eval-deepseek-v4-1-flash-v5-thinking-first-t2-20261206-142340.json` |
| DS1214D-T2-H11-CACHE-V161 | DeepSeek-V4.1-Flash-1214-DERISKED (Mia EXL3 v3, 2.9 bpw, abliterated) | v3 (T2) | 3 | 3 | `eval-deepseek-v4-1-flash-1214-derisked-v5-thinking-first-t2-20261224-072050.json` |
| Q4-T2-H11 | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF) | v3 (T2) | 3 | 2 | `eval-qwen4-35b-a3b-abliterated-orcarouter-mix-33g-gguf-v5-thinking-first-q4-t2-20261208-053106.json` |

Two readings follow, both single seed. GLM C to E leaves zig unchanged
(3 and 1 both times). With thinking on, GLM already passed the zig units
pack v2 reached, so this pair shows no pack effect on zig. And the T2 rows,
which carry v3, pass 2 or 3 of the held-out units on every model but
Qwen3.8. **For v2 and v3 the stratum is not held out.** v2 was written from
the error lines in all 52 of GLM's v5 zig transcripts (§5.1), and those
include the three held-out units. v3's `posix.write` and `@clz` claims cite
GLM C's `163_f` and `167_f` by name (§5.2, `docs/HARNESS_NOTES.md`). So
§5's firewall rule ("no pack edit may cite a held-out unit") was broken
twice, and the `heldout` label is only true for pack v1. Any held-out claim
for v2 or v3 needs zig units that neither pack was written against.

No new suite file comes out of this, and `LANG_PACK_CONTEXT` stays `auto`.
With no agent profile, production serves the pack the in-sample Tier-3 A/B
measured (SHIP, §5), and its held-out evidence is one unit, in two
profiles. Under the T2 agent profiles it serves v3, which was measured only
bundled inside T2 and has no held-out reading at all, since the stratum is
not held out for it.

## 6. Eval integrity, comparability, era policy

### 6.1 Provenance & leaderboard display
Results gain `harness: {diagnostics: bool, toolchains: {...},
awareness_packs: {lang: version}}`. Display policy (review-capped): the
board shows ONE flag (`+assist`); full detail lives in provenance JSON
only. **No per-feature leaderboard columns, ever** — the era matrix must
not compound against a one-maintainer reality. Era joins
`entry_dedup_key` so assisted/unassisted rows coexist.

### 6.2 Cache eras
`tools.py`/`runner.py` edits land only between sweeps, immediately after
banking an era's results. §3.4 covers same-code toggling.

### 6.3 Threat model
- Checkers see only model-written files; validation scripts, fixtures,
  expected outputs never reach a checker or pack generator (pack code
  must not read `evals/`).
- **Anti-cheat audited (review):** sampled zig/rust validations all
  compile-AND-RUN against fixtures, several with forbidden-API greps —
  no v4 unit passes on compilation alone; push-diagnostics cannot
  complete a unit without demonstrated behavior. Keep the per-unit audit
  of suspicious new passes in §7.
- **`scoring.py --rebuild` poisoning (review HIGH, fix REQUIRED before
  any assisted run exists):** `--rebuild` scores raw task rows — a
  v5-fast results file yields garbage capability over 106 hard units,
  and with era in the dedup key an assisted era with only fast-suite
  files would seat that garbage on the board (the 291-guard doesn't run
  on the rebuild path). Fix ships WITH Tier 1: rebuild drops/flags
  entries with `suite_selection` set or `is_full_suite` false, and the
  291-guard is ported into the rebuild loop.
- run_eval guard: `cache_misses_skipped > 0` ⇒ suppress/flag the
  `fast_suite` imputed block (a partial-miss replay must not silently
  deflate a score).

## 7. The A/B experiment (the gate — Tier 3 RAN: SHIP 2026-09-30)

**Statistical redesign (review):** the draft's "+0.5 capability" ship bar
was innumerate — the 13-unit zig deficit is worth ~0.32 capability
(~0.025/variant), so a PERFECT intervention had ~5% probability of
clearing +0.5 against measured churn (net-flip SD ≈ 0.11). The rule is
now the paired test the repo already uses.

**Pre-flight (required):**
1. Re-pin v5-fast with the Phase A′ rows as references (already queued in
   TODO) AND diff 3.8's A′ full-run outcomes against the pin's assumed
   lists — any 3.8 fail sitting in `assumed_passed` distorts the absolute
   imputed scores the thresholds are defined on (tripwires cover only
   11% of assumed units; verified: zig has NO units in assumed_passed).
2. Add the 3 `assumed_failed` units to the measured set for this
   experiment (minutes of GPU) — one is zig (`158_karatsuba_bytes_f`),
   and a diagnostics rescue there is otherwise structurally invisible.

**Cells** (v5-fast + the 3 assumed-failed units, `--jobs 4`, non-MTP):

| cell | model | diag | source | cost |
|---|---|---|---|---|
| A0 | Qwen3.6 champion | off | **live run on the Tier-1 branch** | ~0.85 h |
| A1 | Qwen3.6 champion | on | live | ~0.85 h |
| B0 | Qwen3.8 Uncensored | off | **offline from banked A′ full-run results** (subset + impute — the make_fast_suite arithmetic) | 0 h |
| B1 | Qwen3.8 Uncensored | on | live | ~0.85 h |

Why: A0 "cache replay" is impossible — the champion's July rows predate
the current context hash (measured: 106/106 miss ⇒ 20/20 tripwire alarm),
and a July-row offline baseline confounds the champion cell with two
months of harness drift, so A0 runs live. B0's banked rows are from
*today* — offline derivation is clean. **True GPU budget ≈ 2.6 h**, not
the draft's 2 h.

**Readouts:**
1. **Primary/ship: B1-vs-B0 zig McNemar — ship iff ≥7 net zig rescues at
   p<0.05**. The draft called this "well-powered: 3.8's zig churn is near
   zero". That was **false in the regime the cells ran**. Greedy at `--jobs
   4` against an `-np 6 --kv-unified` server is not single-slot, and the
   Tier-3 same-config replicates flipped 9/30 and 8/30 zig units (~30%,
   as high as sampled mode). The exact McNemar stays valid; the power
   premise does not.
2. Non-zig guard, stated honestly: at n=1 it detects only ≥~8-net-unit
   regressions — a catastrophe alarm, not a safety proof.
3. Token/iteration overhead per cell; **readout 6:** iterations-to-fix on
   rescued units (thrash visibility → Tier 3 trigger).
4. Champion guard (now part of the SHIP RULE, not decoration): champion
   total delta within churn (McNemar p>0.05, zig included) — a feature
   that degrades the #1 model users actually run does not ship.
5. **p95 added write latency ≤ 1 s, measured in the A/B** (agent
   experience is part of the bar for default-on).
6. Tripwires: a failed tripwire is rerun once before counting (single
   churn flips must not veto); then 0 required.
7. Per-unit audit of suspicious new passes (§6.3).

**Pre-committed next step:** zig rescues < half the gap ⇒ the Tier 3
zig-only mini-A/B is the next scheduled arm — not "iterate or stop."

**Queue position:** after today's Phase A′ results work → Tier 1 build
(~half day + tests) → this. Max-triggered, ~2.6 h GPU.

## 8. Rollout order

0. **Binaries — execute NOW, ungated** (already Max-approved in TODO;
   needs his sudo): `sudo pacman -S --needed gopls rust-analyzer pyright`
   + `npm i -g bash-language-server`; **zls from a zig-0.16-matched
   release, NOT pacman** (0.15.1 there, version-locked to zig minor).
   This step alone lights up opencode's client-side LSP for every
   language — the largest user-visible win in this doc, independent of
   everything else. *(2026-12-25: no longer true. OpenCode 2.x runs no
   language servers; the binaries now serve `openbeast-lsp`,
   [LSP_BRIDGE.md](LSP_BRIDGE.md).)* Who benefits, by surface: opencode (client LSP —
   step 0), eval agents + `agent.sh` + MCP write_file callers (Tier 1;
   note the rig's shellcheck push on a 99-shell-file repo is a real
   agent.sh win), WebUI chat (nothing — no file tools in that path),
   client laptops (nothing unless their toolchains exist — checker table
   silently no-ops there).
1. **Tier 1** + §3.3 hardening + §3.4 key + §6.3 rebuild fix + tests
   (per-language broken-file AND stale-stdlib fixtures; timeout, missing
   checker, output cap; cache-key separation + legacy-key compat).
   Toolchain-dependent fixture tests skip cleanly where the toolchain is
   absent (CI) and run for real on the rig. **Merge timing:** the PR may
   go green early but MERGES only after the current era's results are
   fully banked (§6.2) — building on a branch never touches a live
   sweep's tree, code, or cache.
2. **A/B (§7).** Gate.
3. Ship default-on + `+assist` flag + docs.
4. Tier 3 (own era bump, own mini-A/B).

## 9. Non-goals

Real-time completion into generations; multi-file refactoring
intelligence; replacing opencode's interactive LSP; auto-fix loops in
the harness; LSP sidecar (deleted, §4).

## 10. Adversarial review log (2026-09-08)

Four parallel reviewers; every HIGH and all actionable MEDs folded:
- **Systems (measured):** zig ast-check blind to std-drift (rc=0 on
  stale std.io/ascii — the feature's own target class); build-obj
  lazy-analysis hole; rustc `-o /dev/null` breaks on clean files;
  edition/flag mismatches vs validators; go vet file-mode works, gofmt
  fallback useless; zls 0.15.1-vs-zig-0.16 lock + ast-check-grade
  diagnostics; zig-std-JSON/rustdoc-JSON sources don't exist; measured
  latency table. → §3.2, §4, §5.
- **Security:** shell=True path injection + sandbox/env bypass;
  GOTOOLCHAIN download-and-execute; py_compile `.pth` execution;
  rust-analyzer build.rs/proc-macro execution (Tier 2); include-path
  read surface honesty; checker rlimits vs the 07-07 OOM class;
  toolchain versions in the cache key. → §3.3, §3.4, §4.
- **Eval-integrity (quantified):** +0.5 ship bar ≈ 5% power vs its own
  max effect (+0.32) → paired zig McNemar; A0 cache replay impossible
  (context hash) + partial-miss silent deflation → live A0, offline B0,
  miss-guard; `--rebuild` era poisoning; diag key legacy-shape
  compatibility; pin predates 3.8 (assumed-list diff pre-flight);
  assumed_failed has no canary and holds a zig unit; anti-cheat audit
  PASSED (validations run behavior, compilation alone completes
  nothing). → §7, §3.4, §6.3.
- **Product:** Tier 2 deleted (dominated by upgraded Tier 1 + Tier 3);
  step 0 named as the biggest user win and un-gated; "measured 80%" →
  hypothesized; champion + latency added to the ship rule; Tier 3
  "what moved" derivability; one `+assist` flag display cap;
  who-benefits table; python-checker honesty; analogy reset. → §0, §4,
  §6.1, §7, §8.
- Conflict resolved: eval-integrity's `build-obj -fno-emit-bin`
  recommendation lost to systems' deeper test (unreferenced-fn hole);
  `build-exe -fno-emit-bin` + main-less ast-check fallback stands.

---

# RESULTS ADDENDUM — the A/B campaign, final (2026-09-09/10)

*Written per Max's directive: "We want to be honest about our results.
We don't need this to yield massive results — the happy piece is that
we showed SOME progress." Full experimental record: the langaware
research journal (research branch).*

**Design run:** seven paired cells over two days — B-arm (Qwen3.8-
Uncensored) off/on ×2 full replicates, A-arm (Qwen3.6 champion) off/on
×2 full replicates, plus three untreated replicate pairs that measured
the suite's own noise. All cells: pristine llama.cpp b10865, reasoning
budget 20480, v5-fast 112 units + the 2 assumed-failed minis, paired
same-day arms, own cache eras, `--no-cache` replicates.

## What we can assert

1. **The mechanism works, replicated on both models.** The flagship
   stale-stdlib failure (`bst.zig`'s `trimRight`) converts under
   diagnostics in every treated run and never untreated; failure modes
   migrate from compile-death to logic exactly where the compiler
   speaks; several rescues arrived faster and cheaper than the
   baseline's failures.
2. **Zero harm, everywhere.** No treated cell regressed any non-target
   language in any run (guards p=0.77-0.82); the checker no-ops on
   non-source files and missing toolchains by construction.
3. **The capability effect is small: ≈ +2 to +5 net task units per
   run, confined to the targeted language.** B-arm combined over two
   replicates: zig +17/−11, net +6, p=0.345. Champion arm: flat-null
   (run 2 paired net −2, p=0.82).
4. **The suite's untreated churn floor is ±5-14 task flips per
   re-roll** — measured three times, both models (B0'↔B0'': 21 flips;
   A0'↔A0'': 22 flips; imputed swings up to ±0.75). This floor, not
   the treatment, explains round-2's apparent champion record (98.92
   diag-ON vs 98.89 untreated the next morning) and most single-run
   "rescues." Any future tool-effect claim on this suite needs paired
   same-day arms minimum, replicates by default, and either effects
   ≥ ~15 net units or a lower-churn eval mode. **Greedy alone is not that
   mode**: with `--jobs 4` on the `-np 6` server, zig churn measured ~30%
   (Tier-3 replicates, 2026-09-17). Only single-slot greedy
   (`scratch/greedy_floor.sh --single-slot`) is still a candidate, and it
   has not been measured.
5. **Two confounds found and owned:** the reasoning-budget change
   (PR #45) independently unlocked marathon-class zig units the
   diagnostics were initially credited for; and the zig checker's
   `has_main` substring bug pushed occasional false errors into the
   treated arms (fixed in the tools-hardening PR), attenuating the
   measured effect.

## The decision this supports

beast-assist ships **default-OFF as a documented opt-in** (v1.2.0):
free when idle, token-saving when active, provably harmless, honestly
sized. The decisive next arms are pre-committed: **Tier 3 awareness
packs** (proactive staleness fix — structurally larger expected
effect), the **fixed checker** as the new era's baseline, and a
**low-churn eval mode** (greedy **single-slot** — greedy on the batched
`-np 6` server measured ~30% zig churn, so "greedy" alone does not qualify) to shrink the floor
itself. Progress: real, small, and measured to its exact size — which
is the only kind of progress a measurement stack should claim.
