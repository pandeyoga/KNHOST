# P1-G — Stok terkunci, barang yang sama di dua baris, akses antar-PT

Status: selesai dikerjakan, menunggu ulasan. Cabang `kerja/P1-G`, sudah memuat ujung bersama `5c29e8f2` dan G7-T2 `c75d60f5`.
Rincian uji dan butir akses: `gel/laporan/P1-G.md` (di luar repo).

## Yang berubah untuk pengguna
- **Barang yang sama di dua baris pesanan** kini dihitung per baris. Pending, roll yang datang, roll yang dilepas atau ditolak mutu, dan
  barang kurang di gudang hanya mengubah baris yang bersangkutan. Dulu Pending bisa tertulis kurang dari yang sebenarnya.
- **Piutang, faktur per surat jalan, retur, laba, dan insentif** memakai harga baris yang dikirim. Contoh 60 m @ 45.000 dan 40 m @ 90.000:
  mengirim baris kedua mencatat piutang Rp3.996.000, dulu Rp1.998.000.
- **Roll pilihan Admin Sales** dipakai untuk kedua baris. Dulu baris kedua mengambil roll lain.
- **Koreksi jumlah atau harga** barang yang ada di dua baris ditolak dengan alasan yang jelas; pesanannya dibuat baru.
- **Membatalkan satu barang** ikut melepas panjang yang dipesan di roll yang belum dipotong (kodenya dari G7-T2, di sini diuji dan dijaga).
- **Akses:** rute tulis memeriksa badan usaha dokumennya, dan memasang tag pada roll memeriksa gudang tugas orangnya di semua jalur.

## Pintu dan pemeriksa
- `services/baris_pesanan.py`: satu tempat memutuskan jumlah milik baris mana. `verify_baris_pesanan.py` (baru, di `gate.sh`, ada uji sendiri).
- `verify_doc_fence.py` dan `verify_scope_guard.py` diperluas ke jalur yang dulu tidak terbaca.
- Usulan untuk `memory/INVARIANTS.md`: **INV-BARIS-01** (angka pesanan per baris; pelepas roll mengenal roll yang dipesan sebagian),
  perluasan **INV-SCOPE-02** (semua jalur sebuah rute) dan **G-SCOPE-01** (pagar lokasi pada rute tulis).

## Bukti uji
- Uji unit 38 lulus (`test_GB_P1-G_akses`, `_tag_lokasi`, `_baris_kembar`), yang menguji perbaikan merah di kode lama. Tetangga: 8 berkas 195 lulus (sebelum
  perbaikan kunci di bawah), lalu 2 berkas 48 lulus sesudahnya.
- Pesanan satu baris per barang: 3.000 pesanan acak sama persis dengan rumus lama, tanpa toleransi.
- MongoDB asli, `scripts/uji_mati/baris_kembar.py`: server mati di 6 titik untuk lepas, isi Pending, dan kirim; semuanya tuntas dan cocok.
  Delapan orang bersamaan pada satu barang, 9 putaran: tidak ada selisih. Uji ini menemukan satu kunci pesanan yang tertinggal; sudah dibetulkan.
- Merah, bukan dari unit ini: `verify_posting_coverage` 12 pelanggaran di berkas G7-T2 (daftar dasarnya belum disesuaikan).

## Keputusan (bawaan, bisa diubah pemilik)
- Pesanan lama tanpa tanda baris: baris pertama diisi dulu sampai habis. Bila ada rencana kirim, rencana itu yang dipakai.
- Tutup sisa dan batal satu barang tetap menolak barang yang ada di dua baris.

## Belum diuji / ditampung
- Belum dijalankan: suite penuh, `gate.sh`, dan layar di peramban. Jurnal lama yang sudah salah harga tidak dibetulkan otomatis.
- Rencana pemenuhan hanya mengisi satu baris Pending per barang; nota untuk barang kembar di dasbor insentif tercatat di baris pertama.
- Titipan untuk unit lain dan keputusan soal akses: di laporan.
