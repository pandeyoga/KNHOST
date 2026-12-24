# G2-B — Satu catatan kejadian dokumen dan satu kosakata status
Status: putaran 4 selesai (temuan peninjau dibetulkan), menunggu tinjauan ulang. Kotak kerjanya sendiri ada di G8-B.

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

## Putaran 4: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| Kirim bahan dan terima SPK makloon "tidak tercatat siapa" | lima tulisan akhirnya lewat pintu, urutan langkah tetap. Di server (KSC/MKO-00009): Draf → Diproses · Budi Santoso, Diproses → Selesai · Hendra Kepala Gudang |
| Penjaga tidak mengenali tulisan lewat pembantu | fungsi pembantu ikut dibaca: yang merakit isi, menyalin dokumen, merakit daftar operasi, dan menulis ke koleksi kiriman pemanggil. Di kode lama ia menemukan tepat lima tempat itu dan tidak ada tempat lain; kini 0. Uji diri dua arah (15 kasus baru) |
| Tindakan sistem memakai nama orang | pelakunya Sistem, pemicunya di keterangan: "Masa reservasi terlewati (dipicu oleh Budi Santoso)". Berlaku untuk semua tugas terjadwal yang ditekan "Jalankan sekarang", pesanan khusus yang siap/terkonfirmasi sendiri, pending yang terisi barang datang, pesanan yang dilepas otomatis, dan permintaan beli yang lolos tanpa persetujuan |
| Kwitansi dan surat jalan: "perjalanannya tidak tercatat" | dokumen baru mencatat "Dibuat · Terposting/Dikirim"; dokumen lama menampilkan pembuat dan tanggalnya tanpa kalimat itu (juga faktur pajak masukan) |
| Persetujuan PO tingkat 1 tidak muncul; tugas terima atas nama pembuat PO | "Disetujui satu tingkat · Tingkat 1 (Manajer). Berikutnya Direksi" (juga pesanan khusus); tugas terima dibuat atas nama penyetujunya. Tugas terima lama tidak diubah |

- Uji: 17 uji baru, 16 merah di kode lama. 118 uji unit ini lulus; uji terkait yang ada lulus (makloon dan tahan mati G7-T 94; tahan gudang,
  sisa beli, amandemen PO, tugas terima, lot 201; penjadwal 22; pesanan khusus, retur, kwitansi, tugas otomatis, koreksi pesanan sesudah gabung).
- Ketemu saat menguji: jadwal yang disetel ulang lewat layar membuat tugas berikutnya tercatat atas nama penyetelnya. Dibetulkan.
- Penjaga: `verify_pintu_status` hijau (0 di luar pintu, uji diri hijau); penjaga lain yang merah sama isinya dengan cabang utama.

## Putaran 3: temuan peninjau
| Temuan | Sesudah dibetulkan |
|---|---|
| PO diterima gudang tanpa tercatat; "Selesai" atas nama orang yang hanya menandai tahap | 40 tulisan status yang tersisa lewat pintunya dengan pelaku sebenarnya |
| Jaring menebak pelaku | nama hanya bila riwayat dokumen atau auditnya menyebut perpindahan itu; selain itu "tidak tercatat siapa", dan tandanya menetap |
| PO lama tanpa riwayat, disetujui hari ini | perpindahannya tercatat dengan nama penyetujunya; "Dibuat" tetap atas nama pembuatnya |
| Kalimat "ada perpindahan yang tidak tercatat" tanpa bukti | hanya bila status akhir sebelumnya diketahui dan tidak menyambung |
| Isi aneh atau huruf rusak di antrean disk | dilewati; yang tidak akan pernah bisa disimpan dibuang dan terhitung |

- Pekerjaan terhenti yang diteruskan (G7-T) dicatat atas nama yang memulainya, bukan yang menekan Lanjutkan (`doc_events.atas_nama`).

## Putaran 2: temuan peninjau
Opname RFID bisa diselesaikan lagi · giliran ditutup per orang · dokumen lama tidak ditulis "Dibuat · status sekarang" · kejadian yang hilang
bertanda di linimasa dan terhitung di Kesehatan · jaring tidak lagi mencatat perpindahan yang tidak pernah terjadi (MongoDB asli: 0 dari 800).
Belum: teks baru di Riwayat status dan Kesehatan hanya diuji lewat uji layar otomatis, belum dilihat di peramban.

## Dampak ke fitur lain
- Tiap perpindahan status bertambah satu tulisan ke `doc_events` (di server uji yang padat: median 11,5 ms → 24,0 ms).
- `job_turn_scan` kini juga menutup giliran yang sudah beres dan menyusulkan kejadian tertunda.

## Keputusan yang diambil
1. Finance: pesanan yang pelanggannya tidak meminta faktur hanya perlu dibaca, tidak menggantung sebagai pekerjaan.
2. Pemegang dokumen baru (pesanan khusus, sample, SPK makloon) = pembuatnya bila belum ditunjuk. Tugas gudang dipegang gudangnya.
3. Retur beli "Disetujui" baru dianggap selesai sesudah pemasok menerima atau barangnya kembali. Hitungan yang dibuang dilaporkan 30 hari.
