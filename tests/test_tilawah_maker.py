"""Tes Tilawah Video Maker — stdlib unittest saja.

Jalankan dari akar repo:
    python3 -m unittest discover -s tests -v
"""
import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tilawah_maker as tm  # noqa: E402

BASE_CFG = {
    "title": "Tes",
    "footer": "Kanal • Al-Ikhlas 112:1 • Qari",
    "background": {"file": "bg.mp4", "windows": [0, 8],
                   "segment_seconds": 6.0, "crossfade": 0.6},
    "audio": {"ayah_files": ["a1.mp3", "a2.mp3"], "gap": 0.35},
    "segments": [
        {"badge": "AYAT 1", "arabic": "قُلْ هُوَ اللَّهُ أَحَدٌ",
         "translation": "Katakanlah: Dialah Allah, Yang Maha Esa.",
         "start": 0.0, "end": 3.0},
        {"badge": "AYAT 2", "arabic": "اللَّهُ الصَّمَدُ",
         "translation": "Allah tempat bergantung segala sesuatu.",
         "start": 3.35, "end": 6.35, "text_color": "black"},
    ],
}


class TestNormalizeArabic(unittest.TestCase):
    def test_buang_tanda_waqf(self):
        self.assertEqual(tm.normalize_arabic("قُلْۚ هُوَۖ"), "قُلْ هُوَ")

    def test_meem_kecil_jadi_tanwin_tidak_ditumpuk(self):
        # damma + small-high-meem -> dammatan saja (bukan damma+dammatan)
        self.assertEqual(tm.normalize_arabic("عَلِيمٌۢ"), "عَلِيمٌ")
        self.assertEqual(tm.normalize_arabic("كِتَابُۢ"), "كِتَابٌ")

    def test_meem_iqlab_dibuang_saja(self):
        # konsonan + meem (iqlab) tidak boleh jadi tanwin
        self.assertEqual(tm.normalize_arabic("مِنۢ"), "مِن")


class TestEscapeDrawtext(unittest.TestCase):
    def test_apostrof_dan_titik_dua(self):
        self.assertEqual(tm.escape_drawtext("Qur'an 2:255"),
                         "Qur\u2019an 2\\:255")


class TestValidateConfig(unittest.TestCase):
    def test_konfigurasi_valid(self):
        cfg = tm.validate_config(copy.deepcopy(BASE_CFG))
        self.assertEqual(cfg["duration"], 6.35)
        self.assertEqual(cfg["segments"][0]["text_color"], "white")
        self.assertEqual(cfg["segments"][1]["text_color"], "black")

    def test_kunci_hilang(self):
        bad = copy.deepcopy(BASE_CFG)
        del bad["segments"]
        with self.assertRaises(tm.ConfigError):
            tm.validate_config(bad)

    def test_segmen_tumpang_tindih_ditolak(self):
        bad = copy.deepcopy(BASE_CFG)
        bad["segments"][1]["start"] = 2.0
        with self.assertRaises(tm.ConfigError):
            tm.validate_config(bad)

    def test_rentang_waktu_tidak_valid(self):
        bad = copy.deepcopy(BASE_CFG)
        bad["segments"][0]["end"] = 0.0
        with self.assertRaises(tm.ConfigError):
            tm.validate_config(bad)

    def test_warna_teks_tidak_valid(self):
        bad = copy.deepcopy(BASE_CFG)
        bad["segments"][0]["text_color"] = "biru"
        with self.assertRaises(tm.ConfigError):
            tm.validate_config(bad)

    def test_audio_hilang(self):
        bad = copy.deepcopy(BASE_CFG)
        bad["audio"] = {}
        with self.assertRaises(tm.ConfigError):
            tm.validate_config(bad)


class TestFfmpegCommands(unittest.TestCase):
    def setUp(self):
        self.cfg = tm.validate_config(copy.deepcopy(BASE_CFG))

    def test_jumlah_segmen_background(self):
        self.assertEqual(tm.background_segment_count(5, 6.0, 0.6), 1)
        # 4 potongan: 4*6 - 3*0.6 = 22.2 >= 20
        self.assertEqual(tm.background_segment_count(20, 6.0, 0.6), 4)
        self.assertEqual(tm.background_segment_count(61.7, 6.0, 0.6), 12)

    def test_perintah_background(self):
        cmd = tm.build_background_command(self.cfg, 20.0, "bg-loop.mp4")
        joined = " ".join(cmd)
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("xfade=transition=fade", joined)
        self.assertIn("crop=720:1280", joined)
        self.assertIn("zoompan", joined)
        self.assertEqual(cmd[-1], "bg-loop.mp4")

    def test_perintah_concat_audio_per_ayat(self):
        cmd = tm.build_audio_concat_command(["a1.mp3", "a2.mp3"], 0.35,
                                            "audio.m4a")
        joined = " ".join(cmd)
        self.assertIn("concat=n=3:v=0:a=1", joined)  # 2 ayat + 1 jeda
        self.assertIn("anullsrc", joined)

    def test_perintah_assembly(self):
        cmd = tm.build_assembly_command(
            self.cfg, "bg-loop.mp4", ["o0.png", "o1.png"], "audio.m4a",
            6.35, "hasil.mp4")
        joined = " ".join(cmd)
        self.assertIn("overlay=0:0:eof_action=repeat", joined)
        self.assertIn("between(t,0.000,3.000)", joined)
        self.assertIn("between(t,3.350,6.350)", joined)
        self.assertIn("drawtext", joined)
        self.assertIn("112\\:1", joined)  # titik dua footer di-escape
        self.assertIn("+faststart", joined)
        self.assertEqual(cmd[-1], "hasil.mp4")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe tidak tersedia")
class TestContohDummy(unittest.TestCase):
    def test_render_contoh_menghasilkan_video(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow tidak tersedia")
        with tempfile.TemporaryDirectory() as td:
            bg = os.path.join(td, "bg.mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", "gradients=s=720x1280:c0=0x0b2a4a:c1=0x7a4a12:"
                       "speed=0.02:d=8:r=24",
                 "-c:v", "libx264", "-preset", "veryfast", bg],
                check=True)
            ayahs = []
            for i, freq in enumerate((220, 262)):
                p = os.path.join(td, f"ayah{i}.wav")
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                     "-i", f"sine=frequency={freq}:duration=3",
                     "-af", "volume=0.15", p], check=True)
                ayahs.append(p)
            raw = copy.deepcopy(BASE_CFG)
            raw["background"]["file"] = bg
            raw["audio"]["ayah_files"] = ayahs
            cfg = tm.validate_config(raw)
            out = os.path.join(td, "hasil.mp4")
            tm.build(cfg, out, os.path.join(td, "work"))
            self.assertTrue(os.path.getsize(out) > 10_000)
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height",
                 "-of", "csv=p=0", out],
                capture_output=True, text=True, check=True)
            self.assertEqual(r.stdout.strip(), "720,1280")
            self.assertAlmostEqual(tm.probe_duration(out), 6.35, delta=0.3)


if __name__ == "__main__":
    unittest.main()
