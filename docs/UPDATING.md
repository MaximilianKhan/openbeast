# Updating

[All guides](README.md) · [Release checklist](#upgrading-across-releases) · [Server](#updating-openbeast-itself) · [Clients](#clients-update-themselves) · [Four-Spark upgrade](MIA4.md#upgrading-from-v191)

> **Updating the DGX Spark pair?** Do not use the `./stop.sh` / `./start.sh`
> lines below there: the stack on spark-1 runs under the `systemctl --user`
> unit `openbeast`, and a bare `./scripts/update.sh` dies at its first step on
> a Spark (no `llama.cpp/` clone). The ordered "update everything" checklist,
> per host, online and offline, with the WebUI backup and every step a recent
> change added (spark-guard, fabric MTU, `ARTIFACT_LOGIN_FROM`, the seed
> filter, zig, beast-docs, beast-ark), is
> [SPARK_HYDRA.md § G6](SPARK_HYDRA.md#g6-updating).

## Upgrading across releases

Each release's notes open with a **Read before upgrading** list: behaviour
that changes the moment you start the new version. Read every one between the
version you run and the one you move to, oldest first. `./start.sh --version`
names the version a checkout runs (the root `VERSION` file plus its commit;
also the first row of `./start.sh doctor`), `openbeast-client version` a
client's, and a rig's `/api/slot` carries it as `release`.

| Release | What its "Read before upgrading" covers |
|---|---|
| [v1.6.0](RELEASE_NOTES_v1.6.0.md) | eval era roll; a keyless tool server on a network bind refuses to start; Open WebUI admin password rotated; strict boolean config keys; secrets off the command line |
| [v1.7.0](RELEASE_NOTES_v1.7.0.md) | zig awareness pack on; beast-artifact and beast-chat behaviour; transcript redaction; `start_agent` argv; hydra mixed-family fleets; beast-instinct hashes |
| [v1.8.0](RELEASE_NOTES_v1.8.0.md) | beast-island on by default (`ISLAND=auto`); imported skills off the menu; the Python lock re-resolved |
| [v1.9.0](RELEASE_NOTES_v1.9.0.md) | TensorFold is sent the inference key; `TENSORFOLD_ENGINE` defaults to `native`; unified-memory GPUs detected |
| [v2.0.0](RELEASE_NOTES_v2.0.0.md) | eval era `f6f53e9a3829b1fd` (harness11); back up Open WebUI first; llama.cpp pin; both platform defaults changed; beast-gate rewrites; clients run from a copy; `TS_HOSTNAME` |
| [v2.1.0](RELEASE_NOTES_v2.1.0.md) | Refresh Python dependencies. The four-Spark profile, ring monitoring and private dashboard questions need separate setup. |
| [v2.2.0](RELEASE_NOTES_v2.2.0.md) | Opt-in operator setup, client updates and the four-Spark checkpoint preflight. |

The sections further down this page are the longer how-tos some of those
items point at.

## Updating OpenBeast itself

`scripts/update.sh` does not update OpenBeast. It has no `git pull` of this
repo. To move to a newer OpenBeast:

```bash
./stop.sh
git pull --ff-only
./scripts/update.sh --llama --check   # the engine pin next to the local llama.cpp commit: if they differ, rebuild the engine (below)
./scripts/pydeps.sh install   # Python deps at the lock this commit ships
./start.sh -d                 # compose pulls the image digests this commit pins
./start.sh doctor
```

llama.cpp is a separate clone under `llama.cpp/` and is not moved by the pull.
The commit OpenBeast builds is pinned in `scripts/llama.cpp.ref`, which the
pull *does* move: a fresh `./bootstrap.sh` fetches exactly that commit, while
an existing clone at another commit is never moved by bootstrap. When
`llama-server` is not built yet, bootstrap builds the clone as it stands,
with a warning; when it is already built (every installed rig), bootstrap
prints "already built", leaves it alone and warns when the clone's commit is
not the pin, so the rig stays on the engine it had. `./scripts/update.sh --check` prints the pin next to
the local commit. For the pinned engine, install that commit through
`scripts/engine.sh`, which keeps a history and rolls back:

```bash
scripts/engine.sh install llama --version "$(. scripts/llama.cpp.ref && echo "$LLAMA_CPP_REF")"
# offline: on a connected box
#   scripts/engine.sh stage llama --version <commit> DIR
# then on the closed one
#   scripts/engine.sh install llama --from DIR
```

`rm -rf llama.cpp && ./bootstrap.sh` is a last resort only (after
`scripts/engine.sh history`): it deletes the only built engine, leaves no
rollback, needs the network and rebuilds CUDA from scratch.
`./scripts/update.sh --llama` is the other direction — it moves the clone to
upstream `master`, see below.
`./bootstrap.sh --no-start` is idempotent and re-runs every setup step if you
would rather not pick (an already-built engine excepted, as above). Clients
update separately (below).

If `git pull` reports conflicts in `docker-compose.yml`,
`agents/requirements.txt`, `agents/requirements.lock`,
`scripts/client-searxng.compose.yml` or `scripts/llama.cpp.ref`, an earlier
`update.sh` run rewrote them.
`git status` shows which; `git checkout -- <file>` returns each to the shipped
pin before you pull.
A second cause of a modified `docker-compose.yml` or
`extensions/*/compose.yaml`: `bundle.sh install` on a rig installed from an
offline bundle, which rewrites each image line to the loaded image's content
ID. The same `git checkout --` clears it, but on a closed box the shipped
registry digests cannot be pulled, so run `bundle.sh install` again before
starting (next section).

### Offline (bundle-installed rig)

A rig installed from an offline bundle ([INSTALL.md § 9](INSTALL.md#9-offline--air-gapped-install)) cannot
pull the commit, the wheels or the images. Bring all three on a stick.

On a connected box of the same OS, CPU architecture and Python version:

```bash
git pull --ff-only
git bundle create /media/usb/openbeast.bundle --all
./scripts/bundle.sh build /media/usb/openbeast
./scripts/bundle.sh sign  /media/usb/openbeast --key ~/.ssh/openbeast-bundle
```

On the closed rig:

```bash
./stop.sh
git checkout -- docker-compose.yml extensions/*/compose.yaml   # back to the shipped pins, or the pull stops
git pull --ff-only /media/usb/openbeast.bundle main
./scripts/bundle.sh install /media/usb/openbeast --key ~/.config/openbeast/allowed-signers
./start.sh -d
./start.sh doctor
```

Use `git checkout --` for the first step, not a copy of
`docker-compose.yml.pre-bundle`: that file is written once, at the first
install, and is never refreshed, so after one update it no longer matches the
commit. `bundle.sh install` loads the images, rewrites the compose files to
content IDs again, and installs the wheels against the lock the pulled
commit ships. The Spark pair's equivalent is
[SPARK_HYDRA.md § G6](SPARK_HYDRA.md#g6-updating) step 5.

## Updating the pulled-in components (`update.sh`)

`scripts/update.sh` moves the upstream pins forward: llama.cpp to upstream
`master`, the container images to their newest digests, the Python layer to
newer releases. It rewrites tracked files and asks nothing. That is a
maintainer action; on an installed rig it leaves the checkout ahead of what
OpenBeast was tested with.

OpenBeast orchestrates several upstream open source projects (full list and
credits: [`NOTICE`](../NOTICE) and the README credits section). Upstreams
move fast — llama.cpp alone lands performance work weekly — so keeping them
fresh is worth doing periodically.

**Inference engines (llama.cpp, vLLM, TensorFold):** to move to a named
release rather than `master`, use `scripts/engine.sh update|install <engine>
[--version V]`. It resolves a release to an immutable pin (commit / image
digest / signed archive sha256), keeps a history, and rolls back with
`scripts/engine.sh rollback <engine>`. Offline, use `stage` on a connected box
and `install --from DIR` on the closed one. For llama it builds through
`update.sh --llama --force`. See [`ENGINES.md`](ENGINES.md).

## One command

```bash
./scripts/update.sh
```

That updates every upstream component: llama.cpp (git pull + CUDA rebuild), the Open WebUI
and SearXNG container images, the Python layer (every pin in
`agents/requirements.txt`: mcp, openai, fastapi, uvicorn, PyJWT, httpx; plus
huggingface_hub), and OpenCode.

**It refuses while something is measuring on this host** (2026-12-25): when
another job holds the GPU lease (`scripts/gpu-lease.sh status`) or an eval
arm holds the eval-arm lock (`python3 agents/eval_lock.py`), every component
is refused before the first one runs, not only llama.cpp. A rebuilt engine,
recreated WebUI/SearXNG containers or upgraded Python packages would each
change what the rest of that run measures. `--check` is never refused;
`--ignore-lease` overrides both markers.

**On the RTX 5090 default it warns after the llama.cpp step.** The Qwen4
Mix-33G profile (`serve-qwen4-35b-a3b-abl-mix33g.sh`) peaks a few hundred MiB
under the card's 30 GB rule, measured on the pinned llama.cpp build. When the
update moves llama.cpp and `openbeast.conf` serves that script (or any serve
script with a `THE 30 GB RULE` header), the run ends its llama.cpp step with
a loud warning: re-measure the peak under the guard before serving
(`scripts/measure-vram.sh` and one long prompt at full context, as in
`docs/reports/DECISIONS-2026-12-14.md`), or go back to the measured build
(`scripts/engine.sh rollback llama` when the engine history holds it, or
`git checkout -- scripts/llama.cpp.ref`, `git -C llama.cpp checkout <old>`,
`./scripts/update.sh --llama --force`). To move the engine with a rollback
recorded from the start, use `scripts/engine.sh update llama` instead.

Then restart to pick it all up:

```bash
./stop.sh && ./start.sh
```

The restart covers every process the stack owns a pidfile for in `.run/` —
llama-server, the identity tool server, the agent router, and **beast-gate**
(`.run/edge.pid`), plus the compose containers.

**Toggling `EDGE_GATE` needs one more step.** A restart starts or stops
`agents/edge.py`, but it does **not** move the tailnet mapping: `tailscale
serve --https=8443` still points wherever it was last pointed. Re-run
`./scripts/setup-tailscale.sh` after flipping the key, or remote clients keep
hitting whatever `:8443` mapped to before (raw llama-server after enabling the
gate; a dead port after disabling it). `./scripts/doctor.sh` flags exactly
this mismatch — heed it.

Preview what would change without touching anything:

```bash
./scripts/update.sh --check
```

Update a single component (flags compose):

```bash
./scripts/update.sh --llama       # just llama.cpp — the usual reason to update
                                  #   (read docs/LLAMACPP_WATCH.md first: upstream
                                  #   tripwires to re-check after every rebuild)
./scripts/update.sh --images      # just the container images: Open WebUI, SearXNG, extension fragments (re-pins digests)
./scripts/update.sh --python      # just mcp / openai / fastapi / uvicorn / PyJWT / httpx / huggingface_hub
                                  #   — and regenerates agents/requirements.lock to match
./scripts/update.sh --opencode    # just OpenCode
./scripts/update.sh --force       # rebuild llama.cpp even if HEAD has not moved
                                  #   (the only way to rebuild under OFFLINE=true, where there is no pull)
./scripts/update.sh --llama --ignore-lease   # update even while a job holds the GPU lease or an eval arm the eval-arm lock
```

Under `OFFLINE=true` (`openbeast.conf`) every step that needs the network is
skipped with a message saying what it would have done — no pull, no digest
bump, no index query — and `--check` reports what is on disk instead of
comparing against a remote.

## Upgrading to the beast-artifact search index (2026-11-29)

Nothing to do by hand. Restart the stack (`./stop.sh && ./start.sh -d`).

- **The index builds itself on the first start**, in a background thread of
  the artifact server, from the pages already on disk: every existing
  artifact and every existing link keeps working, and no file of the store
  is rewritten. It took 6.7 s for 10,000 pages on a Mac's SSD. Until it
  finishes, listings walk the store as before and a search matches titles,
  descriptions, tags and ids only (the gallery and `artifact.sh search` say
  so). The server prints one line when it is done.
- **It lives in `<store>/.index/`** (`$OPENBEAST_FILES_DIR/artifacts/.index/`)
  and is about as big as the visible text of the pages (113 MB for a 181 MB
  test store of 10,000 pages). It is a cache: delete it whenever
  you like, and `./scripts/artifact.sh reindex` (or the next start) rebuilds
  it. The Spark backup skips it and `.trash/`.
- **A process that was already running** when you upgraded (an OpenCode
  session with the tool server loaded) still publishes correctly. Its pages
  reach the index within 5 seconds instead of at once.
- **Titles, descriptions and version labels are now one clean line**: line
  breaks become spaces, and control characters are removed. Stored records
  are not rewritten; they are cleaned where they are shown. A version label
  is capped at 120 characters from now on.
- **The JSON API shows a page's owner to admins and to that owner only.** A
  script that read `owner` from `GET /api/artifacts` as a non-admin login
  now gets `null` for other people's shared pages. `artifact.sh` is the rig,
  so its output is unchanged.
- **A publish must send `Content-Length`.** `artifact.sh` and the tools
  always did. A hand-built client that streams a chunked body now gets 411.
- Rolling back is `git checkout` of the previous version and a restart: the
  older code ignores `.index/` and `.trash/` (neither is a valid artifact
  id). Remove them by hand if you want the space back.

## beast-artifact: owner-less pages and the operator allowlist (2026-12-25)

Nothing to do by hand on a rig started by `start.sh`. Restart the artifact
server (`./stop.sh && ./start.sh -d`) when you want it.

- **A page with no recorded owner is the rig's.** A `meta.json` whose
  `owner` is missing, empty or not a string (a hand edit, a partial restore)
  used to be readable and writable by every identified login through the
  model's tools, although the HTTP server already kept it to the rig and
  admins. It is now the rig's everywhere, and the server stamps
  `owner: "rig"` on such pages at its next start, one `reown` row in
  `index.jsonl` per page (reason `migration-ownerless`). A non-admin who
  could see such a page no longer can; `artifact.sh chown <id> <login>`
  hands one back.
- **The allowlist is read the same way everywhere.** The server takes
  `ARTIFACT_OPERATORS` (else `CHAT_OPERATORS`) from the environment, then
  from `openbeast.conf`, as the rest of the store did. A server started by
  hand without `start.sh`'s environment now enforces the conf's list instead
  of running without one. An entry that is not a login (`name@domain`) is
  ignored, and the server names it on stderr at start; `doctor` warns about
  it too.
- **Bind your phone keys.** The examples now enroll with `--login`, and
  `clients.sh` warns when an `artifact` key is enrolled without it:
  `./scripts/clients.sh rotate <id> --login <login>` binds an existing one.

## Upgrading past v1.6.0: beast-artifact and beast-chat

Nothing here needs a manual step unless you run more than one operator.
Restart the stack (`./stop.sh && ./start.sh -d`) and read on.

- **Rig-published pages change owner, once.** Pages owned by `local` (what a
  rig with no allowlist published) are re-owned to the new `rig` principal
  when the artifact server starts: idempotent, with an `index.jsonl` row per
  page. Pages the CLI published on a rig **with** `ARTIFACT_OPERATORS` set
  are owned by the first operator and stay that way; `artifact.sh publish
  <f> --id <id>` can still update them in place, and `artifact.sh chown <id>
  rig` hands one to the rig for good. Details:
  [BEAST_ARTIFACT.md § Upgrading](BEAST_ARTIFACT.md#upgrading-local-pages-and-operator-owned-pages).
- **The first operator becomes the artifact admin.** With `ARTIFACT_ADMINS`
  unset, the first `ARTIFACT_OPERATORS` login (else the first
  `CHAT_OPERATORS` login) can read, re-share, hand over and delete the other
  operators' private pages; in v1.6.0 those stayed owner-only. A rig with more
  than one operator says so at every start, on stderr and as an
  `admin-default` row in the artifact audit log, until `ARTIFACT_ADMINS` is
  set. On a single-operator rig nothing changes in practice. Details:
  [BEAST_ARTIFACT.md § Who administers](BEAST_ARTIFACT.md#who-administers).
- **No operator configured?** The rig's private pages open for nobody from a
  phone. Every rig publish now says so, and `doctor` warns. Set
  `ARTIFACT_OPERATORS=you@example.com` (or `CHAT_OPERATORS`).
- **Managing pages from a phone is new and opt-in**: enroll a device with
  `--scope artifact`. Existing keys have no such scope and gain nothing.
- **Console jobs run under `job.sh`'s supervisor** and no longer inherit the
  stack's secret environment (`HF_TOKEN`, `GH_TOKEN`, stack keys…). A preset
  that relied on one must read it from a file. A job killed by a signal
  nobody in beast-chat sent is now `failed` with its exit status, as under
  `job.sh run`.
- **`healthcheck.sh` can now exit non-zero with a `FOREIGN` row** when a
  process the stack did not start (a sibling worktree's server) answers on
  `:3003` or `:3004`. It kills nothing.
- **The daily logrotate run sweeps the session ledger** (terminal records
  older than 30 days) even with `BEAST_CHAT=false`, and rotates
  `.run/sessions/*.log`.
- **Notifications are new and off** until you set `CHAT_NOTIFY_URL`; the
  `ntfy` extension's image is carried by `bundle.sh` and bumped by
  `update.sh --images` like the core ones.

## Clients update themselves

`update.sh` updates **the rig only**. A beast-slot client
([`BEAST_SLOT.md`](BEAST_SLOT.md)) is a separate install — its own sparse
checkout plus an isolated venv under `~/.openbeast-client` — and nothing on the
rig reaches into it. Updating the rig does not update any client.

Run this **on each client**:

```bash
openbeast-client update      # = scripts/client.sh update
openbeast-client update --no-pull --wheelhouse <dir>   # offline: no git pull, deps from a wheelhouse
```

The second form is the offline route: bring the new checkout and a wheelhouse
to the client yourself
([BEAST_APPS.md § Offline client](BEAST_APPS.md#offline-client)).

Two steps: `git pull --ff-only` in `~/.openbeast-client/repo` (the slim
checkout of `agents/ scripts/ skills/ searxng/`), then re-install the
hash-pinned closure (`agents/requirements.lock`, via `pydeps.sh`) into the
client's venv. That copy is the client whether it was cloned from GitHub or
made from a full clone you ran the installer in: its `origin` is that clone's
upstream, so the pull works the same. A client that an installer older than
2026-11-27 left running from the clone itself is moved to the copy by this
command, once: the clone is pulled, the copy is made from it, opencode's
`openbeast-tools` entry and the `openbeast-client` command are pointed at it,
and nothing else changes. Restart opencode afterwards. It is skipped, with a
line saying so, when the clone has uncommitted changes under `agents/`,
`skills/`, `scripts/` or `searxng/` (commit them and run `openbeast-client
relocate`), and for a client installed with `setup-client.sh --in-place`.

Worth doing after any rig-side change under `agents/` — the client runs its
*own* copy of `mcp_server.py` and `tools.py`. `openbeast-client status`
compares the client's understood contract version against the rig's
`beast_slot` / `min_client` and says when an update is actually required.

## What each update actually does

| Component | Mechanism | Notes |
|---|---|---|
| **llama.cpp** | `git pull --ff-only` in `llama.cpp/`, then a rebuild of `llama-server`; **after `llama-server` has built**, `scripts/llama.cpp.ref` (a tracked file) is rewritten to the commit just pulled, so the pin follows only an engine that compiled — smoke-test, then commit it. The rebuild uses the same backend bootstrap used — `GPU_BACKEND` from `openbeast.conf` (cuda / hip / sycl / cpu, auto-detected flags via `scripts/lib/hardware.sh`; see `docs/HARDWARE_PROFILES.md`) | Skips the rebuild when already at HEAD and built. **Refuses while another job holds the GPU lease** (`scripts/gpu-lease.sh status`) **or an eval arm holds the eval-arm lock** (`python3 agents/eval_lock.py`; every component refuses then, not only this one): the binary is the one every campaign cell execs and the eval era does not hash the engine, so a mid-campaign rebuild would split paired cells across two builds — wait, or pass `--ignore-lease`. After a rebuild that moved the commit under a measured-peak serve script (the 5090 default), a loud warning names the re-measure step and the rollback. A running server keeps the old binary until restarted. If the repo directory was ever moved/renamed, the stale CMake cache is detected and the build dir wiped automatically |
| **Open WebUI** | Pull the moving `:main` tag, read its new digest, rewrite the `@sha256:` pin in `docker-compose.yml`, recreate. On a box installed from an offline bundle (`image: sha256:<content id>` lines), the service is found in `docker-compose.yml.pre-bundle` and re-pinned to the new registry digest; an image line it cannot pin is warned about, never reported as updated | Images are **digest-pinned** for supply-chain safety — a plain `compose pull` would just re-fetch the pin, so `--images` is the sanctioned bump. Commit the compose digest change after verifying. Your data lives in the `open-webui-data` volume and survives. A stopped stack is left stopped. A running WebUI on the new image is then sent a request for an unknown `Host` (`rebind.invalid`): if it is served instead of refused with 400, the DNS-rebinding guard (`scripts/webui/sitecustomize.py`) did not load, and the open-webui pin is rolled back to the previous digest and recreated |
| **SearXNG** | Same digest-bump for `searxng/searxng:latest` in `docker-compose.yml`, **mirrored into `scripts/client-searxng.compose.yml`** (the client's local SearXNG) | Our `searxng/settings.yml` override is bind-mounted, so local settings survive image updates. See the client pin section below |
| **Extension images** (`extensions/*/compose.yaml`, e.g. ntfy) | Each fragment's pinned `<repo>:<tag>` is re-pulled and its `@sha256:` rewritten on the `image:` line — the tag is a deliberate version, so a new version stays a reviewed edit to the fragment. Every fragment on disk is checked, enabled or not; an unpinned or bundle-content-ID line is warned about. Running containers are recreated with the ENABLED fragments merged, as `start.sh` composes them | Commit the fragment's digest change with the core's |
| **MCP SDK / openai / fastapi / uvicorn / PyJWT / httpx** | `pip install --user -U <packages>` (no `--user` inside a virtualenv), then the **gate**: `agents/mcp_server.py` and `agents/openapi_tools.py` must import cleanly against the new versions or the upgrade is rolled back and no pin is rewritten (a 2026-08-14 mcp 1→2 bump deleted the class the MCP server is built on and took the next boot down). On success the `==` pins in `agents/requirements.txt` are rewritten to what is now installed — major jumps are shouted — and **`agents/requirements.lock` is regenerated** (`pydeps.sh lock`) so the hash-pinned closure moves with the pins. If the lock cannot be regenerated (pypi.org unreachable) it is left intact and reported STALE: `bootstrap.sh` and `pydeps.sh install` will refuse to install until the lock is regenerated (`./scripts/pydeps.sh lock`), unless `OPENBEAST_PIP_STRICT=0` (then `requirements.txt`, versions only), and CI's `pydeps.sh verify` fails — run `./scripts/pydeps.sh lock` before committing. Commit `requirements.txt` and `requirements.lock` **together** | PEP-668 (Arch/newer Debian) handled automatically with `--break-system-packages` (touches `~/.local` only). A running MCP/tool server keeps the old code until restarted |
| **huggingface_hub (`hf` CLI)** | same pip upgrade | Not in `requirements.txt` (the CLI moved between majors) but pinned in the lock as an explicit extra |
| **[Oh My Pi](OMP.md)** | After updating the client, run `openbeast-client omp install` for its verified binary pin. | Run `openbeast-client omp doctor` to check it. |
| **OpenCode** | `opencode upgrade <pin>` to the version in `scripts/opencode.ref` (a tracked file, like `scripts/llama.cpp.ref`) | At the pin: nothing to do. Newer than the pin: left alone and reported, never downgraded. Not installed: prints `npm install -g opencode-ai@<pin>`. Falls back to that one-liner if the self-upgrader fails |

## The client SearXNG pin — bumped together with the rig's

`scripts/client-searxng.compose.yml` — the optional local SearXNG that
`setup-client.sh --local-search` installs on a client — carries the *same*
digest-pinned `searxng/searxng:latest` image as `docker-compose.yml`.
`--images` rewrites **both**: whenever it pins a new searxng digest in
`docker-compose.yml` (or finds the client file already drifted from it), it
writes the same `image@sha256:` into the client compose file, and its closing
reminder says to commit the two together. To check by hand:

```bash
grep -n 'searxng/searxng.*@sha256:' docker-compose.yml scripts/client-searxng.compose.yml
```

Clients never silently follow `:latest`, so a missed mirror is drift, not a
break — and it is not *silent* drift: `tests/test_supply_chain.sh` (run in CI)
fails while the two digests differ (while CI is off, only when someone runs it;
see the next section).

## Dependabot bumps — the relock workflow and `land-dependabot.sh`

> **While CI is off** (GitHub Actions has been off since 2026-11-17; see
> [CONTRIBUTING.md, "CI is off"](../CONTRIBUTING.md#ci-is-off-check-locally-before-merging)),
> none of the GitHub side below runs: no relock commit is pushed and no
> check appears, so `land-dependabot.sh` refuses at once (it reads the
> repo's Actions setting and the state of the relock and CI workflows), and `.github/dependabot.yml` opens no `/agents`
> version PRs (`open-pull-requests-limit: 0`; security updates still open).
> Do it by hand: apply the bumps to `agents/requirements.txt` (each release
> at least 14 days old, Dependabot's own cooldown), run
> `./scripts/pydeps.sh lock`, `bash tests/test_supply_chain.sh` and
> `scripts/gate.sh` locally (it pip-audits the requirements files the bundle
> changes against the merge base, online, as CI's required audit did; `--audit` adds the online pip-audit of every
> requirements file), and land them as one bundle PR. The rest of this
> section describes the chain as it runs with Actions on.

Dependabot bumps `agents/requirements.txt` and knows nothing about
`agents/requirements.lock`, the hash-pinned closure generated *from* it — so
on its own every `/agents` Dependabot PR fails CI's `pydeps.sh verify` ("the
lock is stale") and stays red. Two pieces close that:

- **`.github/workflows/dependabot-relock.yml`** runs on a pull request that
  touches `agents/requirements.txt` when the PR is Dependabot's on a branch
  of this repo (actor, PR author and head repository are all checked; a
  fork's PR gets a read-only token from the `pull_request` event anyway),
  regenerates the lock on
  the branch and pushes it as a `deps: regenerate …` commit tagged
  `[dependabot skip]` (so Dependabot keeps rebasing the branch, and re-fires
  the relock when it does). The lock is resolved on CI's python (3.12) and
  **proven on 3.14**, the reference box's python, before it is pushed — a
  closure short one package on 3.14 would break bootstrap's hash-pinned
  install there. It is **three jobs**: `resolve` (read-only token; the resolver
  is wheels-only, so no build backend runs, and the split is kept as defense
  in depth) hands the lock over as a one-file artifact, `recheck` (read-only,
  its own runner) requires a fresh resolve to produce exactly that closure
  (`pydeps.sh check`: exit 1 fails the relock; exit 4, newer releases since
  `resolve`, passes with a warning and the moved pins in the run summary),
  and `push` (write token) starts on a fresh runner, checks the file,
  commits with hooks disabled, and gives the token only to the push command,
  through git's environment config rather than its command line. A push made with `GITHUB_TOKEN` does not run workflows: the
  PR's CI runs are created in `action_required` and wait for a maintainer to
  approve them (measured 2026-09-17: `workflow_dispatch` runs do *not*
  satisfy the PR's required checks; approval does).
- **`./scripts/land-dependabot.sh [PR …]`** does the whole chain from a
  maintainer's shell, one PR at a time, each step waiting on GitHub. With no
  PR numbers it takes only the open Dependabot PRs that touch
  `agents/requirements.txt` — a github-actions bump never triggers
  the relock, so it is skipped (and counted in the output) rather than waited
  on; name such a PR explicitly to land it — for a PR that does not touch
  `agents/requirements.txt` the script waits for the rebase only, not for a
  relock that will never come. Checks that have not appeared
  are waited on for up to 10 minutes, then the run stops without merging.
  The chain:
  `@dependabot rebase` (main moved when the previous PR merged, and branch
  protection wants an up-to-date branch) → wait for the relock push → approve
  the held runs (only this repo's, for the PR's head commit — never a fork's run
  on a same-named branch) → wait for CI (re-running a *cancelled* run once — a late
  force-push does that) → squash-merge. Sequential on purpose: every one of
  these PRs touches the same two files, so each merge invalidates the next
  PR's lock. It refuses to run twice at once (`flock`), needs `gh`
  authenticated as a maintainer, and touches nothing local — it does **not**
  pip-install the new versions; `./bootstrap.sh` or `update.sh --python`
  does that, on your schedule. Do not run that mid-campaign: `openai` is the
  eval client.

## Upgrade notes: the 2026-11 dependency sweep (Open WebUI 0.11.0 → 0.13.3)

The pins moved in one reviewed sweep, not through `--images`. What changes
when a box picks it up (update the checkout, then `./start.sh`; on spark-1,
`systemctl --user stop openbeast` before the backup and `start` after, as in
[SPARK_HYDRA.md § G6](SPARK_HYDRA.md#g6-updating) step 3):

- **Open WebUI runs its database migrations** (0.11.1, 0.12.1, 0.13.0 and
  0.13.1 each change the schema) the first time the new image starts.
  Upstream does not support downgrading past them, so **back up the volume
  first**; a rollback is the old digest *plus* that backup:

  ```bash
  docker stop open-webui
  docker run --rm -v openbeast_open-webui-data:/data:ro -v "$PWD":/backup alpine \
    tar czf /backup/open-webui-data-$(date +%F).tgz -C /data .
  ```

- **Why it was urgent.** 37 published Open WebUI advisories affect 0.11.0
  (10 high: session-token theft via DOCX preview, citation links and the
  stats message handler; SSRF via DNS rebinding in the Playwright loader;
  OAuth sign-in as another user; a terminal-proxy policy bypass; and more).
  All are fixed in 0.13.3. It also clears the "new version available" banner.
- **The image is Python 3.12 on Debian 13** (was 3.11 / Debian 12).
  `scripts/webui/sitecustomize.py` (the Host allowlist) loads unchanged —
  verified: a foreign `Host:` still gets 400, on HTTP and on socket.io.
- **`configure-webui.sh` works unchanged** against 0.13.3: the `config`
  table keeps its `(key, value, updated_at)` shape, the `model` table only
  gained a nullable `version_id`, and the admin `TOOL_SERVER_CONNECTIONS` are
  not affected by 0.13.0's "Direct Integrations off" change (that applies to
  connections users save in their *personal* Integrations tab, which
  OpenBeast does not use). The signed identity JWT still verifies in
  `agents/router.py`.
- **Behaviour you may notice:** with native function calling (which
  `configure-webui.sh` sets) attached files are no longer pasted into the
  prompt; the model reads them with its Files tool (turn on *Preload files*
  in a model's Capabilities for the old behaviour). Unless you saved your own
  values, `RAG_TOP_K` / `RAG_TOP_K_RERANKER` default to 10 (was 3) and
  `CHUNK_SIZE` to 1024. Chat controls moved into the model menu.
- **SearXNG 2026.11 needs `general.contact_url`** (Wikimedia's User-Agent
  policy) or it refuses to load the wikipedia, wikidata and openstreetmap
  engines. `searxng/settings.yml` now sets it to the project URL; nothing to
  do unless you want your own contact there.
- **ntfy 2.28.0 → 2.38.0** (opt-in extension): security fixes (a topic
  normalization auth bypass on SQLite, subscriptions surviving access
  revocation, template memory amplification, Go 1.27.4). Its message
  database migrates (schema 16 → 17); the config keys are the same.

## Not covered by the script (deliberately)

- **Tailscale** — a system package; update it with your distro's package
  manager (`sudo pacman -Syu tailscale`, `sudo apt upgrade tailscale`).
- **Model weights** — GGUF files are versionless snapshots, not something
  you "update." Re-download only when a model repo publishes improved
  quants: move the old file aside, re-pin its row in
  `scripts/weights.registry` after vetting the new file, then
  `./scripts/fetch-weight.sh <file>` (verified against the pin). For a model
  outside the registry, `scripts/weights-download.sh <HF URL> [DEST]` (see
  [INSTALL.md § Where weights live](INSTALL.md#where-weights-live)).
- **NVIDIA driver / CUDA / Docker** — system-level; distro package manager
  territory, same reasoning as bootstrap: nothing should touch your GPU
  driver behind your back.

## After a llama.cpp update

llama.cpp occasionally changes server flags or default behaviors. If a serve
script fails after an update:

1. `./scripts/healthcheck.sh` for a quick triage.
2. Check `llama-server --help` for renamed flags against the flags in
   `scripts/serve-*.sh`.
3. Worst case, pin back: `git -C llama.cpp checkout <last-good-sha>` and
   run `./scripts/update.sh --llama --force` — the script detects the pinned
   (detached HEAD) checkout, skips the pull, and rebuilds exactly that SHA.
   `--force` is required: without it a tree whose `llama-server` is already
   built is not rebuilt (the script says so), and the rig keeps the binary
   you are rolling back from.
   `git -C llama.cpp checkout master` later to resume tracking upstream.

The eval suite is the deep verification: `python3 evals/run_eval.py` against
a known model should reproduce prior scores within noise.

## After a Python minor-version change on an eval host

A validator's sandbox is only as good as the interpreter it runs under: a
new Python minor version can add a route to rebuild a builtin module or a
new `_imp` primitive, and 192_pike_regex's RUNNER seal (what actually stops
its re-restore cheats; the identifier lint is defense in depth) would then
fail with no test noticing. So whenever the python of the rig, a Spark or
the eval venv (`evals/toolchains.lock`) moves a minor version, re-prove on
that host, on Linux:

```bash
python3 tests/prove_task.py --unit 192_pike_regex   # every arm, then prove.json "extra": prove_seal.py
python3 evals/refs/192_pike_regex/prove_seal.py     # the seal proof alone; must end "seal: PROVEN"
```

`prove_task.py` runs every proof a family declares under `extra` in its
`prove.json`; one gated to `"platforms": ["linux"]` prints `SKIPPED` on
macOS (sandbox-exec changes what a solution can reach there), so a Mac run
does not prove it. Re-prove the whole suite too
(`python3 tests/prove_task.py --suite v5`) before the new interpreter
measures anything.
