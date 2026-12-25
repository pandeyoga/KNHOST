# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: putaran 5 selesai (temuan peninjau dibetulkan), menunggu tinjauan ulang. Kotak kerjanya sendiri ada di G8-B.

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

## Putaran 5: temuan peninjau di peramban
| Temuan | Sesudah dibetulkan |
|---|---|
| Baris palsu "tidak tercatat siapa" sesudah "Pasokan berkurang" atau "Tenggat diubah" | kejadian yang tidak memindahkan status tidak pernah lagi dibandingkan dengan status dokumen, di jalur mana pun. Baris palsu yang sudah tersimpan tidak ditampilkan; datanya dibiarkan |
| Perpanjangan batas tahan tertulis dua kali, "Dibuat" di atas kejadian sesudahnya | satu baris dengan nama pemanjangnya; "Dibuat" selalu paling awal |
| Tanggal kirim PO diubah "tidak tercatat siapa" | "Tenggat diubah · Budi Santoso · 1 Mar 2027 menjadi 5 Mei 2027. PO diubah: …". Baris lama mengambil nama dan alasannya dari catatan perubahan PO |
| Kejadian kiriman (G4-A) belum ada di Riwayat pesanan | rencana diubah, ditetapkan, masuk/diubah/keluar/batal perjalanan, surat jalan terbit/batal, berangkat, gagal kirim, diterima sebagian, ongkir dicatat/ditagih/dibatalkan. Masing-masing sekali, juga bila langkahnya terhenti lalu diteruskan |

- Nominal ongkir tidak ditulis di Riwayat, karena hanya untuk yang boleh membuka Logistik.
- Belum: surat jalan pengganti dari retur tidak masuk Riwayat pesanan asalnya. Tingkat persetujuan pesanan penjualan dikerjakan G2-D.
- Uji: 15 uji baru, 15 merah di kode lama. 133 uji unit ini lulus, juga uji terkait: kiriman G4-A 44; batas tahan, tahan gudang, dan amandemen PO 78;
  tahan mati, permintaan, janji, dan tugas otomatis 157; tahan bayar, surat jalan, dan gudang 139. `verify_pintu_status` hijau.
- Dilihat di peramban 1366 px dan HP (Jejak Dokumen pesanan dan PO): tidak ada geser samping, tombol HP 44 px.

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
