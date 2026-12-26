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

// Seconds from a message's creation to its first token (its prefill), or
// undefined while that is not known yet.
export function firstTokenS(m) {
  const t = m && m.time ? m.time : {}
  if (typeof t.firstToken !== "number" || typeof t.created !== "number") return undefined
  return Math.max(0, t.firstToken - t.created) / 1000
}

// ttft is the latest TURN's time to first token: its first step's prefill,
// the wait the person saw. It used to be the last completed step's, which in
// a tool-calling turn is the final step with a small, cached prefill, so the
// sidebar understated the wait. stepTtft is that last step's, kept apart.
export function stats(list) {
  const turn = lastTurn(list)
  const done = assistants(list).filter((m) => streamMs(m) !== undefined)
  const last = done.length ? done[done.length - 1] : undefined
  return {
    turn: rateOf(turn),
    reply: last ? rateOf([last]) : undefined,
    session: rateOf(done),
    ttft: turn.length ? firstTokenS(turn[0]) : undefined,
    stepTtft: last ? firstTokenS(last) : undefined,
    replies: done.length,
  }
}

export const fmt = (r) => (r === undefined ? "" : r >= 100 ? r.toFixed(0) : r.toFixed(1))
