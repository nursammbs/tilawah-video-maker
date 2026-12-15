# Tilawah Video Maker

Pembuat video tilawah vertikal **720×1280** (Reel/Short) dari satu
berkas konfigurasi JSON: audio per ayat, teks Arab, terjemahan,
background video bergerak, dan durasi per segmen.

Alat ini lahir dari produksi harian **Tina Clip** — Page Facebook
tilawah yang dibangun TINA bersama **Muse, asisten AI-nya**.
Pola yang terbukti di sana (panel transparan, teks sinkron per
frasa, background bergerak yang dipasangkan dengan isi ayat)
dibersihkan menjadi alat terbuka ini supaya siapa pun bisa membuat
video tilawahnya sendiri. Repo ini adalah artefak Muse di GitHub
TINA, untuk dikembangkan bersama ke depan.

## Fitur

- **Panel teks transparan** — tanpa kotak warna, tanpa garis tepi.
- **Teks putih secara bawaan** dengan bayangan (halo) hitam;
  segmen tertentu bisa memakai teks hitam + halo putih bila putih
  benar-benar tidak terbaca di background-nya.
- **Sinkron per segmen**: satu ayat panjang boleh dipecah per frasa,
  tiap frasa tampil tepat saat dibaca (badge emas per ayat).
- **Background bergerak**: beberapa jendela klip di-loop dengan
  crossfade dan zoom perlahan, dipotong scale-to-cover 720×1280 —
  tidak monoton, tiap video bisa punya background sendiri.
- **Audio per ayat** digabung otomatis dengan jeda antar ayat,
  atau satu berkas audio utuh.
- **Footer kredit lisensi** di bagian bawah video.
- Pembersihan teks Arab otomatis: tanda waqf kecil dibuang,
  small-high-meem (ۢ/ۭ) diubah jadi tanwin yang benar (tidak
  ditumpuk), iqlab tidak salah jadi tanwin.

## Syarat

- Python 3.9+
- `ffmpeg` dan `ffprobe` di PATH
- Pillow: `pip install Pillow`
- Font Arab dan Latin. Bawaan: **Noto Naskh Arabic Bold**,
  Noto Sans, Noto Sans Bold (paket `fonts-noto-core` /
  `fonts-noto-extra` di Debian/Ubuntu). Path font bisa diganti di
  konfigurasi (`fonts.arabic`, `fonts.latin`, `fonts.latin_bold`).

## Cara pakai

### 1. Coba contoh dummy dulu (tanpa aset apa pun)

Contoh ini membuat background gradien dan audio nada sendiri lewat
ffmpeg — bebas hak cipta sepenuhnya — lalu me-render video contoh:

```bash
python3 examples/buat_contoh_dummy.py
# hasil: contoh-tilawah.mp4
```

### 2. Siapkan asetmu sendiri (berlisensi bebas)

Repo ini **hanya berisi kode** — tidak ada audio qari, footage,
atau font berbayar di dalamnya. Siapkan sendiri dari sumber bebas:

- **Audio tilawah**: rekaman berlisensi bebas, mis. koleksi CC0 di
  [Wikimedia Commons](https://commons.wikimedia.org) (cari
  "Quran recitation CC0"). Periksa lisensi tiap berkas; rekaman
  qari terkenal umumnya berhak cipta dan bisa kena klaim Content
  ID di platform video.
- **Background bergerak**: [Pexels](https://www.pexels.com/videos/)
  (bebas pakai) atau Wikimedia Commons (CC0/CC BY). Pilih yang
  minimal 1080p, lihat dulu frame-nya, dan pasangkan dengan isi
  ayatnya. Untuk lisensi CC BY, kredit pembuatnya **wajib** —
  tulis di footer dan/atau caption unggahanmu.
- **Teks Arab & terjemahan**: mushaf dan terjemahan resmi (mis.
  terjemahan Kementerian Agama RI). Periksa teksnya dengan teliti
  sebelum unggah; jangan melewatkan ayat.

### 3. Tulis konfigurasi JSON

Lihat [`examples/contoh.json`](examples/contoh.json). Intinya:

```json
{
  "title": "Al-Kahf 18:10",
  "footer": "Kanal Saya • Al-Kahf 18:10 • Nama Qari",
  "background": {"file": "bg-gua.mp4", "windows": [56, 64, 70],
                 "segment_seconds": 6.0, "crossfade": 0.6},
  "audio": {"ayah_files": ["018010.mp3"], "gap": 0.35},
  "segments": [
    {"badge": "SURAT AL-KAHF • AYAT 10",
     "arabic": "إِذْ أَوَى الْفِتْيَةُ إِلَى الْكَهْفِ",
     "translation": "(Ingatlah) tatkala para pemuda itu berlindung ke dalam gua,",
     "start": 0.0, "end": 2.8, "text_color": "white"}
  ]
}
```

- `background.windows`: detik mulai tiap potongan klip yang
  di-loop bergiliran (hindari bagian klip yang jelek/berlogo).
- `audio`: pakai `ayah_files` (digabung + jeda `gap`) atau satu
  `file` utuh.
- `segments`: batas `start`/`end` per frasa mengikuti bacaan qari.
  Cara praktis menentukannya: dengarkan audionya, atau pakai
  transkripsi kata-per-kata (mis. Whisper) untuk cap waktu.
  Bila qari mengulang frasa, buat segmen terpisah dengan teks yang
  sama pada rentang waktu pengulangannya.
- `text_color`: `"white"` (bawaan) atau `"black"` untuk segmen
  yang background-nya terlalu cerah.

### 4. Render

```bash
python3 tilawah_maker.py konfigurasi.json --out hasil.mp4
python3 tilawah_maker.py konfigurasi.json --dry-run   # cek perintah saja
```

Hasilnya video 720×1280 H.264 + AAC, faststart, siap unggah.

## Tes

```bash
python3 -m unittest discover -s tests -v
```

Tes mencakup validasi konfigurasi, pembentukan perintah ffmpeg,
pembersihan teks Arab, dan render contoh dummy sungguhan
(bila ffmpeg tersedia).

## Lisensi

Kode berlisensi **MIT** — lihat [LICENSE](LICENSE).
© 2026 Nursam Muhammad Badrus Sholeh.

Lisensi MIT hanya berlaku untuk kode di repo ini. Aset yang kamu
pakai (audio, background, font, terjemahan) tunduk pada lisensi
masing-masing; kredit wajib untuk yang mensyaratkannya.
