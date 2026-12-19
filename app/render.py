"""Render naskah menjadi video vertikal 1080x1920 MP4 dengan ffmpeg."""
import shutil
import subprocess
from pathlib import Path

from . import tts, visuals
from .config import FPS, VIDEO_H, VIDEO_W


def _run(cmd: list[str]):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg gagal:\n" + r.stderr[-1500:])


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h}:{m:02d}:{t % 60:05.2f}"


def _ass_escape(s: str) -> str:
    return s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


SUB_STYLES = {
    # nama: (font size, warna utama, warna sorot kata aktif) — warna dalam format ASS &HBBGGRR&
    "kuning": (82, "&H00FFFFFF", "&H0000E5FF"),
    "hijau": (82, "&H00FFFFFF", "&H0066FF33"),
    "putih": (78, "&H00FFFFFF", "&H00FFFFFF"),
}


def build_ass(words: list[dict], titles: list[tuple[float, float, str]], style: str,
              words_per_line: int = 3) -> str:
    size, main, hi = SUB_STYLES.get(style, SUB_STYLES["kuning"])
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_W}
PlayResY: {VIDEO_H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Arial,{size},{main},{main},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,70,70,560,1
Style: Title,Arial,72,&H00000000,&H00000000,&H0000E5FF,&H0000E5FF,-1,0,0,0,100,100,0,0,3,18,0,8,90,90,280,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for start, end, text in titles:
        if text.strip():
            ev.append(f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Title,,0,0,0,,{_ass_escape(text.upper())}")
    # potong per adegan dulu, baru per N kata, supaya satu baris tidak melintasi dua adegan
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= words_per_line or w.get("scene") != cur[-1].get("scene")):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    for chunk in chunks:
        for j, w in enumerate(chunk):
            start = w["start"]
            end = chunk[j + 1]["start"] if j + 1 < len(chunk) else w["end"] + 0.15
            parts = []
            for k, ww in enumerate(chunk):
                t = _ass_escape(ww["text"]).upper()
                parts.append(f"{{\\c{hi}&\\fscx108\\fscy108}}{t}{{\\c{main}&\\fscx100\\fscy100}}" if k == j else t)
            ev.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Sub,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(ev) + "\n"


def _scene_clip(bg: Path, kind: str, audio: Path, dur: float, out: Path):
    frames = max(1, int(dur * FPS))
    if kind == "video":
        inp = ["-stream_loop", "-1", "-i", str(bg)]
        vf = (f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
              f"crop={VIDEO_W}:{VIDEO_H},fps={FPS},setsar=1,eq=brightness=-0.06:saturation=1.05")
    else:
        inp = ["-loop", "1", "-framerate", str(FPS), "-i", str(bg)]
        # efek Ken Burns: zoom perlahan
        vf = (f"scale={VIDEO_W * 2}:{VIDEO_H * 2}:force_original_aspect_ratio=increase,"
              f"crop={VIDEO_W * 2}:{VIDEO_H * 2},"
              f"zoompan=z='1+0.12*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"d=1:s={VIDEO_W}x{VIDEO_H}:fps={FPS},setsar=1,eq=brightness=-0.06")
    _run(["ffmpeg", "-y", "-loglevel", "error", *inp, "-i", str(audio),
          "-filter_complex", f"[0:v]{vf}[v];[1:a]aresample=44100,apad[a]",
          "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", str(out)])


def render_script(script: dict, work: Path, opts: dict, music: Path | None, log=print) -> Path:
    """opts: voice_mode (edge|silent|upload), voice, rate, sub_style, music_volume, voice_file."""
    if work.exists():
        for f in work.glob("scene_*"):
            f.unlink()
    work.mkdir(parents=True, exist_ok=True)
    scenes = script["scenes"]
    mode = opts.get("voice_mode", "edge")

    # 1) Audio per adegan
    audios: list[tuple[Path, float, list[dict]]] = []
    if mode == "upload" and opts.get("voice_file"):
        # Satu rekaman suara untuk seluruh naskah: bagi waktu per adegan sesuai jumlah kata
        vf = Path(opts["voice_file"])
        total = tts.audio_duration(vf)
        counts = [max(1, len(s["narration"].split())) for s in scenes]
        t = 0.0
        for i, (s, c) in enumerate(zip(scenes, counts)):
            d = total * c / sum(counts)
            a = work / f"scene_{i}.m4a"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-t", f"{d:.3f}",
                  "-i", str(vf), "-c:a", "aac", str(a)])
            audios.append((a, d, tts.words_from_timing(s["narration"], d, 0)))
            t += d
        pad = 0.0
    else:
        pad = 0.25
        for i, s in enumerate(scenes):
            log(f"Voiceover adegan {i + 1}/{len(scenes)}…")
            a = work / f"scene_{i}.mp3"
            d, words = tts.synth_scene(s["narration"], a, mode, opts.get("voice", "id-ID-ArdiNeural"),
                                       opts.get("rate", "+0%"))
            audios.append((a, d, words))

    # 2) Klip per adegan + timeline subtitle
    clips, all_words, titles, t = [], [], [], 0.0
    for i, (s, (a, d, words)) in enumerate(zip(scenes, audios)):
        dur = d + pad
        log(f"Menyiapkan visual adegan {i + 1}/{len(scenes)}…")
        bg, kind = visuals.scene_background(s, i, work / "media", dur, log)
        clip = work / f"scene_{i}.mp4"
        _scene_clip(bg, kind, a, dur, clip)
        clips.append(clip)
        all_words += [{"text": w["text"], "start": w["start"] + t, "end": w["end"] + t, "scene": i}
                      for w in words]
        titles.append((t, t + dur, s.get("on_screen_text", "")))
        t += dur

    # 3) Gabungkan
    log("Menggabungkan adegan…")
    lst = work / "scene_list.txt"
    lst.write_text("".join(f"file '{c.name}'\n" for c in clips))
    joined = work / "scene_joined.mp4"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
          "-c", "copy", str(joined)])

    # 4) Subtitle + musik latar
    log("Membakar subtitle & mixing musik…")
    ass = work / "subs.ass"
    ass.write_text(build_ass(all_words, titles, opts.get("sub_style", "kuning")), encoding="utf-8")
    final = work / "final.mp4"
    vf = f"subtitles=filename={ass.name}"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", joined.name]
    if music and music.exists():
        vol = float(opts.get("music_volume", 0.12))
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve()),
                "-filter_complex",
                f"[0:v]{vf}[v];[1:a]volume={vol},afade=t=out:st={max(0, t - 1.5):.2f}:d=1.5[m];"
                f"[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-vf", vf, "-map", "0:v", "-map", "0:a"]
    cmd += ["-t", f"{t:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            final.name]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=work)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg gagal:\n" + r.stderr[-1500:])

    for c in clips + [joined]:
        c.unlink(missing_ok=True)
    shutil.rmtree(work / "media", ignore_errors=True) if not opts.get("keep_media") else None
    return final
