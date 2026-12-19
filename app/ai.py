"""Analisis gaya video referensi & pembuatan naskah baru dengan Claude."""
import base64
import json
from pathlib import Path

import anthropic

from .config import CLAUDE_MODEL

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


class ClaudeError(RuntimeError):
    pass


def _call(system: str, content: list, schema: dict, effort: str = "high",
          max_tokens: int = 32000) -> dict:
    """Satu permintaan ke Claude dengan output JSON terstruktur (streaming)."""
    try:
        with client().beta.messages.stream(
            model=CLAUDE_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
            thinking={"type": "adaptive"},
            output_config={"effort": effort,
                           "format": {"type": "json_schema", "schema": schema}},
            # Bila model utama menolak, API otomatis meneruskan ke model cadangan.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise ClaudeError("API key Claude tidak valid / belum diisi. Isi ANTHROPIC_API_KEY di file .env")
    except anthropic.RateLimitError:
        raise ClaudeError("Batas pemakaian Claude API tercapai. Coba lagi sebentar lagi.")
    except anthropic.APIStatusError as e:
        raise ClaudeError(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise ClaudeError("Tidak bisa terhubung ke Claude API. Periksa koneksi internet.")
    except TypeError as e:
        if "authentication" in str(e).lower():
            raise ClaudeError("Kredensial Claude belum diatur. Isi ANTHROPIC_API_KEY di file .env "
                              "(atau jalankan `ant auth login`), lalu restart server.")
        raise

    if msg.stop_reason == "refusal":
        raise ClaudeError("Claude menolak permintaan ini. Coba ubah tema atau instruksinya.")
    if msg.stop_reason == "max_tokens":
        raise ClaudeError("Jawaban terpotong (terlalu panjang). Kurangi jumlah naskah per batch.")

    # Ambil teks setelah titik fallback terakhir (jika ada)
    blocks = list(msg.content)
    last_fb = max((i for i, b in enumerate(blocks) if b.type == "fallback"), default=-1)
    text = "".join(b.text for b in blocks[last_fb + 1:] if b.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ClaudeError("Format jawaban Claude tidak valid. Coba ulangi.")


# ---------------------------------------------------------------- analisis

ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "genre", "language", "tone", "target_audience", "hook_technique",
                 "structure", "storytelling_devices", "pacing", "visual_style",
                 "narration_style", "why_it_works", "words_per_video", "content_warnings"],
    "properties": {
        "summary": {"type": "string", "description": "Ringkasan isi video 2-3 kalimat"},
        "genre": {"type": "string"},
        "language": {"type": "string", "description": "Bahasa narasi, mis. 'Indonesia'"},
        "tone": {"type": "string"},
        "target_audience": {"type": "string"},
        "hook_technique": {"type": "string", "description": "Bagaimana 3 detik pertama menahan penonton"},
        "structure": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["beat", "purpose", "share_percent"],
                "properties": {
                    "beat": {"type": "string", "description": "Nama bagian, mis. Hook, Konflik, Twist"},
                    "purpose": {"type": "string"},
                    "share_percent": {"type": "integer", "description": "Perkiraan porsi durasi (%)"},
                },
            },
        },
        "storytelling_devices": {"type": "array", "items": {"type": "string"}},
        "pacing": {"type": "string"},
        "visual_style": {"type": "string"},
        "narration_style": {"type": "string"},
        "why_it_works": {"type": "array", "items": {"type": "string"}},
        "words_per_video": {"type": "integer"},
        "content_warnings": {"type": "string",
                             "description": "Hal sensitif/hak cipta yang perlu dihindari saat membuat ulang; kosong bila tidak ada"},
    },
}

ANALYSIS_SYSTEM = """Kamu adalah analis konten video pendek (YouTube Shorts, TikTok, Reels) yang ahli
membedah formula cerita. Tugasmu: dari transkrip (dan contoh frame bila ada) sebuah video referensi,
uraikan FORMULA-nya: hook, struktur alur, gaya narasi, ritme, gaya visual, dan alasan video itu menarik.
Tulis semua jawaban dalam Bahasa Indonesia, kecuali field 'language' yang menyebut bahasa narasi aslinya."""


def analyze(ref: dict, frames_dir: Path) -> dict:
    content = []
    for name in ref.get("frames", [])[:6]:
        f = frames_dir / name
        if f.exists():
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg",
                "data": base64.standard_b64encode(f.read_bytes()).decode()}})
    meta = (f"Judul: {ref.get('title','')}\nPlatform: {ref.get('platform','')}\n"
            f"Durasi: {ref.get('duration') or 'tidak diketahui'} detik\n"
            f"Deskripsi: {ref.get('description','')[:800]}\n")
    if content:
        meta += f"\n(Terlampir {len(content)} frame contoh yang diambil merata dari video.)\n"
    content.append({"type": "text", "text": f"{meta}\nTRANSKRIP:\n<transkrip>\n{ref['transcript']}\n</transkrip>\n\nAnalisis formula video ini."})
    return _call(ANALYSIS_SYSTEM, content, ANALYSIS_SCHEMA, effort="medium", max_tokens=16000)


# ---------------------------------------------------------------- naskah

SCRIPTS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["scripts"],
    "properties": {
        "scripts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "logline", "scenes", "caption", "hashtags"],
                "properties": {
                    "title": {"type": "string"},
                    "logline": {"type": "string", "description": "Inti cerita satu kalimat"},
                    "scenes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["narration", "visual", "stock_keywords", "on_screen_text"],
                            "properties": {
                                "narration": {"type": "string", "description": "Kalimat voiceover adegan ini"},
                                "visual": {"type": "string", "description": "Deskripsi gambar/adegan yang tampil"},
                                "stock_keywords": {"type": "string",
                                                   "description": "2-4 kata kunci BAHASA INGGRIS untuk mencari stok video, mis. 'dark forest night'"},
                                "on_screen_text": {"type": "string",
                                                   "description": "Teks besar opsional di layar (boleh kosong)"},
                            },
                        },
                    },
                    "caption": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}

SCRIPTS_SYSTEM = """Kamu adalah penulis naskah video pendek viral. Kamu menerima ANALISIS FORMULA dari sebuah
video referensi, lalu menulis naskah-naskah BARU yang memakai formula yang sama (jenis hook, struktur alur,
ritme, nada, gaya narasi) tetapi dengan cerita yang ORISINAL.

Aturan orisinalitas (wajib):
- Jangan menyalin kalimat, tokoh, nama, latar spesifik, atau plot dari transkrip referensi.
- Setiap naskah harus punya premis yang berbeda satu sama lain dan berbeda dari referensi.
- Jangan memakai tokoh, merek, atau karya berhak cipta milik orang lain.
- Fakta yang disebut harus akurat; bila cerita fiksi, jangan dibingkai sebagai kisah nyata tentang orang sungguhan.

Aturan format:
- Pecah naskah menjadi adegan pendek (1-2 kalimat narasi per adegan, tiap adegan ±3-6 detik).
- Narasi ditulis untuk dibacakan: kalimat lisan yang mengalir, tanpa emoji, tanpa arahan panggung.
- Kalimat pertama adalah hook yang kuat.
- stock_keywords selalu dalam bahasa Inggris dan menggambarkan visual yang mudah dicari di situs stok video."""

VARIATION = {
    "dekat": "Tetap sangat dekat dengan tema & genre referensi, hanya cerita/premisnya yang baru.",
    "sedang": "Genre sama, tapi boleh mengeksplorasi sub-tema, latar, dan sudut pandang yang berbeda.",
    "jauh": "Pakai formulanya saja; tema dan genre boleh jauh berbeda selama formula tetap terasa.",
}


def generate_scripts(project: dict, count: int, language: str, seconds: int,
                     variation: str, extra: str, log=print) -> list[dict]:
    analysis = project["analysis"]
    existing = [s["title"] for s in project.get("scripts", [])]
    words = max(40, int(seconds * 2.4))  # ±2,4 kata per detik untuk narasi
    results: list[dict] = []
    remaining = count
    while remaining > 0:
        batch = min(remaining, 4)
        log(f"Claude menulis naskah {len(results) + 1}-{len(results) + batch} dari {count}…")
        avoid = existing + [s["title"] for s in results]
        prompt = (
            f"ANALISIS FORMULA REFERENSI:\n{json.dumps(analysis, ensure_ascii=False, indent=2)}\n\n"
            f"Tulis {batch} naskah baru.\n"
            f"- Bahasa narasi: {language}\n"
            f"- Target durasi: ±{seconds} detik (sekitar {words} kata narasi per naskah)\n"
            f"- Tingkat kemiripan: {VARIATION.get(variation, VARIATION['sedang'])}\n"
        )
        if avoid:
            prompt += "- Jangan mengulang premis dari judul berikut: " + "; ".join(avoid[-40:]) + "\n"
        if extra.strip():
            prompt += f"- Instruksi tambahan dari pengguna: {extra.strip()}\n"
        data = _call(SCRIPTS_SYSTEM, [{"type": "text", "text": prompt}], SCRIPTS_SCHEMA,
                     effort="high", max_tokens=48000)
        got = data.get("scripts", [])[:batch]
        if not got:
            raise ClaudeError("Claude tidak mengembalikan naskah.")
        results.extend(got)
        remaining -= len(got)
    return results
