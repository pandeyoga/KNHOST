# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: putaran 3 selesai (temuan peninjau dibetulkan), menunggu tinjauan ulang. Kotak kerjanya sendiri ada di G8-B.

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
- `backend/services/pintu_status.py` (`tulis`, `ambil`, `tulis_banyak`, `ganti`): status lama diambil pada tulisan yang sama. Dijaga
  `verify_pintu_status.py` (INV-STATUS-01) di gate: garis dasar 0, jadi tulisan status baru di luar pintu langsung merah.
- `GET /documents/kejadian/{jenis}/{id}` memakai izin dan pagar yang sama dengan Jejak Dokumen. Notifikasi menyimpan
  `doc_type` dan `doc_id`; yang lama dilengkapi saat dibaca. Tidak ada data lama yang dimigrasi.

## Putaran 3: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| PO diterima gudang tanpa tercatat, lalu "Selesai" ditulis atas nama orang yang hanya menandai tahap | 40 tulisan status yang tersisa lewat pintunya dengan pelaku sebenarnya. Di server: dibuat Budi, disetujui Dewi, diterima Eko (dua baris atas nama Eko), Dewi menandai tahap: riwayat tidak berubah |
| Jaring menebak pelaku | nama hanya bila riwayat dokumen atau auditnya menyebut perpindahan itu; selain itu tanpa nama, "tidak tercatat siapa", dan tandanya menetap |
| PO lama tanpa riwayat, disetujui hari ini | tercatat "Menunggu persetujuan → Menunggu barang · Dewi" (KSC/PO-00026 di server uji) |
| "Dibuat · Disetujui" atas nama pemutusnya | "Dibuat" oleh pembuatnya, keputusan di baris sendiri oleh pemutusnya |
| Kalimat "ada perpindahan yang tidak tercatat" tanpa bukti | hanya bila status akhir sebelumnya diketahui dan tidak menyambung |
| Isi aneh atau huruf rusak di antrean disk | dilewati; baris yang tidak akan pernah bisa disimpan dibuang dan terhitung, tidak menahan yang lain |

- Pekerjaan terhenti yang diteruskan (G7-T) dicatat atas nama yang memulainya, bukan yang menekan Lanjutkan (`doc_events.atas_nama`).
- Uji: 101 uji unit ini lulus (27 baru; 20 di antaranya merah di kode lama). Uji terkait yang ada: 461 lulus (PO, penerimaan, retur, kwitansi,
  kirim, makloon, sample, antar-PT, tahan mati G7-T). MongoDB asli, jaring dan perpindahan beradu: 0 catatan palsu dari 480.
  Sesudah gabung terakhir (G8-B, G6-A) diulang 114 uji pencatat, tugas otomatis, dan sisa beli: lulus.
- Penjaga: `verify_pintu_status` hijau, 0 tulisan di luar pintu (dulu 40); penjaga lain yang merah sama isinya dengan cabang utama.
- Dua harapan uji putaran 1 diubah karena permintaan ini: jaring tanpa bukti kini tanpa nama dan tanpa status asal; kejadian pertama
  dokumen lama tidak lagi ditandai berlubang.

## Putaran 2: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| Opname RFID gagal diselesaikan (500, lalu 409) | mulai → selesai 200 → kirim ulang ditolak "sudah selesai"; dua sesi yang benar-benar terkunci diteruskan, satu hasil per sesi. Alat genggam: uji otomatis |
| Satu orang membaca, giliran rekannya ikut tertutup | ditutup per orang; pekerjaan yang beres tetap ditutup untuk semua |
| Dokumen lama ditulis "Dibuat · status sekarang" | tanggal dibuat, lalu "Sekarang X. Perjalanannya sampai ke status itu tidak tercatat." |
| Kejadian hilang tidak terlihat | lubang bertanda di linimasa, antrean bertahan, yang dibuang terhitung di Kesehatan (batas 5.000) |
| Jaring mencatat perpindahan yang tidak pernah terjadi | MongoDB asli, jaring dan perpindahan beradu: 13 palsu dari 80 → 0 dari 800, juga saat pencatat sengaja digagalkan |
| Kecil | `susulkan()` bersamaan aman; kabar terbaca tidak memakan batas 300; label retur jual, uji ulang kain, dan retur beli dibetulkan |

- Putaran 1 dan 2: 74 uji unit, 837 uji terkait, 81 uji layar lulus; layar diperiksa di komputer dan HP.
- Belum: teks baru di Riwayat status dan Kesehatan hanya diuji lewat uji layar otomatis, belum dilihat di peramban (antrean bangun penuh).

## Dampak ke fitur lain
- Tiap perpindahan status bertambah satu tulisan ke `doc_events` (di server uji yang padat: median 11,5 ms → 24,0 ms).
- `job_turn_scan` kini juga menutup giliran yang sudah beres dan menyusulkan kejadian tertunda.

## Keputusan yang diambil
1. Finance: pesanan yang pelanggannya tidak meminta faktur hanya perlu dibaca, tidak menggantung sebagai pekerjaan.
2. Pemegang dokumen baru (pesanan khusus, sample, SPK makloon) = pembuatnya bila belum ditunjuk. Tugas gudang dipegang gudangnya.
3. Retur beli "Disetujui" baru dianggap selesai sesudah pemasok menerima atau barangnya kembali. Hitungan yang dibuang dilaporkan 30 hari.
