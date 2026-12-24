# Reply and reasoning limits: see them, change them, in one line

How much a model may think and write in one reply is set in three places.
This page says which one applies to you and gives the one command that
changes each. None of them needs a restart.

## The short version

```bash
# On the rig (spark-1, or the 5090 rig), in ~/openbeast:
scripts/limits.sh                    # every limit in effect and where it comes from
scripts/limits.sh reply 32k          # requests that send no cap now get 32,768
scripts/limits.sh reply default      # back to the configured value (8,192 on the Spark pair)
scripts/limits.sh thinking off       # the gate stops turning thinking on by default
scripts/limits.sh device macbook 16k # one device only

# On a client (the Mac), for opencode:
openbeast-client limits              # what applies per rig
openbeast-client output-limit 64k    # opencode's cap for the active rig; restart opencode
openbeast-client output-limit default

# From the Mac, changing the rig without logging in:
ssh spark-1 '~/openbeast/scripts/limits.sh reply 32k'
```

Keep the quotes in the ssh form: an unquoted `~` expands on the machine you
type on.

## What a reply cap is

`max_tokens` (or `max_completion_tokens`) on a request: the most tokens the
model may produce in **one model call**.

- **It is per call, not per conversation.** An agent that works in many calls
  (read a file, think, edit, run a test) gets the full cap again on each one.
  A long task is not limited by it.
- **Reasoning counts.** With thinking on, the model's reasoning and its
  visible answer share the cap. A model that reasons for 7,000 tokens under
  an 8,192 cap has about 1,200 left for the answer.
- **A reply that hits the cap is cut, not finished.** It ends with
  `finish_reason: "length"`. The OpenBeast runner continues from there by
  itself. opencode does not, which is why it asks for more room.
- **Reasoning does not carry over between calls** unless the client sends it
  back. Each call starts from the conversation as the client holds it.

## Which limit applies to you

| You are | What decides your cap | Default | Change it with |
|---|---|---|---|
| opencode on a client | the client's output limit, sent on every call | 32,768 | `openbeast-client output-limit N` on the client |
| a script or job that sends `max_tokens` | your request | what you send | your request |
| a script or job that sends no cap, through the gate | the gate's reply cap | 8,192 on the Spark pair, none on the 5090 rig | `scripts/limits.sh reply N` on the rig |
| one device that should differ | its row in the device registry | the gate's | `scripts/limits.sh device <id> N` on the rig |
| the rig's own agents (the runner) | `AGENT_MAX_TOKENS` | 8,192 with `deepseek-best` | `openbeast.conf`, then a restart |
| an eval run (`X-OpenBeast-Gate-Defaults: off`) | its own request | the engine's default when it sends none | not changed by any of this |

The gate never changes a cap that a request sends. It only fills one in when
there is none.

opencode 2.3.2 was measured on 2026-12-04 against a local capture server: it
sends `max_completion_tokens` equal to its output limit on every call.
TensorFold honours `max_tokens` and `max_completion_tokens` alike, and
accepted a 65,536 cap on the same day.

## What a bigger cap costs

On the Spark pair, TensorFold reserves a request's whole budget in the shared
524,288-position pool when it admits it: prompt + cap + 18, used or not. A
request with a 32,768 cap holds 24,576 more positions than one with 8,192.
With several agents running, large caps fill the pool, fewer requests run at
once, and cached prompt prefixes are evicted sooner. So:

- **Many agents at once, short replies:** lower the cap (8k to 16k).
- **One long reply or deep reasoning in a single call:** raise it (32k to 64k).

The 5090 rig serves one stream with its own context, so there is no shared
pool to crowd and its gate adds no cap by default.

## `scripts/limits.sh` (on the rig)

```
scripts/limits.sh                         every limit in effect, and where each comes from
scripts/limits.sh reply 32k               the reply cap for a request that names none
scripts/limits.sh reply off               the gate adds no cap (the engine's own default applies)
scripts/limits.sh reply default           back to what openbeast.conf / the profile says
scripts/limits.sh thinking on|off|none    the gate's thinking default (none = adds nothing)
scripts/limits.sh thinking default        back to INFERENCE_THINKING
scripts/limits.sh device <id> 16k|0|default   one device's own cap (0 = never add one)
scripts/limits.sh reset                   drop every live override
scripts/limits.sh schema [on|off|clear]   the serve's declaration for the gate's tool-schema pass
scripts/limits.sh --json                  the same facts, for a program
```

Token counts may be written `16384`, `16k` or `16,384`.

What `show` prints on the Spark pair with nothing overridden:

```
Reply and reasoning limits on spark-aaaa
  reply cap, none sent         8,192 tokens per model call   (openbeast.conf / profile)
  thinking default             on   (openbeast.conf)
  this host's own agents       8,192 tokens per turn (AGENT_MAX_TOKENS, profile deepseek-best)
  ok the running gate confirms both
```

After `scripts/limits.sh reply 32k` the first line reads `32,768 tokens per
model call   (live override)` and a line `without the override` shows what a
`reset` returns to. The last line is the running gate's own answer: `ok`
means it applies what the files say.

**How it works.** `reply` and `thinking` write `.run/gate-limits.json`.
beast-gate checks that file on every request and re-reads it when it has
changed, so the next request gets the new value. `/api/slot` reads the same
file, so `openbeast-client limits` shows the new value too. The override
survives a restart and stays until `default` or `reset` removes it.
`openbeast.conf` is never edited. A file that is missing or cannot be read
overrides nothing: the gate uses the values it started with, never "no
limit". The code is `agents/gate_limits.py`.

**`device`** is `scripts/clients.sh max-tokens`, which the gate also
hot-reloads. A device's own cap wins over the gate-wide one.

**`schema`** is not a limit: it shows and sets `.run/gate-serve.json`, the
serving engine's declaration of whether it needs beast-gate's tool-schema
pass (inline `$ref`s, drop unanchored patterns, required properties first;
off when nothing declares it). The model switch writes it (beast-spark on the
Spark pair, `start.sh` for an engine it launches), so a hand change lasts
until the next switch. `GATE_SCHEMA_INLINE=on|off` in `openbeast.conf` forces
the pass over it. [SPARK_HYDRA.md E7c](SPARK_HYDRA.md#e7c-beast-gate-inlines-ref-in-tool-schemas).

**Thinking.** `on` and `off` set the gate's default for requests that name no
thinking mode; `none` makes the gate add nothing, so the engine decides. A
request that names its own mode keeps it.

## `openbeast-client limits` and `output-limit` (on a client)

```
openbeast-client limits [rig] [--json]
openbeast-client output-limit <tokens|16k|default> [rig]
```

`limits` prints, per rig: the context window per conversation, the cap
opencode sends on every call, and what a request with no cap gets from that
rig's gate. `output-limit` sets opencode's cap for one rig (the active one
when none is named) and rewrites opencode's catalog. Restart opencode, or
start a new session, to pick it up. `default` returns to 32,768. A value
above the model's window is capped to the window.

## Seeing what happened

- `scripts/limits.sh` on the rig: the values, their source, and the running
  gate's confirmation.
- The rig's dashboard, Gate page (`https://<rig>:8447` on the tailnet): the
  "default max_tokens" tile and the count of requests that received it.
- `/gate/metrics` on the rig:
  `openbeast_edge_max_tokens_defaulted_total{device=...}`.
- In a reply: `finish_reason: "length"` means the cap cut it.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `limits.sh` says "the running gate predates live limits" | the gate process started before this feature | restart the command center once: `systemctl --user restart openbeast` |
| `limits.sh` says the gate "did not answer on loopback" | the gate is down or restarting | `scripts/healthcheck.sh`; the printed values are what it will apply |
| `openbeast-client limits` says "the gate adds none, or the rig predates the field" on a rig that does add a cap | the rig's dashboard started before `/api/slot` carried the field | the same restart |
| opencode replies stop mid-sentence | its cap was reached | `openbeast-client output-limit 64k`, restart opencode |
| requests queue although slots are free (Spark pair) | large caps are filling the shared pool | lower the cap: `openbeast-client output-limit 16k`, or `scripts/limits.sh reply 8k` |
| a changed `reply` value does nothing for opencode | opencode sends its own cap, which the gate never changes | change it on the client |

## Not covered here

- The rig's own agents: `AGENT_MAX_TOKENS` in `openbeast.conf`, read at
  start, so it needs a restart.
- The context window (how much conversation fits): that is the model's
  serving configuration, not a limit this page changes.
- Rate and concurrency limits per device: [BEAST_SLOT.md](BEAST_SLOT.md),
  `admission`.

Background on why the Spark pair has a default at all:
[SPARK_HYDRA.md E7a](SPARK_HYDRA.md#e7a-beast-gates-default-max_tokens).
