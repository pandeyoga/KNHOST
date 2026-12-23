# G1-D — Stok per kota, aturan lot di semua jalur, pemenuhan jujur

Status: `implemented_pending_review` (jalur stok, menunggu pemeriksa). Cabang `kerja/G1-D`, dasar `0f05c380`.

## Yang berubah untuk pengguna
* **Lokasi = kota.** Mulai jualan (komputer dan HP) memilih kota. Stok, chip, saringan "hanya lokasi ini", dan pencadangan
  memakai semua lokasi di kota itu. "Kota Bandung", "BANDUNG", dan "Kab. Bandung" dibaca sama.
* **Tempat ambil** baru ditanya saat ambil sendiri; bila kota itu hanya punya satu lokasi, terisi sendiri.
* **Kota cadangan** (bila kota tujuan kurang stok) kini pengaturan "urutan kota", bukan daftar tetap di kode.
* **Aturan lot toko** berlaku di pencadangan pesanan, pengisian kekurangan otomatis, ubah pesanan oleh admin, pilih roll
  sendiri, dan Ganti Roll.
* Bila satu lot tidak cukup, checkout menyebut lot terbesar dan memberi pilihan: bagi kiriman, campur dengan persetujuan
  toko, atau tunggu. Sisa beda lot menunggu di pesanan sampai tombol "Toko setuju lot berbeda" ditekan; nama orang toko,
  pencatat, dan waktunya tersimpan.
* **Layar pemenuhan** hanya menawarkan kain yang benar-benar tersedia; gudang nonaktif dihitung nol.
* **Saran "Genapkan ke Roll Utuh"** memakai urutan yang sama dengan pencadangan: satu lot untuk toko yang mewajibkannya, dan
  roll di kota pilihan lebih dulu.
* Pesanan yang kalah cepat dari pesanan lain merencanakan ulang rollnya, tidak lagi memegang separuh lot.

## Cara kerjanya
* Satu penyeragam kota: `services/kota.py`. Satu pintu pencadangan: `services/alokasi_pesanan.py` (konteks pesanan wajib);
  dijaga `scripts/guardrails/verify_alokasi_pesanan.py` (INV-LOT-01, sudah masuk `scripts/gate.sh`).
* `POST /api/sales-orders/{id}/lot-approval` (izin `order.update`). Pesanan menyimpan `fulfillment_city`; pesanan lama yang
  hanya punya lokasi tetap terbaca (kotanya = kota lokasi itu). Tidak ada migrasi data.
* `allocation.mode` dan `allocation.priority_order` tidak pernah dibaca mesin: disembunyikan dari layar, kuncinya tetap ada.

## Bukti uji
* Backend baru (`test_GB_G1D_{kota,lot,pemenuhan_jujur}`) + BSK6 + `tests/test_allocation_policy_17`: 74 lulus.
* Uji lama terkait (40 berkas `tests_mem`, per kelompok): 470 lulus, 1 gagal: `test_G3C_FX_I4_override` memakai tanggal
  kirim tetap 5 Des 2026 yang sudah lewat. 36 berkas dijalankan sebelum perbaikan saran "Genapkan" (4 lainnya sesudahnya).
* Balapan di MongoDB asli lewat server uji: dua pesanan berebut satu lot, lima pesanan berebut tiga roll, tiga persetujuan
  bersamaan, dua pesanan berebut satu roll: semua lulus; tidak ada roll terjanji ganda, saldo = isi pesanan. Putaran
  pertama menemukan pesanan yang kalah cepat memegang separuh lot; sudah diperbaiki.
* Uji lama yang butuh MongoDB asli: `test_fix2_stock_figures` 12 lulus, 4 gagal, sama dengan dasar (memakai ID lokasi dan PT
  data acuan lain; dengan ID lokasi dipetakan 15 lulus, 1 gagal yang sama). `test_g3_phase01` 25 lulus, 3 gagal, sama dengan
  dasar. `test_fix9_makloon_lock` 12 lulus, 1 gagal karena pagar skrip menolak nama DB uji.
* Layar: 36 berkas, 325 uji lulus, dengan pengganti `cmdk` di luar repo (kendala lingkungan yang sudah tercatat).
* Alur nyata di peramban, komputer dan HP: pilih Bandung (Rancamalang 100 + Soreang 60 = 160 tampil), pesan 150 untuk toko
  wajib satu lot, pilih bagi kiriman, pesanan jadi dengan sisa 50, toko setuju, 50 terisi dari Soreang. Ganti Roll dan
  Rencana pemenuhan juga dicoba di komputer. Tiga perbaikan kalimat kecil sesudahnya hanya diuji lewat jest.
* Belum dijalankan: `tests_mem` penuh, jest penuh, `gate.sh` (bagian integrator).

## Dampak ke fitur lain
* Pemakai stok per lokasi menerima `city` (`site_id` tetap jalan). Pencadangan otomatis tidak lagi memakai gudang nonaktif.
* `preview-lots` mengembalikan `requires_lot_choice` dan `lot_options`. Checkout dan pembuatan pesanan bisa menjawab 409
  `SINGLE_LOT_NOT_ENOUGH` / `LOT_NEEDS_APPROVAL`.
* Uji lama yang disesuaikan karena aturannya berganti: `uat24F1`, `stockFigures` (Lokasi = kota),
  `tests/test_fix2_stock_figures.py` (sama), `tests/test_g3_phase01.py` dan `tests/test_fix9_makloon_lock.py`
  (pencadangan lewat pintu baru).

## Keputusan yang diambil
* Persetujuan toko dicatat siapa pun yang boleh mengubah pesanan; nama orang toko wajib (paling sedikit 3 huruf).
* Persetujuan dari Ganti Roll hanya dicatat; roll dipilih orang, tidak diisi otomatis.
* Penerimaan barang tetap memilih satu lokasi, seperti sebelumnya.

## Belum
* Harga khusus per lokasi belum ada di mesin harga, jadi belum ada yang perlu dipilihkan lokasinya.
* Satu Surat Jalan masih bisa memuat dua lot sesudah toko setuju; pemisahan per kiriman dilakukan gudang.
* Tanda "campur lot" di pesanan tidak diperbarui saat kekurangan terisi lot lain (perilaku lama).
* INV-LOT-01 perlu ditambahkan ke `memory/INVARIANTS.md` oleh integrator.
