"""Voiceover per adegan dengan timing per kata (untuk subtitle).

Mode:
- "edge": suara neural Microsoft Edge (gratis, butuh internet).
- "upload": pengguna mengunggah rekaman suaranya sendiri per video (lihat render.py).
- "silent": tanpa suara; durasi diperkirakan dari jumlah kata (untuk di-dub manual nanti).
"""
import asyncio
import subprocess
from pathlib import Path

VOICES = {
    "id-ID-ArdiNeural": "Indonesia – Ardi (pria)",
    "id-ID-GadisNeural": "Indonesia – Gadis (wanita)",
    "ms-MY-OsmanNeural": "Melayu – Osman (pria)",
    "ms-MY-YasminNeural": "Melayu – Yasmin (wanita)",
    "en-US-AndrewMultilingualNeural": "English – Andrew (male)",
    "en-US-EmmaMultilingualNeural": "English – Emma (female)",
    "en-GB-RyanNeural": "English UK – Ryan (male)",
    "jv-ID-DimasNeural": "Jawa – Dimas (pria)",
    "jv-ID-SitiNeural": "Jawa – Siti (wanita)",
    "su-ID-JajangNeural": "Sunda – Jajang (pria)",
    "su-ID-TutiNeural": "Sunda – Tuti (wanita)",
}


async def _edge(text: str, voice: str, rate: str, out: Path) -> list[dict]:
    import edge_tts
    words = []
    com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(out, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"text": chunk["text"],
                              "start": chunk["offset"] / 1e7,
                              "end": (chunk["offset"] + chunk["duration"]) / 1e7})
    return words


def audio_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def _even_words(text: str, dur: float, offset: float = 0.0) -> list[dict]:
    toks = text.split()
    if not toks:
        return []
    weights = [len(t) + 2 for t in toks]
    total, t, out = sum(weights), offset, []
    for tok, w in zip(toks, weights):
        d = dur * w / total
        out.append({"text": tok, "start": t, "end": t + d})
        t += d
    return out


def synth_scene(text: str, out: Path, mode: str, voice: str, rate: str) -> tuple[float, list[dict]]:
    """Buat audio satu adegan. Kembalikan (durasi_detik, kata_bertimestamp)."""
    if mode == "edge":
        words = asyncio.run(_edge(text, voice, rate, out))
        dur = audio_duration(out)
        if not words:
            words = _even_words(text, dur)
        return dur, words
    # silent: ±2,6 kata/detik
    dur = max(2.0, len(text.split()) / 2.6)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-t", f"{dur:.2f}", "-c:a", "libmp3lame", str(out)],
                   check=True)
    return dur, _even_words(text, dur)


def words_from_timing(text: str, dur: float, offset: float) -> list[dict]:
    return _even_words(text, dur, offset)
