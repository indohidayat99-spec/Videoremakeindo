"""Ambil transkrip + beberapa frame dari video referensi.

Video referensi HANYA dipakai untuk dianalisis (transkrip + contoh frame).
File video/audio aslinya dihapus setelah diproses dan tidak pernah dipakai
ulang di video hasil.
"""
import glob
import json
import os
import re
import subprocess
from pathlib import Path

from .config import WHISPER_MODEL

_whisper = None


def _whisper_model():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(WHISPER_MODEL, device="auto", compute_type="int8")
    return _whisper


def transcribe(media: Path, log=print) -> tuple[str, str]:
    """Kembalikan (teks, kode_bahasa)."""
    log(f"Mentranskrip audio dengan Whisper ({WHISPER_MODEL})… ini bisa beberapa menit")
    segments, info = _whisper_model().transcribe(str(media), vad_filter=True)
    text = " ".join(s.text.strip() for s in segments).strip()
    return text, info.language


def probe_duration(media: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(media)],
            capture_output=True, text=True, check=True).stdout.strip()
        return float(out)
    except Exception:
        return 0.0


def extract_frames(media: Path, out_dir: Path, count: int = 6) -> list[str]:
    """Ambil beberapa frame (lebar 480px) tersebar merata untuk analisis visual."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = probe_duration(media)
    if dur <= 0:
        return []
    frames = []
    for i in range(count):
        t = dur * (i + 0.5) / count
        f = out_dir / f"frame_{i}.jpg"
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(media),
             "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(f)])
        if r.returncode == 0 and f.exists():
            frames.append(f.name)
    return frames


def _vtt_to_text(path: str) -> str:
    lines, last = [], None
    for raw in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if (not line or "-->" in line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE"))
                or line.isdigit()):
            continue
        line = re.sub(r"<[^>]+>", "", line).strip()
        if line and line != last:
            lines.append(line)
            last = line
    # subtitle otomatis YouTube sering mengulang baris sebelumnya
    out = []
    for line in lines:
        if out and line.startswith(out[-1]):
            out[-1] = line
        elif not out or not out[-1].endswith(line):
            out.append(line)
    return " ".join(out)


def ingest_url(url: str, work: Path, log=print) -> dict:
    import yt_dlp

    work.mkdir(parents=True, exist_ok=True)
    log("Membaca info video…")
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as y:
            info = y.extract_info(url, download=False)
    except Exception as e:
        msg = str(e)
        if "confirm you" in msg or "bot" in msg.lower() or "Sign in" in msg:
            raise RuntimeError("YouTube memblokir server ini (dianggap bot). Unduh videonya di HP lalu "
                               "pakai tab 'Unggah file', atau tempel transkripnya di tab 'Tempel naskah'.")
        raise RuntimeError(f"Gagal membaca link: {msg[:300]}")

    meta = {
        "source": "url",
        "url": url,
        "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "description": (info.get("description") or "")[:2000],
        "duration": info.get("duration") or 0,
        "platform": info.get("extractor_key") or "",
    }

    # 1) Coba subtitle bawaan (cepat, tanpa Whisper)
    transcript, lang = "", ""
    subs = info.get("subtitles") or {}
    autos = info.get("automatic_captions") or {}
    pref = [info.get("language") or "", "id", "en"]
    pick = None
    for pool, auto in ((subs, False), (autos, True)):
        for code in pref + list(pool.keys()):
            if code and code in pool:
                pick = (code, auto)
                break
        if pick:
            break
    if pick:
        code, auto = pick
        log(f"Mengambil subtitle ({code}{', otomatis' if auto else ''})…")
        try:
            opts = {"quiet": True, "no_warnings": True, "skip_download": True,
                    "writesubtitles": not auto, "writeautomaticsub": auto,
                    "subtitleslangs": [code], "subtitlesformat": "vtt",
                    "outtmpl": str(work / "subs.%(ext)s")}
            with yt_dlp.YoutubeDL(opts) as y:
                y.download([url])
            files = glob.glob(str(work / "subs*.vtt"))
            if files:
                transcript, lang = _vtt_to_text(files[0]), code
            for f in files:
                os.remove(f)
        except Exception as e:  # lanjut ke Whisper
            log(f"Subtitle gagal diambil ({e}); beralih ke Whisper")

    # 2) Unduh video resolusi rendah untuk frame (+ audio untuk Whisper bila perlu)
    log("Mengunduh salinan resolusi rendah untuk dianalisis…")
    opts = {"quiet": True, "no_warnings": True,
            "format": "worst[height>=360][acodec!=none]/worst[acodec!=none]/worst",
            "outtmpl": str(work / "ref.%(ext)s")}
    media = None
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            y.download([url])
        found = [f for f in glob.glob(str(work / "ref.*")) if not f.endswith(".part")]
        media = Path(found[0]) if found else None
    except Exception as e:
        log(f"Gagal mengunduh media: {e}")

    frames = []
    if media:
        frames = extract_frames(media, work / "frames")
        if not transcript:
            transcript, lang = transcribe(media, log)
        if not meta["duration"]:
            meta["duration"] = probe_duration(media)
        media.unlink(missing_ok=True)

    if not transcript:
        raise RuntimeError("Tidak bisa mendapatkan transkrip dari video ini.")
    meta.update({"transcript": transcript, "language": lang, "frames": frames})
    return meta


def ingest_file(path: Path, work: Path, original_name: str, log=print) -> dict:
    frames = extract_frames(path, work / "frames")
    duration = probe_duration(path)
    transcript, lang = transcribe(path, log)
    path.unlink(missing_ok=True)
    if not transcript:
        raise RuntimeError("Tidak ada ucapan yang terdeteksi di file ini.")
    return {"source": "upload", "url": "", "title": Path(original_name).stem,
            "uploader": "", "description": "", "duration": duration, "platform": "upload",
            "transcript": transcript, "language": lang, "frames": frames}


def ingest_text(text: str, title: str) -> dict:
    """Pengguna menempelkan naskah/transkrip secara manual."""
    return {"source": "text", "url": "", "title": title or "Naskah manual", "uploader": "",
            "description": "", "duration": 0, "platform": "manual",
            "transcript": text.strip(), "language": "", "frames": []}


if __name__ == "__main__":  # uji cepat: python -m app.ingest <url>
    import sys
    print(json.dumps(ingest_url(sys.argv[1], Path("data/_test")), ensure_ascii=False, indent=2))
