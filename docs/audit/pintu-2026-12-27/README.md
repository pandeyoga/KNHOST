# Audit pintu ganda, 27 Desember 2026

> **Diminta pemilik 27 Des 2026.** Seluruh fitur tanpa terkecuali, khusus mencari satu pekerjaan yang terbagi ke beberapa pintu, sebelum perbaikan dilanjutkan.
> Audit ini **hanya membaca dan menguji di salinan data contoh**. Tidak ada kode aplikasi yang diubah. Versi yang diaudit: `511d1439` (sama dengan `main`).

## Keadaan akhir (28 Des 2026)
Semua gelombang selesai. Mulai baca dari `KEPUTUSAN_PEMILIK.md` (63 jawaban pemilik), `PINTU_RESMI.md` (C30 sampai C43 belum dijawab), `PAKET_PERBAIKAN.md` (urutan kerja), `PENCEGAHAN.md` (penjaga), dan `SEMENTARA.md` (aturan tim).
Angka: `hasil/B/RINGKASAN.md`. Seberapa banyak yang terlewat: `hasil/F/recall4.jsonl` (11 dari 27 tertangkap lengkap), jadi setiap modul dibaca ulang saat diperbaiki.
Halaman untuk pemilik dibuat dengan `python alat/halaman/buat.py <folder>`. Kode aplikasi belum diubah; perbaikan menunggu perintah pemilik.

## Melanjutkan dari sini

Semua keadaan audit ada di folder ini, bukan di ingatan pemeriksanya. Sesi baru cukup:

1. baca berkas ini, lalu `STATUS.md` (dibuat skrip: berapa yang sudah, berapa yang belum);
2. ambil paket yang belum lengkap, beri pemeriksanya `PANDUAN_PEMERIKSA.md` dan berkas paketnya;
3. sesudah selesai, jalankan `python alat/status.py` dan commit folder ini.

| Berkas | Isi |
|---|---|
| `daftar/` | Daftar induk yang dibuat mesin dari kode: 1.334 aksi simpan, 1.121 rute baca (513 menghitung angka), 59 tugas terjadwal, 318 layar, tempat panggilnya, penulis tiap koleksi, dan `kosakata.json` untuk nama pekerjaan |
| `PANDUAN_PEMERIKSA.md` | Aturan main pemeriksa: apa yang dicari, cara membedakan yang wajar dari yang merusak, format keluaran |
| `SKENARIO.md` | Kata pandu dan skenario lapangan untuk jalur yang tidak lancar |
| `ALUR_LINTAS.md` | 23 alur dari ujung ke ujung untuk gelombang E |
| `alat/` | Pembuat daftar induk, pembagi paket, papan kemajuan, dan jalur uji yang bisa dipulihkan |
| `hasil/` | Keluaran tiap gelombang, satu baris per catatan |
| `LAPORAN.md`, `PINTU_RESMI.md` | Dibuat di akhir: temuan, daftar pintu resmi untuk disetujui pemilik, rancangan aturan dan pemeriksa otomatis |

## Mengapa audit sebelumnya melewatkannya

Audit sebelumnya memeriksa per fitur, per layar, atau per modul. Setiap fitur benar bila dilihat sendiri; yang salah adalah hubungan antar fiturnya. Karena itu
sumbu audit ini **pekerjaan**, bukan modul. Modul hanya dipakai untuk membagi tugas membaca.

## Metode

Disusun dari riset 27 Des (sumber di bawah). Tidak ada satu teknik baku untuk masalah ini, jadi dipakai gabungan:

| Langkah | Teknik | Untuk apa |
|---|---|---|
| Daftar induk dibuat mesin | Inventaris kode, dicocokkan dari dua arah: rute server yang dirakit dan panggilan di layar | Supaya "semua" punya angka, dan pemeriksa tidak bisa melewatkan sesuatu diam-diam |
| Setiap aksi diberi nama pekerjaan | Analisis tugas dari bawah (aksi) dan dari atas (cerita usaha) | Dua aksi dengan pekerjaan yang sama = calon pintu ganda |
| Tabel pembanding aturan | Matriks kontrol: baris = aturan, kolom = pintu | Menunjukkan aturan mana yang hilang di pintu mana |
| Daftar angka dan isian | Satu nama angka = satu rumus; satu isian = satu tempat | Menangkap angka yang dihitung sendiri-sendiri dan isian berulang |
| Uji banding | Pekerjaan yang sama dijalankan lewat pintu A dan B dari keadaan basis data yang persis sama, lalu hasil akhirnya dibandingkan mesin | Bukti, bukan pendapat |
| Kata pandu jalur tidak lancar | HAZOP: tidak, kurang, lebih, sebagian, terbalik, terlambat, bersamaan, batal, dan seterusnya | Menggali kejadian lapangan secara teratur, tidak mengandalkan ingatan |
| Pembantahan | Pemeriksa lain yang tidak melihat alasan pemeriksa pertama mencoba membuktikan temuannya salah | Menyaring temuan palsu |
| Ukuran yang terlewat | Dua pemeriksa bebas pada sebagian pekerjaan, ditambah masalah lama yang sengaja tidak diberitahukan | Memperkirakan berapa yang belum ketemu |

## Gelombang kerja

| Gelombang | Isi | Selesai bila |
|---|---|---|
| 0 | Daftar induk | Setiap aksi, angka, layar, dan tugas otomatis masuk tepat satu paket |
| Percobaan | Satu modul diperiksa dua pemeriksa yang tidak saling melihat | Panduan diperbaiki dari hasilnya |
| A | Per modul, 19 paket sejajar, hanya membaca kode | Skrip menyatakan 19 paket lengkap: tidak ada aksi, angka, atau layar tanpa baris |
| B | Digabung per pekerjaan, lintas paket | Nama disatukan; pintu dari modul lain masuk ke pekerjaan yang sama |
| C | Uji banding tiap pekerjaan yang pintunya ganda | Setiap pekerjaan ganda punya hasil jalan atau alasan tidak bisa dijalankan |
| D | Jalur tidak lancar per pekerjaan | Setiap kata pandu terisi: aman, temuan, atau tidak berlaku beserta alasannya |
| E | Alur lintas modul dari ujung ke ujung dengan skenario lapangan | Setiap alur dijalankan sampai uang dan stoknya cocok |
| F | Pembantahan dan ukuran yang terlewat | Semua temuan berat dibantah sekali; angka perkiraan yang terlewat ditulis |
| G | Laporan, pintu resmi, dan rancangan pencegahan | Pemilik bisa menyetujui per pekerjaan |

## Batas yang harus disebut di laporan

* Audit membandingkan dengan daftar induk versi ini. Kode yang berubah sesudahnya harus dipetakan lagi.
* Alat fisik (handheld, printer, reader) dan pembaca foto ditirukan program.
* Skenario lapangan disusun dari pengetahuan umum dan cerita pemilik; orang gudang, sopir, dan sales belum ditanya langsung.
* Perkiraan jumlah yang terlewat adalah batas bawah: pemeriksa yang sejenis punya titik buta yang sama.

## Sumber metode

IEC 61882 (HAZOP) · Nielsen Norman Group: analisis tugas, evaluasi heuristik · W3C WCAG 2.2 SC 3.3.7 (isian berulang) · Thomas & Hunt, *The Pragmatic Programmer*
(satu pengetahuan satu tempat) · Metz, *The Wrong Abstraction* (kapan jangan digabung) · NIST, pengujian kombinatorial · El Emam & Laitenberger dan Briand dkk.
(memperkirakan cacat yang terlewat) · Yuan dkk., OSDI 2014 (kegagalan di jalur penanganan galat) · Anthropic, *multi-agent research system* dan *context engineering* ·
Cognition, *Don't Build Multi-Agents* · dokumentasi SAP, Dynamics 365, Odoo, ERPNext, NetSuite untuk pembanding pintu resmi.
