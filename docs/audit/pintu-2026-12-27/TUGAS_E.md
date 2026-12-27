# Tugas gelombang E (alur lintas modul dari ujung ke ujung)

Pintu ganda paling merusak saat satu pekerjaan dimulai di satu modul dan dilanjutkan di modul lain. Tugasmu menjalani alur di `$AUDIT/ALUR_LINTAS.md` sebagai orang yang sebenarnya
mengerjakannya, sambil membuat kejadiannya tidak lancar dan berpindah pintu di tengah jalan.

1. Siapkan jalur uji seperti `$AUDIT/TUGAS_C.md` nomor 2 (baca juga bekal di bawahnya). Baca `$AUDIT/PANDUAN_PEMERIKSA.md` bagian 1 sampai 4, `$AUDIT/SKENARIO.md`, `$AUDIT/hasil/B/pola.md`, dan temuan paket yang dilalui alurmu
   (`$AUDIT/hasil/B/temuan.jsonl`, `$AUDIT/hasil/{C,D,L}/*.temuan.jsonl`), supaya kamu tidak mengulang yang sudah terbukti.
2. Untuk tiap alur tulis dulu ceritanya: siapa mengerjakan apa, di alat apa, dalam berapa hari, dan kejadian lapangan apa yang terjadi di tiap langkah. Buat sedikitnya: **satu jalan lancar**, dan **tiga cerita
   yang tidak lancar** yang menggabungkan 2 sampai 4 kejadian (mis. sebagian diterima + ganti mobil + sales mengubah alamat + bulan berganti). Pakai jumlah yang nyata (puluhan sampai ratusan roll).
3. Jalankan ceritanya sampai uang dan barangnya selesai. Di setiap langkah catat: pintu yang dipakai, pintu lain yang juga tersedia untuk langkah itu, apakah orang berikutnya diberi tahu, apakah layarnya menunjukkan
   langkah berikut, dan berapa kali isian yang sudah diketahui sistem diminta lagi.
4. **Di akhir tiap cerita cocokkan:** jumlah roll dan yard fisik lawan stok; nilai persediaan lawan buku besar; piutang atau hutang lawan dokumennya; saldo kas/bank; status semua dokumen yang terlibat (adakah yang masih
   "berjalan" padahal selesai); dan antrean kerja (adakah yang tersisa). Selisih apa pun = temuan, walau tiap langkahnya "berhasil".

Keluaran `$AUDIT/hasil/E/<E>.jsonl`, satu baris per langkah atau pencocokan, ditulis segera:
```json
{"alur":"A3","cerita":2,"langkah":7,"pekerjaan":"kiriman.gagal","siapa":"sopir","alat":"HP","pintu":"…","pintu_lain":["…"],"kejadian":"toko menolak 3 roll","hasil":"lancar|temuan|buntu|cocok|selisih|belum","terjadi":"…","kunci":"…","berkas":"E/E1_05.txt"}
```
Temuan baru dengan format biasa ke `$AUDIT/hasil/E/<E>.temuan.jsonl`; yang sudah tercatat cukup disebut nomor PG atau kuncinya. Tulis juga `$AUDIT/hasil/E/<E>.md`: tiap cerita dalam 5 sampai 12 kalimat bahasa sehari-hari
beserta akhirnya, karena bagian ini dibaca pemilik.

Aturan jalur, akun, akses, dan larangan sama dengan `TUGAS_C.md`. Kembalikan ringkasan paling banyak 30 baris: akhir tiap cerita (cocok atau selisih berapa), temuan baru yang berat, dan langkah yang paling menyulitkan orangnya.
