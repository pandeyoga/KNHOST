# Kode produk baru & ganti kode produk lama — runbook admin dan pemilik

Untuk: admin master data, admin sales, pemilik. Rancangan: `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`
(keputusan pemilik P-1…P-14, keputusan pelaksana R-1…R-17). Catatan integrasi & hasil uji:
`docs/operasional/integrasi-kode-produk-2026-12-22.md`.

> **Titik henti.** Menjalankan `--terapkan` atau `--batalkan` di produksi, dan deploy versi ini, HANYA atas perintah
> pemilik — selalu sesudah `deploy/backup.sh` berhasil. `--rencana` hanya membaca dan aman dijalankan kapan saja.

---

## 1. Bentuk kode

```
KF-WV26000001-L-ABC            ← kode ARTIKEL (induk)
KF-WV26000001-L-ABC-002-A      ← kode VARIAN (produk): warna ke-2, grade A
KF-WV26000001-L-ABC-002-B      ← varian warna ke-2, grade B
```

> **P-14 (pemilik 24 Des 2026): grade A juga masuk kode.** Sejak 24 Des setiap kode varian berakhiran grade, termasuk
> A (`…-002-A`). Kode varian LAMA tanpa akhiran (`KF-WV26000001-L-ABC-002`, dibuat sebelum 24 Des — di `kode_lama`,
> label fisik, dokumen lama) tetap sah, tetap bisa dicari/dipindai, dan **dibaca grade A**. Kode artikel tidak berubah.
> Varian lama diberi akhiran `-A` di tempat dengan skrip `backend/scripts/kode_grade_a_akhiran.py` (§1.2).

| Bagian | Arti | Sumber |
|---|---|---|
| `KF` | PT pendaftar artikel: **KF** Kanda Fabric, **ST** Sukacita, **CS** Cipta Sandang (P-1) | kode produk PT |
| `WV` | kategori, 2 huruf (WOVEN → WV, KNITTING → KN, PRINTING → PR) | kode kategori |
| `26` | tahun induk pertama kali disimpan (tanggal WIB) | otomatis |
| `000001` | nomor urut per PT + kategori + tahun, mulai 000001, tidak pernah dipakai ulang | otomatis |
| `L` / `I` | asal: lokal / impor (P-3) | isian induk |
| `ABC` | pemasok, 3 huruf/angka | kode singkat pemasok |
| `-002` | nomor warna urut per artikel (bukan kode warna master); satu nomor per warna, dipakai semua grade | otomatis |
| `-A`, `-B`, `-BS`, `-A1` | grade — selalu ada, termasuk A (P-14, 24 Des 2026). Kode lama tanpa akhiran = grade A | pilihan grade varian |

Aturan tetap:
- Kode dibuat sistem saat induk/varian disimpan, **tidak diketik** dan **tidak berubah** sesudahnya. Pemasok atau asal
  yang berubah kemudian tidak mengubah kode; PT/kategori/asal/pemasok induk berkode baru terkunci (ubah → ditolak
  `IDENTITAS_KODE_TERKUNCI`). Barang yang sama dari pemasok lain = **induk (artikel) baru** (P-4).
- Induk baru hanya boleh berjenis atribut **Warna** dan **Grade** (R-14). Lebar, pelanggan, lot, asal dicatat di induk/roll.
- Produk biasa hanya lahir dari induk: `POST /products` tanpa induk ditolak `INDUK_WAJIB`; persetujuan (ACC) R&D juga wajib
  induk (R-12). Produk khusus sistem tetap berawalan sendiri: `MTO-` (pesanan khusus), `BSK-` (BS kiloan) (R-6).
- Kode lama tetap bisa dicari (pemilih produk, cari roll/stok, katalog & lookup C5, impor berbasis kode) — cocok persis.

### 1.1 Grade hanya lewat kode (P-12, P-13)
- **Ganti grade roll = roll pindah ke varian grade itu.** Mengubah grade roll (Grade di Inspeksi QC, **Ubah data** roll di
  ERP/C5, keputusan QC kedatangan, turun ke BS, lepas karantina retur) memindahkan roll `KF-…-002-A` ke `KF-…-002-B`
  (varian dibuat otomatis bila belum ada — ditandai **perlu ditinjau**: periksa harga jualnya; sementara = harga dasar
  induk). Harga jual ikut varian; HPP roll tidak berubah, tanpa jurnal. Laporan Mutasi mencatatnya di kolom **Ganti varian**
  (stok gudang tetap). Pesan layar menyebut kode varian baru dan "Label perlu dicetak ulang dengan kode baru" (§5.5).
- Roll yang **lahir** ber-grade lain dari kodenya (baris BS/B pada `…-001-A` di Barang Masuk Manual, GRN tanpa QC, terima
  hasil makloon langkah terakhir) pindah sendiri ke varian grade-nya sesudah dokumennya tersimpan. Dengan QC kedatangan:
  saat keputusan QC.
- Ditolak (409) bila roll sedang dicadangkan pesanan/dipindah ("lepaskan cadangan dulu") atau varian grade tujuan
  nonaktif. Induk **format lama** tanpa varian grade tujuan: roll tetap di variannya (perilaku lama).
- **Label**: kode yang tercetak membawa grade (dan asal), jadi tulisan "Grade …" dan LOKAL/IMPOR tidak dicetak terpisah;
  kode format baru tidak mencetak kode lama. Label kode lama tetap seperti dulu (grade non-A ditulis).
- Ganti grade kembali ke A menemukan varian A yang sudah ada, baik berkode `…-002-A` maupun kode lama `…-002` (P-14) —
  tidak dibuat varian A kedua.

### 1.2 Akhiran `-A` untuk kode varian lama (P-14, sekali jalan)
Skrip `backend/scripts/kode_grade_a_akhiran.py` (di kontainer backend, dari `/app/backend`):

```bash
python scripts/kode_grade_a_akhiran.py               # UJI COBA (bawaan) — hanya membaca: jumlah per PT, contoh, masalah
python scripts/kode_grade_a_akhiran.py --terapkan    # MENULIS — HANYA atas perintah pemilik, SESUDAH deploy/backup.sh
# lewat stdin: docker exec -i -w /app/backend <kontainer> python - --terapkan < backend/scripts/kode_grade_a_akhiran.py
# pilihan: --aktor "Nama pelaku" · --json /tmp/hasil.json
```

- Varian format baru grade A (atau grade kosong) yang kodenya tanpa akhiran → `sku` + `-A` di tempat (`product_id` tetap);
  kode lama masuk `kode_lama` (tetap bisa dicari); salinan operasional (tag RFID, lot, harga, dll.) ikut; satu audit
  `ganti_kode_produk` per produk.
- **Tidak diubah, dilaporkan:** grade produk bukan A tetapi kodenya tanpa akhiran (`GRADE_BUKAN_A`/`GRADE_BEDA`), kode baru
  sudah dipakai produk lain (`BENTROK`), produk/roll sedang diproses (`SEDANG_DIPROSES` — jalankan ulang).
- Label fisik **tidak** ditandai cetak ulang (label lama `…-002` tetap berlaku = grade A); job cetak, sesi verifikasi, dan
  dokumen lama tidak diubah. Jalan ulang tidak mengubah apa pun (idempoten).

---

## 2. Mengisi kode singkat master (sekali, sebelum membuat induk baru)

Saat server versi ini pertama kali jalan, migrasi `kode_produk_master_2026_12_22` mengisi **KF/ST/CS** untuk PT yang
namanya memuat Kanda / Sukacita / Cipta Sandang dan **WV/KN/PR** untuk kategori Woven/Knitting/Printing. Selebihnya
diisi admin. Wewenang memakai izin master yang sudah ada (bukan nama peran).

| Master | Di mana | Isian | Izin |
|---|---|---|---|
| PT | **Pengaturan › Perusahaan (PT)** › buka PT › bagian **Kode produk** › Simpan | 2 huruf A–Z, unik | `entity.update` |
| Kategori | **Produk & varian › Alat data master › Data SKU & impor › tab Kategori** › Ubah / Buat | **Kode produk (2 huruf)** — WAJIB untuk kategori baru | `product.create` / `product.update` |
| Pemasok | **Pembelian › Master Pemasok** › Ubah pemasok | **Kode singkat (di kode produk)** 3 huruf/angka; tombol **Pakai usulan** mengusulkan dari nama | `supplier.create` / `supplier.update` |
| Pemasok grup (PT sendiri, mis. "Kanda Fabric") | **Pembelian › Master Pemasok** › baris berlencana *Entitas grup* › ikon pensil | formulir **Ubah Kode Singkat Pemasok Grup** (hanya kode singkat), mis. `KFB` — berlaku untuk **semua salinan** PT itu di buku PT lain | `supplier.update` |
| Mitra makloon | **Pembelian › Master Pembelian › Mitra Makloon** › ubah mitra | **Pemasok untuk kode produk** — pilih baris pemasok yang mewakili mitra (kode singkatnya dipakai di kode artikel) | `makloon.update` + Lihat pemasok barang |

- Kode singkat **terkunci sesudah dipakai satu kode artikel**: isian tampil non-aktif dengan alasannya (contoh kode yang
  memakainya); mengubah lewat API ditolak 409 `KODE_SUDAH_DIPAKAI`. Periksa ejaan sebelum induk pertama dibuat.
- Kode ganda ditolak (409) — kecuali salinan pemasok grup PT yang sama: satu PT mitra = satu pemasok, **satu kode
  bersama** di semua buku PT (P-10). Mengisi satu salinan mengisi semuanya; salinan baru (PT baru) mewarisi kodenya.
  Kunci "sudah dipakai" berlaku untuk semua salinan. Format salah ditolak di layar dan di server (400).
- **Barang buatan sendiri tanpa makloon / R&D** (R-7, P-10): pemasok = salinan pemasok grup PT pendaftar sendiri, mis.
  induk KF buatan Kanda → pemasok "Kanda Fabric" kode `KFB` → `KF-WV26000001-L-KFB`.
- **Barang hasil makloon** (P-11): pemasok = pemasok tertaut **mitra makloon langkah TERAKHIR** (isian "Pemasok untuk
  kode produk" di Mitra Makloon). Order makloon yang pemasok induk produk hasilnya beda dengan pemasok tertaut mitra
  langkah terakhir diberi peringatan `PEMASOK_MAKLOON_BEDA`; mitra belum tertaut → `MITRA_MAKLOON_BELUM_TERTAUT`
  (tidak memblokir). Tautkan semua mitra makloon yang dipakai sebelum membuat induk barang makloon.

---

## 3. Membuat induk (artikel) baru

1. **Produk & varian › Tambah produk** (Admin/MD; butuh `product.create` dan izin **Lihat pemasok barang**).
2. Isi **PT pendaftar** (PT yang ditugaskan ke akun Anda), **kategori**, **asal** (Lokal/Impor), **pemasok** (daftar
   satu baris per pemasok — "Kanda Fabric · KFB" tampil sekali walau salinannya ada di beberapa buku PT; ganti PT
   pendaftar → pilihan tetap pemasok yang sama).
   Kotak **Kode artikel** menampilkan pratinjau, mis. `KF-WV26000001-L-ABC` (nomor pasti saat disimpan; pratinjau tidak
   memakai nomor), atau daftar yang masih kurang (mis. "pemasok … belum punya kode singkat").
3. Pilih jenis atribut **Warna** (dan **Grade** bila grade selain A dijual sebagai varian sendiri) → Simpan.
4. **Tambah varian** (generator: pratinjau `…-001-A`, `…-001-B`, `…-002-A`) atau **Satu kombinasi**. Kode varian tidak diketik.
5. Impor CSV master produk (**Data SKU & impor › tab Produk › Impor**): baris baru mengosongkan `sku` dan mengisi `pt`
   (kode PT, mis. KF), `category`, `asal` (lokal/impor atau L/I), `pemasok` (kode singkat atau SUP-…), opsional `induk`
   (baris ber-`induk` sama = satu artikel; kode artikel yang sudah ada = tambah varian). Baris ber-`sku` hanya
   memperbarui produk itu (kode sekarang atau kode lama). Jalankan uji kering dulu.
6. R&D: spesifikasi wajib punya induk sebelum di-ACC; dengan induk berkode baru kode produk dibuat otomatis (`…-001-A`).

---

## 4. Yang dilihat sales dan pelanggan

| Siapa / di mana | Tampilan |
|---|---|
| Peran tanpa **Lihat pemasok barang** (`field_visibility.supplier`; bawaan: hanya **sales**) | kode tersamar `KF-WV26000001-•-•••-002-••` — asal `•`, pemasok `•••`, grade selalu `-••` (ada/tidaknya grade tidak bocor); nama/kode pemasok dan asal produk disembunyikan; mencari `-I-` / `-ABC-` tidak menemukan apa pun |
| Admin sales, admin, MD, gudang, pembelian, dll. | kode lengkap (P-4) |
| Dokumen untuk pelanggan (penawaran, SO, SJ, faktur, retur, nota kredit, dll. — PDF/WA/e-sign) | kode tersamar (R-10), siapa pun pencetaknya |
| Dokumen internal (PO, GRN, transfer, picking, opname, SPK/SJ makloon) dan **label roll** | kode lengkap (gudang membedakan pemasok) |

Izin "Lihat pemasok barang" bisa diatur per peran di **Pengguna & Hak Akses › Peran & Hak Akses**. Peran kustom tanpa izin ini tidak bisa
memilih pemasok di formulir induk.

---

## 5. Ganti kode produk lama (sekali jalan: rencana → tinjau → terapkan)

Alat: `backend/scripts/ganti_kode_produk.py` (logika `backend/services/kode_migrasi_service.py`). Kode diganti **di tempat**:
`product_id`, roll, saldo, harga, dokumen, dan tag RFID tetap tertaut; kode lama disimpan di `kode_lama[]` dan tetap bisa
dicari; dokumen lama tetap mencetak kode lama. Aturan "SKU tidak diubah" (8 Nov) dikecualikan hanya untuk alat ini (P-5).
Alat GANTI_KODE di lembar perbaikan master kini hanya untuk produk khusus `MTO-`/`BSK-` (R-5).

### 5.1 Persiapan
1. Kode singkat PT, kategori, dan pemasok terisi (§2). Artikel impor lama bertuliskan pemasok "Internal" butuh pemasok
   sebenarnya (atau keputusan R-7 di §2).
2. Pastikan versi ini sudah di-deploy (hanya atas perintah pemilik) dan migrasi start sudah jalan.

### 5.2 Susun rencana — HANYA MEMBACA
Di produksi (VPS, folder repo `/opt/kainnusantara`):
```bash
cd /opt/kainnusantara
docker compose --env-file deploy/.env -f deploy/docker-compose.yml exec backend \
  python scripts/ganti_kode_produk.py --rencana --keluaran /tmp/rencana_kode
docker cp kn-backend:/tmp/rencana_kode ./rencana_kode_$(date +%Y%m%d)      # ambil rencana.xlsx + rencana.json
```
Di salinan produksi lokal (pengembang; DB dari env, sama dengan skrip backend lain):
```bash
MONGO_URL=mongodb://kn-dev-mongo-1:27017 DB_NAME=kn_salin_kode \
  python backend/scripts/ganti_kode_produk.py --rencana --keluaran <DIR>
#   di kontainer backend dev (repo = /app):
docker compose -f docker-compose.dev.yml exec -e DB_NAME=kn_salin_kode backend \
  python /app/backend/scripts/ganti_kode_produk.py --rencana --keluaran /tmp/rencana_kode
```
Keluaran: `rencana.xlsx` (lembar **Rencana** + **Petunjuk**) dan `rencana.json`; layar mencetak ringkasan dan
"database …; tidak ada yang diubah". Nomor di `kode_usulan` masih usulan (dipesan saat diterapkan, bisa bergeser);
`?` = bagian kode yang belum diketahui. Jalankan ulang kapan saja sesudah memperbaiki master.

### 5.3 Tinjau dan edit Excel
- Satu baris per induk (`jenis = induk`) dan per varian. Kolom yang boleh diedit (kuning) **hanya di baris induk**:
  `pt` (KF/ST/CS), `asal` (L/I), `pemasok` (kode singkat atau SUP-…; "Internal" tidak boleh). Kosong = usulan sistem.
  Pemasok grup diisi kode bersamanya (mis. `KFB`) atau namanya — sistem memilih salinannya sendiri (jangan memilih
  salinan). Artikel yang pernah menjadi hasil order makloon: usulan = pemasok tertaut mitra langkah terakhir order
  terbaru (kolom `info` menyebut nomor MKO; mitra lain di order lain / mitra belum tertaut juga disebut).
  Varian selalu mengikuti induknya. Jangan ubah `id`/`induk_id`. **Hapus baris induk = tunda artikel itu** (variannya ikut).
- Kolom `perubahan` menunjukkan apa yang akan ditulis (kategori → nama master, PT, asal, pemasok, atribut yang dibuang).
  `jumlah_roll` dan `dokumen_terbuka` hanya informasi (tidak memblokir, R-13).
- Kolom `masalah` (artikel bermasalah dilewati utuh saat diterapkan):

| Kode | Arti | Cara menyelesaikan |
|---|---|---|
| `PEMASOK_BELUM` | pemasok belum tertaut master (mis. "Internal") | isi kolom pemasok (R-7 untuk barang buatan sendiri) |
| `KODE_PEMASOK_BELUM` | pemasok belum punya kode singkat | isi di Master Pemasok, susun rencana lagi |
| `KODE_KATEGORI_BELUM` | kategori tidak ada di master / belum ber-kode 2 huruf | isi di tab Kategori, susun rencana lagi |
| `KODE_PT_BELUM` | PT pendaftar belum ber-kode produk | isi di Pengaturan › Perusahaan (PT) |
| `PT_RAGU` | PT pendaftar tidak pasti (tidak tercatat / lebih dari satu PT) | isi kolom pt di baris induk (R-3) |
| `ASAL_X` | asal belum diketahui / asal varian berbeda | isi kolom asal (L/I); varian yang hanya beda asal dipisah dulu |
| `BENTROK_CUSTOMER_LOT` | varian hanya beda pelanggan/lot → kode baru sama (R-4) | **keputusan pemilik**: gabung, nonaktifkan, atau pisah induk — tidak digabung otomatis |
| `SUMBU_LAIN` | induk memakai atribut selain warna/grade (mis. lebar) | pisahkan varian ke induk berbeda |
| `BENTROK_KODE` | dua varian sama warna & grade | nonaktifkan/gabungkan varian ganda |
| `GRADE_TIDAK_SAH` | grade bukan 1–3 huruf/angka | perbaiki grade varian |
| `VARIAN_TIDAK_COCOK` | pilihan varian tidak cocok dengan atribut induk | perbaiki di layar Induk & Varian |
| `PRODUK_KHUSUS` | induk memuat MTO-/BSK- | pindahkan produk khusus ke induknya sendiri |
| `TANPA_INDUK` | produk tanpa induk | tautkan ke induk dulu |
| `ISIAN_BEDA_INDUK` | isian di baris varian beda dengan induk | isi di baris INDUK saja |
| `KODE_LAMA_GANDA` | kode lama kembar bila huruf besar/kecil diabaikan | rapikan produk kembar (NONAKTIFKAN/GABUNG_KE) |
| `BENTROK_DIGANTIKAN` | kombinasi sama dengan produk lain induk itu yang tidak ikut diganti | rapikan produk lama itu |

- Keadaan rencana salinan produksi 22 Des (kode `9d54800a`): 43 induk / 292 varian direncanakan, **0 siap** —
  `PEMASOK_BELUM` 43, `ASAL_X` 23, `PT_RAGU` 16, `KODE_KATEGORI_BELUM` 3 (spesifikasi uji `RND-SPEC-00001`),
  `BENTROK_CUSTOMER_LOT` 1 (`KNKNT0036`, varian hanya beda lot XA/XB → keputusan pemilik). Induk `DMO-*` dan "test1" adalah
  data demo/uji di produksi — hapus barisnya bila tidak ingin diganti.
- Induk yang diarsipkan / semua variannya nonaktif, varian nonaktif, dan produk nonaktif **dilewati** (P-9) — tidak
  direncanakan dan tidak diganti; ringkasan menyebut `nonaktif_dilewati` dan `varian_nonaktif_dilewati`.
- Simpan tetap sebagai `.xlsx`.

### 5.4 Terapkan — HANYA atas perintah pemilik, SESUDAH backup
```bash
cd /opt/kainnusantara
bash deploy/backup.sh                                              # WAJIB berhasil dulu
docker cp ./rencana_ditinjau.xlsx kn-backend:/tmp/rencana.xlsx     # berkas hasil tinjau pemilik
docker compose --env-file deploy/.env -f deploy/docker-compose.yml exec backend \
  python scripts/ganti_kode_produk.py --terapkan --rencana /tmp/rencana.xlsx --backup-ok --keluaran /tmp/hasil_kode
docker cp kn-backend:/tmp/hasil_kode ./hasil_kode_$(date +%Y%m%d)  # simpan hasil_terapkan_<waktu>.json
```
- Tanpa `--backup-ok` → ditolak sebelum membaca apa pun (exit 2). `--backup-ok` adalah pernyataan bahwa backup sudah ada.
- Semua diperiksa ulang terhadap database saat itu; hanya artikel TANPA masalah yang diganti. Ringkasan + berkas
  `hasil_terapkan_<waktu>.json` (diterapkan / dilewati + masalah / gagal). Exit 1 bila ada yang gagal.
- **Aman diulang**: artikel yang sudah selesai dilewati; artikel yang berhenti di tengah dilanjutkan dengan kode yang sudah
  terbit (tanpa nomor baru, kode lama tidak dobel). Satu artikel gagal tidak menghentikan yang lain.
- Yang ikut diperbarui: tag RFID, lot, harga PT & pelanggan, barang & daftar harga pemasok, pesanan khusus, spesifikasi &
  sample R&D, kontrak pemasok, BOM (keluaran & komponen), tarif komisi, kain dasar. Tidak diubah: dokumen historis
  (SO/PO/SJ/faktur/jurnal), nomor BOM, langkah order makloon, bacaan RFID lama.

### 5.5 Sesudah diterapkan
1. **Cetak ulang label**: **Tag RFID › Cetak & Verifikasi** — roll produk yang kodenya diganti bertanda **kode berubah**
   (cari juga lewat kode lama di label). Roll ber-tag RFID dicetak ulang dengan **GANTI TAG** (KODE Task 8, ruling
   R-T8a): EPC baru ditulis ke chip, tag lama berlaku sampai label barunya tercetak, **label lama dicabut** — pilih semua roll lalu
   "Cetak label RFID" atau "Ganti tag (EPC baru)": SATU job = satu tugas C5 "Cek label cetak"; butuh izin `wms.approve`.
   (Label teks saja di stok berchip tidak dipakai: chip label baru tak tertulis = bacaan nyasar.) Roll tanpa tag RFID
   (label QR) dicetak ulang lewat label QR (tanpa chip). Tanda padam sesudah label berkode baru terkonfirmasi tercetak.
   Tugas C5 job lama yang semua tag-nya sudah diganti hilang sendiri (data job tetap).
   Cetak ulang label roll bertag TANPA ganti kode (mis. LILYSA): **Tag RFID › Ganti Tag (EPC baru)** — cari artikel/lot,
   "Pilih semua hasil", satu job (izin `wms.approve`).
2. Kode lama tetap bisa dicari; hasil pencarian menandai "ditemukan lewat kode lama — kode sekarang …". Scan C5 kode lama
   yang bukan roll memberi pesan "… adalah kode lama produk <kode baru>". Segarkan katalog/cache offline C5.
3. Dokumen yang dibuat sebelum ganti kode tetap memuat teks kode lama (produknya tetap sama).

### 5.6 Membatalkan satu artikel (`--batalkan`)
Hanya atas perintah pemilik, sesudah `deploy/backup.sh`:
```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.yml exec backend \
  python scripts/ganti_kode_produk.py --batalkan <induk_id> --backup-ok
```
- Mengembalikan kode, field induk/varian, kode lama, salinan SKU, dan tanda label dari potret sebelum ganti kode.
- **Ditolak (exit 3, tidak ada yang ditulis)** bila SUDAH ADA YANG TERJADI sejak ganti kode: job cetak/label berkode baru,
  baris salinan baru berkode baru (mis. harga baru), field yang ditulis alat ini sudah diubah lagi, roll baru, varian baru
  buatan layar, ganti kode belum tuntas. Penyebabnya dicetak semua. Batal otomatis tidak aman → tangani dari backup bersama
  pengembang.
- Nomor artikel yang sudah terbit menjadi celah (tidak dipakai ulang).
- Berhasil → **hapus baris induk itu (dan variannya) dari berkas rencana** sebelum `--terapkan` lagi; bila tidak, artikel
  diganti kodenya lagi dengan nomor BARU.

### 5.7 Proses mati di tengah (kunci proses basi)
Galat Python di tengah artikel melepas kunci induk sendiri. Bila proses MATI (listrik/kill), induk tetap memegang
`saga_lock` (aksi `ganti_kode_produk`) dan jalan berikutnya melaporkan artikel itu di `gagal` ("sedang diproses"):
1. Tunggu ≥ 5 menit sejak kunci diambil dan pastikan tidak ada `--terapkan` lain yang berjalan.
2. Admin (izin `system_tools.configure`): **Pengaturan › tab Kunci Proses** → baris koleksi `product_templates`, id =
   `induk_id` dari `hasil_terapkan_*.json` → **Periksa** (efek yang sudah tertulis wajar tampil — alat ini idempoten) →
   **Lepas** dengan alasan ≥ 10 huruf (mis. "Lanjutkan ganti kode sesudah proses mati") dan akui efeknya.
   Lewat API: `GET /api/saga-locks/product_templates/<induk_id>/inspect` → `POST /api/saga-locks/product_templates/<induk_id>/release`
   `{"reason": "...", "acknowledge_effects": true, "lock_token": "<lock.token dari inspect>"}`.
3. Jalankan ulang PERSIS perintah yang sama (`--terapkan --rencana <berkas yang sama> --backup-ok`).

---

## 6. Pertanyaan yang masih menunggu pemilik
- ~~R-7 pemasok milik PT sendiri~~ — diputus (P-10/P-11, §2): isi kode bersama pemasok grup (mis. `KFB`) dan tautkan
  mitra makloon; sesudah itu susun rencana lagi untuk 43 induk "Internal".
- **`KNKNT0036`** — varian hanya beda lot (XA/XB): gabung, nonaktifkan, atau pisah induk.
- ~~R-1, R-10~~ — dikonfirmasi (P-7, P-8).
- Label QR 58×40: kode format baru dicetak utuh bila muat (huruf diperkecil), baru dipotong di tengah (ekor warna + grade
  tetap utuh) bila tetap tidak muat; label RFID 70×22 mencetak lengkap.
