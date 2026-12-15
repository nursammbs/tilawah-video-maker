#!/usr/bin/env python3
"""Buat aset dummy (bebas hak cipta, dibuat sendiri) lalu render contoh.

Background: gradien warna bergerak dari ffmpeg (sumber `gradients`).
Audio: nada sine pelan per "ayat" — BUKAN rekaman qari, hanya untuk
menguji pipeline tanpa aset berhak cipta apa pun.

Jalankan dari akar repo:
    python3 examples/buat_contoh_dummy.py
Hasil: contoh-tilawah.mp4
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tilawah_maker  # noqa: E402


def run(cmd):
    print("  $", " ".join(cmd[:6]), "...")
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    ex = os.path.join(ROOT, "examples")
    bg = os.path.join(ex, "dummy-background.mp4")
    if not os.path.exists(bg):
        run(["ffmpeg", "-y", "-v", "error",
             "-f", "lavfi",
             "-i", "gradients=s=1080x1920:c0=0x0b2a4a:c1=0x7a4a12:"
                   "c2=0x123a2a:c3=0x2a0b3a:speed=0.02:d=10:r=24",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", bg])
    for name, freq in (("dummy-ayah-1.wav", 220),
                       ("dummy-ayah-2.wav", 262)):
        p = os.path.join(ex, name)
        if not os.path.exists(p):
            run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", f"sine=frequency={freq}:duration=3",
                 "-af", "volume=0.15,afade=t=in:d=0.3,afade=t=out:st=2.6:d=0.4",
                 p])
    cfg = tilawah_maker.load_config(os.path.join(ex, "contoh.json"))
    # path di contoh.json relatif terhadap akar repo
    os.chdir(ROOT)
    tilawah_maker.build(cfg, os.path.join(ROOT, "contoh-tilawah.mp4"),
                        os.path.join(ROOT, ".tilawah-work"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
