# Lembar Pelatih — Latihan Sales (akun Ayu Marketing, PT Sukacita)

Login peserta: **Ayu Marketing** (`sales@kainnusantara.id`). Semua toko diawali **"Latihan Sales · "** dan dipegang Ayu.
Nomor dokumen di bawah **sama dengan di produksi** (skrip dijalankan 17 Des 2026 ±10.30 WIB, sesudah semua transaksi
penjualan lama dibersihkan): pesanan `KSC/SO-00027`…`00033`, pesanan sample `KSC/SOS-00004`, kwitansi `KSC/AR-00012`.
Skenario k/l (pesanan khusus, ditambahkan 17 Des ±11.10 WIB): k = `SORD-261217-0001`, l = `SORD-261217-0002` + sample
R&D `KSC/SMP-00012`.

| # | Toko (PIC) | Dokumen | Keadaan sekarang | Yang dikerjakan Ayu (menu) | Yang terlihat sesudahnya |
|---|---|---|---|---|---|
| a | Toko Kain Melati Bandung (Bu Rina) | — | Toko baru, **belum terverifikasi** | CRM & Pelanggan › buka toko › Verifikasi toko: ambil foto depan toko + lokasi › Kirim | Verifikasi "Menunggu". Manajer/Admin Sales memutus lalu statusnya "Terverifikasi" |
| b | Toko Tekstil Cahaya Cimahi (Pak Darman) | — | Terverifikasi, ada alamat, termin NET30 | POS/Kasir › pilih toko ini › tambah kain › Checkout (NET30) | Pesanan baru `KSC/SO-…` berstatus Reserved, rollnya sudah dipegang |
| c | Butik Anggrek Garut (Bu Wulan) | SO `KSC/SO-00027` (1 roll) | **Reserved, "Siap disahkan"**: belum diajukan | Pesanan (SO) › buka SO › periksa isi › **Ajukan persetujuan** | "Menunggu persetujuan". Admin Sales memeriksa, Manajer menyetujui |
| d | Konveksi Sinar Jaya Tasikmalaya (Pak Hendra) | SO `KSC/SO-00028` (2 roll, harga minta Rp 17.000 dari Rp 20.000 = diskon 15%) | **Menunggu persetujuan harga khusus** | Meja Saya › Pesanan saya menunggu › pantau. Pemutus: Manajer › Inbox Persetujuan › Setujui/Tolak | Disetujui: status "Disetujui", lalu lanjut ke gudang. Ditolak: Ayu mengajukan ulang harga |
| e | Toko Kain Sumber Rezeki Cirebon (Bu Lilis) | SO `KSC/SO-00029` (2 roll) | **Sudah dipick, "Siap kirim"** | Pesanan (SO) › buka SO › lihat roll & status › kabari pelanggan jadwal kirim | Setelah gudang mengirim: "Dikirim" dan surat jalan terbit |
| f | Grosir Kain Mutiara Sukabumi (Pak Asep) | SO `KSC/SO-00030` | **Terkirim sebagian**: 1 roll sudah jalan, sisa 150 yd BANGKOK TWILL 03 **menunggu stok** | Pesanan (SO) › buka SO › lihat bagian backorder › jelaskan ke pelanggan (tunggu stok, atau ajukan tutup sisa pesanan) | Sisa terkirim saat stok masuk, atau sisa ditutup dan nilai pesanan menyesuaikan |
| g | Rumah Jahit Kenanga Bogor (Bu Sari) | Sample `KSC/SOS-00004` (2 yd, gratis) | **Sudah diteruskan Admin Sample ke gudang** (menunggu potong) | Meja Saya › Pesanan sample saya › pantau | Gudang memotong & mengirim, lalu sample berstatus Dikirim |
| h | Toko Kain Berkah Purwakarta (Pak Ujang) | SO `KSC/SO-00031` (NET7, surat jalan 10 Des) | Terkirim, tagihan **jatuh tempo HARI INI** | Penagihan & Penerimaan › baris SO ini › catat tindak lanjut / **janji bayar** | Baris menampilkan janji bayar. Setelah Finance mencatat pembayaran, baris hilang dari daftar |
| i | Konveksi Bintang Karawang (Bu Neneng) | SO `KSC/SO-00032` (NET7, surat jalan 1 Des, jatuh tempo 8 Des) | Terkirim, tagihan **LEWAT TEMPO 9 hari** | Penagihan & Penerimaan › baris SO ini › catat janji bayar / tindak lanjut | Janji bayar tercatat. Pesanan baru untuk toko ini mendapat peringatan kredit (telat) |
| j | Toko Kain Lestari Subang (Pak Yayan) | SO `KSC/SO-00033` + kwitansi `KSC/AR-00012` | **Terkirim & LUNAS** | Kartu/HP sales › Target & Komisi, periode Desember 2026 | Omzet & penagihan Ayu bertambah. Komisi Rp 300.000 (Lurik 150 yd × Rp 2.000) di salinan uji |
| k | Konveksi Seragam Mandiri Bekasi (Pak Rahmat) | Pesanan khusus `SORD-YYMMDD-nnnn` (motif logo pelanggan, printing, 300 m, target Rp 28.000/m) | **Diajukan Ayu, menunggu persetujuan Manajer** | Penjualan › Pesanan Khusus › buka OD › pantau. Pemutus: Manajer menyetujui di Pesanan Khusus/Inbox Persetujuan | Disetujui: OD diteruskan ke Desainer (permintaan desain lahir), lalu Ayu memantau desain |
| l | Butik Batik Sekar Majalengka (Bu Euis) | Pesanan khusus `SORD-YYMMDD-nnnn` + sample R&D `KSC/SMP-000nn` (warna baru/labdip, 400 yd, target Rp 23.000/yd) | **Disetujui, diteruskan ke R&D**: sample labdip masih draf | Penjualan › Pesanan Khusus › buka OD › lihat sample R&D. Setelah R&D memilih sample pemenang: catat **Keputusan pelanggan** (ACC/revisi/tolak) | ACC: harga final dikunci, lalu OD jadi pesanan (SO)/pengadaan. Revisi: sample R&D baru otomatis |

Catatan untuk pelatih:
* Skenario **h** hanya "jatuh tempo hari ini" pada hari skrip dijalankan. Besoknya baris ini berubah menjadi telat 1 hari.
* Skenario **a**: pengaturan *Wajib verifikasi sebelum pesan* (`pelanggan.verifikasi_sebelum_order`) sedang **mati**. Toko
  latihan bisa dipesan walau belum terverifikasi. Pengaturan ini hanya mengunci toko yang didaftarkan saat pengaturan
  sudah menyala, jadi menyalakannya sesudah skrip dijalankan tidak mengunci toko a.
* Ayu (peran sales) tidak bisa membuka laporan Umur Piutang (khusus Keuangan). Tagihannya dilihat di **Penagihan & Penerimaan**.
