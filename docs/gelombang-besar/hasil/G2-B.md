# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: putaran 6 selesai (temuan peninjau dibetulkan), menunggu tinjauan ulang. Kotak kerjanya sendiri ada di G8-B.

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

## Putaran 6: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| Verifikasi admin sales tertulis "Dipesan · Rina" | baris status hanya bila statusnya benar berpindah, satu aturan untuk semua jenis dokumen. Entri lain di `status_history` tampil sebagai kejadian dengan namanya sendiri ("Diverifikasi admin sales", "Cara pemenuhan ditetapkan", "Catatan"), dan tidak ditulis dua kali bila juga tercatat di `doc_events` |
| Tanggal kirim PO lama → baru hilang bila statusnya ikut berpindah | satu tulisan mencatat dua-duanya: "Menunggu barang → Menunggu persetujuan" dan "9 Des 2026 menjadi 14 Jan 2027" |
| PO diterima sebagian: tiap perubahan menambah dua baris bolak-balik | PO yang diubah atau disetujui ulang tidak lagi singgah di "Menunggu barang"; status tetap = tidak ada baris. Biaya dan perkiraan pesanan khususnya tetap disamakan |
| Dua layar meminta data yang ditolak server | daftar pemasok (Produk & Harga) dan Pusat Pengaturan (Batas retur umum) hanya diminta pemegang izinnya; saringan pemasok tidak ditawarkan tanpa izin |
| Surat jalan kirim balik dari retur tidak ada di pesanan asal | tampil sebagai "Surat jalan terbit", dengan nomor retur, jumlah roll, dan tujuannya |

- Entri lama yang bukan perpindahan di data uji: 78 verifikasi (78 dari 78 pesanan yang punya riwayat), 1 keputusan pemenuhan, 3 catatan
  "Disetujui tingkat 1" di pesanan khusus; koleksi lain 0. Datanya tidak diubah, hanya cara membacanya.
- Uji: 13 uji baru (11 merah di kode lama; dua lainnya menjaga biaya pesanan khusus dan entri "Jumlah disesuaikan") dan 5 uji layar (2 merah).
  379 uji server terkait lulus: unit ini, amandemen PO, retur, pesanan khusus, kirim, batas tahan, permintaan perubahan. `verify_pintu_status` hijau.
- Dilihat di server dan peramban: 133 pesanan tanpa baris status palsu; PO 1366 px, pesanan 1366 px dan HP; tidak ada permintaan yang ditolak.
- Belum: penerimaan barang berikutnya pada PO terima sebagian masih mencatat "Sedang diterima" lalu "Diterima sebagian". Tingkat persetujuan
  pesanan penjualan dikerjakan G2-D.

## Putaran 5: temuan peninjau di peramban
Baris palsu "tidak tercatat siapa" tidak lahir dan tidak tampil lagi · perpanjangan batas tahan satu baris, "Dibuat" selalu paling awal · tanggal
kirim PO menyebut pengubah dan alasannya · kejadian kiriman (G4-A) masuk Riwayat pesanan sekali, juga bila langkahnya diteruskan · nominal ongkir
tidak ditulis di Riwayat, karena hanya untuk yang boleh membuka Logistik.

## Putaran 4: temuan peninjau
SPK makloon, kwitansi, surat jalan, dan persetujuan PO bertingkat menyebut pelaku sebenarnya · tindakan sistem memakai pelaku "Sistem", pemicunya
di keterangan · penjaga `verify_pintu_status` ikut membaca fungsi pembantu · tugas terima dibuat atas nama penyetuju PO (yang lama tidak diubah).

## Putaran 3: temuan peninjau
40 tulisan status tersisa lewat pintunya dengan pelaku sebenarnya · jaring hanya menulis nama bila riwayat atau auditnya menyebut perpindahan itu,
selain itu "tidak tercatat siapa" · isi rusak di antrean disk dibuang dan terhitung · pekerjaan terhenti yang diteruskan (G7-T) dicatat atas nama
yang memulainya (`doc_events.atas_nama`).

## Putaran 2: temuan peninjau
Opname RFID bisa diselesaikan lagi · giliran ditutup per orang · dokumen lama tidak ditulis "Dibuat · status sekarang" · kejadian yang hilang
bertanda di linimasa dan terhitung di Kesehatan · jaring tidak lagi mencatat perpindahan yang tidak pernah terjadi (MongoDB asli: 0 dari 800).

## Dampak ke fitur lain
- Tiap perpindahan status bertambah satu tulisan ke `doc_events` (di server uji yang padat: median 11,5 ms → 24,0 ms).
- `job_turn_scan` kini juga menutup giliran yang sudah beres dan menyusulkan kejadian tertunda.

## Keputusan yang diambil
1. Finance: pesanan yang pelanggannya tidak meminta faktur hanya perlu dibaca, tidak menggantung sebagai pekerjaan.
2. Pemegang dokumen baru (pesanan khusus, sample, SPK makloon) = pembuatnya bila belum ditunjuk. Tugas gudang dipegang gudangnya.
3. Retur beli "Disetujui" baru dianggap selesai sesudah pemasok menerima atau barangnya kembali. Hitungan yang dibuang dilaporkan 30 hari.
