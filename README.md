---
title: Video Remix Studio
emoji: 🎬
colorFrom: yellow
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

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

## 📱 Pakai dari HP Android (online, gratis)

Aplikasi dijalankan di **Hugging Face Spaces**, lalu dibuka lewat Chrome di HP. Semua langkah
di bawah bisa dikerjakan dari browser HP. Pengaturan ini cukup dilakukan sekali.

1. **Buat akun** di https://huggingface.co (gratis).
2. **Buat Space:** buka https://huggingface.co/new-space
   - Space name: `videoremakeindo`
   - SDK: **Docker** → template **Blank**
   - Hardware: **CPU basic (free)**
   - Visibility: **Public** (aplikasinya tetap dikunci password di langkah 3)
3. **Isi rahasia Space:** di Space → *Settings* → *Variables and secrets* → **New secret**:
   | Nama | Isi |
   |---|---|
   | `APP_PASSWORD` | password bebas untuk masuk ke aplikasi (**wajib**, supaya orang lain tidak memakai API key-mu) |
   | `ANTHROPIC_API_KEY` | key dari https://console.anthropic.com |
   | `PEXELS_API_KEY` | opsional, key gratis dari https://www.pexels.com/api/ |
4. **Buat token Hugging Face:** https://huggingface.co/settings/tokens → *Create new token* →
   tipe **Write** → salin tokennya.
5. **Hubungkan GitHub ke Space:** di repo GitHub ini → *Settings* → *Secrets and variables* → *Actions*:
   - tab **Secrets** → *New repository secret*: nama `HF_TOKEN`, isi token dari langkah 4
   - tab **Variables** → *New repository variable*: nama `HF_SPACE`, isi `usernamekamu/videoremakeindo`
6. **Jalankan deploy:** tab *Actions* → *Deploy ke Hugging Face Space* → **Run workflow**.
   Setelah itu, setiap push ke `main` akan otomatis memperbarui Space.
7. Tunggu Space selesai build (±5–10 menit, status berubah jadi **Running**), lalu buka di Chrome HP:
   **`https://usernamekamu-videoremakeindo.hf.space`**
   Di menu Chrome (⋮), pilih **Tambahkan ke layar utama** supaya web ini tampil seperti aplikasi.

**Hal yang perlu diketahui di versi online:**
- Penyimpanan Space gratis **akan terhapus kalau Space di-restart**, atau setelah ±48 jam tidak
  dipakai lalu tertidur. Segera unduh video & naskah (.txt) yang sudah jadi.
- YouTube sering memblokir server cloud. Kalau link YouTube gagal, unduh videonya di HP lalu
  pakai tab **Unggah file**, atau tempel transkripnya. Link TikTok biasanya tetap bisa.
- CPU gratis cukup lambat: render video 60 detik bisa makan beberapa menit. Layar HP boleh
  dimatikan, proses tetap berjalan di server.

## Menjalankan di komputer sendiri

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
