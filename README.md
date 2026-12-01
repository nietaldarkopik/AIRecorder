# AI Recorder Studio

Aplikasi web lokal untuk membuat video talking-head, dari riset topik viral sampai video jadi yang sudah diedit.

**Alur:** Tren & Viral → Ide → Naskah → Aset → Rekam (teleprompter) → Edit & Render (5 gaya)

## Menjalankan
Klik dua kali `start.bat`, lalu buka http://localhost:8765 (terbuka otomatis).
Gunakan Chrome atau Edge, dan buka lewat `localhost` agar kamera bisa diakses.

Kebutuhan: `uv`, `ffmpeg`, `yt-dlp` (sudah terpasang di PC ini).

## Fitur
| Menu | Isi |
|---|---|
| Tren & Viral | Google Trends ID, Google News (+ pencarian), trending X/Twitter (trends24), berita viral IG/FB/TikTok, pencarian YouTube minggu ini, dan **kreator yang diikuti** (YouTube & TikTok: Gerald Vincent, Nessie Judge, Sepulang Sekolah, Kamar JERI, bisa ditambah sendiri). Pilih beberapa kartu → **Buat Ide**. |
| Ide Konten | AI membuat ide (judul, hook, sudut pandang, alasan viral, gaya edit yang cocok). Satu klik → proyek Short/Long. |
| Naskah | AI meriset berita terkait (DuckDuckGo News + isi artikel), lalu menulis narasi lengkap: short 45–60 dtk atau long 6–9 menit. Setiap baris punya kata penekanan (zoom), overlay (stempel, angka, kartu, daftar, kutipan), kata kunci b-roll, dan aset. Bisa diedit per baris atau lewat "Mode teks". |
| Aset | Cari gambar (DDG), cari & potong video YouTube, unduh dari URL apa pun (YouTube/TikTok/IG/X/FB/link berita → gambar utama), upload file, tambah musik. Tombol "Isi otomatis" mencarikan gambar untuk setiap baris b-roll. |
| Rekam | Teleprompter di dekat kamera (kata tebal = beri penekanan), countdown, pilihan kamera/mic, meter suara, garis bantu 9:16, rekam 1080p, langsung tersimpan ke proyek. Bisa juga upload rekaman dari OBS/HP. |
| Edit & Render | Denoise + koreksi cahaya/warna otomatis, transkripsi (faster-whisper), naskah dicocokkan dengan ucapan, **retake & jeda dipotong otomatis**, zoom di kata penekanan, caption per kata, overlay animasi, cutaway/panel/split aset, SFX, musik dengan auto-ducking, loudness -14 LUFS. Output 9:16 atau 16:9. Ada preview cepat sebelum render penuh. |

## Gaya edit
`pop` Pop Kuning · `investigasi` Investigasi/Berita (ala Gerald Vincent) · `misteri` Misteri Gelap (ala Nessie Judge) · `minimal` Clean Minimal · `genz` Gen-Z Warna (ala Sepulang Sekolah).
Definisinya ada di `app/editor/styles.py`. Untuk gaya baru, salin salah satu entri lalu ubah warna, font, dan parameternya.
Pratinjau gaya dibuat ulang dengan: `.venv\Scripts\python tools\make_style_previews.py`

## AI (ide & naskah)
Diatur di menu Pengaturan:
- **Gemini (gratis, disarankan):** provider OpenAI-compatible, Base URL `https://generativelanguage.googleapis.com/v1beta/openai`, model `gemini-2.5-flash`, API key dari aistudio.google.com
- OpenRouter / OpenAI / Groq / Claude
- Ollama lokal (default `qwen3.5:4b`): gratis, tapi lambat di CPU (bisa beberapa menit per permintaan) dan kualitas bahasanya terbatas.
- Tanpa API: tombol **Prompt manual** menyalin prompt (beserta hasil riset). Tempel ke ChatGPT/Claude/Gemini, lalu tempel jawaban JSON-nya kembali.

## Catatan
- Proses berat (transkripsi, render, LLM lokal) dijalankan satu per satu dan dibatasi 2 thread CPU, karena PC ini bisa restart jika CPU 100% terlalu lama.
- Data proyek ada di `data/projects/<id>/` (assets, recordings, work, output).
- Instagram/Facebook (dan sebagian TikTok) butuh login. Pilih browser di Pengaturan → Cookies browser.
- Perhatikan hak cipta untuk cuplikan video orang lain. Pakai seperlunya sebagai bahan komentar atau ulasan.
