# budget-schedule: a per-turn thinking and cap schedule through a loopback proxy (spike, 2026-12-16)

Part of the overnight harness review: spike 4 of the landscape (the "reasoning
sandwich" from LangChain deepagents, our own "Adaptive cap" IDEA in
[HARNESS_NOTES.md](../HARNESS_NOTES.md), part-1 gap 7 "thinking by phase") plus
omp's output-budget fitting. Written offline; on 2026-12-17 Gate 0 ran on
DeepSeek-V4.1-Flash-1214 (the budget is honoured), and on 2026-12-18 Max
approved two Spark arms, `T2_rb` and `T2_ar` (section 4a).

## 1. What it is

`evals/proxies/schedule_proxy.py` is a loopback OpenAI-compatible proxy. It
sits between the unchanged runner (`agents/runner.py`) and the engine. For
every `POST …/chat/completions` it reads what the request looks like and
writes a per-turn decision into the engine's own request fields. Everything
else passes through byte for byte: other paths and methods, non-JSON bodies,
responses, SSE streams, error statuses and their headers (Retry-After).

- **Policy interface** (`evals/proxies/schedule_policy.py`): `extract(body) ->
  Features` (turn index, the classified last tool results, the runner's
  capped-think / act / forced-act nudges, the turns and wall notices, the
  client's cap and thinking switch), `Policy.decide(features, body) ->
  Decision` (thinking, budget, effort, max_tokens, sampling), and
  `apply_decision(body, decision, EngineProfile)`. Pure functions, no I/O, so
  the foreign-harness relay can mount the same policy object.
- **Deterministic and stateless.** The decision is a function of the body
  alone. Four runner jobs through one proxy cannot bleed into each other
  (tested with 16 concurrent requests).
- **Logs every decision** as one JSONL line: features, rule, fields changed
  (before/after), notes, upstream status, the proxy's own time, finish_reason,
  usage, reasoning characters. No message text, header or key.
- **Invariants** (tested): `messages` and `tools` are never edited;
  `max_tokens` is never raised; a client's explicit `enable_thinking: false`
  (the runner's forced-act turn) is never switched back on; a budget always
  leaves at least 256 tokens of the cap; a field an engine does not read is
  not sent.
- **Safety valve:** when the engine answers 400 to a request the proxy added a
  budget or effort field to, and the error names it, the request is sent once
  more without those fields (`refused_fallback` in the log). TensorFold
  refuses a positive `thinking_budget` with 400 on an engine without budget
  support; without the valve every turn of an arm would be an API error.
- **omp-style output fitting** (`--fit-context N|auto`): `max_tokens` is cut to
  the window minus the estimated prompt (3 chars a token, +10%, +16 tokens a
  message, as omp's `output-budget.ts`), never below 1,024. An answer-room
  tier's budget follows the cap actually sent: since 2026-12-26 (review
  U037-4) a fitted cap keeps `min(room, cap // 2)` for the answer, where it
  used to keep only 256 (the budget was computed at the client's cap and then
  clamped). No arm had run with fitting, so no reading moves; a future
  fitted `answer_room` or `sandwich` arm gets the larger room.
- **Loopback only with a key:** `--listen` off loopback together with
  `--api-key-env` is refused unless `--allow-remote-listen` (the proxy puts
  that key on every method and path it forwards, so off loopback it would be
  an open relay holding a device credential). `--explain` prints the same
  sha a serving proxy with the same options logs.
- **Sampling override** (`--temperature`, or per tier): this subsumes the
  out-of-repo temperature proxy of arm `Q4J_t10`.

### Policies (built in)

| Policy | What it sends (cap 8,192, the T2 cap) |
|---|---|
| `passthrough` | nothing; the control that shows the proxy is inert |
| `answer_room` | a thinking budget of 4,096 on every reply |
| `budget_8k` (added 2026-12-18) | a fixed thinking budget of 8,192 on every reply, whatever the cap: `Q4J_rb`'s server budget per request, for arm `T2_rb` at a 16,384 cap (at T2's own 8,192 cap it would be clamped to 7,936) |
| `sandwich` | first rule that matches: **stall** (the tail carries the runner's capped-think, capped-reply or act nudge) → budget 1,024; **plan** (turn 1) → 6,144; **fail** (a nonzero exit, a failing-test line, or diagnostics errors after a write) → 6,144; **verify** (the turns notice, the wall notice, or a passing test run) → 6,144; **mechanical** (only successful writes, edits or reads) → 1,024; otherwise 4,096 |
| `sandwich_off` | as `sandwich`, but light turns go out with thinking off (not sent to Basalt, which does not honour it) |

Why 4,096 (from [HARNESS_LOOSENESS-2026-12-16.md](HARNESS_LOOSENESS-2026-12-16.md)
§2.4): on DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw) the replies that
ended on their own thought p95 about 3.3K and p99 about 6.6K tokens, while
123 replies ran to the 8,192 cap. A budget of 4,096 cuts roughly 1-5% of the
natural thinks and every reply in the long mode, and leaves 4,096 tokens for
the call. That room matters on Qwen4, which writes the whole file in the call.

The runner's strings the policy keys on are snapshotted in
`tests/fixtures/budget_schedule/runner_strings.json`, generated by calling the
runner's own functions. A test regenerates them from `agents/runner.py` and
fails if the runner rewords them.

## 2. What each engine honours per request

What our runner sends today (`agents/runner.py`, read-only): `max_tokens`
(T2: 8,192 through `OPENBEAST_AGENT_MAX_TOKENS`), `temperature` 0.6 on every
request (0.0 with `OPENBEAST_EVAL_GREEDY=1`), `chat_template_kwargs.enable_thinking`
only when `OPENBEAST_AGENT_THINKING` is on/off (T2: on), `false` on a
forced-act turn, `seed` with `OPENBEAST_AGENT_SEED`, the header
`X-OpenBeast-Gate-Defaults: off` under eval. **It never sends a budget or an
effort, and it never streams.**

| Knob (wire field) | llama.cpp v1.1.1 @ 1579b025 (Qwen4 on the 5090) | TensorFold native @ 83b5b7f via Mia's 1214 recipe v1.4.2 @ e3eaf5b (DeepSeek-V4.1-Flash-1214) | Basalt v0.5.7 (Inkling 2 Mini) | vLLM (Hy4-flash) |
|---|---|---|---|---|
| Reply cap `max_tokens` / `max_completion_tokens` | **Read**: both are aliases of `n_predict` (`tools/server/server-schema.cpp:46-50`) | **Read**, both; refused if prompt + reply exceed the window (`docs/api.md` "Request fields"). MEASURED honoured ([LIMITS.md](../LIMITS.md); `conformance.py` max_tokens probe) | read | read |
| Thinking switch `chat_template_kwargs.enable_thinking` | **Read** (`server-common.cpp:1637-1651`); the Qwen4 template maps `false` to effort `off` ([QWEN4_WAVE2](QWEN4_WAVE2-2026-12-16.md) §1) | **Read**; also `chat_template_kwargs.thinking` and top-level `thinking` (`docs/api.md`). MEASURED: the forced-act turn made a call 33 of 33 on DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw) (DS-T2-FA-H11) | **Not honoured**: becomes `reasoning_effort: "none"`, the model still thinks (67 of 68 forced turns; [ENGINES.md](../ENGINES.md)) | ignored ([V5_DEEPSEEK_CAMPAIGN](V5_DEEPSEEK_CAMPAIGN-2026-11-20.md)) |
| Per-request thinking budget | **`reasoning_budget_tokens`** (alias `thinking_budget_tokens`): -1 = server default, 0 = end thinking at once, N = force the end tag after N thinking tokens; applied only when the template has thinking end tags; optional `reasoning_budget_message` (`server-common.cpp:1683-1697`, `server-schema.cpp:355-398`). Source-read, **UNMEASURED** on the rig | **`thinking_budget`**: absent or 0 = the server's `--thinking-budget` (Mia's `start.sh` passes none, so no cut today); a positive budget is **refused with 400** when the engine has no budget support; `/v1/models` `capabilities.thinking_budget` says which (`docs/api.md:206`, `:1255-1271`). Our older note "no thinking budget on CUDA" ([DGX_SPARK_PLAN.md](../DGX_SPARK_PLAN.md)) is from the Python 0.x engine. For the dsv41 engine: **UNVERIFIED, probe first** | `reasoning_budget_tokens`, honoured (`service.py:226-247`, [ENGINES.md](../ENGINES.md)) | unknown; the proxy sends none |
| `reasoning_effort` | Read; `none`/`off` disables thinking; other values go to the template, refused with 400 if the template rejects them; levels in `/props` (`server-common.cpp:1653-1671`). Qwen4: low / high / xhigh | Read, `none` … `max` (`docs/api.md`); Mia's server default is `high` (`--reasoning-effort high`, `scripts/config.sh:97`) | read per request ([QWEN4_WAVE2](QWEN4_WAVE2-2026-12-16.md) §3) | through `chat_template_kwargs.reasoning_effort` ([SPARK_HYDRA.md](../SPARK_HYDRA.md)) |
| Sampling `temperature`, `top_p`, `top_k`, `min_p`, `seed` | Read; a request's value wins over `--temp` ([QWEN4_WAVE2](QWEN4_WAVE2-2026-12-16.md) §1) | Read (`docs/api.md`); with no seed the native server uses a fixed default (MEASURED, runner G12) | read; a request's field wins | read |
| End thinking at runtime | `reasoning_control: true` + `POST /v1/chat/completions/control {"action":"reasoning_end"}` (README) | `deadline_s` ends the whole reply (native) | — | — |

Notes:

- **Prompt cache.** A budget is a sampling-side field. It does not change the
  rendered prompt, so prefix caching is untouched on both engines. An effort
  level and the thinking switch do change the rendered prompt (the effort in
  a system message on Basalt cost each forced request and the next one their
  cache, measured). The built-in policies therefore use budgets only.
  `sandwich_off` toggles the switch and should be read with the cache
  columns.
- **The runtime "end reasoning" control** needs a streamed request, and the
  runner never streams, so it is not usable without an era change.
- Sources were read on 2026-12-16 from the pinned commits: llama.cpp
  `1579b02545274244eb159d204218d8dfab37baf0` (`scripts/llama.cpp.ref`),
  TensorFold `83b5b7f186570f74066f31454b43f499d54a8628` (`TF_REF` in Mia's
  `scripts/config.sh` at e3eaf5b, the recipe pin), Mia's README and patch
  `0085-anthropic-budget-default.patch` (which maps Anthropic `budget_tokens`
  to the chat route's `thinking_budget`).

## 3. Tests (offline)

`tests/test_budget_schedule.py`, 59 tests, on the fake engine
(`tests/fakes/fake_engine.py`) and a raw-byte recorder. Run with
`uv run --no-project --with pytest --with openai python3 -m pytest tests/test_budget_schedule.py -q`:
59 passed (without `openai`: 57 passed, 2 skipped). They cover:

- the policy on synthetic histories: plan, fail (nonzero exit, failing text,
  diagnostics errors), mechanical, verify (pass, turns notice, wall notice),
  stall, default; the engine field per engine; every invariant above;
  determinism and the sha; temperature; fitting; a policy file;
- the proxy on loopback: the rewrite reaches the engine and is logged;
  passthrough is byte-identical (body and headers); a lone surrogate survives;
  streaming arrives chunk by chunk (first bytes in under a third of the
  stream's time) with identical SSE lines; 429 (with Retry-After), 500, 400
  and 401 pass through with identical bodies; a dead upstream gives 502; the
  refusal fallback retries exactly once and an unrelated 400 is not retried;
  GET paths and `/_schedule/stats`; 16 concurrent requests; the key
  replacement;
- **added latency**: 120 sequential requests with an agent-sized body (62
  messages, about 100K characters), direct and through the proxy. Measured on
  this Mac: the proxy's decision about 1.0 ms, end to end about +2.0 ms (2.0 ms
  direct, 4.0 ms through the proxy). A turn takes seconds;
- **the real runner**: `agents/runner.py`, unchanged, for 6 turns through the
  proxy to the fake engine. Turn 1 gets 6,144 (plan), turns 2-3 get 4,096,
  and turns 4-6 carry the runner's own turns notice and get 6,144;
- `probe_knobs.py` verdicts against engines that honour, ignore or refuse the
  knobs; `run_arm.sh` end to end with a stub campaign.

## 4. Real-hardware plan (written 2026-12-16; what was queued is in 4a)

**Gate 0, per engine, before any arm.** `evals/proxies/probe_knobs.py --url
<engine> --engine <tensorfold|llama.cpp> --model <id> --pad-chars 400000`.
This follows the ledger's rule: probe first, at agent context lengths. An arm
runs only if the budget verdict is `HONOURED` (and, for `sandwich_off`, the
`off` verdict). On TensorFold also read `capabilities.thinking_budget` in
`/v1/models`. Then one unit with `--policy passthrough` checks that the proxy
row is the control row (same tokens per turn, the log shows 0 rewrites).

Each arm is an **existing campaign arm, unchanged**, run through
`evals/proxies/run_arm.sh` with `--model-name "... sched:{sched}"`. The row is
listed as a harness change recorded as serving, never mixed with its base
row.

| Arm | Model and serve | Policy | Budget | Read against | Expected, and why |
|---|---|---|---|---|---|
| `T2 + sched:answer_room` | DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3, 2.9 bpw), Mia recipe v1.4.2, Spark pair, `--jobs 4` | `answer_room` (thinking_budget 4,096) | T2's: 60 turns, wall ×2, cap 8,192, about 6 h | the v1.4.x `T2` control from the looseness queue; DS1214-T2-H11-CACHE (62/71) | **Mechanism:** the empty capped replies (123 of 1,145; 45% of agent time, 68% in fails) should fall toward 0, because a long think is closed at 4,096 and the reply keeps 4,096 tokens for the call. 63% of those replies already held a code draft. **Passes:** 7 of the 9 caching-on fails ended on the wall, having spent 1,646 to 3,306 s in such replies, and T2_w8 (four times the wall) gained 6. If the budget converts those replies as well as the extra wall did, the ceiling is about +5. Expected +0 to +4, inside the ±4 spread unless it reaches +5. **Risk:** a cut think on the hard units (`168`, `183`) may write a weaker draft. Natural thinks (p95 3.3K) are mostly untouched |
| `T2 + sched:sandwich` | the same | `sandwich` | the same | the control, and the answer_room row | Same mechanism. It also spends more on plan, fail and verify turns (6,144) and less on mechanical and stall turns (1,024). The stall tier is the part that differs from `T2_fa`: it keeps thinking on, so the prompt cache survives, where the forced act turns thinking off. Expected within ±2 of answer_room. A gap larger than the spread would say the schedule, not just the budget, acts |
| `Q4_T2 + sched:answer_room` | Qwen4-35B-A3B abliterated (OrcaRouter Mix-33G GGUF), llama.cpp v1.1.1, RTX 5090, `--jobs 1` | `answer_room` (reasoning_budget_tokens 4,096) | Q4_T2's, about 4 h | the `Q4_T2` re-run control (looseness queue); `Q4J_rb` (server budget 8,192 at cap 16,384) | Qwen4's fails end on turns (14 of 17), and empty capped replies are only 9.8% of the turns in those fails. 91 of its 141 empty capped replies held a code draft, and every cut call was a `write_file`. A closed think gives the call 4,096 tokens, which can still be too few for a whole file (a cut call instead of an empty reply). Expected level (±2). What it tests is that the budget costs nothing. Run it only if `Q4J_rb` is not clearly below its control |
| `Q4_T2 + sched:sandwich` (optional) | the same | `sandwich` | about 4 h | the two rows above | The mechanical tier (1,024 after a successful write) shortens the write-test loop turns that Qwen4's turn-limit fails spend. Expected level to +2 |
| `Q4_loose + --fit-context auto` (optional) | the same | `passthrough` + fitting | Q4_loose's (cap 32,768, 2x turns and wall) | `Q4_loose` | `Q4-T2-X2`'s longest unit is estimated near 250K of the 262,144 window. A 32K cap can then overflow, and an overflow counts as a model loss. Fitting turns those requests into a smaller cap. Expected: 0 to 2 units, only on units that reach the window |

Order: Gate 0 on both hosts, then the Spark `answer_room` arm (its stall is
the binding cost), the Qwen4 arms as rig time allows, and `sandwich` after
its `answer_room` partner. With `--temperature 1.0` the proxy can also
replace the out-of-repo proxy of `Q4J_t10`.

### 4a. Gate 0 and the queued arms (2026-12-17 and 18)

**Status (2026-12-25): `T2_rb` and `T2_ar` never ran.** They were moved to
recipe v1.4.5 on 2026-12-18 and Max stopped every outstanding experiment on
2026-12-20 before the queue reached them
([LEFT-OFF-2026-12-20](LEFT-OFF-2026-12-20.md) section 2). Before they run,
Gate 0 must be repeated on the serving recipe (v1.6.1 since 2026-12-24),
with a T2 control on that recipe. The text below is kept as written.

**Gate 0 on TensorFold** (2026-12-17, DeepSeek-V4.1-Flash-1214 (Mia EXL3 v3,
2.9 bpw) on Mia's 1214 recipe v1.4.2, through beast-gate, `--pad-chars
400000`, cap 4,096): `/v1/models` reports `capabilities.thinking_budget:
true`. Without a budget the question thought 6,686 characters (3,616
completion tokens, 68 s); with `thinking_budget: 256`, 649 characters (320
tokens, 4.8 s). Budget **HONOURED**; thinking off **HONOURED** (0 reasoning
characters). The open risk of section 5 ("the dsv41 engine may not support
`thinking_budget`") is closed for this recipe.

**Arms** (Max, 2026-12-18: thinking-budget arms near the end of the Spark
queue). Two, both on DeepSeek-V4.1-Flash-1214 v1.4.2 at T2's turns and wall,
read against that recipe's T2 (DS1214-T2-H11-CACHE-V142, 63/71):

| Arm | Campaign switches | Proxy policy | Why this one |
|---|---|---|---|
| `T2_rb` | T2 + `OPENBEAST_AGENT_MAX_TOKENS=16384` (declared `--reasoning-budget 16384`) | `budget_8k`: `thinking_budget` 8,192 on every request | `Q4J_rb` (55 raw against its control's 52 on Qwen4) on the Spark pair: thinking stops where T2's cap stopped it and the call keeps 8,192 tokens. On Qwen4 every budget-ended reply made a call. A larger per-turn budget, so `budget_of` T2 |
| `T2_ar` | T2 exactly | `answer_room`: `thinking_budget` 4,096 | the same mechanism inside T2's own cap, so a gain does not need a larger budget; shorter turns for a wall-bound model. Read with `T2_rb` for which half acts |

`sandwich` waits for its `answer_room` partner to read (it changes the budget
by turn, a second variable). The Qwen4 `answer_room` arm is not queued:
`Q4J_rb` already measured the budget there, server-wide.

Both arms are defined in `evals/campaigns/v5-thinking-first.json` so the row
names say which they are; a bare campaign run of either without the proxy is
not the arm (the note says so). The ledger rows are in
[HARNESS_NOTES.md](../HARNESS_NOTES.md#thinking-budget-per-request-deepseek-v41-flash-1214-on-the-spark-pair-2026-12-18-never-run).

## 5. Risks and open questions

- **The dsv41 engine may not support `thinking_budget`.** *Closed on v1.4.2
  (section 4a, Gate 0 HONOURED, 2026-12-17); re-probe Gate 0 on every recipe
  revision (now v1.6.1).* The API documents
  the field for both backends, and the CUDA cut path exists, but no source we
  read says that the DeepSeek-V4.1 engine sets the capability flag. Gate 0
  decides. The refusal fallback keeps an arm alive if the flag is off, but such
  an arm measures nothing.
- **A cut think can hurt.** The ledger's prior is that more thinking per turn
  lost at T2's wall (16K below 8K in all three DeepSeek-V4.1-Flash-1017 pairs).
  Here thinking is shortened, not lengthened, but on units whose long thinks
  were productive it is the same trade.
- **A harness change disguised as serving.** The row must carry the policy and
  its sha (`run_arm.sh` puts it in `--model-name`), and the results notes must
  say so. It is not comparable to a row without the proxy as a pure serving
  change.
- **String coupling.** The stall and verify rules read the runner's nudge and
  notice texts. The fixture test catches a rewording in the repo, but not a
  run from an older tree whose strings differ: read the log's `rules` counts
  (`/_schedule/stats`) after the first units.
- **Token estimate.** Fitting uses a character estimate, not the tokenizer. It
  over-counts on purpose. An exact mode would need a `/tokenize` round trip a
  turn.
- **Non-streamed upstream reads** cannot see a client hang-up before the
  reply. The runner's eval client never retries a timed-out turn, and the
  proxy's upstream timeout (7,200 s) is above the runner's (4,096 s at a
  32,768 cap), so the runner always gives up first.
