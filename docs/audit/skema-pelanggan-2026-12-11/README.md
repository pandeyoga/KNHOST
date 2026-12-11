# Audit skema pelanggan & sales — 11 Des 2026

**Pemicu:** permintaan klien (nama toko/brand jelas; nama toko ≠ PIC; tanpa nama toko tidak bisa order; saat order tampil
sales pemegang + belanja terakhir; toko tanpa penjualan 2 bulan pindah sales/PT; pindah sales di tengah jalan; verifikasi
toko asli; laporan toko tanpa pembelian per sales) dan permintaan pemilik "pastikan data schemanya tidak amburadul" →
"cek skema secara menyeluruh".

**Cakupan:** koleksi `customers` (semua field, 19 jalur tulis), 54 koleksi yang merujuk pelanggan, cara sales dirujuk
di pesanan/komisi/insentif/kunjungan/lead/penagihan, keterikatan PT, dan profil data di DB dev (hanya baca). Kode di
`deb145de`. **Data produksi tidak diperiksa.**

| Berkas | Isi |
|---|---|
| [`00_temuan_awal.md`](00_temuan_awal.md) | Temuan dua penelusuran awal (titik mulai) |
| [`A_kolom_pelanggan.md`](A_kolom_pelanggan.md) | Matriks 56 field `customers` (penulis, pembaca, tipe, validasi, indeks, vonis), 19 jalur tulis, status, identitas, normalisasi, 17 selisih dokumen |
| [`B_rujukan_pelanggan_sales.md`](B_rujukan_pelanggan_sales.md) | 54 koleksi perujuk, penamaan, identitas sales (potret vs pemilik sekarang), definisi "belanja", konsistensi PT |
| [`C_profil_data_dev.md`](C_profil_data_dev.md) | Profil isi data dev (cakupan field, nilai enum, pemilik, duplikat, rujukan) |
| [`D_profil_data_produksi.md`](D_profil_data_produksi.md) | Profil baca-saja data produksi (izin pemilik 11 Des): bentuk sama dengan dev, 14/37 pesanan tanpa potret atribusi |

## Ringkasan

Matriks field `customers`: 18 OK · 12 ganda · 3 rawan menyimpang · 9 tidak konsisten · 9 mati · 5 tak terdokumentasi.

### Kritis (merusak data atau uang bila dibiarkan / bila toko pindah sales atau PT)
1. **Gabung pelanggan tidak menyeluruh** — hanya `customer_id` tingkat atas dipindah; titipan tertinggal di pelanggan
   yang digabung, baris jurnal `party_id`, produk/warna/desain eksklusif dan ±10 rujukan bersarang tetap ke sumber;
   indeks unik saldo/profil kredit bisa menggagalkan gabung di tengah; kunci gabung tidak dilepas bila gagal. (A-K1, B-1/2)
2. **Pemilik toko punya dua sumber yang dibaca berbeda** — `assigned_sales_id` vs PIC `sales_team` (+ salinan nama
   `assigned_sales_name`, `sales_pic`); akses memakai pemilik ∪ tim, tagih/piutang/insentif/analitik memakai pemilik saja;
   ada jalur yang menulis salah satunya saja; anggota tim tidak dicek ke daftar sales PT. (A-K2)
3. **Tidak ada riwayat kepemilikan bertanggal** — ±10 hitungan (Capaian piutang & pelanggan baru, KPI & bonus pelanggan
   baru, komisi aturan lama, profitabilitas) membaca pemilik **sekarang**; memindah toko mengubah angka masa lalu,
   termasuk uang. Pesanan lama tanpa potret `sales_attribution` (445/445 di data uji) dan tidak ada skrip isi-awalnya. (B-4/5)
4. **Umur piutang memilih toko lewat PT toko, lalu mengambil pesanan semua PT** — bila toko pindah PT, piutang lama
   "pindah" ke laporan PT baru; ikut rusak Capaian piutang, beranda, fakta piutang harian, rincian umur. (B-3)
5. **Toko tidak punya kunci identitas** — tidak ada nama/HP/NPWP baku, tanpa indeks, tanpa cek duplikat; impor
   mencocokkan nama mentah sementara perapian otomatis mengubah nama → impor ulang membuat duplikat. (A-K3)

### Penting (ringkas; rincian di A/B)
- Server tidak mewajibkan nama toko; tidak ada aturan nama toko ≠ PIC; tiga jalur buat (formulir, impor, konversi
  lead) + skrip punya aturan berbeda; konversi lead tanpa alamat → pesanan galat.
- Status tidak konsisten: tombol "Nonaktifkan" admin memanggil rute yang tidak ada; pemilih pelanggan memuat pelanggan
  nonaktif/digabung; banyak jalur menerima pelanggan digabung/nonaktif.
- Pembuatan pesanan tidak mengecek pemilik toko maupun akses PT.
- Akses kartu/rekening koran/penagihan, status kredit, dan harga langganan terkunci ke PT toko — putus bila toko pindah PT;
  status kredit membandingkan plafon satu PT dengan piutang semua PT.
- ≥10 definisi "pesanan hidup/terjual" yang berbeda (LTV menghitung draf/sampel; Tanya KN "pelanggan tidak aktif"
  menyaring PT berbeda dan memuat pelanggan digabung; kartu tindakan mencocokkan pesanan lewat nama).
- "Pelanggan baru" untuk KPI/bonus = dibuat di periode, tanpa syarat belanja (toko fiktif tetap memberi bonus).
- Kontak tersimpan tiga tempat dan pembaca berbeda urutan; alamat utama bisa lebih dari satu dan pesanan memakai alamat
  pertama, bukan yang utama; PATCH menerima struktur bersarang tanpa tipe.
- Kode pelanggan dari impor tidak menggeser nomor urut → pembuatan pelanggan berikutnya bisa galat.
- `payment_profile` tampil di form seolah berlaku, padahal hanya `term_days` dibaca; jatuh tempo pesanan lama membaca
  profil bayar yang hidup.
- Identitas sales di tiga ruang (id pengguna / id karyawan / nama-email), tipe campur; ±20 koleksi perujuk tanpa indeks.
- Dokumen (`ENTITY_REGISTRY`, `KN_17`, `KN_13`, `KN_32`) berbeda dari kode di 17 tempat — termasuk "satu catatan per PT"
  (kode: satu catatan, uang per pelanggan × PT) dan istilah "toko" (glosarium vs label form).

### Data dev (contoh bentuk masalah, bukan angka produksi)
3 pelanggan lama tanpa pemilik & kurang 20+ kolom, sementara pesanannya punya sales; `type` 7 nilai dari 3 kosakata
dan `segment` menyalin `type`; 7 pelanggan "Latihan NN ·" sisa pelatihan 18 Nov; pesanan `expired` ikut terhitung
"belanja" bila hanya draf/batal yang dikecualikan.

## Arah perbaikan (bahan rancangan)
- **Satu catatan per toko**; `customers.entity_id` = PT pengelola; uang tetap per (pelanggan, PT pesanan) — pola yang
  sudah benar di saldo, profil kredit, titipan, rekening koran.
- **Satu field pemilik** (`assigned_sales_id`) ditulis satu pintu dengan cek daftar sales PT; `sales_team` hanya pendamping
  + porsi; salinan nama dihentikan; **riwayat kepemilikan bertanggal** (dari–sampai, alasan, pelaku) dan hitungan bertanggal
  membaca pemilik pada tanggal peristiwa; skrip isi-awal potret atribusi pesanan lama.
- **Satu jalur buat/ubah** pelanggan untuk form, impor, lead, skrip; kunci baku `name_key`/HP `62…`/NPWP digit + indeks
  + cek duplikat; nama toko wajib dan ≠ PIC.
- **Satu definisi belanja** (pesanan hidup: bukan batal/draf/kedaluwarsa/ditolak, bukan sampel, bukan pengganti retur;
  tanggal WIB) tersimpan sebagai `last_order_at` di `customer_balances` per (toko, PT), dipakai semua pembaca.
- **Perbaikan PT**: umur piutang per PT pesanan; akses PT lama selama masih ada pesanan/saldo di PT itu; status kredit per
  PT; harga langganan per (pelanggan, PT).
- **Gabung pelanggan** diperbaiki menyeluruh (daftar rujukan eksplisit, titipan & jurnal, aturan per koleksi) atau ditolak
  bila ada titipan/jurnal sampai perbaikan selesai.
- Perbaikan data lama lewat skrip `--cek/--terapkan` yang dijalankan atas keputusan pemilik (H3).

## Keputusan pemilik (11 Des 2026)
1. Batas hari "tanpa belanja" **bisa diatur** (pengaturan, tidak terpaku 2 bulan). Cakupan jam (per toko lintas PT) =
   usulan perancang, belum dibantah pemilik.
2. Setelah toko pindah sales, angka lama (capaian, KPI, komisi) **tetap milik sales pada waktu itu** — ya.
3. "Pelanggan baru" untuk KPI/bonus = toko yang **belanja pertama** di periode — ya.
4. Pemeriksaan baca-saja data produksi — ya (hasil: `D_profil_data_produksi.md`).
