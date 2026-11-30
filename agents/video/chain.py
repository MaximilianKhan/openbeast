"""beast-diffusion: a sequence, clips chained past the model's 15 seconds.

Sulphur-3 renders at most 15 seconds, and its node takes one first frame and
one last frame, nothing more. A sequence is therefore a list of parts: each
part is an ordinary clip job that starts on the last frame of the part before
it, and when the last part is done the parts are joined into one clip.

Three things keep the seams quiet:

- The hand-off frame is the decoder's own last frame, saved as a PNG by the
  same graph that writes the clip (workflow.build, `tail_prefix`). Taking it
  out of the mp4 would add compression damage at every seam, and each part
  would start from a worse picture than the last.
- Part k+1 opens on the frame part k closed on, so the join drops the first
  frame of every part after the first: the seam frame is shown once.
- Each part has a sound track of its own. The join cuts or pads each to its
  picture's exact length, then fades it out and the next one in over a few
  hundredths of a second, so a cut in the sound does not click. Nothing is
  overlapped: picture and sound stay the same length.

What a single frame cannot carry is motion: the next part knows what the
scene looks like, not how fast it was moving. docs/BEAST_DIFFUSION.md says more.

The functions that plan are pure; `probe`, `join` and `last_frame` run ffmpeg.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import workflow as wf

MIN_PARTS, MAX_PARTS = 2, 8          # 8 x 15 s = two minutes, about nine hours on a 5090
FADE = 0.04                          # seconds of sound faded out, then in, at a seam
JOIN_TIMEOUT = 1800


class ChainError(RuntimeError):
    """The parts could not be joined; the message is for the user."""


def joined_frames(frames: list[int]) -> int:
    """Frames in the joined clip: every part's, less the repeated seam frames."""
    return sum(frames) - max(0, len(frames) - 1)


def clean_sequence(raw: dict, models: list[str] | None = None,
                   default_model: str = "") -> list[dict]:
    """The parts of a sequence as validated job parameters, in order.

    `raw` holds the settings every part shares (size, steps, model and so on)
    and `parts`, a list of objects with each part's own `prompt`, `negative`,
    `seconds` and `seed`. Size and model are the sequence's alone: a part
    cannot change them, or its first frame would not fit. Raises
    workflow.ParamError naming the part."""
    parts = raw.get("parts")
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        raise wf.ParamError("parts must be a list of objects")
    if not MIN_PARTS <= len(parts) <= MAX_PARTS:
        raise wf.ParamError(f"a sequence has from {MIN_PARTS} to {MAX_PARTS} parts")
    shared = {k: v for k, v in raw.items() if k in wf.DEFAULTS
              and k not in ("prompt", "negative", "seconds", "seed")}
    out = []
    for i, part in enumerate(parts, 1):
        own = {k: part[k] for k in ("prompt", "negative", "seconds", "seed") if k in part}
        if own.get("seconds") in (None, ""):
            own["seconds"] = raw.get("seconds", wf.MAX_SECONDS)
        try:
            out.append(wf.clean_params(dict(shared, **own), models=models,
                                       default_model=default_model))
        except wf.ParamError as e:
            raise wf.ParamError(f"part {i}: {e}") from None
    return out


def summary(parts: list[dict]) -> dict:
    """The sequence's own parameters, for its card: the shared settings, every
    part's words (so a search finds it) and the joined length."""
    first = parts[0]
    frames = joined_frames([p["frames"] for p in parts])
    out = {k: first[k] for k in ("width", "height", "steps", "cfg", "shift_video",
                                 "shift_audio", "sampler", "scheduler", "model", "seed")}
    out["prompt"] = "\n\n".join(p["prompt"] for p in parts if p["prompt"])
    out["negative"] = "\n\n".join(dict.fromkeys(p["negative"] for p in parts if p["negative"]))
    out["frames"] = frames
    out["seconds"] = round(frames / wf.FPS, 2)
    out["parts"] = len(parts)
    return out


def join_command(clips: list[str], sound: list[float | None], dest: str,
                 ffmpeg: str = "ffmpeg", picture: list[float] | None = None) -> list[str]:
    """The ffmpeg call that joins `clips` into `dest`.

    `sound[i]` is the length in seconds of clip i's sound track, or None when
    it has none; `picture[i]` the length of its picture (the sound's, when
    not given). With any clip silent the result is silent: a track that comes
    and goes is worse than none.

    Each part's sound is cut or padded to exactly its picture's length. The
    concat filter makes a segment as long as its longest stream, so sound
    that outlasts the picture by a few hundredths would hold the last frame
    at every seam and push the next part's picture late."""
    if len(clips) < 2 or len(clips) != len(sound):
        raise ChainError("there is nothing to join")
    picture = list(picture) if picture is not None else [s or 0.0 for s in sound]
    if len(picture) != len(clips):
        raise ChainError("there is nothing to join")
    with_sound = all(s is not None and s > 4 * FADE for s in sound) and all(
        p > 4 * FADE + 1.0 / wf.FPS for p in picture)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for c in clips:
        cmd += ["-i", c]
    steps, pads = [], ""
    seam = 1.0 / wf.FPS
    for i in range(len(clips)):
        if i == 0:
            steps.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
        else:                                       # the frame the part before ended on
            steps.append(f"[{i}:v]trim=start_frame=1,setpts=PTS-STARTPTS[v{i}]")
        pads += f"[v{i}]"
        if with_sound:
            length = picture[i] - (seam if i else 0.0)
            chain = (f"[{i}:a]atrim=start={seam:.6f},asetpts=PTS-STARTPTS" if i
                     else f"[{i}:a]asetpts=PTS-STARTPTS")
            chain += f",apad=whole_dur={length:.6f},atrim=end={length:.6f}"
            if i:
                chain += f",afade=t=in:st=0:d={FADE}"
            if i < len(clips) - 1:
                chain += f",afade=t=out:st={max(0.0, length - FADE):.4f}:d={FADE}"
            steps.append(chain + f"[a{i}]")
            pads += f"[a{i}]"
    steps.append(f"{pads}concat=n={len(clips)}:v=1:a={1 if with_sound else 0}"
                 + ("[v][a]" if with_sound else "[v]"))
    cmd += ["-filter_complex", ";".join(steps), "-map", "[v]"]
    if with_sound:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    # One more encode than the parts had: kept near-lossless so it does not show.
    cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-f", "mp4", dest]
    return cmd


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise ChainError(f"{cmd[0]} is not installed on the rig, and joining clips needs it") from None
    except subprocess.TimeoutExpired:
        raise ChainError(f"{Path(cmd[0]).name} did not finish in {int(timeout)} seconds") from None


def probe(clip: Path, ffprobe: str = "ffprobe") -> dict:
    """What a clip holds: {"video": seconds, "audio": seconds or None,
    "width", "height"}."""
    r = _run([ffprobe, "-v", "error", "-show_entries",
              "stream=codec_type,duration,width,height:format=duration",
              "-of", "json", str(clip)], 60)
    try:
        data = json.loads(r.stdout or "{}")
    except ValueError:
        data = {}
    out = {"video": None, "audio": None, "width": None, "height": None}
    whole = (data.get("format") or {}).get("duration")
    for s in data.get("streams") or []:
        kind = s.get("codec_type")
        if kind not in ("video", "audio") or out[kind] is not None:
            continue
        try:
            out[kind] = float(s.get("duration") or whole)
        except (TypeError, ValueError):
            continue
        if kind == "video":
            out["width"], out["height"] = s.get("width"), s.get("height")
    if r.returncode != 0 or out["video"] is None:
        raise ChainError(f"a part's clip cannot be read ({(r.stderr or '').strip()[:200] or 'no video in it'})")
    return out


def join(clips: list[Path], dest: Path, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> None:
    """Join the parts' clips into `dest`. Written beside it first, so a join
    that fails leaves no half clip."""
    seen = [probe(c, ffprobe) for c in clips]
    if len({(s["width"], s["height"]) for s in seen}) != 1:
        raise ChainError("the parts are not all the same size, so they cannot be joined")
    tmp = dest.with_name(dest.name + ".joining")
    try:
        r = _run(join_command([str(c) for c in clips], [s["audio"] for s in seen], str(tmp), ffmpeg,
                              picture=[s["video"] for s in seen]), JOIN_TIMEOUT)
    except ChainError:
        tmp.unlink(missing_ok=True)                 # a timeout leaves half a clip
        raise
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise ChainError("ffmpeg could not join the parts: "
                         + ((r.stderr or "").strip().splitlines() or ["no reason given"])[-1][:300])
    tmp.replace(dest)


def last_frame(clip: Path, dest: Path, ffmpeg: str = "ffmpeg") -> None:
    """A clip's last frame as a PNG: the fallback when the engine did not hand
    one over. It has been through the clip's compression."""
    tmp = dest.with_name(dest.name + ".tmp.png")
    r = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-sseof", "-1",
              "-i", str(clip), "-update", "1", str(tmp)], 120)
    # -update 1 rewrites the one file with every frame of the last second: what is left is the last.
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise ChainError("the last frame of a part could not be read, so the next part has nothing to start from")
    tmp.replace(dest)
