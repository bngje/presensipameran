# Dokumentasi Algoritma & Landasan Jurnal Ilmiah

Dokumen ini menjelaskan arsitektur **Sistem Presensi Pameran (ExpoPresence)** serta landasan ilmiah berbasis artikel jurnal dan prosiding konferensi bereputasi (*peer-reviewed*) untuk setiap keputusan desain dan algoritma yang digunakan.

---

## 1. Mengapa Menggunakan **TF-IDF** untuk Ekstraksi Kata Kunci Global & Informativitas Komentar?

- **Rujukan Ilmiah:** Salton, G., & Buckley, C. (1988). *Term-weighting approaches in automatic text retrieval*. **Information Processing & Management**, 24(5), 513–523.
- **Fakta Penguat:**
  Salton & Buckley (1988) membuktikan secara empiris bahwa pembobotan istilah (*term weighting*) berbasis kombinasi *Term Frequency* (frekuensi lokal kata dalam dokumen), *Inverse Document Frequency* (kelangkaan kata secara global di seluruh korpus), dan *length normalization* menghasilkan performa temu kembali teks yang konsisten dan unggul dibandingkan representasi sintaktik sederhana. Kata yang muncul terlalu sering di hampir semua dokumen memperoleh bobot diskriminatif rendah, sedangkan istilah tematik yang spesifik memperoleh bobot tinggi.
- **Implementasi di Sistem (`app/ranking.py`):**
  1. Menghapus *stopword* Bahasa Indonesia dan Inggris agar kata sambung tidak mendominasi skor.
  2. Menghitung **Smooth IDF** dan **Sublinear TF** untuk mengekstrak *Top-12 Kata Kunci Global* ($Q_{\text{global}}$) secara otomatis dari seluruh korpus stan dan ulasan pengunjung — tanpa campur tangan user.
  3. Menghitung **Informativitas Leksikal Komentar** ($I_{\text{tfidf}}$) tiap stan untuk membedakan komentar yang substansial/deskriptif dari komentar singkat yang miskin informasi.

---

## 2. Mengapa Menggunakan **BM25F** (Bukan BM25 Biasa atau TF-IDF Saja) untuk Ranking Stan Pameran?

- **Rujukan Ilmiah:**
  1. Robertson, S. E., Zaragoza, H., & Taylor, M. J. (2004). *Simple BM25 extension to multiple weighted fields*. **Proceedings of the 13th ACM International Conference on Information and Knowledge Management (CIKM '04)**, pp. 42–49. DOI: [10.1145/1031171.1031181](https://doi.org/10.1145/1031171.1031181)
  2. Robertson, S., & Zaragoza, H. (2009). *The Probabilistic Relevance Framework: BM25 and Beyond*. **Foundations and Trends® in Information Retrieval**, 3(4), 333–389. DOI: [10.1561/1500000019](https://doi.org/10.1561/1500000019)
- **Fakta Penguat:**
  Robertson, Zaragoza, & Taylor (2004) menunjukkan bahwa dokumen terstruktur memiliki beberapa *field* dengan tingkat kepentingan berbeda (misalnya judul vs. isi). Menggabungkan skor BM25 per *field* secara linear setelah saturasi (*late fusion*) merusak sifat **saturasi non-linear** frekuensi kata pada BM25. Oleh karena itu, **BM25F** menggabungkan frekuensi kata berbobot beserta normalisasi panjang per *field* **terlebih dahulu** menjadi *pseudo-term-frequency* ($\widetilde{tf}_{t,d}$), baru kemudian menerapkan fungsi saturasi non-linear satu kali di level dokumen.
- **Implementasi di Sistem (`app/ranking.py`):**
  Setiap stan pameran dimodelkan sebagai dokumen multi-field:
  - `comments` (Komentar Pengunjung Terverifikasi): bobot $w = 3.0$, $b = 0.75$
  - `name` (Nama Stan): bobot $w = 2.5$, $b = 0.50$
  - `tags` (Kategori & Tag): bobot $w = 2.0$, $b = 0.40$
  - `description` (Deskripsi Stan): bobot $w = 1.2$, $b = 0.75$

  Rumus yang dijalankan:
  $$\widetilde{tf}_{t,d} = \sum_{f} \frac{w_f \cdot tf_{t,d,f}}{(1 - b_f) + b_f \cdot \frac{|f_d|}{\text{avgdl}_f}}$$
  $$\text{BM25F}(Q_{\text{global}}, d) = \sum_{t \in Q_{\text{global}}} q\_weight(t) \cdot \text{IDF}(t) \cdot \frac{\widetilde{tf}_{t,d}}{k_1 + \widetilde{tf}_{t,d}}, \quad k_1 = 1.2$$

---

## 3. Mengapa Peringkat Global Ditentukan oleh Algoritma (Menggunakan Bayesian Rating + Presensi Terverifikasi) dan Bukan User?

- **Prinsip Pengendalian Bias & Cold-Start:**
  Jika user dibebaskan melakukan *upvote* manual atau hanya memakai rata-rata rating mentah, stan yang baru dikunjungi 1 orang dengan rating 5★ akan mengalahkan stan dengan 20 pengunjung dan rata-rata 4.8★ (*small-sample problem*), serta rentan terhadap manipulasi suara (*gaming*).
- **Formula Gabungan Ranking Global (`compute_global_ranking`):**
  - **Bayesian Average Rating** menarik skor stan berjumlah ulasan sedikit menuju rata-rata global $m$ dengan bobot prior $C = 3$:
    $$R_{\text{bayes}}(d) = \frac{C \cdot m + \sum_{i=1}^{v_d} r_{d,i}}{C + v_d}$$
  - **Skor Global Hibrida (0–100):**
    $$S_{\text{global}}(d) = 100 \times \Big(0.40 \cdot \text{BM25F}_{\text{norm}}(d) + 0.20 \cdot I_{\text{tfidf}}(d) + 0.25 \cdot R_{\text{bayes\_norm}}(d) + 0.15 \cdot V_{\text{norm}}(d)\Big)$$
  - Pada antarmuka maupun endpoint `/api/ranking/global`, **tidak disediakan kontrol pengurutan manual ataupun tombol upvote oleh pengguna**.

---

## 4. Mengapa Menggunakan **Tag Barcode** untuk Presensi Fisik Pameran?

- **Rujukan Ilmiah:** Pérez-Sanagustín, M., Parra, D., Verdugo, R., García-Galleguillos, G., & Nussbaum, M. (2016). *Using QR codes to increase user engagement in museum-like spaces*. **Computers in Human Behavior**, 60, 73–85. DOI: [10.1016/j.chb.2016.02.012](https://doi.org/10.1016/j.chb.2016.02.012)
- **Fakta Penguat:**
  Studi empiris pada ruang pameran/museum oleh Pérez-Sanagustín et al. (2016) menunjukkan bahwa penggunaan kode pemindaian fisik (QR/barcode) di titik-titik pameran merupakan mekanisme berbiaya rendah (*cost-effective*) yang efektif untuk memverifikasi interaksi fisik pengunjung dan meningkatkan keterlibatan eksplorasi antar-stan.
- **Implementasi di Sistem (`app/main.py`, `app/badges.py`):**
  - Setiap stan menghasilkan barcode standar **Code39 SVG** (`/api/booths/{id}/barcode.svg`).
  - Pengunjung **wajib** memindai/menandai barcode (`POST /api/checkins`) sebelum diizinkan mengirim rating dan komentar (`POST /api/reviews` mengembalikan `403 Forbidden` jika belum check-in). Ini menjamin seluruh data ulasan yang masuk ke algoritma TF-IDF + BM25F berasal dari kunjungan fisik yang terverifikasi.

---

## 5. Mengapa Menggunakan **Reward Lencana (Badges)** dan **Tombol Share**?

- **Rujukan Ilmiah:**
  1. Hamari, J., Koivisto, J., & Sarsa, H. (2014). *Does Gamification Work? — A Literature Review of Empirical Studies on Gamification*. **Proceedings of the 47th Hawaii International Conference on System Sciences (HICSS)**, pp. 3025–3034. DOI: [10.1109/HICSS.2014.377](https://doi.org/10.1109/HICSS.2014.377)
  2. Yolthasart, S., Intawong, K., Thongthip, P., & Puritat, K. (2024). *The Game of Heritage: Enhancing Virtual Museum Visits Through Gamification for Tourists*. **TEM Journal**, 13(4). DOI: [10.18421/TEM134-70](https://doi.org/10.18421/TEM134-70)
- **Fakta Penguat:**
  Tinjauan literatur empiris oleh Hamari, Koivisto, & Sarsa (2014) memetakan bahwa *motivational affordances* seperti lencana (*badges/achievements*), poin, dan mekanik berbagi sosial (*social features*) umumnya menghasilkan dampak positif terhadap keterlibatan dan perilaku partisipatif pengguna sesuai konteksnya. Studi kuantitatif terkini oleh Yolthasart et al. (2024) di lingkungan pameran/museum juga mengonfirmasi bahwa elemen poin, lencana, dan papan peringkat meningkatkan keterlibatan pengunjung serta retensi pengalaman.
- **Implementasi di Sistem (`app/badges.py`):**
  Tersedia 6 lencana berjenjang (*Bronze*, *Silver*, *Gold*) yang terbuka otomatis: `Penjelajah Pemula`, `Pengulas Kritis`, `Penjelajah Aktif`, `Kontributor Ulasan`, `Master Pameran`, dan `Duta Pameran` (khusus aktivitas tombol Share).

---

## 6. Mengapa Stack **Python + FastAPI + SQLite**?

- **Alasan Teknis & Arsitektural:**
  - **FastAPI** berbasis ASGI (Starlette/Uvicorn) mendukung validasi tipe otomatis melalui Pydantic dan dokumentasi OpenAPI (`/docs`), mempercepat pengujian endpoint serta integrasi modul analitik teks Python (`app/ranking.py`) secara langsung tanpa latensi antar-layanan.
  - **SQLite** terintegrasi langsung di pustaka standar Python (`sqlite3`), bersifat *zero-configuration* dan portabel dalam satu berkas database (`data/pameran.db`), sehingga ideal untuk prototipe riset maupun reproduktibilitas pengujian.
