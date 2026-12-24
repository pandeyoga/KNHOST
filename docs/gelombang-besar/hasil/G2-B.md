# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: putaran 2 selesai (temuan peninjau dibetulkan), menunggu tinjauan ulang. Kotak kerjanya sendiri ada di G8-B.

## Yang berubah untuk pengguna
- **Jejak Dokumen** punya bagian "Riwayat status": kapan, dari status apa ke apa, oleh siapa, siapa yang memegang sekarang, dan targetnya.
  Dokumen lama memakai riwayat yang tersimpan; yang tidak tercatat, di tengah atau di ujungnya, dikatakan tidak tercatat.
- **Giliran saya tidak hilang karena dibaca.** Pekerjaan hilang bila dokumennya pindah tahap atau selesai. Dokumen yang kembali ke tahap lama
  memberi tahu lagi. Pemberitahuan biasa hilang setelah dibaca, hanya bagi orang yang membacanya.
- **Nama status satu kamus** untuk 24 jenis dokumen, dari server (mis. opname "Open" → "Terbuka").
- **Pengaturan → Sistem → Riwayat & Kesehatan** memberi peringatan hanya bila ada riwayat dokumen yang gagal tercatat, beserta contohnya.

## Isi teknis
- Kamus: `backend/doc_status_registry.py` → `scripts/buat_kamus_status.py` → `frontend/src/utils/kamusStatus.json`.
- `backend/services/doc_events.py`: kejadian yang sama ditulis sekali. Gagal mencatat tidak menggagalkan aksi: masuk antrean (disalin ke
  `$LOCAL_STORAGE_DIR/antrean/`, jadi bertahan saat server mati) dan disusulkan sapuan 5 menitan.
- `backend/services/pintu_status.py` (`tulis`, `ambil`, `tulis_banyak`): status lama diambil pada tulisan yang sama. Dijaga
  `verify_pintu_status.py` (INV-STATUS-01) di gate: garis dasar 49 tulisan hanya boleh turun, dan nama koleksi di setiap panggilan harus terdaftar.
- `GET /documents/kejadian/{jenis}/{id}` memakai izin dan pagar yang sama dengan Jejak Dokumen. Notifikasi menyimpan
  `doc_type` dan `doc_id`; yang lama dilengkapi saat dibaca. Tidak ada data lama yang dimigrasi.

## Bukti putaran 1
- MongoDB asli: 20 perpindahan bersamaan pada satu pesanan, satu menang; kejadian sama dikirim 20 kali, satu catatan. Lewat server: 8 keputusan
  bersamaan atas KSC/SO-00033, satu diterima, tujuh 409; permintaan beli dibuat, diajukan, disetujui = tiga kejadian berurutan.
- Giliran sebelum dan sesudah "tandai semua terbaca": gudang 34 dan 34; keuangan 17 dan 11 (yang hilang enam pesanan tanpa permintaan faktur).
- Uji baru 43 lulus (25 dari 31 merah di pohon dasar), uji terkait 837, uji layar 145; layar diperiksa di komputer dan HP.

## Putaran 2: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| Opname RFID gagal diselesaikan (500, lalu 409) | mulai → selesai 200 → kirim ulang ditolak "sudah selesai"; dua sesi yang benar-benar terkunci diteruskan, satu hasil per sesi. Alat genggam: uji otomatis |
| Satu orang membaca, giliran rekannya ikut tertutup | ditutup per orang; pekerjaan yang beres tetap ditutup untuk semua |
| Dokumen lama ditulis "Dibuat · status sekarang" | tanggal dibuat, lalu "Sekarang X. Perjalanannya sampai ke status itu tidak tercatat." |
| Kejadian hilang tidak terlihat | lubang bertanda di linimasa, antrean bertahan, yang dibuang terhitung di Kesehatan (batas 5.000) |
| Jaring mencatat perpindahan yang tidak pernah terjadi | MongoDB asli, jaring dan perpindahan beradu: 13 palsu dari 80 → 0 dari 800, juga saat pencatat sengaja digagalkan |
| Kecil | `susulkan()` bersamaan aman; kabar terbaca tidak memakan batas 300; label retur jual, uji ulang kain, dan retur beli dibetulkan |

- Ditemukan saat menggabung: linimasa kiriman, kunjungan, dan prospek menjawab 500 di cabang kerja (impor hilang saat gabungan). Dibetulkan di sini.
- Uji: 74 uji unit ini lulus (di kode lama: 9 dari 10 uji opname dan 17 uji lain merah). Uji opname, RFID, alat genggam, dan retur yang ada: 421 lulus;
  1 gagal dan 8 galat (`test_RFID_ABCD_perbaikan` M2_M3, `test_DS5_tanda_eksplisit`) sama persis di pohon sebelum perubahan. Uji layar 81 lulus.
- Penjaga: `verify_pintu_status` hijau (49 dari garis dasar 49); penjaga lain yang merah sama isinya dengan pohon sebelum perubahan.
- Belum: teks baru di Riwayat status dan Kesehatan hanya diuji lewat uji layar otomatis, belum dilihat di peramban (antrean bangun penuh).

## Dampak ke fitur lain
- Tiap perpindahan status bertambah satu tulisan ke `doc_events` (di server uji yang padat: median 11,5 ms → 24,0 ms).
- `job_turn_scan` kini juga menutup giliran yang sudah beres dan menyusulkan kejadian tertunda.

## Keputusan yang diambil
1. Finance: pesanan yang pelanggannya tidak meminta faktur hanya perlu dibaca, tidak menggantung sebagai pekerjaan.
2. Pemegang dokumen baru (pesanan khusus, sample, SPK makloon) = pembuatnya bila belum ditunjuk. Tugas gudang dipegang gudangnya.
3. Retur beli "Disetujui" baru dianggap selesai sesudah pemasok menerima atau barangnya kembali. Hitungan yang dibuang dilaporkan 30 hari.

## Belum: 49 tulisan status di luar pintu
Tercatat lewat jaring `audit()` bila aksinya diaudit. Gantinya `pintu_status.tulis/ambil`, lalu turunkan garis dasar. Baris persisnya:
`verify_pintu_status.py --daftar`. Terbanyak: `rnd_sample_service` 6, `credit_note_service` 5, `amendment_service` 4, `purchase_orders` 4,
`purchase_orders_extra` 3, `return_service` 3; masing-masing 2: `ar_receipt_service`, `goods_receipt_service`, `inbound_complete_service`, `makloon_loss_service`, `makloon_order_service`,
`purchase_return_service`, `special_order_phase2`; masing-masing 1: `makloon_claim_service`, `outbound_picking`, `pr_sourcing_service`,
`qc_service`, `return_rolls_service`, `rfq_service`, `shipment_service`, `so_line_cancel_service`, `special_order_routing`, `wms`.

## Temuan di luar unit
- `purchase_requisition_service.py:353`: persetujuan bersamaan sama-sama berhasil (4 dari 8 dijawab 200) karena tulisannya tidak bersyarat status.
