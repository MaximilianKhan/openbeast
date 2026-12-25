# beast-diffusion: the runbook for the 5090 rig

How beast-diffusion is started, checked, stopped and updated on the RTX 5090
rig, exactly as we run it. It is written so that a person or an AI agent who
has never seen this machine can bring the service up from a powered-off rig
with nothing but this page and a shell.

What the product does, its page and its API are in
[BEAST_DIFFUSION.md](BEAST_DIFFUSION.md). This page is only about operating it.

Everything here was read off the running rig on 2026-11-30, before it was
powered down. Where something was not verified, the text says so.

## The short version

The rig is on, nobody is using the card, and you are logged in to it:

```bash
cd ~/beast-video/app
BEAST_VIDEO_BIND=tailnet scripts/video.sh up
```

It prints the address to open. To stop it and free the card:

```bash
cd ~/beast-video/app
scripts/video.sh down
```

The page alone, with the engine off and the card free for an LLM (this is
how the rig sits most of the time; it comes back by itself after a boot, at
boot with lingering on and at the owner's login without it: see [the
unit](#the-page-and-the-engine-are-two-things)):

```bash
cd ~/beast-video/app
BEAST_VIDEO_BIND=tailnet scripts/video.sh autostart on    # once; starts the page now and at every login
scripts/video.sh status                                   # engine down, beast-diffusion up, autostart on
```

If any of those does not go as described below, read on.

## The page and the engine are two things

| | The page (port 3010) | The engine (ComfyUI, port 8188) |
|---|---|---|
| Needs the card | no | yes, nearly all of it |
| Runs | all the time | only while pictures or clips are being made |
| Started by | its own unit, `beast-diffusion-page.service` (`scripts/video.sh autostart on`), or `scripts/video.sh page` | `scripts/video.sh up`, by hand |
| Stopped by | `scripts/video.sh down` | `scripts/video.sh engine-down` (or `down`) |
| With an LLM on the card | keeps running | must be down |

With the engine off the page shows "engine stopped" and a notice; every
result still plays and downloads, and presets and settings can be read and
changed. A job submitted then fails with "the video engine is not running on
the rig". The page was a core surface from the start; until 2026-12-04 it
could only be started together with the engine, so nothing was viewable while
the LLM served.

The three states of the rig:

| State | Commands, in `~/beast-video/app` unless said |
|---|---|
| LLM serving, page viewable (the usual one) | `scripts/video.sh engine-down`, then `cd ~/Documents/openbeast && ./start.sh -d` |
| Making pictures and clips | `cd ~/Documents/openbeast && ./stop.sh`, then `BEAST_VIDEO_LEASE_REPO=~/Documents/openbeast BEAST_VIDEO_BIND=tailnet scripts/video.sh up` |
| Everything off | `scripts/video.sh down`, and `./stop.sh` in the main checkout |

**The GPU lease.** Eval campaigns hold `scripts/gpu-lease.sh`'s lease in
the main checkout while they measure, and between two models the card is
empty. So `up` asks that lease (`gpu-lease.sh check`) as well as the card,
and refuses with "a measured job owns the card" while a campaign holds it:
wait for the campaign. This copy is not the main checkout, so
`BEAST_VIDEO_LEASE_REPO` names it; without it `up` sees only this copy's own
leases (the eval-arm lock it sees from any checkout). The
engine does not take the lease itself: a campaign started while a render
runs is kept off by `gpu-lease.sh acquire`'s memory floor (it refuses a card
already in use), not by a lease.

After a reboot the LLM does not come back by itself: nothing is listening,
so a plain `cd ~/Documents/openbeast && ./start.sh -d` starts the whole stack
(2026-12-04, about a minute to "Stack is up"). The stop-then-start below is
only for a rig whose helper services were relaunched by the watchdog.

`./stop.sh` never stops the page: the page is not one of the stack's
children. `./start.sh -d` refuses while helper services left from a boot
hold its ports ("port 3001 … is already in use"); its own message is the
fix: `./stop.sh`, then `./start.sh -d` (done that way on 2026-12-04, and the
page stayed up through it).

**The unit.** `autostart on` writes
`~/.config/systemd/user/beast-diffusion-page.service` with the settings in
force when it is run (so run it with `BEAST_VIDEO_BIND=tailnet`), and
`Restart=always`. It names the data folder and refuses to start while that
folder is missing, so a boot where the data drive has not unlocked yet does
not bring up an empty catalog: the unit retries every 20 seconds until the
drive is there. The same goes for tailscale not having its address yet.
`scripts/video.sh install` turns autostart on. `autostart off` turns it off;
`autostart status` (and `status`) says which.

It is a user unit, and on this rig lingering is off (`loginctl show-user "$USER"
-p Linger` says `no`), so it starts when the owner logs in, as the watchdog timer
does. To start it at boot with nobody logged in:
`sudo loginctl enable-linger "$USER"` (the owner's call).

## Rules, before anything else

1. **Never restart or stop the service while a job is running or waiting.** A
   job that is rendering when the service stops is lost (it is marked failed
   with "the service restarted while this clip was rendering"). Check first:
   see [Is anything running?](#is-anything-running).
2. **Run from `~/beast-video/app`, never from `~/Documents/openbeast`.** The
   second is the rig's main checkout: the LLM stack runs from it and a watchdog
   timer runs its health check every 5 minutes. Do not edit it, do not `git
   pull` it and do not change its `openbeast.conf` for beast-diffusion.
3. **The engine (ComfyUI) stays on loopback.** Its API runs any workflow and
   its extensions run code. Only the service on port 3010 is reachable from the
   tailnet. Never pass it another `--listen` address and never `tailscale
   serve` port 8188.
4. **One model family at a time.** The rig froze on 2026-11-28 when four
   model families were loaded back to back. The service now releases the
   engine's memory when the next job is of another family. If you drive the
   engine by hand, do the same: see [Memory](#memory-the-freeze-of-2026-11-28).
5. **The presets and results are the owner's.** Do not print, copy off or
   edit the contents of `data/presets` or `data/jobs` to test something. Make
   your own job, and delete it when the test is done.
6. **Weights are fetched with `scripts/weights-download.sh` only** (never
   `hf download`, `git clone` or `wget`).

## The rig as it stands

| | |
|---|---|
| Name | `beast` on the tailnet and in SSH configs. The machine's own hostname and the login are in the private `~/.config/openbeast/DEVICES.md` |
| System | Omarchy 4.6.0 (Arch Linux), kernel 7.3.6-11-omarchy (updated 2026-12-04 with `omarchy-update`) |
| Card | NVIDIA GeForce RTX 5090, 32 GB, driver 620.73.04. Since the 2026-12-04 update the module is prebuilt with the kernel (`linux-omarchy-nvidia-open`); `nvidia-open-dkms` is gone |
| Memory | 123 GB RAM |
| Disks | the system disk (2 TB, encrypted) and the data drive (4 TB, encrypted, btrfs) mounted at `/mnt/9100s4tb` |
| Python | 3.12.13 (`~/.local/bin/python3.12`) in both virtual environments |
| Engine | ComfyUI v0.46.0 at commit `a14e815c1`, PyTorch 2.11.0+cu128, no extra custom nodes |
| Tools the service calls | `ffmpeg`, `ffprobe` (`/usr/bin`), `nvidia-smi` |

### Where everything is

| Path | What |
|---|---|
| `~/beast-video/app/` | **the code that runs**: a copy of `agents/video_server.py`, `agents/video/`, `agents/brand/`, `agents/requirements.txt`, `scripts/video.sh` and `scripts/diffusion.sh` from this repository. Not a git checkout |
| `~/beast-video/ComfyUI/` | the engine, a git clone pinned to one commit by `scripts/video.sh` (`COMFY_REF`) |
| `~/beast-video/venv/` | the engine's Python environment (PyTorch) |
| `~/beast-video/app-venv/` | the service's Python environment (fastapi, uvicorn, httpx, python-multipart) |
| `~/beast-video/extra_model_paths.yaml` | tells the engine where the weights are. Written again by every `up`; do not edit it by hand |
| `~/beast-video/run/` | `engine.pid`, `server.pid`, `server.bind` (the address the service listens on), `engine.log`, `server.log` |
| `~/beast-video/stage/` | scratch space for updates: staged files, the copies they replaced, older helper scripts. Not in the repository |
| `~/beast-video/tools/scripts/` | a copy of `scripts/weights-download.sh` and what it needs |
| `/mnt/9100s4tb/weights/` | every model folder (see [Weights](#weights)) |
| `/mnt/9100s4tb/beast-video/data/` | `jobs/<id>/` (one folder per result), `presets/<id>.json`, `settings.json` |
| `/mnt/9100s4tb/beast-video/engine-input/`, `engine-output/` | the engine's working copies. The service empties them itself |

The names say "video" because the product was called beast-video first. The
product is beast-diffusion; the paths and the `BEAST_VIDEO_*` settings were
kept so nothing installed had to move.

### What listens where

| Port | Bound to | What |
|---|---|---|
| 3010 | the rig's Tailscale address | beast-diffusion: the page and the API. Plain HTTP inside the tailnet |
| 8188 | 127.0.0.1 | ComfyUI. Loopback only |

Because the service is bound to the Tailscale address, `curl
http://localhost:3010/` on the rig is refused. Use the address in
`~/beast-video/run/server.bind`:

```bash
A=$(cat ~/beast-video/run/server.bind)
curl -s http://$A:3010/healthz
```

There are no accounts: whoever can reach port 3010 on the tailnet can use it,
so the tailnet policy opens `:3010` to the owner's computers only
([TAILNET_POLICY.md](TAILNET_POLICY.md) §2). A web page open in a browser on
one of those computers cannot use it in their place: the service answers only
to known Host names and refuses writes a browser marks as coming from another
site ([BEAST_DIFFUSION.md](BEAST_DIFFUSION.md), Status). A name the rig is
opened by that it does not know (a new MagicDNS name, a proxy) gets "Invalid
host header": add it with `BEAST_VIDEO_ALLOWED_HOSTS` and run `autostart on`
again.

## Start it from a powered-off rig

### 1. Power on and get a shell

Press the power button. The system disk is encrypted (the kernel command line
has `cryptdevice=…:root`), so the boot may wait at the console for the disk
passphrase. Whether it unlocks without one was **not verified**: every restart
so far was done by Max at the machine. If the rig does not appear on the
tailnet a few minutes after power-on, someone has to look at its screen.

Then, from any device on the tailnet:

```bash
ssh beast
```

The page starts by itself once the owner is logged in (its unit, above). The
engine never starts by itself.

### 2. Check the data drive is mounted

```bash
findmnt /mnt/9100s4tb
ls /mnt/9100s4tb/beast-video/data
```

Expect a line naming `/dev/mapper/9100s4tb` (btrfs), and `jobs  presets
settings.json`.

**This check matters.** The drive is mounted with `nofail`, so the rig boots
without it if it does not unlock. `scripts/video.sh` then falls back to
`~/beast-video/data` without a word, and the page comes up with an empty
catalog and no results. Nothing is lost when that happens, but do not start
the service in that state. Get the drive mounted first (it needs `sudo`, so it
is the owner's job: `sudo systemctl start systemd-cryptsetup@9100s4tb.service
&& sudo mount /mnt/9100s4tb`), then go on.

### 3. Check the card is free

```bash
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
nvidia-smi --query-compute-apps=pid,used_memory,process_name --format=csv,noheader
```

Expect under 1 GB used (the desktop takes about 0.8 GB) and no compute
process. `up` refuses to start while another process holds 2 GB or more.

What else runs on this rig, and whether it matters:

| Running after boot | Matters? |
|---|---|
| Open WebUI, SearXNG, the maps containers (Docker), the tool server, the agent router, beast-gate, the dashboard, beast-artifact | No. None of them uses the card. Leave them alone |
| The watchdog timer (`openbeast-watchdog.timer`, every 5 minutes) | No, as observed: with the model server down it reports "DOWN llama.cpp server … not restarted here" and starts nothing on the card. It ran that way for two days beside beast-diffusion |
| `llama-server` (the LLM) | **Yes.** If it is running it holds the card. It was not running after the last two boots |

If an LLM is on the card, it is stopped with the stack's own script, and that
ends LLM service for everyone using the rig, so ask the owner first:

```bash
cd ~/Documents/openbeast && ./stop.sh
```

`./stop.sh` also leaves a marker (`.run/stopped`) that keeps the watchdog from
starting the stack again. `./start.sh` clears it.

### 4. Start

```bash
cd ~/beast-video/app
BEAST_VIDEO_BIND=tailnet scripts/video.sh up
```

Expected output, in this order:

```
engine starting (pid 12345)…
engine up on 127.0.0.1:8188
beast-diffusion up on <the rig's Tailscale address>:3010 (clips in /mnt/9100s4tb/beast-video/data)
open it from your tailnet: http://beast.<tailnet>.ts.net:3010/
```

What `up` does: writes `extra_model_paths.yaml`, starts ComfyUI from
`~/beast-video/ComfyUI` with `~/beast-video/venv` and waits up to 3 minutes
for it to answer, then starts `agents/video_server.py` with
`~/beast-video/app-venv` and waits up to 30 seconds for `/healthz`. Both are
detached (`setsid nohup`), so they keep running after you log out.

`BEAST_VIDEO_BIND=tailnet` is not optional for us. Without it the service
listens on 127.0.0.1 and no other device can open the page.

Running `up` again when both are already running changes nothing and is safe.
If only one of the two is down, `up` starts just that one.

### 5. Check it

```bash
cd ~/beast-video/app && scripts/video.sh status
A=$(cat ~/beast-video/run/server.bind)
curl -s http://$A:3010/healthz
curl -s "http://$A:3010/api/jobs?limit=1" | python3 -c 'import sys,json; d=json.load(sys.stdin); print("results", d["total"], "active", d["active"], "waiting", d["waiting"])'
```

Expect:

- `status`: `engine up`, `beast-diffusion up`, the card's memory, `clips
  /mnt/9100s4tb/beast-video/data/jobs (N stored)` and the address. If the
  clips line names `~/beast-video/data`, the drive was not mounted: go back to
  step 2.
- `/healthz`: `{"ok":true,"engine":true,"running":false,"worker":true}`.
- `/api/jobs`: the results that were there before (233 on 2026-11-30), with
  `active 0`.

Then open `http://beast.<tailnet>.ts.net:3010/` from a device on the tailnet.
The catalog should list the presets.

The first job after a start is slow to begin: the engine reads 11 to 21 GB of
model and a 12 to 17 GB text encoder from disk. Later jobs of the same kind
start at once.

## Is anything running?

Before a stop, a restart or a power-down:

```bash
A=$(cat ~/beast-video/run/server.bind)
curl -s "http://$A:3010/api/jobs?limit=1" | python3 -c 'import sys,json; d=json.load(sys.stdin); print("active", d["active"], "waiting", d["waiting"])'
```

Go on only at `active 0 waiting 0`. Otherwise wait, and check again: a long
sequence queues its clips one after another, so one quiet reading in the
middle is not the end. Two zero readings 20 seconds apart are.

## Stop it and power the rig down

```bash
cd ~/beast-video/app
scripts/video.sh down      # after the check above
scripts/video.sh status    # engine down, beast-diffusion down, card under 1 GB
sudo systemctl poweroff
```

`down` stops the service, then the engine, and the card is free. Results,
presets and settings are files on the data drive and are untouched. With
autostart on, `down` stops the page through its unit and autostart stays on:
the page is back at the next login.

`poweroff` asks for the owner's password. An agent logged in over SSH cannot
power the rig off: `systemctl poweroff` without `sudo` answers "Access denied
… requires interactive authentication". Stop the service, then hand the last
line to the owner.

To give the card back to the LLM instead of powering down:
`scripts/video.sh engine-down` (the page stays up), then
`cd ~/Documents/openbeast && ./start.sh -d` (the owner's call).

## Update the code on the rig

The rig runs a copy, not a checkout, so new code arrives as files. The
running copy matched `origin/main` at `83e22c12` on 2026-11-30.

Compare what runs with what you have: the same files, hashed the same way on
both sides (the first block on the rig, the second in a checkout; the lists
should be identical):

```bash
# on the rig
cd ~/beast-video/app && find agents/video_server.py agents/video agents/brand scripts/video.sh \
    -type f ! -name '*.pyc' | LC_ALL=C sort | xargs sha1sum

# in a checkout
D=$(mktemp -d) && git archive origin/main agents/video_server.py agents/video agents/brand scripts/video.sh \
    | tar -x -C "$D" && (cd "$D" && find agents/video_server.py agents/video agents/brand scripts/video.sh \
    -type f | LC_ALL=C sort | xargs sha1sum); rm -rf "$D"
```

`diff` the two lists: a line that differs names a file that changed.

**A change to `agents/video/page.html` only** needs no restart. The service
reads the page from disk on each request. Copy it in and reload the browser:

```bash
# from a checkout, on your machine
git show origin/main:agents/video/page.html | ssh beast 'cat > ~/beast-video/stage/page.new.html'
# on the rig
cp ~/beast-video/app/agents/video/page.html ~/beast-video/stage/page.before.html
cp ~/beast-video/stage/page.new.html ~/beast-video/app/agents/video/page.html
```

**A change to any Python file or to `scripts/video.sh`** needs the service
restarted, so it waits for an empty queue:

```bash
# 1. from a checkout: stage the files beside the app
git archive origin/main agents/video_server.py agents/video agents/brand agents/requirements.txt \
    scripts/video.sh scripts/diffusion.sh | ssh beast 'rm -rf ~/beast-video/stage/new && mkdir -p ~/beast-video/stage/new && tar -x -C ~/beast-video/stage/new'

# 2. on the rig: wait for "active 0 waiting 0" (see above), then
cd ~/beast-video
rm -rf stage/was && cp -a app stage/was          # what to roll back to
cp -a stage/new/. app/
systemctl --user restart beast-diffusion-page.service   # the page only; the engine keeps its models loaded
# (with autostart off: kill "$(cat run/server.pid)"; sleep 2; cd app && BEAST_VIDEO_BIND=tailnet scripts/video.sh page)
```

Then run the checks of step 5. To roll back: `kill` the service the same way,
`cp -a ~/beast-video/stage/was/. ~/beast-video/app/`, `up` again.

Restart the engine too (`scripts/video.sh down`, then `up`) only when a new
weights folder was added or the engine's pinned commit moved. A move of
`COMFY_REF` also needs the engine's lock regenerated (`scripts/video/lock.sh`,
see `scripts/video/requirements.txt`; `install` refuses a ComfyUI whose
requirements do not match it), then `scripts/video.sh install` again: with
internet, or with `--wheelhouse DIR` from a folder `scripts/video.sh stage
DIR` filled on a connected box.

`~/beast-video/stage/` also holds `swap3.sh`, a script that did the second
procedure by itself (wait for the queue, swap, restart, check, roll back on
failure). It has the rig's address written into it and is not in the
repository; read it before trusting it.

## Memory: the freeze of 2026-11-28

ComfyUI keeps each model it has used in memory. Four families back to back
(Sulphur-3, Qwen-Image, both LTX-2.5 bases, each with a 12 to 17 GB text
encoder) is more than the rig holds, and it froze hard enough to need the
power button.

The service now sends the engine `POST /free` whenever the next job's family
differs from the last. Since then the engine stayed between 31 and 61 GB of
RAM across all four.

If you talk to the engine yourself, on the rig:

```bash
curl -s -X POST http://127.0.0.1:8188/free -H 'content-type: application/json' \
  -d '{"unload_models": true, "free_memory": true}'
free -g; nvidia-smi --query-gpu=memory.used --format=csv,noheader
```

before and after each change of family. Do not test a new large model without
checking the queue is empty and telling the owner the rig is in use.

## When it does not work

| What you see | Cause | What to do |
|---|---|---|
| `video.sh: BEAST_VIDEO_BIND=tailnet, but tailscale has no address here` | Tailscale is not up | `tailscale status`; the owner runs `sudo tailscale up` |
| `the GPU is in use: pid …` then `stop that first` | another process holds the card | step 3. If the process is an old engine whose pid file is gone, `kill` that pid |
| `the engine did not answer within 3 minutes` | ComfyUI failed to start | `tail -50 ~/beast-video/run/engine.log`. Usual causes: the card is not visible (`nvidia-smi` fails: a driver or kernel update needs a reboot), or the environment is broken (`~/beast-video/venv/bin/python -c 'import torch; print(torch.cuda.is_available())'`) |
| `beast-diffusion did not start` | the service failed to start | `tail -50 ~/beast-video/run/server.log`. Usual causes: port 3010 still held by an old service (`ss -ltnp \| grep 3010`), or a Python error after an update (roll back) |
| The page opens but the catalog and results are empty | the data drive was not mounted and the service is using `~/beast-video/data` | `down`, mount the drive (step 2), `up`. Then remove the stray `~/beast-video/data` once you have confirmed it holds nothing worth keeping |
| The page does not open from another device | the service is on loopback, or the device is off the tailnet | `cat ~/beast-video/run/server.bind` must not be `127.0.0.1`. If it is: `down` (empty queue), then `up` with `BEAST_VIDEO_BIND=tailnet` |
| `not installed yet: scripts/video.sh install` | you are not the rig's owner account, or `BEAST_VIDEO_HOME` points elsewhere | run as the owner account with no `BEAST_VIDEO_HOME` set |
| `the GPU lease is HELD by pid … — a measured job owns the card` | an eval campaign holds the GPU lease in the main checkout | wait for it; `scripts/gpu-lease.sh status` in the main checkout says who and since when. `--ignore-lease` only when you have looked |
| `the data folder used last, … is missing now` | the data drive is not mounted, and the default fell back to `~/beast-video/data` | step 2: mount the drive. `BEAST_VIDEO_FORCE_DIR=1` only when the move to the other folder is meant |
| `Invalid host header` in the browser | the page was opened by a name the service does not know | open it by its `*.ts.net` name or its address, or add the name with `BEAST_VIDEO_ALLOWED_HOSTS` (then `autostart on` again so the unit carries it) |
| A job fails with a missing-file error from the engine | a weights file is absent or the drive is not mounted | [Weights](#weights) |
| A job fails with "the engine lost this job while it was rendering (did it restart?)" | the engine died mid-render, most often out of memory | `scripts/video.sh status`; `up` again if the engine is down; `dmesg \| grep -i -E 'oom\|killed'` needs sudo. Queue the job again |
| Jobs wait and nothing renders | the engine is down while the service is up | `curl -s http://$A:3010/healthz` shows `"engine":false`. `scripts/video.sh up` starts the missing half |
| The rig stops answering under load | memory | above. It needs the power button, then this page from step 1 |

Logs: `scripts/video.sh logs` follows both. The engine's log shows each model
load and each sampling step; the service's log shows each request.

## Rebuild it from nothing

For a new system disk or a second rig. Needs internet once, for the engine,
PyTorch and any weights not on the drive.

```bash
# 1. the code: from a checkout of this repository, on any machine
ssh beast 'mkdir -p ~/beast-video/app'
git archive origin/main agents/video_server.py agents/video agents/brand agents/requirements.txt \
    scripts/video.sh scripts/diffusion.sh | ssh beast 'tar -x -C ~/beast-video/app'

# 2. on the rig: the engine at its pinned commit, PyTorch, both environments
cd ~/beast-video/app && scripts/video.sh install
```

`install` needs `git`, a Python 3.11 to 3.13 (it looks for `python3.12`
first; PyTorch has no wheels for newer ones), `ffmpeg` and the NVIDIA driver.
It ends by naming any of the four Sulphur-3 files it cannot find. On a rig
that is itself a checkout of this repository, step 1 is not needed:
`scripts/video.sh` runs the service from the checkout it is in.

### Weights

All under `/mnt/9100s4tb/weights` (`BEAST_VIDEO_WEIGHTS`), read in place. The
folder names are fixed: `scripts/video.sh` writes them into
`extra_model_paths.yaml`. Which file in each folder is used, and the download
command for each, is in [BEAST_DIFFUSION.md](BEAST_DIFFUSION.md) under "What
runs", "Image mode" and "Enhancing a result".

| Folder | For | On the drive |
|---|---|---|
| `SulphurAI-Sulphur-3` | video: the model (`quantized/s3_w4a8.safetensors` by default) | 258 GB, every build |
| `Comfy-Org-MiniMax-H3` | video: the text encoder | 15 GB |
| `unsloth-MiniMax-H3-GGUF` | video: the video and audio decoders (`vae/`) | 204 GB, only `vae/` is used |
| `chatrlabs-Qwen-Image-2.1-Uncensored-Omni-Quantized` | image: the model | 87 GB |
| `Comfy-Org-Qwen-Image-2.1` | image: text encoder and decoder | 32 GB |
| `chatrlabs-Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1` | image: the Turbo LoRA | 0.6 GB |
| `Lightricks-LTX-2.5` | enhance: the official base, its text encoder, decoder and distilled LoRA | 44 GB |
| `ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8` | enhance: the uncensored base (`split/`) | 156 GB |
| `CQdesign-LTX-2.5-CQ-Video-and-Image-Enhancer-LoRAs` | enhance: the enhancer LoRAs | 2.5 GB |

Video works with the first three alone. A mode whose files are missing fails
its jobs; the others keep working.

```bash
~/beast-video/tools/scripts/weights-download.sh --dry-run https://huggingface.co/ORG/REPO /mnt/9100s4tb/weights/ORG-REPO
```

`--dry-run` shows the size first; `--include GLOB` picks one file. After a new
folder appears, restart the engine (`down`, `up`, on an empty queue).

### Back up

Everything that cannot be made again is in `/mnt/9100s4tb/beast-video/data`
(1.8 GB on 2026-11-30): results, presets, settings. Weights and the engine can
be downloaded again; the code is this repository.

## Not verified

- The page's unit with the data drive still locked. Across a real boot it
  is verified: on 2026-12-04, after the full system update and with lingering
  on, the unit's first start failed and the second, 20 seconds later, came up
  on the tailnet address with all 233 results. Which of the two things it
  waits for was missing on the first try was not looked at.
- Whether the rig boots to the network without someone typing a disk
  passphrase at its console.
- Whether the data drive unlocks by itself at boot. It was mounted after the
  last boot (2026-11-28) with no action by an agent; `/etc/crypttab` is
  readable by root only.
- The rebuild procedure as one run from an empty disk. Each step was done on
  this rig, but over several days and not in this order.
- `scripts/video.sh publish` (HTTPS through `tailscale serve`). We use
  `BEAST_VIDEO_BIND=tailnet` instead; on this rig `publish` needs root.
