# GQ-1 — QC yang diminta sales

Dasar `2cfa1388`, commit `6b94c892` (server) dan `d97c8abf` (layar), cabang `claude/nifty-carson-jjx3c8`. Belum masuk `main`.
Status: `implemented_pending_review`. Asalnya: S1 sampai S6 di `PENERIMAAN_OCR_DAN_QC.md`.

## Yang berubah untuk pengguna

1. **Sales** melihat bagian "QC sebelum kirim" di rincian pesanan, komputer dan HP: berapa roll sudah lulus, siapa petugasnya, roll mana yang
   tidak lolos beserta alasannya, dan gantinya. Permintaannya bisa ditambah, diubah, atau dibatalkan (batal wajib beralasan) sampai barang berangkat.
2. **SPK lahir sendiri** begitu barangnya ada di gudang, langsung masuk antrean petugas QC dan berkabar. Tidak ada yang perlu membuatnya.
3. **Petugas QC memutus per roll**, "Lolos" atau "Tidak lolos" dengan alasan minimal 15 huruf, lalu menekan "Kirim hasil". HP dan komputer sama.
4. **Roll yang tidak lolos** ditahan, keluar dari pesanan, dan gantinya dicarikan saat itu juga. Hanya roll gantinya yang diperiksa lagi.
5. **QC contoh yang gagal naik menjadi seluruh roll**, jadi roll cacat tidak bisa lolos dengan mengundi contoh baru.
6. **Gudang** melihat tandanya di daftar tugas, daftar ambil, dan cek muat. Roll boleh diambil sambil menunggu; yang sudah lulus boleh dimuat lebih
   dulu bila semua roll diperiksa.
7. **Kabar** ke sales, gudang, dan Admin Gudang: diminta, ada yang tidak lolos dan diganti, lulus. Meja Gudang punya antrean "Pesanan menunggu hasil QC".

## Cara kerjanya

* Satu pintu: `services/qc_pesanan.py`. Penjaganya INV-QC-PESANAN-01 (`verify_qc_pesanan.py`), 968 cek.
* Penggantian roll memakai jalur yang sudah ada untuk roll yang ditolak MD Quality (`roll_ditolak_pesanan`), bukan jalur baru.
* Keadaan QC pada baris tugas berasal dari satu fungsi (`saringan_gudang.info_kirim`), dipakai daftar di komputer dan HP.

## Bukti

* Dicoba utuh lewat layar pada salinan data contoh. KSC/SO-00160: 4 roll, semua lolos, terkirim. KSC/SO-00161: RL-22644 tidak lolos di HP → ditahan,
  RL-22646 dan RL-22647 menggantikan, SPK lanjutan KSC/INS-00093 lahir sendiri, diputus dari komputer, pesanan lulus 4 dari 4.
* Server: `test_GQ1_qc_pesanan.py` 24 uji, dan uji lain yang menyentuh jalur yang sama lulus. Layar: 128 uji pada 8 berkas terkait lulus.
* Dua kekurangan ketahuan saat dicoba di layar dan sudah dibetulkan: kartu tugas di HP tidak menandai pesanan yang menunggu QC, dan kabar ke
  sales menyebut "tidak lolos QC pesanan" dua kali.

* Gate cepat pada kode akhir: tujuh merah lama yang sama dengan main. Satu merah baru, indeks kunci pengaturan belum diperbarui sesudah kunci QC
  ditambah; sudah dibuat ulang dan pemeriksanya hijau.

* Seluruh kelompok uji server yang menyentuh jalur ini lulus, termasuk uji "server mati di tengah koreksi pesanan" (29 uji, dipecah per uji karena
  masing-masing sampai lima menit).

## Dampak ke fitur lain

* Daftar pesanan sales: alasan pesanan tertahan (menunggu QC, sebagian pending) kini tampil lebih dulu, sebelumnya terpotong di kolom sempit.
* Layar SPK yang sama dipakai SPK kedatangan dan stok; tombol dan kolom baru hanya muncul untuk SPK dari pesanan.

## Keputusan yang diambil (bisa diubah)

| Keputusan | Di mana mengubahnya |
|---|---|
| Petugas QC memutus dan mengirim hasilnya sendiri; Admin Gudang untuk pengecualian | izin peran |
| Barang tidak boleh masuk area muat sebelum lulus | `qc.pesanan_sebelum_muat`, bawaan hidup |
| Contoh gagal → seluruh roll diperiksa | `qc.pesanan_contoh_gagal_semua`, bawaan hidup |
| Roll ditolak langsung diganti lot yang sama; lot lain mengikuti aturan lot pesanannya | aturan lot pesanan |

## Yang belum

* Cek muat dengan alat pindai RFID tidak menyebut QC di layarnya; server tetap menolak keberangkatannya.

## Tinjauan oleh yang bukan pembuatnya, 27 Des

Tiga hal menahan rilis dan sudah dibetulkan, masing-masing dengan uji yang gagal dulu:

1. **Rincian SPK pesanan yang sudah selesai merusak layar** di komputer, juga tepat sesudah hasil dikirim. Sebabnya satu nama (`can`) lupa diimpor; build dan
   uji yang ada tidak menangkapnya. Pemeriksa baru INV-NAMA-01 (`verify_nama_layar.py`) kini memeriksa semua layar. Ia menemukan satu lagi: menutup jendela harga beli
   di kartu pemasok juga merusak layar, dan itu juga dibetulkan.
2. **Pesanan lama yang QC contohnya sudah lulus** tertahan sesudah pemasangan sampai job pertama jalan (dua jam). Sekarang disiapkan saat server menyala.
3. **Roll yang sudah ditandai tidak lolos tetapi hasilnya belum dikirim** ikut berangkat bila sales membatalkan QC. Sekarang roll itu ditahan dan diganti dulu, juga bila
   servernya mati di tengah pembatalan.

Ditinjau lagi sesudah perbaikan itu, oleh yang bukan pembuatnya: tidak ada yang menahan rilis. Tiga celah yang tersisa tetap dibetulkan, dengan uji yang
gagal dulu:

4. **QC diubah dari "seluruh roll" ke "contoh"**: roll susulan yang sudah ditandai tidak lolos, tetapi hasilnya belum dikirim, ikut berangkat. Sekarang roll
   seperti itu menahan barangnya apa pun jenis permintaannya.
5. **Petugas menandai tidak lolos tepat saat sales membatalkan QC**: tandanya hilang. Sekarang tanda itu ikut dikirim. Sisa celahnya hanya sesaat sebelum
   SPK-nya ditutup.
6. **Satu pesanan yang datanya bermasalah** menghentikan penyiapan QC pesanan lain. Sekarang hanya pesanan itu yang terlewat dan dicatat di log.

Ditampung, belum dibetulkan (tidak menghasilkan stok atau uang yang salah):

* Pesanan sample yang potongannya tidak lolos tidak bisa dipotong ulang; pesanannya harus dibatalkan lalu dibuat lagi.
* Pesanan contoh lama dari dua gudang diminta satu contoh lagi untuk gudang keduanya.
* Roll yang dipakai dua pesanan: SPK pesanan kedua baru menyesuaikan saat job berikutnya (tiap dua jam). Kirimnya tetap tertahan sampai sesuai.
* `verify_nama_layar.py` hanya menulis LEWAT bila tidak ada node, jadi di container backend belum benar-benar memeriksa.

* Hasil satu SPK dikirim sekaligus; sebagian roll belum bisa dilepas lebih dulu.
* Mengirim hasil 200 roll dengan 10 yang ditolak memakan sekitar 32 detik.
* Bila server mati saat hasil dikirim, penggantian rollnya menyusul 10 sampai 20 menit kemudian.
* Pesanan contoh lama yang sudah terkirim sebagian diminta satu contoh lagi.
* Pengganti roll yang ditolak bisa memotong roll utuh.
* Sesudah pindah gudang, satu pesanan bisa punya dua SPK.
* Pesanan contoh (sample) tidak menampilkan bagian QC di rinciannya.
