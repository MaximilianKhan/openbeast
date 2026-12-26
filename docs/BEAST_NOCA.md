# beast-noca: NVIDIA NOCA on OpenBeast's own models

beast-noca runs [NVIDIA NOCA](https://github.com/NVIDIA/NOCA) (Open Computer
Agent, Apache-2.0) from a Mac, with every model call going through beast-gate
to our own hardware. NOCA is a research toolkit for computer-use agents:

- a planner breaks a goal into steps;
- executors act on a **separate target machine**, taking screenshots,
  clicking, typing, and driving a browser and a shell;
- an assessor checks the result against the task.

Use it when a task needs a real desktop: a GUI application, a web page that
needs a browser, or a multi-application workflow.

One script does it: `scripts/noca.sh`, also available as
`openbeast-client noca …`. Decided 2026-12-20 (Max); the decision record is
[DECISIONS-2026-12-20 §3](reports/DECISIONS-2026-12-20.md#3-vision-on-for-derisked-for-beast-noca)
(the planning notes were private and are not in the repository).

## 1. How it fits

```
Mac (operator)                                         Spark pair
┌──────────────────────────────────────────────┐      ┌───────────────────────────┐
│ noca CLI ── NOCA router :8090 ───────────────┼─────▶│ beast-gate :8443          │
│                 ▲  (holds the mac-noca key)  │ HTTPS│  device key mac-noca      │
│ Docker → OpenShell sandbox "openbeast"       │      │  DSML repair, audit       │
│   planner · executors · assessor ────────────┘      │  → DeepSeek-V4.1-Flash-   │
│   │ HTTPS + bearer                                  │    1214-DERISKED          │
│   ▼                                                 └───────────────────────────┘
│ Multipass VM (Ubuntu 24.04 + Xfce)                 │
│   computer :8000 · browser :8001 · terminal :8002  │
└──────────────────────────────────────────────┘
```

- **The model key lives in one place:** the NOCA router. It is a beast-gate
  device key of its own (`mac-noca`), so NOCA's traffic is audited,
  rate-limited and revocable separately from your OpenCode key.
- **How the router gets it:** from the environment variable
  `OPENBEAST_NOCA_GATE_KEY`, which `noca.sh` sets only in the router
  process. NOCA's `~/.noca/router.yaml` stores the variable's *name*, never
  the key. The key is not in the sandbox, the VM, any command line or any
  log.
- **The agent** runs in an NVIDIA OpenShell sandbox: a container with
  filesystem and network policy, from a signature-checked image.
- **The target** is a throwaway Multipass VM. The agent reaches its three
  control services (NOCA's "controllers") over TLS with a bearer token.
  Nothing of yours is inside the VM.
- **Following the rig:** `noca.sh` reads the active rig from the client env
  file (`~/.openbeast-client.env`). After `openbeast-client use <rig>`, or
  when the rig starts serving another model, run `noca.sh routes --run`
  again.

## 2. Requirements

| Need | Why | Check |
|---|---|---|
| Mac on Apple silicon (the operator host) | NOCA's operator runs on macOS arm64 or Linux. A Linux operator cannot yet deploy NOCA's controllers to a Linux target (NOCA v0.0.1). NOCA's router needs port 8090, which beast-gate holds on spark-1 | `noca.sh doctor` |
| A current Linux Docker engine on a Unix socket | OpenShell runs the agent sandbox in it. **Colima** (`brew install colima`, no sudo; NOCA's own macOS path) is preferred and started by `up`. Docker Desktop works only with a current engine: 4.9.1's engine 20.10 failed sandbox creation with `BoundaryConfigWriteFailed … getent unable to find entry "10002:10002"` (2026-12-20); `doctor` refuses an engine older than 23 | `doctor`: "Docker engine" |
| Cosign | NOCA checks the agent image's signature, even when the image is cached | `doctor`: "cosign" |
| Multipass | Creates the target VM | `doctor`: "multipass" |
| A beast-gate device key for NOCA | See section 3 | `doctor`: "gate device key" |
| A model that **accepts images** for `noca/general` | NOCA's executors act on screenshots. See [Vision](#4-vision) | `doctor`: "accepts screenshots" |
| Network during setup | NOCA downloads OpenShell v0.1.4, the agent image and its signature, and the controller packages from GitHub and ghcr.io | see [Offline](#7-offline) |

## 3. Setup, once

**1. A device key for NOCA, on the rig's command center** (spark-1):

```bash
cd ~/openbeast && ./scripts/clients.sh enroll mac-noca \
    --label "NOCA router on <your mac>" --max-inflight 4
```

The key is printed once. `--max-inflight 4` matches the 4 streams the Spark
pair serves, which NOCA's planner and executors can fill at once.

**2. On the Mac**, store the key, install, check and bring everything up:

```bash
openbeast-client noca key --api-key-stdin      # paste the key; stored 0600 at ~/.config/openbeast/noca-gate.key
openbeast-client noca install                  # the plan: cosign, multipass, the pinned NOCA CLI
openbeast-client noca install --run
openbeast-client noca doctor                   # every line ✓; it also sends the gate a test image
openbeast-client noca up --run                 # Docker, gateway, router, VM, sandbox, link, probe
```

`up --run` takes several minutes the first time: it creates the Ubuntu
desktop VM and pulls the agent image. Every changing command (`install`,
`routes`, `up`, `down`, `uninstall`) prints its plan without `--run` and
changes nothing.

## 4. Vision

NOCA's `noca/general` alias drives the executors, and NOCA requires image
input there. The planner (`noca/planning`) only needs text and tool calls.

| Option | State | What it costs |
|---|---|---|
| DeepSeek-V4.1-Flash-1214-DERISKED with Mia's vision sidecar | **On since 2026-12-20** (Max): `VISION=1`, `VISION_ON_WORKER=1` (sidecar on spark-2), `VISION_IDLE_UNLOAD_S=60`, `VISION_MAX_IMAGES=8`. Measured: correct answers on 1, 4 and 8 screenshots of 1280x800; spark-2 at worst 4.96 GiB free (floor 3.5); idle 7.0 GiB (docs/reports/DECISIONS-2026-12-20.md section 3) | Nothing further. Rollback: `VISION=0` in the clone's `local.sh` and a restart of the unit |
| Qwen3.8 27B Vision on the RTX 5090 (`serve-qwen38-27b-vision-q5.sh`) | Works (docs/MODELS.md "Vision") | Displaces the 5090 default (Qwen4) while NOCA runs. Route it with `noca.sh routes --run --general <id> --planning <DeepSeek id>`, with a second provider for the rig's gate (`noca.sh exec -- router provider create …`) |

`noca.sh doctor` sends the model behind `noca/general` a small image and
reports either "accepts screenshots" or the refusal. Without vision, the
first task fails at its first screenshot. The first image after 60 s idle
takes about 5.5 s more while the sidecar reloads its weights.

## 5. Daily use

```bash
openbeast-client noca up --run                       # after a reboot, or after `down`
openbeast-client noca run "Take a screenshot and describe the desktop. Do not change anything."
openbeast-client noca run "<task>" --task-id report-1 # waits; prints the result
openbeast-client noca status --task-id report-1
openbeast-client noca events --task-id report-1      # model and tool activity
openbeast-client noca view                           # how to watch the VM's desktop in a browser
openbeast-client noca down --run                     # stop router, gateway, VM (and Docker Desktop if noca.sh started it)
```

**When the agent asks something.** `run` waits until the task finishes.
If the agent asks a question or wants a tool approved, `run` prints the
pending request and exits with code 3. Answer, and the task resumes:

```bash
openbeast-client noca feedback --task-id report-1
openbeast-client noca respond --task-id report-1 --request-id <id> --approve   # or --deny, or --message "…"
```

Tool approvals are on by default: NOCA asks before terminal commands and
other tools its policy marks. Anything else is NOCA's own CLI, through
`openbeast-client noca exec -- <noca args>`; see NOCA's
[CLI reference](https://github.com/NVIDIA/NOCA/blob/main/docs/cli/README.md).

## 6. Security boundaries

| Boundary | How it holds |
|---|---|
| Model key | Only the NOCA router holds it, in its process environment. `clients.sh remove mac-noca` on the rig revokes it at once. `doctor` refuses a key file that is not mode 0600 |
| Agent | An OpenShell sandbox (container, filesystem and network policy), from a signature-verified image. Its digest is recorded in `scripts/noca/pins.json` and checked by `noca.sh doctor` against the local image's RepoDigests (a warning, not a refusal: NOCA's own signature check is the gate; this catches a validly signed re-tag or a stale cached image under the same tag). `doctor` also warns when the OpenShell version NOCA reports is not the pinned one |
| Target | A disposable Multipass VM. Controlling the Mac itself (`noca vm add local`, which needs Screen Recording and Accessibility permissions) is not part of `noca.sh`: it takes a deliberate `noca.sh exec -- vm add local` |
| Approvals | NOCA's tool approvals and input requests stay on |
| Gate | NOCA's requests are ordinary chat requests from device `mac-noca`. beast-gate's DSML repair, defaults and limits apply. Evals are unaffected (no era file changes; NOCA runs are not eval rows) |
| Not used | NeMo Guardrails input checks: they reject image-bearing requests (NOCA's own docs), so they would break screenshots. NOCA's hosted screen parser: it would send screenshots to NVIDIA's cloud |

## 7. Offline

Model calls stay on our hardware. Setup does not yet: NOCA downloads
OpenShell, the agent image and its signature, and the controller packages
from GitHub and ghcr.io. Signature checking needs the network even for a
cached image. Planned (not built): mirror those into beast-ark, and create the
sandbox from the mirror with `noca sandbox create --skip-image-verification`
after checking the mirrored digest against `pins.json` ourselves.

## 8. Pins and upgrades

`scripts/noca/pins.json` holds the NOCA release (v0.0.1), the CLI sha256 per
platform, the agent image digest and the OpenShell version NOCA pins
(v0.1.4). `noca.sh doctor` compares the local agent image's digest and the
reported OpenShell version with them and warns on a difference. NOCA is v0.0.1 and experimental; its changelog has breaking
changes. Upgrade on purpose:

1. Take every value from the new release's `checksums.txt` and
   `agent-image.json`.
2. Run `tests/test_noca_sh.py`.
3. Recreate the sandbox and the VM. The CLI, the controllers and the agent
   image must come from the same release.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `doctor`: port 8090 held by another process | NOCA's router needs 8090. On spark-1 that is beast-gate: run NOCA from the Mac |
| `doctor`: model refuses images | Vision is off for that model: see [Vision](#4-vision) |
| `doctor`: gate answered no models | The key is not enrolled, was revoked, or the tailnet is down. Run `openbeast-client status` |
| `up`: Docker Desktop did not come up | Start Docker Desktop by hand, or point `DOCKER_HOST` at Colima's socket |
| A task fails at its first model call | Run `noca.sh exec -- router status`, then check `~/.noca/router.log` |
| HTTP 413 from the gate on long tasks | Screenshots are sent inline, and long histories can pass the gate's body cap (8 MiB). NOCA compacts its context at 70% by default. If it recurs, raise `EDGE_MAX_BODY` (bytes) in `openbeast.conf` on the gate host (on the Sparks that is spark-1) and restart the command center there. The cap is gate-wide, for every device: `clients.sh` has no per-device body limit. The engine behind the gate (llama-server, TensorFold) may have its own request or image limits |
| A task fails at once with `model_http_400` | Run `noca.sh exec -- task events openbeast --task-id <id>`. A forced tool call with a `$ref` schema is refused by an older TensorFold; beast-gate inlines those for every serve that declares it needs it (SPARK_HYDRA.md E7c). Check `scripts/limits.sh schema` on the rig. On the Spark default (Mia's 1214 recipe v1.6.1) `schema_compat` is false on purpose: the engine handles `$ref` itself, and the pass would break the unanchored-pattern case. On the 1017 rollback, GLM or a recipe rollback to v1.5.2 it must be true. In both cases there must be no `GATE_SCHEMA_INLINE=off` in openbeast.conf. A schema with a top-level string that has `minLength` and no `pattern` still fails a forced call on v1.6.1 (Mia issue #332). NOCA's own plan shape passes (the check's `noca` case) |
| `run` exits with code 3 | The agent is waiting for you: `noca.sh feedback`, then `noca.sh respond` |
| `run` exits with code 5 | The task's state could not be read `NOCA_UNKNOWN_LIMIT` polls in a row (default 12, one minute at the 5 s poll): the gateway, the router or the sandbox is down. Run `noca.sh status --task-id ID`; the task itself may still be running. Before 2026-12-26 `run` polled forever in this case |
| `doctor`: agent image is not the pinned digest | A different image sits under the release tag. `docker image rm ghcr.io/nvidia/noca:<tag>`, then `noca.sh up --run` pulls it again; or, on a deliberate upgrade, update `pins.json` (section 8) |
| `run` exits with code 4 | The task paused itself and no question is open (a step or time limit, or a cooperative pause): `noca.sh resume --task-id ID` to continue, or `noca.sh stop --task-id ID`. Before 2026-12-21 this case was reported as "waiting for you" |

## 10. Remove

```bash
openbeast-client noca uninstall --run     # sandbox, VM, the pinned CLI and its state
cd ~/openbeast && ./scripts/clients.sh remove mac-noca     # on the rig: revoke the key
```

`~/.noca` (NOCA's own settings) and the key file stay. Delete them by hand
if you are done with NOCA.
