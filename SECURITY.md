# Security Policy

OpenBeast is a self-hosted AI workstation that deliberately gives a language
model shell, filesystem, and network tools. Security is a design pillar, not
an afterthought — and reports are very welcome.

## Reporting a vulnerability

**Please do not open a public issue for security reports.**

- Use GitHub's **private vulnerability reporting** ("Report a vulnerability"
  under the Security tab), or
- Email the maintainer (address on the GitHub profile) with `[openbeast
  security]` in the subject.

Include: what you found, a reproduction, and the impact as you understand
it. You'll get an acknowledgment within a few days; fixes for confirmed
issues are prioritized ahead of all feature work.

## Scope — what counts

The interesting attack surfaces, in rough priority order (list last
reviewed 2026-12-25; every tailnet port is in the table in
[`docs/BEAST_SLOT.md`](docs/BEAST_SLOT.md) "Remote access"):

1. **RBAC / profile-key bypass** — a guest-keyed or unauthenticated caller
   reaching admin tools on the identity tool server (:3001), or WebUI
   grant-filter escapes.
2. **Identity forgery** — defeating the signed-JWT identity mode, or shard
   escape (one user reading/writing another user's workspace shard through
   the tool layer's *intended* paths).
3. **SSRF / fetch-guard bypass** — `fetch()` reaching loopback, private
   ranges, or metadata services (DNS rebinding is closed by pinning the
   vetted IP for the connect; a proxied fetch is vetted by name only —
   bypasses of either qualify).
4. **Write-guard bypass** — `write_file`/`edit_file` reaching protected
   credential/persistence paths (`.ssh`, `.gnupg`, shell rc files, ...)
   through symlinks, races, or encoding tricks.
5. **Container escape or privilege escalation** in the shipped compose
   posture (cap-dropped searxng, no-new-privileges).
6. **Supply chain** — the pinned deps, the update path, bootstrap, and
   every install that is checked before it runs: a TensorFold release
   installed by `scripts/engine.sh` whose archive does not match its
   `.sha256` or whose `.sha256` does not verify against the vendored
   ed25519 release key; a Basalt pack or other engine install accepted
   past a failed check; a file from `scripts/weights-download.sh` or
   `scripts/fetch-weight.sh` kept when its hash does not match the Hub's
   or `weights.registry`; beast-ark (`scripts/ark.sh`) restoring or
   serving a package whose pin, checksum or signature does not verify; a
   container image or release CLI run by another digest than the one
   pinned.
7. **beast-gate bypass** (`agents/edge.py`, the inference edge, opt-in
   `EDGE_GATE=true`) — reaching an inference endpoint without an enrolled
   device key; escaping the **path allowlist** to touch a route that should
   404 for remote callers (`/lora-adapters`, `/slots`, `/props`,
   `/v1/stream/<id>`, `/infill`); getting a client-supplied `id_slot` or
   identity header through to llama-server; escaping the per-device
   `X-Conversation-Id` namespace to read or cancel another device's stream;
   defeating the per-device rate / in-flight caps; or forging, suppressing,
   or unboundedly growing `.run/inference-audit.jsonl`. A revoked device
   still being served counts, as does a device key leaking into logs,
   metrics labels, or upstream requests.
8. **beast-chat** (`agents/chat_server.py`, opt-in `BEAST_CHAT=true`,
   published at `:8445`) — the one published surface that accepts **writes**,
   and `POST /api/chat/sessions` starts an agent, which is remote code
   execution on the rig. Qualifying: reading a session, transcript or the
   health detail without an identity (tailnet login, chat-scoped device key,
   or the 0600 `.run/chat-local.token`); a login not on `CHAT_OPERATORS`
   reading anything; a write (say / stop / start) with no key, a revoked key
   or one lacking the `chat` scope; any response that distinguishes those
   cases (the uniform 404 exists to close a membership oracle); a forged
   `pid_start` or `cursor` in session `meta`; steering reaching an eval unit
   (`OPENBEAST_EVAL` / `OPENBEAST_TASK_PATHS` set, or no `--steer` on argv);
   a `Host` value outside the trusted-host allowlist reaching a route (DNS
   rebinding); or message text appearing in `.run/chat-audit.jsonl`.
9. **beast-artifact** (`agents/artifact_server.py`, opt-in
   `BEAST_ARTIFACT=true`, published at `:8446`) — the first published
   surface whose *content* is untrusted. Qualifying: a page escaping the
   opaque-origin `sandbox` iframe or the CSP on `/raw/` responses (storage,
   `fetch`, downloads, reaching the shell that frames it, a script from a
   non-pinned origin); a publish arriving from anywhere but loopback with
   the locality token; a lifecycle write (pin, tags, visibility, rollback,
   delete) from off the rig with no device key, a revoked key, or a key
   lacking the `artifact` scope; a login not
   on `ARTIFACT_OPERATORS` (or `CHAT_OPERATORS` as its fallback) reading a
   page, or a private page reaching a login other than its publisher; the
   supporting-file capability token (`/raw/<id>/v/<n>/~<token>/`, an HMAC
   keyed by `.run/artifact-raw.key`) being derivable by a page, or being
   accepted as an *identity*.
10. **The offline bundle** (`scripts/bundle.sh`) — `install` using any file
    whose sha256 is not what `MANIFEST.json` records; `verify --key`
    accepting a manifest whose signature does not verify against the
    allowed-signers file for the stated namespace (`openbeast-bundle`);
    `install` treating an *unsigned* bundle as anything but "unsigned, said
    out loud"; a bundled wheel or weight that the repo-side lock or
    `weights.registry` would reject being installed anyway; or a source
    archive with symlinks extracting outside `llama.cpp/`.
11. **beast-den** (`agents/den_api.py` and `agents/den*.py`, opt-in
    `BEAST_DEN=true`, mounted inside beast-chat on `:8445`) — a den write is
    operator code execution by design, so the bar is the separation around
    it. Qualifying: reading a terminal's screen or stream without both an
    identity and a key with `den-read` or `den`; typing, resizing or
    starting a terminal without a `den` key (a `chat` key must never be
    enough), or without the writer lease; a revoked or expired key, or an
    expired per-scope `scope_expires`, still being served, including on an
    open stream; any response that tells those refusals apart (every one is
    404); a client-supplied command line reaching a program (recipes are
    resolved on the host); a start without its confirmed plan sha256; an
    eval entry point started through any recipe, or an agent recipe started
    while the eval-arm lock is held on that host (the lock is per host: an
    arm driven from another machine holds none there); terminal input text (or a hash of it)
    in `.run/den-audit.jsonl`; a `den` key granted to a `server`-class
    device or a phone's `den` outliving its expiry ceiling; the OpenCode
    proxy forwarding a denied path or the caller's credentials; or, in mode
    S, a program escaping the `beast-den-run` fence. See
    [`docs/BEAST_DEN.md`](docs/BEAST_DEN.md) §2 for the residual risks that
    are stated, and so not findings.
12. **beast-diffusion** (`agents/video_server.py`, `agents/video/`,
    `scripts/video.sh`; an experiment on the RTX 5090 rig, whose page
    `start.sh` starts when `~/beast-video` exists). It has **no accounts by
    design**: any device that can reach its page can submit, cancel and
    delete jobs, edit presets and settings, upload pictures, and download
    every stored clip and picture. It also takes the GPU for one job at a
    time. So the boundary is the network, and these qualify: the page
    reachable from anything beyond loopback, the rig's own tailnet address
    (`BEAST_VIDEO_BIND=tailnet`) or its `tailscale serve` mount (`:8448`,
    `BEAST_VIDEO_TS_PORT`); ComfyUI (`127.0.0.1:8188`) reachable from off
    the rig, or a request getting an arbitrary ComfyUI graph or custom node
    run instead of the one the workflow builder writes; a job, preset or
    upload request reading, writing or deleting a file outside the clips
    folder (`BEAST_VIDEO_DIR`) or the model folders; and an upload run as
    anything but an image. Keeping the GPU busy with a long queue is denial
    of service against your own box (out of scope below).
13. **The read-only published surfaces**: `/api/slot` on `:8444`, the
    status dashboard mounted by hand on `:8447` (GET only), and SearXNG on
    `:8889` (unauthenticated on purpose). Qualifying: any of them accepting
    a write; the `:8444` mount answering on any path but `/api/slot`; a
    field leaving the documented schema that carries a secret (a key, a
    token, a conf value, a prompt or reply); or SearXNG used to reach a
    loopback or private address on the rig. ntfy on `NTFY_TS_PORT` is open
    to the tailnet unless `NTFY_DEFAULT_ACCESS` says otherwise, and that is
    stated, not a finding.
14. **beast-noca** (`scripts/noca.sh`, `openbeast-client noca`) — the
    gate key reaching a command line, a config file, the sandbox or VM, an
    environment dump or a log; or NOCA's model calls going anywhere but
    through its router to beast-gate.
15. **The Spark fabric** (`scripts/backends/spark-guard.sh`) — the
    engines' unauthenticated control ports (the TensorFold TCPStore, NCCL
    bootstrap, the recipes' `MASTER_PORT`, the vLLM store) reachable over
    the tailnet or the LAN while the guard reports itself current.
16. **The cross-harness seal** (`evals/xharness/`) — a sealed unit reaching
    the network beyond loopback without a canary hit being recorded, or
    reading the sealed eval tree (`evals/refs`, hidden tests) it is denied.

Out of scope: attacks requiring the attacker to already BE the admin Unix
user; the model "misbehaving" within the permissions it was legitimately
granted (that's the sandboxing roadmap, not a vulnerability); denial of
service against your own box.

## Threat model, briefly

Default deployment is loopback-only with Tailscale as the remote boundary
and per-profile keys + signed identity as the in-stack boundaries. The
kernel-level sandbox (Landlock/seccomp via Sandlock) is opt-in and
documented in `docs/SANDBOXING.md`; `docs/RBAC_PLAN.md` documents the
authorization model and its history honestly, including known gaps.

**Two identity layers, on different axes.** The `:3001` identity tool server
authenticates the **human** (WebUI user → RBAC tier → per-user file shard →
tool audit). beast-gate on `:8090` authenticates the **device** (enrolled key
→ rate limits → inference audit). A device key is not a WebUI role and grants
no tool access; a WebUI login is not a device key. Before beast-gate the
inference path had **no identity at all** — every user, laptop, and spawned
agent collapsed into one anonymous caller, because llama.cpp itself has no
concept of a user.

**Stated plainly, because it is the most common misreading:** by default
(`EDGE_GATE=false`, no `LLAMA_API_KEY`) `setup-tailscale.sh` does not publish
`:8443` at all, and doctor FAILs a keyless raw mount. Publishing it without
the gate — behind a shared `LLAMA_API_KEY`, or keyless with
`--i-accept-open-inference` — exposes llama-server's *entire* route table to
the tailnet, not just chat. That is an explicit choice for a tailnet you
fully own, and the tailnet is the perimeter (`tailscale funnel` is never
used, anywhere). It is **not** a suitable posture for a tailnet containing
devices or people you don't control; that is what `EDGE_GATE=true` plus
per-device enrollment is for. See [`docs/BEAST_SLOT.md`](docs/BEAST_SLOT.md).

**Remote clients run their own tool stack.** An OpenBeast client executes
files, shell, and agents on the *client's* machine; the rig only generates
tokens. RBAC deliberately does not apply to that path (it is a single-user
device). The consequence worth internalizing: file contents a client agent
reads travel to the rig as model context, so the promise is *"nothing leaves
your tailnet"*, not *"nothing leaves this machine"*.

**Two more published surfaces, each with a third identity rule.** beast-chat
(`:8445`) and beast-artifact (`:8446`) are opt-in, bind loopback, are
published separately from `:8443`, and are deliberately *not* behind
beast-gate (the gate is inference-shaped; teaching it a per-path upstream
map for one consumer is more risk than a second port). Reads on both need a
tailnet identity their operator list allows — an unlisted login gets 404,
never 403. Anything that **changes state** needs more: on beast-artifact,
publishing never leaves loopback (the CLI proves locality with a 0600 token no
browser can read), and lifecycle writes (pin, tags, visibility, rollback,
delete) additionally accept an identified tailnet reader presenting an
enrolled device key with the `artifact` scope; on beast-chat, a write needs an enrolled device key
carrying the `chat` scope, because a proxy-injected login header is forgeable
by anything already on the box and starting an agent is a shell. Model-
authored pages are treated as hostile and render in an opaque-origin sandbox
under CSP. Details: [`docs/BEAST_CHAT.md`](docs/BEAST_CHAT.md),
[`docs/BEAST_ARTIFACT.md`](docs/BEAST_ARTIFACT.md).

**Supply chain, and what a hash does not prove.** Container images are
digest-pinned, every model weight is sha256-pinned in `scripts/weights.registry`
except rows still marked `PENDING` (no hash yet; today one vision projector,
`mmproj-Qwen3.8-Flash-Next-Uncensored-F16.gguf`), which `fetch-weight.sh`
downloads from the repo's moving `main` and installs unverified unless
`WEIGHT_ENFORCE=strict`, and the Python closure is hash-pinned in `agents/requirements.lock`
(installed with `--require-hashes`; bootstrap never falls back to the
unpinned file on a hash mismatch). The offline bundle (`scripts/bundle.sh`)
carries all of that across an air gap with every file's sha256 in
`MANIFEST.json` — which proves **integrity** (the bundle did not change in
transit) and nothing about **authenticity**: whoever can write to the stick
can rebuild the manifest around their own payload and every hash then
verifies. That is why `sign` / `verify --key` exist (ssh-keygen -Y against an
operator-supplied allowed-signers file; no key material in the repo). Wheels
and weights have a second, repo-side check that a rebuilt manifest cannot
touch; the images and the llama.cpp source have only the signature, so an
unsigned bundle is accepted but *said* to be unsigned rather than trusted
silently.

## Supported versions

The latest tagged release plus `main`. (v1.0 went public 2026-07-13; the
pre-public "`main` only" policy no longer applies.)
