# Sistem Presensi Pameran (ExpoPresence)

Prototipe aplikasi web full-stack Python untuk **presensi pengunjung pameran berbasis tag barcode**, **rating & komentar terverifikasi**, **reward lencana & tombol share**, serta **Global Ranking Stan Pameran yang ditentukan sepenuhnya oleh algoritma TF-IDF + BM25F**.

## Fitur Utama

- **Autentikasi Pengunjung (`Login / Register`)**: Hashing kata sandi PBKDF2-HMAC-SHA256 dan sesi berbasis token/cookie. Tersedia akun demo (`pengunjung1` / `pameran123` dan `siti_n` / `pameran123`).
- **Kunjungi Beberapa Stan & Tag Barcode**: Setiap stan memiliki barcode unik **Code39 SVG** (`/api/booths/{id}/barcode.svg`). Pengunjung dapat scan via kamera (`BarcodeDetector`), mengetik kode, atau simulasi cepat 1-klik.
- **Rating & Komentar Terverifikasi**: Formulir rating (1–5★) dan komentar **terkunci** hingga pengunjung memindai barcode stan tersebut.
- **Global Ranking Algoritmik (TF-IDF + BM25F)**: Peringkat global stan ditentukan oleh algoritma (40% BM25F Multi-Field, 20% TF-IDF Informativitas Komentar, 25% Bayesian Average Rating, 15% Log-Presensi Terverifikasi) — bukan voting atau pengurutan manual user.
- **Reward Lencana & Tombol Share**: 6 lencana (*Bronze*, *Silver*, *Gold*) terbuka otomatis berdasarkan presensi, ulasan, dan aktivitas berbagi (Web Share API, Salin Teks, WhatsApp, X).

## Cara Menjalankan

```bash
cd C:\Users\ASUS\.gemini\antigravity\scratch\sistem-presensi-pameran
uvicorn app.main:app --reload --port 8000
```

Buka `http://127.0.0.1:8000` di browser, atau lihat dokumentasi API di `http://127.0.0.1:8000/docs`.

## Cara Menjalankan Pengujian

```bash
pytest -v
```

Lihat [ALGORITMA_DAN_LANDASAN_JURNAL.md](ALGORITMA_DAN_LANDASAN_JURNAL.md) untuk rincian rumus matematika dan sitasi jurnal ilmiah pendukung.
