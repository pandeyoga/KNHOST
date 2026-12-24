# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: menunggu tinjauan. Rancangan kotak kerja sendiri ada di G8-B; unit ini menyediakan datanya.

## Yang berubah untuk pengguna
- **Jejak Dokumen** punya bagian "Riwayat status": kapan, dari status apa ke apa, oleh siapa, siapa yang memegang sekarang, dan targetnya.
  Pesanan lama memakai riwayat yang sudah tersimpan; bila status terakhirnya dulu berganti tanpa jejak, layar mengatakannya apa adanya.
- **Giliran saya tidak hilang karena dibaca.** Pekerjaan hilang bila dokumennya pindah tahap atau selesai. Dokumen yang kembali ke tahap lama
  memberi tahu lagi. Pemberitahuan biasa tetap hilang setelah dibaca.
- **Nama status satu kamus** untuk 24 jenis dokumen, dari server. Yang tampak berubah: opname "Open" → "Terbuka", "Submitted" → "Diajukan".
- **Pengaturan → Sistem → Riwayat & Kesehatan** memberi peringatan hanya bila ada riwayat dokumen yang gagal tercatat, beserta contohnya.

## Isi teknis
- `backend/doc_status_registry.py` (kamus) → `scripts/buat_kamus_status.py` → `frontend/src/utils/kamusStatus.json`.
- `backend/services/doc_events.py`: `catat_kejadian` hanya-tambah; kejadian yang sama ditulis sekali. Gagal mencatat tidak menggagalkan aksi:
  masuk antrean, disusulkan sapuan 5 menitan, tercatat di log.
- `backend/services/pintu_status.py` (`tulis`, `ambil`, `tulis_banyak`): status lama diambil pada tulisan yang sama. Dijaga
  `verify_pintu_status.py` (INV-STATUS-01) di gate; garis dasar 49 tulisan hanya boleh turun.
- `GET /documents/kejadian/{jenis}/{id}` memakai izin dan pagar yang sama dengan Jejak Dokumen. Notifikasi menyimpan
  `doc_type` dan `doc_id`; yang lama dilengkapi saat dibaca. Tidak ada data lama yang dimigrasi.

## Bukti
MongoDB asli (salinan data audit); baris pertama memanggil layanannya langsung, sisanya lewat server:

| Diperiksa | Hasil |
|---|---|
| 20 perpindahan bersamaan pada satu pesanan; kejadian sama dikirim 20 kali | satu menang; satu kejadian pada keduanya |
| 8 keputusan bersamaan atas KSC/SO-00033 | satu diterima, tujuh 409; linimasa: Menunggu persetujuan → Disetujui |
| Permintaan beli dibuat, diajukan, disetujui | tiga kejadian berurutan, pelakunya benar |
| Giliran sebelum dan sesudah "tandai semua terbaca" | gudang 34 dan 34; keuangan 17 dan 11, yang hilang enam pesanan tanpa permintaan faktur |

- Linimasa memakai indeks. Layar Jejak diperiksa di komputer dan HP, tanpa galat. Peringatan Kesehatan diperiksa dengan jawaban server yang diubah di peramban.
- Uji baru `tests_mem/test_GB_G2B_*.py`: 43 lulus. Di pohon dasar, 25 dari 31 yang bisa dijalankan merah.
- Uji terkait: 235 + 240 + 362 lulus; yang sempat merah karena unit ini diperbaiki dan lulus ulang. Satu merah sejak dasar:
  `test_PRT9_izin_bawaan::test_U01` (izin `ekatalog` dan `sales_dashboard` belum ada di daftar uji). Uji layar: 145 lulus (12 berkas).
- Penjaga: hasil sama dengan pohon dasar, ditambah INV-STATUS-01 yang hijau. Merah sejak dasar, jumlahnya sama: `auth_coverage` 7,
  `list_export` 2, `entity_label` 1, `numeric_bounds` 5, `to_list_bound` 5, `ref_unlink` 6, `ui_standard` 216, `no_secrets`.
  Belum dijalankan: seluruh `tests_mem`, seluruh jest, `gate.sh` (bagian integrator), dan penjaga yang mengubah data.

## Dampak ke fitur lain
- Tiap perpindahan status bertambah satu tulisan ke `doc_events`. Diukur di server uji yang sedang padat: median 11,5 ms → 24,0 ms per perpindahan.
- `job_turn_scan` kini juga menutup giliran yang sudah beres dan menyusulkan kejadian tertunda. Penjaga `verify_atomic_claim` dan
  `verify_alokasi_pesanan` ikut menilai tulisan lewat pintu (`_common.buka_pintu_status`).

## Keputusan yang diambil
1. Finance: pesanan yang pelanggannya tidak meminta faktur hanya perlu dibaca, tidak menggantung sebagai pekerjaan.
2. Pemegang dokumen baru (pesanan khusus, sample, SPK makloon) = pembuatnya bila belum ditunjuk. Tugas gudang dipegang gudangnya.
3. Antrean kejadian yang gagal ada di memori server, jadi hilang bila server dimulai ulang; dokumennya tercatat lagi pada perubahan berikutnya.

## Belum: 49 tulisan status di luar pintu (hampir semua di berkas yang sedang disunting unit lain)
Sementara itu tercatat lewat jaring `audit()` bila aksinya diaudit. Gantinya: `update_one` → `pintu_status.tulis("X", ...)`,
`find_one_and_update` → `pintu_status.ambil("X", ...)`, lalu turunkan garis dasar.
- G3-A: `outbound_picking` 22, `wms` 303, `goods_receipt_service` 325/806 · G6-B: `credit_note_service` 410/420/579/606/634
- G1-D, G6-B: `amendment_service` 819/842/854/916 · G1-D: `so_line_cancel_service` 101 · G6-C: `return_rolls_service` 276, `return_service` 2007/2135/2149
- G7-T: `ar_receipt_service` 1054/1184, `inbound_complete_service` 559/647, `purchase_return_service` 635/1269, `shipment_service` 126
- G3-A, G6-A, G7-L2: `purchase_orders` 112/969/999/1055, `purchase_orders_extra` 115/143/288, `rfq_service` 383, `makloon_order_service` 2229/2623
- G6-A: `pr_sourcing_service` 129, `qc_service` 455, `rnd_sample_service` 367/850/950/1010/1118/1540, `special_order_phase2` 226/844,
  `special_order_routing` 108 · tanpa penyunting: `makloon_claim_service` 360, `makloon_loss_service` 245/288

## Temuan di luar unit
- `purchase_requisition_service.py:353`: persetujuan bersamaan sama-sama berhasil (4 dari 8 dijawab 200) karena tulisannya tidak bersyarat status.
