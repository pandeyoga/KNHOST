# P2-C — Uang dan pajak retur penjualan (temuan R3a)

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P2-C` di atas `533324c9`, ujung bersama digabung sekali.
## Yang berubah untuk pengguna
- **1. Saldo pelanggan tidak bisa minus.** Retur yang uangnya diproses beberapa tahap menghitung semua saldo dari retur itu; bila sebagian sudah
  dipakai, pembalikannya ditolak dengan jumlahnya. Sama untuk alur lama dan per roll.
- **2. Barang yang ada di dua baris pesanan** dinilai menurut baris tempat rollnya dikirim: nota kredit, perkiraan nilai, kompensasi, pesanan
  pengganti, antrean Finance. Roll lama tanpa tanda baris memakai rata-rata baris yang terkirim.
- **3. Harga khusus** masuk ke baris yang memintanya; permintaan lama tanpa tanda baris dicocokkan dari harga daftar dan jumlahnya.
- **4. Dokumen pajak retur** ikut batal bersama nota returnya. Yang sudah terbit ditandai "Perlu dibatalkan" dan pemegang izin batal faktur dikabari.
  Draf dari nota atau surat jalan yang batal ditolak saat diterbitkan (semua jenis dokumen pajak lewat satu pintu). Draf lama dirapikan tugas harian.
- **5. Ongkir pelanggan** yang terbuka lagi sesudah uang dibalik mengikuti biaya kiriman sekarang, bukan biaya lama.
- **6. Roll hilang yang ketemu:** tombol "Batalkan hilang" mengembalikan nilainya ke dalam perjalanan, lalu roll diterima, diperiksa, dan diberi
  nasib seperti biasa, juga bila roll lain di retur itu sudah selesai. Izinnya izin posting retur yang sudah ada.
- **Ringan 7–9:** diskon ditolak bila melebihi nilai barang yang diretur atau tertulis dua kali; pembalikan saat roll ditahan menyebut "Lepas
  tahanannya dulu"; nasib barang yang nilainya tertunda karena bulan terkunci diarahkan ke Posting Gagal.
## Bulan yang sudah ditutup (percobaan)
Benar: uang retur bulan tertutup yang dibalik mengubah daftar kas bulan lama (2.220.000), buku besarnya tidak, karena pembaliknya bertanggal
hari ini. Pembatalan kwitansi berlaku persis sama (diuji), begitu juga pintu batal kas lain (dibaca), dan saldo kini di keduanya tetap sama.
Jadi retur sudah memakai aturan pintu lain; tidak diubah, dijaga `test_10`. Mau dibedakan → keputusan pemilik untuk semua pintu sekaligus.
## Uji
- Baru: 36 uji lulus; 33 merah di kode lama (yang untuk butir 6 karena pintunya memang belum ada), 3 menjaga perilaku. Jest 2 berkas layar yang diubah. `verify_baris_pesanan` diperluas (retur, harga khusus): 6 merah di kode lama.
- MongoDB asli: mati sekali di tiap tulisan "batalkan hilang" (9) dan pembalikan retur berpajak dan berongkir (24): utuh. Dua orang, 6 kali per
  pasang: pembalikan lawan terbitkan draf, batalkan hilang dua kali, batalkan hilang lawan pembalikan: utuh.
- Skrip R3a diulang (19 skrip): butir 1–6 betul. `a9`, utuh (alur lama) dan per roll: retur yang kasnya cocok bank ditolak, mutasi dan kas tetap.
- Tetangga sesudah digabung (8 berkas): 153 lulus, 1 merah: `test_GB_G6-B_susulan::test_S4_status_bayar_…`. Uji itu sudah merah di `533324c9`
  dan sudah disesuaikan di ujung bersama yang lebih baru. Penjaga statis yang tersentuh hijau.
- Pemeriksa data di DB uji: INV-TAX-OUT-02 dan INV-RQC-01/02 lulus; pemeriksa lain merah, DB-nya penuh data suntikan, tidak dibandingkan dengan awal.
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban, mati di tengah untuk putusan harga khusus (jumlah tulisannya tidak berubah).
## Keputusan pemilik dan ditampung
- Batas diskon = nilai barang yang diretur sebelum PPN (bawaan aman, bisa diubah).
- Retur ditolak sesudah kiriman berongkir pelanggan berangkat: ongkirnya tetap `terbuka`, tanpa antrean. Ditagih atau dihapus belum ada aturannya.
- `routers/sales_orders.py:539–543`: memilih roll sendiri untuk dua baris barang yang sama selalu ditolak (bukan bagian unit ini).
- Bukti foto diskon (`evidence_ids`) belum dicek keberadaannya. Di DB uji ada satu nota batal satu barang yang belum tertaut balik di pesanannya
  (INV-REF-02), dari percobaan mati di tengah putaran lalu; sebabnya belum dicari.
## Untuk integrator
- INV-BARIS-01: berlaku juga untuk retur dan harga khusus. INV-TAX-OUT-02: juga "nota batal tidak punya dokumen pajak hidup".
- Peta kode: `POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/found`, niat `sales_return_qc2_found`.
