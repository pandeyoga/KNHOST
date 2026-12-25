# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba
Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1 s.d. 4. Status: menunggu tinjauan ulang putaran 5.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian (PR) melahirkan order makloon atau PO yang tertaut ke barangnya.
  Realisasi ulang menemukan dokumen yang sama; order batal membuka lagi permintaannya.
- **Kontrak, satuan, Pantone (X1-02, 03, 06).** Tiap barang memakai kontrak pemenangnya; 100 meter = 109,36 yard di semua hitungan; Pantone satu sumber.
- **Laba (X1-04).** Biaya makloon = bahan + jasa; borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba kosong beserta alasannya.
- **ACC pemenang (X1-05).** Spesifikasi dan kode SKU diperiksa dulu; bila ditolak tidak ada kontrak yang lahir.
- **Status kirim, jalur, sisa (X1-07, putaran 2).** "Dikirim" hanya bila semua barang terkirim. Jalur selain pemenang sample butuh alasan dan izin. Tutup
  sisa ditolak selama order makloon, perintah produksi, atau PO barang itu masih terbuka.

### Putaran 3 dan 4
- **Satu nilai** (`special_order_nilai`) di semua tempat; jumlah terbeli satu sumber. **Makloon ke beli tidak buntu**, biayanya mengikuti harga beli.
- **Beli berlebih ditahan** di setiap pintu sampai alasannya ditulis. **PR/PO campur:** hanya baris barang pesanan itu yang dipisah (`pr_pisah_service`).
- **Ditolak QC:** panel "Butuh pengganti", tombolnya membeli penggantinya. Server mati di tengah: PO tetap tertaut tepat sekali.

### Putaran 5
- **PO selalu dinilai dari isi finalnya.** Harga pemenang dipasang sebelum persetujuan, pajak, dan anggaran dihitung (`po_persetujuan`, juga untuk PO dari
  penawaran dan revisi). PR yang jumlahnya naik atau baru diajukan dinilai ulang; PR hasil pemisahan dinilai dengan nilai PR asalnya.
- **PR disetujui lewat satu pintu** (`pr_persetujuan`) dari halaman PR maupun Realisasi: izin, Aturan Persetujuan, dua orang, jejak, dan audit yang sama.
  Realisasi yang belum boleh menyetujui ditolak sebelum PR campur dipisah.
- **Aturan PR bertingkat dijalankan semua tingkatnya.** Mesinnya benar; PR tidak pernah menyimpan tingkatnya. Rincian PR, Persetujuan Saya, dan kabar
  sesudah menyetujui menyebut siapa yang masih ditunggu.
- **Realisasi makloon tidak melahirkan apa pun sebelum datanya cukup:** rute, jumlah bahan, dan semua syarat order diperiksa dulu tanpa menyimpan. Rute yang
  belum ada dibuat dari panel pesanan ("Buat rute makloon", terisi menurut pemenang sample); rute utama "beli" tidak berubah.
- **Kecil:** biaya yang belum lengkap saat dikunci dihitung ulang begitu datanya ada (rugi → pemberitahuan); pesanan ikut "Siap" sesudah klaim selisih makloon
  diputus; bahan order makloon batal yang masih di mitra disebut di panel. "Laba nyata" membaca akun HPP menurut Pemetaan Akun PT-nya, juga jurnal lama.

## Bukti
| Kasus (server nyata, salinan data audit) | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata Rp28.706) |
| Kontrak pemenang Rp48.000 berakhir, kontrak lain Rp10.000 aktif, 1.500 yard | PO Rp72 jt tanpa persetujuan | PO menunggu persetujuan, dinilai Rp72 jt; dua barang satu PO Rp144 jt juga |
| PR Rp72 jt, aturan Manajer lalu Keuangan | disetujui sesudah Manajer | Manajer → menunggu Keuangan; Realisasi ditolak sampai Keuangan menyetujui |
| Artikel hanya punya rute "beli", pemenang sample pencelup | SKU dan PR lahir, order tidak | ditolak, PR 0, SKU tetap; rute dibuat → PR dan order makloon lahir, rute utama tetap "beli" |

Server nyata lain: biaya Rp9.000 yang belum lengkap saat dikunci menjadi Rp28.393 beserta tanda rugi; hasil makloon kurang dari perkiraan → klaim diputus →
pesanan "Siap"; order batal → panel menyebut 151,4 yard bahan di mitra; orang tanpa akses menyetujui PR ditolak sama di kedua pintu.
Uji: 26 uji baru, 24 merah tanpa perbaikannya (dua lainnya penjaga keadaan yang tidak boleh berubah); termasuk HPP dipetakan ke akun lain, laba tetap 600.000.
Pohon akhir: 466 lulus (semua G1-H, G6-A, G3-A, G1-F akun, dan lainnya); sebelum gabungan terakhir 403 lagi (persetujuan, dua orang, makloon, G2-C). 15 penjaga
lulus, dua dilewati (butuh server), `no_secrets` 267 temuan lama di berkas lain. Uji layar terkait 187 lulus; layar dilihat di 1366 dan 390 px, tombol HP ≥ 44 px.
Uji lama yang diubah: Realisasi tanpa rute kini 400 tanpa dokumen, dulu 200 dengan SKU dan PR yang tertinggal. Belum: `tests_mem` penuh, jest penuh, gate.

## Dampak ke fitur lain
- Nilai PR jalur makloon = bahan + jasa: bisa melewati batas persetujuan. Data lama tidak diubah; nilai berlaku dihitung saat dibaca.
- PR berjenjang kini menunggu semua tingkatnya; PR lama yang masih menunggu mengikuti aturan yang berlaku sekarang.
- Peta modul perlu ditambah: `od_biaya_service`, `pr_{pisah_service,persetujuan}`, `po_persetujuan`, `special_order_{status,tutup_sisa,nilai,beli,permintaan,makloon}.py`,
  `purchasing/{PemasokPesananKhusus,AlasanLebih}.jsx`. Rute makloon barang kini dipakai walau rute utamanya "beli" (`product_route_service.rantai_rute`).

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Akses "Realisasi" mencakup membuat PR, PO, dan order makloon barang pesanan khusus; menyetujui PR-nya tetap butuh akses menyetujui PR.
4. Membeli lebih boleh dengan alasan, tanpa izin tambahan. PR hasil pemisahan tetap atas nama pembuat asalnya (kendali dua orang tidak berubah).

## Belum / temuan di luar unit
- Barang diambil belum dikirim tidak bisa "dikembalikan"; batal barang belum melepas cadangan potong roll; MKO berklaim terbuka menahan tutup sisa.
- PO yang diketik langsung tanpa PR belum tertaut; PO yang dinaikkan di atas PR-nya, dan RFQ untuk PR lama tanpa alasan, belum ditahan (panel memperingatkan
  bila PR-nya berlebih). PR manual jalur makloon ikut dihitung, tetapi ordernya belum tertaut. "Laba nyata" belum memperhitungkan retur.
- Belum punya pelanjut bila server mati: `rfq_service.award_rfq`, "Siap" sesudah terima makloon tanpa QC, penyamaan PR dengan PO (fungsinya milik G6-A).
