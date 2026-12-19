"""Video Remix Studio – server web (FastAPI).

Jalankan:  uvicorn app.main:app --reload   lalu buka http://localhost:8000
"""
import hashlib
import hmac
import os
import shutil
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, ingest, render, storage, tts
from .config import CLAUDE_MODEL, PEXELS_API_KEY, ROOT

app = FastAPI(title="Video Remix Studio")
ai_pool = ThreadPoolExecutor(max_workers=2)      # analisis & penulisan naskah
render_pool = ThreadPoolExecutor(max_workers=1)  # render berat → satu per satu

# ------------------------------------------------------------------ password
# Bila APP_PASSWORD diisi (wajib saat online), semua halaman & API butuh login.
APP_PASSWORD = os.getenv("APP_PASSWORD", "")
_TOKEN = hmac.new(APP_PASSWORD.encode(), b"video-remix-studio", hashlib.sha256).hexdigest()
PUBLIC_PATHS = {"/login", "/manifest.json", "/icon-192.png", "/icon-512.png", "/style.css"}

LOGIN_HTML = """<!DOCTYPE html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Masuk – Video Remix Studio</title>
<link rel="stylesheet" href="/style.css"><link rel="manifest" href="/manifest.json"></head>
<body class="login"><form method="post" action="/login" class="card">
<h1>🎬 Video Remix Studio</h1>{err}
<input type="password" name="password" placeholder="Password" autofocus required>
<button class="primary">Masuk</button></form></body></html>"""


@app.middleware("http")
async def require_login(request: Request, call_next):
    if not APP_PASSWORD or request.url.path in PUBLIC_PATHS:
        return await call_next(request)
    if hmac.compare_digest(request.cookies.get("auth", ""), _TOKEN):
        return await call_next(request)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Sesi habis, muat ulang halaman lalu masuk lagi"}, status_code=401)
    return RedirectResponse("/login", status_code=303)


@app.get("/icon-{size}.png")
def icon(size: int):
    """Ikon aplikasi digambar saat diminta (tanpa file biner di repo)."""
    import io
    from fastapi.responses import Response
    from PIL import Image, ImageDraw
    n = 512 if size >= 512 else 192
    im = Image.new("RGB", (n, n), "#0f1115")
    d = ImageDraw.Draw(im)
    m, c, r = n * 0.2, n / 2, n * 0.12
    d.rounded_rectangle([m, n * 0.27, n - m, n * 0.73], radius=n * 0.08, fill="#ffcc33")
    d.polygon([(c - r * 0.7, c - r), (c - r * 0.7, c + r), (c + r, c)], fill="#0f1115")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return LOGIN_HTML.format(err="")


@app.post("/login")
def login(request: Request, password: str = Form(...)):
    if not hmac.compare_digest(password.encode(), APP_PASSWORD.encode()):
        time.sleep(1)
        return HTMLResponse(LOGIN_HTML.format(err='<p class="danger">Password salah</p>'), status_code=401)
    r = RedirectResponse("/", status_code=303)
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    # SameSite=None agar tetap jalan saat dibuka di dalam iframe halaman Hugging Face
    r.set_cookie("auth", _TOKEN, max_age=60 * 60 * 24 * 30, httponly=True,
                 secure=https, samesite="none" if https else "lax")
    return r


MEDIA_EXT = {".mp4", ".mov", ".webm", ".mkv", ".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


# ------------------------------------------------------------------ util

def _get(pid: str) -> dict:
    try:
        return storage.load(pid)
    except KeyError:
        raise HTTPException(404, "Proyek tidak ditemukan")


def _set_task(pid: str, state: str, message: str = "", error: str | None = None):
    def fn(p):
        p["task"] = {"state": state, "message": message, "error": error, "updated": time.time()}
    storage.update(pid, fn)


def _find_script(p: dict, sid: str) -> dict:
    for s in p["scripts"]:
        if s["id"] == sid:
            return s
    raise HTTPException(404, "Naskah tidak ditemukan")


def _set_video(pid: str, sid: str, **kw):
    def fn(p):
        for s in p["scripts"]:
            if s["id"] == sid:
                s.setdefault("video", {}).update(kw, updated=time.time())
    storage.update(pid, fn)


async def _save_upload(up: UploadFile, dest: Path, allowed: set[str]) -> Path:
    ext = Path(up.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(400, f"Jenis file {ext or '?'} tidak didukung")
    dest = dest.with_suffix(ext)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        while chunk := await up.read(1 << 20):
            f.write(chunk)
    return dest


@app.on_event("startup")
def _recover():
    """Tugas yang 'berjalan' saat server mati ditandai gagal."""
    for meta in storage.list_projects():
        def fn(p):
            if p["task"]["state"] == "running":
                p["task"] = {"state": "error", "message": "", "error": "Server dimulai ulang saat proses berjalan."}
            for s in p["scripts"]:
                v = s.get("video") or {}
                if v.get("state") in ("queued", "running"):
                    v.update(state="error", error="Server dimulai ulang saat render.")
        storage.update(meta["id"], fn)


# ------------------------------------------------------------------ meta & proyek

@app.get("/api/meta")
def meta():
    return {
        "model": CLAUDE_MODEL,
        "has_api_key": bool(os.getenv("ANTHROPIC_API_KEY")),
        "has_pexels": bool(PEXELS_API_KEY),
        "voices": tts.VOICES,
        "sub_styles": list(render.SUB_STYLES),
    }


class NewProject(BaseModel):
    name: str = ""


@app.get("/api/projects")
def projects():
    return storage.list_projects()


@app.post("/api/projects")
def create_project(body: NewProject):
    return storage.create_project(body.name)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    p = _get(pid)
    p["has_music"] = any(storage.project_dir(pid).glob("music.*"))
    return p


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    storage.delete_project(pid)
    return {"ok": True}


# ------------------------------------------------------------------ referensi & analisis

def _job_reference(pid: str, kind: str, value: str, title: str):
    work = storage.project_dir(pid) / "reference"
    log = lambda m: _set_task(pid, "running", m)
    try:
        log("Memulai…")
        if kind == "url":
            ref = ingest.ingest_url(value, work, log)
        elif kind == "file":
            ref = ingest.ingest_file(Path(value), work, title, log)
        else:
            ref = ingest.ingest_text(value, title)
        storage.update(pid, lambda p: p.update(reference=ref, analysis=None))
        _job_analyze(pid)
    except Exception as e:
        traceback.print_exc()
        _set_task(pid, "error", error=str(e))


def _job_analyze(pid: str):
    try:
        _set_task(pid, "running", "Claude menganalisis formula video…")
        p = storage.load(pid)
        analysis = ai.analyze(p["reference"], storage.project_dir(pid) / "reference" / "frames")
        storage.update(pid, lambda p: p.update(analysis=analysis))
        _set_task(pid, "done", "Analisis selesai")
    except Exception as e:
        traceback.print_exc()
        _set_task(pid, "error", error=str(e))


def _busy(p):
    if p["task"]["state"] == "running":
        raise HTTPException(409, "Masih ada proses yang berjalan di proyek ini")


@app.post("/api/projects/{pid}/reference")
async def set_reference(pid: str, url: str = Form(""), text: str = Form(""), title: str = Form(""),
                        file: UploadFile | None = File(None)):
    p = _get(pid)
    _busy(p)
    if file and file.filename:
        path = await _save_upload(file, storage.project_dir(pid) / "reference" / "upload",
                                  MEDIA_EXT | AUDIO_EXT)
        job = ("file", str(path), file.filename)
    elif url.strip():
        job = ("url", url.strip(), title)
    elif text.strip():
        job = ("text", text, title)
    else:
        raise HTTPException(400, "Isi link video, unggah file, atau tempel naskah")
    _set_task(pid, "running", "Antre…")
    ai_pool.submit(_job_reference, pid, *job)
    return {"ok": True}


@app.post("/api/projects/{pid}/analyze")
def reanalyze(pid: str):
    p = _get(pid)
    _busy(p)
    if not p.get("reference"):
        raise HTTPException(400, "Belum ada video referensi")
    _set_task(pid, "running", "Antre…")
    ai_pool.submit(_job_analyze, pid)
    return {"ok": True}


@app.put("/api/projects/{pid}/analysis")
def edit_analysis(pid: str, body: dict):
    _get(pid)
    return storage.update(pid, lambda p: p.update(analysis=body))


@app.get("/api/projects/{pid}/frames/{name}")
def frame(pid: str, name: str):
    f = storage.project_dir(pid) / "reference" / "frames" / Path(name).name
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)


# ------------------------------------------------------------------ naskah

class GenerateReq(BaseModel):
    count: int = 3
    language: str = "Indonesia"
    seconds: int = 60
    variation: str = "sedang"
    extra: str = ""


def _job_generate(pid: str, req: GenerateReq):
    try:
        p = storage.load(pid)
        scripts = ai.generate_scripts(p, req.count, req.language, req.seconds, req.variation,
                                      req.extra, log=lambda m: _set_task(pid, "running", m))
        for s in scripts:
            s["id"] = storage.new_id()
            s["created"] = time.time()
            s["video"] = {"state": "none"}
        storage.update(pid, lambda p: p["scripts"].extend(scripts))
        _set_task(pid, "done", f"{len(scripts)} naskah baru dibuat")
    except Exception as e:
        traceback.print_exc()
        _set_task(pid, "error", error=str(e))


@app.post("/api/projects/{pid}/generate")
def generate(pid: str, req: GenerateReq):
    p = _get(pid)
    _busy(p)
    if not p.get("analysis"):
        raise HTTPException(400, "Analisis video referensi dulu")
    req.count = max(1, min(req.count, 20))
    req.seconds = max(15, min(req.seconds, 600))
    _set_task(pid, "running", "Antre…")
    ai_pool.submit(_job_generate, pid, req)
    return {"ok": True}


@app.put("/api/projects/{pid}/scripts/{sid}")
def edit_script(pid: str, sid: str, body: dict):
    def fn(p):
        s = _find_script(p, sid)
        for k in ("title", "logline", "scenes", "caption", "hashtags"):
            if k in body:
                s[k] = body[k]
    return storage.update(pid, fn)


@app.delete("/api/projects/{pid}/scripts/{sid}")
def delete_script(pid: str, sid: str):
    shutil.rmtree(storage.project_dir(pid) / "renders" / sid, ignore_errors=True)
    shutil.rmtree(storage.project_dir(pid) / "uploads" / sid, ignore_errors=True)
    return storage.update(pid, lambda p: p.update(scripts=[s for s in p["scripts"] if s["id"] != sid]))


@app.post("/api/projects/{pid}/scripts/{sid}/scenes/{idx}/media")
async def scene_media(pid: str, sid: str, idx: int, file: UploadFile = File(...)):
    p = _get(pid)
    s = _find_script(p, sid)
    if not 0 <= idx < len(s["scenes"]):
        raise HTTPException(404, "Adegan tidak ada")
    path = await _save_upload(file, storage.project_dir(pid) / "uploads" / sid / f"scene_{idx}", MEDIA_EXT)
    def fn(p):
        _find_script(p, sid)["scenes"][idx]["custom_media"] = str(path)
    return storage.update(pid, fn)


@app.delete("/api/projects/{pid}/scripts/{sid}/scenes/{idx}/media")
def scene_media_clear(pid: str, sid: str, idx: int):
    def fn(p):
        sc = _find_script(p, sid)["scenes"][idx]
        if sc.get("custom_media"):
            Path(sc["custom_media"]).unlink(missing_ok=True)
        sc.pop("custom_media", None)
    return storage.update(pid, fn)


@app.get("/api/projects/{pid}/export.txt", response_class=PlainTextResponse)
def export(pid: str):
    p = _get(pid)
    out = [f"# {p['name']}\n"]
    for n, s in enumerate(p["scripts"], 1):
        out.append(f"\n==================== NASKAH {n}: {s['title']} ====================")
        out.append(f"Inti: {s.get('logline','')}\n")
        for i, sc in enumerate(s["scenes"], 1):
            out.append(f"[{i}] {sc['narration']}")
            out.append(f"    Visual: {sc.get('visual','')}")
            if sc.get("on_screen_text"):
                out.append(f"    Teks layar: {sc['on_screen_text']}")
        out.append(f"\nCaption: {s.get('caption','')}")
        out.append("Hashtag: " + " ".join("#" + h.lstrip("#") for h in s.get("hashtags", [])))
    return PlainTextResponse("\n".join(out), headers={
        "Content-Disposition": f'attachment; filename="naskah-{pid}.txt"'})


# ------------------------------------------------------------------ musik & render

@app.post("/api/projects/{pid}/music")
async def upload_music(pid: str, file: UploadFile = File(...)):
    _get(pid)
    for old in storage.project_dir(pid).glob("music.*"):
        old.unlink()
    await _save_upload(file, storage.project_dir(pid) / "music", AUDIO_EXT)
    return {"ok": True}


@app.delete("/api/projects/{pid}/music")
def delete_music(pid: str):
    for old in storage.project_dir(pid).glob("music.*"):
        old.unlink()
    return {"ok": True}


def _job_render(pid: str, sid: str, opts: dict):
    try:
        _set_video(pid, sid, state="running", message="Memulai…", error=None)
        p = storage.load(pid)
        s = _find_script(p, sid)
        music = next(storage.project_dir(pid).glob("music.*"), None)
        work = storage.project_dir(pid) / "renders" / sid
        out = render.render_script(s, work, opts, music,
                                   log=lambda m: _set_video(pid, sid, state="running", message=m))
        _set_video(pid, sid, state="done", message="Selesai", path=str(out),
                   version=int(time.time()))
    except Exception as e:
        traceback.print_exc()
        _set_video(pid, sid, state="error", error=str(e))


def _render_opts(voice_mode, voice, rate, sub_style, music_volume):
    if voice_mode not in ("edge", "silent", "upload"):
        raise HTTPException(400, "Mode suara tidak dikenal")
    return {"voice_mode": voice_mode, "voice": voice, "rate": rate,
            "sub_style": sub_style, "music_volume": music_volume}


@app.post("/api/projects/{pid}/scripts/{sid}/render")
async def render_one(pid: str, sid: str, voice_mode: str = Form("edge"),
                     voice: str = Form("id-ID-ArdiNeural"), rate: str = Form("+0%"),
                     sub_style: str = Form("kuning"), music_volume: float = Form(0.12),
                     voice_file: UploadFile | None = File(None)):
    p = _get(pid)
    s = _find_script(p, sid)
    if (s.get("video") or {}).get("state") in ("queued", "running"):
        raise HTTPException(409, "Video ini sedang dirender")
    opts = _render_opts(voice_mode, voice, rate, sub_style, music_volume)
    if voice_mode == "upload":
        if not (voice_file and voice_file.filename):
            raise HTTPException(400, "Unggah rekaman suara untuk mode ini")
        opts["voice_file"] = str(await _save_upload(
            voice_file, storage.project_dir(pid) / "uploads" / sid / "voice", AUDIO_EXT))
    _set_video(pid, sid, state="queued", message="Antre render…", error=None)
    render_pool.submit(_job_render, pid, sid, opts)
    return {"ok": True}


@app.post("/api/projects/{pid}/render-all")
def render_all(pid: str, voice_mode: str = Form("edge"), voice: str = Form("id-ID-ArdiNeural"),
               rate: str = Form("+0%"), sub_style: str = Form("kuning"),
               music_volume: float = Form(0.12), only_new: bool = Form(True)):
    p = _get(pid)
    if voice_mode == "upload":
        raise HTTPException(400, "Mode rekaman sendiri hanya bisa per video")
    opts = _render_opts(voice_mode, voice, rate, sub_style, music_volume)
    n = 0
    for s in p["scripts"]:
        st = (s.get("video") or {}).get("state")
        if st in ("queued", "running") or (only_new and st == "done"):
            continue
        _set_video(pid, s["id"], state="queued", message="Antre render…", error=None)
        render_pool.submit(_job_render, pid, s["id"], opts)
        n += 1
    return {"queued": n}


@app.get("/api/projects/{pid}/scripts/{sid}/video")
def video(pid: str, sid: str, download: int = 0):
    s = _find_script(_get(pid), sid)
    path = (s.get("video") or {}).get("path")
    if not path or not Path(path).exists():
        raise HTTPException(404, "Video belum dirender")
    safe = "".join(c if c.isalnum() or c in " -_" else "" for c in s["title"])[:60].strip() or sid
    return FileResponse(path, media_type="video/mp4",
                        filename=f"{safe}.mp4" if download else None)


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
