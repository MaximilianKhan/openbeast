// OpenBeast tok/s — the arithmetic, kept free of OpenCode imports so it can
// be tested with plain node (tests/test_opencode_tps.py).
//
// A message is an OpenCode session message: { type, time: { created,
// firstToken, streamed, completed }, tokens: { output, reasoning } }.
// Generation speed is what OpenCode's own per-reply footer computes (its
// session.tps setting): generated tokens, output plus reasoning, over the
// time from the first token to the end of the stream. Prefill (time to the
// first token) is reported separately, never folded into the rate.

export function generated(m) {
  const t = m && m.tokens ? m.tokens : {}
  return (Number(t.output) || 0) + (Number(t.reasoning) || 0)
}

export function streamMs(m) {
  const t = m && m.time ? m.time : {}
  if (typeof t.streamed !== "number") return undefined
  const start = typeof t.firstToken === "number" ? t.firstToken : t.created
  if (typeof start !== "number") return undefined
  return Math.max(0, t.streamed - start)
}

function rateOf(msgs) {
  let tok = 0
  let ms = 0
  for (const m of msgs) {
    const d = streamMs(m)
    if (d === undefined) continue
    tok += generated(m)
    ms += d
  }
  if (tok <= 0 || ms <= 0) return undefined
  return tok / (ms / 1000)
}

const assistants = (list) => (Array.isArray(list) ? list : []).filter((m) => m && m.type === "assistant")

// The latest turn: the assistant messages after the last user (or synthetic)
// message. A turn with tool calls has several assistant messages.
export function lastTurn(list) {
  const all = Array.isArray(list) ? list : []
  let i = all.length - 1
  while (i >= 0 && all[i] && all[i].type !== "user" && all[i].type !== "synthetic") i--
  return assistants(all.slice(i + 1))
}

export function stats(list) {
  const turn = lastTurn(list)
  const done = assistants(list).filter((m) => streamMs(m) !== undefined)
  const last = done.length ? done[done.length - 1] : undefined
  let ttft
  if (last && typeof last.time.firstToken === "number" && typeof last.time.created === "number") {
    ttft = Math.max(0, last.time.firstToken - last.time.created) / 1000
  }
  return {
    turn: rateOf(turn),
    reply: last ? rateOf([last]) : undefined,
    session: rateOf(done),
    ttft,
    replies: done.length,
  }
}

export const fmt = (r) => (r === undefined ? "" : r >= 100 ? r.toFixed(0) : r.toFixed(1))
