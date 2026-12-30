# beast-diffusion

Video, pictures and their enhancement, made by diffusion models on the RTX
5090 rig, in place of an LLM. One service, one page, one queue, one name. Open
the page from any device on the tailnet and choose what to make:

- **Video**: a clip with sound from a picture and a prompt (Sulphur-3).
- **Image**: a picture from a prompt, or an edit of a picture you give it
  (Qwen-Image 2.1; [below](#image-mode)).
- **Sequence**: clips chained past 15 seconds and joined, and a follow-up to
  any finished video ([below](#sequences-clips-chained-past-15-seconds)).
- **Enhance**: a sharper, larger version of a result or of a picture of your
  own (LTX-2.5; [below](#enhancing-a-result)).

Everything is rendered and stored on the rig, plays in the page, and
downloads as a file.

It was three names until 2026-11-29: beast-video, beast-image and
beast-enhance, one per tab, with the header changing as you switched. It is
one product, so it has one name. The names underneath did not move, so
nothing installed has to: the script is `scripts/video.sh`
(`scripts/diffusion.sh` runs the same thing), the code is
`agents/video_server.py` and `agents/video/`, the settings are `BEAST_VIDEO_*`
and `BEAST_IMAGE_*`, and the files live under `~/beast-video`.

**Status: an experiment** (2026-11-27; image mode 2026-11-28). `start.sh`
keeps the page up when beast-diffusion is set up (`BEAST_DIFFUSION_PAGE=auto|true|false`
in `openbeast.conf`); it never starts the engine. There is no dashboard row
and there are no accounts: whoever can reach its port can use it, so keep it
on a tailnet you own, open to your own computers only
([TAILNET_POLICY.md](TAILNET_POLICY.md) §2). The service answers only to
known Host names (loopback, this machine, `*.ts.net`, the address it is bound
to, `BEAST_VIDEO_ALLOWED_HOSTS`) and refuses a change that a browser says came
from another site's page, so a web page open in the same browser cannot use
it. Uploads are capped before they are read.

## What runs

```
browser ── tailnet ──▶ beast-diffusion :3010 ──▶ ComfyUI 127.0.0.1:8188 ──▶ GPU
                           │
                           ├── <clips>/data/jobs/<id>/{job.json, first.png, clip.mp4}
                           └── <clips>/data/presets/<id>.json
```

| Piece | What it is | Where |
|---|---|---|
| Model | Sulphur-3, a fine-tune of MiniMax H3. One denoiser makes the video and a stereo sound track together, at 24 fps | `SulphurAI-Sulphur-3/quantized/s3_w4a8.safetensors` (11 GB, the default) |
| Text encoder | Qwen3-VL 32B as repackaged for ComfyUI, NVFP4 | `Comfy-Org-MiniMax-H3/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` (16 GB) |
| Decoders | video and audio VAE | `unsloth-MiniMax-H3-GGUF/vae/` |
| Engine | ComfyUI, pinned to one commit (v0.46.0), in its own venv, headless on loopback | `~/beast-video/ComfyUI`, `~/beast-video/venv` |
| Service | `agents/video_server.py` and `agents/video/` (the page and the workflow builder) | this repo |
| Launcher | `scripts/video.sh` | this repo |

The model folders are read where they are, under `BEAST_VIDEO_WEIGHTS` (by
default the stack's own `WEIGHTS_DIR`); nothing is copied. Clips go to
`$BEAST_VIDEO_DIR/data/jobs` (by default `~/beast-video/data/data/jobs`). A
rig that keeps both on a data drive names them in its `openbeast.conf`:

```bash
BEAST_VIDEO_WEIGHTS=/path/to/data-drive/weights
BEAST_VIDEO_DIR=/path/to/data-drive/beast-video
```

The script never names one machine's mount path. When neither the
environment nor `openbeast.conf` sets them, the values the page's autostart
unit was written with come next, so a hand-run `up` uses the same folders as
the running page; `scripts/video.sh autostart on` rewrites the unit after a
change.

The engine keeps its own copy of each picture it is handed and each clip it
writes (`engine-input/`, `engine-output/` beside `data/`). The service deletes
a job's copies when the job ends, and any left over when it starts, so the job
folder is the one place a clip lives.

ComfyUI is never published. Its API runs any workflow and its extensions run
code. beast-diffusion builds one fixed graph from validated numbers and strings
(`agents/video/workflow.py`, `image.py` and `enhance.py`; the checks clips and
pictures share are in `agents/video/params.py`), and the only files it hands the engine are the
uploaded pictures, checked to be PNG, JPEG, WebP or GIF.

## Run it

The step-by-step runbook for the rig as we run it (cold start from a
powered-off machine, checks, stopping, updating the code, troubleshooting) is
[BEAST_DIFFUSION_RUNBOOK.md](BEAST_DIFFUSION_RUNBOOK.md). This section is the summary.

The page and the engine are separate. The page needs no card and runs all
the time (`scripts/video.sh autostart on`, or `scripts/video.sh page`): with
the engine off it shows what was made and says "engine stopped". `start.sh`
makes sure it is up on a host where beast-diffusion is set up
(`BEAST_DIFFUSION_PAGE`, default `auto`), and `./stop.sh` leaves it running.

The engine is started by hand, on the rig, with the LLM stack stopped
(`./stop.sh`): the video model needs nearly the whole card, and `up` refuses
while another process holds it. It also refuses, before the engine launches,
while somebody else's GPU lease is held (`scripts/gpu-lease.sh status`: a
campaign between two cells has no process on the card yet) or an eval arm on
this host holds the eval-arm lock (`python3 agents/eval_lock.py`);
`scripts/video.sh up --ignore-lease` is the override. `up` only checks the
lease and never holds it for the engine's lifetime, so a later `./start.sh`
is not refused because of it. The lease lives in the checkout's `.run/`
(or `OPENBEAST_RUN_DIR`): run `up` from a copy on the rig and it sees that
copy's leases unless `BEAST_VIDEO_LEASE_REPO` names the stack's checkout
([the runbook](BEAST_DIFFUSION_RUNBOOK.md#the-page-and-the-engine-are-two-things)),
while the eval-arm lock has a host-wide copy and is seen from any checkout.

```bash
scripts/video.sh install                     # once: engine, PyTorch, the service's venv (hash-checked)
BEAST_VIDEO_BIND=tailnet scripts/video.sh up # start both; prints the address to open
scripts/video.sh status
scripts/video.sh down                        # stop both and free the card, then ./start.sh
```

The text encoder is the one file not already on the drive:

```bash
scripts/weights-download.sh --include 'text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors' \
  https://huggingface.co/Comfy-Org/MiniMax-H3 "$BEAST_VIDEO_WEIGHTS/Comfy-Org-MiniMax-H3"
```

Two ways to reach it from another device:

- `BEAST_VIDEO_BIND=tailnet`: the service listens on the rig's Tailscale
  address. `http://<rig>.<tailnet>.ts.net:3010/`, plain HTTP inside the
  tailnet's own encryption. Needs no sudo. Every device the tailnet policy
  lets reach `:3010` can use it, so this mode relies on the policy's `:3010`
  row (the owner's computers only, [TAILNET_POLICY.md](TAILNET_POLICY.md) §2);
  under Tailscale's default allow-all policy every node reaches it.
- Default bind (loopback) plus `scripts/video.sh publish`: tailnet-only HTTPS
  on `:8448` through `tailscale serve`. On a rig whose serve config already
  mounts a Unix socket (beast-artifact's does), Tailscale wants root for any
  change: run `sudo tailscale serve --bg --https=8448 http://127.0.0.1:3010`.

`scripts/video.sh unpublish` takes the `publish` mount away again; the port is
`BEAST_VIDEO_TS_PORT` (default 8448).

`scripts/video.sh` records the data folder it used last (`$BEAST_VIDEO_HOME/run/data.dir`)
and refuses to start on another one while that one is missing (the data drive
not mounted, so the default fell back to `$BEAST_VIDEO_HOME/data`):
`BEAST_VIDEO_FORCE_DIR=1` says the change is meant.

Every variable (`scripts/video.sh` reads the first group and hands the
service what it needs; `agents/video_server.py` reads the rest):

| Variable | Default | What |
|---|---|---|
| `BEAST_VIDEO_HOME` | `~/beast-video` | the engine, both venvs, pid files and logs |
| `BEAST_VIDEO_WEIGHTS` | `openbeast.conf`'s `BEAST_VIDEO_WEIGHTS`, else the page unit's, else `WEIGHTS_DIR` (`scripts/lib/weights.sh`) | the folder holding the model repos |
| `BEAST_VIDEO_DIR` | `openbeast.conf`'s `BEAST_VIDEO_DIR`, else the page unit's, else `$BEAST_VIDEO_HOME/data` | jobs, presets and settings (in its `data/`) |
| `BEAST_VIDEO_WHEELHOUSE` | unset | the folder `scripts/video.sh stage` filled: `install` and `install-page` then contact no network |
| `BEAST_VIDEO_FORCE_DIR` | unset | `1`: start on another data folder although the one used last is missing |
| `BEAST_VIDEO_PORT` | 3010 | the service's port |
| `BEAST_VIDEO_BIND` | `127.0.0.1` | `tailnet`: listen on this rig's Tailscale address (the service gets it as `OPENBEAST_BIND`) |
| `BEAST_VIDEO_TS_PORT` | 8448 | the HTTPS port of `publish` |
| `BEAST_VIDEO_ENGINE_PORT` | 8188 | ComfyUI's loopback port (the service gets `BEAST_VIDEO_COMFY=http://127.0.0.1:<port>`) |
| `BEAST_VIDEO_ALLOWED_HOSTS` | none | extra Host names the service answers to, comma separated. With `BEAST_VIDEO_BIND=tailnet`, `video.sh` adds the rig's tailnet name and its short form |
| `BEAST_VIDEO_LEASE_REPO` | the checkout `video.sh` is in | the checkout whose GPU lease `up` honours |
| `BEAST_VIDEO_REQUIRE_DATA` | unset (the unit sets `1`) | refuse to start while the data folder is missing |
| `BEAST_VIDEO_ENGINE_INPUT`, `BEAST_VIDEO_ENGINE_OUTPUT` | set by `video.sh` to `engine-input/`, `engine-output/` beside `data/` | the engine's own folders, which the service empties as jobs end |
| `BEAST_VIDEO_FFMPEG`, `BEAST_VIDEO_FFPROBE` | `ffmpeg`, `ffprobe` | what joins a sequence's parts |
| `BEAST_VIDEO_MODEL`, `BEAST_VIDEO_TEXT_ENCODER`, `BEAST_VIDEO_VAE`, `BEAST_VIDEO_AUDIO_VAE` | the Sulphur-3 files | other files for clips |
| `BEAST_IMAGE_MODEL`, `BEAST_IMAGE_TEXT_ENCODER`, `BEAST_IMAGE_VAE`, `BEAST_IMAGE_TURBO_LORA` | the Qwen-Image 2.1 files | other files for pictures ([Image mode](#image-mode)) |
| `BEAST_ENHANCE_MODEL`, `BEAST_ENHANCE_TEXT_ENCODER`, `BEAST_ENHANCE_DISTILL_LORA` | the uncensored LTX-2.5 build, no distilled LoRA | the "uncensored" enhance base |
| `BEAST_ENHANCE_OFFICIAL_MODEL`, `BEAST_ENHANCE_OFFICIAL_TEXT_ENCODER`, `BEAST_ENHANCE_OFFICIAL_DISTILL_LORA` | Lightricks' int8 dev model, its text encoder, its distilled LoRA | the "official" enhance base |
| `BEAST_ENHANCE_VAE`, `BEAST_ENHANCE_LORA_VIDEO`, `BEAST_ENHANCE_LORA_IMAGE`, `BEAST_ENHANCE_VAE_CRISP` | the enhancer author's decoder, the CQ enhancer LoRAs, the uncensored repo's decoder | shared by both bases ([Enhancing a result](#enhancing-a-result)) |

Offline: everything above except `install` and the one download works with no
internet. `install` needs GitHub, PyPI and the PyTorch index once, or none of
them with a wheelhouse.

### What `install` installs, and installing with no network

Every Python package is pinned by sha256 and installed with
`pip --require-hashes --no-deps --only-binary :all:`, as the stack's own
closure is (`scripts/pydeps.sh`):

- the engine's venv from `scripts/video/requirements.lock`: PyTorch 2.13.0,
  the CUDA 13.0 build, and ComfyUI's `requirements.txt` at the pinned commit,
  105 packages resolved for CPython 3.12 on linux x86_64 (the one target;
  `install` refuses another python). `scripts/video/requirements.txt` holds
  the direct requirements, and `scripts/video/lock.sh` regenerates the lock
  (online, with uv; nothing newer than its `LOCK_DATE`). `install` refuses a
  ComfyUI whose `requirements.txt` is not the one the lock was made from, so
  the commit cannot move without the lock;
- the page's venv from `agents/requirements.lock` (it needs fastapi,
  uvicorn, httpx and python-multipart, all pinned in
  `agents/requirements.txt`), through `scripts/pydeps.sh install`.

**Upgrading from CUDA 12.8.** Rebuild the offline wheelhouse for CUDA 13.0
and confirm driver support on the target rig first. The new lock addresses
[the TorchScript advisory](https://github.com/advisories/GHSA-rrmf-rvhw-rf47).
Existing installations keep their packages until you rerun the installer.
Run the GPU smoke test before serving. The published runbook measurements
used the earlier build.

A hash mismatch stops the install; it is never retried unpinned. For a rig
with no internet, fill a folder on any connected box and carry it over:

```bash
scripts/video.sh stage /media/usb/beast-diffusion   # connected box: ComfyUI at the pin, both venvs' wheels, a MANIFEST
scripts/video.sh install --wheelhouse /media/usb/beast-diffusion   # the rig, same commit of this repo: no network
```

`stage` downloads the wheels for the rig's target whatever box it runs on
(several GB: PyTorch and the CUDA libraries), each checked against its lock
as it arrives; `install --wheelhouse` checks them again and takes ComfyUI
from the folder's bare repository at the pinned commit.

Removing it: `scripts/uninstall.sh` stops the page and the engine, removes
the page's unit and takes the `:8448` mount down, then lists
`~/beast-video` and the clip folder with their sizes and the command that
removes each. It never deletes them.

## The page

| Field | Default | Notes |
|---|---|---|
| First frame | none | The picture to animate. Choosing one fills Custom width and height (under Advanced) with the largest size the model takes in the picture's shape, every time, so the picture is scaled and not squeezed. Picking a Size preset afterwards overrides that. Empty means text-to-video. Paste works too |
| Last frame | none | Optional picture to end on |
| Prompt | empty | What happens, what the camera does, what it sounds like |
| Negative prompt | empty | What to keep out. Under the prompt box. Only used when guidance is above 1 |
| Size | 672 × 384 | Up to 1344 × 768, the model's native canvas. Multiples of 32 |
| Length | 5 s | 3, 5, 8, 10 or 15 s on the form (the API takes any length from 1 to 15 s). Frame counts are 17k + 5: 5 s is 124 frames |
| Steps | 40 | 20 is Sulphur-3's own recommendation and takes half the time; 8 is a quick draft |
| Seed | random | Shown on the result; give it again to repeat a clip. 0 to 9007199254740991 (2^53 - 1, the largest whole number a browser keeps exactly); the rig's own draws are below 2^48 |
| Advanced | shift 12 / 3, guidance 1, euler, simple | Sulphur-3's recommended settings. It is guidance-distilled: above 1 the time doubles and the negative prompt applies. The model picker lists the other whole denoisers on the drive |

Clips render one at a time, oldest first.

**A card**, top to bottom:

| Part | What it shows |
|---|---|
| The picture or clip | with, under it, **Original** and **Enhanced** when an enhanced version exists, and a menu of versions when there are several. A tab switches in place: the new picture or clip is fetched behind the one on show and takes its place when ready (the left and right keys move between tabs) |
| Top line | what it is: Video or Image, the model that made it in words (Sulphur-3, Qwen-Image 2.1 Omni, the LTX-2.5 build; hover for the file), **Enhanced** when enhanced versions exist, and its state while it is not finished |
| The corner | three icons: **Favorite** (the star, on a finished result), **Archive** (the box) and **Delete** (the bin, which asks once more in words) |
| While it waits or renders | the bar, what the engine is doing, the time spent so far, and what is expected: "about 12 min left · done around 9:42 PM" on the one rendering, "starts in about 12 min · done around 10:05 PM" on one that waits (see "How long is left") |
| Second line | when it was made, how long it took, its size, and its preset if it has one |
| Prompt, negative prompt | cut to a few lines; a click opens and closes them |
| Settings | size, length, steps, seed |
| Buttons | **Download**, **Share** on a phone, **Enhance**, **Stop** while it renders |
| Quiet links | **Edit** and **Animate** (a picture), **Reuse**, **Save preset**, and the list that moves it to a preset |

**A result's own page** (`#/item/<id>`). **Details** on any card, or a click
on a picture, opens the result at full size with everything known about it:
the prompt and negative prompt in full with **Copy**, every setting, its
starting pictures, when it was made and how long it waited and took, and a
table of its enhanced versions with what each changed. The card's buttons
all work there, and the address can be kept or sent. An enhanced version's
own id leads to its original's page with that version on show.

**Back returns to where you were.** Every page of the browser's history
remembers how it was left: which page of results, the search, and how far
down. **Back** from a result's page (the link at its top, the browser's
button or a phone's swipe) opens the list on the same page of results with
the card you opened where it was on the screen, and holds it there while the
pictures above it load. The same holds for the catalog after a preset's
page, and after a reload: the places are kept for the tab
(`sessionStorage`). A click on a place in the navigation is a fresh visit and
starts at the top.

**The archive** (`#/archive`). The box at a card's corner puts a result away
without deleting it. It leaves every feed, the counts and its preset's
results, and waits in the archive: the same cards, tabs, search and pager,
with the box replaced by an arrow that brings it back. Its enhanced versions
go with it. The **Archive** tab at the top of Content says how many are there, and so does a link beside the title of the Create page's feed. Deleting
is unchanged and for good, from a feed or from the archive.

**Favorites** (`#/favorites`). The star at the corner of a finished result
marks it as a favorite; a second click takes the star off. A favorite stays
where it is, in every feed, and also shows on the Favorites tab at the top of
Content, which says how many there are. That page is for looking closely: one
result to a row, the clip or picture large, its prompts in full instead of
cut to four lines (on a desk; a phone shows the same card as every feed),
and when it was starred. The latest starred comes first,
not the newest made. The All / Videos / Images tabs, the search and the pager
work there as in any feed. The star belongs to the result: its enhanced
versions and a sequence's parts go with it, and neither can be starred on
its own. An archived favorite keeps its star and leaves Favorites until it is
brought back. The record's `favorite` field is the time it was starred.

**How long is left.** While anything waits or renders, the rig says what it
expects, going by what it took for renders like it:

- A job's whole time is the median of the latest nine finished renders of
  exactly its shape (made or enhanced, video or image, model, size, frames,
  steps). With none of that shape, it is scaled from the latest renders of
  the same kind and model by size (pixels x frames x steps), which is rougher.
- The one rendering starts from that figure less the time already spent, and
  moves toward its own pace as its bar fills (at 60 % its own pace counts for
  60 %). Once it has run past what was expected, only its own pace is used.
- One that waits adds up everything ahead of it in the queue, then its own
  time. A sequence, or an enhanced sequence, is done when its last part is.
- The Create page says when the whole queue should be empty.
- Nothing is made up: a job nothing like which has finished here shows no
  estimate, and neither does anything queued behind it.

The figures are estimates. A render that follows another model pays for
loading it, which the history only averages in, and the join at the end of a
sequence (seconds) is not counted. In the API these are `eta_seconds`
(seconds until done) and `eta_wait` (seconds until it starts; absent once it
has) on each waiting or running job, and `eta_seconds` on the list itself for
the whole queue (null when nothing is live or any of it has no estimate).

Measured on the rig (RTX 5090, `s3_w4a8`, 672 × 384, from a first frame):

| Clip | Steps | Time |
|---|---|---|
| 3 s (73 frames) | 8 | 30 s |
| 5 s (124 frames) | 20 | 98 s, 118 s for the first clip after `up` (model load) |

**In a background tab** the page stops asking the rig: the results, the
config, the counts and the settings are not fetched while the tab is hidden,
and all of them are fetched at once when it is shown again. A phone left on
the page through a nine-hour sequence costs the rig nothing until it is
looked at.

**From the keyboard and a screen reader.** Every row of tabs moves with Left
and Right (Home and End); the versions menu with Up and Down; the "Enhance
with other settings" panel keeps the focus inside it until it is closed
(Escape). The render and enhancement bars are progress bars with a value, and
a running job's phase is announced when it changes, not on every poll.

## Feeds, search and the prompt catalog

There is no database. A job is its folder, and `job.json` in it holds the
prompt, the negative prompt and every setting. The service reads the folders
once when it starts and keeps the jobs in memory, so a page of a feed or a
search never walks the drive; every change is written to the folder first. A
job folder copied in by hand shows up after a restart of the service.

**Feeds.** Above the results: **All**, **Videos** and **Images**, each with
its count, 30 results to a page (the Settings page changes that), newest first. Under the list: **Newer**,
page numbers (the first two, the last two and those around the current one)
and **Older**, with a line saying which results are shown, which page of how
many, and how many results and pages come after it. The page remembers which feed you were on.

**Search.** The box beside the feeds matches the prompt and the negative
prompt: every word you type must appear, in any order and any case. It
searches the feed you are on.

**The look.** The page wears the brand every OpenBeast page shares
([BRAND.md](BRAND.md)): the `OB` mark and the OPENBEAST wordmark at the left of
the header, then the service's name, beast-diffusion. Below 1040 px the wordmark goes and the mark stands for it.
The service serves the icon (`/favicon.svg`) and the two Geist fonts
(`/fonts/`) from `agents/brand/`, so a copied install needs that directory
beside `video_server.py`.

**Moving around.** The header has three places: **Create**, **Content** and
**Catalog**. What belongs to one of them is chosen inside it: **Video**,
**Image** and **Enhance** are the three tabs at the top of the Create panel
(`#/`, `#/enhance`), and **On show**, **Favorites** and **Archive** are the
three tabs at the top of Content (`#/content`, `#/favorites`, `#/archive`). **Metrics** and **Settings** are
tools, not places to make things: two icons at the far right. Every address
still works by itself.

**The rig in the header.** The readout beside the storage is the card right
now, from `nvidia-smi`: temperature (amber from 80 °C, red from 87), load,
and free memory. A click opens a panel with the rest: memory used, power
against its limit, the fan, the clock where the card reports one, the
machine's own memory and processor load, the engine's state and the driver.
The page asks every 6 seconds, every 2 while the panel is open, and not at
all while its tab is hidden; the service runs `nvidia-smi` at most once in 2
seconds however many pages ask. A rig without `nvidia-smi` shows what the
engine knows (free memory). A phone shows the temperature and the free
memory, and under 380 pixels the temperature alone.

**Storage in the header.** Beside the rig's readout the header says how
many results there are and what they take on the rig's drive, split into
videos and images (a phone shows the total alone). It counts every file in
each job's folder: the clip or picture, the pictures the job started from
and its record. A click opens the metrics.

**Metrics** (`#/metrics`). Counted from the jobs the service holds in memory,
so it is current: the page asks again every 4 seconds while it is open, and
whenever a job starts, finishes or is deleted.

| Part | What it shows |
|---|---|
| Tiles | results (images, videos); bytes on disk, the share of the drive and what is free; total time spent rendering; footage made; success rate with failed and stopped counts; mean, median and longest wait in the queue; results in the last 24 hours; mean size of a result; the cost of a model switch |
| Storage | the split between videos and images, how much of it is starting pictures and records, the drive's free space |
| Images: time to finish, by steps | one row per step count (Turbo runs apart): jobs, mean, standard deviation, variance, fastest, median, slowest, seconds per step, mean size in megapixels, and a bar from fastest to slowest with the mean marked |
| Videos: time to finish, by length and steps | the same, one row per length and step count |
| Finished per day | the last 14 days with something finished, videos and images stacked |
| By model | jobs, mean and median time per model file |
| Most used presets | the eight presets with the most results |

A job's time is `seconds_taken`: from the moment the worker takes the job to
the finished file. The first job after a change between images and videos
therefore includes loading the model, which is why a group's slowest run can
sit far from its median. **After a model switch** measures that: the mean
extra time of jobs whose predecessor on the card (the job the worker ran
just before, whether it finished, failed or was stopped) was of the other
kind or used another model file, against the mean of jobs with the very same
model, size, length and steps that ran without a switch. The first job on
record counts on neither side, and a predecessor that has since been deleted
cannot be seen. Variance is the sample
variance (n − 1), so a group of one job shows none. Only finished jobs are
timed; failed and stopped ones count toward the success rate alone.

**Content** (`#/content`). Everything made on the rig, without the form: the
same feed as the Create page (All, Videos, Images, search, both pagers, every
button on a card) laid out as a gallery across the full width, three cards
to a row on a wide screen and one on a phone. **Reuse**, **Edit** and
**Animate** take you to the Create page with the form filled.

The name at the top left (beast-diffusion) is a link to the
Create page, from anywhere.

**Settings** (`#/settings`). Kept on the rig in `data/settings.json`, one
small JSON file, so a phone and a desk see the same ones; a change made on
another device arrives within a minute, or on a reload. **Save** writes
them; **Back to the defaults** fills the defaults in for you to save.

| Setting | Default | What it does |
|---|---|---|
| Results per page | 30 | How many cards a page of any feed shows (10 to 200) |
| Ask twice before deleting a result | on | Off deletes on the first press. Presets always ask twice |
| Loop clips | off | A clip plays again when it ends |
| Image steps, Video steps | 50, 40 | 1 to 100 for an image, 1 to 80 for a video. Where the Create form starts, and what a preset pasted into the catalog gets when its Steps box is empty. Turbo still sets 8 |
| Video length | 5 s | 3, 5, 8, 10 or 15 s. Where the Length list starts |
| Image negative prompt, Video negative prompt | empty | Fills the negative prompt box of an empty form, and a pasted preset whose box is empty. Choosing a preset or pressing Reuse replaces it |
| Scale large photos before sending | on | Off sends the original file |
| Theme | follow the device | Or always light, or always dark |

The settings shape the page only. The API's own defaults are unchanged
(35 steps for a picture left without `steps`), saved presets keep their
values, and a file edited by hand into nonsense falls back to the defaults
one name at a time.

**Long lists.** A page holds 30 results unless the settings say otherwise. The pager sits above the results as well as below them, so
a page turns without scrolling to the end. A round arrow appears at the
bottom right once you are well down any page and takes you back to the top;
a long list also ends in a **Back to top** button.

**On a phone.** Under 860 pixels wide the page is one column and built for a
thumb:

| What | On a phone |
|---|---|
| Moving around | A tab bar at the bottom: **Create**, **Content**, **Catalog**, **Metrics** and **Settings**. The tab you are on takes you to the top of its page. Enhance is a tab of the Create panel and the archive a tab of Content, as on a desk |
| The header | The name, the bytes on disk, and the card's temperature and free memory; a tap opens the rig's panel |
| Choosing a picture | Tap a picture box: the phone opens its own sheet with the photo library, the camera and Files. An iPhone hands a HEIC photo over as JPEG |
| Large photos | A JPEG or WebP over 3 MB and wider or taller than 3072 pixels is scaled to 3072 on its long side in the browser before it is sent, on any device. The models take far less, and the upload is quicker. PNG and GIF go as they are |
| A result | **Share** opens the phone's share sheet (save to Photos, AirDrop, Messages). In a feed a prompt is cut at two lines and a negative prompt at one, so a long one does not fill the screen (six and three on a result's own page); tap either to open it. The star, the box and the bin keep their own room at the card's corner, and while Delete asks once more it stands there alone. The pager under the list goes to the top of the next page. On show, Favorites and Archive are three equal tabs under the title, so the head of the page is the same on all three |
| The catalog | The presets come first; **New preset** opens on a tap |
| Typing | Fields are 16 px, so Safari does not zoom the page when one is focused. Controls are at least 36 px tall, most 44 |

Add it to the home screen (Share, **Add to Home Screen**) and it opens
without the browser's bars. It is still a web page: the phone must be on the
tailnet.

**Presets.** A preset is a named prompt with all of one mode's settings:
prompt, negative prompt, size, steps, guidance, sampler, scheduler, model,
and Turbo or length and shift. Each is one small file,
`data/presets/<id>.json`. A job made while a preset is chosen in the form
records that preset's id in its `job.json` (`preset`), which is how the
catalog knows what each preset has made. Jobs from before 2026-11-28 carry
none.

A job is filed under the chosen preset only while the form still carries the
preset's own prompt and negative prompt (spaces at the ends aside). Type a
different prompt over a chosen preset and the job belongs to no preset; the
form says so as soon as the two part. Size, steps, seed and the other
settings may differ: it is still the preset's prompt. The rig makes this
check, so it holds for any client of the API.

**Moving a result.** Every card that is not rendering has a list at the
right of its buttons: **Move to…** on a result that has a preset, **Add to
preset…** on one that has none. It names the presets of the result's own
kind, and **No preset** takes the result out of the one it is in. A moved
result lands under the latest version of the preset it moves to. Nothing
else about the job changes.

The form and the catalog are three of the page's ten addresses (the rest:
`#/enhance`, `#/content`, `#/favorites`, `#/archive`, `#/item/<id>`, `#/metrics` and
`#/settings`, each described in its own section):

| View | Address | What is there |
|---|---|---|
| Create | `#/` | The form and the feeds. **Video** or **Image** is the switch across the top of the form; the heading and the **Generate clip** / **Generate picture** button say which |
| Catalog | `#/catalog` | Every preset as a card: its newest result, name, prompt, negative prompt, settings and how many jobs it has made. Tabs for video and image presets, and a search over names and prompts. **Use** fills the Create form; a click anywhere else opens the preset |
| One preset | `#/catalog/<id>` | Name, prompt, negative prompt, description, steps and seed, editable in place. **Save changes** is the panel's main button and stays at its foot: the fields scroll inside the panel, so it is in reach however long the list of results beside it is (on a phone it rides above the tab bar). The foot says when there are unsaved changes, and Cmd+S or Ctrl+S saves. **Use this preset**, **Delete**, and beside them everything made with the preset, paged and searchable |

**New preset**, the panel on the left of the catalog, makes one without
touching the Create form. **Video** or **Image** is the switch at its top,
repeated as a coloured tag in its heading and in the button (green for a
clip, violet for a picture, the same tags the cards carry). Then, in order:

| Field | |
|---|---|
| Name | optional; the start of the prompt when empty |
| Description | optional; a note on what the preset is for. Shown on its card and searched |
| Prompt | the one field it needs |
| Negative prompt | optional |
| Length | a video preset only: 3, 5, 8, 10 or 15 s. **15 s** unless you choose |
| Steps | optional; when empty, the Settings value for its kind (50 for an image, 40 for a video) |
| Seed | optional; random for every job when empty |

Size and the other settings start at the mode's standard ones. The panel
empties after **Add** for the next one. A preset's own page edits the same
fields in the same order, the length included; a new length is a new
version like any other change. Presets saved before the length could be
chosen keep the length they had.

**Versions.** A preset is always its latest version: the catalog, the
preset list on the Create form and **Use** never offer anything else. Every
change that alters its name, description or settings (from the preset's page
or with **Update** on the Create form) makes a new version and keeps the one
it replaced in the preset's file (`version`, and `history`, oldest first, the
last 200). Saving without changing anything makes no version. A job records
the version that made it (`preset_version` in `job.json`).

The earlier versions are reachable in one place only, the **Version** list at
the top of a preset's own page:

- Each entry shows the version number, when it was saved and how many jobs it
  made. The latest is chosen when the page opens, and the results beside it
  are everything the preset has made, each card tagged `v1`, `v2`, …
- Choosing an earlier version shows its name, description, prompts, steps and
  seed, read-only, and narrows the results to what that version made.
- **Make this the latest version** copies it forward as a new version.
  Nothing is overwritten: version 2 brought back in a preset at version 3
  becomes version 4, and 2 and 3 stay in the list.

Presets saved before versions existed count as version 1, and jobs made
before then carry no version: they show under the preset, but not under any
one version.

On the Create form:

| Control | What it does |
|---|---|
| Preset list | Shows the presets of the mode you are in. Picking one fills the form. A picture already dropped in stays, and keeps the size it set |
| Name box, **Save as new** | Saves what is in the form under that name |
| **Update** | Overwrites the chosen preset with what is in the form, and renames it to what is in the name box. This is how a preset's size, steps and other settings are changed |
| **Delete** | Removes the chosen preset (asks twice). Jobs made with it are untouched |
| **Save preset** on a job card | Saves that job's prompt and settings, named after the start of its prompt, and selects it for renaming |

A job card made with a preset carries the preset's name; it links to the
preset's page.

A preset's seed is saved as given: empty in the form means a new random seed
for every job, and a preset saved from a job card or pasted into the catalog
always gets a random one. So the loop is: pick a preset, drop in a picture,
**Generate**. The form is not cleared after a job, so the next picture is a
drop and a click.

## Sequences: clips chained past 15 seconds

Sulphur-3 renders 15 seconds at most, and its node takes one first frame and
one last frame, nothing more. A **sequence** gets past that: it is a list of
2 to 8 parts, each an ordinary clip of up to 15 seconds, where every part
after the first starts on the last frame of the part before it. When the last
part is done the parts are joined into one clip. Code: `agents/video/chain.py`.

**On the page.** Create has a Sequence tab. Each part is a video preset you
pick or words you type, plus its length; parts can be added, removed and
reordered. Size and steps are the sequence's, the same for every part (a part
with another size could not start on the frame it is handed). An optional
first frame starts part 1. The line above the button gives the joined length
and, when the rig has made clips of those lengths before, how long it will
take, from the rig's own history (`api/stats`).

The sequence is one card in Content. Its own page lists the parts, each
playable on its own, with **Redo from here**: that part and every part after
it are rendered again (new seeds, and new words for that part if you change
them), the parts before it are kept, and the result is joined anew. A part
that fails or is stopped ends the sequence there and holds the rest; **Resume**
on the card carries on from that part with the seeds unchanged. Stop on the
card stops the part that is rendering and holds the ones still waiting.

**How the seams are kept quiet.**

- The hand-off frame is the decoder's own last frame, written as a PNG by the
  same graph that writes the clip (`tail.png` in the part's folder). It has
  not been through video compression, so the damage of one seam is not handed
  to the next. The graph picks it by its concrete index (frames - 1; ComfyUI's
  `ImageFromBatch` takes no -1). If the engine hands none over, the frame is
  cut from the mp4 with ffmpeg instead, and that is not silent: the service
  logs it and the part carries a `tail_note`, shown under the part on the
  sequence's page.
- Part k+1 opens on the frame part k closed on, so the join drops the first
  frame of every part after the first: a sequence of parts with f1, f2, ...
  frames has their sum less one per seam.
- Each part has its own sound track. The join cuts or pads each to exactly
  its picture's length (sound that outlasts the picture would otherwise hold
  the last frame at the seam), then fades it out and the next one in over
  0.04 s. Nothing is overlapped, so picture and sound stay the same length.
- The join is one ffmpeg run (libx264, CRF 16, AAC 192k). It needs `ffmpeg`
  and `ffprobe` on the rig (`BEAST_VIDEO_FFMPEG`, `BEAST_VIDEO_FFPROBE` name
  other paths). A join that fails leaves the parts in place; Resume tries the
  join again without rendering anything.

**What chaining cannot do.**

- Motion does not carry over. One frame holds the look of the scene, not its
  speed or direction, so a pan can change pace at a seam. End a part on a
  settled moment.
- The picture drifts. Each part re-reads a frame the model drew, so faces and
  colours wander a little more with every part.
- Sound restarts at every seam: music or speech will not continue across
  parts. Ambient sound survives the fade.
- The enhancer never sees the whole sequence, only one part at a time (below).
  Each part's enhancement is started on the enhanced last frame of the part
  before it, which holds the look across a seam; without that ("Carry detail
  across a sequence's seams" off) the two sides are sharpened separately and
  small things are redrawn differently.

**Enhancing a sequence.** Enhance on a sequence's card works part by part:
the enhancer was run at one clip's length (15 seconds), never at several, so
each part is enhanced on its own, exactly as a single clip is, and the
enhanced parts are joined the way the originals were. The result is an
enhanced version of the sequence, switched to under the clip like any other;
the original is not touched. Each part is enhanced with the words its own
preset says (see "A preset's enhancement prompt"). A part that already has an
enhanced version made the same way is not enhanced again: after one part's
enhancement fails, a new try makes only what is missing, and after a redo
from part 3 only parts 3 onward are enhanced anew (a redo drops the enhanced
sequence and the enhanced versions of the parts it renders again; it is
refused while an enhancement is on its way, and a redo that is refused for
any reason drops nothing). Removing an enhanced version takes its own
enhanced parts with it, unless another version still shows them. Dismissing
one that failed or was stopped keeps the parts that did finish, for the next
try; those an earlier try made another way are swept once a later version is
in. An enhanced part cannot be deleted on its own. It takes one enhancement per
part, one after the other, plus seconds for the join. In the record, the
enhanced sequence is a job with `enhances` (the sequence) and
`sequence.parts` (the enhanced parts, each a job whose `enhances` is a part
and whose `for_seq` is the enhanced sequence it was made for).

**Carried across the seams.** The enhancer invents detail: on the first real
run a boat's hull changed colour at the seam, because each part's detail was
invented afresh. So the parts are enhanced in order, and each one after the
first is given the enhanced last frame of the part before it as its first
frame (an ordinary first-frame guide, `LTXVAddGuide` at frame 0 and full
strength, ahead of the enhancer's own frame-by-frame guide). That frame is
saved by the engine straight from the decoder (`tail.png` in the enhanced
part's folder), as the hand-off frame of the original parts is. Measured on
the rig on 2026-11-29 (a 2 x 3 s sequence, both ways, same settings): apart,
boats, a buoy and the far shore were redrawn differently in the first frame
after the seam; carried, they were the same boats, and stayed so in the
frames after. A frame-to-frame PSNR does not show this, since the motion of
the clip itself dominates it; the frames do.

What it costs: an enhanced part now depends on the one before it. A part is
used again only when it was carried on from the same enhanced part, so after
a redo from part 2, parts 2 onward are enhanced anew, and when one part's
enhancement fails the parts after it wait (held) for the next try rather than
run ahead. The setting is "Carry detail across a sequence's seams" in
Settings and in "Enhance with other settings" (`enhance_anchor`, on by
default; `{"enhance_anchor": false}` on one request enhances the parts
apart). A clip or picture enhanced on its own is not affected.

**Following a finished video (Continue).** Every finished video has
**Continue**: a clip made on its own, a sequence, or a follow-up already. It
asks what happens next (a video preset, or words you type) and for how long,
renders one new part that starts on the video's last frame, and makes a **new
result**, above it in Content, that plays the video and the new part as one.
The video it follows is not touched and stays a result of its own. The new
result says "Follows an earlier video" and links to it, its prompt is the
earlier prompt and the new one, and its page lists both as parts: part 1 is
the video it follows (linked), part 2 the new part, which can be redone from
there with other words. Follow a follow-up and the chain grows by one each
time.

- Size, steps and model are the video's own, so the new part fits its last
  frame.
- A sequence or a follow-up hands over the last frame its last part saved
  (straight from the decoder). A clip made on its own saved none, so its last
  frame is cut from the mp4 with ffmpeg: that one seam starts from a frame
  that has been through video compression.
- The join is made from the clips themselves, however long the chain: a
  follow-up of a follow-up is one encode away from its parts, not three.
- Enhancing a follow-up enhances its clips one by one and uses again the
  clips that were enhanced for the earlier video as a sequence. A clip's own
  enhanced version (made from its own card) is never borrowed, shown on
  another card or deleted by anything done to a follow-up.
- Deleting a follow-up takes its new part and leaves the video it follows.
- While a follow-up is being made, nothing it is built on can be deleted or
  made again, however far back the chain goes: the request is refused.
- Once a follow-up is finished it stands on its own file. If the video it
  follows is later deleted or made again, the follow-up still plays whole,
  and from then on it counts as one clip: a follow-up of it is joined from
  its own file (one more encode) and starts on its own last frame, it can no
  longer be redone by resuming (only from part 2, on the earlier video's new
  last frame), and it can no longer be enhanced clip by clip.
- A typed follow-up gets the negative prompt Settings starts every clip with;
  one from a preset gets the preset's.
- An archived video is brought back before it is followed.

**The prompts of a sequence.** A sequence or a follow-up was asked for in
several prompts, and they are shown that way: one per clip, numbered in the
order the clips play, each with its length and the preset it came from, on
the card and (each with its own Copy, and a Copy all) on the result's page. A
negative prompt every clip shares is shown once. The prompts are written into
the sequence's record when it is made (`words`), so they outlast an earlier
video that is deleted or made again; a redo with other words changes that
clip's prompt and no other. Search still looks through all of them.

**In the Content grid**, cards that share a row share its height: where there
is more than one column, every picture and clip sits in the same 16:9 frame
(a picture of another shape is shown whole inside it, and opens at full size
on its own page) and each card's buttons sit at its foot.

In the record, a follow-up is a sequence of two parts whose first is the
video's id and whose `continues` names it; `continues_at` is when that video
was finished, which is how a follow-up knows the video has changed since.

**Time.** A sequence takes what its parts take, one after the other; the join
adds seconds. Render time grows faster than clip length on the 5090 (a 15 s
part at 40 steps took about 70 minutes, a 5 s part at 35 steps about 11), so
shorter parts are quicker per second of video and cost more seams.

**How it is stored.** The sequence is a job with `sequence.parts` (the parts'
ids, in order) and the joined `clip.mp4`. Each part is a job with `part_of`
and `part`; parts are left out of the feeds, the counts and the catalog's
results, and are deleted with their sequence. In the metrics a part counts as
a render and the sequence as a result. A part's `status` can also be `held`:
not run, because an earlier part did not finish.

**What ends a sequence.** A part that fails or is stopped; a Stop on the card;
and, checked on every turn of the queue, a sequence that nothing can carry on
(none of its parts rendering or free to run), which ends as failed when a
part failed and as stopped otherwise. A Stop or a redo that lands while the
parts are being joined wins over the join: the joined file is dropped. An
archived sequence must be brought back before it is run again. At start, a
part is deleted only when its sequence's folder is gone; a sequence record
that cannot be read costs nothing.

## Enhancing a result

A finished clip or picture can be enhanced: redrawn sharper and larger by a
second model, guided frame by frame by the original. The original is never
replaced. The enhanced version is a job of its own that points at it
(`enhances` in its `job.json`), in its own folder, so the two sit side by
side and either can be removed without the other.

| On a card | What it does |
|---|---|
| **Enhance** | Makes one the way Settings says. Queues the enhancement like any other job: one at a time on the card, after whatever is waiting. Shown when the result is finished and the enhancer's files are on the rig |
| The box under the top line | The enhancement on its way: waiting, or its phase and a bar, with **Stop** |
| **Original / Enhanced** under the picture | Appear when an enhanced version exists. Switches what the card shows; a clip keeps its place and goes on playing. Download, Share, Edit and Animate act on the version on show |
| The bin beside the switch, on Enhanced | Deletes the enhanced version on show only, after asking once more (**Remove for good?**) |
| **Enhance again** | Makes another with a new seed (and the settings as they are now). The card keeps two tabs however many there are: **Original**, and **Enhanced**, which stands for the newest version or the one you last picked. A try that failed or was stopped is cleared by the next |
| **N versions** beside the tabs | With more than one enhanced version: a menu of them, newest first, each saying what made it. A click shows that one; the bin on its row deletes it (asking once more) without leaving the menu |
| The arrow beside **Enhance** | Opens **Enhance with other settings**: the same controls as Settings, filled with your defaults, for this one enhancement only. A panel beside the button on a desk, a sheet from the bottom on a phone |
| **✦ Enhanced** on the top line | Says enhanced versions exist, and how many |

Deleting a result deletes its enhanced versions with it. An enhancement is
not a result of its own: it is not in the feeds, the counts or a preset's
results. Its bytes count toward its kind in the storage figures, and Metrics
has an **Enhanced** tile and a timing table for them.

**Tuning.** Settings has an **Enhancing** group, and the arrow beside
**Enhance** offers the same controls for one job. The defaults are the
workflow author's values. Each enhanced version records what made it, and
its tab and the line beside the tabs say what was changed.

| Control | Default | What it changes |
|---|---|---|
| Model | official LTX-2.5 | which LTX-2.5 base runs (see **Which base** below) |
| Enhancer strength | 1.00 (0.2 to 1.5) | the strength of the enhancer LoRA: lower is a gentler touch |
| Faithfulness | 1.00 (0.3 to 1.0) | how firmly each frame is held to the original (the guide's strength): lower leaves the model freer to reinvent |
| Steps | 8 (4 to 16) | the author's schedule read at that many points |
| Sampler | lively | `euler_ancestral` adds a little chance each step; steady is `euler`, which drifts less |
| Decoder | soft | the author's "conv" VAE; crisp is the standard LTX VAE, sharper, which the author calls over-sharpened |
| Clip size | 720 | the clip's shorter side: 544, 720 or 1080 |
| Picture size | 1920 | the picture's longer side: 1280, 1920 or 2560 |
| Give it the original's prompt | off | the enhancer needs no words; with them it has something to go by when it invents detail |

**A picture of your own** (`#/enhance`, the **Enhance** tab beside Video and
Image). Drop, choose or paste a picture, set any of the controls above, and
press **Enhance picture**. The page draws it as a PNG at the size it will be
enhanced at, upright, and sends that. The picture becomes a result like any
other, tagged **Uploaded** (`source: "upload"` in its record), with the
enhancement queued on it: the same card, the same versions, the same
archive. It has no prompt or settings of its own, so it has no Reuse or Save
preset, and it is counted as brought in, not as something the rig made.

**What runs.** [CQdesign's LTX 2.5 CQ Enhancer](https://huggingface.co/CQdesign/LTX-2.5-CQ-Video-and-Image-Enhancer-LoRAs):
two IC-LoRAs for LTX-2.5, one for video and one for pictures. LTX-2.5 is a
different model family from Sulphur-3 (MiniMax H3) and from Qwen-Image, so
the enhancer cannot be loaded into either; it runs afterwards, on the file a
job made.

**One family of models at a time.** The engine keeps a model it has used in
RAM so the next job with it starts at once. With four families on the drive
(Sulphur-3, Qwen-Image, and two LTX-2.5 bases, each with a text encoder of 12
to 16 GB) that came to more than the rig's 123 GB, and the machine froze the
first time all four had run (2026-11-28). The worker now asks the engine to
let go of everything (`POST /free`) whenever the next job needs a different
family from the last, and only once that job is sure to run. The price is a
load from the drive at each change: batch your work by kind and it is paid
once.

| Piece | File | Folder under the weights |
|---|---|---|
| Base model, "uncensored" | `ltx25_uncensored_v1.1-fp8_scaled.safetensors` (20 GB). A merged LTX-2.5 build with a distilled LoRA already in it | `ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8/split/diffusion_models` |
| Its text encoder | `gemma4_12b_ltx25_uncensored-int8.safetensors` (12 GB). The enhancer takes no prompt, but the model still needs its encoder | `ChrisColeTech-LTX-2.5-uncensored-v1.1-FP8/split/text_encoders` |
| Base model, "official" (the default) | `ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors` (21.5 GB), with `ltx-2.5-22b-distilled-lora-450-bf16.safetensors` (8.9 GB) at half strength: the base the enhancer was made on | `Lightricks-LTX-2.5/diffusion_models`, `…/loras` |
| Its text encoder | `gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors` (15.4 GB) | `Lightricks-LTX-2.5/text_encoders` |
| VAE | `ltx-2.5-video-vae-conv-bf16.safetensors`. The enhancer's author: use this one, the other over-sharpens | `Lightricks-LTX-2.5/vae` |
| Enhancer LoRAs | `ltx2.5-CQ-enhancer-lora-V2.safetensors` (clips), `ltx2.5-CQ-enhancer-lora-for-images-rank128.safetensors` (pictures) | `CQdesign-LTX-2.5-CQ-Video-and-Image-Enhancer-LoRAs` |

`Lightricks/LTX-2.5` is gated: its licence is accepted on huggingface.co with
the account whose token is on the rig, once. The other two repositories are
open. All three are fetched with `scripts/weights-download.sh`, and
`scripts/video.sh` lists the folders for the engine.

**Which base.** Settings, **Model** under Enhancing, chooses between
the two (`enhance_base`); a job records the one that made it and the card
names it. They differ in how much they redraw. Seen on the rig's own test
results (2026-11-28): the uncensored build sharpens everything, a
deliberately blurred background included, and shifts colours; the official
base stays closer to the original and keeps the blur. Both make faces and
fabric far crisper, and both can over-texture a rough low-resolution source
(rocks, stains). **Enhance again** after changing the setting gives the other
to compare. The official base is the default for that reason (it was the
uncensored build until 2026-11-29); it takes about three times as long on a
picture (33 s against 12 s). The variables rename a base's files, they do
not add a base: `BEAST_ENHANCE_MODEL`, `BEAST_ENHANCE_TEXT_ENCODER` and
`BEAST_ENHANCE_DISTILL_LORA` replace the uncensored base's (the last for a
base that is not distilled: Lightricks' own dev model wants
`ltx-2.5-22b-distilled-lora-450-bf16.safetensors` there, at half strength),
`BEAST_ENHANCE_OFFICIAL_MODEL`, `_TEXT_ENCODER` and `_DISTILL_LORA` the
official one's (a requantised build, say), and `BEAST_ENHANCE_VAE` the
decoder both use. A third base is a code change: a new entry in
`Settings.enhance_bases` and in the `enhance_base` setting's allowed values
(`agents/video_server.py`).

**The graph** (`agents/video/enhance.py`) is the author's ComfyUI workflow
rebuilt from ComfyUI's own nodes, so no custom node pack is installed:

- The original's frames are scaled up (a clip's shorter side to between 672
  and 768, a picture's longer side to about 1920: whichever size near the
  aim, in multiples of 32, keeps the original's shape best; never smaller
  than the original, and never more pixels than 1344 x 768 for a clip or
  1920 x 1920 for a picture unless the original is larger) and given to the model as an
  in-context guide: `LTXVAddGuide` with the LoRA's own parameters from
  `GetICLoRAParameters`. The workflow's custom `LTXAddVideoICLoRAGuide` calls
  the same code underneath.
- Eight steps on the workflow's own schedule, `euler_ancestral`, guidance 1,
  empty prompts.
- The workflow resamples every source to 30 frames a second and converts
  back afterwards. Here the frames go in as they are and the model is told
  30: one frame in, one out, so the enhanced clip lines up with the original
  frame for frame, at 24 frames a second. Its sound is the original's, decoded
  and encoded again as the new file is written, not generated anew.
- LTX wants 8n+1 frames and a Sulphur-3 clip has 17k+5: the last frame is
  held to fill the gap and the surplus is cut after decoding.

**Measured on the 5090** (2026-11-28, the uncensored base, the model already
loaded): a 1024 x 1024 picture to 1920 x 1920 in 28 s; a 3 s clip (73
frames) from 672 x 384 to 1344 x 768 in 39 s; a 15 s clip (362 frames) at the
same sizes in about 6 minutes. The card runs full during a long clip.

### A preset's enhancement prompt

A preset can say which words the enhancer is given for the results made with
it (**When enhancing**, on the preset's page and in the new-preset form):

- **What Settings says** (the default): the original prompt when "give the
  model the prompt" is on in Settings, no words when it is off.
- **The prompt above**: always the original prompt, whatever Settings says.
- **An enhancement prompt of its own**: the text you write for it, for
  example what to bring out ("sharp rigging, fine film grain").

The preset's current version decides, so an enhancement prompt written today
serves results made before it. The enhancement's record says where its words
came from (`guide_from`: `preset`, `original` or `none`). There is no
enhancement negative: the enhancer runs at guidance 1, where a negative
prompt is never read, and raising guidance would double the time and leave
the author's recipe.

## Image mode

The **Image** tab of the same page. The model is Qwen-Image 2.1 as ChatR Labs'
Uncensored Omni build: text-to-image, and editing or restaging from one or two
reference pictures.

| Piece | File | Where |
|---|---|---|
| Model | `qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors` (14 GB, the largest build and the default). The picker also lists the FP8, INT8 ConvRot and NVFP4 `-comfy` builds | `chatrlabs-Qwen-Image-2.1-Uncensored-Omni-Quantized/` |
| Text encoder | `qwen3vl_8b_bf16.safetensors` (17.5 GB, the largest; the INT8 and W4A8 ones are beside it) | `Comfy-Org-Qwen-Image-2.1/text_encoders/` |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` | `Comfy-Org-Qwen-Image-2.1/vae/` |
| Turbo LoRA | `chatrlabs-omni-turbo-8step-fp32.safetensors` | `chatrlabs-Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1/` |

The model repository's GGUF builds need a third-party ComfyUI extension and
its torchao and bitsandbytes builds are for Diffusers; neither is offered.
`BEAST_IMAGE_MODEL`, `BEAST_IMAGE_TEXT_ENCODER`, `BEAST_IMAGE_VAE` and
`BEAST_IMAGE_TURBO_LORA` choose other files.

The files not already on the drive:

```bash
scripts/weights-download.sh --include 'text_encoders/qwen3vl_8b_*' --include 'vae/*' \
  https://huggingface.co/Comfy-Org/Qwen-Image-2.1 "$BEAST_VIDEO_WEIGHTS/Comfy-Org-Qwen-Image-2.1"
scripts/weights-download.sh --include 'chatrlabs-omni-turbo-8step-fp32.safetensors' \
  https://huggingface.co/chatrlabs/Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1 \
  "$BEAST_VIDEO_WEIGHTS/chatrlabs-Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1"
```

`scripts/video.sh up` rewrites the engine's model folder list each time, so a
restart of the engine (`down`, `up`) is what makes new folders visible.

| Field | Default | Notes |
|---|---|---|
| Reference picture | none | Optional. With one, the prompt says what to change or how to restage it. Choosing one fills Custom width and height: the picture's own size when the model takes it, about 1024 × 1024 worth for a small one, 1728 × 1728 worth at most |
| Second reference | none | Optional second picture for the prompt to draw on |
| Prompt | empty | Required |
| Size | 1024 × 1024 | Multiples of 32, up to 2048 a side and 1728 × 1728 in area |
| Steps | 50 | The page's own starting value, from Settings; the model's is 35, which the API uses when `steps` is left out. 8 with Turbo |
| Turbo | off | Adds the 8-step LoRA and sets guidance to 1 |
| Advanced | guidance 5, euler, simple | The model's example workflows. An empty negative prompt is sent as a single space, which keeps guidance on |

To iterate, each finished picture has **Edit** (it becomes the reference
of a new image job, with the same model and Turbo choice, and the prompt box
waits for what to change) and **Animate** (it becomes the first frame of
a clip). **Reuse** brings back a job's prompt, seed, size and the
pictures it started from.

One mode at a time: the card holds one model, and the queue runs one job at a
time, so a picture queued behind a clip waits for it. The engine swaps models
by itself; the first job after a change of mode pays for the load.

Measured on the rig (RTX 5090, BF16 model, BF16 text encoder):

| Picture | Steps | Time |
|---|---|---|
| 1024 × 1024, Turbo | 8 | 4 s, 16 s for the first after `up` |
| 1024 × 1024, Turbo, from a reference | 8 | 7 s |
| 1024 × 1024 | 35 | 27 s |
| 1088 × 1440 | 35 | 40 s |
| 1536 × 1536 | 35 | 62 s |
| 1952 × 1472 | 35 | 80 s, 12 s with Turbo |
| a 3 s clip (8 steps) straight after a picture | | 37 s against 30 s: the model swap |

Through the API, an image job is `params` with `"kind": "image"` (and
`"turbo": true` if wanted); `first` and `last` carry the reference pictures.
The result is `files/<id>/image.png`.

## API

All paths are relative to the service root. A Host the service does not
know gets 400 (`BEAST_VIDEO_ALLOWED_HOSTS` adds one). A POST, PUT or DELETE
that a browser marks as coming from another site (`Sec-Fetch-Site`, or an
`Origin` that is not the service's own) gets 403; a client that sends
neither header, such as `curl`, is not refused. An upload to `api/jobs`,
`api/sequences` or `api/enhance` needs a `Content-Length` (411 without one)
of at most two pictures' worth, 81 MB (413 above it).

| Call | What |
|---|---|
| `GET /` | the page |
| `GET healthz` | `{ok, engine, running, worker}`: `ok` and `worker` say the worker thread is alive, `engine` that ComfyUI answers, `running` the id of the job being rendered or null |
| `GET api/config` | engine state, the card, models, size presets, defaults, limits (sizes, seconds, the frame grid `frame_step` / `frame_base`, `min_parts` / `max_parts` of a sequence, `max_seed`); the same for image mode under `image`; the enhancer's choices under `enhance_options` (`video_sides`, `image_sides`, `samplers`, `min_steps`, `max_steps`). The page draws its limits and choices from here and keeps its own copies only as the fallback before the first answer (`tests/test_video.py` checks the copies against the Python) |
| `POST api/jobs` | multipart: `params` (a JSON object, the fields above) and optional `first`, `last` picture files. 201 with the job |
| `POST api/sequences` | multipart: `params` with the settings every part shares (`width`, `height`, `steps`, `model`, ...) and `parts`, 2 to 8 objects each with `prompt`, `negative`, `seconds`, `seed` and optionally the `preset` it was filled from; optional `first` (the picture part 1 starts on) and `last` (the one the last part ends on). 201 with the sequence, carrying `sequence` (the number of parts) and `parts` |
| `POST api/jobs/<id>/continue` | JSON `{"prompt": "..."}` and optionally `negative`, `seconds`, `seed`, `preset`. Queue a follow-up to a finished video (a clip, a sequence or a follow-up): one new part from its last frame, and a new result that plays both as one. 201 with the new result, a sequence of two parts whose `continues` is `<id>`. 400 for a picture, a part or an enhanced version, 409 while the video is not finished |
| `POST api/jobs/<id>/redo` | a sequence only. `{"from": 3}` renders part 3 and every part after it again with new seeds (`"reseed": false` keeps them; `prompt` and `negative` replace that part's words) and joins again. With no body it resumes: from the first part that did not finish, seeds unchanged, or only the join when every part did. 409 while the sequence is running |
| `GET api/jobs`, `GET api/jobs/<id>` | jobs, newest first, each with `enhanced`: its enhanced versions, newest first (they are not listed as jobs of their own). `?kind=video` or `image` picks a feed, `?preset=<id>` keeps the jobs made with one preset (`&version=<n>` one version of it), `?q=` searches prompt and negative prompt, `?limit=` (200 at most; absent means all) and `?offset=` page it; the answer carries `total`, `counts` per kind, `waiting`, `active` and `eta_seconds` (when the queue should be empty). A waiting or running job carries `eta_seconds` and `eta_wait` ("How long is left"). Each job's `status` is `queued`, `running`, `done`, `failed` or `cancelled`, with `phase` and `progress` while running |
| `PUT api/jobs/<id>/archive` | JSON `{"archived": true}` puts a finished job away, `false` brings it back. `GET api/jobs?archived=1` lists the archive; without it archived jobs are left out, and the answer's `archived` says how many there are |
| `PUT api/jobs/<id>/favorite` | JSON `{"favorite": true}` stars a finished result, `false` takes the star off. `GET api/jobs?favorites=1` lists the starred results on show, the latest starred first; every list's `favorites` says how many there are. 400 for an enhanced version or a part of a sequence, 409 for one that is not finished |
| `POST api/jobs/<id>/cancel` | stop a running clip or drop a waiting one |
| `PUT api/jobs/<id>/preset` | JSON `{"preset": "<id>"}` files the job under that preset (same kind only, at its latest version); `""` or `null` under none. The job comes back |
| `POST api/enhance` | multipart: `picture` (a PNG, at most 2560 on a side) and optional `options` (a JSON object of `enhance_*` settings). 201 with the new result, its enhancement queued |
| `POST api/jobs/<id>/enhance` | optional JSON body of `enhance_*` settings for this one. Queue an enhanced version of a finished job. A sequence is enhanced part by part and joined (the new job carries `sequence`); a part on its own is refused. 201 with the new job, whose `enhances` is `<id>`. 409 while one is already on its way or the job is not finished, 503 when the enhancer's files are missing |
| `DELETE api/jobs/<id>` | delete a job and its files, and its enhanced versions (409 while it or one of them renders) |
| `GET api/settings` | `{settings, defaults}`: the page's settings and their defaults |
| `PUT api/settings` | JSON with any of the settings; the rest keep their value. 400 names the setting that is wrong |
| `GET api/rig` | the card and the machine now: `gpu` (`name`, `temperature` °C, `load` %, `vram_used` and `vram_total` in bytes, `power` and `power_limit` in W, `fan` %, `clock` MHz, `driver`; a value the card does not report is null, and `gpu` itself is null without `nvidia-smi`), `system` (`ram_total`, `ram_free`, `load`, `cpus`) and `time` |
| `GET api/stats` | the metrics: `storage` (bytes in all, per kind, and the drive), `counts` per kind and status, `success`, `render_seconds`, `footage_seconds`, `wait`, `last_24h`, `images` (grouped by steps and Turbo) and `videos` (by frames and steps) with `n`, `mean`, `variance`, `sd`, `min`, `median`, `max`, `per_step`; `switch`, `models`, `presets`, `days` |
| `GET api/presets` | the catalog, by name; each preset carries `made` (how many finished results) and `newest` (its latest finished job) |
| `POST api/presets` | JSON `{name, kind, params}`, an optional `description` and an optional `enhance` (`{"use": "settings" \| "original" \| "own", "prompt": "..."}`: the words the enhancer gets for this preset's results); the settings are checked like a job's, and any left out take the mode's defaults (a video preset without `seconds` gets 15), so a prompt alone is enough. 201 with the preset |
| `GET api/presets/<id>` | one preset with `history` (its earlier versions, oldest first) and `made_by_version` |
| `PUT api/presets/<id>` | JSON with any of `name`, `description`, `params`, `enhance`. A real change makes a new `version` and moves the old one into `history`. `params` for a video preset that leave `seconds` out keep the length it had |
| `DELETE api/presets/<id>` | remove it |
| `GET files/<id>/clip.mp4` | the clip; byte ranges work; `?download=1` sends it as an attachment. A picture is `files/<id>/image.png`. A job's `video` and `image` carry `?v=<when it finished>`, so a redone sequence is fetched anew rather than from the browser's cache (`&download=1` on those) |

```bash
curl -X POST http://beast.<tailnet>.ts.net:3010/api/jobs \
  -F 'params={"prompt":"the fox turns and trots off, dry leaves underfoot","seconds":5}' \
  -F first=@fox.png
```

## Not done

- Saved sequences in the catalog, and colour matching at the seams.
- The reference-to-video variant (`s3_ref2va`) and Sulphur's optional
  corrector, which needs third-party ComfyUI code that has not been reviewed.
- Accounts, per-device keys, beast-slot and dashboard rows, a health-check
  row, and holding the GPU lease (`scripts/gpu-lease.sh`) while the engine
  is up: `up` checks it (and the eval-arm lock) but does not take it. (`start.sh` keeps the page
  up since 2026-12-04; it does not start the engine.)
- The engine's Python packages are not hash-pinned (`pip install` from the
  PyTorch index and ComfyUI's `requirements.txt` at the pinned commit).
- Tests cover the workflow builder and the service against a stand-in engine
  (`tests/test_video.py`). The real engine was exercised by hand.
