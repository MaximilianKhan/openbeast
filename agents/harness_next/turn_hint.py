"""The "several tool calls in one reply cost one turn" hint, and how to size it.

What the runner does today (agents/runner.py, harness11, read only):

- `for iteration in range(1, max_iter + 1)` (run_agent): ONE iteration is ONE
  model reply. `budget_line` tells the model "you have N tool turns (model
  replies)".
- Every call of a reply runs inside that one iteration (`for tc in
  message.tool_calls`), so a reply with a write_file and a bash costs one
  turn, the same as a reply with one call. Nothing in the prompt says so.
- The request does not send `parallel_tool_calls`. The engines return
  several calls anyway: in our transcripts 0.6% (Hy4 on vLLM) to 6.6%
  (DeepSeek-V4.1-Flash-1017 on TensorFold) of replies carry two or more, and
  Qwen3.8 on llama.cpp 6.1% (evals/audit/next_era_replay.py --multi).
- Caveat the hint must respect: the 8,192-token cap covers the whole reply,
  so a write_file and its test in one reply share one cap. Qwen4's cap binds
  on writes (HARNESS_LOOSENESS section 3), so batching a big write raises its
  cut-call risk. The hint therefore says: batch SMALL steps.

Can it ship without an era change? Era files are system-prompt.md,
agents/runner.py, agents/tools.py, SUITE_VERSION, HARNESS_VERSION, vlib.py
(evals/cache.py CONTEXT_FILES) plus run_eval's HARNESS_FUNCTIONS. So not in
the system prompt and not in budget_line. The one channel that reaches every
unit without an era file is the packs channel: run_eval.packs_flag appends
the frozen algorithmic pack (OPENBEAST_ALGO_PACK=1) to every unit's
--context-file, and packs_flag is NOT in HARNESS_FUNCTIONS. A hint pack
needs the same few lines there (a switch and a file), which moves the
`pack1-<sha8>` cache component, not the era. That is a non-era code change
to run_eval.py; it is not made in this spike (spike rule: additive only).
See the report for the fingerprint check.
"""
from __future__ import annotations

HINT = (
    "Turn economy: a turn is one reply, however many tool calls it holds. When steps do not "
    "depend on each other's output, make them in ONE reply: for example write a small test "
    "file and run it, or read two files. Keep each reply under the output cap: a large "
    "write_file goes alone, then its check in the next reply.\n"
)

WRITES = ("write_file", "edit_file")
READS = ("read_file", "list_files", "grep")


def batchable_pairs(replies: list[list[tuple[str, dict, str]]], *, small_chars: int = 6000) -> dict:
    """Count adjacent single-call replies that one reply could have held.

    `replies`: per reply, its calls as (name, args, result). Counted:
      write_then_run   a reply whose only call is a SMALL write/edit that
                       succeeded, followed by a reply whose only call is bash
                       (the run did not need the write's acknowledgement)
      read_then_read   two adjacent single reads (read_file/list_files/grep)
    A pair is counted once; the second reply of a pair cannot start another.
    """
    out = {"write_then_run": 0, "read_then_read": 0, "replies": len(replies),
           "multi_call_replies": sum(1 for r in replies if len(r) >= 2)}
    i = 0
    while i + 1 < len(replies):
        a, b = replies[i], replies[i + 1]
        if len(a) == 1 and len(b) == 1:
            (na, aa, ra), (nb, _, _) = a[0], b[0]
            size = len(str((aa or {}).get("content", "") or (aa or {}).get("new_string", "")))
            ok = (ra or "").startswith(("Wrote", "Edited"))
            if na in WRITES and ok and nb == "bash" and size <= small_chars:
                out["write_then_run"] += 1
                i += 2
                continue
            if na in READS and nb in READS:
                out["read_then_read"] += 1
                i += 2
                continue
        i += 1
    return out
