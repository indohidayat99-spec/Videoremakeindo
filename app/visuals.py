"""Latar visual per adegan: stok Pexels (bila ada API key) atau gradasi warna buatan sendiri."""
import colorsys
import hashlib
import random
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from .config import PEXELS_API_KEY, VIDEO_H, VIDEO_W

_used: set[str] = set()  # hindari klip yang sama dipakai berulang dalam satu sesi


def _download(url: str, out: Path) -> Path:
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(out, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    return out


def pexels_video(query: str, out_dir: Path, min_dur: float) -> Path | None:
    if not PEXELS_API_KEY or not query.strip():
        return None
    r = requests.get("https://api.pexels.com/videos/search",
                     headers={"Authorization": PEXELS_API_KEY},
                     params={"query": query, "orientation": "portrait", "per_page": 15, "size": "medium"},
                     timeout=30)
    if r.status_code != 200:
        return None
    vids = [v for v in r.json().get("videos", []) if str(v["id"]) not in _used]
    vids.sort(key=lambda v: (v.get("duration", 0) < min_dur, random.random()))
    for v in vids:
        files = [f for f in v.get("video_files", [])
                 if f.get("file_type") == "video/mp4" and (f.get("height") or 0) >= 1000]
        files.sort(key=lambda f: f.get("height") or 9999)
        if not files:
            continue
        _used.add(str(v["id"]))
        out = out_dir / f"pexels_v{v['id']}.mp4"
        return out if out.exists() else _download(files[0]["link"], out)
    return None


def pexels_photo(query: str, out_dir: Path) -> Path | None:
    if not PEXELS_API_KEY or not query.strip():
        return None
    r = requests.get("https://api.pexels.com/v1/search",
                     headers={"Authorization": PEXELS_API_KEY},
                     params={"query": query, "orientation": "portrait", "per_page": 15}, timeout=30)
    if r.status_code != 200:
        return None
    for p in r.json().get("photos", []):
        if str(p["id"]) in _used:
            continue
        _used.add(str(p["id"]))
        out = out_dir / f"pexels_p{p['id']}.jpg"
        return out if out.exists() else _download(p["src"]["large2x"], out)
    return None


def gradient_image(seed: str, out: Path) -> Path:
    """Latar abstrak (gradasi + bentuk kabur) yang warnanya ditentukan dari teks adegan."""
    h = int(hashlib.md5(seed.encode()).hexdigest(), 16)
    rnd = random.Random(h)
    hue = rnd.random()
    def rgb(hh, s, v):
        r, g, b = colorsys.hsv_to_rgb(hh % 1, s, v)
        return int(r * 255), int(g * 255), int(b * 255)
    w, hgt = VIDEO_W // 2, VIDEO_H // 2
    top, bot = rgb(hue, 0.6, 0.55), rgb(hue + 0.12, 0.8, 0.2)
    img = Image.new("RGB", (w, hgt))
    d = ImageDraw.Draw(img)
    for y in range(hgt):
        t = y / hgt
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3)))
    blobs = Image.new("RGB", (w, hgt), (0, 0, 0))
    bd = ImageDraw.Draw(blobs)
    for _ in range(6):
        cx, cy, r = rnd.randint(0, w), rnd.randint(0, hgt), rnd.randint(80, 260)
        bd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgb(hue + rnd.uniform(-0.1, 0.2), 0.7, 0.8))
    blobs = blobs.filter(ImageFilter.GaussianBlur(70))
    img = Image.blend(img, Image.composite(blobs, img, blobs.convert("L")), 0.6)
    img.resize((VIDEO_W, VIDEO_H), Image.LANCZOS).save(out, quality=92)
    return out


def scene_background(scene: dict, idx: int, out_dir: Path, min_dur: float, log=print) -> tuple[Path, str]:
    """Kembalikan (path, jenis) dengan jenis 'video' atau 'image'."""
    out_dir.mkdir(parents=True, exist_ok=True)
    custom = scene.get("custom_media")
    if custom and Path(custom).exists():
        kind = "video" if Path(custom).suffix.lower() in (".mp4", ".mov", ".webm", ".mkv") else "image"
        return Path(custom), kind
    q = scene.get("stock_keywords", "")
    try:
        v = pexels_video(q, out_dir, min_dur)
        if v:
            return v, "video"
        p = pexels_photo(q, out_dir)
        if p:
            return p, "image"
    except requests.RequestException as e:
        log(f"Pexels gagal untuk '{q}': {e}; memakai latar gradasi")
    return gradient_image(f"{idx}-{scene.get('visual','')}", out_dir / f"grad_{idx}.jpg"), "image"
