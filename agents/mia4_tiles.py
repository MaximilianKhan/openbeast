"""Opt-in high detail for one inline image on Mia's four-rank frontend."""
import base64
import io


def apply(body, limit):
    """Expand a single [tiles] turn into four overlapping, row-major images."""
    messages = body.get("messages")
    if not isinstance(messages, list):
        return
    target = None
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        parts = message.get("content")
        if not isinstance(parts, list):
            continue
        images = [p for p in parts if isinstance(p, dict) and p.get("type") == "image_url"]
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "text":
                continue
            text = part.get("text")
            if not isinstance(text, str) or not text.lstrip().startswith("[tiles]"):
                continue
            if not images:
                continue
            if len(images) != 1 or target is not None:
                raise ValueError("Use [tiles] with one image per conversation")
            target = parts, images[0], part
    if target is None:
        return
    parts, image, prompt = target
    spec = image.get("image_url")
    url = spec.get("url") if isinstance(spec, dict) else None
    if not isinstance(url, str) or not url.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")):
        raise ValueError("[tiles] needs an inline PNG or JPEG")
    from PIL import Image, ImageOps

    data = base64.b64decode(url.split(",", 1)[1], validate=True)
    tiles = []
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as src:
        if max(src.size) > 8192 or src.width * src.height > 12_000_000 or getattr(src, "is_animated", False):
            raise ValueError("Use a still image up to 12 MP and 8192 pixels per side")
        im = ImageOps.exif_transpose(src)
        if "A" in im.getbands() or "transparency" in im.info:
            rgba = im.convert("RGBA")
            im = Image.new("RGB", rgba.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        else:
            im = im.convert("RGB")
        w, h = im.size
        for y in (0, 1):
            for x in (0, 1):
                box = (max(0, x*w//2 - 80), max(0, y*h//2 - 60),
                       min(w, (x+1)*w//2 + 80), min(h, (y+1)*h//2 + 60))
                buf = io.BytesIO()
                if src.format == "JPEG":
                    im.crop(box).save(buf, "JPEG", quality=92)
                    mime = "jpeg"
                else:
                    im.crop(box).save(buf, "PNG")
                    mime = "png"
                uri = f"data:image/{mime};base64," + base64.b64encode(buf.getvalue()).decode()
                limit -= len(uri)
                if limit < 0:
                    raise ValueError("Tiles exceed the gate limit, crop the image first")
                tiles.append({"type": "image_url", "image_url": {"url": uri}})
    idx = parts.index(image)
    parts[idx:idx+1] = tiles
    prompt["text"] = ("Four overlapping tiles of one image, in reading order. "
                      + prompt["text"].lstrip()[7:].lstrip())
    return True
