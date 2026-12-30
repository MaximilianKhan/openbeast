# Tutorials — the beast family, one walkthrough each

[All guides](README.md) · [Feature catalog](../HANDBOOK.md#what-ships) · [Controller walkthrough](BEAST_OPERATOR_V2.md#example) · [Terminal session](OMP.md) · [Nightly reports](BEAST_REFRESH.md)

Every walkthrough below is copy-pasteable on a rig that has run
`./bootstrap.sh`. Each says what you should see, and each stops at the point
where the deeper document takes over. Nothing here is aspirational. When each
section was last checked: every walkthrough that existed at v1.5.0 was run
against the scripts as they shipped in v1.5.0 (2026-09-17); beast-artifact
and beast-chat were re-checked against the scripts' argument parsers on
`main` (2026-09-30); beast-island postdates v1.5.0 and its commands were
checked against the argument parsers of `start.sh` and `agents/island.py` on
`main` (2026-11-15), not run through a real outage. The rows after
beast-campaign in the table below are pointers only: features shipped after
v1.5.0 that have no walkthrough on this page yet. Start at their own
document; nothing on this page was checked against them.

| Feature | Walkthrough | The full document |
|---|---|---|
| beast-assist 🔧 | [the compiler in the agent loop](#beast-assist--the-compiler-in-the-agent-loop) | [LANG_AWARENESS_PLAN.md](LANG_AWARENESS_PLAN.md) |
| beast-lang 📚 | [the offline language library](#beast-lang--the-offline-language-library) | [BEAST_LANG_PLAN.md](BEAST_LANG_PLAN.md) |
| beast-artifact 🎨 | [a URL for a page the model wrote](#beast-artifact--a-url-for-a-page-the-model-wrote) | [BEAST_ARTIFACT.md](BEAST_ARTIFACT.md) |
| beast-watch 📊 | [trace a slowdown](#beast-watch--trace-a-slowdown) | [BEAST_WATCH.md](BEAST_WATCH.md) |
| beast-chat 📱 | [watch and steer the rig from a phone](#beast-chat--watch-and-steer-the-rig-from-a-phone) | [BEAST_CHAT.md](BEAST_CHAT.md) |
| beast-slot 🎰 | [a laptop that thinks on the rig](#beast-slot--a-laptop-that-thinks-on-the-rig) | [BEAST_SLOT.md](BEAST_SLOT.md) |
| beast-gate 🛡️ | [per-device keys for the inference port](#beast-gate--per-device-keys-for-the-inference-port) | [BEAST_SLOT.md § beast-gate](BEAST_SLOT.md) |
| Air-gap 🔌 | [install a rig that has no internet](#air-gap--install-a-rig-that-has-no-internet) | [INSTALL.md § Offline](INSTALL.md) |
| beast-island 🏝️ | [keep working through a power outage](#beast-island--keep-working-through-a-power-outage) | [BEAST_ISLAND.md](BEAST_ISLAND.md) |
| beast-campaign 🧪 | [measure something without lying to yourself](#beast-campaign--measure-something-without-lying-to-yourself) | [BEAST_CAMPAIGN_PLAN.md](BEAST_CAMPAIGN_PLAN.md) |
| Engine switching (`scripts/engine.sh`) | no walkthrough yet | [ENGINES.md](ENGINES.md) |
| beast-recipe | no walkthrough yet | [BEAST_RECIPE.md](BEAST_RECIPE.md) |
| beast-hydra (the Spark pair) | no walkthrough yet | [SPARK_HYDRA.md](SPARK_HYDRA.md), [BEAST_HYDRA.md](BEAST_HYDRA.md) |
| beast-docs | no walkthrough yet | [BEAST_DOCS.md](BEAST_DOCS.md) |
| beast-ark | no walkthrough yet | [BEAST_ARK.md](BEAST_ARK.md) |
| beast-noca | no walkthrough yet | [BEAST_NOCA.md](BEAST_NOCA.md) |
| beast-diffusion (experimental) | no walkthrough yet | [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md) |
| beast-den (off by default, deployed nowhere yet) | no walkthrough yet | [BEAST_DEN.md](BEAST_DEN.md) |

A convention used throughout: `openbeast.conf` keys are shown with `>>`, and
every change to it needs `./stop.sh && ./start.sh -d` to take effect unless
the walkthrough says otherwise.

---

## beast-assist — the compiler in the agent loop

**What you get:** every time an agent writes or edits a source file, the
language's real checker runs and its verdict is appended to the tool result.
The model finds out at write time that its stale-stdlib call does not
compile, instead of at the end.

```bash
echo 'BEAST_ASSIST=1' >> openbeast.conf
./stop.sh && ./start.sh -d
```

That is the whole setup. To see it work without waiting for a model, call the
primitive directly — this is exactly what the agent's `write_file` does:

```bash
mkdir -p /tmp/ba && cat > /tmp/ba/hello.zig <<'Z'
const std = @import("std");
pub fn main() !void {
    const out = std.io.getStdOut().writer();   // zig 0.11-0.15 idiom
    try out.print("hi\n", .{});
}
Z
BEAST_ASSIST=1 python3 -c "
import sys; sys.path.insert(0, 'agents'); import tools
print(tools._run_diagnostics('/tmp/ba/hello.zig'))"
```

You should see the block the model would see:

```
── diagnostics (zig) ──
/tmp/ba/hello.zig:3:21: error: root source file struct 'std' has no member named 'io'
…
hint: 'io' is not in std — did you mean Io?
fix: zig 0.16 has no std.io / std.fs.File: declare `pub fn main(init: std.process.Init) !void`, …
── 1 error ──
```

Three things to know:

- **Which languages:** zig (full Sema), rust, go (`go vet`), C/C++ (gcc/g++),
  python (`py_compile`), shell (`shellcheck`). A missing toolchain no-ops
  silently; a non-source file never touches a checker.
- **What it costs:** nothing when idle; when active, a checker run per write
  (typically 0.1–2 s, logged to `OPENBEAST_DIAG_TIMING_LOG` if set).
- **What it is worth:** measured, honestly, in
  [LANG_AWARENESS_PLAN.md](LANG_AWARENESS_PLAN.md): the mechanism replicates
  with zero regressions; the suite-level effect is small. It ships because it
  is free and harmless, and the default stays off until an arm measures a
  decisive effect.

Turn it off: `BEAST_ASSIST=0` (or remove the line) and restart.

---

## beast-lang — the offline language library

**What you get:** the installed toolchain becomes the ground truth for what a
language *has*, every migration claim in the corpus is compile-verified on
your box, and a model can ask (`language_reference`) or be told (the
escalation card) instead of guessing from its training cutoff.

### 1. See what the rig already knows

```bash
./scripts/lang-library.sh list      # the acquired corpus (L0), with provenance
./scripts/lang-library.sh verify    # compile every claim on THIS rig's toolchains
./scripts/lang-library.sh pack zig  # the ≤2k-token pack a model would receive
./scripts/lang-library.sh escalation  # which languages the escalation index serves HERE
```

`escalation` prints one line per language, ending `-> served` or `-> NOT
SERVED (index 16.2.1, installed 16.2.2)`: the committed index serves cards
only where the installed toolchain is the exact release that built it, so a
distro compiler update turns that language's cards off. `./scripts/doctor.sh`
shows the same lines. The committed index is not rebuilt on a host for this:
it is part of the escalation arm's measured treatment.

`verify` prints one line per claim and ends with a count like `VERIFIED=25`.
A claim is VERIFIED only if its OLD form **fails** and its NEW form
**compiles** here; anything else is labelled and not served.

### 2. Acquire the corpus (connected box, one-off)

```bash
./scripts/lang-library.sh acquire            # all wired languages
./scripts/lang-library.sh acquire python zig # or just these
./scripts/lang-library.sh check              # what is on disk vs its manifest
```

Every artifact lands under `../openbeast-lang-library/<lang>/` with a
provenance manifest (source URL resolved at fetch time, sha256, licence,
fetch date). Under `OFFLINE=true`, `acquire` refuses and the rest still works.

### 3. Ask it something

From chat or OpenCode (admin profile), the model has a `language_reference`
tool. From the shell, the same thing:

```bash
python3 -c "
import sys; sys.path.insert(0, 'agents'); import mcp_server as m
f = getattr(m.language_reference, 'fn', m.language_reference)
print(f('zig', error=\"main.zig:3:21: error: root source file struct 'std' has no member named 'io'\"))
print(f('python', topic='imp'))
print(f('cobol'))"
```

The first prints the confirmed card (`std.io` and `std.fs.File` are gone;
here is the 0.16 form). The second prints what the verified corpus says about
`imp`. The third says which languages this rig can serve and stops — **it
does not guess**; a miss is "no verified reference for …".

### 4. Let a model draft new claims (needs the GPU; the verifier decides)

```bash
./scripts/lang-synthesize.sh draft python --dry-run     # the prompts it WOULD send
OPENBEAST_LANG_SYNTH_URL=http://localhost:8080/v1 \
  ./scripts/gpu-lease.sh run "beast-lang P3 python" -- \
  ./scripts/lang-synthesize.sh draft python
./scripts/lang-synthesize.sh status                     # what awaits review
./scripts/lang-synthesize.sh promote <staging.json> --all
```

Drafts go through the real verifier and land in a **staging** file the
served packs never read; `promote` re-verifies and moves them. There is no
default endpoint on purpose, and it refuses while someone else holds the GPU
lease.

### 5. Which languages a deployment serves

`LANG_PACKS=auto` (the default) serves every language whose toolchain is
installed and whose claims verify; `LANG_PACKS=zig,python` narrows it;
`LANG_PACKS=off` disables packs. Inspect with `./scripts/lang-library.sh pack`.
The escalation card inside beast-assist (`BEAST_ESCALATE=1`) is the one part
still pending its A/B — see the plan's §10.

---

## beast-artifact — a URL for a page the model wrote

**What you get:** a report, a table, a dashboard or a small tool arrives as a
durable, versioned link on your tailnet instead of a wall of chat text, and
you can pin, tag, share and delete it from your phone.

```bash
echo 'BEAST_ARTIFACT=true'                 >> openbeast.conf
echo 'ARTIFACT_OPERATORS=you@example.com'  >> openbeast.conf   # your tailnet login
./stop.sh && ./start.sh -d
./scripts/setup-tailscale.sh --publish-artifact     # once; needs sudo
```

`ARTIFACT_OPERATORS` matters more than it looks. Everything the rig publishes
is owned by the rig, and the first login on that list is the rig's admin: the
one who can open the rig's private pages from a phone. Leave it out (and
`CHAT_OPERATORS`, which it falls back to) and every `publish` warns that the
page opens for nobody yet.

Publish something from the shell:

```bash
cat > /tmp/hello.html <<'H'
<title>Hello, beast</title>
<style>body{background:#111;color:#eee;font:16px system-ui;padding:2rem}</style>
<h1>It works</h1><p>Published from the shell.</p>
H
./scripts/artifact.sh publish /tmp/hello.html --title "Hello, beast"
```

```
Published "Hello, beast" → https://<rig>.<tailnet>.ts.net:8446/a/6f1c2a3e-…  (v1)
  id:    6f1c2a3e-…
```

Open that on your phone (the Tailscale app must be connected). Then:

```bash
./scripts/artifact.sh publish /tmp/hello.html --id <id> --label "second draft"   # same URL, v2
./scripts/artifact.sh versions <id>          # every version, which one is current
./scripts/artifact.sh rollback <id> 1        # move the URL back to v1
./scripts/artifact.sh pin <id>               # pinned pages sort first
./scripts/artifact.sh tag <id> demo notes    # replaces the tags; the gallery filters by them
./scripts/artifact.sh visibility <id> tailnet   # let every tailnet login read it (default: only you)
./scripts/artifact.sh list                   # 25 rows; --all, --tag demo, --json
```

**From the phone.** Reading needs only your tailnet login. To manage a page
there too, enroll the phone with the `artifact` scope (one key can carry
`chat` as well — `--scope chat --scope artifact`):

```bash
./scripts/clients.sh enroll phone --label "My phone" --scope artifact \
    --login you@example.com          # your tailnet login; prints the key once
```

`--login` binds the key to your login, so nobody else's header can use it.
A phone enrolled without it: `./scripts/clients.sh rotate phone --login
you@example.com` (a new key; paste it again).

Open the page, tap **⋯**, paste the key under *Device key*. The Manage sheet
then pins, tags, shares (with a confirm) and deletes (type the page id to
confirm). Publishing stays on the rig.

**Housekeeping.** A page holds up to 200 versions:

```bash
./scripts/artifact.sh prune <id> --keep 5 --yes          # keep the URL, the current and the newest 5
./scripts/artifact.sh remove <id> --version 2 --yes      # one old version
./scripts/artifact.sh remove <id> --yes                  # the whole page
```

`ARTIFACT_RETAIN_DAYS=90` in `openbeast.conf` would delete unpinned pages
nobody updated for 90 days, once a day. It is off unless you set it.

In chat, it is one sentence — *"write me a page comparing X and Y and
publish it"* — and the model answers with the link. Supporting files
(`--file app.js=dist/app.js`) are served next to the page. Until the port is
published, links are `http://localhost:3004/…` and the tool says so; a
browser cannot open the loopback viewer (it refuses anonymous callers).

What the page can and cannot do, and why it is treated as hostile:
[BEAST_ARTIFACT.md § The security posture](BEAST_ARTIFACT.md#the-security-posture).
Who owns what, and upgrading a rig that already has pages:
[BEAST_ARTIFACT.md § Visibility](BEAST_ARTIFACT.md#visibility).

---

## beast-watch — trace a slowdown

On the command center of a running stack, enable the dashboard and check
the serving snapshot.

```bash
./scripts/ext.sh enable dashboard
./scripts/ext.sh restart dashboard
curl -fsS 'http://127.0.0.1:3002/api/serving?window=15m' | python3 -m json.tool | head -40
```

Open <http://127.0.0.1:3002/#/serving> on that machine. During a request,
compare **running** with **waiting**. A queue can make a new conversation
feel slow even while other users receive tokens quickly. Check **Nodes**
for heat or memory pressure and **Events** for the same time period.

With a [four-Spark ring](../extensions/dashboard/RING.md), tap a number in
**Overview** to inspect both paths. A zero rate can mean the model is idle.
A failed probe or an inactive port deserves investigation.

[Take this view to your phone](BEAST_WATCH.md#on-a-phone) or
[ask a question about the readings](BEAST_WATCH.md#ask-beast-watch).

---

## beast-chat — watch and steer the rig from a phone

**What you get:** every agent and every long job on the rig becomes a
session with a live transcript you can attach to from a phone, send a message
to, pause, stop, export, and get a notification about when it ends.

```bash
echo 'BEAST_CHAT=true'                 >> openbeast.conf
echo 'CHAT_OPERATORS=you@example.com'  >> openbeast.conf   # your tailnet login
./stop.sh && ./start.sh -d
./scripts/setup-tailscale.sh --publish-chat                # once; needs sudo
./scripts/clients.sh enroll phone --label "My phone" --scope chat
# phone already enrolled for beast-artifact? enroll refuses a second time;
# add the scope to the key it has instead:
#   ./scripts/clients.sh scope phone add chat
```

The enroll command prints a key **once**. Open
`https://<rig>.<tailnet>.ts.net:8445` on the phone, tap 🔑 and paste it
(reading needs only your tailnet login; steering, stopping and starting need
the key). Then **Add to Home Screen**: it installs as an app.

Now give it something to watch:

```bash
./scripts/job.sh run --title "long build" -- bash -c 'for i in $(seq 1 60); do echo tick $i; sleep 5; done'
./agent.sh --steer "list the five largest files under /tmp and explain what they are"
```

Both appear in the console within a second. (`--steer` is what registers an
agent as a session; without it an `agent.sh` run is invisible to the console
and has no inbox.) Attach to the agent, type *"skip anything under 1 MB"* —
it lands at the agent's next turn boundary, and the transcript shows `steer`
when it does. **Pause** holds it at the next turn; **Resume** lets it go on.
Stop the job from the phone; the ledger records `stopped`, and its
`meta.stop_requested_by` names who asked.

**Start from the phone.** Tap **+**. *Agent* takes a task; *Job* takes one of
your presets or a custom command. **Review…** shows exactly what will run;
**Start** runs it. Presets are a file you write on the rig:

```bash
cat > .run/chat-presets.json <<'J'
{"presets": [
  {"name": "doctor", "title": "openbeast doctor", "cmd": "./scripts/doctor.sh",
   "description": "health check"}
]}
J
chmod 600 .run/chat-presets.json      # anything looser and the file is ignored
```

**Keep a transcript.** With beast-artifact on, **Export** publishes the
session as a private page owned by your login, secrets scrubbed, and the page links back
to the session.

**Get told when it ends** (optional). The ntfy extension runs a push server
on the rig; the phone's ntfy app subscribes to it over the tailnet:

```bash
./scripts/ext.sh enable ntfy
echo 'CHAT_NOTIFY_URL=http://127.0.0.1:3005/openbeast-<long-random-topic>' >> openbeast.conf
./stop.sh && ./start.sh -d
./scripts/setup-tailscale.sh --publish-ntfy                # :8447, or NTFY_TS_PORT (extensions/ntfy/README.md)
```

In the ntfy app, subscribe to that topic on
`https://<rig>.<tailnet>.ts.net:8447`, then tap **Test alert** in the
console's 🔑 sheet. A notification is the title, the state and a link, never
transcript text. On iOS, read the relay caveat in
[extensions/ntfy/README.md](../extensions/ntfy/README.md) first.

From the rig, the same ledger:

```bash
./scripts/job.sh list                 # every job: state, age, title
./scripts/job.sh show <id>            # record + the last 20 log lines
./scripts/job.sh stop <id>            # SIGTERM the group, SIGKILL after 45 s (grace + 15)
./scripts/doctor.sh | grep -i chat    # health row + auth posture
```

Under `./start.sh -d` (as above), sessions started from the console run in
their own memory-capped systemd scope, so `./stop.sh` never takes them with
the stack. A foreground `./start.sh` gives them no scope and no cap. What the
stream guarantees (reattach by byte offset, no gaps, no duplicates) and the
auth model: [BEAST_CHAT.md](BEAST_CHAT.md).

---

## beast-slot — a laptop that thinks on the rig

Choose OpenCode or [Oh My Pi](OMP.md) on your Mac or Linux laptop.
Project tools run locally. The rig handles inference and receives the
context sent by the client, including tool results.

On the rig, put a key in front of inference first. `setup-tailscale.sh`
leaves `:8443` unpublished unless beast-gate (`EDGE_GATE=true`) or a shared
`LLAMA_API_KEY` is set (or you pass `--i-accept-open-inference`). With the
gate, enroll the laptop and keep the key it prints:

```bash
echo 'EDGE_GATE=true' >> openbeast.conf
./stop.sh && ./start.sh -d
./scripts/clients.sh enroll laptop --label "Work laptop"     # prints the key once
```

Then publish inference plus the two discovery surfaces:

```bash
./scripts/setup-tailscale.sh --publish-slot --publish-searxng
```

On the laptop (Tailscale connected to the same tailnet), paste the key when
prompted:

```bash
git clone https://github.com/MaximilianKhan/openbeast && cd openbeast
./scripts/setup-client.sh --host <rig>.<tailnet>.ts.net --api-key-stdin
openbeast-client status
```

```
=== OpenBeast client status ===
  ✓ env file (~/.openbeast-client.env)
  ✓ venv has mcp + openai
  ✓ tailscale up
  ✓ rig model API reachable (https://<rig>.<tailnet>.ts.net:8443/v1)
  …then the rig's actually-loaded model, context and busy slots from /api/slot
```

To try Oh My Pi, run `openbeast-client omp install` once, then
`openbeast-client omp doctor`. In a trusted checkout, start
`openbeast-client omp` and ask it to locate the test command. Check
the proposed command before approving it.

For OpenCode, run `opencode` in your project. `bash`, `grep` and file edits run on the
laptop; every token comes from the rig. `openbeast-client agent "…"` runs an
autonomous agent the same way. `--local-search` runs SearXNG on the laptop
instead; `openbeast-client uninstall` removes client mode.

Read the trust model before joining a rig you do not own — the rig's model
emits the tool calls your laptop executes: [BEAST_SLOT.md](BEAST_SLOT.md).

---

## beast-gate — per-device keys for the inference port

**What you get:** `:8443` stops being a straight map onto llama-server's whole
route table and becomes an identity-aware edge: per-device keys, an OpenAI
route allowlist, rate and in-flight caps, an inference audit trail.

```bash
echo 'EDGE_GATE=true' >> openbeast.conf
./stop.sh && ./start.sh -d
./scripts/clients.sh enroll laptop --label "Work laptop"     # prints the key once
./scripts/clients.sh list
```

On the laptop, hand the key to the client: `./scripts/setup-client.sh --host
<rig> --api-key-stdin`, then paste the key (it stays out of `ps`). Revoke a device with `./scripts/clients.sh revoke
laptop`; the next request 401s. `./start.sh` prints the gate's auth mode
(`auth=closed` until the first device is enrolled), and
`.run/inference-audit.jsonl` records every inference call by device.

---

## Air-gap — install a rig that has no internet

**What you get:** a signed bundle built on a connected box that installs
everything on a rig that will never see the network.

On the connected box (same OS family and Python as the target):

```bash
./scripts/pydeps.sh verify                              # the lock matches requirements.txt
./scripts/bundle.sh build /media/usb/openbeast --with-weights
./scripts/bundle.sh sign  /media/usb/openbeast --key ~/.ssh/openbeast-bundle
./scripts/bundle.sh show  /media/usb/openbeast
```

On the rig:

```bash
# copy the checkout over (the bundle's source/ holds the llama.cpp tarball, not the repo)
./scripts/bundle.sh verify  /media/usb/openbeast --key ~/.config/openbeast/allowed-signers --identity you@example.com
./scripts/bundle.sh install /media/usb/openbeast --key ~/.config/openbeast/allowed-signers --identity you@example.com
echo 'OFFLINE=true' >> openbeast.conf
./bootstrap.sh
```

`verify` refuses a bundle whose manifest was rebuilt, not just one whose files
changed — hashes are integrity, the signature is authenticity. `install`
re-checks both before using anything, but only checks the signature when it
gets `--key` too: without it, it warns and trusts the medium's own manifest,
so a bundle rewritten after `verify` would install. `OFFLINE=true`
makes every step that cannot succeed without the network refuse and say which,
instead of stalling on a connect timeout. `./scripts/doctor.sh` then reports
the rig's offline self-sufficiency. Details and what each step does
differently offline: [INSTALL.md § Offline](INSTALL.md).

---

## beast-island — keep working through a power outage

**What you get:** the rig keeps its intelligence running on its UPS when an
outage takes the router (and the internet) down. Only the web tools stop, and
they say so at once instead of stalling. Full reference:
[BEAST_ISLAND.md](BEAST_ISLAND.md).

**Nothing to set up.** `ISLAND=auto` is the default. While the stack runs, a
watcher probes the internet every 15 s. About 90 to 120 s after the route dies
the rig islands; when it has been back for two probes in a row, it rejoins:

```bash
./start.sh -d                      # normal start; islands by itself if the internet drops
python3 agents/island.py status    # online (watching…) | ISLAND MODE since … — why
./start.sh --status                # same line, plus the watcher's pid
```

**Power came back before the router?** Just start normally. A launch that
finds no route boots islanded: no image pulls, and Open WebUI starts in its
offline mode so it doesn't stall downloading models.

**Know the internet is gone (or want it ignored)?** Force it:

```bash
./start.sh -d --offline            # islanded from launch until the stack stops
./start.sh restart --offline       # a restart forgets --offline: say it again
./stop.sh && ./start.sh -d         # rejoin: back to auto
```

**What to expect once islanded:**
- The model's `web_search` and `fetch` reply *"ISLAND MODE … do not retry"*.
  The model answers from local knowledge and files and tells you when
  something would need the web.
- Everything else works as usual: chat, OpenCode, files, bash, agents, skills,
  beast-chat, beast-artifact.
- `./scripts/healthcheck.sh` shows `ISLE Network:`. An offline Tailscale
  counts as expected, not as a fault.

**Two things island mode doesn't cover:**
- Open WebUI's own **Web Search** toggle still calls SearXNG and comes back
  empty after its timeouts.
- Background agents started with `start_agent` still hit web timeouts rather
  than the instant refusal. This is held back on purpose until the next eval
  era roll.

**On battery:** `sudo nvidia-smi -pl <watts>` trades speed for UPS runtime.
Island mode doesn't do this for you.

**Settings** (`openbeast.conf`): `ISLAND=auto|force|off`, `ISLAND_GRACE=90`,
`ISLAND_PROBES=1.1.1.1:443 9.9.9.9:443 8.8.8.8:443 [2606:4700:4700::1111]:443 [2620:fe::fe]:443`. Probes are IP literals
only. On a network that reaches the internet only through a proxy, point them
at something reachable or set `ISLAND=off`.

---

## beast-campaign — measure something without lying to yourself

**What you get:** two small tools that make an eval row mean what it says.

```bash
./scripts/gpu-lease.sh status                    # FREE, or HELD by whom since when
./scripts/gpu-lease.sh run "my sweep" -- bash my-sweep.sh
./scripts/eval-era.sh                            # the hash of what an eval unit sees
./scripts/eval-era.sh --files                    # the six files behind it
./scripts/eval-era.sh --check <era>              # exit 1 if it moved
```

For `<era>`, paste the hash the first command printed. The era also covers
`run_eval.py`'s harness fingerprint, which `HARNESS_VERSION` pins.

`run` holds the lease for as long as the command's whole process group lives,
forwards an operator's SIGTERM to the command, and releases when it is gone.
The watchdog and `./stop.sh` consult the lease before touching any
llama-server, so a measurement is never relaunched into or reaped by the
stack. A build agent that consults it does not compile inside a measurement's
window — the 2026-09-14 contamination is why this exists.

`eval-era.sh` names the era that keys the result cache (the hash is in the
cache filenames, not on the leaderboard rows). Rows from different eras
are never paired; a campaign runs `--check` before it spends a GPU-minute.
Campaigns themselves run with `python3 evals/campaign.py` (chained harness
arms) and `python3 evals/profile.py` (a model's v5 profile); the runbook is
[MODEL_CAMPAIGN.md](MODEL_CAMPAIGN.md). While an arm runs, both hold the
eval-arm lock (`agents/eval_lock.py`), so beast-den on the same host refuses
agent terminals that could contaminate it. The original plan is
[BEAST_CAMPAIGN_PLAN.md](BEAST_CAMPAIGN_PLAN.md).
