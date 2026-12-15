#!/usr/bin/env python3
"""Tilawah Video Maker — pembuat video tilawah vertikal 720x1280.

Dari satu berkas konfigurasi JSON (audio per ayat, teks Arab,
terjemahan, background video bergerak, durasi per segmen) alat ini
menghasilkan video vertikal siap unggah sebagai Reel/Short:

- panel teks TRANSPARAN, tanpa kotak dan tanpa garis tepi;
- teks putih secara bawaan, bayangan (halo) warna berlawanan;
  segmen tertentu boleh memakai teks hitam bila putih tidak terbaca;
- badge emas per ayat, teks Arab sinkron per segmen/frasa;
- background bergerak di-loop dari beberapa jendela klip dengan
  crossfade dan zoom perlahan, dipotong scale-to-cover 720x1280;
- footer kredit lisensi di bagian bawah.

Alat ini hanya kode. Audio qari, footage background, dan font
disediakan sendiri oleh pengguna dari sumber berlisensi bebas
(mis. Wikimedia Commons CC0/CC BY, Pexels) — lihat README.

Penggunaan:
    python3 tilawah_maker.py konfigurasi.json [--out hasil.mp4]
    python3 tilawah_maker.py konfigurasi.json --dry-run

Syarat: ffmpeg + ffprobe di PATH, Pillow (pip install Pillow),
font Arab (bawaan: Noto Naskh Arabic Bold) dan font Latin.
"""
import argparse
import json
import math
import os
import subprocess
import sys

W, H = 720, 1280
FPS = 24

DEFAULT_FONTS = {
    "arabic": "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    "latin": "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "latin_bold": "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
}

# Tanda waqf kecil dan tanda lain yang dibuang sebelum render agar
# tidak tampil sebagai kotak/karakter asing di sebagian font.
_STRIP_MARKS = "\u06d6\u06d7\u06da\u06db\u06dc\u06de\u06e9"


def normalize_arabic(text):
    """Bersihkan teks Arab untuk render overlay.

    - buang tanda waqf kecil (ۖۚۛۜ), rubu' (۞), tanda sajdah (۩);
    - perbaiki small-high-meem (ۢ/ۭ): vokal+meem diganti tanwin
      (bukan ditumpuk), tanwin+meem menjadi tanwin saja, dan
      konsonan+meem (iqlab, mis. مِنْۢ) meem-nya dibuang saja.
    """
    text = "".join(c for c in text if c not in _STRIP_MARKS)
    out = []
    for ch in text:
        if ch in ("\u06e2", "\u06ed"):
            prev = out[-1] if out else ""
            if prev == "\u064e":        # fatha  -> fathatan
                out[-1] = "\u064b"
            elif prev == "\u064f":      # damma  -> dammatan
                out[-1] = "\u064c"
            elif prev == "\u0650":      # kasra  -> kasratan
                out[-1] = "\u064d"
            # tanwin+meem atau konsonan+meem: buang meem-nya saja
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def escape_drawtext(text):
    """Escape teks footer untuk filter drawtext ffmpeg.

    Apostrof ASCII memecah parser drawtext, jadi diganti apostrof
    tipografis (U+2019); titik dua dan backslash di-escape.
    """
    return (text.replace("\\", "\\\\")
                .replace("'", "\u2019")
                .replace(":", "\\:"))


# ------------------------------------------------------------------
# Konfigurasi
# ------------------------------------------------------------------

class ConfigError(ValueError):
    pass


def validate_config(cfg):
    """Validasi struktur konfigurasi; kembalikan cfg ternormalisasi.

    Skema:
    {
      "title": "Al-Kahf 18:10",
      "footer": "Kanal Saya • Al-Kahf 18:10 • Nama Qari",
      "background": {"file": "bg.mp4", "windows": [0, 8, 16],
                     "segment_seconds": 6.0, "crossfade": 0.6},
      "audio": {"file": "audio.m4a"}
               | {"ayah_files": ["001.mp3", "002.mp3"], "gap": 0.35},
      "fonts": {"arabic": "...", "latin": "...", "latin_bold": "..."},
      "segments": [
        {"badge": "SURAT AL-KAHF • AYAT 10", "arabic": "...",
         "translation": "...", "start": 0.0, "end": 4.2,
         "text_color": "white"}
      ]
    }
    """
    if not isinstance(cfg, dict):
        raise ConfigError("konfigurasi harus berupa objek JSON")
    for key in ("background", "audio", "segments"):
        if key not in cfg:
            raise ConfigError(f"kunci wajib hilang: {key}")

    bg = cfg["background"]
    if not isinstance(bg, dict) or not bg.get("file"):
        raise ConfigError("background.file wajib diisi")
    windows = bg.get("windows", [0])
    if (not isinstance(windows, list) or not windows
            or not all(isinstance(x, (int, float)) and x >= 0
                       for x in windows)):
        raise ConfigError("background.windows harus daftar angka >= 0")
    seg_len = float(bg.get("segment_seconds", 6.0))
    xfade = float(bg.get("crossfade", 0.6))
    if seg_len <= 0 or not (0 <= xfade < seg_len):
        raise ConfigError("segment_seconds/crossfade tidak masuk akal")

    audio = cfg["audio"]
    if not isinstance(audio, dict) or not (
            audio.get("file") or audio.get("ayah_files")):
        raise ConfigError("audio.file atau audio.ayah_files wajib diisi")
    if audio.get("ayah_files") and not all(
            isinstance(p, str) and p for p in audio["ayah_files"]):
        raise ConfigError("audio.ayah_files harus daftar path")
    gap = float(audio.get("gap", 0.35))
    if gap < 0:
        raise ConfigError("audio.gap tidak boleh negatif")

    segments = cfg["segments"]
    if not isinstance(segments, list) or not segments:
        raise ConfigError("segments harus daftar tidak kosong")
    norm_segments = []
    prev_end = 0.0
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise ConfigError(f"segments[{i}] harus objek")
        for key in ("arabic", "translation", "start", "end"):
            if key not in seg:
                raise ConfigError(f"segments[{i}].{key} wajib diisi")
        start, end = float(seg["start"]), float(seg["end"])
        if start < 0 or end <= start:
            raise ConfigError(
                f"segments[{i}]: rentang waktu {start}-{end} tidak valid")
        if start < prev_end - 1e-9:
            raise ConfigError(
                f"segments[{i}] tumpang tindih dengan segmen sebelumnya")
        prev_end = end
        color = seg.get("text_color", "white")
        if color not in ("white", "black"):
            raise ConfigError(
                f"segments[{i}].text_color harus 'white' atau 'black'")
        norm_segments.append({
            "badge": str(seg.get("badge", "")),
            "arabic": normalize_arabic(str(seg["arabic"])),
            "translation": " ".join(str(seg["translation"]).split()),
            "start": start,
            "end": end,
            "text_color": color,
        })

    fonts = dict(DEFAULT_FONTS)
    fonts.update(cfg.get("fonts") or {})

    return {
        "title": str(cfg.get("title", "Tilawah")),
        "footer": str(cfg.get("footer", "")),
        "background": {"file": bg["file"], "windows": list(windows),
                       "segment_seconds": seg_len, "crossfade": xfade},
        "audio": {"file": audio.get("file"),
                  "ayah_files": audio.get("ayah_files"), "gap": gap},
        "fonts": fonts,
        "segments": norm_segments,
        "duration": norm_segments[-1]["end"],
    }


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return validate_config(json.load(f))


# ------------------------------------------------------------------
# Perintah ffmpeg (dibangun terpisah agar bisa diuji tanpa jalan)
# ------------------------------------------------------------------

def background_segment_count(total, seg_len, xfade):
    """Jumlah potongan background agar loop menutup durasi total."""
    if total <= seg_len:
        return 1
    return max(1, math.ceil((total - xfade) / (seg_len - xfade)))


def build_background_command(cfg, total, out_path):
    """Loop jendela klip background + crossfade + zoom perlahan."""
    bg = cfg["background"]
    seg_len, xfade = bg["segment_seconds"], bg["crossfade"]
    nseg = background_segment_count(total, seg_len, xfade)
    inputs = []
    for _ in range(nseg):
        inputs += ["-i", bg["file"]]
    fc = []
    for i in range(nseg):
        start = bg["windows"][i % len(bg["windows"])]
        fc.append(f"[{i}:v]trim={start}:{start + seg_len},"
                  f"setpts=PTS-STARTPTS,fps={FPS},format=yuv420p[v{i}]")
    prev, tlen = "v0", seg_len
    for i in range(1, nseg):
        off = tlen - xfade
        fc.append(f"[{prev}][v{i}]xfade=transition=fade:"
                  f"duration={xfade}:offset={off:.2f}[x{i}]")
        prev, tlen = f"x{i}", tlen + seg_len - xfade
    nframes = max(1, int(round(total * FPS)))
    fc.append(f"[{prev}]scale=-2:{H},crop={W}:{H},"
              f"zoompan=z='1+0.06*on/{max(1, nframes - 1)}':d=1:"
              f"s={W}x{H}:fps={FPS},format=yuv420p[vbg]")
    return (["ffmpeg", "-y", "-v", "error"] + inputs +
            ["-filter_complex", ";".join(fc), "-map", "[vbg]",
             "-t", f"{total:.3f}", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "18", "-an", out_path])


def build_audio_concat_command(ayah_files, gap, out_path):
    """Gabung audio per ayat dengan jeda hening antar ayat."""
    inputs = []
    for p in ayah_files:
        inputs += ["-i", p]
    parts, labels = [], []
    for i in range(len(ayah_files)):
        parts.append(f"[{i}:a]aresample=44100[a{i}]")
        labels.append(f"[a{i}]")
        if gap > 0 and i < len(ayah_files) - 1:
            parts.append(
                f"anullsrc=r=44100:cl=stereo,atrim=0:{gap}[g{i}]")
            labels.append(f"[g{i}]")
    parts.append("".join(labels) +
                 f"concat=n={len(labels)}:v=0:a=1[aout]")
    return (["ffmpeg", "-y", "-v", "error"] + inputs +
            ["-filter_complex", ";".join(parts), "-map", "[aout]",
             "-c:a", "aac", "-b:a", "128k", out_path])


def build_assembly_command(cfg, bg_path, overlay_paths, audio_path,
                           total, out_path):
    """Tumpuk overlay per segmen di atas background + footer + audio.

    Overlay satu frame dengan eof_action=repeat (bukan -loop 1 yang
    boros memori untuk video panjang).
    """
    inputs = ["-i", bg_path]
    for p in overlay_paths:
        inputs += ["-i", p]
    inputs += ["-i", audio_path]
    filters = ["[0:v]format=yuv420p[v0]"]
    prev = "v0"
    for i, seg in enumerate(cfg["segments"]):
        nxt = f"v{i + 1}"
        filters.append(
            f"[{prev}][{i + 1}:v]overlay=0:0:eof_action=repeat:"
            f"enable='between(t,{seg['start']:.3f},{seg['end']:.3f})'"
            f"[{nxt}]")
        prev = nxt
    tail = []
    if cfg["footer"]:
        tail.append(
            f"drawtext=fontfile={cfg['fonts']['latin']}:"
            f"text='{escape_drawtext(cfg['footer'])}':fontsize=21:"
            "fontcolor=white@0.85:x=(w-text_w)/2:y=h-46:"
            "box=1:boxcolor=black@0.45:boxborderw=10")
    fout = max(0.0, total - 0.5)
    tail.append(f"fade=t=in:st=0:d=0.5,fade=t=out:st={fout:.2f}:d=0.5")
    tail.append("format=yuv420p")
    filters.append(f"[{prev}]" + ",".join(tail) + "[vout]")
    return (["ffmpeg", "-y", "-v", "error"] + inputs +
            ["-filter_complex", ";".join(filters), "-map", "[vout]",
             "-map", f"{len(overlay_paths) + 1}:a",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-c:a", "aac", "-b:a", "128k",
             "-t", f"{total:.3f}", "-movflags", "+faststart", out_path])


# ------------------------------------------------------------------
# Render overlay teks (Pillow)
# ------------------------------------------------------------------

def _wrap(draw, text, font, max_w, rtl=False):
    kw = dict(direction="rtl", language="ar") if rtl else {}
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip() if cur else word
        if draw.textlength(trial, font=font, **kw) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def render_overlay(seg, fonts):
    """Satu overlay transparan: badge + Arab + terjemahan.

    Tanpa panel/kotak di belakang teks. Teks putih + halo hitam
    secara bawaan; text_color='black' membaliknya. Badge selalu
    emas + halo hitam.
    """
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    badge_f = ImageFont.truetype(fonts["latin_bold"], 26)
    tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr0 = ImageDraw.Draw(tmp)

    size = 64
    while True:
        ar_f = ImageFont.truetype(fonts["arabic"], size,
                                  layout_engine=ImageFont.Layout.RAQM)
        ar_lines = _wrap(dr0, seg["arabic"], ar_f, 640, rtl=True)
        widest = max(dr0.textlength(ln, font=ar_f, direction="rtl",
                                    language="ar") for ln in ar_lines)
        if widest <= 640 or size <= 24:
            break
        size -= 2
    id_f = ImageFont.truetype(fonts["latin"], 30)
    id_lines = _wrap(dr0, seg["translation"], id_f, 620)

    lh_ar, lh_id, badge_h = int(ar_f.size * 1.5), 42, 34
    block_h = (badge_h + 26 + len(ar_lines) * lh_ar + 18
               + len(id_lines) * lh_id)
    top = (H - block_h) // 2 - 40

    if seg["text_color"] == "black":
        c_ar, c_id = (25, 25, 25, 255), (40, 40, 40, 255)
        shadow = (255, 255, 255, 200)
    else:
        c_ar, c_id = (255, 255, 255, 255), (232, 230, 220, 255)
        shadow = (0, 0, 0, 220)
    c_badge, sh_badge = (255, 214, 120, 255), (0, 0, 0, 220)

    def draw_all(dr, c_b, c_a, c_i, dy=0):
        y = top + dy
        if seg["badge"]:
            bw = dr.textlength(seg["badge"], font=badge_f)
            dr.text(((W - bw) / 2, y), seg["badge"], font=badge_f,
                    fill=c_b)
        y += badge_h + 26
        for ln in ar_lines:
            lw = dr.textlength(ln, font=ar_f, direction="rtl",
                               language="ar")
            dr.text(((W - lw) / 2, y), ln, font=ar_f, fill=c_a,
                    direction="rtl", language="ar")
            y += lh_ar
        y += 18
        for ln in id_lines:
            lw = dr.textlength(ln, font=id_f)
            dr.text(((W - lw) / 2, y), ln, font=id_f, fill=c_i)
            y += lh_id

    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_all(ImageDraw.Draw(sh), sh_badge, shadow, shadow, dy=4)
    sh = sh.filter(ImageFilter.GaussianBlur(7))
    img = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), sh)
    draw_all(ImageDraw.Draw(img), c_badge, c_ar, c_id)
    return img


# ------------------------------------------------------------------
# Pipeline
# ------------------------------------------------------------------

def _run(cmd):
    print("  $", " ".join(cmd[:6]), "..." if len(cmd) > 6 else "")
    subprocess.run(cmd, check=True)


def probe_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True,
        check=True)
    return float(r.stdout.strip())


def build(cfg, out_path, workdir):
    os.makedirs(workdir, exist_ok=True)
    total = cfg["duration"]

    audio_path = cfg["audio"]["file"]
    if cfg["audio"]["ayah_files"]:
        audio_path = os.path.join(workdir, "audio-full.m4a")
        _run(build_audio_concat_command(
            cfg["audio"]["ayah_files"], cfg["audio"]["gap"], audio_path))
    audio_dur = probe_duration(audio_path)
    if abs(audio_dur - total) > 0.6:
        print(f"  PERINGATAN: durasi audio {audio_dur:.2f}s berbeda "
              f"dari akhir segmen terakhir {total:.2f}s — periksa "
              "batas segmen di konfigurasi.", file=sys.stderr)

    bg_path = os.path.join(workdir, "bg-loop.mp4")
    _run(build_background_command(cfg, total, bg_path))

    overlay_paths = []
    for i, seg in enumerate(cfg["segments"]):
        p = os.path.join(workdir, f"overlay_{i:02d}.png")
        render_overlay(seg, cfg["fonts"]).save(p)
        overlay_paths.append(p)

    _run(build_assembly_command(cfg, bg_path, overlay_paths,
                                audio_path, total, out_path))
    print(f"SELESAI {out_path} ({total:.2f}s, "
          f"{os.path.getsize(out_path)} byte)")
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Buat video tilawah vertikal 720x1280 dari JSON.")
    ap.add_argument("config", help="berkas konfigurasi JSON")
    ap.add_argument("--out", default="tilawah.mp4",
                    help="berkas video hasil (bawaan: tilawah.mp4)")
    ap.add_argument("--workdir", default=".tilawah-work",
                    help="folder berkas sementara")
    ap.add_argument("--dry-run", action="store_true",
                    help="validasi konfigurasi dan tampilkan perintah "
                         "ffmpeg tanpa menjalankannya")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except (OSError, json.JSONDecodeError, ConfigError) as e:
        print(f"konfigurasi tidak valid: {e}", file=sys.stderr)
        return 2

    print(f"{cfg['title']}: {len(cfg['segments'])} segmen, "
          f"{cfg['duration']:.2f}s")
    if args.dry_run:
        overlays = [os.path.join(args.workdir, f"overlay_{i:02d}.png")
                    for i in range(len(cfg["segments"]))]
        audio = cfg["audio"]["file"] or os.path.join(
            args.workdir, "audio-full.m4a")
        if cfg["audio"]["ayah_files"]:
            print(" ".join(build_audio_concat_command(
                cfg["audio"]["ayah_files"], cfg["audio"]["gap"], audio)))
        print(" ".join(build_background_command(
            cfg, cfg["duration"],
            os.path.join(args.workdir, "bg-loop.mp4"))))
        print(" ".join(build_assembly_command(
            cfg, os.path.join(args.workdir, "bg-loop.mp4"), overlays,
            audio, cfg["duration"], args.out)))
        return 0

    build(cfg, args.out, args.workdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
