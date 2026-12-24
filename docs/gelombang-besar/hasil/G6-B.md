# G6-B — Koreksi pesanan satu pintu

Status: `implemented_pending_review` (jalur uang). Cabang `kerja/G6-B`, dasar `07dcba58`; cabang kerja utama digabung sampai
`38dcc31b`. Putaran kedua menutup 13 temuan tinjauan, celah harga Rp0, dan tahan mati di tengah.

## Yang berubah untuk pengguna
* **Satu tombol "Ubah pesanan"** di rincian pesanan, komputer dan HP: ganti barang atau warna, tambah, hapus, jumlah, harga,
  diskon, alamat, tanggal, cara kirim, termin, dan cara bayar dalam satu permintaan. Dampaknya (nilai, stok, tagihan, nota,
  penyetuju) terlihat sebelum dikirim. Bukti diunggah, bukan alamat internet.
* **Mengubah nilai = menunggu persetujuan**, dari layar mana pun. Tidak mengubah nilai = langsung berlaku. **Ganti barang**
  dinilai terhadap harga barang barunya; di bawah batas harga selalu menunggu, juga bila sakelar wajib setuju dimatikan.
* **Dinilai ulang saat disetujui**: bila selagi menunggu barangnya terkirim, fakturnya terbit, atau uangnya masuk, hasilnya sama
  dengan bila permintaan diajukan pada keadaan itu (nota otomatis, status bayar, penyetuju).
* **Satu pesanan dikerjakan satu orang pada satu waktu**: koreksi, faktur, uang masuk, kirim, pindai, batal, dan tutup sisa
  saling menunggu; yang kalah diberi tahu pekerjaan apa yang sedang berjalan.
* **Barang tidak bisa berakhir Rp0** lewat harga atau diskon. Total Rp0 karena sisa barang memang Rp0: ditandai ke penyetuju.
* **Rencana cicilan yang disusun orang**: koreksi nilai ditolak dengan jalan keluarnya (batalkan rencana dulu, lalu susun lagi).
* **Permintaan yang tidak mungkin lagi** (pesanan batal, barang sudah disiapkan) ditutup sendiri dengan alasannya. Koreksi
  disetujui bersamaan dengan pesanan dibatalkan: selalu satu pemenang, dan batal yang kemudian memakai nilai barunya.
* **Server mati di tengah koreksi**: diteruskan sendiri dalam 10 menit, atau lewat Pengaturan › Kunci Saga. Selama itu pindai dan
  kirim pesanan tersebut ditolak sementara.

## Bukti uji
* Ujinya gagal dulu: 36 uji butir tinjauan dan 4 uji "batal lawan setuju" merah di kode sebelumnya, hijau sesudahnya.
* Uji backend terarah: 407 lulus di pohon akhir; bersama jalan di dua gabungan sebelumnya 861 uji berbeda, 0 gagal pada jalan
  terakhirnya. Uji layar unit: 11 lulus.
* Balapan di MongoDB asli, 0 rusak: koreksi lawan pindai, uang masuk, faktur, dan kirim (16 putaran + 6 ulang masing-masing),
  lawan batal (43 putaran, harga dan jumlah, separuhnya sudah ber-uang muka).
* Server dimatikan paksa di 145 titik tulis (naik, tukar, disiapkan, terkirim, langsung berlaku, batal barang): 0 rusak.
* Penutup 19 pesanan (termasuk yang sebagian terkirim dan yang fakturnya terbit selagi menunggu): pendapatan terjurnal = nilai
  bersih pesanan, piutang buku = sisa jadwal, dasar komisi sama kecuali aturan G5-A (nota debit tidak masuk; nota kredit utuh).
* Penjaga: sama dengan cabang utama, `ref_unlink` berkurang satu, status di luar pintu 0. Tidak ada temuan baru.

## Dampak ke fitur lain
* Rute lama `/override` dan `POST /amendments` tetap ada dan melewati pintu yang sama.
* Nota otomatis hanya dokumen selisih: tidak menambah tagihan, bayaran, atau jurnal, dan tidak dijumlah di laporan laba.
* Nota pada pesanan sebagian terkirim: bagian yang menunggu kiriman berikutnya tidak lagi dikurangkan dua kali di jadwal.
* Uang masuk pada pesanan yang sedang dikerjakan orang menunggu sampai 8 detik, lalu meminta dicoba lagi.
* Berkas bersama yang tersentuh: `uom_service`, `payment_plan_service`, `billing_schedule_service`, `backorder_service`,
  `alokasi_pesanan`, `inventory_service`, `so_cancel*`, `so_close_remaining*`, `shipment_service`, `tax_invoice_service`,
  `ar_*`, `credit_note_service`, `outbound_*`, `wms`, `niat`, `atomic_claim`, `saga_locks`, `nominal_registry`.

## Keputusan yang diambil
* Pengaturan "Perubahan nilai pesanan wajib disetujui" (bawaan menyala, keputusan 6). Dimatikan = batas rupiah dan persen lama.
* Cicilan manual **ditolak**, bukan disesuaikan sebanding: jumlah dan tanggalnya sudah disepakati toko, dan kode bayarnya bisa
  sudah dikirim. Nota kredit sesudah terkirim tetap boleh dan mengurangi cicilan yang belum dibayar.
* Harga saja di bawah batas jenjang kedua cukup izin menyetujui harga; sejak batas itu jenjangnya sama dengan ubah jumlah,
  dihitung dari nilai mutlak. Harga bersama perubahan lain: pemutusnya butuh kedua izin.
* Tahan mati memakai cara "urungkan lalu putuskan lagi" sebelum pesanannya tersimpan, karena keadaannya bisa berubah selama
  terhenti; sesudah tersimpan hanya turunannya. Ganti Roll yang putus: roll semula dipegang lagi, orangnya mengulang.
* Usulan lama yang mengubah jumlah pada pesanan bernota lama atau barangnya sudah disiapkan ditutup dengan alasan.
* Uji lama disesuaikan hanya karena aturannya berubah: aturan "langsung berlaku" (`pembantu_ubah.py`), dan kunci yang ikut
  dituakan di `test_LB4` (uang masuk kini memegang kunci pesanan).

## Belum
* Faktur Pajak yang sudah dibuat tidak diganti otomatis; Finance hanya diberi tahu.
* Tutup sisa dan lepas sebagian roll belum bisa diteruskan sendiri bila mati di tengah (masih lewat Kunci Saga).
* Batal item pesanan khusus: sisi pesanan penjualannya diteruskan sendiri; menandai item pesanan khususnya perlu menekan Batal
  sekali lagi.
* Uji hidup lama yang memakai `/override` belum disesuaikan (lihat laporan pertama).
