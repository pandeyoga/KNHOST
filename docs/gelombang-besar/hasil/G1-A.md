# G1-A — Isi pesanan khusus sampai utuh ke penerimanya

Dasar `0f05c380` · cabang `kerja/G1-A`.

## Yang berubah bagi pengguna
- Semua catatan sales (warna baru, spesifikasi, referensi, item, pesanan) sampai ke permintaan desain, spesifikasi R&D, sample/labdip, proofing,
  sample revisi, PR, PO, dan order makloon, lengkap dengan judul, spesifikasi, jumlah, tenggat, warna, dan foto. Dulu hanya catatan referensi yang tiba.
- Warna yang belum ada di Pustaka boleh ditulis bebas (nama / hex / Pantone + catatan). Pantone tidak wajib. Penerima melihat tanda "belum ada di Pustaka".
- Foto bisa milik satu item. Foto yang diunggah belakangan menyusul ke semua dokumen turunan. Berkasnya satu, tidak disalin.
- Meneruskan ulang pesanan tidak menggandakan dokumen, melengkapi foto yang kurang, dan menghapus pesan galat lama bila sudah berhasil.
- Layar: rincian permintaan desain, sample, spesifikasi, PR, PO, order makloon, dan pesanan khusus. Di HP: rincian desain (warna + foto), sample
  (brief + warna + foto), PR, PO, pesanan khusus. Referensi PDF tampil sebagai berkas, bukan "gambar tidak dapat dimuat".

## Cara kerjanya
- Satu penyusun isi: `backend/services/special_order_brief.py` (`susun_brief`). Warna satu pintu: `color_service.warna_target`.
- Sample, PR, PO, dan order makloon menyimpan potretnya di `order_briefs[]`; permintaan desain memakai kolomnya sendiri. Rinci di `ENTITY_REGISTRY.md`.
- Tampilan bersama: `frontend/src/components/OrderBrief.jsx` (`ColorChip` dipisah ke berkasnya sendiri).

## Bukti uji
- Uji baru `backend/tests_mem/test_GB_G1A_isi_pesanan_khusus.py`: 22 lulus. Sebelum perubahan 20 dari 21 kasus pertama gagal; kasus ke-22 (pesan galat) juga gagal dulu.
- Uji backend lama terkait (23 berkas): 274 lulus (dijalankan sebelum commit perbaikan pesan galat; sesudahnya 5 berkas diulang, 50 lulus). Sapuan izin untuk pesanan khusus, sample, PR, PO, makloon: 0 pelanggaran.
- Uji layar baru `gbG1aIsiPesanan.test.js`: 11 lulus; 6 di antaranya gagal pada layar lama.
- Uji layar lama terkait (20 berkas): 138 lulus, 2 gagal (`odItemCancel` dan `phase3P3b` kasus Cutting) — keduanya juga gagal di dasar `0f05c380`.
  Tujuh berkas di antaranya tidak bisa dimuat oleh setelan uji sekarang (`@radix-ui/utils/*` belum dipetakan di `craco.config.js`);
  dijalankan terpisah dengan peta sementara, ketujuhnya lulus.
- Penjaga statis: tidak ada pelanggaran baru dibanding dasar (yang merah sudah merah di dasar). `verify_no_secrets`: 267 temuan, tidak ada di berkas unit ini.
- Alur nyata di MongoDB (DB uji): sales membuat pesanan 2 item + foto → disetujui → permintaan desain dan sample berisi lengkap → foto menyusul sampai →
  dirutekan ulang dua kali, jumlah dokumen tetap. PR → PO dan PR → order makloon membawa isi yang sama
  (bagian pengadaan dijalankan lewat fungsi layanannya dengan status PR disetel di DB uji, bukan lewat tombol layar).
- Layar dibuka dan difoto: desain, sample, PR, PO, makloon, pesanan khusus (komputer); desain (MD dan desainer), sample, PO, pesanan khusus (HP).
  Sesudah difoto, tanda "belum ada di Pustaka" diperluas ke permintaan desain; bagian ini hanya dibuktikan lewat uji layar.

## Dampak ke fitur lain
- `_spec_from_od`, `_spec_from_item`, `_stamp_sample` diganti `spec_dari_pesanan` dan `buat_sample`; pemakainya hanya `special_order_routing` dan `special_order_phase2`.
- `design_request_service._clean_colors` kini async (pemakai: `create`, `update`) dan tidak lagi membuang warna yang hanya ber-`color_id`.
- `po_origin_from_pr` (PR → PO dan RFQ → PO) dan `create_makloon_order` membawa `order_briefs`. PO gabungan memuat isi semua pesanannya.
- Foto dan penerusan pesanan khusus mengikuti badan usaha dokumennya, sama dengan rincian pesanannya.
- Data lama tetap terbaca (`color_id` tunggal, pesanan tanpa item). Tidak ada migrasi.

## Keputusan
- "Catatan pesanan" dianggap untuk orang dalam: tampil di layar, tidak tercetak di surat perintah kerja sampel ke supplier. Catatan teknis ikut tercetak.
- Harga target tidak ikut ke isi yang dibawa PR, PO, dan order makloon. Isi pesanan di PO/makloon hanya di layar, tidak dicetak ke supplier.
- Labdip satu warna per item (satu item = satu SKU); printing boleh banyak warna. Pantone tetap diminta saat labdip dikirim ke supplier (aturan lama).
- Catatan yang isinya sama hanya muncul sekali.

## Belum
- Form pesanan khusus belum bisa mengisi warna bebas dan foto per item (ditata ulang di gelombang 6); server sudah menerimanya.
- Dokumen turunan yang lahir sebelum perubahan ini tidak diisi susulan, kecuali foto permintaan desain dan PR yang diproses lagi dari pesanannya.
- Pesanan ubah motif tidak membawa foto pesanan asalnya.
