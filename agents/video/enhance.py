"""beast-diffusion: an enhancement pass over a finished clip or picture.

The enhancer is CQdesign's "LTX 2.5 CQ Enhancer": a pair of IC-LoRAs for
LTX-2.5 (one for video, one for pictures) that redraw a low-detail source at
a higher size, guided frame by frame by the source itself. It is a different
model family from Sulphur-3 and from Qwen-Image, so it does not change how a
job is made: it runs afterwards, on the file a job produced, as a job of its
own that points at the original (`enhances`).

The graph is the author's ComfyUI workflow ("LTX2.5 - CQ Enhancer lora for
videos V2", and "... for images") rebuilt from ComfyUI's own nodes:

- Their LTXAddVideoICLoRAGuide (ComfyUI-LTXVideo) is LTXVAddGuide here, with
  the LoRA's own parameters from GetICLoRAParameters. The custom node calls
  the same LTXVAddGuide.append_keyframe underneath.
- Their LTXVImgToVideoConditionOnly runs with bypass on: a no-op, left out.
- Their VHS loader resamples every source to 30 frames a second, and a later
  step converts back. Here the frames go in as they are and the model is told
  30: one frame in, one frame out, so the result lines up with the original
  frame for frame and keeps its sound track untouched.
- LTX wants 8n+1 frames; a Sulphur-3 clip has 17k+5. The last frame is held
  to fill the gap and the surplus is cut off after decoding.

Pure functions, no I/O.
"""

from __future__ import annotations

SIZE_STEP = 32
VIDEO_SHORT_SIDE = 720           # the workflow's "scale shorter dimension"
IMAGE_LONG_SIDE = 1920           # and its "scale longer dimension" for a picture
#: the most pixels a frame is enhanced at. Both were run on the 5090: a clip of
#: 362 frames at 1344 x 768, a picture at 1920 x 1920. A long thin clip would
#: otherwise be scaled far past what the card holds.
VIDEO_MAX_PIXELS = 1344 * 768
IMAGE_MAX_PIXELS = 1920 * 1920
MODEL_FPS = 30.0                 # what the video LoRA was trained at
#: the workflow's schedule: eight steps, the distilled LoRA at half strength
SIGMAS = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"
STEPS = 8
SAMPLER = "euler_ancestral"
DISTILL_STRENGTH = 0.5
LORA_STRENGTH = 1.0


def _round(v: float) -> int:
    return max(SIZE_STEP, int(round(v / SIZE_STEP)) * SIZE_STEP)


def _up(v: float) -> int:
    """`v` rounded up to a multiple of SIZE_STEP."""
    return max(SIZE_STEP, -(-int(v) // SIZE_STEP) * SIZE_STEP)


#: the sizes the settings offer: a clip's shorter side, a picture's longer side
VIDEO_SIDES = (544, 720, 1080)
IMAGE_SIDES = (1280, 1920, 2560)
SAMPLERS = ("euler_ancestral", "euler")
MIN_STEPS, MAX_STEPS = 4, 16


def sigmas_for(steps: int) -> str:
    """The workflow's schedule, stretched or squeezed to `steps` steps: the
    same curve read at evenly spaced points. Eight steps is the curve itself."""
    base = [float(x) for x in SIGMAS.split(",")]
    if steps == len(base) - 1:
        return SIGMAS
    out = []
    for i in range(steps + 1):
        at = i * (len(base) - 1) / steps
        lo = min(int(at), len(base) - 2)
        out.append(base[lo] + (base[lo + 1] - base[lo]) * (at - lo))
    out[0], out[-1] = base[0], base[-1]
    return ", ".join(f"{x:.6g}" for x in out)


def target_size(kind: str, width: int, height: int, side: int | None = None) -> tuple[int, int]:
    """The size to enhance at: the source's shape with its shorter side near
    `side` (a clip, 720 unless told) or its longer side near it (a picture,
    1920), both sides multiples of 32, never smaller than the source. Of the
    sizes within two steps of the aim, the one closest to the source's shape
    wins. The pixel ceiling moves with the side asked for."""
    if width <= 0 or height <= 0:
        raise ValueError("the original has no size")
    shape = width / height
    landscape = width >= height
    if kind == "image":
        anchor_is_width = landscape              # the longer side
        want = side or IMAGE_LONG_SIDE
        aim = max(want, max(width, height))
        ceiling = IMAGE_MAX_PIXELS * (want / IMAGE_LONG_SIDE) ** 2
    else:
        anchor_is_width = not landscape          # the shorter side
        want = side or VIDEO_SHORT_SIDE
        aim = max(want, min(width, height))
        ceiling = VIDEO_MAX_PIXELS * (want / VIDEO_SHORT_SIDE) ** 2
    best = None
    for k in range(-2, 3):
        a = _round(aim) + k * SIZE_STEP
        if a < SIZE_STEP or a < (width if anchor_is_width else height):
            continue
        w, h = (a, _round(a / shape)) if anchor_is_width else (_round(a * shape), a)
        # The other side rounded to the nearest step can land below the
        # source (263 x 1920 -> 256): round it up instead.
        w, h = (w if w >= width else _up(width)), (h if h >= height else _up(height))
        off = abs(w / h - shape) / shape
        rank = (round(off, 4), abs(a - aim))
        if best is None or rank < best[0]:
            best = (rank, w, h)
    w, h = (best[1], best[2]) if best else (_up(width), _up(height))
    # Not past what the card holds, and never below the original either.
    cap = max(ceiling, width * height)
    while w * h > cap and min(w, h) > SIZE_STEP:
        if anchor_is_width:
            w -= SIZE_STEP
            h = _round(w / shape)
        else:
            h -= SIZE_STEP
            w = _round(h * shape)
        if w < width or h < height:              # the original itself is the floor
            return _up(max(w, width)), _up(max(h, height))
    return w, h


def model_frames(frames: int) -> int:
    """The smallest 8n+1 that holds `frames`."""
    return max(1, -(-(frames - 1) // 8) * 8 + 1)


def build(kind: str, source: str, params: dict, *, model: str, text_encoder: str, vae: str,
          lora: str, distill_lora: str = "", fps: float = 24.0,
          prefix: str = "beast-video/enhanced", anchor: str | None = None,
          tail_prefix: str | None = None) -> dict:
    """The ComfyUI prompt that enhances one file.

    `source` is the original's file name in ComfyUI's input folder. `params`
    carries the target `width` and `height`, a concrete `seed`, and for a clip
    its `frames`. What may be tuned, each with the workflow's own value when
    `params` does not say: `strength` of the enhancer LoRA, `fidelity` (how
    firmly each frame is held to the original), `steps`, `sampler`, and
    `guide_prompt` (words for the model to go by). `distill_lora` is for a
    base model that is not distilled already; leave it empty for one that is.
    The result has one output node, "save"; with `tail_prefix` a second,
    "tail", writes the clip's last enhanced frame as a PNG.
    """
    image = kind == "image"
    width, height = params["width"], params["height"]
    frames = 1 if image else int(params["frames"])
    length = model_frames(frames)
    g: dict = {
        "unet": {"class_type": "UNETLoader",
                 "inputs": {"unet_name": model, "weight_dtype": "default"}},
        "lora": {"class_type": "LoraLoaderModelOnly",
                 "inputs": {"model": ["distill" if distill_lora else "unet", 0], "lora_name": lora,
                            "strength_model": float(params.get("strength", LORA_STRENGTH))}},
        "icp": {"class_type": "GetICLoRAParameters", "inputs": {"iclora_model": ["lora", 0]}},
        "clip": {"class_type": "CLIPLoader",
                 "inputs": {"clip_name": text_encoder, "type": "ltxv", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": vae}},
        # The negative side is always empty, as in the workflow; the positive
        # side is empty unless guide_prompt gives the model words to go by.
        "pos": {"class_type": "CLIPTextEncode",
                "inputs": {"clip": ["clip", 0], "text": str(params.get("guide_prompt") or "")}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": ""}},
        "cond": {"class_type": "LTXVConditioning",
                 "inputs": {"positive": ["pos", 0], "negative": ["neg", 0],
                            "frame_rate": MODEL_FPS}},
        "fit": {"class_type": "ImageScale",
                "inputs": {"image": ["pixels", 0], "upscale_method": "lanczos",
                           "width": width, "height": height, "crop": "disabled"}},
        "latent": {"class_type": "EmptyLTXVLatentVideo",
                   "inputs": {"width": width, "height": height, "length": length,
                              "batch_size": 1}},
        "guide": {"class_type": "LTXVAddGuide",
                  "inputs": {"positive": ["cond", 0], "negative": ["cond", 1], "vae": ["vae", 0],
                             "latent": ["latent", 0], "image": ["fit", 0], "frame_idx": 0,
                             "strength": float(params.get("fidelity", 1.0)),
                             "iclora_parameters": ["icp", 0]}},
        "guider": {"class_type": "CFGGuider",
                   "inputs": {"model": ["lora", 0], "positive": ["guide", 0],
                              "negative": ["guide", 1], "cfg": 1.0}},
        "sigmas": {"class_type": "ManualSigmas",
                   "inputs": {"sigmas": sigmas_for(int(params.get("steps", STEPS)))}},
        "sampler": {"class_type": "KSamplerSelect",
                    "inputs": {"sampler_name": params.get("sampler") or SAMPLER}},
        "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": params["seed"]}},
        "sample": {"class_type": "SamplerCustomAdvanced",
                   "inputs": {"noise": ["noise", 0], "guider": ["guider", 0],
                              "sampler": ["sampler", 0], "sigmas": ["sigmas", 0],
                              "latent_image": ["guide", 2]}},
        "crop": {"class_type": "LTXVCropGuides",
                 "inputs": {"positive": ["guide", 0], "negative": ["guide", 1],
                            "latent": ["sample", 0]}},
        "frames": {"class_type": "VAEDecode",
                   "inputs": {"samples": ["crop", 2], "vae": ["vae", 0]}},
    }
    if anchor and not image:
        # A part of a sequence, enhanced after the part before it. That part's
        # last enhanced frame is this one's first frame as it should come out
        # (the two parts meet on that picture), so it is given as an ordinary
        # first-frame guide at full strength, ahead of the enhancer's own
        # frame-by-frame guide: the detail the enhancer invents carries on
        # from the part before instead of being invented afresh at the seam.
        g["anchor_img"] = {"class_type": "LoadImage", "inputs": {"image": anchor}}
        g["anchor_fit"] = {"class_type": "ImageScale",
                           "inputs": {"image": ["anchor_img", 0], "upscale_method": "lanczos",
                                      "width": width, "height": height, "crop": "disabled"}}
        g["anchor"] = {"class_type": "LTXVAddGuide",
                       "inputs": {"positive": ["cond", 0], "negative": ["cond", 1], "vae": ["vae", 0],
                                  "latent": ["latent", 0], "image": ["anchor_fit", 0],
                                  "frame_idx": 0, "strength": 1.0}}
        g["guide"]["inputs"].update(positive=["anchor", 0], negative=["anchor", 1], latent=["anchor", 2])
    if distill_lora:
        g["distill"] = {"class_type": "LoraLoaderModelOnly",
                        "inputs": {"model": ["unet", 0], "lora_name": distill_lora,
                                   "strength_model": DISTILL_STRENGTH}}
    if image:
        g["pixels"] = {"class_type": "LoadImage", "inputs": {"image": source}}
        g["save"] = {"class_type": "SaveImage",
                     "inputs": {"images": ["frames", 0], "filename_prefix": prefix}}
        return g
    g["src"] = {"class_type": "LoadVideo", "inputs": {"file": source}}
    g["pixels"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["src", 0]}}
    out = ["frames", 0]
    if length > frames:
        # Hold the last frame to reach 8n+1, and drop what that added afterwards.
        g["held"] = {"class_type": "ImageFromBatch",
                     "inputs": {"image": ["fit", 0], "batch_index": frames - 1, "length": 1}}
        g["hold"] = {"class_type": "RepeatImageBatch",
                     "inputs": {"image": ["held", 0], "amount": length - frames}}
        g["padded"] = {"class_type": "ImageBatch",
                       "inputs": {"image1": ["fit", 0], "image2": ["hold", 0]}}
        g["guide"]["inputs"]["image"] = ["padded", 0]
        g["cut"] = {"class_type": "ImageFromBatch",
                    "inputs": {"image": ["frames", 0], "batch_index": 0, "length": frames}}
        out = ["cut", 0]
    if tail_prefix:                                  # the frame the next part's enhancement is anchored to
        # `out` holds exactly `frames` frames (cut back from the model's 8n+1
        # when it was padded). ComfyUI's batch_index has a minimum of 0, so
        # the index is concrete: -1 would fail validation and drop "tail".
        g["tailpick"] = {"class_type": "ImageFromBatch",
                         "inputs": {"image": out, "batch_index": frames - 1, "length": 1}}
        g["tail"] = {"class_type": "SaveImage",
                     "inputs": {"images": ["tailpick", 0], "filename_prefix": tail_prefix}}
    g["video"] = {"class_type": "CreateVideo",
                  "inputs": {"images": out, "audio": ["pixels", 1], "fps": float(fps)}}
    g["save"] = {"class_type": "SaveVideo",
                 "inputs": {"video": ["video", 0], "filename_prefix": prefix,
                            "format": "mp4", "format.codec": "h264"}}
    return g
