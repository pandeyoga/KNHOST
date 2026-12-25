# G6-B — Koreksi pesanan satu pintu

Status: `implemented_pending_review` (jalur uang). Cabang `kerja/G6-B`, cabang kerja utama digabung sampai `b12abaa3`.
Putaran kedua menutup 13 temuan tinjauan; putaran ketiga menutup tiga perbaikan susulan yang merugikan uang dan dua butir gudang.

## Yang berubah untuk pengguna
* **Satu tombol "Ubah pesanan"** di rincian pesanan, komputer dan HP: barang, warna, jumlah, harga, diskon, alamat, tanggal, cara
  kirim, termin, dan cara bayar dalam satu permintaan. Dampaknya (nilai, stok, tagihan, nota, penyetuju) terlihat dulu.
* **Mengubah nilai = menunggu persetujuan**, dari layar mana pun, dan dinilai ulang saat disetujui. Tidak mengubah nilai =
  langsung berlaku. Barang tidak bisa berakhir Rp0 lewat harga atau diskon.
* **Satu pesanan dikerjakan satu orang pada satu waktu**: koreksi, faktur, uang masuk, kirim, pindai, batal, tutup sisa, dan
  putusan harga khusus saling menunggu; yang kalah diberi tahu pekerjaan apa yang sedang berjalan.
* **Rencana cicilan yang disusun orang**: koreksi nilai ditolak dengan jalan keluarnya.
* **Server mati di tengah koreksi**: diteruskan sendiri dalam 10 menit, atau lewat Pengaturan › Kunci Saga.

## Putaran 3
* **Harga khusus lama tidak lagi menimpa koreksi.** Koreksi harga atau diskon menutup pengajuan harga khusus barang itu yang masih
  menunggu dan mengabari pengajunya. Pengajuan yang tersisa tidak bisa disetujui bila harga atau diskonnya sudah berubah, atau
  fakturnya sudah terbit; hanya bisa ditolak. Harga khusus yang disetujui menyegarkan status bayar dan mengabari kelebihan bayar.
* **Nota kredit memberi potongan tepat sekali.** Pesanan yang baru sebagian terkirim: nota mengurangi tagihan, dan yang berlebih
  tetap menjadi uang muka pesanan itu untuk kiriman berikutnya. Kredit toko hanya terbit bila semua barang sudah terkirim.
  Kelebihan itu juga menutup kenaikan harga, ongkir, atau uang masuk yang kemudian dibatalkan.
* **Uang masuk hanya menunggu pesanan yang menerima uangnya.** Pesanan lain toko itu yang sedang sibuk tidak lagi menolak kasir.
  Toko dengan 25 pesanan terbuka: pekerjaan basis datanya 528 → 213 perintah (melunasi semuanya sekaligus 2.197 → 1.012); satu
  uang masuk selesai 2–3 detik pada mesin uji yang sedang sangat sibuk, melunasi semuanya 8–14 detik.
* **Barang kurang diputus lewat gudang** pada pesanan berfaktur kini menerbitkan nota kredit dan mengabari Finance.
* **Dua gudang mengirim satu pesanan bersamaan**: yang kedua menunggu gilirannya (paling lama 45 detik), tidak ditolak.

## Bukti uji
* Ujinya gagal dulu: putaran 2 = 40 uji merah; putaran 3 = 34 uji merah di kode sebelumnya, hijau sesudahnya.
* Uji backend terarah: 56 berkas, 879 lulus; 41 uji baru lulus; 16 berkas terkait diulang pada kode akhir, hijau. Layar tidak berubah.
* MongoDB asli: harga khusus lawan koreksi lawan uang masuk 56 putaran, 0 meleset; rangkaian acak uang, kirim, dan nota
  101 rangkaian lewat server (PKP dan non-PKP; 42 di antaranya pada kode akhir), 0 meleset; piutang buku = jadwal = pesanan.
* Uji acak sendiri sempat menemukan kelebihan nota terpakai dua kali saat harga naik lagi atau uang masuk dibatalkan; sudah
  dibetulkan, enam rangkaian khususnya lewat server cocok.
* Balapan koreksi lawan uang masuk, faktur, kirim, dan pindai diulang 48 putaran, 0 rusak. Dimatikan paksa di 115 titik tulis (uang
  masuk, batal uang masuk, koreksi terkirim dan disiapkan): 0 rusak. Putaran 2: 145 titik.
* Penjaga: 69 penjaga, tidak ada pelanggaran yang tidak sudah ada di cabang utama.

## Dampak ke fitur lain
* Rute lama `/override` dan `POST /amendments` tetap ada dan melewati pintu yang sama.
* Nota otomatis karena jumlah atau harga berubah pada pesanan berfaktur hanya dokumen selisih: tidak menambah tagihan atau jurnal.
* Berkas bersama yang tersentuh putaran 3: `gl_service`, `credit_note_service`, `ar_allocation_service`, `ar_receipt_service`,
  `payment_variance_service`, `payment_plan_service`, `posting_registry`, `advance_report_service`, `shipment_service`, `terbit_sj`
  (G4-A, satu baris lama menunggu), `tax_invoice_service`, `so_approvals`, `sales_orders_extra`, `outbound_picking`, `indexes`.

## Keputusan yang diambil
* PK-32 baris "sisanya ke saldo kredit": maksudnya bagian yang tidak bisa mengurangi piutang. Untuk pesanan yang belum terkirim
  semua, bagian itu sudah mengurangi tagihan, jadi kini kembali ke uang muka. Yang sudah terkirim semua tidak berubah.
* Harga khusus yang DITOLAK tidak ikut ditutup koreksi, supaya masih bisa diajukan ulang.
* Batas Admin untuk harga khusus tidak diubah (menunggu keputusan pemilik).
* Pengaturan "Perubahan nilai pesanan wajib disetujui" bawaan menyala (keputusan 6). Harga bersama perubahan lain: pemutusnya
  butuh kedua izin. Cicilan manual ditolak, bukan disebar sebanding.
* Usulan lama yang tidak mungkin lagi ditutup dengan alasan.

## Belum
* Faktur Pajak yang sudah dibuat tidak diganti otomatis; Finance hanya diberi tahu.
* Nota barang kurang dari gudang terbit sesudah pesanannya tersimpan; bila server mati tepat di sela itu, notanya belum menyusul
  sendiri. Tutup sisa dan lepas sebagian roll juga masih lewat Kunci Saga.
* Nota kredit lama yang sudah terlanjur terbit dua kali tidak dibetulkan otomatis (data nyata tidak dimigrasi).
