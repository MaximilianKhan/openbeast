"""beast-diffusion (agents/video_server.py, agents/video/workflow.py).

The engine is a stand-in: nothing here needs a GPU, ComfyUI or the network.
"""
import json
import os
import re
import sys
import threading
import time
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agents"))

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import video_server as vs  # noqa: E402
from video import image as im  # noqa: E402
from video import workflow as wf  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
MODELS = ["s3_w4a8.safetensors", "s3.safetensors"]


# ── the workflow ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seconds,frames", [(1, 39), (3, 73), (5, 124), (10, 243), (15, 362)])
def test_frames_land_on_the_models_grid(seconds, frames):
    assert wf.frames_for(seconds) == frames
    assert (frames - 5) % 17 == 0 and frames >= seconds * 24


def test_defaults_are_sulphurs_recommended_settings():
    p = wf.clean_params({"prompt": "x"}, models=MODELS, default_model=MODELS[0])
    assert (p["cfg"], p["shift_video"], p["shift_audio"], p["sampler"], p["scheduler"]) == \
        (1.0, 12.0, 3.0, "euler", "simple")
    assert (p["width"], p["height"], p["frames"], p["steps"]) == (672, 384, 124, 40)
    assert p["model"] == MODELS[0] and p["seed"] == -1


@pytest.mark.parametrize("bad,word", [
    ({"width": 700}, "multiples of 32"), ({"width": 1536, "height": 1536}, "larger than"),
    ({"width": 64}, "width"), ({"seconds": 60}, "seconds"), ({"steps": 0}, "steps"),
    ({"steps": "many"}, "steps"), ({"cfg": 0.5}, "cfg"), ({"sampler": "nope"}, "sampler"),
    ({"scheduler": "nope"}, "scheduler"), ({"seed": "abc"}, "seed"), ({"seed": -5}, "seed"),
    ({"model": "other.safetensors"}, "not installed"), ({"prompt": "x" * 9000}, "too long"),
    ({"seconds": float("nan")}, "seconds"),
])
def test_bad_parameters_are_refused_by_name(bad, word):
    with pytest.raises(wf.ParamError) as e:
        wf.clean_params(bad, models=MODELS, default_model=MODELS[0])
    assert word in str(e.value)


def _graph(**kw):
    p = wf.clean_params({"prompt": "a fox", "seed": 5}, models=MODELS, default_model=MODELS[0])
    return wf.build(p, text_encoder="te.safetensors", video_vae="v.safetensors",
                    audio_vae="a.safetensors", **kw)


def test_graph_is_wired_end_to_end():
    g = _graph()
    # every link points at a node that exists
    for node in g.values():
        for v in node["inputs"].values():
            if isinstance(v, list):
                assert v[0] in g, v
    assert g["unet"]["inputs"]["unet_name"] == MODELS[0]
    assert g["clip"]["inputs"]["type"] == "minimax"
    assert g["sample"]["inputs"]["latent_image"] == ["cond", 1]
    assert g["guider"]["inputs"]["model"] == ["shift", 0]
    assert g["video"]["inputs"]["fps"] == 24.0
    assert g["save"]["class_type"] == "SaveVideo" and g["save"]["inputs"]["format"] == "mp4"
    assert "first_frame" not in g["cond"]["inputs"] and "first" not in g   # text to video


def test_frames_are_wired_only_when_given():
    g = _graph(first_frame="a.png", last_frame="b.png")
    assert g["first"] == {"class_type": "LoadImage", "inputs": {"image": "a.png"}}
    assert g["cond"]["inputs"]["first_frame"] == ["first", 0]
    assert g["cond"]["inputs"]["last_frame"] == ["last", 0]
    g = _graph(last_frame="b.png")
    assert "first" not in g and g["cond"]["inputs"]["last_frame"] == ["last", 0]


def test_model_list_offers_whole_models_only():
    names = ["s3.safetensors", "s3_w4a8.safetensors", "s3_raw_lora.safetensors",
             "s3_corrector.safetensors", "experimental/s3k8.safetensors", "s3_ref2va.safetensors",
             "notes.txt"]
    assert [n for n in names if vs.usable_model(n)] == ["s3.safetensors", "s3_w4a8.safetensors"]


@pytest.mark.parametrize("head,ext", [
    (b"\x89PNG\r\n\x1a\n....", "png"), (b"\xff\xd8\xff\xe0....", "jpg"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"), (b"GIF89a....", "gif"),
    (b"RIFF\x00\x00\x00\x00WAVEfmt ", None), (b"<svg xmlns=", None), (b"#!/bin/sh\n", None),
])
def test_only_real_pictures_are_accepted(head, ext):
    assert vs.sniff_image(head) == ext


# ── the service, against a stand-in engine ───────────────────────────────────

IMAGE_MODELS = ["qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors",
                "qwen-image-2.1-step90000-FP8-comfy.safetensors"]


class FakeEngine:
    def __init__(self, fail=None, hang=False, no_turbo=False):
        self.fail, self.hang, self.no_turbo = fail, hang, no_turbo
        self.uploaded, self.graphs, self.interrupted = [], [], 0
        self.up = True

    def alive(self):
        return {"devices": [{"name": "fake", "vram_total": 32 << 30, "vram_free": 30 << 30}]} if self.up else None

    def models(self):
        return list(MODELS) if self.up else []

    def image_models(self):
        return list(IMAGE_MODELS) if self.up else []

    def image_parts(self):
        if not self.up:
            return {"text_encoders": [], "vaes": [], "loras": []}
        return {"text_encoders": ["qwen3vl_8b_bf16.safetensors"],
                "vaes": ["qwen_image_2.1_vae_bf16.safetensors"],
                "loras": [] if self.no_turbo else ["chatrlabs-omni-turbo-8step-fp32.safetensors"]}

    def upload_image(self, path, name):
        self.uploaded.append((Path(path).name, name))
        return name

    def submit(self, graph, client_id):
        if self.fail == "submit" or getattr(self, "fail_at", None) == len(self.graphs) + 1:
            self.fail_at = None
            raise vs.EngineError("the engine rejected the job: bad node")
        self.graphs.append(graph)
        return "p1"

    def progress_stream(self, client_id):
        return None

    def history(self, prompt_id):
        if self.hang:
            return None
        if self.fail == "render":
            return {"status": {"status_str": "error", "messages": [
                ["execution_error", {"exception_type": "OOM", "exception_message": "out of memory"}]]}}
        ext = "png" if self.graphs[-1]["save"]["class_type"] == "SaveImage" else "mp4"
        out = {"save": {"images": [{"filename": f"x_00001_.{ext}",
                                    "subfolder": "beast-video", "type": "output"}]}}
        if "tail" in self.graphs[-1] and not getattr(self, "no_tail", False):
            out["tail"] = {"images": [{"filename": "x-tail_00001_.png",
                                       "subfolder": "beast-video", "type": "output"}]}
        return {"status": {"status_str": "success", "completed": True}, "outputs": out}

    def interrupt(self):
        self.interrupted += 1

    def fetch(self, ref, dest):
        Path(dest).write_bytes(b"\0\0\0\x18ftypmp42" + b"v" * 5000)


@pytest.fixture(autouse=True)
def _test_host(monkeypatch):
    """TestClient sends Host: testserver, a name the service would refuse
    (Host pinning). Tests of the pinning itself clear this."""
    monkeypatch.setenv("BEAST_VIDEO_ALLOWED_HOSTS", "testserver")


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    apps = []

    def make(**kw):
        engine = FakeEngine(**kw)
        app = vs.create_app(vs.Settings(), engine=engine)
        apps.append(app)
        return TestClient(app), engine
    yield make
    # End every worker, a hung render included: a thread left polling would
    # outlive the test and write into its tmp dir for the rest of the session.
    for app in apps:
        assert app.state.worker.stop(), "the worker thread did not end"


def _wait(client, jid, want, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] in want:
            return j
        time.sleep(0.05)
    raise AssertionError(f"job stayed {j['status']}: {j}")


def _post(client, params=None, **files):
    return client.post("/api/jobs", data={"params": json.dumps(params or {})},
                       files={k: (f"{k}.png", v, "image/png") for k, v in files.items()} or None)


def test_a_picture_and_a_prompt_become_a_stored_clip(svc, tmp_path):
    client, engine = svc()
    r = _post(client, {"prompt": "the fox turns", "seconds": 3}, first=PNG)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "queued" and job["has_first"] and job["params"]["seed"] >= 0
    done = _wait(client, job["id"], {"done", "failed"})
    assert done["status"] == "done" and done["video"].split("?")[0] == f"files/{job['id']}/clip.mp4"
    # the engine got OUR graph, with the uploaded picture as the first frame
    g = engine.graphs[0]
    assert g["first"]["inputs"]["image"] == engine.uploaded[0][1]
    assert g["cond"]["inputs"]["prompt"] == "the fox turns" and g["cond"]["inputs"]["length"] == 73
    # stored on disk with its settings; playable, seekable and downloadable
    d = tmp_path / "jobs" / job["id"]
    assert (d / "clip.mp4").is_file() and (d / "first.png").read_bytes() == PNG
    assert json.loads((d / "job.json").read_text())["params"]["seed"] == done["params"]["seed"]
    v = client.get(f"/files/{job['id']}/clip.mp4")
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4"
    assert "attachment" not in v.headers.get("content-disposition", "")
    part = client.get(f"/files/{job['id']}/clip.mp4", headers={"Range": "bytes=0-9"})
    assert part.status_code == 206 and len(part.content) == 10
    dl = client.get(f"/files/{job['id']}/clip.mp4?download=1")
    assert f'beast-video-{job["id"]}.mp4' in dl.headers["content-disposition"]
    assert client.get(f"/files/{job['id']}/first").headers["content-type"] == "image/png"
    assert [j["id"] for j in client.get("/api/jobs").json()["jobs"]] == [job["id"]]


def test_text_only_is_text_to_video(svc):
    client, engine = svc()
    job = _post(client, {"prompt": "rain on a tin roof"}).json()
    _wait(client, job["id"], {"done"})
    assert "first" not in engine.graphs[0] and not engine.uploaded


@pytest.mark.parametrize("params,files,code,word", [
    ({}, {}, 400, "first frame, a prompt"),
    ({"prompt": "x", "width": 700}, {}, 400, "multiples of 32"),
    ({"prompt": "x"}, {"first": b"<svg onload=alert(1)>"}, 400, "not a PNG"),
    ({"prompt": "x", "model": "evil.safetensors"}, {}, 400, "not installed"),
])
def test_bad_submissions_leave_nothing_behind(svc, tmp_path, params, files, code, word):
    client, _ = svc()
    r = _post(client, params, **files)
    assert r.status_code == code and word in r.json()["detail"]
    assert not list((tmp_path / "jobs").iterdir())


def test_params_must_be_a_json_object(svc):
    client, _ = svc()
    assert client.post("/api/jobs", data={"params": "[1]"}).status_code == 400
    assert client.post("/api/jobs", data={"params": "{nope"}).status_code == 400


@pytest.mark.parametrize("fail,word", [("submit", "rejected"), ("render", "out of memory")])
def test_an_engine_failure_is_reported_on_the_job(svc, fail, word):
    client, _ = svc(fail=fail)
    job = _post(client, {"prompt": "x"}).json()
    done = _wait(client, job["id"], {"failed", "done"})
    assert done["status"] == "failed" and word in done["error"] and "video" not in done


def test_engine_down_fails_the_job_and_says_how_to_start_it(svc):
    client, engine = svc()
    engine.up = False
    assert client.get("/api/config").json()["engine"] is False
    # with no model list the service cannot check the name; the job then fails clearly
    job = _post(client, {"prompt": "x", "model": "s3_w4a8.safetensors"}).json()
    done = _wait(client, job["id"], {"failed"})
    assert "video.sh up" in done["error"]


def test_stop_interrupts_a_running_clip_and_delete_waits_for_it(svc, tmp_path):
    client, engine = svc(hang=True)
    job = _post(client, {"prompt": "x"}).json()
    _wait(client, job["id"], {"running"})
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 409
    client.post(f"/api/jobs/{job['id']}/cancel")
    assert _wait(client, job["id"], {"cancelled"})["status"] == "cancelled"
    assert engine.interrupted >= 1
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert not (tmp_path / "jobs" / job["id"]).exists()


def test_one_clip_at_a_time_oldest_first(svc):
    client, engine = svc(hang=True)
    a = _post(client, {"prompt": "first"}).json()
    _wait(client, a["id"], {"running"})
    b = _post(client, {"prompt": "second"}).json()
    time.sleep(0.3)
    assert client.get(f"/api/jobs/{b['id']}").json()["status"] == "queued"
    assert len(engine.graphs) == 1
    # a waiting clip can be dropped without touching the one rendering
    assert client.post(f"/api/jobs/{b['id']}/cancel").json()["status"] == "cancelled"
    assert client.get(f"/api/jobs/{a['id']}").json()["status"] == "running"


@pytest.mark.parametrize("path", ["/api/jobs/nope", "/api/jobs/..%2F..%2Fetc", "/files/nope/clip.mp4",
                                  "/files/20260101-000000-abcdef/clip.mp4",
                                  "/files/20260101-000000-abcdef/job.json"])
def test_unknown_jobs_and_files_are_404(svc, path):
    client, _ = svc()
    assert client.get(path).status_code == 404


def test_a_job_cut_off_by_a_restart_is_marked_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    store = vs.Store(tmp_path / "jobs")
    store.save({"id": "20260101-000000-abcdef", "status": "running", "params": {}, "created": 1})
    app = vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False)
    j = TestClient(app).get("/api/jobs/20260101-000000-abcdef").json()
    assert j["status"] == "failed" and "restarted" in j["error"]


def test_the_page_is_served_with_a_policy_and_no_outside_hosts(svc):
    client, _ = svc()
    r = client.get("/")
    assert r.status_code == 200 and "beast-diffusion" in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "http://" not in r.text and "https://" not in r.text      # works offline, on the tailnet
    cfg = client.get("/api/config").json()
    assert cfg["default_model"] == "s3_w4a8.safetensors" and cfg["limits"]["fps"] == 24


def test_the_browser_never_blocks_generate_by_itself():
    """The Advanced fields sit in a closed <details>. A number field there that
    fails the browser's own step check (12 with min 0.01, step 0.5) blocked
    the submit with nothing shown: no request, no message (seen 2026-11-27).
    The page validates in script and the server validates again."""
    import re
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert '<form id="form" novalidate>' in page
    for tag in re.findall(r'<input type="number"[^>]*>', page):
        m = {k: v for k, v in re.findall(r'(\w+)="([^"]*)"', tag)}
        if "value" in m and m.get("step", "any") != "any":
            lo, step, val = float(m.get("min", 0)), float(m["step"]), float(m["value"])
            assert abs((val - lo) / step - round((val - lo) / step)) < 1e-9, tag


def test_a_first_frame_fills_the_custom_size():
    """Choosing a first frame sets Custom width and height to the largest size
    the model takes in the picture's shape, replacing what was there."""
    import json, re, shutil, subprocess
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert 'id="steps" min="1" max="80" step="1" value="40"' in page
    assert '$("width").value = fitted.width; $("height").value = fitted.height;' in page
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    fn = re.search(r"function fitSize\(.*?\n}\n", page, re.S).group(0)
    lim = {"size_step": wf.SIZE_STEP, "min_side": wf.MIN_SIDE, "max_side": wf.MAX_SIDE,
           "max_pixels": wf.MAX_PIXELS}
    cases = [(1094, 1437), (1088, 1446), (1028, 1530), (1209, 1301), (1086, 1448),
             (1920, 1080), (4000, 3000), (300, 300), (6000, 500)]
    js = fn + f"const lim={json.dumps(lim)};console.log(JSON.stringify({json.dumps(cases)}.map(([w,h])=>{{const f=fitSize(w,h,lim);return [f.width,f.height];}})))"
    got = json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout)
    assert got[:4] == [[832, 1088], [864, 1152], [800, 1184], [960, 1024]]
    for (w, h), (a, b) in zip(cases, got):
        wf.clean_params({"width": a, "height": b})          # the server accepts every one
    assert got[5] == [1344, 768] or abs((got[5][0] / got[5][1]) / (16 / 9) - 1) < 0.011


def test_the_engines_copies_of_a_job_are_deleted(svc, tmp_path, monkeypatch):
    """ComfyUI keeps every picture it is handed and every clip it writes, and
    has no call to delete one: the drive filled with a second copy of each."""
    ein, eout = tmp_path / "engine-input", tmp_path / "engine-output" / "beast-video"
    ein.mkdir()
    eout.mkdir(parents=True)
    monkeypatch.setenv("BEAST_VIDEO_ENGINE_INPUT", str(ein))
    monkeypatch.setenv("BEAST_VIDEO_ENGINE_OUTPUT", str(eout.parent))
    old = "20260101-000000-abcdef"
    stale = [ein / f"beast-video-{old}-first.png", eout / f"{old}_00001_.mp4"]
    kept = [ein / "holiday.png", ein / f"beast-video-{old}-first.png.txt", eout / "smoke_00001_.mp4",
            eout.parent / f"{old}_00001_.mp4"]
    for f in stale + kept:
        f.write_bytes(b"x")
    (ein / "3d").mkdir()
    client, engine = svc()
    assert not any(f.exists() for f in stale)                 # left by an earlier run
    orig_upload, orig_fetch = engine.upload_image, engine.fetch

    def upload(path, name):
        (ein / name).write_bytes(b"x")
        return orig_upload(path, name)

    def fetch(ref, dest):
        (eout / f"{jid['id']}_00001_.mp4").write_bytes(b"x")
        orig_fetch(ref, dest)
    engine.upload_image, engine.fetch = upload, fetch
    jid = {}
    r = _post(client, {"prompt": "a"}, first=PNG)
    jid["id"] = r.json()["id"]
    _wait(client, jid["id"], {"done"})
    end = time.time() + 5
    while time.time() < end and (list(ein.glob("beast-video-*.png")) or list(eout.glob("2*_.mp4"))):
        time.sleep(0.05)
    assert sorted(p.name for p in ein.iterdir()) == ["3d", f"beast-video-{old}-first.png.txt", "holiday.png"]
    assert [p.name for p in eout.iterdir()] == ["smoke_00001_.mp4"]
    assert all(f.exists() for f in kept)
    assert client.get(f"/files/{jid['id']}/clip.mp4").status_code == 200


def test_the_launcher_points_the_service_at_the_engines_real_folders():
    """`A="$A/data" B="$A/engine-input" cmd` gives B the already-changed A.
    The service was started looking in data/engine-input, which does not
    exist, so nothing was deleted (seen on the rig, 2026-11-27)."""
    import subprocess
    sh = (REPO / "scripts" / "video.sh").read_text()
    start = sh.index('BEAST_VIDEO_ENGINE_INPUT="$BEAST_VIDEO_DIR/engine-input"')
    prefix = sh[start:sh.index('exec "$py"', start)]
    out = subprocess.run(["bash", "-c", 'BEAST_VIDEO_DIR=/clips PORT=1 ENGINE_PORT=2 BIND=x\n'
                          + prefix + "env"], capture_output=True, text=True, check=True).stdout
    env = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    assert env["BEAST_VIDEO_ENGINE_INPUT"] == "/clips/engine-input"
    assert env["BEAST_VIDEO_ENGINE_OUTPUT"] == "/clips/engine-output"
    assert env["BEAST_VIDEO_DIR"] == "/clips/data"
    assert '--input-directory "$BEAST_VIDEO_DIR/engine-input"' in sh
    assert '--output-directory "$BEAST_VIDEO_DIR/engine-output"' in sh


# ── beast-diffusion: the second mode ─────────────────────────────────────────────

def test_image_defaults_follow_the_models_own_settings_and_turbo():
    p = im.clean_params({"prompt": " a mug "})
    assert (p["kind"], p["prompt"], p["width"], p["height"]) == ("image", "a mug", 1024, 1024)
    assert (p["steps"], p["cfg"], p["sampler"], p["scheduler"], p["turbo"]) == (35, 5.0, "euler", "simple", False)
    t = im.clean_params({"prompt": "a", "turbo": True})
    assert (t["steps"], t["cfg"]) == (8, 1.0)
    assert im.clean_params({"prompt": "a", "turbo": True, "steps": 12})["steps"] == 12


@pytest.mark.parametrize("bad, word", [
    ({"width": 1000}, "multiples"), ({"width": 2048, "height": 2048}, "larger"),
    ({"height": 4096}, "height"), ({"steps": 0}, "steps"), ({"cfg": 0.2}, "cfg"),
    ({"turbo": "yes"}, "turbo"), ({"sampler": "nope"}, "sampler"), ({"seed": "x"}, "seed"),
    ({"model": "other.safetensors"}, "not installed"),
])
def test_image_params_are_refused_by_name(bad, word):
    with pytest.raises(wf.ParamError) as e:
        im.clean_params({"prompt": "a", **bad}, models=IMAGE_MODELS, default_model=IMAGE_MODELS[0])
    assert word in str(e.value)


def test_turbo_is_refused_when_its_lora_is_not_on_the_rig():
    with pytest.raises(wf.ParamError):
        im.clean_params({"prompt": "a", "turbo": True}, turbo_available=False)


def _image_graph(**kw):
    p = im.clean_params({"prompt": "a mug", **kw.pop("params", {})}, default_model=IMAGE_MODELS[0])
    p["seed"] = 7
    return im.build(p, text_encoder="te.safetensors", vae="vae.safetensors",
                    turbo_lora="turbo.safetensors", **kw)


def test_the_text_to_image_graph_is_the_models_example_workflow():
    g = _image_graph()
    assert g["clip"]["inputs"]["type"] == "qwen_image"
    assert g["cond"]["class_type"] == "TextEncodeQwenImage21"
    assert g["cond"]["inputs"]["negative_prompt"] == " "       # empty would switch guidance off
    assert "vae" not in g["cond"]["inputs"] and "lora" not in g
    assert g["cache"]["inputs"]["model"] == ["unet", 0]
    assert g["shift"]["class_type"] == "ModelSamplingFlux" and g["shift"]["inputs"]["width"] == 1024
    k = g["sample"]["inputs"]
    assert (k["steps"], k["cfg"], k["seed"], k["denoise"]) == (35, 5.0, 7, 1.0)
    assert k["positive"] == ["cond", 0] and k["negative"] == ["cond", 1]
    assert g["save"]["class_type"] == "SaveImage"
    for node in g.values():                                    # every link points at a real node
        for v in node["inputs"].values():
            if isinstance(v, list):
                assert v[0] in g


def test_references_and_turbo_change_the_graph():
    g = _image_graph(refs=["a.png", "b.png"], params={"turbo": True})
    assert g["lora"]["inputs"] == {"model": ["unet", 0], "lora_name": "turbo.safetensors",
                                   "strength_model": 1.0}
    assert g["cache"]["inputs"]["model"] == ["lora", 0]
    c = g["cond"]["inputs"]
    assert c["images.image_1"] == ["rgba1", 0] and c["images.image_2"] == ["rgba2", 0]
    assert c["vae"] == ["vae", 0]
    assert g["rgba2"]["inputs"] == {"image": ["ref2", 0], "alpha": ["ref2", 1]}
    assert g["ref1"]["inputs"]["image"] == "a.png"
    with pytest.raises(wf.ParamError):
        _image_graph(refs=["a", "b", "c"])


def test_video_and_image_models_are_told_apart():
    assert not vs.usable_model("qwen-image-2.1-step90000-FP8-comfy.safetensors")
    assert vs.usable_model("s3_w4a8.safetensors")
    assert vs.usable_image_model("qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors")
    assert vs.usable_image_model("qwen-image-2.1-step90000-NVFP4-comfy.safetensors")
    for other in ("qwen-image-2.1-step90000-FP8-torchao/diffusion_pytorch_model.safetensors",
                  "qwen-image-2.1-step90000-NF4-bnb/diffusion_pytorch_model.safetensors",
                  "s3_w4a8.safetensors", "qwen_image_2.1_fun_controlnet_union_bf16.safetensors"):
        assert not vs.usable_image_model(other)


def test_an_image_job_runs_to_a_downloadable_png(svc):
    client, engine = svc()
    cfg = client.get("/api/config").json()
    assert cfg["image"]["models"] == IMAGE_MODELS and cfg["image"]["default_model"] == IMAGE_MODELS[0]
    assert cfg["image"]["missing"] == [] and cfg["image"]["turbo"] is True
    assert cfg["models"] == MODELS                              # video's list is untouched
    r = _post(client, {"kind": "image", "prompt": "a mug", "turbo": True}, first=PNG)
    assert r.status_code == 201, r.text
    j = _wait(client, r.json()["id"], {"done"})
    assert j["kind"] == "image" and j["image"].split("?")[0].endswith("/image.png") and "video" not in j
    assert j["params"]["steps"] == 8 and j["has_first"]
    g = engine.graphs[-1]
    assert g["save"]["class_type"] == "SaveImage" and "lora" in g and "ref1" in g
    assert g["unet"]["inputs"]["unet_name"] == IMAGE_MODELS[0]
    got = client.get(j["image"] + "&download=1")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert f"beast-image-{j['id']}.png" in got.headers["content-disposition"]
    assert client.get(f"/files/{j['id']}/clip.mp4").status_code == 404


def test_image_and_video_jobs_share_one_queue(svc):
    client, engine = svc()
    a = _post(client, {"kind": "image", "prompt": "a mug"}).json()
    b = _post(client, {"prompt": "a fox"}).json()
    assert _wait(client, a["id"], {"done"})["kind"] == "image"
    assert _wait(client, b["id"], {"done"})["kind"] == "video"
    kinds = [g["save"]["class_type"] for g in engine.graphs]
    assert kinds == ["SaveImage", "SaveVideo"]


def test_image_jobs_are_refused_clearly(svc):
    client, _ = svc(no_turbo=True)
    assert _post(client, {"kind": "image"}).status_code == 400              # no prompt
    assert _post(client, {"kind": "image"}, first=PNG).status_code == 400   # a picture alone is not enough
    r = _post(client, {"kind": "image", "prompt": "a", "turbo": True})
    assert r.status_code == 400 and "Turbo" in r.json()["detail"]
    assert _post(client, {"kind": "film", "prompt": "a"}).status_code == 400
    assert client.get("/api/config").json()["image"]["turbo"] is False


def test_a_job_from_before_image_mode_is_a_video(svc, tmp_path):
    client, _ = svc()
    client.app.state.store.save({"id": "20260101-000000-abcdef", "status": "done",
                                 "params": {}, "created": 1})
    j = client.get("/api/jobs/20260101-000000-abcdef").json()
    assert j["kind"] == "video" and j["video"].split("?")[0].endswith("clip.mp4")


def test_the_page_has_both_modes_and_sizes_a_reference_like_a_first_frame():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert 'data-mode="video"' in page and 'data-mode="image"' in page
    assert "kind: mode" in page                               # every submit says which
    # image mode: the picture's own size when the model takes it
    assert "Math.min(lim.max_pixels, Math.max(lim.fit_pixels, Math.round(w * h * 1.03)))" in page
    assert ".frames .drop { height: 190px;" in page           # the two boxes stay level


def test_a_finished_picture_can_start_the_next_job(svc):
    """Edit this / Animate this fetch the picture back and submit it as the
    reference or the first frame; Use these settings brings back the pictures
    a job started from. All three need the files served as pictures."""
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for act in ("edit", "animate"):
        assert f'data-act="{act}"' in page
    client, engine = svc()
    a = _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    out = client.get(a["image"])
    assert out.status_code == 200 and out.headers["content-type"] == "image/png"
    # the edit: the result goes back in as the reference
    b = client.post("/api/jobs", data={"params": json.dumps({"kind": "image", "prompt": "make it green"})},
                    files={"first": ("beast-diffusion.png", PNG, "image/png")})
    b = _wait(client, b.json()["id"], {"done"})
    assert b["has_first"] and "ref1" in engine.graphs[-1]
    ref = client.get(f"/files/{b['id']}/first")
    assert ref.status_code == 200 and ref.headers["content-type"] == "image/png"
    # the clip: the same picture as a first frame
    c = _wait(client, _post(client, {"prompt": "it starts to steam"}, first=PNG).json()["id"], {"done"})
    assert c["kind"] == "video" and "first" in engine.graphs[-1]


# -- feeds, search and the prompt catalog -------------------------------------

def _seed(tmp_path, jid, kind, prompt, negative="", status="done"):
    d = tmp_path / "jobs" / jid
    d.mkdir(parents=True)
    job = {"id": jid, "status": status, "created": 1.0,
           "params": {"prompt": prompt, "negative": negative, "width": 672, "height": 384,
                      "steps": 8, "seed": 1, "model": "m", "cfg": 1.0, "frames": 73}}
    if kind == "image":
        job["kind"] = "image"
    (d / "job.json").write_text(json.dumps(job))


def test_feeds_are_paged_split_by_kind_and_searched(svc, tmp_path):
    for i in range(7):
        _seed(tmp_path, f"20260101-00000{i}-aaaaaa", "image" if i % 2 else "video",
              f"a red fox number {i}", "blurry, Watermark" if i == 3 else "")
    client, _ = svc()
    everything = client.get("/api/jobs").json()
    assert len(everything["jobs"]) == everything["total"] == 7
    assert everything["counts"] == {"video": 4, "image": 3}
    page = client.get("/api/jobs?limit=3&offset=3").json()
    assert [j["id"][14] for j in page["jobs"]] == ["3", "2", "1"]         # newest first
    assert (page["total"], page["offset"], page["limit"]) == (7, 3, 3)
    assert {j["kind"] for j in client.get("/api/jobs?kind=image").json()["jobs"]} == {"image"}
    assert client.get("/api/jobs?kind=video&limit=2").json()["total"] == 4
    # every word, any order, any case, in the prompt or the negative prompt
    assert client.get("/api/jobs?q=FOX%20red").json()["total"] == 7
    hit = client.get("/api/jobs?q=watermark").json()
    assert [j["id"][14] for j in hit["jobs"]] == ["3"]
    assert client.get("/api/jobs?q=watermark&kind=video").json()["total"] == 0
    assert client.get("/api/jobs?q=number%205%20fox").json()["total"] == 1
    # a page past the end falls back to the last one
    assert client.get("/api/jobs?limit=3&offset=30").json()["offset"] == 6
    assert client.get("/api/jobs?kind=sound").status_code == 400


def test_the_job_list_follows_new_changed_and_deleted_jobs(svc):
    client, _ = svc()
    jid = _post(client, {"prompt": "a kettle", "seconds": 1}).json()["id"]
    _wait(client, jid, {"done"})
    listed = client.get("/api/jobs?q=kettle").json()
    assert [j["status"] for j in listed["jobs"]] == ["done"] and listed["active"] == 0
    assert client.delete(f"/api/jobs/{jid}").status_code == 200
    assert client.get("/api/jobs").json()["total"] == 0


def test_presets_are_added_listed_changed_and_deleted(svc, tmp_path):
    client, _ = svc()
    made = client.post("/api/presets", json={"name": "  Slow   push-in ", "kind": "video", "params": {
        "prompt": "a slow push-in", "negative": "blurry", "width": 672, "height": 384,
        "seconds": 5, "steps": 40}})
    assert made.status_code == 201
    one = made.json()
    assert one["name"] == "Slow push-in" and one["kind"] == "video"
    assert one["params"]["negative"] == "blurry" and one["params"]["seed"] == -1
    assert json.loads((tmp_path / "presets" / f"{one['id']}.json").read_text())["name"] == "Slow push-in"
    pic = client.post("/api/presets", json={"name": "Green mug", "kind": "image", "params": {
        "prompt": "make the mug green", "turbo": True}}).json()
    assert pic["params"]["turbo"] is True and pic["params"]["steps"] == 8
    assert [p["name"] for p in client.get("/api/presets").json()["presets"]] == ["Green mug", "Slow push-in"]

    changed = client.put(f"/api/presets/{one['id']}", json={"name": "Push-in", "params": {
        "prompt": "a faster push-in", "width": 672, "height": 384, "steps": 20}}).json()
    assert (changed["name"], changed["params"]["steps"], changed["kind"]) == ("Push-in", 20, "video")
    renamed = client.put(f"/api/presets/{pic['id']}", json={"name": "Mug"}).json()
    assert renamed["params"]["prompt"] == "make the mug green"

    assert client.delete(f"/api/presets/{one['id']}").status_code == 200
    assert [p["name"] for p in client.get("/api/presets").json()["presets"]] == ["Mug"]
    assert client.delete(f"/api/presets/{one['id']}").status_code == 404


@pytest.mark.parametrize("body,code,word", [
    ({"name": "", "kind": "video", "params": {}}, 400, "name"),
    ({"name": "x" * 81, "kind": "video", "params": {}}, 400, "too long"),
    ({"name": "a", "kind": "sound", "params": {}}, 400, "kind"),
    ({"name": "a", "kind": "video", "params": {"steps": 9000}}, 400, "steps"),
    ({"name": "a", "kind": "image", "params": "no"}, 400, "params"),
])
def test_bad_presets_are_refused_and_not_stored(svc, tmp_path, body, code, word):
    client, _ = svc()
    r = client.post("/api/presets", json=body)
    assert r.status_code == code and word in r.json()["detail"]
    assert not list((tmp_path / "presets").glob("*"))
    for bad in ("ABCDEF012345", "0123456789abc", "..%2f..%2fetc", "0123456789a."):   # reach the id check
        assert client.put(f"/api/presets/{bad}", json={"name": "a"}).status_code == 404, bad
        assert client.delete(f"/api/presets/{bad}").status_code == 404, bad
    assert client.put("/api/presets/0123456789ab", json={"name": "a"}).status_code == 404


def test_a_job_made_from_a_presets_settings_is_accepted(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "p", "kind": "video", "params": {
        "prompt": "rain", "width": 672, "height": 384, "seconds": 3}}).json()
    assert _post(client, one["params"]).status_code == 201


def test_the_page_has_feeds_search_paging_and_the_catalog():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('id="preset"', 'id="preset-new"', 'id="preset-save"', 'id="preset-del"',
                 'data-feed="video"', 'data-feed="image"', 'id="q"', 'id="pages"',
                 'data-act="preset"', "api/presets", "&kind=", "&q="):
        assert part in page, part


def test_a_job_remembers_the_preset_it_was_made_with(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "Rain", "kind": "video", "params": {
        "prompt": "rain on glass"}}).json()
    other = client.post("/api/presets", json={"name": "Dry", "kind": "video", "params": {
        "prompt": "dust"}}).json()
    with_it = _post(client, dict(one["params"], preset=one["id"])).json()
    _wait(client, with_it["id"], {"done"})
    plain = _post(client, {"prompt": "no preset", "seconds": 1, "preset": "0123456789ab"}).json()
    _wait(client, plain["id"], {"done"})
    assert with_it["preset"] == one["id"] and plain["preset"] is None      # an unknown id is dropped
    made = client.get(f"/api/jobs?preset={one['id']}").json()
    assert [j["id"] for j in made["jobs"]] == [with_it["id"]] and made["total"] == 1
    assert client.get(f"/api/jobs?preset={other['id']}").json()["total"] == 0
    assert client.get("/api/jobs?preset=../x").status_code == 400
    listed = {p["name"]: p for p in client.get("/api/presets").json()["presets"]}
    assert listed["Rain"]["made"] == 1 and listed["Rain"]["newest"]["id"] == with_it["id"]
    assert listed["Dry"]["made"] == 0 and listed["Dry"]["newest"] is None


def test_a_preset_needs_only_a_prompt(svc):
    """The catalog page adds one from a pasted prompt; the settings are the mode's own."""
    client, _ = svc()
    v = client.post("/api/presets", json={"name": "v", "kind": "video", "params": {"prompt": "p"}}).json()
    i = client.post("/api/presets", json={"name": "i", "kind": "image", "params": {"prompt": "p"}}).json()
    assert (v["params"]["width"], v["params"]["steps"]) == (672, 40)
    assert v["params"]["seconds"] == 15 and "seconds" not in i["params"]      # a video preset runs 15 s unless told
    five = client.post("/api/presets", json={"name": "s", "kind": "video", "params": {"prompt": "p", "seconds": 5}}).json()
    assert five["params"]["seconds"] == 5
    # changing its length is a new version; a change that leaves the length out keeps it
    longer = client.put(f"/api/presets/{five['id']}", json={"params": dict(five["params"], seconds=10)}).json()
    assert (longer["params"]["seconds"], longer["version"]) == (10, 2)
    assert client.put(f"/api/presets/{five['id']}", json={"params": dict(five["params"], seconds=99)}).status_code == 400
    bare = client.put(f"/api/presets/{five['id']}", json={"params": {"prompt": "other words"}}).json()
    assert (bare["params"]["seconds"], bare["params"]["prompt"]) == (10, "other words")
    assert client.put(f"/api/presets/{v['id']}", json={"params": {"prompt": "q"}}).json()["params"]["seconds"] == 15
    assert (i["params"]["width"], i["params"]["steps"], i["params"]["turbo"]) == (1024, 35, False)


def test_saving_a_preset_is_the_panels_main_action_and_stays_in_reach():
    # Max, 2026-11-30: on a laptop Save sat under every field of a panel pinned beside the
    # results, so it came into view only at the end of the list. The fields scroll inside the
    # panel now, and Save is its main button, at its foot.
    page = (REPO / "agents" / "video" / "page.html").read_text()
    body = page[page.index('<div id="pd-body">'):page.index('<div id="pd-foot">')]
    foot = page[page.index('<div id="pd-foot">'):page.index('id="create-panel"')]
    assert 'id="pd-save"' not in body and '<button type="button" class="primary" id="pd-save">Save changes</button>' in foot
    assert 'class="small" id="pd-use"' in foot and 'id="pd-del"' in foot
    assert body.index('id="pd-prompt"') < body.index('id="pd-desc"')            # the prompt is what gets edited
    css = page[:page.index("</style>")]
    panel = css[css.index("#preset-panel {"):]
    assert "max-height: calc(100dvh - 100px)" in panel[:panel.index("}")]
    assert "overflow-y: auto" in css[css.index("#pd-body {"):css.index("#pd-foot {")]
    assert '(e.metaKey || e.ctrlKey)' in page and '$("pd-save").click()' in page   # Cmd+S / Ctrl+S


def test_the_page_has_a_catalog_page_a_preset_page_and_the_mode_switch_in_the_form():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('href="#/catalog"', 'id="catalog"', 'id="preset-panel"', 'id="np-add"',
                 'id="pd-use"', "&preset=", "params.preset = chosen[mode]"):
        assert part in page, part
    head = page[page.index('<header class="top">'):page.index("</header>")]
    assert "data-mode" not in head                           # the switch lives in the New panel
    panel = page[page.index('id="create-panel"'):page.index('<form id="form"')]
    assert 'data-mode="video"' in panel and 'data-mode="image"' in panel


def test_a_preset_carries_a_description(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "n", "kind": "image", "description": "  for mugs ",
                                            "params": {"prompt": "p", "steps": 50, "seed": 7}}).json()
    assert one["description"] == "for mugs" and (one["params"]["steps"], one["params"]["seed"]) == (50, 7)
    assert client.put(f"/api/presets/{one['id']}", json={"description": "for cups"}).json()["description"] == "for cups"
    assert client.put(f"/api/presets/{one['id']}", json={"name": "m"}).json()["description"] == "for cups"
    r = client.post("/api/presets", json={"name": "n", "kind": "image", "description": "x" * 501,
                                          "params": {"prompt": "p"}})
    assert r.status_code == 400 and "description" in r.json()["detail"]


def test_numbers_too_large_to_be_numbers_are_refused_not_crashed(svc):
    client, _ = svc()
    for field in ("steps", "seed", "width"):
        body = '{"name": "a", "kind": "image", "params": {"prompt": "p", "%s": 1e999}}' % field
        r = client.post("/api/presets", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 400 and field in r.json()["detail"], field
        r = client.post("/api/jobs", data={"params": '{"prompt": "p", "%s": 1e999}' % field})
        assert r.status_code == 400, field


def test_a_job_file_of_the_wrong_shape_is_left_out(svc, tmp_path):
    _seed(tmp_path, "20260101-000001-aaaaaa", "video", "a good one")
    for jid, body in (("20260101-000002-aaaaaa", {"id": "20260101-000002-aaaaaa", "status": "done", "params": "text"}),
                      ("20260101-000003-aaaaaa", {"status": "queued", "params": {}}),
                      ("20260101-000004-aaaaaa", {"id": "20260101-000004-aaaaaa", "status": "done"}),
                      ("20260101-000005-aaaaaa", ["not", "a", "job"])):
        (tmp_path / "jobs" / jid).mkdir(parents=True)
        (tmp_path / "jobs" / jid / "job.json").write_text(json.dumps(body))
    client, _ = svc()
    assert [j["params"]["prompt"] for j in client.get("/api/jobs").json()["jobs"]] == ["a good one"]
    assert client.get("/api/jobs?q=good").json()["total"] == 1
    assert client.get("/api/presets").status_code == 200


def test_a_job_deleted_or_stopped_while_it_waits_is_never_rendered(tmp_path):
    store = vs.Store(tmp_path / "jobs")                      # no worker: nothing else takes the job
    jid = "20260101-000009-aaaaaa"
    store.save({"id": jid, "status": "cancelled", "params": {"prompt": "p"}, "created": 1})
    assert store.claim(jid, status="running") is None
    assert store.load(jid)["status"] == "cancelled"                        # not overwritten
    assert store.claim("20260101-000010-aaaaaa", status="running") is None  # deleted: nothing to take
    store.save({"id": jid, "status": "queued", "params": {"prompt": "p"}, "created": 1})
    assert store.claim(jid, status="running")["status"] == "running"


def test_a_preset_keeps_every_version_it_has_had(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "Mug", "kind": "image", "description": "d",
                                            "params": {"prompt": "a blue mug"}}).json()
    assert one["version"] == 1 and one["history"] == []
    pid = one["id"]
    v2 = client.put(f"/api/presets/{pid}", json={"params": dict(one["params"], prompt="a green mug")}).json()
    assert v2["version"] == 2 and v2["params"]["prompt"] == "a green mug"
    assert [(h["version"], h["params"]["prompt"], h["name"]) for h in v2["history"]] == [(1, "a blue mug", "Mug")]
    # saving the same thing again is not a version
    same = client.put(f"/api/presets/{pid}", json={"name": "Mug", "params": v2["params"]}).json()
    assert same["version"] == 2 and len(same["history"]) == 1 and same["updated"] == v2["updated"]
    v3 = client.put(f"/api/presets/{pid}", json={"name": "Cup"}).json()
    assert v3["version"] == 3 and [h["version"] for h in v3["history"]] == [1, 2]
    # bringing version 1 back is a new latest, and nothing is lost
    first = v3["history"][0]
    v4 = client.put(f"/api/presets/{pid}", json={"name": first["name"], "description": first["description"],
                                                 "params": first["params"]}).json()
    assert (v4["version"], v4["name"], v4["params"]["prompt"]) == (4, "Mug", "a blue mug")
    assert [h["version"] for h in v4["history"]] == [1, 2, 3]
    # the list carries the latest only; the preset's own address carries the history
    listed = client.get("/api/presets").json()["presets"][0]
    assert listed["version"] == 4 and "history" not in listed and listed["params"]["prompt"] == "a blue mug"
    assert len(client.get(f"/api/presets/{pid}").json()["history"]) == 3
    assert client.get("/api/presets/0123456789ab").status_code == 404


def test_a_job_records_the_version_of_the_preset_that_made_it(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "Rain", "kind": "video",
                                            "params": {"prompt": "rain", "seconds": 1}}).json()
    pid = one["id"]
    a = _post(client, dict(one["params"], preset=pid)).json()
    client.put(f"/api/presets/{pid}", json={"params": dict(one["params"], prompt="heavy rain")})
    b = _post(client, {"prompt": "heavy rain", "seconds": 1, "preset": pid}).json()
    assert (a["preset_version"], b["preset_version"]) == (1, 2)
    for j in (a, b):
        _wait(client, j["id"], {"done"})
    assert client.get(f"/api/jobs?preset={pid}").json()["total"] == 2
    assert [j["id"] for j in client.get(f"/api/jobs?preset={pid}&version=1").json()["jobs"]] == [a["id"]]
    assert [j["id"] for j in client.get(f"/api/jobs?preset={pid}&version=2").json()["jobs"]] == [b["id"]]
    assert client.get(f"/api/presets/{pid}").json()["made_by_version"] == {"1": 1, "2": 1}


def test_a_preset_from_before_versions_is_version_one(svc, tmp_path):
    (tmp_path / "presets").mkdir()
    (tmp_path / "presets" / "0123456789ab.json").write_text(json.dumps({
        "id": "0123456789ab", "name": "Old", "kind": "image", "created": 1, "updated": 1,
        "params": {"prompt": "p", "width": 1024, "height": 1024, "steps": 35}}))
    client, _ = svc()
    assert client.get("/api/presets").json()["presets"][0]["version"] == 1
    v2 = client.put("/api/presets/0123456789ab", json={"name": "New"}).json()
    assert v2["version"] == 2 and v2["history"][0]["name"] == "Old"


def test_a_new_prompt_typed_over_a_chosen_preset_is_not_filed_under_it(svc):
    client, _ = svc()
    one = client.post("/api/presets", json={"name": "Rain", "kind": "video", "params": {
        "prompt": "rain on glass", "negative": "blur"}}).json()
    pid = one["id"]
    same = _post(client, {"prompt": " rain on glass ", "negative": "blur", "seconds": 1, "preset": pid}).json()
    new_prompt = _post(client, {"prompt": "a desert", "negative": "blur", "seconds": 1, "preset": pid}).json()
    new_negative = _post(client, {"prompt": "rain on glass", "negative": "noise", "seconds": 1, "preset": pid}).json()
    other_steps = _post(client, {"prompt": "rain on glass", "negative": "blur", "seconds": 1, "steps": 12,
                                 "preset": pid}).json()
    pic = _post(client, {"kind": "image", "prompt": "rain on glass", "negative": "blur", "preset": pid}).json()
    assert same["preset"] == pid and other_steps["preset"] == pid          # settings may differ
    assert new_prompt["preset"] is None and new_negative["preset"] is None
    assert pic["preset"] is None                                            # a video preset, an image job
    assert client.get(f"/api/jobs?preset={pid}").json()["total"] == 2


def test_a_job_moves_to_another_preset_or_to_none(svc, tmp_path):
    client, _ = svc()
    def preset(name, kind="video"):
        return client.post("/api/presets", json={"name": name, "kind": kind, "params": {"prompt": name}}).json()
    a, b, pic = preset("a"), preset("b"), preset("pic", "image")
    client.put(f"/api/presets/{b['id']}", json={"params": dict(b["params"], prompt="b2")})   # b is at version 2
    job = _post(client, {"prompt": "a", "seconds": 1, "preset": a["id"]}).json()
    _wait(client, job["id"], {"done"})
    url = f"/api/jobs/{job['id']}/preset"
    moved = client.put(url, json={"preset": b["id"]}).json()
    assert (moved["preset"], moved["preset_version"]) == (b["id"], 2)
    assert json.loads((tmp_path / "jobs" / job["id"] / "job.json").read_text())["preset"] == b["id"]
    assert client.get(f"/api/jobs?preset={a['id']}").json()["total"] == 0
    assert client.get(f"/api/jobs?preset={b['id']}&version=2").json()["total"] == 1
    made = {p["name"]: p["made"] for p in client.get("/api/presets").json()["presets"]}
    assert made == {"a": 0, "b": 1, "pic": 0}
    client.put(f"/api/presets/{b['id']}", json={"params": dict(b["params"], prompt="b3")})
    assert client.put(url, json={"preset": b["id"]}).json()["preset_version"] == 2      # already there
    assert client.put(url, json={"preset": pic["id"]}).status_code == 400              # the wrong kind
    assert client.put(url, json={"preset": "0123456789ab"}).status_code == 404
    assert client.put(url, json={"preset": "../x"}).status_code == 400
    assert client.put("/api/jobs/nope/preset", json={"preset": a["id"]}).status_code == 404
    assert client.get(f"/api/jobs/{job['id']}").json()["preset"] == b["id"]              # refusals changed nothing
    none = client.put(url, json={"preset": ""}).json()
    assert none["preset"] is None and none["preset_version"] is None
    assert client.get(f"/api/jobs?preset={b['id']}").json()["total"] == 0
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "done"


def test_the_page_can_move_a_result_and_warns_when_the_prompt_leaves_the_preset():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ("data-move", '"/preset"', "function strayed()", "will not be filed under it"):
        assert part in page, part


def test_the_page_is_built_for_a_phone_and_long_lists():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ("viewport-fit=cover", 'id="totop"', "data-top", 'id="pager-top"', 'id="pages-top"',
                 'id="tabbar"', 'data-tab="content"', "safe-area-inset-bottom", "font-size: 16px",
                 'data-act="share"', "navigator.share", "function shrink(", "function dropText("):
        assert part in page, part
    # the pickers stay plain file inputs for pictures, so a phone offers its library, camera and files
    assert page.count('type="file"') == 4 and "capture=" not in page         # first, last, enhance, a sequence's first
    assert page.count('accept="image/png,image/jpeg,image/webp,image/gif"') == 4


def _fake_done(store, jid, kind, seconds, started, **params):
    base = {"prompt": "p", "negative": "", "steps": 40, "width": 1024, "height": 1024, "model": "m"}
    store.save({"id": jid, "kind": kind, "status": "done", "params": dict(base, **params),
                "created": started - 2, "started": started, "finished": started + seconds,
                "seconds_taken": seconds})
    (store.root / jid / ("image.png" if kind == "image" else "clip.mp4")).write_bytes(b"x" * 1000)
    (store.root / jid / "first.png").write_bytes(b"y" * 10)


def test_stats_group_times_and_split_the_storage(tmp_path):
    store, presets = vs.Store(tmp_path / "jobs"), vs.Presets(tmp_path / "presets")
    t = 1_800_000_000.0
    _fake_done(store, "20261101-000001-aaaaaa", "image", 10.0, t, steps=50)
    _fake_done(store, "20261101-000002-aaaaaa", "image", 14.0, t + 100, steps=50)
    _fake_done(store, "20261101-000003-aaaaaa", "image", 3.0, t + 200, steps=8, turbo=True)
    _fake_done(store, "20261101-000004-aaaaaa", "video", 100.0, t + 300, steps=40, frames=120)   # after pictures
    _fake_done(store, "20261101-000005-aaaaaa", "video", 60.0, t + 500, steps=40, frames=120)
    _fake_done(store, "20261101-000006-aaaaaa", "video", 30.0, t + 700, steps=20, frames=72)
    store.save({"id": "20261101-000007-aaaaaa", "kind": "image", "status": "failed", "params": {"steps": 50},
                "created": t + 800})
    out = vs.job_stats(store, presets, now=t + 1000)
    by = {(r["steps"], r["turbo"]): r for r in out["images"]}
    fifty = by[(50, False)]
    assert (fifty["n"], fifty["mean"], fifty["variance"], fifty["min"], fifty["max"]) == (2, 12.0, 8.0, 10.0, 14.0)
    assert round(fifty["sd"], 2) == 2.83 and fifty["per_step"] == 0.24 and fifty["megapixels"] == 1.05
    assert by[(8, True)]["n"] == 1 and by[(8, True)]["variance"] is None        # one job has no spread
    vids = {(r["frames"], r["steps"]): r for r in out["videos"]}
    assert vids[(120, 40)]["mean"] == 80.0 and vids[(120, 40)]["seconds"] == 5.0 and vids[(72, 20)]["n"] == 1
    assert out["switch"]["video"] == {"n": 1, "seconds": 40.0}                  # 100 s against 60 s without a switch
    st = out["storage"]
    assert (st["video"], st["image"], st["made"]) == (st["bytes"] - st["image"], st["bytes"] - st["video"], 6000)
    assert st["video"] > 3000 and st["image"] > 3000 and st["disk"]["free"] > 0
    assert out["counts"]["image"] == {"done": 3, "failed": 1, "total": 4} and out["counts"]["video"]["done"] == 3
    assert out["success"] == round(6 / 7, 4) and out["last_24h"] == 6
    assert out["render_seconds"] == {"video": 190.0, "image": 27.0} and out["footage_seconds"] == 13.0
    assert out["wait"]["mean"] == 2.0 and sum(d["video"] + d["image"] for d in out["days"]) == 6
    # a deleted job leaves the totals
    store.delete("20261101-000004-aaaaaa")
    assert vs.job_stats(store, presets)["storage"]["made"] == 5000


def test_the_stats_address_answers_empty_and_after_a_job(svc):
    client, _ = svc()
    empty = client.get("/api/stats").json()
    assert empty["storage"]["bytes"] == 0 and empty["images"] == [] and empty["success"] is None
    job = _post(client, {"prompt": "rain", "seconds": 1}).json()
    _wait(client, job["id"], {"done"})
    out = client.get("/api/stats").json()
    assert out["counts"]["video"]["done"] == 1 and len(out["videos"]) == 1 and out["storage"]["video"] > 0


def test_the_page_has_storage_in_the_header_and_a_metrics_page():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('id="store"', 'href="#/metrics"', 'id="metrics"', 'id="mx-tiles"', 'id="mx-images"',
                 'id="mx-videos"', "api/stats", "Variance", 'data-tab="metrics"'):
        assert part in page, part


def test_settings_are_kept_on_the_rig_and_checked(svc, tmp_path):
    client, _ = svc()
    got = client.get("/api/settings").json()
    assert got["settings"] == got["defaults"] and got["settings"]["page_size"] == 30
    assert (got["settings"]["image_steps"], got["settings"]["video_steps"]) == (50, 40)
    out = client.put("/api/settings", json={"page_size": 60, "theme": "dark", "image_negative": "blur"}).json()["settings"]
    assert (out["page_size"], out["theme"], out["image_negative"], out["video_steps"]) == (60, "dark", "blur", 40)
    assert json.loads((tmp_path / "settings.json").read_text())["page_size"] == 60
    assert client.put("/api/settings", json={"loop_clips": True}).json()["settings"]["page_size"] == 60   # the rest stays
    for bad in ({"page_size": 5}, {"page_size": 201}, {"page_size": "30"}, {"page_size": True}, {"theme": "pink"},
                {"video_seconds": 7}, {"shrink_photos": 1}, {"image_negative": "x" * 4001}, {"nope": 1}):
        assert client.put("/api/settings", json=bad).status_code == 400, bad
    assert client.get("/api/settings").json()["settings"]["page_size"] == 60       # a refusal changed nothing
    # a file edited by hand into nonsense falls back, name by name
    (tmp_path / "settings.json").write_text(json.dumps({"page_size": 9999, "theme": "light", "junk": 1}))
    back = client.get("/api/settings").json()["settings"]
    assert (back["page_size"], back["theme"]) == (30, "light")
    (tmp_path / "settings.json").write_text("{")
    assert client.get("/api/settings").json()["settings"]["page_size"] == 30


def test_the_page_has_a_settings_page_that_drives_the_page_size():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('href="#/settings"', 'id="settings"', 'id="set-page_size"', 'id="set-save"', "api/settings",
                 "let PAGE = 30", 'data-tab="settings"', 'data-theme'):
        assert part in page, part
    assert "const PAGE = 50" not in page


def test_the_page_has_a_content_page_and_its_name_leads_home():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('<a id="title" href="#/"', 'href="#/content" data-nav="content"', "#work.solo", 'view === "content"'):
        assert part in page, part


# -- from the second review (2026-11-29) --------------------------------------

def test_the_worker_survives_a_record_that_cannot_be_written(svc, monkeypatch):
    """A full drive made the handler that marks a job failed fail too, and the
    worker thread ended: nothing rendered again until a restart."""
    client, _ = svc()
    real, broken = vs.Store.save, {"on": True}
    def save(self, job):
        if broken["on"] and job.get("status") in ("running", "failed"):
            raise OSError(28, "No space left on device")
        return real(self, job)
    monkeypatch.setattr(vs.Store, "save", save)
    first = _post(client, {"prompt": "a", "seconds": 1}).json()
    stuck = _wait(client, first["id"], {"failed"})
    assert "drive full" in stuck["error"]
    broken["on"] = False
    assert client.get("/healthz").json()["worker"] is True
    second = _post(client, {"prompt": "b", "seconds": 1}).json()
    assert _wait(client, second["id"], {"done"})["status"] == "done"


def test_stop_and_delete_decide_in_one_step(tmp_path):
    store = vs.Store(tmp_path / "jobs")
    base = {"params": {}, "created": 1.0}
    store.save(dict(base, id="20260101-000001-aaaaaa", status="queued"))
    store.save(dict(base, id="20260101-000002-aaaaaa", status="queued"))
    # the worker takes the first before Stop or Delete gets to it
    assert store.claim("20260101-000001-aaaaaa", status="running")
    assert store.cancel_queued("20260101-000001-aaaaaa") is None
    assert store.delete_unless_running("20260101-000001-aaaaaa") == "running"
    assert store.load("20260101-000001-aaaaaa")["status"] == "running"
    assert store.cancel_queued("20260101-000002-aaaaaa")["status"] == "cancelled"
    assert store.claim("20260101-000002-aaaaaa", status="running") is None
    assert store.delete_unless_running("20260101-000002-aaaaaa") == "deleted"
    assert store.delete_unless_running("20260101-000002-aaaaaa") == "missing"


def test_switch_cost_counts_what_ran_before_whatever_became_of_it(tmp_path):
    store, presets = vs.Store(tmp_path / "jobs"), vs.Presets(tmp_path / "presets")
    t = 1_800_000_000.0
    v = dict(steps=40, frames=120, width=672, height=384, model="v")
    _fake_done(store, "20261101-000001-aaaaaa", "video", 100.0, t, **v)            # first on record: neither side
    _fake_done(store, "20261101-000002-aaaaaa", "video", 60.0, t + 200, **v)
    store.save({"id": "20261101-000003-aaaaaa", "kind": "image", "status": "failed", "params": {"model": "i"},
                "created": t + 300, "started": t + 300})                          # a picture that failed still loaded its model
    _fake_done(store, "20261101-000004-aaaaaa", "video", 100.0, t + 400, **v)
    _fake_done(store, "20261101-000005-aaaaaa", "video", 200.0, t + 600, **dict(v, width=1344, height=768))   # another size: no baseline
    _fake_done(store, "20261101-000006-aaaaaa", "video", 90.0, t + 900, **dict(v, model="v2"))                # another model file
    _fake_done(store, "20261101-000007-aaaaaa", "video", 70.0, t + 1100, **dict(v, model="v2"))
    out = vs.job_stats(store, presets, now=t + 2000)
    # 100 s against 60 s after the failed picture, and 90 s against 70 s after the change of model file
    assert out["switch"]["video"] == {"n": 2, "seconds": 30.0} and out["switch"]["image"] is None


@pytest.mark.parametrize("odd", [
    {"params": {"steps": "40", "frames": "120", "width": "672", "height": [1]}},
    {"params": {"steps": [1], "frames": {}}}, {"params": {"steps": 0, "frames": -5}},
    {"created": None, "finished": None}, {"finished": "x"}, {"finished": 1e30}, {"started": "soon"},
    {"seconds_taken": float("nan")}, {"seconds_taken": float("inf")}, {"seconds_taken": "12"}, {"preset": ["x"]},
])
def test_stats_survive_an_odd_job_record(svc, tmp_path, odd):
    client, _ = svc()
    job = {"id": "20261101-000001-aaaaaa", "kind": "video", "status": "done", "created": 1.8e9, "started": 1.8e9,
           "finished": 1.8e9 + 5, "seconds_taken": 5.0, "params": {"steps": 40, "frames": 120, "width": 672, "height": 384}}
    job.update({k: v for k, v in odd.items() if k != "params"})
    job["params"] = dict(job["params"], **odd.get("params", {}))
    d = tmp_path / "jobs" / job["id"]
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps(job))
    client, _ = svc()                                           # read it as a start would
    assert client.get("/api/stats").status_code == 200
    assert client.get("/api/jobs").status_code == 200


def test_a_preset_file_of_the_wrong_shape_is_left_out(svc, tmp_path):
    client, _ = svc()
    good = client.post("/api/presets", json={"name": "ok", "kind": "video", "params": {"prompt": "p"}}).json()
    for i, body in enumerate(({}, {"id": "x"}, [], {"id": "%012x", "name": "n", "kind": "video", "params": {}, "version": "2"},
                              {"id": "%012x", "name": 5, "kind": "video", "params": {}},
                              {"id": "%012x", "name": "n", "kind": "audio", "params": {}})):
        pid = "%012x" % (i + 1)
        (tmp_path / "presets" / f"{pid}.json").write_text(json.dumps(body).replace("%012x", pid))
        assert client.get(f"/api/presets/{pid}").status_code == 404
        assert client.put(f"/api/presets/{pid}", json={"name": "a"}).status_code == 404
    assert [p["id"] for p in client.get("/api/presets").json()["presets"]] == [good["id"]]
    assert client.get("/api/stats").status_code == 200
    (tmp_path / "presets" / "0000000000aa.json").write_text(json.dumps(
        {"id": "0000000000aa", "name": "n", "kind": "video", "params": {"prompt": 7, "negative": None}}))
    assert _post(client, {"prompt": "7", "seconds": 1, "preset": "0000000000aa"}).status_code == 201


def test_bad_bodies_are_refused_not_crashed_on(svc):
    client, _ = svc()
    job = _post(client, {"prompt": "p", "seconds": 1, "preset": "0123456789ab"}).json()
    url = f"/api/jobs/{job['id']}/preset"
    for body in ({}, [], 3, "x", {"other": 1}):
        assert client.put(url, json=body).status_code == 400, body
    for body in ([], 3, "x", {"video_seconds": 5.0}, {"page_size": 30.0}):
        assert client.put("/api/settings", json=body).status_code == 400, body
    for body in ({"name": {"a": 1}, "kind": "video", "params": {"prompt": "p"}},
                 {"name": "n", "description": 5, "kind": "video", "params": {"prompt": "p"}}):
        assert client.post("/api/presets", json=body).status_code == 400, body
    assert client.post("/api/jobs", data={"params": "[" * 100000}).status_code == 400
    assert client.delete(f"/api/jobs/{job['id']}%0A").status_code == 404
    assert client.get("/api/jobs/" + job["id"]).status_code == 200


def test_made_counts_what_finished(svc):
    client, _ = svc(fail="render")
    one = client.post("/api/presets", json={"name": "p", "kind": "video", "params": {"prompt": "p"}}).json()
    job = _post(client, {"prompt": "p", "seconds": 1, "preset": one["id"]}).json()
    _wait(client, job["id"], {"failed"})
    assert client.get("/api/presets").json()["presets"][0]["made"] == 0
    assert client.get(f"/api/presets/{one['id']}").json()["made_by_version"] == {}
    assert client.get(f"/api/jobs?preset={one['id']}").json()["total"] == 1      # still listed on its page


def test_an_engine_that_forgot_the_job_fails_it(svc, monkeypatch):
    client, engine = svc(hang=True)
    engine.knows = lambda prompt_id: False
    clock = {"t": time.time()}
    def fast():
        clock["t"] += 0.7
        return clock["t"]
    # A stand-in for the service's own time module only: patching time.sleep
    # itself would reach every thread in the process, this test's poll included.
    fake = types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")})
    fake.sleep, fake.time = (lambda s: None), fast
    monkeypatch.setattr(vs, "time", fake)
    job = _post(client, {"prompt": "p", "seconds": 1}).json()
    out = _wait(client, job["id"], {"failed", "done"})
    assert out["status"] == "failed" and "lost this job" in out["error"]


def test_stopping_the_worker_ends_a_hung_render_and_leaves_it_for_recovery(svc):
    client, engine = svc(hang=True)
    job = _post(client, {"prompt": "p", "seconds": 1}).json()
    _wait(client, job["id"], {"running"})
    worker = client.app.state.worker
    start = time.time()
    assert worker.stop(timeout=10)
    assert time.time() - start < 5 and engine.interrupted >= 1
    # not failed or cancelled by a stop: the next start's recover() decides
    assert client.app.state.store.load(job["id"])["status"] == "running"
    worker.recover()
    assert client.app.state.store.load(job["id"])["status"] == "failed"


def test_the_feed_is_ordered_by_when_a_job_was_made(tmp_path):
    store = vs.Store(tmp_path / "jobs")
    # 02:30 before the clocks go back, then 02:00 after: the later job has the smaller id
    store.save({"id": "20261025-023000-aaaaaa", "status": "done", "params": {}, "created": 1000.0})
    store.save({"id": "20261025-020000-aaaaaa", "status": "done", "params": {}, "created": 2800.0})
    assert [j["id"] for j in store.all()] == ["20261025-020000-aaaaaa", "20261025-023000-aaaaaa"]


def test_the_picture_boxes_still_open_the_picker():
    """The guard that stops a caption tap from pressing Remove also swallowed the
    click that opens the file picker: no picture could be chosen (2026-11-29)."""
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert 'if (e.target !== input && !e.target.closest(".drop")) e.preventDefault();' in page


# -- enhancement: LTX-2.5 with the CQ enhancer LoRAs, over a finished result ----

from video import enhance as en  # noqa: E402

# The files of the default base (Lightricks' own dev model, with its distilled LoRA) and the enhancer.
ENH = {"models": ["ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors"],
       "text_encoders": ["gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"],
       "vaes": ["ltx-2.5-video-vae-conv-bf16.safetensors", "ltx25_uncensored_video_vae.safetensors"],
       "loras": ["ltx-2.5-22b-distilled-lora-450-bf16.safetensors", "ltx2.5-CQ-enhancer-lora-V2.safetensors",
                 "ltx2.5-CQ-enhancer-lora-for-images-rank128.safetensors"]}


def _with_enhancer(engine, parts=ENH):
    engine.enhance_parts = lambda: parts
    return engine


@pytest.mark.parametrize("kind,size,want", [
    ("video", (672, 384), (1344, 768)), ("video", (960, 544), (1184, 672)), ("video", (1344, 768), (1344, 768)),
    ("video", (384, 672), (768, 1344)), ("video", (640, 640), (704, 704)), ("video", (544, 960), (672, 1184)),
    ("image", (1328, 1328), (1920, 1920)), ("image", (1664, 928), (1952, 1088)), ("image", (832, 1088), (1472, 1920)),
])
def test_an_enhancement_keeps_the_shape_and_never_shrinks(kind, size, want):
    w, h = en.target_size(kind, *size)
    assert (w, h) == want
    assert w % 32 == 0 and h % 32 == 0 and w >= size[0] and h >= size[1]
    assert abs((w / h) / (size[0] / size[1]) - 1) < 0.03


def test_the_enhancement_graph_feeds_the_original_in_frame_for_frame():
    names = dict(model="m", text_encoder="t", vae="v", distill_lora="d", lora="l")
    g = en.build("video", "src.mp4", {"width": 1344, "height": 768, "frames": 124, "seed": 7}, **names)
    assert en.model_frames(124) == 129 and g["latent"]["inputs"]["length"] == 129
    assert g["hold"]["inputs"]["amount"] == 5 and g["held"]["inputs"]["batch_index"] == 123
    assert g["guide"]["inputs"]["image"] == ["padded", 0] and g["cut"]["inputs"]["length"] == 124
    assert g["guide"]["inputs"]["iclora_parameters"] == ["icp", 0] and g["icp"]["inputs"]["iclora_model"] == ["lora", 0]
    assert g["video"]["inputs"] == {"images": ["cut", 0], "audio": ["pixels", 1], "fps": 24.0}   # its own sound, its own rate
    assert g["cond"]["inputs"]["frame_rate"] == 30.0 and g["pos"]["inputs"]["text"] == ""
    assert (g["distill"]["inputs"]["strength_model"], g["lora"]["inputs"]["strength_model"]) == (0.5, 1.0)
    assert g["lora"]["inputs"]["model"] == ["distill", 0]
    merged = en.build("video", "src.mp4", {"width": 1344, "height": 768, "frames": 124, "seed": 7},
                      model="m", text_encoder="t", vae="v", lora="l")           # a base with the distilled LoRA merged in
    assert "distill" not in merged and merged["lora"]["inputs"]["model"] == ["unet", 0]
    assert g["sigmas"]["inputs"]["sigmas"].count(",") == en.STEPS and g["guider"]["inputs"]["cfg"] == 1.0
    assert g["save"]["class_type"] == "SaveVideo"
    exact = en.build("video", "src.mp4", {"width": 704, "height": 704, "frames": 121, "seed": 7}, **names)
    assert "hold" not in exact and exact["video"]["inputs"]["images"] == ["frames", 0]
    pic = en.build("image", "src.png", {"width": 1920, "height": 1920, "seed": 7}, **names)
    assert pic["pixels"]["class_type"] == "LoadImage" and pic["latent"]["inputs"]["length"] == 1
    assert pic["save"]["class_type"] == "SaveImage" and "video" not in pic and "hold" not in pic
    for graph in (g, exact, pic):                               # every link points at a node that is there
        for node in graph.values():
            for v in node["inputs"].values():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                    assert v[0] in graph, v


def test_a_result_is_enhanced_as_a_job_of_its_own_and_stays_as_it_was(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    assert client.get("/api/config").json()["enhance"]["video"] == {"ready": True, "missing": []}
    src = _post(client, {"prompt": "rain", "seconds": 5}).json()
    src = _wait(client, src["id"], {"done"})
    before = (tmp_path / "jobs" / src["id"] / "clip.mp4").read_bytes()
    made = client.post(f"/api/jobs/{src['id']}/enhance")
    assert made.status_code == 201
    kid = made.json()
    assert kid["enhances"] == src["id"] and kid["kind"] == "video" and kid["params"]["frames"] == src["params"]["frames"]
    assert (kid["params"]["width"], kid["params"]["height"]) == en.target_size("video", src["params"]["width"], src["params"]["height"])
    kid = _wait(client, kid["id"], {"done"})
    graph = engine.graphs[-1]
    assert graph["src"]["class_type"] == "LoadVideo" and graph["lora"]["inputs"]["lora_name"] == ENH["loras"][1]
    assert (f"clip.mp4", f"beast-video-{kid['id']}-source.mp4") in engine.uploaded
    assert (tmp_path / "jobs" / src["id"] / "clip.mp4").read_bytes() == before       # the original is untouched
    assert (tmp_path / "jobs" / kid["id"] / "clip.mp4").is_file()
    # the feed shows the original, carrying its enhancement; the enhancement is no result of its own
    feed = client.get("/api/jobs?limit=10").json()
    assert feed["total"] == 1 and feed["counts"] == {"video": 1, "image": 0}
    assert [k["id"] for k in feed["jobs"][0]["enhanced"]] == [kid["id"]] and feed["jobs"][0]["enhanced"][0]["video"]
    assert client.get(f"/api/jobs/{src['id']}").json()["enhanced"][0]["status"] == "done"
    assert client.get("/api/jobs?kind=video&q=rain").json()["total"] == 1
    stats = client.get("/api/stats").json()
    assert stats["counts"]["video"]["total"] == 1 and stats["enhanced"]["video"]["n"] == 1
    assert stats["enhanced"]["video"]["bytes"] > 0 and len(stats["videos"]) == 1 and stats["enhanced"]["video"]["rows"][0]["n"] == 1
    # an enhancement is not enhanced again; a second one of the original is allowed once the first is done
    assert client.post(f"/api/jobs/{kid['id']}/enhance").status_code == 400
    assert client.post(f"/api/jobs/{src['id']}/enhance").status_code == 201
    assert client.post("/api/jobs/20260101-000000-abcdef/enhance").status_code == 404


def test_removing_an_enhancement_leaves_the_original_and_removing_the_original_takes_both(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    src = _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    kid = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    assert engine.graphs[-1]["pixels"]["class_type"] == "LoadImage"
    assert engine.graphs[-1]["lora"]["inputs"]["lora_name"] == ENH["loras"][2]
    assert client.delete(f"/api/jobs/{kid['id']}").status_code == 200
    assert client.get(f"/api/jobs/{src['id']}").json()["enhanced"] == []
    assert (tmp_path / "jobs" / src["id"] / "image.png").is_file()
    kid2 = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    assert client.delete(f"/api/jobs/{src['id']}").status_code == 200
    assert not (tmp_path / "jobs" / kid2["id"]).exists() and client.get("/api/stats").json()["storage"]["bytes"] == 0


def test_enhancement_is_refused_plainly_when_it_cannot_run(svc):
    client, engine = svc()
    src = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    assert client.get("/api/config").json()["enhance"]["video"]["ready"] is False      # no enhancer files
    r = client.post(f"/api/jobs/{src['id']}/enhance")
    assert r.status_code == 503 and "not set up" in r.json()["detail"]
    _with_enhancer(engine, dict(ENH, loras=ENH["loras"][:2]))                           # the picture LoRA is missing
    state = client.get("/api/config").json()["enhance"]
    assert state["video"]["ready"] and state["image"]["missing"] == [ENH["loras"][2]]
    engine.hang = True
    first = client.post(f"/api/jobs/{src['id']}/enhance")
    assert first.status_code == 201
    assert client.post(f"/api/jobs/{src['id']}/enhance").status_code == 409            # one at a time
    _wait(client, first.json()["id"], {"running"})
    assert client.delete(f"/api/jobs/{src['id']}").status_code == 409                   # not under a render
    client.post(f"/api/jobs/{first.json()['id']}/cancel")
    _wait(client, first.json()["id"], {"cancelled"})
    waiting = _post(client, {"prompt": "later", "seconds": 1}).json()
    assert client.post(f"/api/jobs/{waiting['id']}/enhance").status_code == 409         # not finished yet


def test_the_enhancers_base_model_is_not_offered_as_a_video_model():
    assert not vs.usable_model("ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors")
    assert not vs.usable_model("ltx25_uncensored_v1.1-fp8_scaled.safetensors")
    assert vs.usable_model("s3_w4a8.safetensors")


def test_the_page_can_enhance_and_switch_between_versions():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('data-act="enhance"', 'data-act="ver"', 'data-act="edel"', 'data-act="estop"', "/enhance", "showEnh",
                 "function shownFile(", 'id="mx-enh"'):
        assert part in page, part


def test_the_settings_choose_which_base_an_enhancement_runs_on(svc):
    client, engine = svc()
    merged = {"models": ["ltx25_uncensored_v1.1-fp8_scaled.safetensors"],
              "text_encoders": ["gemma4_12b_ltx25_uncensored-int8.safetensors"]}
    _with_enhancer(engine, {k: ENH[k] + merged.get(k, []) for k in ENH})
    state = client.get("/api/config").json()["enhance"]
    both = {"video": True, "image": True}
    assert state["base"] == "official" and state["bases"] == {"uncensored": both, "official": both}
    src = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    a = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    g = engine.graphs[-1]
    assert a["params"]["base"] == "official" and g["unet"]["inputs"]["unet_name"] == ENH["models"][0]
    assert g["distill"]["inputs"] == {"model": ["unet", 0], "lora_name": ENH["loras"][0], "strength_model": 0.5}
    assert g["clip"]["inputs"]["clip_name"] == ENH["text_encoders"][0]
    assert client.put("/api/settings", json={"enhance_base": "uncensored"}).status_code == 200
    b = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    g = engine.graphs[-1]
    # the merged build has its distilled LoRA baked in: none is stacked on it
    assert b["params"]["base"] == "uncensored" and "distill" not in g and g["lora"]["inputs"]["model"] == ["unet", 0]
    assert g["unet"]["inputs"]["unet_name"] == merged["models"][0] and g["clip"]["inputs"]["clip_name"] == merged["text_encoders"][0]
    # a base whose files are not there is refused, and says what is missing
    _with_enhancer(engine)
    r = client.post(f"/api/jobs/{src['id']}/enhance")
    assert r.status_code == 503 and merged["models"][0] in r.json()["detail"]
    assert client.get("/api/config").json()["enhance"]["bases"] == {"official": both, "uncensored": {"video": False, "image": False}}
    assert client.put("/api/settings", json={"enhance_base": "other"}).status_code == 400


def test_an_enhancement_on_an_unknown_base_is_refused_not_swapped(svc):
    """A base the server does not have is an error, never another model; a
    record from before bases existed (none named) meant the only one then."""
    client, _ = svc()
    worker = client.app.state.worker
    job = {"id": "x", "enhances": "y", "params": {}}
    assert worker._enhance_base(job) == "uncensored"
    for name in ("official", "uncensored"):
        assert worker._enhance_base(dict(job, params={"base": name})) == name
    with pytest.raises(vs.EngineError, match="unknown enhance base 'turbo'"):
        worker._enhance_base(dict(job, params={"base": "turbo"}))


def test_the_engine_lets_go_of_one_family_of_models_before_the_next(svc):
    """Four model families held in RAM at once froze the rig (2026-11-28)."""
    client, engine = svc()
    _with_enhancer(engine)
    engine.released = 0
    engine.release = lambda: setattr(engine, "released", engine.released + 1)
    a = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    _wait(client, _post(client, {"prompt": "more rain", "seconds": 1}).json()["id"], {"done"})
    assert engine.released == 1                                  # the first load; the same model again costs nothing
    _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    assert engine.released == 2                                  # video to image
    _wait(client, client.post(f"/api/jobs/{a['id']}/enhance").json()["id"], {"done"})
    assert engine.released == 3                                  # image to the enhancer
    _wait(client, client.post(f"/api/jobs/{a['id']}/enhance").json()["id"], {"done"})
    assert engine.released == 3
    _wait(client, _post(client, {"prompt": "rain again", "seconds": 1}).json()["id"], {"done"})
    assert engine.released == 4


# -- from the review of the enhancement work ---------------------------------

def test_an_enhancement_never_outlives_or_misrepresents_its_original(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    one = client.post("/api/presets", json={"name": "p", "kind": "video", "params": {"prompt": "rain"}}).json()
    src = _wait(client, _post(client, {"prompt": "rain", "seconds": 1, "preset": one["id"]}).json()["id"], {"done"})
    kid = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    # not filed under a preset, not counted as one of its results
    assert client.put(f"/api/jobs/{kid['id']}/preset", json={"preset": one["id"]}).status_code == 400
    listed = client.get("/api/presets").json()["presets"][0]
    assert listed["made"] == 1 and listed["newest"]["id"] == src["id"]
    assert client.get(f"/api/presets/{one['id']}").json()["made_by_version"] == {"1": 1}
    # the average size of a result leaves the enhanced version out
    st = client.get("/api/stats").json()["storage"]
    assert st["results"]["video"] == (tmp_path / "jobs" / src["id"] / "clip.mp4").stat().st_size < st["made"]
    # a try that came to nothing is cleared by the next one
    engine.fail = "render"
    bad = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"failed"})
    engine.fail = None
    again = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    kids = [k["id"] for k in client.get(f"/api/jobs/{src['id']}").json()["enhanced"]]
    assert kids == [again["id"], kid["id"]] and not (tmp_path / "jobs" / bad["id"]).exists()
    # an enhancement waiting its turn can be stopped, and goes with its original
    engine.hang = True
    blocker = _post(client, {"prompt": "long", "seconds": 1}).json()
    _wait(client, blocker["id"], {"running"})
    waiting = client.post(f"/api/jobs/{src['id']}/enhance").json()
    assert client.post(f"/api/jobs/{waiting['id']}/cancel").json()["status"] == "cancelled"
    assert client.delete(f"/api/jobs/{src['id']}").status_code == 200
    for gone in (src["id"], kid["id"], again["id"], waiting["id"]):
        assert not (tmp_path / "jobs" / gone).exists(), gone


def test_an_enhancement_left_without_its_original_is_swept_at_start(tmp_path):
    store = vs.Store(tmp_path / "jobs")
    store.save({"id": "20261101-000001-aaaaaa", "status": "done", "params": {}, "created": 1.0})
    store.save({"id": "20261101-000002-aaaaaa", "status": "done", "params": {}, "created": 2.0,
                "enhances": "20261101-000001-aaaaaa"})
    store.save({"id": "20261101-000003-aaaaaa", "status": "failed", "params": {}, "created": 3.0,
                "enhances": "20261101-999999-ffffff"})                      # its original is gone
    vs.Worker(vs.Settings(), store, FakeEngine()).recover()
    assert sorted(j["id"] for j in store.all()) == ["20261101-000001-aaaaaa", "20261101-000002-aaaaaa"]
    # and the cascade decides in one step: a rendering enhancement holds the original
    store.update("20261101-000002-aaaaaa", status="running")
    assert store.delete_with_enhancements("20261101-000001-aaaaaa") == "running" and len(store.all()) == 2
    store.update("20261101-000002-aaaaaa", status="done")
    assert store.delete_with_enhancements("20261101-000001-aaaaaa") == "deleted" and store.all() == []


@pytest.mark.parametrize("kind", ["image", "video"])
def test_an_enhancement_of_an_odd_sized_source_never_shrinks_a_side(kind):
    # 263 x 1920 once gave 256 x 1920: the side that is not the anchor was
    # rounded to the nearest 32, below the source.
    w, h = en.target_size(kind, 263, 1920)
    assert w >= 263 and h >= 1920 and w % 32 == 0 and h % 32 == 0
    for side in (None,) + (en.IMAGE_SIDES if kind == "image" else en.VIDEO_SIDES):
        for sw in range(200, 2100, 37):
            for sh in range(200, 2100, 53):
                W, H = en.target_size(kind, sw, sh, side)
                assert W >= sw and H >= sh and W % 32 == 0 and H % 32 == 0, (kind, sw, sh, side, W, H)


def test_enhancement_sizes_hold_for_every_size_a_job_can_have():
    for kind, sizes, cap in (("video", [(w, h) for w in range(256, 1537, 32) for h in range(256, 1537, 32) if w * h <= 1344 * 768], en.VIDEO_MAX_PIXELS),
                             ("image", [(w, h) for w in range(512, 2049, 64) for h in range(512, 2049, 64)], en.IMAGE_MAX_PIXELS)):
        for w, h in sizes:
            W, H = en.target_size(kind, w, h)
            assert W % 32 == 0 and H % 32 == 0 and W >= w and H >= h, (kind, w, h, W, H)
            assert W * H <= max(cap, w * h), (kind, w, h, W, H)
            assert abs((W / H) / (w / h) - 1) < 0.07, (kind, w, h, W, H)
    assert en.target_size("video", 256, 1504)[0] * en.target_size("video", 256, 1504)[1] <= en.VIDEO_MAX_PIXELS
    for frames in range(1, 401):
        n = en.model_frames(frames)
        assert n >= frames and (n - 1) % 8 == 0 and n - frames < 8
        g = en.build("video", "s.mp4", {"width": 704, "height": 704, "frames": frames, "seed": 1},
                     model="m", text_encoder="t", vae="v", lora="l")
        if n > frames:
            assert (g["held"]["inputs"]["batch_index"], g["hold"]["inputs"]["amount"], g["cut"]["inputs"]["length"]) == (frames - 1, n - frames, frames)
        else:
            assert "hold" not in g


def test_a_job_that_fails_before_it_reaches_the_engine_costs_the_loaded_model_nothing(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    engine.released = 0
    engine.release = lambda: setattr(engine, "released", engine.released + 1)
    src = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    assert engine.released == 1
    (tmp_path / "jobs" / src["id"] / "clip.mp4").unlink()                  # nothing to enhance from
    bad = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"failed"})
    assert "original is gone" in bad["error"] and engine.released == 1
    _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    assert engine.released == 1                                              # the video model was never let go


def test_a_card_names_the_model_that_made_it():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert "function modelName(" in page and "modelTag(p.model" in page and "modelTag(k.params.model" in page
    import shutil
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    import re, subprocess
    fn = re.search(r"function modelName\(file\) \{.*?\n\}", page, re.S).group(0)
    names = ["s3_w4a8.safetensors", "s3_raw_int8.safetensors", "qwen-image-2.1-step90000-BF16/diffusion_pytorch_model.safetensors",
             "qwen-image-2.1-step90000-FP8-comfy.safetensors", "ltx25_uncensored_v1.1-fp8_scaled.safetensors",
             "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors", "something_else.safetensors", ""]
    got = json.loads(subprocess.run([node, "-e", fn + f"console.log(JSON.stringify({json.dumps(names)}.map(modelName)))"],
                                    capture_output=True, text=True, check=True).stdout)
    assert got == ["Sulphur-3", "Sulphur-3 raw", "Qwen-Image 2.1 Omni", "Qwen-Image 2.1 Omni", "LTX-2.5 uncensored v1.1", "LTX-2.5",
                   "something_else", ""]


def test_a_result_is_archived_out_of_sight_and_brought_back(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    one = client.post("/api/presets", json={"name": "p", "kind": "video", "params": {"prompt": "rain"}}).json()
    a = _wait(client, _post(client, {"prompt": "rain", "seconds": 1, "preset": one["id"]}).json()["id"], {"done"})
    b = _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    kid = _wait(client, client.post(f"/api/jobs/{a['id']}/enhance").json()["id"], {"done"})
    put = client.put(f"/api/jobs/{a['id']}/archive", json={"archived": True})
    assert put.status_code == 200 and put.json()["archived"] and put.json()["enhanced"][0]["id"] == kid["id"]
    feed = client.get("/api/jobs?limit=10").json()
    assert [j["id"] for j in feed["jobs"]] == [b["id"]] and feed["counts"] == {"video": 0, "image": 1} and feed["archived"] == 1
    assert client.get("/api/jobs?q=rain").json()["total"] == 0 and client.get(f"/api/jobs?preset={one['id']}").json()["total"] == 0
    assert client.get("/api/presets").json()["presets"][0]["made"] == 0
    away = client.get("/api/jobs?archived=1&limit=10").json()
    assert [j["id"] for j in away["jobs"]] == [a["id"]] and away["counts"] == {"video": 1, "image": 0}
    assert away["jobs"][0]["enhanced"][0]["id"] == kid["id"]                    # its enhanced version goes with it
    assert client.get("/api/jobs?archived=1&kind=image").json()["total"] == 0 and client.get("/api/jobs?archived=1&q=rain").json()["total"] == 1
    for f in ("clip.mp4", "job.json"):
        assert (tmp_path / "jobs" / a["id"] / f).is_file()                      # nothing was deleted
    stats = client.get("/api/stats").json()
    assert stats["archived"]["n"] == 1 and stats["archived"]["bytes"] > 0 and stats["counts"]["video"]["total"] == 1
    assert json.loads((tmp_path / "jobs" / a["id"] / "job.json").read_text())["archived"]
    back = client.put(f"/api/jobs/{a['id']}/archive", json={"archived": False}).json()
    assert back["archived"] is None and client.get("/api/jobs").json()["total"] == 2
    assert client.get("/api/presets").json()["presets"][0]["made"] == 1
    # refusals
    for body in ({}, {"archived": 1}, [], {"archived": "yes"}):
        assert client.put(f"/api/jobs/{a['id']}/archive", json=body).status_code == 400, body
    assert client.put(f"/api/jobs/{kid['id']}/archive", json={"archived": True}).status_code == 400
    assert client.put("/api/jobs/20260101-000000-abcdef/archive", json={"archived": True}).status_code == 404
    engine.hang = True
    live = _post(client, {"prompt": "long", "seconds": 1}).json()
    assert client.put(f"/api/jobs/{live['id']}/archive", json={"archived": True}).status_code == 409
    # an archived result can still be deleted, with its enhanced version
    client.put(f"/api/jobs/{a['id']}/archive", json={"archived": True})
    assert client.delete(f"/api/jobs/{a['id']}").status_code == 200 and not (tmp_path / "jobs" / kid["id"]).exists()


def test_the_page_has_an_archive_and_tools_on_each_card():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('href="#/archive"', 'data-act="archive"', '"/archive"', "&archived=1", 'class="tools"', "ebadge"):
        assert part in page, part


# -- tuning an enhancement -----------------------------------------------------

def test_the_schedule_keeps_its_shape_at_any_step_count():
    assert en.sigmas_for(8) == en.SIGMAS
    for steps in range(en.MIN_STEPS, en.MAX_STEPS + 1):
        vals = [float(x) for x in en.sigmas_for(steps).split(",")]
        assert len(vals) == steps + 1 and vals[0] == 1.0 and vals[-1] == 0.0
        assert all(a >= b for a, b in zip(vals, vals[1:])), steps           # never climbs back


def test_an_enhancement_is_made_the_way_the_settings_or_the_request_say(svc):
    client, engine = svc()
    _with_enhancer(engine)
    src = _wait(client, _post(client, {"prompt": "rain on glass", "seconds": 1}).json()["id"], {"done"})
    # 1. the settings' own values: the workflow's
    a = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    g = engine.graphs[-1]
    assert (a["params"]["strength"], a["params"]["fidelity"], a["params"]["steps"], a["params"]["sampler"]) == (1.0, 1.0, 8, "euler_ancestral")
    assert g["lora"]["inputs"]["strength_model"] == 1.0 and g["guide"]["inputs"]["strength"] == 1.0
    assert g["sigmas"]["inputs"]["sigmas"] == en.SIGMAS and g["pos"]["inputs"]["text"] == ""
    assert g["vae"]["inputs"]["vae_name"] == ENH["vaes"][0]
    # 2. once, differently: the request names what to change and the settings stay as they were
    b = client.post(f"/api/jobs/{src['id']}/enhance", json={
        "enhance_strength": 0.6, "enhance_fidelity": 0.8, "enhance_steps": 12, "enhance_sampler": "euler",
        "enhance_decoder": "crisp", "enhance_prompt": True, "enhance_video_side": 544})
    assert b.status_code == 201
    b = _wait(client, b.json()["id"], {"done"})
    g = engine.graphs[-1]
    assert g["lora"]["inputs"]["strength_model"] == 0.6 and g["guide"]["inputs"]["strength"] == 0.8
    assert g["sigmas"]["inputs"]["sigmas"].count(",") == 12 and g["sampler"]["inputs"]["sampler_name"] == "euler"
    assert g["vae"]["inputs"]["vae_name"] == ENH["vaes"][1] and g["pos"]["inputs"]["text"] == "rain on glass"
    assert (b["params"]["decoder"], b["params"]["side"], b["params"]["guide_prompt"]) == ("crisp", 544, "rain on glass")
    assert (b["params"]["width"], b["params"]["height"]) == en.target_size("video", src["params"]["width"], src["params"]["height"], 544)
    assert client.get("/api/settings").json()["settings"]["enhance_strength"] == 1.0
    # 3. the settings changed: the next plain one follows them
    assert client.put("/api/settings", json={"enhance_strength": 0.75, "enhance_steps": 6}).status_code == 200
    c = _wait(client, client.post(f"/api/jobs/{src['id']}/enhance").json()["id"], {"done"})
    assert (c["params"]["strength"], c["params"]["steps"]) == (0.75, 6)
    # refusals
    for body in ({"enhance_strength": 5}, {"enhance_steps": 99}, {"enhance_sampler": "lcm"}, {"enhance_fidelity": "high"},
                 {"page_size": 50}, {"enhance_video_side": 800}, [1], "x"):
        assert client.post(f"/api/jobs/{src['id']}/enhance", json=body).status_code == 400, body
    for bad in ({"enhance_strength": True}, {"enhance_fidelity": 0.1}, {"enhance_strength": "1"}):
        assert client.put("/api/settings", json=bad).status_code == 400, bad
    for raw in ('{"enhance_strength": NaN}', '{"enhance_strength": 1e999}', '{"enhance_strength": 1' + "0" * 400 + "}"):
        r = client.put("/api/settings", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code in (400, 422), raw[:40]                           # refused, never a crash
    # a decoder or base that is not on the rig is refused by name
    _with_enhancer(engine, dict(ENH, vaes=ENH["vaes"][:1]))
    r = client.post(f"/api/jobs/{src['id']}/enhance", json={"enhance_decoder": "crisp"})
    assert r.status_code == 503 and ENH["vaes"][1] in r.json()["detail"]
    r = client.post(f"/api/jobs/{src['id']}/enhance", json={"enhance_base": "uncensored"})
    assert r.status_code == 503 and "ltx25_uncensored" in r.json()["detail"]


def test_a_larger_side_raises_the_ceiling_with_it():
    assert en.target_size("video", 672, 384, 1080) == (1792, 1024)
    assert en.target_size("video", 672, 384, 544) == (896, 512)
    assert en.target_size("image", 1024, 1024, 2560) == (2560, 2560) and en.target_size("image", 1024, 1024, 1280) == (1280, 1280)
    for side in en.VIDEO_SIDES:
        for w, h in ((672, 384), (384, 672), (640, 640), (1344, 768), (256, 1504)):
            W, H = en.target_size("video", w, h, side)
            assert W >= w and H >= h and W % 32 == 0 and H % 32 == 0, (side, w, h, W, H)


def test_the_page_has_a_page_per_result_a_tuning_group_and_switches_versions_in_place():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('id="item"', "#/item/", "function loadItem(", "function detailHtml(", "function showVersion(", "function drawCard(",
                 'id="set-enh"', "function enhControls(", 'data-act="enhance-with"', 'id="enh-pop"', "enhance_fidelity"):
        assert part in page, part
    # switching a version no longer rebuilds the card
    start = page.index('if (act === "ver")')
    assert "jobHtml" not in page[start:start + 120]


def _png(w, h):
    import struct as st, zlib
    raw = b"".join(b"\x00" + b"\x40\x80\xc0" * w for _ in range(h))
    ch = lambda k, d: st.pack(">I", len(d)) + k + d + st.pack(">I", zlib.crc32(k + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", st.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")


def test_a_picture_of_your_own_is_enhanced_like_any_result(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    pic = _png(640, 480)
    r = client.post("/api/enhance", files={"picture": ("holiday  snap.png", pic, "image/png")},
                    data={"options": json.dumps({"enhance_strength": 0.8, "enhance_image_side": 1280})})
    assert r.status_code == 201
    job = r.json()
    assert job["source"] == "upload" and job["status"] == "done" and job["kind"] == "image"
    assert (job["params"]["width"], job["params"]["height"], job["params"]["name"]) == (640, 480, "holiday snap.png")
    assert (tmp_path / "jobs" / job["id"] / "image.png").read_bytes() == pic
    kid = _wait(client, job["enhanced"][0]["id"], {"done"})
    assert kid["params"]["strength"] == 0.8 and (kid["params"]["width"], kid["params"]["height"]) == en.target_size("image", 640, 480, 1280)
    assert engine.graphs[-1]["pixels"]["class_type"] == "LoadImage"
    feed = client.get("/api/jobs?kind=image").json()
    assert feed["total"] == 1 and feed["jobs"][0]["enhanced"][0]["status"] == "done"
    assert client.get("/api/stats").status_code == 200                         # an upload has no time of its own
    assert client.post(f"/api/jobs/{job['id']}/enhance").status_code == 201    # and can be enhanced again
    # refusals leave nothing behind
    before = sorted(p.name for p in (tmp_path / "jobs").iterdir())
    for files, data, code in (({"picture": ("a.jpg", b"\xff\xd8\xff" + b"x" * 100, "image/jpeg")}, {}, 400),
                              ({"picture": ("a.png", _png(32, 32), "image/png")}, {}, 400),
                              ({"picture": ("a.png", pic, "image/png")}, {"options": "[1]"}, 400),
                              ({"picture": ("a.png", pic, "image/png")}, {"options": json.dumps({"enhance_steps": 99})}, 400),
                              ({"picture": ("a.png", pic, "image/png")}, {"options": json.dumps({"page_size": 10})}, 400)):
        assert client.post("/api/enhance", files=files, data=data).status_code == code, (files["picture"][0], data)
    engine.enhance_parts = lambda: dict(ENH, models=[])                          # the enhancer is not set up
    assert client.post("/api/enhance", files={"picture": ("a.png", pic, "image/png")}).status_code == 503
    assert sorted(p.name for p in (tmp_path / "jobs").iterdir()) == before


def test_the_page_has_an_enhance_page_for_a_picture_of_your_own():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('data-enh', 'function pickTab(', 'id="enhance-panel"', 'id="drop-enh"', 'id="file-enh"', '"api/enhance"', 'id="enh-go"'):
        assert part in page, part


def test_an_enhancement_is_refused_only_for_a_file_it_would_need(svc):
    client, engine = svc()
    clip = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    pic = _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    # the picture LoRA is missing: clips still enhance, pictures say what they lack
    _with_enhancer(engine, dict(ENH, loras=ENH["loras"][:2]))
    state = client.get("/api/config").json()["enhance"]
    assert state["bases"]["official"] == {"video": True, "image": False}
    assert client.post(f"/api/jobs/{clip['id']}/enhance").status_code == 201
    r = client.post(f"/api/jobs/{pic['id']}/enhance")
    assert r.status_code == 503 and ENH["loras"][2] in r.json()["detail"]
    # only the crisp decoder is installed: asking for it works, the soft one is named as missing
    _with_enhancer(engine, dict(ENH, vaes=ENH["vaes"][1:]))
    assert client.get("/api/config").json()["enhance"]["decoders"] == {"soft": False, "crisp": True}
    assert client.post(f"/api/jobs/{pic['id']}/enhance", json={"enhance_decoder": "crisp"}).status_code == 201
    _wait(client, client.get(f"/api/jobs/{pic['id']}").json()["enhanced"][0]["id"], {"done"})
    r = client.post(f"/api/jobs/{pic['id']}/enhance")
    assert r.status_code == 503 and ENH["vaes"][0] in r.json()["detail"]


def test_an_upload_is_found_by_name_capped_in_size_and_not_counted_as_made_here(svc):
    client, engine = svc()
    _with_enhancer(engine)
    r = client.post("/api/enhance", files={"picture": ("harbour at dawn.png", _png(640, 480), "image/png")})
    assert r.status_code == 201
    _wait(client, r.json()["enhanced"][0]["id"], {"done"})
    assert client.get("/api/jobs?q=harbour").json()["total"] == 1 and client.get("/api/jobs?q=nothing").json()["total"] == 0
    stats = client.get("/api/stats").json()
    assert stats["counts"]["image"] == {"uploaded": 1, "total": 1} and stats["success"] is None
    big = _png(64, 64)[:16] + __import__("struct").pack(">II", 4096, 4096) + _png(64, 64)[24:]     # a header that claims more
    assert client.post("/api/enhance", files={"picture": ("big.png", big, "image/png")}).status_code == 400


def test_the_page_shows_one_enhanced_tab_and_a_menu_of_versions():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ("function versHtml(", 'data-act="vmenu"', 'id="ver-menu"', "data-pick=", "data-del=", "lastEnh"):
        assert part in page, part
    # one tab stands for the enhanced versions: they are no longer drawn one tab each
    assert "e.all.map((k, i) => '<button type=\"button\" role=\"tab\"" not in page


def test_a_press_inside_the_versions_menu_is_never_taken_for_one_outside():
    """The bin swaps its icon for words on the first press. The event then points
    at an icon that is no longer in the page, the outside-click check took that
    for a click elsewhere and shut the menu: nothing could be deleted from it."""
    page = (REPO / "agents" / "video" / "page.html").read_text()
    start = page.index('$("ver-menu").onclick = async (e) => {')
    assert "e.stopPropagation();" in page[start:start + 700]
    assert "e.target.isConnected && !e.target.closest(\"#ver-menu\")" in page


def test_the_card_is_read_from_nvidia_smi_one_line_at_a_time():
    line = "NVIDIA GeForce RTX 5090, 64, 97, 30212, 32607, 512.33, 575.00, 71, [N/A], 580.95.05"
    g = vs.parse_smi(line)
    assert g == {"name": "NVIDIA GeForce RTX 5090", "temperature": 64.0, "load": 97.0,
                 "vram_used": 30212 * 1048576, "vram_total": 32607 * 1048576, "power": 512.33,
                 "power_limit": 575.0, "fan": 71.0, "clock": None, "driver": "580.95.05"}
    for bad in ("", "No devices were found", "a, b", "NVIDIA-SMI has failed because it couldn't communicate"):
        assert vs.parse_smi(bad) is None, bad
    assert vs.parse_smi("X, nan, inf, [N/A], [N/A], [N/A], [N/A], [N/A], [N/A], [N/A]")["temperature"] is None


def test_the_rig_readout_is_served_and_read_once_for_many_askers(svc, tmp_path, monkeypatch):
    calls = []

    def gpu():
        calls.append(1)
        return vs.parse_smi("RTX 5090, 51, 3, 900, 32607, 38.1, 575, 30, 210, 580.1")
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    app = vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False, rig=vs.Rig(fresh=60, gpu=gpu))
    client = TestClient(app)
    a, b = client.get("/api/rig").json(), client.get("/api/rig").json()
    assert a == b and len(calls) == 1
    assert a["gpu"]["temperature"] == 51 and a["gpu"]["vram_total"] == 32607 * 1048576
    assert set(a["system"]) == {"ram_total", "ram_free", "load", "cpus"}
    # a rig with no nvidia-smi still answers: the page falls back to what the engine knows
    none = TestClient(vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False, rig=vs.Rig(gpu=lambda: None)))
    assert none.get("/api/rig").json()["gpu"] is None


def test_a_missing_or_failing_nvidia_smi_is_no_card_not_an_error(monkeypatch):
    def gone(*a, **k):
        raise FileNotFoundError("nvidia-smi")
    monkeypatch.setattr(vs.subprocess, "Popen", gone)
    assert vs._read_gpu() is None

    class Stuck:                                   # deaf even to a kill: given up on, not waited for
        returncode, killed = None, 0

        def __init__(self, *a, **k):
            pass

        def communicate(self, timeout=None):
            raise vs.subprocess.TimeoutExpired("nvidia-smi", timeout)

        def kill(self):
            Stuck.killed += 1
    monkeypatch.setattr(vs.subprocess, "Popen", Stuck)
    assert vs._read_gpu() is None and Stuck.killed == 1

    class Failed(Stuck):
        returncode = 9

        def communicate(self, timeout=None):
            return "NVIDIA-SMI has failed", ""
    monkeypatch.setattr(vs.subprocess, "Popen", Failed)
    assert vs._read_gpu() is None


def test_the_rig_is_read_again_when_stale_and_a_hung_read_blocks_nobody():
    n = []
    rig = vs.Rig(fresh=0, gpu=lambda: n.append(1) or {"name": "x"}, system=dict)
    rig.read(), rig.read()
    assert len(n) == 2                                              # nothing is kept past `fresh`
    gate, started = threading.Event(), threading.Event()

    def hang():
        started.set()
        gate.wait(5)
        return {"name": "late"}
    slow = vs.Rig(fresh=0, gpu=hang, system=dict)
    t = threading.Thread(target=slow.read)
    t.start()
    assert started.wait(2)
    began = time.time()
    assert slow.read()["gpu"] is None and time.time() - began < 1   # the others get an answer at once
    gate.set()
    t.join(5)
    assert slow.last["gpu"] == {"name": "late"} and slow.busy is False


def test_the_page_has_three_places_two_tools_and_the_rig_readout():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    nav = page[page.index('<nav class="nav"'):page.index("</nav>")]
    assert [w for w in ("Create", "Enhance", "Content", "Archive", "Catalog", "Metrics", "Settings") if ">" + w + "<" in nav] == ["Create", "Content", "Catalog"]
    for part in ('class="utils"', 'data-nav="metrics" aria-label="Metrics"', 'data-nav="settings" aria-label="Settings"',
                 'id="lib-tabs"', 'data-lib="archive"', 'id="rig-chip"', 'id="rig"', '"api/rig"', "function showRig("):
        assert part in page, part


def test_the_page_returns_to_where_it_was_left_and_presets_carry_a_length():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('history.scrollRestoration = "manual"', "places.set(here,", "history.replaceState({ k: here }", "function settle(", "function dropReturn(",
                 'id="np-seconds"', 'id="pd-seconds"', "params.seconds = +$(\"np-seconds\").value"):
        assert part in page, part


# -- sequences: clips chained past 15 seconds and joined ------------------------

import shutil  # noqa: E402
import subprocess  # noqa: E402

from video import chain as ch  # noqa: E402


def test_a_sequence_is_checked_part_by_part():
    parts = ch.clean_sequence({"width": 960, "height": 544, "steps": 30, "seconds": 5,
                               "parts": [{"prompt": "a"}, {"prompt": "b", "seconds": 15},
                                         {"prompt": "c", "seconds": ""}]})
    assert [p["prompt"] for p in parts] == ["a", "b", "c"]
    assert {(p["width"], p["height"], p["steps"]) for p in parts} == {(960, 544, 30)}
    assert [p["frames"] for p in parts] == [124, 362, 124]
    # the joined clip shows each seam frame once
    assert ch.joined_frames([124, 362, 124]) == 608
    whole = ch.summary(parts)
    assert whole["frames"] == 608 and whole["parts"] == 3 and whole["prompt"] == "a\n\nb\n\nc"
    # a part cannot change what every part must share
    odd = ch.clean_sequence({"parts": [{"prompt": "a", "width": 1344}, {"prompt": "b", "model": "x"}]})
    assert {(p["width"], p["model"]) for p in odd} == {(672, "")}
    for bad, word in (({"parts": [{"prompt": "a"}]}, "from 2 to"),
                      ({"parts": [{"prompt": "a"}] * 9}, "from 2 to"),
                      ({"parts": "a"}, "list"), ({"parts": [{"prompt": "a"}, 3]}, "list"),
                      ({"parts": [{"prompt": "a"}, {"prompt": "b", "seconds": 40}]}, "part 2: seconds")):
        with pytest.raises(wf.ParamError, match=word):
            ch.clean_sequence(bad)


def test_the_graph_of_a_part_also_saves_its_last_frame():
    p = wf.clean_params({"prompt": "x", "model": "m"})
    p["seed"] = 1
    kw = dict(text_encoder="t", video_vae="v", audio_vae="a")
    assert "tail" not in wf.build(p, **kw)
    g = wf.build(p, tail_prefix="beast-video/j-tail", **kw)
    # a concrete index: ComfyUI's batch_index has a minimum of 0, so -1 would drop "tail"
    assert g["tailpick"]["inputs"] == {"image": ["frames", 0], "batch_index": p["frames"] - 1, "length": 1}
    assert p["frames"] - 1 > 0
    assert g["tail"]["class_type"] == "SaveImage" and g["tail"]["inputs"]["images"] == ["tailpick", 0]


def test_the_join_drops_each_seam_frame_and_fades_the_sound():
    cmd = ch.join_command(["a.mp4", "b.mp4", "c.mp4"], [5.0, 5.3, 4.9], "out.mp4", picture=[5.0, 5.0, 5.0])
    graph = cmd[cmd.index("-filter_complex") + 1]
    # each part's sound is held to its picture's length: the first whole, the others less the seam frame
    assert graph.count("atrim=start=0.041667") == 2
    assert "apad=whole_dur=5.000000,atrim=end=5.000000" in graph and graph.count("atrim=end=4.958333") == 2
    assert "[0:v]setpts" in graph and graph.count("trim=start_frame=1") == 2
    assert graph.count("afade=t=out") == 2 and graph.count("afade=t=in") == 2
    assert "concat=n=3:v=1:a=1[v][a]" in graph and cmd[-1] == "out.mp4"
    # one silent part: no sound track at all, rather than one that comes and goes
    quiet = ch.join_command(["a.mp4", "b.mp4"], [5.0, None], "out.mp4")
    assert "concat=n=2:v=1:a=0[v]" in quiet[quiet.index("-filter_complex") + 1] and "[a]" not in quiet
    with pytest.raises(ch.ChainError):
        ch.join_command(["a.mp4"], [5.0], "out.mp4")


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_real_clips_join_into_one_with_every_frame_but_the_seams(tmp_path):
    clips = []
    for i, tone in enumerate((330, 440, 550)):
        clip = tmp_path / f"{i}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=128x96:rate=24", "-f", "lavfi", "-i", f"sine=frequency={tone}",
                        "-frames:v", "22", "-t", "0.92", "-pix_fmt", "yuv420p", str(clip)], check=True)
        clips.append(clip)
    out = tmp_path / "joined.mp4"
    ch.join(clips, out)
    count = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                            "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True, check=True).stdout.strip()
    assert int(count) == 22 * 3 - 2
    seen = ch.probe(out)
    assert seen["audio"] and abs(seen["audio"] - seen["video"]) < 0.15 and (seen["width"], seen["height"]) == (128, 96)
    assert not list(tmp_path.glob("*.joining"))
    # the fallback hand-off frame: a real picture, the clip's last
    ch.last_frame(clips[0], tmp_path / "tail.png")
    assert (tmp_path / "tail.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # parts of different sizes are refused, and nothing half-made is left
    other = tmp_path / "other.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=96x96:rate=24",
                    "-frames:v", "5", "-pix_fmt", "yuv420p", str(other)], check=True)
    with pytest.raises(ch.ChainError, match="same size"):
        ch.join([clips[0], other], tmp_path / "bad.mp4")
    assert not (tmp_path / "bad.mp4").exists()


def _sequence(client, parts, first=None, **shared):
    return client.post("/api/sequences", data={"params": json.dumps(dict(shared, parts=parts))},
                       files={"first": ("first.png", first, "image/png")} if first else None)


def _joiner(client):
    """Stand in for ffmpeg: record what was joined, write a clip."""
    joined = []

    def join(clips, dest):
        joined.append([Path(c).parent.name for c in clips])
        Path(dest).write_bytes(b"\0\0\0\x18ftypmp42" + b"j" * 900)
    client.app.state.worker.join = join
    return joined


def test_a_sequence_renders_its_parts_in_order_and_joins_them(svc, tmp_path):
    client, engine = svc()
    joined = _joiner(client)
    r = _sequence(client, [{"prompt": "dawn over the bay", "seconds": 5},
                           {"prompt": "the boat leaves", "seconds": 5},
                           {"prompt": "open sea", "seconds": 3}], first=PNG, steps=20)
    assert r.status_code == 201, r.text
    seq = r.json()
    assert seq["sequence"] == 3 and seq["status"] == "queued" and len(seq["parts"]) == 3
    assert seq["params"]["frames"] == 124 + 124 + 73 - 2 and seq["has_first"]
    done = _wait(client, seq["id"], {"done", "failed"})
    assert done["status"] == "done", done
    assert done["video"].split("?")[0] == f"files/{seq['id']}/clip.mp4" and done["seconds_taken"] is not None
    ids = [p["id"] for p in done["parts"]]
    assert [p["status"] for p in done["parts"]] == ["done"] * 3 and [p["part"] for p in done["parts"]] == [1, 2, 3]
    assert joined == [ids]
    # part 1 starts on the sequence's picture; each later part on the frame the one before it ended on
    g1, g2, g3 = engine.graphs
    assert [g["cond"]["inputs"]["prompt"] for g in engine.graphs] == ["dawn over the bay", "the boat leaves", "open sea"]
    assert all("tail" in g and g["sigmas"]["inputs"]["steps"] == 20 for g in engine.graphs)
    names = dict((up, src) for src, up in engine.uploaded)
    assert names[g1["first"]["inputs"]["image"]] == "first.png"
    assert names[g2["first"]["inputs"]["image"]] == "tail.png" and g2["first"]["inputs"]["image"].startswith(f"beast-video-{ids[1]}-first")
    assert names[g3["first"]["inputs"]["image"]] == "tail.png"
    assert all((tmp_path / "jobs" / i / "tail.png").is_file() for i in ids)
    # one result in the feed: the sequence. Its parts are on it, not beside it.
    feed = client.get("/api/jobs").json()
    assert [j["id"] for j in feed["jobs"]] == [seq["id"]] and feed["counts"]["video"] == 1
    assert feed["active"] == 0 and len(feed["jobs"][0]["parts"]) == 3
    assert client.get("/api/jobs", params={"q": "boat"}).json()["total"] == 1
    stats = client.get("/api/stats")
    assert stats.status_code == 200
    # a part is not a result of its own
    assert client.delete(f"/api/jobs/{ids[1]}").status_code == 400
    assert client.put(f"/api/jobs/{ids[1]}/archive", json={"archived": True}).status_code == 400
    assert client.post(f"/api/jobs/{ids[1]}/enhance").status_code == 400
    # deleting the sequence takes its parts
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 200
    assert not any((tmp_path / "jobs" / i).exists() for i in ids + [seq["id"]])


def test_a_last_frame_is_cut_from_the_clip_when_the_engine_hands_none_over(svc, tmp_path, monkeypatch):
    client, engine = svc()
    engine.no_tail = True
    _joiner(client)
    cut = []
    monkeypatch.setattr(ch, "last_frame", lambda clip, dest, ffmpeg="ffmpeg": (cut.append(clip), Path(dest).write_bytes(PNG)))
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    done = _wait(client, seq["id"], {"done", "failed"})
    assert done["status"] == "done"
    assert len(cut) == 2
    # the fallback is not silent: each part says where its last frame came from
    assert all("finished clip" in (p.get("tail_note") or "") for p in done["parts"])
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert "p.tail_note" in page


def test_a_part_that_fails_stops_the_sequence_and_a_redo_picks_it_up(svc, tmp_path):
    client, engine = svc()
    joined = _joiner(client)
    engine.fail_at = 2
    seq = _sequence(client, [{"prompt": "one", "seconds": 3}, {"prompt": "two", "seconds": 3},
                             {"prompt": "three", "seconds": 3}]).json()
    failed = _wait(client, seq["id"], {"done", "failed"})
    assert failed["status"] == "failed" and failed["error"].startswith("part 2 of 3:")
    assert [p["status"] for p in failed["parts"]] == ["done", "failed", "held"]
    assert joined == [] and "video" not in failed
    assert client.get("/api/jobs").json()["active"] == 0
    seeds = [p["params"]["seed"] for p in failed["parts"]]
    # a redo from a part after the one that failed makes no sense
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 3}).status_code == 400
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 9}).status_code == 400
    # with no body: from where it stopped, seeds as they were, part 1 kept
    r = client.post(f"/api/jobs/{seq['id']}/redo")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    done = _wait(client, seq["id"], {"done", "failed"})
    assert done["status"] == "done" and done["error"] is None
    assert [p["params"]["seed"] for p in done["parts"]] == seeds
    assert len(engine.graphs) == 3                      # one, then two and three: part 1 not again
    assert len(joined) == 1
    # redo from part 2 with new words: new seeds from there on, and a new join
    r = client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2, "prompt": "two, slower"})
    assert r.status_code == 200 and "two, slower" in r.json()["params"]["prompt"]
    assert not (tmp_path / "jobs" / seq["id"] / "clip.mp4").exists()
    again = _wait(client, seq["id"], {"done", "failed"})
    after = [p["params"]["seed"] for p in again["parts"]]
    assert after[0] == seeds[0] and after[1] != seeds[1] and after[2] != seeds[2]
    assert engine.graphs[-2]["cond"]["inputs"]["prompt"] == "two, slower" and len(joined) == 2
    assert client.post(f"/api/jobs/{again['parts'][0]['id']}/redo").status_code == 400


def test_a_join_that_fails_is_tried_again_without_rendering(svc):
    client, engine = svc()

    def broken(clips, dest):
        raise ch.ChainError("ffmpeg is not installed on the rig, and joining clips needs it")
    client.app.state.worker.join = broken
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    failed = _wait(client, seq["id"], {"done", "failed"})
    assert failed["status"] == "failed" and "ffmpeg is not installed" in failed["error"]
    joined = _joiner(client)
    assert client.app.state.worker.stop()               # hold the queue: the join is still to come
    assert client.post(f"/api/jobs/{seq['id']}/redo").status_code == 200
    assert client.get("/api/jobs").json()["active"] == 1    # so nothing restarts the service under a join
    client.app.state.worker.stopping = False
    client.app.state.worker._turn()
    assert _wait(client, seq["id"], {"done", "failed"})["status"] == "done"
    assert len(engine.graphs) == 2 and len(joined) == 1


def test_stopping_a_sequence_stops_every_part(svc):
    client, engine = svc(hang=True)
    _joiner(client)
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    _wait(client, seq["parts"][0]["id"], {"running"})
    assert _wait(client, seq["id"], {"running"})["phase"].startswith("part 1 of 2")
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 409
    assert client.post(f"/api/jobs/{seq['parts'][1]['id']}/cancel").status_code == 200   # a part's Stop is the sequence's
    stopped = _wait(client, seq["id"], {"cancelled"})
    assert [p["status"] for p in stopped["parts"]] == ["cancelled", "held"] and engine.interrupted == 1
    assert client.get("/api/jobs").json()["active"] == 0


def test_bad_sequences_are_refused_and_leave_nothing(svc, tmp_path):
    client, _ = svc()
    for parts, code, word in (([{"prompt": "a"}], 400, "from 2 to"),
                              ([{"prompt": ""}, {"prompt": "b"}], 400, "part 1"),
                              ([{"prompt": "a"}, {"prompt": "b", "seconds": 99}], 400, "part 2")):
        r = _sequence(client, parts)
        assert r.status_code == code and word in r.json()["detail"], r.text
    assert client.post("/api/sequences", data={"params": "[]"}).status_code == 400
    assert not list((tmp_path / "jobs").iterdir())
    # the queue's ceiling counts every part
    for _ in range(2):
        assert _sequence(client, [{"prompt": "a"}] * 8).status_code == 201
    assert _sequence(client, [{"prompt": "a"}] * 8).status_code == 429


def test_a_sequence_caught_by_a_restart_can_be_picked_up(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    cfg = vs.Settings()
    store = vs.Store(cfg.jobs)
    part = lambda i, st, of: {"id": f"20261129-00000{i}-aaaaaa", "kind": "video", "status": st,  # noqa: E731
                              "params": {"prompt": "p", "frames": 73}, "created": float(i), "part_of": of, "part": i}
    sid = "20261129-000000-bbbbbb"
    store.save({"id": sid, "kind": "video", "status": "running", "params": {"prompt": "p"}, "created": 0.0,
                "sequence": {"parts": [part(i, "", sid)["id"] for i in (1, 2, 3)]}})
    for i, st in ((1, "done"), (2, "running"), (3, "queued")):
        store.save(part(i, st, sid))
    orphan = dict(part(4, "queued", "20261129-999999-cccccc"))
    store.save(orphan)
    vs.Worker(cfg, store, FakeEngine()).recover()
    assert store.load(sid)["status"] == "failed" and "restarted" in store.load(sid)["error"]
    assert [store.load(part(i, "", sid)["id"])["status"] for i in (1, 2, 3)] == ["done", "failed", "held"]
    assert store.load(orphan["id"]) is None


# -- a preset's enhancement prompt ---------------------------------------------

def test_a_preset_says_which_words_the_enhancer_gets(svc):
    client, engine = svc()
    _with_enhancer(engine)
    made = client.post("/api/presets", json={"name": "Harbour", "kind": "video",
                                             "params": {"prompt": "a harbour at dawn"}}).json()
    assert made["enhance"] == {"use": "settings", "prompt": ""}

    def enhanced_with():
        job = _post(client, {"prompt": "a harbour at dawn", "seconds": 3, "preset": made["id"]}).json()
        _wait(client, job["id"], {"done"})
        kid = client.post(f"/api/jobs/{job['id']}/enhance").json()
        _wait(client, kid["id"], {"done"})
        return kid["params"]["guide_prompt"], kid["params"]["guide_from"], engine.graphs[-1]["pos"]["inputs"]["text"]

    assert enhanced_with() == ("", "none", "")                        # Settings: no words, as before
    for bad in ({"use": "own"}, {"use": "mine"}, {"prompt": 3}, {"prompt": "x" * 4001}, "text"):
        assert client.put(f"/api/presets/{made['id']}", json={"enhance": bad}).status_code == 400
    changed = client.put(f"/api/presets/{made['id']}",
                         json={"enhance": {"use": "own", "prompt": " fine film grain, sharp rigging "}}).json()
    assert changed["enhance"] == {"use": "own", "prompt": "fine film grain, sharp rigging"}
    assert changed["version"] == 2 and changed["history"][0]["enhance"] == {"use": "settings", "prompt": ""}
    assert enhanced_with() == ("fine film grain, sharp rigging", "preset", "fine film grain, sharp rigging")
    # the original prompt, whatever Settings says; the preset keeps its own for later
    kept = client.put(f"/api/presets/{made['id']}", json={"enhance": {"use": "original"}}).json()
    assert kept["enhance"] == {"use": "original", "prompt": "fine film grain, sharp rigging"}
    assert enhanced_with() == ("a harbour at dawn", "original", "a harbour at dawn")
    # saving the same again makes no new version; other changes leave the words alone
    assert client.put(f"/api/presets/{made['id']}", json={"enhance": {"use": "original"}}).json()["version"] == 3
    assert client.put(f"/api/presets/{made['id']}", json={"name": "Harbour II"}).json()["enhance"]["use"] == "original"


def test_the_page_builds_sequences_and_shows_their_parts():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('data-seq', 'id="seq-form"', 'id="seq-parts"', 'id="seq-add"', 'id="seq-total"', '"api/sequences"',
                 "function partsHtml(", 'data-redo-go', '"/redo"', 'data-act="resume"', "function seqFrom(",
                 'id="np-enh-use"', 'id="pd-enh-use"', 'id="pd-enh-prompt"'):
        assert part in page, part


# -- sequences: what an adversarial review found (2026-11-29) --------------------

@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_sound_that_outlasts_the_picture_does_not_hold_a_frame_at_the_seam(tmp_path):
    clips = []
    for i in range(3):
        clip = tmp_path / f"{i}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=128x96:rate=24",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-frames:v", "29", "-t", "1.7",   # half a second too much sound
                        "-pix_fmt", "yuv420p", str(clip)], check=True)
        clips.append(clip)
    out = tmp_path / "joined.mp4"
    ch.join(clips, out)
    seen = ch.probe(out)
    frames = 29 * 3 - 2
    assert abs(seen["video"] - frames / 24) < 0.05 and abs(seen["audio"] - frames / 24) < 0.06
    stamps = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
                             "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout.split()
    gaps = [float(b.strip(",")) - float(a.strip(",")) for a, b in zip(stamps, stamps[1:])]
    assert len(stamps) == frames and max(gaps) < 0.05, max(gaps)           # no frame held at a seam


def test_a_part_runs_only_in_its_turn_and_on_the_frame_before_it(svc, tmp_path):
    ready = vs.Worker._ready
    sid, a, b = "20261129-000000-aaaaaa", "20261129-000001-aaaaaa", "20261129-000002-aaaaaa"
    seq = {"id": sid, "status": "queued", "params": {}, "sequence": {"parts": [a, b]}}
    one = {"id": a, "status": "queued", "part_of": sid, "part": 1}
    two = {"id": b, "status": "queued", "part_of": sid, "part": 2}
    world = {sid: seq, a: one, b: two}
    assert ready(one, world) and not ready(two, world) and not ready(seq, world)
    assert ready(two, dict(world, **{a: dict(one, status="done")}))
    for bad in (dict(two, part=1), dict(two, part="2"), dict(two, part=3), dict(two, part_of="20261129-999999-aaaaaa")):
        assert not ready(bad, dict(world, **{a: dict(one, status="done")})), bad
    # each part is handed the last frame of the part right before it, not of some other part
    client, engine = svc()
    _joiner(client)
    took = []
    engine.upload_image = lambda path, name: (took.append((Path(path).parent.name, Path(path).name, name)), name)[1]
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}, {"prompt": "c", "seconds": 3}]).json()
    done = _wait(client, seq["id"], {"done", "failed"})
    ids = [p["id"] for p in done["parts"]]
    assert [(t[0], t[1]) for t in took] == [(ids[0], "tail.png"), (ids[1], "tail.png")]
    assert "first" not in engine.graphs[0] and all("last" not in g for g in engine.graphs)


def test_a_stop_as_a_part_is_being_saved_still_ends_the_sequence(svc):
    client, engine = svc()
    _joiner(client)
    worker = client.app.state.worker
    assert worker.stop()                                # the queue is held: drive it by hand
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}, {"prompt": "c", "seconds": 3}]).json()
    ids = [p["id"] for p in seq["parts"]]
    fetch = engine.fetch

    def fetch_then_stop(ref, dest):                     # Stop lands after the engine finished, before the part is marked
        fetch(ref, dest)
        if Path(dest).name == "clip.mp4":
            assert client.post(f"/api/jobs/{seq['id']}/cancel").status_code == 200
    engine.fetch = fetch_then_stop
    worker._turn()
    engine.fetch = fetch
    now = client.get(f"/api/jobs/{seq['id']}").json()
    assert [p["status"] for p in now["parts"]] == ["done", "held", "held"]
    worker._turn()                                      # nothing can carry it on: it is ended, not left running
    now = client.get(f"/api/jobs/{seq['id']}").json()
    assert now["status"] == "cancelled" and client.get("/api/jobs").json()["active"] == 0
    assert client.post(f"/api/jobs/{seq['id']}/redo").status_code == 200
    # a part that failed with nobody told (the service stopped in between) ends it as failed
    client.app.state.store.update(ids[1], status="failed", error="lost")
    worker._turn()
    now = client.get(f"/api/jobs/{seq['id']}").json()
    assert now["status"] == "failed" and now["error"] == "part 2 of 3: lost"
    assert [p["status"] for p in now["parts"]] == ["done", "failed", "held"]


def test_a_stop_or_a_redo_during_the_join_wins_over_the_join(svc, tmp_path):
    client, engine = svc()
    worker = client.app.state.worker
    assert worker.stop()                                # hold the queue
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    worker._turn(), worker._turn()

    def join_then(act):
        def join(clips, dest):
            Path(dest).write_bytes(b"joined")
            act()
        return join
    worker.join = join_then(lambda: client.post(f"/api/jobs/{seq['id']}/cancel"))
    worker._turn()
    folder = tmp_path / "jobs" / seq["id"]
    assert client.get(f"/api/jobs/{seq['id']}").json()["status"] == "cancelled"
    assert not (folder / "clip.mp4").exists() and not (folder / "clip.joined.mp4").exists()
    # a redo is refused while the sequence runs, and bool is not a part's number
    assert client.post(f"/api/jobs/{seq['id']}/redo").status_code == 200
    assert client.post(f"/api/jobs/{seq['id']}/redo").status_code == 409
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": True}).status_code in (400, 409)
    _joiner(client)
    worker._turn()
    done = client.get(f"/api/jobs/{seq['id']}").json()
    assert done["status"] == "done" and done["phase"] is None and (folder / "clip.mp4").is_file()
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": True}).status_code == 400
    # an archived sequence is brought back before it is run again; a sequence is filed under no preset
    assert client.put(f"/api/jobs/{seq['id']}/archive", json={"archived": True}).status_code == 200
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 1}).status_code == 409
    assert client.put(f"/api/jobs/{seq['id']}/preset", json={"preset": ""}).status_code == 400


def test_a_sequence_record_that_cannot_be_read_does_not_cost_its_parts(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    cfg = vs.Settings()
    store = vs.Store(cfg.jobs)
    sid, pid = "20261129-000000-bbbbbb", "20261129-000001-aaaaaa"
    store.save({"id": sid, "kind": "video", "status": "done", "params": {}, "created": 0.0, "sequence": {"parts": [pid]}})
    store.save({"id": pid, "kind": "video", "status": "running", "params": {}, "created": 1.0, "part_of": sid, "part": "1"})
    (cfg.jobs / sid / "job.json").write_text("{ not json,")
    again = vs.Store(cfg.jobs)
    vs.Worker(cfg, again, FakeEngine()).recover()        # and a part number that is not a number does not stop the start
    assert again.load(pid)["status"] == "failed" and (cfg.jobs / pid).is_dir()


def test_words_given_for_one_enhancement_outrank_the_presets(svc):
    client, engine = svc()
    _with_enhancer(engine)
    made = client.post("/api/presets", json={"name": "P", "kind": "video", "params": {"prompt": "rain"},
                                             "enhance": {"use": "own", "prompt": "own words"}}).json()
    job = _post(client, {"prompt": "rain", "seconds": 3, "preset": made["id"]}).json()
    _wait(client, job["id"], {"done"})
    kid = client.post(f"/api/jobs/{job['id']}/enhance", json={"enhance_prompt": False}).json()
    assert (kid["params"]["guide_prompt"], kid["params"]["guide_from"]) == ("", "none")
    # half a surrogate pair in a prompt is dropped, not stored to break every list after it
    odd = _post(client, {"prompt": "a\ud800b", "seconds": 3})
    assert odd.status_code == 201 and odd.json()["params"]["prompt"] == "ab"
    assert client.get("/api/jobs").status_code == 200


# -- enhancing a sequence: part by part, then joined ------------------------------

def test_a_sequence_is_enhanced_part_by_part_and_joined(svc, tmp_path):
    client, engine = svc()
    _with_enhancer(engine)
    joined = _joiner(client)
    made = client.post("/api/presets", json={"name": "Sea", "kind": "video", "params": {"prompt": "open sea"},
                                             "enhance": {"use": "own", "prompt": "sharp spray"}}).json()
    seq = _sequence(client, [{"prompt": "dawn", "seconds": 3}, {"prompt": "open sea", "seconds": 3, "preset": made["id"]},
                             {"prompt": "dusk", "seconds": 3}]).json()
    done = _wait(client, seq["id"], {"done", "failed"})
    parts = [p["id"] for p in done["parts"]]
    before = len(engine.graphs)
    r = client.post(f"/api/jobs/{seq['id']}/enhance")
    assert r.status_code == 201, r.text
    kid = r.json()
    assert kid["enhances"] == seq["id"] and kid["sequence"] == 3 and kid["params"]["frames"] == done["params"]["frames"]
    assert client.post(f"/api/jobs/{seq['id']}/enhance").status_code == 409          # one at a time
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2}).status_code == 409
    whole = _wait(client, kid["id"], {"done", "failed"})
    assert whole["status"] == "done" and whole["video"].split("?")[0] == f"files/{kid['id']}/clip.mp4"
    # three enhancements, one per part, each of its own part and with its own preset's words
    graphs = engine.graphs[before:]
    assert len(graphs) == 3 and all(g["save"]["class_type"] == "SaveVideo" and "lora" in g for g in graphs)
    assert [g["pos"]["inputs"]["text"] for g in graphs] == ["", "sharp spray", ""]
    store = client.app.state.store
    kids = store.load(kid["id"])["sequence"]["parts"]
    assert [store.load(k)["enhances"] for k in kids] == parts and joined[-1] == kids
    # the sequence shows one enhanced version; its parts' are not results, and the original is as it was
    card = client.get(f"/api/jobs/{seq['id']}").json()
    assert [e["id"] for e in card["enhanced"]] == [kid["id"]] and card["video"].split("?")[0] == f"files/{seq['id']}/clip.mp4"
    feed = client.get("/api/jobs").json()
    assert [j["id"] for j in feed["jobs"]] == [seq["id"]] and feed["active"] == 0
    assert client.get("/api/stats").status_code == 200
    # again, the same way: nothing is enhanced twice, only the join is made anew
    again = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, again["id"], {"done", "failed"})
    assert len(engine.graphs) == before + 3 and store.load(again["id"])["sequence"]["parts"] == kids
    # removing one enhanced version leaves the parts the other still shows
    assert client.delete(f"/api/jobs/{kid['id']}").status_code == 200
    assert all(store.load(k) for k in kids)
    # a redo from part 3 drops the enhanced sequence and part 3's enhancement; parts 1 and 2 keep theirs
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 3}).status_code == 200
    _wait(client, seq["id"], {"done", "failed"})
    assert store.load(again["id"]) is None and store.load(kids[2]) is None and store.load(kids[0]) and store.load(kids[1])
    count = len(engine.graphs)
    third = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, third["id"], {"done", "failed"})
    assert len(engine.graphs) == count + 1                               # only part 3 again
    assert store.load(third["id"])["sequence"]["parts"][:2] == kids[:2]
    # deleting the sequence takes everything that hangs off it
    everything = [seq["id"], third["id"], *parts, *store.load(third["id"])["sequence"]["parts"]]
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 200
    assert not any((tmp_path / "jobs" / i).exists() for i in everything) and not list((tmp_path / "jobs").iterdir())


def test_an_enhanced_sequence_fails_with_its_part_and_a_new_try_makes_only_what_is_missing(svc):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    _wait(client, seq["id"], {"done"})
    engine.fail_at = len(engine.graphs) + 2                              # the second part's enhancement
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    failed = _wait(client, kid["id"], {"done", "failed"})
    assert failed["status"] == "failed" and failed["error"].startswith("part 2 of 2:")
    count = len(engine.graphs)
    again = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, again["id"], {"done", "failed"})["status"] == "done"
    assert len(engine.graphs) == count + 1 and client.get(f"/api/jobs/{kid['id']}").status_code == 404
    card = client.get(f"/api/jobs/{seq['id']}").json()
    assert [e["status"] for e in card["enhanced"]] == ["done"]


def test_stopping_an_enhanced_sequence_stops_its_parts(svc):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    _wait(client, seq["id"], {"done"})
    engine.hang = True
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    running = _wait(client, kid["id"], {"running"})
    assert running["phase"].startswith("part 1 of 2")
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 409
    assert client.post(f"/api/jobs/{kid['id']}/cancel").status_code == 200
    assert _wait(client, kid["id"], {"cancelled"})["status"] == "cancelled"
    assert client.get("/api/jobs").json()["active"] == 0 and engine.interrupted == 1


# -- enhancing a sequence: what an adversarial review found (2026-11-29) ----------

def _enhanced_sequence(svc, n=3):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    seq = _sequence(client, [{"prompt": f"part {i}", "seconds": 3} for i in range(n)]).json()
    _wait(client, seq["id"], {"done"})
    return client, engine, seq, client.app.state.store


def test_a_redo_that_is_refused_costs_no_enhanced_version(svc):
    client, engine, seq, store = _enhanced_sequence(svc)
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, kid["id"], {"done"})
    kids = store.load(kid["id"])["sequence"]["parts"]
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 1, "prompt": ""}).status_code == 400
    assert store.load(kid["id"]) and all(store.load(k) for k in kids)
    # a redo on the enhanced version itself says what to do instead
    r = client.post(f"/api/jobs/{kid['id']}/redo")
    assert r.status_code == 400 and "enhance the sequence again" in r.json()["detail"]
    # an enhanced part goes with its version, not on its own
    assert client.delete(f"/api/jobs/{kids[0]}").status_code == 400
    # removing the version takes its own enhanced parts, and only them
    assert client.delete(f"/api/jobs/{kid['id']}").status_code == 200
    assert not any(store.load(k) for k in kids) and store.load(seq["id"])
    assert all(store.load(p) for p in store.load(seq["id"])["sequence"]["parts"])


def test_dismissing_a_failed_enhancement_keeps_the_parts_that_finished(svc):
    client, engine, seq, store = _enhanced_sequence(svc)
    engine.fail_at = len(engine.graphs) + 3                              # part 3's enhancement
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, kid["id"], {"done", "failed"})["status"] == "failed"
    kids = store.load(kid["id"])["sequence"]["parts"]
    assert client.delete(f"/api/jobs/{kid['id']}").status_code == 200     # Dismiss
    assert store.load(kids[0]) and store.load(kids[1]) and store.load(kids[2]) is None
    count = len(engine.graphs)
    again = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, again["id"], {"done", "failed"})["status"] == "done"
    assert len(engine.graphs) == count + 1                               # only the part that had failed
    # made another way, nothing is used again; and what the earlier way made is swept once this one is in
    other = client.post(f"/api/jobs/{seq['id']}/enhance", json={"enhance_strength": 0.8}).json()
    assert _wait(client, other["id"], {"done", "failed"})["status"] == "done"
    assert len(engine.graphs) == count + 1 + 3
    assert set(store.load(other["id"])["sequence"]["parts"]).isdisjoint(store.load(again["id"])["sequence"]["parts"])
    assert client.delete(f"/api/jobs/{again['id']}").status_code == 200
    assert client.delete(f"/api/jobs/{other['id']}").status_code == 200
    left = [j for j in store.all() if j.get("enhances")]
    assert left == [], [j["id"] for j in left]
    # the words count too: with the prompt is not the same enhancement as without
    a = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, a["id"], {"done"})
    count = len(engine.graphs)
    b = client.post(f"/api/jobs/{seq['id']}/enhance", json={"enhance_prompt": True}).json()
    _wait(client, b["id"], {"done"})
    assert len(engine.graphs) == count + 3 and b["params"]["guide_from"] == "parts"
    stats = client.get("/api/stats").json()
    assert stats["enhanced"]["video"]["n"] == 2 if "enhanced" in stats else True


def test_an_orphaned_try_is_swept_when_a_later_one_finishes(svc):
    client, engine, seq, store = _enhanced_sequence(svc)
    engine.fail_at = len(engine.graphs) + 3
    first = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, first["id"], {"failed"})
    kept = store.load(first["id"])["sequence"]["parts"][:2]
    second = client.post(f"/api/jobs/{seq['id']}/enhance", json={"enhance_strength": 0.8}).json()   # another way: the failed try goes
    assert _wait(client, second["id"], {"done", "failed"})["status"] == "done"
    assert store.load(first["id"]) is None and not any(store.load(k) for k in kept)
    assert len([j for j in store.all() if j.get("enhances")]) == 4       # the version and its three parts


def test_a_hand_edited_enhanced_sequence_cannot_delete_what_is_not_its_own(svc):
    client, engine, seq, store = _enhanced_sequence(svc, n=2)
    plain = _post(client, {"prompt": "bystander", "seconds": 3}).json()
    _wait(client, plain["id"], {"done"})
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, kid["id"], {"done"})
    record = store.load(kid["id"])
    record["sequence"]["parts"] = record["sequence"]["parts"] + [seq["id"], plain["id"]]
    store.save(record)
    assert client.delete(f"/api/jobs/{kid['id']}").status_code == 200
    assert store.load(seq["id"]) and store.load(plain["id"])
    assert all(store.load(p) for p in store.load(seq["id"])["sequence"]["parts"])


def test_enhancing_a_sequence_respects_the_queue_and_a_waiting_enhancement_blocks_a_redo(svc):
    client, engine, seq, store = _enhanced_sequence(svc)
    worker = client.app.state.worker
    assert worker.stop()                                # hold the queue
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()            # waiting, not running
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 3}).status_code == 409
    assert client.post(f"/api/jobs/{kid['id']}/cancel").status_code == 200
    for _ in range(vs.MAX_QUEUED - 2):
        assert _post(client, {"prompt": "filler", "seconds": 3}).status_code == 201
    r = client.post(f"/api/jobs/{seq['id']}/enhance")
    assert r.status_code == 429 and len([j for j in store.all() if j.get("enhances") and j["status"] == "queued"]) == 0


# -- a follow-up: a new part on the end of a finished video -----------------------

def _follow(client, jid, **body):
    return client.post(f"/api/jobs/{jid}/continue", json=dict({"prompt": "what happens next", "seconds": 3}, **body))


def test_a_finished_clip_is_followed_by_a_new_part_and_both_play_as_one(svc, tmp_path, monkeypatch):
    client, engine = svc()
    joined = _joiner(client)
    cut = []
    monkeypatch.setattr(ch, "last_frame", lambda clip, dest, ffmpeg="ffmpeg": (cut.append(Path(clip).parent.name), Path(dest).write_bytes(PNG)))
    made = client.post("/api/presets", json={"name": "Leaves", "kind": "video", "params": {"prompt": "the boat leaves"}}).json()
    src = _post(client, {"prompt": "a harbour at dawn", "seconds": 5, "width": 960, "height": 544, "steps": 30}).json()
    assert _follow(client, src["id"]).status_code == 409                 # not finished yet
    _wait(client, src["id"], {"done"})
    for bad, code in (({"prompt": ""}, 400), ({"seconds": 99}, 400), ({"seed": "x"}, 400)):
        assert _follow(client, src["id"], **bad).status_code == code
    assert client.post(f"/api/jobs/{src['id']}/continue", json=[]).status_code == 400
    r = _follow(client, src["id"], prompt="the boat leaves", preset=made["id"])
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["continues"] == src["id"] and new["sequence"] == 2 and new["id"] != src["id"]
    assert [p["id"] for p in new["parts"]][0] == src["id"] and new["parts"][1]["part"] == 2
    # the new part fits the video's last frame: its size, steps and model are the video's
    assert (new["params"]["width"], new["params"]["height"], new["params"]["steps"]) == (960, 544, 30)
    assert new["params"]["frames"] == 124 + 73 - 1 and new["params"]["prompt"] == "a harbour at dawn\n\nthe boat leaves"
    assert client.delete(f"/api/jobs/{src['id']}").status_code == 409    # not while its follow-up is being made
    done = _wait(client, new["id"], {"done", "failed"})
    assert done["status"] == "done" and done["video"].split("?")[0] == f"files/{new['id']}/clip.mp4"
    part = done["parts"][1]
    assert part["preset_name"] == "Leaves" and part["params"]["prompt"] == "the boat leaves"
    # it started on the video's last frame (cut from the clip: a clip made on its own saved none), and the two were joined
    g = engine.graphs[-1]
    assert cut == [src["id"]] and g["first"]["inputs"]["image"] == f"beast-video-{part['id']}-first.png"
    assert g["cond"]["inputs"]["width"] == 960 and "tail" in g and joined == [[src["id"], part["id"]]]
    # the video it follows is as it was, a result of its own; the follow-up is a new one, above it
    feed = client.get("/api/jobs").json()
    assert [j["id"] for j in feed["jobs"]] == [new["id"], src["id"]] and feed["counts"]["video"] == 2
    assert "sequence" not in client.get(f"/api/jobs/{src['id']}").json() or not client.get(f"/api/jobs/{src['id']}").json().get("sequence")
    assert (tmp_path / "jobs" / src["id"] / "clip.mp4").is_file()
    # a follow-up of the follow-up: joined from the three clips themselves, starting on the saved last frame
    third = _follow(client, new["id"], prompt="open sea").json()
    again = _wait(client, third["id"], {"done", "failed"})
    assert again["status"] == "done" and again["continues"] == new["id"] and cut == [src["id"]]
    assert joined[-1] == [src["id"], part["id"], again["parts"][1]["id"]]
    assert again["params"]["frames"] == 124 + 73 + 73 - 2
    # redo: only its own part, never the video it follows
    assert client.post(f"/api/jobs/{third['id']}/redo", json={"from": 1}).status_code == 400
    assert client.post(f"/api/jobs/{third['id']}/redo", json={"from": 2, "prompt": "open sea, at dusk"}).status_code == 200
    redone = _wait(client, third["id"], {"done", "failed"})
    assert redone["status"] == "done" and redone["parts"][0]["id"] == new["id"] and "at dusk" in redone["params"]["prompt"]
    # deleting a follow-up takes its own part and leaves what it follows; deleting what it follows leaves the follow-up playing
    assert client.delete(f"/api/jobs/{third['id']}").status_code == 200
    store = client.app.state.store
    assert store.load(redone["parts"][1]["id"]) is None and store.load(new["id"]) and store.load(src["id"])
    assert client.delete(f"/api/jobs/{src['id']}").status_code == 200
    left = client.get(f"/api/jobs/{new['id']}").json()
    assert left["status"] == "done" and left["parts"][0] is None and (tmp_path / "jobs" / new["id"] / "clip.mp4").is_file()
    assert client.post(f"/api/jobs/{new['id']}/redo", json={"from": 2}).status_code == 409
    assert client.get("/api/stats").status_code == 200


def test_only_a_finished_video_of_its_own_can_be_followed(svc, monkeypatch):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    monkeypatch.setattr(ch, "last_frame", lambda clip, dest, ffmpeg="ffmpeg": Path(dest).write_bytes(PNG))
    pic = _post(client, {"kind": "image", "prompt": "a mug"}).json()
    _wait(client, pic["id"], {"done"})
    assert _follow(client, pic["id"]).status_code == 400
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    done = _wait(client, seq["id"], {"done"})
    assert _follow(client, done["parts"][0]["id"]).status_code == 400    # a part: follow its sequence
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, kid["id"], {"done"})
    assert _follow(client, kid["id"]).status_code == 400                 # an enhanced version: follow the original
    assert client.post("/api/jobs/20261129-000000-ffffff/continue", json={"prompt": "x"}).status_code == 404
    # a sequence is followed from its last part's own saved frame, and the follow-up is enhanced clip by clip
    new = _follow(client, seq["id"]).json()
    whole = _wait(client, new["id"], {"done", "failed"})
    assert whole["status"] == "done"
    names = dict((up, src) for src, up in engine.uploaded)
    assert names[engine.graphs[-1]["first"]["inputs"]["image"]] == "tail.png"
    before = len(engine.graphs)
    e = client.post(f"/api/jobs/{new['id']}/enhance")
    assert e.status_code == 201 and e.json()["sequence"] == 3
    assert _wait(client, e.json()["id"], {"done", "failed"})["status"] == "done"
    assert len(engine.graphs) == before + 1                              # the two shared clips were enhanced already
    # removing the follow-up's enhanced version leaves the clips the sequence's own still shows
    store = client.app.state.store
    shared = store.load(kid["id"])["sequence"]["parts"]
    assert client.delete(f"/api/jobs/{e.json()['id']}").status_code == 200
    assert all(store.load(k) for k in shared) and store.load(kid["id"])


def test_a_record_that_lists_itself_does_not_send_the_join_round(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    store = vs.Store(vs.Settings().jobs)
    a, b = "20261129-000000-aaaaaa", "20261129-000001-aaaaaa"
    store.save({"id": a, "kind": "video", "status": "done", "params": {}, "created": 0.0, "sequence": {"parts": [b, a]}})
    store.save({"id": b, "kind": "video", "status": "done", "params": {}, "created": 1.0, "sequence": {"parts": [a]}})
    assert len(store.leaves(a)) < 10 and store.leaves("20261129-999999-aaaaaa") == ["20261129-999999-aaaaaa"]


def test_the_page_offers_a_follow_up_on_a_finished_video():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('data-act="continue"', "function openCont(", '"/continue"', 'data-act="cont-go"', "Follows an earlier video",
                 "The video this follows"):
        assert part in page, part


def test_what_to_make_is_one_row_of_tabs_over_one_panel():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    # one tablist for Video, Image, Sequence and Enhance: going to Enhance does not swap in another row without Sequence
    assert page.count('aria-label="What to make"') == 1 and "data-leave" not in page
    row = page[page.index('aria-label="What to make"'):page.index("</span>", page.index('aria-label="What to make"'))]
    assert [w for w in ("Video", "Image", "Sequence", "Enhance") if ">" + w + "<" in row] == ["Video", "Image", "Sequence", "Enhance"]
    # the enhance pane lives inside the same panel as the forms
    panel = page[page.index('id="create-panel"'):page.index('<div class="feedhead">')]
    assert 'id="form"' in panel and 'id="seq-form"' in panel and 'id="enhance-panel"' in panel
    for part in ("function syncMaker(", "function morph(", "function feedBusy(", "prefers-reduced-motion: reduce",
                 "const maker = (v) =>", "if (feedView && soft) refresh();"):
        assert part in page, part


# -- follow-ups: what an adversarial review found (2026-11-29) --------------------

def _cut(monkeypatch):
    cut = []
    monkeypatch.setattr(ch, "last_frame", lambda clip, dest, ffmpeg="ffmpeg": (cut.append(Path(clip).parent.name), Path(dest).write_bytes(PNG)))
    return cut


def test_a_clips_own_enhanced_versions_are_never_a_follow_ups_to_delete(svc, monkeypatch):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    _cut(monkeypatch)
    store = client.app.state.store
    src = _post(client, {"prompt": "a harbour", "seconds": 3}).json()
    _wait(client, src["id"], {"done"})
    own = client.post(f"/api/jobs/{src['id']}/enhance").json()
    _wait(client, own["id"], {"done"})
    new = _follow(client, src["id"]).json()
    _wait(client, new["id"], {"done"})
    before = len(engine.graphs)
    e = client.post(f"/api/jobs/{new['id']}/enhance").json()
    # while it is made, the clip's own card shows no enhancement of its own under way, and can still be enhanced
    assert [k["id"] for k in client.get(f"/api/jobs/{src['id']}").json()["enhanced"]] == [own["id"]]
    _wait(client, e["id"], {"done"})
    kids = store.load(e["id"])["sequence"]["parts"]
    assert len(engine.graphs) == before + 2 and own["id"] not in kids    # the clip's own version is not borrowed
    assert all(store.load(k)["for_seq"] == e["id"] for k in kids)
    assert [k["id"] for k in client.get(f"/api/jobs/{src['id']}").json()["enhanced"]] == [own["id"]]
    # made another way: what the first way made for the follow-up is swept, the clip's own version is not
    other = client.post(f"/api/jobs/{new['id']}/enhance", json={"enhance_strength": 0.8}).json()
    _wait(client, other["id"], {"done"})
    assert client.delete(f"/api/jobs/{e['id']}").status_code == 200
    assert store.load(own["id"]) and not any(store.load(k) for k in kids)
    assert client.delete(f"/api/jobs/{other['id']}").status_code == 200
    assert client.delete(f"/api/jobs/{new['id']}").status_code == 200
    assert store.load(own["id"]) and store.load(src["id"])
    assert [j["id"] for j in store.all() if j.get("enhances")] == [own["id"]]


def test_a_follow_up_is_never_rendered_for_a_join_that_cannot_be_made(svc, monkeypatch, tmp_path):
    client, engine = svc()
    joined = _joiner(client)
    cut = _cut(monkeypatch)
    store, worker = client.app.state.store, client.app.state.worker
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    _wait(client, seq["id"], {"done"})
    first = _follow(client, seq["id"]).json()
    _wait(client, first["id"], {"done"})
    assert worker.stop()                                # hold the queue
    second = _follow(client, first["id"]).json()
    # nothing a waiting follow-up is built on can be deleted or made again under it, however far back
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 409
    assert client.delete(f"/api/jobs/{first['id']}").status_code == 409
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2}).status_code == 409
    # stopping the follow-up stops its own part and nothing it follows
    assert client.post(f"/api/jobs/{second['id']}/cancel").status_code == 200
    assert store.load(seq["id"])["status"] == "done" and store.load(first["id"])["status"] == "done"
    assert client.delete(f"/api/jobs/{second['id']}").status_code == 200
    worker.stopping = False
    worker.wake.set()
    again_run = threading.Thread(target=worker.run, daemon=True)  # the worker's own thread has ended
    again_run.start()
    # the video it follows is made again: the follow-up keeps its own file, and is one clip from now on
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2}).status_code == 200
    _wait(client, seq["id"], {"done"})
    assert store.leaves(first["id"]) == [first["id"]]
    again = _follow(client, first["id"]).json()
    done = _wait(client, again["id"], {"done", "failed"})
    assert done["status"] == "done" and joined[-1] == [first["id"], done["parts"][1]["id"]]
    assert cut == [] or cut[-1] != seq["id"]            # it started on the follow-up's own last frame
    r = client.post(f"/api/jobs/{first['id']}/enhance")
    assert r.status_code in (409, 503) and (r.status_code == 503 or "taken apart" in r.json()["detail"])
    # deleted altogether: a follow-up of the follow-up still joins, from the follow-up's own file
    assert client.delete(f"/api/jobs/{again['id']}").status_code == 200
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 200
    last = _follow(client, first["id"]).json()
    done = _wait(client, last["id"], {"done", "failed"})
    assert done["status"] == "done" and joined[-1] == [first["id"], done["parts"][1]["id"]] and cut[-1] == first["id"]
    assert done["seconds_taken"] < 60                   # its own part and the join, not the earlier video's hours
    worker.stop()                                       # the fixture only joins the worker's own thread
    again_run.join(10)
    assert not again_run.is_alive()


def test_what_can_be_followed_and_how_is_checked_before_anything_is_queued(svc, monkeypatch):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    _cut(monkeypatch)
    store = client.app.state.store
    made = client.post("/api/presets", json={"name": "P", "kind": "video", "params": {"prompt": "its own words"}}).json()
    src = _post(client, {"prompt": "a", "seconds": 3, "model": "s3.safetensors", "width": 960, "height": 544}).json()
    _wait(client, src["id"], {"done"})
    kid = client.post(f"/api/jobs/{src['id']}/enhance").json()
    _wait(client, kid["id"], {"done"})
    assert "enhanced version" in _follow(client, kid["id"]).json()["detail"]
    pic = _post(client, {"kind": "image", "prompt": "a mug"}).json()
    _wait(client, pic["id"], {"done"})
    assert "only a video" in _follow(client, pic["id"]).json()["detail"]
    assert client.put(f"/api/jobs/{src['id']}/archive", json={"archived": True}).status_code == 200
    assert _follow(client, src["id"]).status_code == 409
    client.put(f"/api/jobs/{src['id']}/archive", json={"archived": False})
    # a record that does not say its length cannot be followed
    odd = store.load(src["id"])
    frames = odd["params"].pop("frames")
    store.save(odd)
    assert _follow(client, src["id"]).status_code == 400
    odd["params"]["frames"] = frames
    store.save(odd)
    # the model and size are the video's; a preset is named only while the words are its own; the seed is drawn
    new = _follow(client, src["id"], prompt="other words", preset=made["id"]).json()
    part = store.load(new["parts"][1]["id"])
    assert (part["params"]["model"], part["params"]["width"], part["params"]["seconds"]) == ("s3.safetensors", 960, 3.0)
    assert "preset" not in part and part["params"]["seed"] >= 0 and new["clips"] == 2
    _wait(client, new["id"], {"done"})
    assert _follow(client, src["id"], seconds=None).json()["parts"][1]["params"]["seconds"] == 5.0
    # the queue's ceiling
    assert client.app.state.worker.stop()
    while sum(1 for j in store.all() if j["status"] == "queued" and not vs.is_sequence(j)) < vs.MAX_QUEUED:
        assert _follow(client, src["id"]).status_code == 201
    assert _follow(client, src["id"]).status_code == 429


def test_a_sequence_keeps_its_prompts_apart_one_per_clip(svc, monkeypatch):
    client, engine = svc()
    _joiner(client)
    _cut(monkeypatch)
    store = client.app.state.store
    made = client.post("/api/presets", json={"name": "Leaves", "kind": "video", "params": {"prompt": "the boat leaves", "negative": "fog"}}).json()
    seq = _sequence(client, [{"prompt": "dawn over the bay", "seconds": 5},
                             {"prompt": "the boat leaves", "negative": "fog", "seconds": 3, "preset": made["id"]}]).json()
    assert [(w["prompt"], w["negative"], w["seconds"], w["preset_name"]) for w in seq["words"]] == [
        ("dawn over the bay", "", 5.2, None), ("the boat leaves", "fog", 3.0, "Leaves")]
    _wait(client, seq["id"], {"done"})
    # a follow-up carries the earlier video's prompts, each still its own, and adds its own
    new = _follow(client, seq["id"], prompt="open sea").json()
    assert [w["prompt"] for w in new["words"]] == ["dawn over the bay", "the boat leaves", "open sea"]
    _wait(client, new["id"], {"done"})
    # a redo with other words changes that clip's prompt and no other
    assert client.post(f"/api/jobs/{new['id']}/redo", json={"from": 2, "prompt": "open sea, at dusk"}).status_code == 200
    again = _wait(client, new["id"], {"done"})
    assert [w["prompt"] for w in again["words"]] == ["dawn over the bay", "the boat leaves", "open sea, at dusk"]
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2, "prompt": "the boat stays"}).status_code == 200
    assert [w["prompt"] for w in _wait(client, seq["id"], {"done"})["words"]] == ["dawn over the bay", "the boat stays"]
    # they were written down: deleting the earlier video does not lose them
    assert client.delete(f"/api/jobs/{seq['id']}").status_code == 200
    assert [w["prompt"] for w in client.get(f"/api/jobs/{new['id']}").json()["words"]] == ["dawn over the bay", "the boat leaves", "open sea, at dusk"]
    # a record from before the prompts were written down reads them from its clips
    clip = _post(client, {"prompt": "a lone gull", "seconds": 3}).json()
    _wait(client, clip["id"], {"done"})
    old = _follow(client, clip["id"], prompt="it lands").json()
    record = store.load(old["id"])
    record.pop("words")
    store.save(record)
    assert [w["prompt"] for w in client.get(f"/api/jobs/{old['id']}").json()["words"]] == ["a lone gull", "it lands"]
    assert "words" not in client.get(f"/api/jobs/{clip['id']}").json()
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ("function wordsHtml(", "function several(", 'class="pwords"', "Prompts · in the order they play", "Copy all", "#work.solo #jobs { align-items: stretch; }"):
        assert part in page, part


def test_an_anchored_enhancement_starts_on_the_frame_it_is_given_and_saves_its_last():
    names = dict(model="m", text_encoder="t", vae="v", distill_lora="d", lora="l")
    p = {"width": 1344, "height": 768, "frames": 124, "seed": 7}
    plain = en.build("video", "src.mp4", p, **names)
    g = en.build("video", "src.mp4", p, **names, anchor="first.png", tail_prefix="beast-video/x-tail")
    assert "anchor" not in plain and "tail" not in plain
    # the frame is an ordinary first-frame guide at full strength, ahead of the enhancer's own
    a = g["anchor"]["inputs"]
    assert g["anchor"]["class_type"] == "LTXVAddGuide" and (a["frame_idx"], a["strength"]) == (0, 1.0)
    assert a["image"] == ["anchor_fit", 0] and g["anchor_img"]["inputs"]["image"] == "first.png"
    assert (g["anchor_fit"]["inputs"]["width"], g["anchor_fit"]["inputs"]["height"]) == (1344, 768)
    assert (a["positive"], a["negative"], a["latent"]) == (
        plain["guide"]["inputs"]["positive"], plain["guide"]["inputs"]["negative"], plain["guide"]["inputs"]["latent"])
    assert [g["guide"]["inputs"][k] for k in ("positive", "negative", "latent")] == [["anchor", 0], ["anchor", 1], ["anchor", 2]]
    # the last frame that is shown (after the padding is cut), not the last one the model drew
    assert g["tailpick"]["inputs"] == {"image": ["cut", 0], "batch_index": 123, "length": 1}
    # unpadded (8n+1 frames already): the decoder's own output, its last frame
    g = en.build("video", "src.mp4", dict(p, frames=129), **names, tail_prefix="beast-video/x-tail")
    assert "cut" not in g and g["tailpick"]["inputs"] == {"image": ["frames", 0], "batch_index": 128, "length": 1}
    assert g["tail"]["inputs"]["filename_prefix"] == "beast-video/x-tail"
    pic = en.build("image", "src.png", {"width": 1920, "height": 1920, "seed": 7}, **names, anchor="first.png")
    assert "anchor" not in pic                                  # a picture has no part before it
    for node in g.values():
        for v in node["inputs"].values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                assert v[0] in g, v


def test_an_enhanced_sequence_carries_each_part_on_from_the_one_before(svc):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    assert client.get("/api/settings").json()["settings"]["enhance_anchor"] is True
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3},
                             {"prompt": "c", "seconds": 3}]).json()
    _wait(client, seq["id"], {"done"})
    store, before = client.app.state.store, len(engine.graphs)
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, kid["id"], {"done", "failed"})["status"] == "done"
    kids = store.load(kid["id"])["sequence"]["parts"]
    graphs = engine.graphs[before:]
    # in order, each after the one before it; the first has nothing to carry on from
    assert ["anchor" in g for g in graphs] == [False, True, True] and all("tail" in g for g in graphs)
    assert [store.load(k)["params"].get("anchor") or "" for k in kids] == ["", kids[0], kids[1]]
    assert [store.load(k).get("after") for k in kids] == [None, kids[0], kids[1]]
    assert [g["save"]["inputs"]["filename_prefix"] for g in graphs] == [f"beast-video/{k}" for k in kids]
    # the same way again: nothing is enhanced twice
    again = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    _wait(client, again["id"], {"done", "failed"})
    assert len(engine.graphs) == before + 3 and store.load(again["id"])["sequence"]["parts"] == kids
    # each part on its own, when asked: a different enhancement of every part but the first
    count = len(engine.graphs)
    apart = client.post(f"/api/jobs/{seq['id']}/enhance", json={"enhance_anchor": False}).json()
    assert _wait(client, apart["id"], {"done", "failed"})["status"] == "done"
    own = store.load(apart["id"])["sequence"]["parts"]
    assert own[0] == kids[0] and not set(own[1:]) & set(kids)
    assert ["anchor" in g for g in engine.graphs[count:]] == [False, False]
    assert all(not store.load(k).get("after") for k in own)
    # a redo from part 2 takes parts 2 and 3's enhancements; the new ones carry on from part 1's
    assert client.delete(f"/api/jobs/{apart['id']}").status_code == 200
    assert client.post(f"/api/jobs/{seq['id']}/redo", json={"from": 2}).status_code == 200
    _wait(client, seq["id"], {"done", "failed"})
    count = len(engine.graphs)
    third = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, third["id"], {"done", "failed"})["status"] == "done"
    new = store.load(third["id"])["sequence"]["parts"]
    assert new[0] == kids[0] and len(engine.graphs) == count + 2
    assert store.load(new[1])["params"]["anchor"] == kids[0] and store.load(new[2])["params"]["anchor"] == new[1]


def test_an_anchored_part_never_runs_when_the_part_before_it_failed(svc):
    client, engine = svc()
    _with_enhancer(engine)
    _joiner(client)
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    _wait(client, seq["id"], {"done"})
    store, before = client.app.state.store, len(engine.graphs)
    engine.fail_at = before + 1                                          # the first part's enhancement
    kid = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    failed = _wait(client, kid["id"], {"done", "failed"})
    assert failed["status"] == "failed" and failed["error"].startswith("part 1 of 2:")
    second = store.load(store.load(kid["id"])["sequence"]["parts"][1])
    assert second["status"] == "held" and len(engine.graphs) == before     # a refused graph is not recorded
    assert client.get("/api/jobs").json()["active"] == 0
    again = client.post(f"/api/jobs/{seq['id']}/enhance").json()
    assert _wait(client, again["id"], {"done", "failed"})["status"] == "done"
    assert ["anchor" in g for g in engine.graphs[-2:]] == [False, True]


# -- how long is left, and favorites ---------------------------------------------

def _waiting_job(store, jid, kind, created, status="queued", **more):
    base = {"prompt": "p", "negative": "", "steps": 40, "width": 1024, "height": 1024, "model": "m"}
    params = dict(base, **more.pop("params", {}))
    store.save(dict({"id": jid, "kind": kind, "status": status, "params": params, "created": created}, **more))


def test_time_left_goes_by_renders_like_it_and_by_the_queue(tmp_path):
    store, t = vs.Store(tmp_path / "jobs"), 1_800_000_000.0
    for i, took in enumerate((100.0, 300.0, 200.0)):                    # the median is what counts: 200
        _fake_done(store, f"20261101-00000{i}-aaaaaa", "video", took, t + i, frames=120)
    _fake_done(store, "20261101-000005-aaaaaa", "image", 30.0, t + 5, steps=50)
    now = t + 1000
    # running: what is expected less what is spent, before its own pace can say anything
    _waiting_job(store, "20261101-000010-aaaaaa", "video", now - 60, status="running", started=now - 50,
                 progress=0.0, params={"frames": 120})
    # waiting: everything ahead of it, then its own time; a clip twice as long is scaled from its family
    _waiting_job(store, "20261101-000011-aaaaaa", "image", now - 30, params={"steps": 50})
    _waiting_job(store, "20261101-000012-aaaaaa", "video", now - 20, params={"frames": 240})
    eta = vs.estimates(store.all(), now)
    assert eta["20261101-000010-aaaaaa"] == {"eta_seconds": 150, "eta_wait": None}
    assert eta["20261101-000011-aaaaaa"] == {"eta_seconds": 180, "eta_wait": 150}
    assert eta["20261101-000012-aaaaaa"] == {"eta_seconds": 580, "eta_wait": 180}
    # further along, its own pace counts for as much as its progress: half way after 50 s
    store.update("20261101-000010-aaaaaa", progress=0.5)
    assert vs.estimates(store.all(), now)["20261101-000010-aaaaaa"]["eta_seconds"] == round(0.5 * 150 + 0.5 * 50)
    # past what was expected, only its own pace is left to go by
    store.update("20261101-000010-aaaaaa", started=now - 400, progress=0.8)
    assert vs.estimates(store.all(), now)["20261101-000010-aaaaaa"]["eta_seconds"] == 100
    store.update("20261101-000010-aaaaaa", progress=0.0)            # and with no pace either, nothing is said,
    late = vs.estimates(store.all(), now)                           # for it or for anything behind it
    assert late == {}


def test_no_estimate_is_made_up_and_a_sequence_ends_with_its_last_part(tmp_path):
    store, t = vs.Store(tmp_path / "jobs"), 1_800_000_000.0
    now = t + 1000
    _waiting_job(store, "20261101-000020-aaaaaa", "video", now - 5, params={"frames": 72})
    assert vs.estimates(store.all(), now) == {}                       # nothing like it was ever made here
    _fake_done(store, "20261101-000001-aaaaaa", "video", 90.0, t, frames=72)
    parts = ["20261101-000020-aaaaaa", "20261101-000021-aaaaaa"]
    store.update(parts[0], part_of="20261101-000019-aaaaaa", part=1)
    _waiting_job(store, parts[1], "video", now - 4, part_of="20261101-000019-aaaaaa", part=2, params={"frames": 72})
    _waiting_job(store, "20261101-000019-aaaaaa", "video", now - 6, sequence={"parts": parts}, params={"frames": 143})
    _waiting_job(store, "20261101-000022-aaaaaa", "video", now - 3, status="held", params={"frames": 72})
    eta = vs.estimates(store.all(), now)
    assert eta[parts[0]] == {"eta_seconds": 90, "eta_wait": 0} and eta[parts[1]] == {"eta_seconds": 180, "eta_wait": 90}
    assert eta["20261101-000019-aaaaaa"] == {"eta_seconds": 180, "eta_wait": 0}
    assert "20261101-000022-aaaaaa" not in eta                        # held: it is not in the queue
    for bad in ({"width": "wide"}, {"steps": 0}, {"frames": float("nan")}):   # a record edited by hand is passed over
        store.update(parts[1], params=dict(store.load(parts[1])["params"], **bad))
        assert parts[1] not in vs.estimates(store.all(), now)


def test_the_feed_says_how_long_is_left_while_something_waits(svc):
    client, engine = svc(hang=True)
    store = client.app.state.store
    _fake_done(store, "20261101-000001-aaaaaa", "video", 120.0, time.time() - 5000, frames=72,
               width=672, height=384, model=MODELS[0])
    a = _post(client, {"prompt": "one", "seconds": 3}).json()
    b = _post(client, {"prompt": "two", "seconds": 3}).json()
    _wait(client, a["id"], {"running"})
    shape = store.load(a["id"])["params"]
    store.update("20261101-000001-aaaaaa", params=dict(store.load("20261101-000001-aaaaaa")["params"],
                                                       **{k: shape[k] for k in ("width", "height", "frames", "steps", "model")}))
    feed = client.get("/api/jobs").json()
    by = {j["id"]: j for j in feed["jobs"]}
    assert 100 <= by[a["id"]]["eta_seconds"] <= 120 and by[a["id"]]["eta_wait"] is None
    assert by[b["id"]]["eta_wait"] == by[a["id"]]["eta_seconds"] and by[b["id"]]["eta_seconds"] == by[b["id"]]["eta_wait"] + 120
    assert feed["eta_seconds"] == by[b["id"]]["eta_seconds"]
    assert client.get(f"/api/jobs/{b['id']}").json()["eta_seconds"] == by[b["id"]]["eta_seconds"]
    assert "eta_seconds" not in by["20261101-000001-aaaaaa"]
    client.post(f"/api/jobs/{b['id']}/cancel"); client.post(f"/api/jobs/{a['id']}/cancel")
    _wait(client, a["id"], {"cancelled", "failed"})
    assert client.get("/api/jobs").json()["eta_seconds"] is None


def test_a_result_is_starred_and_shows_in_favorites_latest_first(svc):
    client, engine = svc()
    _with_enhancer(engine)
    a = _wait(client, _post(client, {"prompt": "rain", "seconds": 1}).json()["id"], {"done"})
    b = _wait(client, _post(client, {"kind": "image", "prompt": "a mug"}).json()["id"], {"done"})
    c = _wait(client, _post(client, {"kind": "image", "prompt": "a kettle"}).json()["id"], {"done"})
    kid = _wait(client, client.post(f"/api/jobs/{a['id']}/enhance").json()["id"], {"done"})
    assert client.get("/api/jobs?favorites=1").json()["jobs"] == [] and client.get("/api/jobs").json()["favorites"] == 0
    for bad in ({}, {"favorite": "yes"}, {"favorite": 1}, []):
        assert client.put(f"/api/jobs/{a['id']}/favorite", json=bad).status_code == 400
    assert client.put("/api/jobs/20000101-000000-000000/favorite", json={"favorite": True}).status_code == 404
    assert client.put(f"/api/jobs/{kid['id']}/favorite", json={"favorite": True}).status_code == 400   # the original's to star
    put = client.put(f"/api/jobs/{b['id']}/favorite", json={"favorite": True})
    assert put.status_code == 200 and put.json()["favorite"] > 0
    time.sleep(0.01)
    assert client.put(f"/api/jobs/{a['id']}/favorite", json={"favorite": True}).json()["enhanced"][0]["id"] == kid["id"]
    fav = client.get("/api/jobs?favorites=1").json()
    assert [j["id"] for j in fav["jobs"]] == [a["id"], b["id"]]          # the latest starred first, not the newest made
    assert fav["counts"] == {"video": 1, "image": 1} and fav["total"] == 2 and fav["favorites"] == 2
    assert [j["id"] for j in client.get("/api/jobs?favorites=1&kind=image").json()["jobs"]] == [b["id"]]
    assert [j["id"] for j in client.get("/api/jobs?favorites=1&q=rain").json()["jobs"]] == [a["id"]]
    # it stays in the feed, where it was
    feed = client.get("/api/jobs").json()
    assert [j["id"] for j in feed["jobs"]] == [c["id"], b["id"], a["id"]] and feed["counts"] == {"video": 1, "image": 2}
    assert [bool(j["favorite"]) for j in feed["jobs"]] == [False, True, True]
    # archived, it leaves Favorites with its star on, and comes back with it
    assert client.put(f"/api/jobs/{a['id']}/archive", json={"archived": True}).json()["favorite"]
    assert [j["id"] for j in client.get("/api/jobs?favorites=1").json()["jobs"]] == [b["id"]]
    assert client.get("/api/jobs").json()["favorites"] == 1
    assert [j["id"] for j in client.get("/api/jobs?archived=1&favorites=1").json()["jobs"]] == [a["id"]]   # the archive is the archive
    client.put(f"/api/jobs/{a['id']}/archive", json={"archived": False})
    assert client.get("/api/jobs").json()["favorites"] == 2
    # the star comes off; deleting a favorite takes it from the list
    off = client.put(f"/api/jobs/{b['id']}/favorite", json={"favorite": False})
    assert off.status_code == 200 and off.json()["favorite"] is None
    assert client.delete(f"/api/jobs/{a['id']}").status_code == 200
    assert client.get("/api/jobs?favorites=1").json()["jobs"] == []
    assert client.get("/api/jobs").json()["favorites"] == 0


def test_only_a_finished_result_of_its_own_is_starred(svc):
    client, engine = svc(hang=True)
    _joiner(client)
    a = _post(client, {"prompt": "one", "seconds": 3}).json()
    assert client.put(f"/api/jobs/{a['id']}/favorite", json={"favorite": True}).status_code == 409
    assert client.put(f"/api/jobs/{a['id']}/favorite", json={"favorite": False}).status_code == 200
    seq = _sequence(client, [{"prompt": "a", "seconds": 3}, {"prompt": "b", "seconds": 3}]).json()
    part = client.app.state.store.load(seq["id"])["sequence"]["parts"][0]
    assert client.put(f"/api/jobs/{part}/favorite", json={"favorite": True}).status_code == 400


def test_the_page_shows_time_left_and_has_favorites():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for part in ('data-lib="favorites"', 'data-act="favorite"', '"/favorite"', "&favorites=1", 'id="n-fav"',
                 "eta_seconds", "eta_wait", "function etaWords", " so far", "done around"):
        assert part in page, part


# ---- the page without the engine (scripts/video.sh page) ---------------------------
# The page is a core surface: results stay viewable while the card belongs to
# an LLM. So it must start with no engine installed and nothing on the GPU.

def _video_sh(tmp_path, *args, **extra):
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if not k.startswith("BEAST_VIDEO_")}
    env.update(BEAST_VIDEO_HOME=str(tmp_path / "home"), BEAST_VIDEO_DIR=str(tmp_path / "clips"),
               BEAST_VIDEO_PORT=str(extra.pop("port")), BEAST_VIDEO_ENGINE_PORT="9", OPENBEAST_PYTHON=sys.executable,
               XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    env.update(extra)
    p = subprocess.run(["bash", str(REPO / "scripts" / "video.sh"), *args], capture_output=True, text=True,
                       env=env, timeout=90)
    return p.returncode, p.stdout + p.stderr


def _free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_the_page_starts_without_an_engine_and_says_so(tmp_path):
    import json
    import urllib.request
    port = _free_port()
    try:
        rc, out = _video_sh(tmp_path, "page", port=port)
        assert rc == 0 and "engine stopped: results, presets and settings only" in out, out
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            h = json.loads(r.read())
        assert h["ok"] is True and h["engine"] is False, h
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            assert r.status == 200
        rc, out = _video_sh(tmp_path, "status", port=port)
        assert "engine      down" in out and "beast-diffusion up" in out, out
        rc, again = _video_sh(tmp_path, "page", port=port)                 # idempotent
        assert rc == 0 and "page up" in again, again
        rc, out = _video_sh(tmp_path, "engine-down", port=port)            # nothing to stop: the page stays
        assert rc == 0, out
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert r.status == 200
    finally:
        rc, out = _video_sh(tmp_path, "down", port=port)
    assert rc == 0 and "stopped beast-diffusion" in out, out


def test_a_page_unit_for_another_home_is_never_started_or_stopped(tmp_path):
    # On the rig the real beast-diffusion-page.service is enabled. Its name is
    # fixed per user, but it serves the home `autostart on` wrote into it: a
    # second home (this test's) must start its own detached page and leave the
    # unit alone, or `page` waits on a bind file the unit never writes here and
    # `down` stops the rig's real page.
    import json
    import os
    import urllib.request
    fake = tmp_path / "bin"
    fake.mkdir()
    calls = tmp_path / "systemctl.calls"
    (fake / "systemctl").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{calls}"\n'
        'case "$*" in\n'
        '  *"show -p Environment"*) echo "BEAST_VIDEO_HOME=/elsewhere/beast-video BEAST_VIDEO_PORT=3010" ;;\n'
        "esac\n"
        "exit 0\n")                                   # enabled, active, start and stop all "succeed"
    (fake / "systemctl").chmod(0o755)
    path = f"{fake}{os.pathsep}{os.environ.get('PATH', '')}"
    port = _free_port()
    try:
        rc, out = _video_sh(tmp_path, "page", port=port, PATH=path)
        assert rc == 0 and "engine stopped" in out, out
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert json.loads(r.read())["ok"] is True
        rc, out = _video_sh(tmp_path, "status", port=port, PATH=path)
        assert "autostart   off" in out, out
    finally:
        rc, out = _video_sh(tmp_path, "down", port=port, PATH=path)
    assert rc == 0 and "stopped beast-diffusion" in out and "its unit" not in out, out
    made = calls.read_text().splitlines()
    assert not [c for c in made if c.split()[1:2] in (["start"], ["stop"], ["enable"], ["disable"])], made


def test_the_page_never_starts_on_an_empty_folder_when_the_data_is_required(tmp_path):
    # The unit sets BEAST_VIDEO_REQUIRE_DATA=1: the data drive is mounted nofail,
    # and a page started before it unlocks would show an empty catalog.
    rc, out = _video_sh(tmp_path, "page", port=_free_port(), BEAST_VIDEO_REQUIRE_DATA="1")
    assert rc != 0 and "is not there (is the data drive mounted?)" in out, out
    assert not (tmp_path / "clips").exists()


def test_up_without_an_engine_points_at_the_page(tmp_path):
    rc, out = _video_sh(tmp_path, "up", port=_free_port())
    assert rc != 0 and "the page alone: scripts/video.sh page" in out, out


def _fake_engine(tmp_path):
    """An "installed" engine whose python records a launch, plus an
    nvidia-smi showing one 25 GB compute app (gpu_holders refuses then)."""
    import os
    home = tmp_path / "home"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "ComfyUI").mkdir()
    launched = tmp_path / "launched"
    py = home / "venv" / "bin" / "python"
    py.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{launched}"\n')
    py.chmod(0o755)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    smi = fake / "nvidia-smi"
    smi.write_text('#!/usr/bin/env bash\n[[ "$*" == *query-compute-apps* ]] && echo "4242, 25000, llama-server"\nexit 0\n')
    smi.chmod(0o755)
    return launched, f"{fake}{os.pathsep}{os.environ.get('PATH', '')}"


def test_up_refuses_under_an_eval_arm_and_ignore_lease_overrides(tmp_path):
    # gpu_holders sees only processes already on the card; an eval arm
    # between two cells shows none. The eval-arm lock (a hand-written one
    # counts as live) stops `up` before the engine is launched.
    launched, path = _fake_engine(tmp_path)
    lock = tmp_path / "eval-arm.lock"
    lock.write_text("")
    env = dict(port=_free_port(), PATH=path, OPENBEAST_EVAL_LOCK=str(lock),
               OPENBEAST_RUN_DIR=str(tmp_path / "run"))
    rc, out = _video_sh(tmp_path, "up", **dict(env))
    assert rc != 0 and "an eval arm is running on this host" in out and "--ignore-lease" in out, out
    assert not launched.exists()
    # --ignore-lease: the operator looked. The next guard (a 25 GB process on
    # the card) is then what stops it: the lock was passed, nothing launched.
    rc, out = _video_sh(tmp_path, "up", "--ignore-lease", **dict(env))
    assert rc != 0 and "the GPU is in use" in out and "eval arm" not in out, out
    assert not launched.exists()
    lock.unlink()
    rc, out = _video_sh(tmp_path, "up", **dict(env))            # negative control: no lock
    assert rc != 0 and "the GPU is in use" in out and "eval arm" not in out, out
    rc, out = _video_sh(tmp_path, "up", "--bogus", **dict(env))
    assert rc != 0 and "usage: video.sh up [--ignore-lease]" in out, out


@pytest.mark.skipif(not os.path.exists("/proc/self/stat"),
                    reason="gpu-lease.sh tells a live holder by /proc (Linux)")
def test_up_refuses_under_somebody_elses_gpu_lease(tmp_path):
    import subprocess
    import time
    launched, path = _fake_engine(tmp_path)
    run = tmp_path / "run"
    run.mkdir()
    lease_sh = REPO / "scripts" / "gpu-lease.sh"
    env = {**os.environ, "OPENBEAST_RUN_DIR": str(run), "OPENBEAST_LEASE_VRAM_FLOOR": "999999999"}
    holder = subprocess.Popen(["bash", "-c", '"$1" acquire "campaign X" >/dev/null 2>&1; exec sleep 60',
                               "_", str(lease_sh)], env=env)
    try:
        end = time.monotonic() + 10
        while time.monotonic() < end and "campaign X" not in (
                (run / "gpu.lease").read_text() if (run / "gpu.lease").exists() else ""):
            time.sleep(0.05)
        rc, out = _video_sh(tmp_path, "up", port=_free_port(), PATH=path, OPENBEAST_RUN_DIR=str(run),
                            OPENBEAST_EVAL_LOCK=str(tmp_path / "none.lock"))
        assert rc != 0 and "the GPU lease is HELD" in out and "campaign X" in out, out
        assert not launched.exists()
        assert "campaign X" in (run / "gpu.lease").read_text()      # checked, never taken or touched
    finally:
        holder.kill()
        holder.wait(timeout=10)


def test_the_script_keeps_the_page_apart_from_the_engine_and_the_stack():
    sh = (REPO / "scripts" / "video.sh").read_text()
    unit = sh[sh.index("<<UNITEOF"):sh.index("\nUNITEOF")]
    assert "page --foreground" in unit and "Restart=always" in unit and "BEAST_VIDEO_REQUIRE_DATA=1" in unit
    assert "main.py" not in unit                    # the unit never starts the engine
    assert "cmd_autostart on || true" in sh         # install turns it on
    for cmd in ("page)", "engine-down)", "install-page)", "autostart)"):
        assert cmd in sh, cmd


def test_start_sh_keeps_the_page_up_and_stop_sh_leaves_it_alone():
    import subprocess
    start = (REPO / "start.sh").read_text()
    hook = start[start.index("# beast-diffusion's page (BEAST_DIFFUSION_PAGE"):start.index('echo "Starting Open WebUI..."')]
    assert 'scripts/video.sh" page' in hook and "WARNING" in hook and "exit" not in hook     # never fatal
    assert "video" not in (REPO / "stop.sh").read_text()                                    # not a child of the stack
    conf = (REPO / "scripts" / "lib" / "conf.sh").read_text()
    block = conf[conf.index('BEAST_DIFFUSION_PAGE="${OPENBEAST_BEAST_DIFFUSION_PAGE'):conf.index("export BEAST_DIFFUSION_PAGE")]
    for given, want in (("", "auto"), ("TRUE", "true"), ("off", "false"), ("maybe", "auto"), ("false # no", "false")):
        out = subprocess.run(["bash", "-c", '_ob_conf_value() { [[ -n "$V" ]] && printf "%s" "$V"; }\n' + block
                              + '\nprintf "%s" "$BEAST_DIFFUSION_PAGE"'], capture_output=True, text=True,
                             env={"V": given, "PATH": "/usr/bin:/bin"}).stdout
        assert out == want, (given, out)


# ── the shared parameter checks, and the page's copies of the engine's limits ──

def test_clips_and_pictures_share_one_seed_bound_the_page_can_send_exactly():
    from video import params as vp
    assert vp.MAX_SEED == 2 ** 53 - 1 == 9007199254740991
    for clean in (lambda p: wf.clean_params(dict(p, prompt="x")), lambda p: im.clean_params(dict(p, prompt="x"))):
        assert clean({"seed": vp.MAX_SEED})["seed"] == vp.MAX_SEED
        assert clean({"seed": ""})["seed"] == -1
        for bad in (2 ** 53, 2 ** 63 - 1, -2, "x"):
            with pytest.raises(wf.ParamError, match="seed"):
                clean({"seed": bad})
    # one ParamError, one set of checks: image.py no longer reaches into workflow's privates
    assert wf.ParamError is vp.ParamError is im.ParamError
    src = (REPO / "agents" / "video" / "image.py").read_text()
    assert "_LONE" not in src and "from .workflow" not in src
    with pytest.raises(wf.ParamError, match="no image model"):
        im.clean_params({"prompt": "x"}, models=[])
    with pytest.raises(wf.ParamError, match="no denoiser model"):
        wf.clean_params({"prompt": "x"}, models=[])
    assert wf.clean_params({"prompt": "a\ud800b "})["prompt"] == "ab"


def test_a_seed_past_2_53_is_refused_over_http(svc):
    client, _ = svc()
    r = _post(client, {"prompt": "x", "seed": 2 ** 53})
    assert r.status_code == 400 and "seed" in r.json()["detail"]


def test_the_page_fallbacks_match_the_engine_they_copy(svc):
    from video import chain as ch_
    from video import params as vp
    page = (REPO / "agents" / "video" / "page.html").read_text()
    lim = re.search(r"const LIMITS = \{ fps: (\d+), frame_step: (\d+), frame_base: (\d+), max_parts: (\d+), max_seed: (\d+) \}", page)
    assert lim, "the page's LIMITS fallback moved"
    assert tuple(map(int, lim.groups())) == (wf.FPS, wf.FRAME_STEP, wf.FRAME_BASE, ch_.MAX_PARTS, vp.MAX_SEED)
    eo = re.search(r'const ENH_OPTS = \{ video_sides: \[([\d, ]+)\], image_sides: \[([\d, ]+)\], samplers: \[([^\]]+)\], min_steps: (\d+), max_steps: (\d+) \}', page)
    assert eo, "the page's ENH_OPTS fallback moved"
    nums = lambda t: tuple(int(x) for x in t.split(","))
    assert nums(eo.group(1)) == en.VIDEO_SIDES and nums(eo.group(2)) == en.IMAGE_SIDES
    assert tuple(x.strip().strip('"') for x in eo.group(3).split(",")) == en.SAMPLERS
    assert (int(eo.group(4)), int(eo.group(5))) == (en.MIN_STEPS, en.MAX_STEPS)
    for fallback in re.findall(r"max_pixels: (\d+) \}", page):
        assert int(fallback) == wf.MAX_PIXELS
    # and the server publishes the same, so the fallbacks only matter before it answers
    client, _ = svc()
    cfg = client.get("/api/config").json()
    assert {k: cfg["limits"][k] for k in ("fps", "frame_step", "frame_base", "max_parts", "max_seed")} == dict(
        fps=wf.FPS, frame_step=wf.FRAME_STEP, frame_base=wf.FRAME_BASE, max_parts=ch_.MAX_PARTS, max_seed=vp.MAX_SEED)
    assert cfg["enhance_options"] == {"video_sides": list(en.VIDEO_SIDES), "image_sides": list(en.IMAGE_SIDES),
                                      "samplers": list(en.SAMPLERS), "min_steps": en.MIN_STEPS, "max_steps": en.MAX_STEPS}
    # nothing on the page hard-codes them any more
    assert "SEQ_MAX" not in page and "from 4 to 16" not in page
    assert "Math.round(sec * 24)" not in page


def test_the_page_rests_in_a_background_tab_and_catches_up_when_shown():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    assert "if (document.hidden) return pollLater(loadItem);" in page
    assert "if (document.hidden) return pollLater(refresh);" in page
    assert "setInterval(() => { if (!document.hidden) loadStats(); }, 30000);" in page
    assert "setInterval(() => { if (!document.hidden) loadConfig(); }, 15000);" in page
    assert "if (pollWaiting) { pollWaiting = false; clearTimeout(timer); refresh(); }" in page


def test_the_page_keeps_its_aria_contracts():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    # the modal keeps the focus, the menu moves with Up and Down, every tab row with Left and Right
    assert '$("enh-pop").addEventListener("keydown"' in page and 'e.key !== "Tab"' in page
    assert '$("ver-menu").addEventListener("keydown"' in page and '"ArrowUp", "ArrowDown"' in page
    assert "closest('[role=\"tablist\"] > [role=\"tab\"]')" in page
    static = [t for t in re.findall(r'<button type="button" role="tab"[^>]*>', page) if 'data-act="ver"' not in t]
    assert len(static) >= 15
    for tab in static:                          # the version tabs swap the picture in place: no panel to name
        assert "aria-controls=" in tab, tab
    # progress is a progressbar with a value, and a phase change is announced once
    assert 'role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' in page
    assert 'aria-live="polite" data-phase' in page
    assert "Is this Mac on the tailnet" not in page and page.count("Is this device on the tailnet?") >= 2


def test_ids_from_the_server_are_escaped_in_markup():
    page = (REPO / "agents" / "video" / "page.html").read_text()
    for raw in ("""'<option value="' + x.id + '"'""", """data-id="' + j.id + '\"""", """data-pick="' + k.id + '\"""",
                """'#/catalog/' + r.id + '\"""", """title="' + d.day + ": \"""", """'<span class="pill ' + j.status + '">'"""):
        assert raw not in page, raw
    assert """data-id="' + esc(j.id) + '\"""" in page
    for raw in ("""href="#/catalog/' + one.id""", """id="cont-preset-' + id + '""", """id="cont-words-' + id + '"""):
        assert raw not in page, raw


# ── where the weights and clips are, and a pinned, offline-capable install (U067-9, U067-10) ──

def _status_in(repo, tmp_path, **extra):
    """`video.sh status` from a throwaway copy of the scripts it reads, so an
    openbeast.conf can be written next to it (never the real checkout's)."""
    import os
    import shutil
    import subprocess
    (repo / "scripts" / "lib").mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO / "scripts" / "video.sh", repo / "scripts" / "video.sh")
    shutil.copy(REPO / "scripts" / "lib" / "weights.sh", repo / "scripts" / "lib" / "weights.sh")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("BEAST_VIDEO_", "OPENBEAST_WEIGHTS"))}
    env.update(BEAST_VIDEO_HOME=str(tmp_path / "home"), BEAST_VIDEO_PORT="9", HOME=str(tmp_path / "h"),
               XDG_CONFIG_HOME=str(tmp_path / "xdg"), PATH="/usr/bin:/bin")
    env.update(extra)
    p = subprocess.run(["bash", str(repo / "scripts" / "video.sh"), "status"], capture_output=True,
                       text=True, env=env, timeout=60)
    out = p.stdout + p.stderr
    got = dict(re.findall(r"^(weights|clips) +(\S+)", out, re.M))
    return got.get("weights"), got.get("clips"), out


def test_the_script_names_no_machine_s_mount_path():
    sh = (REPO / "scripts" / "video.sh").read_text()
    assert "/mnt/" not in sh and "9100" not in sh


def test_weights_and_clips_default_to_the_stack_s_weights_dir_and_the_home(tmp_path):
    repo = tmp_path / "repo"
    w, c, out = _status_in(repo, tmp_path, OPENBEAST_WEIGHTS_DIR=str(tmp_path / "w"))
    assert w == str(tmp_path / "w"), out                      # WEIGHTS_DIR, as lib/weights.sh resolves it
    assert c == f"{tmp_path / 'home'}/data/data/jobs", out
    # openbeast.conf's keys come next (the rig names its data drive there) …
    (repo / "openbeast.conf").write_text('BEAST_VIDEO_WEIGHTS="~/drive/weights"   # the data drive\n'
                                         "BEAST_VIDEO_DIR=/drive/bv\nWEIGHTS_DIR=/elsewhere\n")
    w, c, out = _status_in(repo, tmp_path)
    assert (w, c) == (f"{tmp_path / 'h'}/drive/weights", "/drive/bv/data/jobs"), out
    # … and the environment wins over both
    w, c, out = _status_in(repo, tmp_path, BEAST_VIDEO_WEIGHTS="/e/w", BEAST_VIDEO_DIR="/e/d")
    assert (w, c) == ("/e/w", "/e/d/data/jobs"), out


def test_a_hand_run_uses_the_folders_the_page_unit_was_written_with(tmp_path):
    # The unit `autostart on` wrote is what the running page uses. With no env
    # and no conf, a hand-run `up` must not point the engine elsewhere.
    repo = tmp_path / "repo"
    unit = tmp_path / "xdg" / "systemd" / "user" / "beast-diffusion-page.service"
    unit.parent.mkdir(parents=True)
    unit.write_text(f"[Service]\nEnvironment=BEAST_VIDEO_HOME={tmp_path / 'home'}\n"
                    "Environment=BEAST_VIDEO_WEIGHTS=/unit/w\nEnvironment=BEAST_VIDEO_DIR=/unit/d\n")
    w, c, out = _status_in(repo, tmp_path, OPENBEAST_WEIGHTS_DIR=str(tmp_path / "w"))
    assert (w, c) == ("/unit/w", "/unit/d/data/jobs"), out
    # a unit written for ANOTHER home is not this install's record
    unit.write_text("[Service]\nEnvironment=BEAST_VIDEO_HOME=/other\nEnvironment=BEAST_VIDEO_WEIGHTS=/unit/w\n")
    w, c, out = _status_in(repo, tmp_path, OPENBEAST_WEIGHTS_DIR=str(tmp_path / "w"))
    assert w == str(tmp_path / "w"), out
    # and the unit still records the resolved values
    sh = (REPO / "scripts" / "video.sh").read_text()
    body = sh[sh.index("<<UNITEOF"):sh.index("\nUNITEOF")]
    assert "Environment=BEAST_VIDEO_WEIGHTS=$WEIGHTS" in body and "Environment=BEAST_VIDEO_DIR=$BEAST_VIDEO_DIR" in body


def _lock_pkgs(path):
    pkgs, cur = {}, None
    for line in path.read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", line)
        if m:
            cur = re.sub(r"[-_.]+", "-", m.group(1)).lower()
            pkgs[cur] = {"version": m.group(2), "hashes": []}
        elif cur and (h := re.match(r"^\s+--hash=sha256:([0-9a-f]{64})", line)):
            pkgs[cur]["hashes"].append(h.group(1))
        else:
            assert not line.startswith("-"), f"option line in the lock: {line}"   # no --index-url etc.
    return pkgs


def test_the_engine_lock_pins_every_package_by_hash_and_matches_its_inputs():
    import hashlib
    d = REPO / "scripts" / "video"
    req, lock = (d / "requirements.txt").read_text(), _lock_pkgs(d / "requirements.lock")
    assert len(lock) > 50 and all(p["hashes"] for p in lock.values())
    pins = {"torch": "2.13.0+cu130", "torchvision": "0.28.0+cu130", "torchaudio": "2.11.1"}
    for name, version in pins.items():
        assert f"{name}=={version}" in req.splitlines()
        assert lock[name]["version"] == version
    for script in (d / "lock.sh", REPO / "scripts/video.sh"):
        assert "https://download.pytorch.org/whl/cu130" in script.read_text()
    # every direct requirement is in the lock
    for line in req.splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if m:
            assert re.sub(r"[-_.]+", "-", m.group(1)).lower() in lock, line
    # ComfyUI's requirements.txt below the marker is the one video.sh checks at COMFY_REF
    section = req.split("# ---- ComfyUI requirements.txt at COMFY_REF (verbatim) ----\n", 1)[1]
    sh = (REPO / "scripts" / "video.sh").read_text()
    want = re.search(r'^COMFY_REQ_SHA256="([0-9a-f]{64})"$', sh, re.M).group(1)
    assert hashlib.sha256(section.encode()).hexdigest() == want


def test_install_takes_every_package_from_a_lock_and_never_unpinned():
    sh = (REPO / "scripts" / "video.sh").read_text()
    install = sh[sh.index("cmd_install() {"):sh.index("\n}\n", sh.index("cmd_install() {"))]
    assert "--require-hashes --no-deps" in install and '--only-binary :all: "${src_args[@]}" -r "$ENGINE_LOCK"' in install
    assert "pip install -q torch" not in sh and '-r "$BV_HOME/ComfyUI/requirements.txt"' not in sh
    assert "--upgrade pip" not in sh
    assert '"$REPO/scripts/pydeps.sh" install' in sh                     # the page: agents/requirements.lock
    assert "python-multipart" not in sh.split("install_page_env() {")[1].split("\n}\n")[0]
    reqs = (REPO / "agents" / "requirements.txt").read_text()
    assert re.search(r"^python-multipart==\S+$", reqs, re.M)


def _install(tmp_path, *args, py_ok=True, **extra):
    import os
    import subprocess
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "python3.12").write_text(f"#!/bin/sh\nexit {0 if py_ok else 1}\n")
    (fake / "python3.12").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BEAST_VIDEO_")}
    env.update(BEAST_VIDEO_HOME=str(tmp_path / "home"), BEAST_VIDEO_DIR=str(tmp_path / "clips"),
               OPENBEAST_PYTHON=str(fake / "python3.12"), XDG_CONFIG_HOME=str(tmp_path / "xdg"),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    env.update(extra)
    p = subprocess.run(["bash", str(REPO / "scripts" / "video.sh"), "install", *args], capture_output=True,
                       text=True, env=env, timeout=60)
    return p.returncode, p.stdout + p.stderr


def test_install_refuses_a_python_the_lock_was_not_resolved_for(tmp_path):
    rc, out = _install(tmp_path, py_ok=False)
    assert rc != 0 and "the one target" in out and "requirements.lock is resolved for" in out, out
    assert not (tmp_path / "home" / "ComfyUI").exists()


def test_install_with_a_wheelhouse_never_reaches_for_the_network(tmp_path):
    import subprocess
    rc, out = _install(tmp_path, "--wheelhouse", str(tmp_path / "nope"))
    assert rc != 0 and "is not a staged beast-diffusion" in out, out
    rc, out = _install(tmp_path, "--bogus")
    assert rc != 0 and "unknown option: --bogus" in out, out
    # A staged folder whose bare repo lacks the pinned commit: ComfyUI is taken
    # from the folder (never GitHub), and the missing commit is an error.
    wh = tmp_path / "wh"
    for d in ("engine-wheels", "page-wheels"):
        (wh / d).mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--bare", str(wh / "ComfyUI.git")], check=True)
    rc, out = _install(tmp_path, BEAST_VIDEO_WHEELHOUSE=str(wh))
    assert rc != 0 and f"cloning ComfyUI from {wh}/ComfyUI.git" in out, out
    assert f"could not fetch ComfyUI a14e815c1f72 from {wh}/ComfyUI.git" in out, out
    assert "github.com" not in out


def test_stage_fills_what_an_offline_install_reads():
    sh = (REPO / "scripts" / "video.sh").read_text()
    stage = sh[sh.index("cmd_stage() {"):sh.index("\n}\n", sh.index("cmd_stage() {"))]
    for part in ('"$dir/ComfyUI.git"', '"$dir/engine-wheels"', '"$dir/page-wheels"', '"$dir/MANIFEST"'):
        assert part in stage, part
    assert "download -q --disable-pip-version-check --require-hashes --no-deps" in stage
    assert "pydeps.sh\" wheelhouse" in stage
    assert "mapfile" not in sh                                            # stage runs under macOS's bash 3.2 too


# -- the guards in front of every route: Host pinning, cross-site writes, upload size --

def test_a_write_from_another_sites_page_is_refused(svc):
    client, _ = svc()
    body = {"data": {"params": json.dumps({"prompt": "x"})}}
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"},
                    {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                    {"Sec-Fetch-Site": "cross-site", "Origin": "http://testserver"}):
        r = client.post("/api/jobs", headers=headers, **body)
        assert r.status_code == 403, (headers, r.text)
        assert "another site" in r.json()["detail"]
    for path in ("/api/jobs/20260101-000000-abcdef/cancel", "/api/jobs/20260101-000000-abcdef/redo"):
        assert client.post(path, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.delete("/api/jobs/20260101-000000-abcdef",
                         headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.put("/api/settings", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert not client.get("/api/jobs").json()["jobs"]                    # nothing was queued
    # reading stays open to a cross-site GET (a link, an <img>): it changes nothing
    assert client.get("/api/jobs", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def test_the_pages_own_writes_and_a_plain_client_pass(svc):
    client, _ = svc()
    body = {"data": {"params": json.dumps({"prompt": "x"})}}
    for headers in ({"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
                    {"Origin": "http://testserver"},            # an older browser: Origin only
                    {"Sec-Fetch-Site": "same-origin"}, {}):    # curl and scripts send neither
        r = client.post("/api/jobs", headers=headers, **body)
        assert r.status_code == 201, (headers, r.text)


@pytest.mark.parametrize("origin,host,same", [
    ("http://testserver", "testserver", True),
    ("https://rig.example.ts.net:8448", "rig.example.ts.net:8448", True),
    ("https://rig.example.ts.net:8448", "rig.example.ts.net", True),       # a proxy that drops the port
    ("https://rig.example.ts.net:8446", "rig.example.ts.net:8448", False),  # another service, same name
    ("https://rig.example.ts.net", "rig.example.ts.net:443", True),
    ("http://192.0.2.10:3010", "192.0.2.10:3010", True),
    ("http://[::1]:3010", "[0:0:0:0:0:0:0:1]:3010", True),
    ("http://evil.example", "testserver", False),
    ("null", "testserver", False),
    ("", "testserver", False),
])
def test_same_origin(origin, host, same):
    assert vs.same_origin(origin, host) is same


def test_the_host_header_is_pinned(tmp_path, monkeypatch):
    monkeypatch.setenv("BEAST_VIDEO_DIR", str(tmp_path))
    monkeypatch.delenv("BEAST_VIDEO_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("OPENBEAST_BIND", raising=False)
    app = vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False)
    for base in ("http://evil.example:3010", "http://testserver", "http://192.0.2.10:3010"):
        r = TestClient(app, base_url=base).get("/api/jobs")
        assert r.status_code == 400 and "BEAST_VIDEO_ALLOWED_HOSTS" in r.text, base
    for base in ("http://127.0.0.1:3010", "http://localhost:3010", "https://rig.example.ts.net:8448"):
        assert TestClient(app, base_url=base).get("/healthz").status_code == 200, base
    # BEAST_VIDEO_BIND=tailnet: bound to an address, dialled by that literal (rebinding needs a name)
    monkeypatch.setenv("OPENBEAST_BIND", "192.0.2.10")
    monkeypatch.setenv("BEAST_VIDEO_ALLOWED_HOSTS", "beast")
    app = vs.create_app(vs.Settings(), engine=FakeEngine(), start_worker=False)
    for base in ("http://192.0.2.10:3010", "http://beast:3010"):
        assert TestClient(app, base_url=base).get("/healthz").status_code == 200, base
    assert TestClient(app, base_url="http://evil.example:3010").get("/healthz").status_code == 400


def test_an_upload_is_capped_before_it_is_read(svc, monkeypatch):
    client, _ = svc()
    monkeypatch.setattr(vs, "MAX_UPLOAD_BYTES", 1000)
    big = PNG + b"\0" * 2000
    for path, files in (("/api/jobs", {"first": ("a.png", big, "image/png")}),
                        ("/api/sequences", {"first": ("a.png", big, "image/png")}),
                        ("/api/enhance", {"picture": ("a.png", big, "image/png")})):
        r = client.post(path, files=files)
        assert r.status_code == 413, (path, r.text)
    r = client.post("/api/jobs", content=iter([b"--x--\r\n"]),
                    headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 411                                           # chunked: no length to check
    assert vs.MAX_UPLOAD_BYTES < 1001 and vs.MAX_IMAGE_BYTES * 2 < 2 * 1024 ** 3


def test_a_results_url_changes_when_it_is_made_again():
    one = {"id": "20260101-000000-abcdef", "kind": "video", "status": "done", "params": {}, "finished": 1000.5}
    first = vs.public(one)["video"]
    assert first.startswith("files/20260101-000000-abcdef/clip.mp4?v=")
    assert vs.public(dict(one, finished=2000.25))["video"] != first       # a redo: the browser fetches anew
    img = vs.public(dict(one, kind="image"))["image"]
    assert img.startswith("files/20260101-000000-abcdef/image.png?v=")


def test_a_new_job_folder_never_lands_on_another(tmp_path, monkeypatch):
    store = vs.Store(tmp_path / "jobs")
    ids = iter(["20260101-000000-aaaaaa", "20260101-000000-aaaaaa", "20260101-000000-bbbbbb"])
    (store.root / "20260101-000000-aaaaaa").mkdir()
    monkeypatch.setattr(vs, "new_job_id", lambda: next(ids))
    jid, d = store.new_dir()
    assert jid == "20260101-000000-bbbbbb" and d.is_dir() and d.parent == store.root


def test_the_official_enhance_base_can_be_renamed(monkeypatch):
    monkeypatch.setenv("BEAST_ENHANCE_OFFICIAL_MODEL", "ltx-2.5-22b-dev-int8-v2.safetensors")
    official = vs.Settings().enhance_bases["official"]
    assert official["model"] == "ltx-2.5-22b-dev-int8-v2.safetensors"
    assert official["distill_lora"] == "ltx-2.5-22b-distilled-lora-450-bf16.safetensors"


def test_a_follow_up_is_refused_when_its_video_is_archived_meanwhile(svc):
    client, _ = svc()
    src = _post(client, {"prompt": "a harbour at dawn", "seconds": 3}).json()
    _wait(client, src["id"], {"done"})
    store = client.app.state.store
    real, calls = store.load, []

    def load(jid):
        j = real(jid)
        if jid == src["id"]:
            calls.append(jid)
            if len(calls) > 1 and j:                 # the look under the lock: put away since
                j = dict(j, archived=time.time())
        return j
    store.load = load
    r = _follow(client, src["id"])
    assert r.status_code == 409 and "archive" in r.json()["detail"]
    store.load = real
    assert not [j for j in store.all() if j.get("continues")]


def test_the_page_refuses_a_silent_fallback_from_the_folder_used_last(tmp_path):
    # The default data folder falls back to ~/beast-video/data when the data
    # drive is not mounted: a page started that way shows an empty catalog.
    run = tmp_path / "home" / "run"
    run.mkdir(parents=True)
    (run / "data.dir").write_text(str(tmp_path / "drive" / "beast-video") + "\n")   # its drive: gone
    rc, out = _video_sh(tmp_path, "page", port=_free_port())
    assert rc != 0 and "is missing now (is the data drive mounted?)" in out, out
    assert "BEAST_VIDEO_FORCE_DIR=1" in out and not (tmp_path / "clips").exists()


def test_up_honours_an_eval_runs_gpu_lease(tmp_path):
    import os
    home = tmp_path / "home"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "ComfyUI").mkdir()
    (home / "venv" / "bin" / "python").write_text("#!/bin/sh\nexit 1\n")
    (home / "venv" / "bin" / "python").chmod(0o755)
    stack = tmp_path / "stack"
    (stack / "scripts").mkdir(parents=True)
    (stack / "scripts" / "gpu-lease.sh").write_text("echo 'HELD by pid 4242 — T2 campaign'\nexit 4\n")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "nvidia-smi").write_text("#!/bin/sh\nexit 0\n")              # an empty card: only the lease says no
    (fake / "nvidia-smi").chmod(0o755)
    rc, out = _video_sh(tmp_path, "up", port=_free_port(), BEAST_VIDEO_LEASE_REPO=str(stack),
                        PATH=f"{fake}{os.pathsep}{os.environ.get('PATH', '')}")
    assert rc != 0 and "a measured job owns the card" in out and "T2 campaign" in out, out
    assert "engine starting" not in out and not (home / "run" / "engine.pid").exists()
