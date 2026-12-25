# G2-C — Satu sumber angka, keputusan sekali jadi, ganti sandi sendiri, pemeriksa data yang jujur

Status: putaran 1 dan 2 **tergabung**; putaran 3 **selesai**, menunggu tinjauan. Cabang `kerja/G2-C`.

## Putaran 3: satu permintaan, satu putusan, tombol mana pun yang ditekan
1. **Izin kredit** diputus sekali. Meja Kredit meneruskan ke pesanannya, jadi izin dan pesanan selalu sama. Aturan jenjang dan dua orang
   berlaku sama di kedua tempat. Disetujui: tahanan kredit lepas, izinnya terpakai, pesanan bisa dilepas ke gudang. Ditolak: tetap tertahan.
2. **Bayar sample**: Setujui Bayar, Pusat Persetujuan, dan Setujui pesanan menghasilkan status yang sama. Yang ditolak tidak bisa disetujui
   diam-diam; ada tombol baru **Ajukan Lagi Pembayaran**. Pesanan lama yang buntu di "Teruskan ke gudang" langsung bisa diteruskan.
3. **Pinjaman antar-PT**: cairkan, angsur, dan batal bergiliran per pinjaman; daftar angsuran = kas = jurnal di kedua PT. Angsuran ditolak bila
   sisanya sudah berubah dari yang dilihat. Proses yang mati di tengah diteruskan dengan kas yang sama, oleh penyapu atau tombol yang sama.
4. **Klaim makloon potong bon**: tagihan dipotong dan dijurnal sekali walau diulang sesudah galat; nilai klaim yang dilihat ikut diperiksa.
5. **Status hanya berpindah dari status yang disebut penulisnya**, ditegakkan di `services/pintu_status.py` saat tulisannya terjadi: galat saat
   uji, peringatan di log (sekali per tempat) saat produksi, tanpa menghentikan pekerjaan. Yang memang tidak bisa menulis alasannya
   (`tanpa_syarat="…"`; 4 tempat). 24 penulis diperbaiki. Penjaga kode tetap untuk tulisan yang tidak lewat pintu.
6. **Harga pelanggan** yang baru disetujui tidak dinonaktifkan oleh orang yang masih melihatnya "menunggu", dan sebaliknya.
7. **Kecil**: yang kalah selalu diberi tahu "sudah … oleh …" (409): cuti, lembur, buka periode, kontrabon, masukan pelanggan (hitungannya
   turun sekali), absensi, anggaran, pemilik desain. Satu desain punya satu klaim yang menunggu.
8. **Ganti sandi**: lebih dari 72 bita (72 huruf biasa) ditolak dengan kalimat yang jelas (422); jumlah perangkat yang keluar tercatat di riwayat.

**Bukti.** MongoDB asli, dua orang bersamaan 20 kali tiap pasang: 214 dari 416 salah menjadi **0 dari 416**. Proses dihentikan di 68 titik (cairkan
23, angsur 24, batal 11, potong bon 10) lalu diteruskan: selalu tercatat tepat sekali. Izin kredit di hilir: disetujui → lepas ke gudang 200;
ditolak → 409. Uji backend dengan pintu ketat: 2.650 lulus di 165 berkas (sebelum penggabungan terakhir); 36 dari 45 uji baru merah di kode lama.
Pintu ketat menangkap dua tulisan yang lolos dari pembacaan kode: ganti mitra langkah makloon, dan nota debit lama yang batal bisa ditagihkan lagi
(skrip migrasi). Penjaga status, keputusan sekali, dan klaim hijau di pohon akhir. Layar Meja Kredit, Meja Sample, rincian sample, dan pinjaman
antar-PT dilihat di 1366 dan 390 px: yang kalah membaca siapa yang memutus.

## Putaran 2: putusan yang tersimpan di dalam dokumen
* Semua putusan atas satu pesanan memegang kunci yang sama (`kunci_pesanan`, lalu `claim_terbaca`); "Setujui pesanan" tidak lagi menimpa
  penolakan. Di MongoDB asli: 35 dari 80 pasang salah menjadi 0 dari 240; 11 pintu putaran 1: 69 dari 88 menjadi 0 dari 132.

## Yang berubah bagi pengguna sejak putaran 1
1. **Setujui, tolak, batal, kirim yang ditekan dua orang bersamaan hanya berhasil sekali** (SKM-15), lewat `pintu_status.tulis/ambil(hanya_dari=…)`.
2. **Pajak** (SSOT-13): PPh manual = jumlah yang tercatat; masa yang sudah dilaporkan memakai rekap yang dibekukan, selisihnya disebut.
   SSOT-12 dan SSOT-19 menunggu keputusan pajak pemilik: angkanya **tidak diubah**, layar menulis dari mana angkanya.
3. **Ganti kata sandi sendiri** (D9) di komputer dan HP; panjang paling sedikit = pengaturan `keamanan.panjang_sandi_min` (8).
4. **Barang kembali dari pemasok** memakai pintu grade (SSOT-15); **pesanan batal** ikut menutup SPK QC dan sesi cek muatnya (SKM-16).
5. **Satu sumber** untuk konsolidasi, karyawan digaji, grade di HP gudang, faktor yard dan pilihan (SSOT-16/17/18/20). **Kotak cari** menerima
   tanda baca (SEK-12); **status data master** hanya nilai yang dikenal (SEK-11); **pemeriksa data** tanpa tuduhan usang (SKM-17/18).

## Keputusan saya
* Sandi: paling pendek yang boleh diatur 8, paling panjang 72, tidak boleh diawali/diakhiri spasi.
* Persetujuan kedua atas pesanan yang sudah disetujui tetap dijawab berhasil (T-11); putusan atas satu permintaan yang sama 409.
* Uji lama diubah: PK40-U14 (rekap masa terlapor tetap), sandi 80 huruf 400 menjadi 422, pagu anggaran kini mengirim nilai yang dilihat; uji
  catatan kejadian (G2-B) menulis alasan karena statusnya sengaja dipindah langsung.

## Belum diuji (masuk uji besar)
* 81 berkas uji terkait belum dijalankan dengan pintu ketat. Bila merah, galatnya menyebut berkas, baris, dan cara membetulkannya.
* Tulisan status `pr_nilai_makloon`, `purchase_return_doc_state`, `kirim_ulang` (hanya dibaca). Balapan dan layar sesudah gabungan terakhir.

## Ditampung
* SKM-19 (daftar saja, tanpa indeks unik; rinciannya di `6bc215fb`). Status PO dari jumlah diterima memakai alasan tertulis; pengerasannya G7-T3.
* Merah sejak putaran 1, bukan dari sini: pemeriksa data 13 di salinan data uji audit; penjaga `approval_queues`, `line_scope`, `ui_standard`,
  `ref_unlink`, `numeric_bounds`, `no_secrets`.

## Untuk integrator
* `memory/INVARIANTS.md` INV-PUTUS-01: tambahkan "ditegakkan `pintu_status` saat berjalan; uji memasang `KN_PINTU_KETAT=1`".
* Cabang yang belum tergabung dan menulis status lewat pintu tanpa syarat akan **merah di uji** sesudah ini: sebut `hanya_dari`, atau alasannya.
* Penulis `pending_approvals` wajib memegang pesanannya: `_persist_pending(id, daftar, kunci, ikut)`. Endpoint baru:
  `POST /sample-orders/{id}/resubmit-payment` (izin `sample_order.approve_payment`).
