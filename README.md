# 🎬 Videoremakeindo — Video Remix Studio

Aplikasi web untuk **membedah formula video viral**, lalu **membuat banyak naskah & video baru**
dengan gaya yang sama tetapi ceritanya orisinal.

```
Link YouTube / TikTok / file video / naskah
        │
        ▼
1. Transkrip  ── subtitle YouTube, atau Whisper (speech-to-text) + 6 contoh frame
        ▼
2. Analisis   ── Claude membedah hook, struktur alur, nada, ritme, gaya visual
        ▼
3. Naskah     ── Claude menulis N cerita baru (per adegan) dengan formula yang sama
        ▼
4. Video      ── voiceover AI + visual stok/gradasi/milikmu + subtitle animasi
                 + musik latar → MP4 vertikal 1080×1920
```

## Cara menjalankan

**Kebutuhan:** Python 3.10+ dan **ffmpeg** (Windows: `winget install ffmpeg`,
Mac: `brew install ffmpeg`, Ubuntu: `sudo apt install ffmpeg`).

1. Jalankan `run.sh` (Mac/Linux) atau `run.bat` (Windows). Skrip ini membuat virtualenv,
   memasang dependensi, dan menyalin `.env.example` menjadi `.env`.
2. Buka file `.env` dan isi kredensial Claude:
   - cara termudah: jalankan `ant auth login` sekali di terminal (masuk lewat browser, tanpa key); **atau**
   - isi `ANTHROPIC_API_KEY=` dengan key dari https://console.anthropic.com
3. (Opsional) Isi `PEXELS_API_KEY` dengan key gratis dari https://www.pexels.com/api/ agar
   latar tiap adegan memakai stok video sungguhan yang dicari dari kata kunci adegan.
4. Restart server, lalu buka **http://localhost:8000**.

## Fitur

| Bagian | Isi |
|---|---|
| Referensi | Link YouTube/Shorts/TikTok (lewat `yt-dlp`), unggah file video/audio, atau tempel naskah |
| Transkrip | Subtitle bawaan YouTube bila ada; kalau tidak, Whisper lokal (`faster-whisper`) |
| Analisis | Claude membaca transkrip + frame lalu memetakan hook, beat cerita (%), nada, ritme, gaya visual, dan alasan video itu berhasil |
| Naskah | 1–20 naskah per klik, pilih bahasa (Indonesia/Inggris/Melayu/Jawa/Sunda), durasi, dan tingkat kemiripan; tidak mengulang premis lama; teks bisa diedit langsung |
| Suara | Suara AI Microsoft Edge (gratis, ada suara Indonesia/Jawa/Sunda), rekaman suaramu sendiri, atau tanpa suara |
| Visual | Stok video/foto Pexels, gambar/video unggahanmu per adegan, atau latar gradasi otomatis dengan efek zoom |
| Subtitle | Gaya kata-per-kata (kata yang sedang dibaca disorot) + teks judul per adegan |
| Ekspor | MP4 per naskah, render massal, dan unduh semua naskah (.txt) |

## Soal hak cipta

Video referensi **hanya dipakai untuk dianalisis**. File unduhannya dihapus setelah transkrip
dan contoh frame diambil, dan tidak pernah masuk ke video hasil. Claude diinstruksikan agar
tidak menyalin kalimat, tokoh, atau plot dari referensi. Hasilnya konten baru yang memakai
*formula* yang sama, jadi aman untuk diunggah dan dimonetisasi. Meski begitu, tetap baca
ulang setiap naskah sebelum dipublikasikan.

## Struktur kode

```
app/main.py     API FastAPI + antrean tugas
app/ingest.py   yt-dlp, Whisper, ekstraksi frame
app/ai.py       analisis & penulisan naskah dengan Claude (output JSON terstruktur)
app/tts.py      voiceover edge-tts dengan timing per kata
app/visuals.py  Pexels / latar gradasi / media unggahan
app/render.py   penyusunan video dengan ffmpeg (Ken Burns, subtitle ASS, mixing musik)
static/         antarmuka web (HTML/CSS/JS biasa)
data/           proyek, naskah, dan video hasil (dibuat otomatis)
```

Model Claude bisa diganti lewat `CLAUDE_MODEL` di `.env`.
