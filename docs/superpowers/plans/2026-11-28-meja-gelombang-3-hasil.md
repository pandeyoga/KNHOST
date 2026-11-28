# Hasil — Meja gelombang 3: Meja Saya, Gudang, MD, Sample, Cutting di tempat

Tanggal: 28 Nov 2026 · Cabang: `claude/nifty-carson-jjx3c8` · Basis paket: `cf13166` (Kas & Bank 4 + rencana gelombang 3) ·
Pohon akhir: `506dc65`.

- **Rancangan:** `docs/superpowers/specs/2026-11-25-meja-kerja-di-tempat-design.md` (disetujui pemilik 25 Nov) — §5.3, §5.5,
  §5.7 baris Meja Saya / Gudang / MD / Sample, §6 gelombang 3.
- **Rencana:** `docs/superpowers/plans/2026-11-28-meja-gelombang-3.md`. Tujuh tugas; Tugas 1–4 dikerjakan sejajar, lalu
  Tugas 5 dan 6 sejajar.
- **Tangkapan layar (data acuan):** `2026-11-28-meja-gelombang-3-hasil/tangkapan/` — 34 potret.
  - Meja Saya manajer: pratinjau + dialog SO kredit, SO harga khusus, PO, harga khusus.
  - Sales: pop-up saja.
  - Meja Gudang: pratinjau dan konfirmasi transfer, dialog opname, Buat pengiriman dengan SJ terpilih, rincian pengiriman,
    SPK di pop-up.
  - Meja MD: panel desain, panel sample R&D, pratinjau dan dialog setujui PR, pratinjau SPK makloon.
  - Desainer.
  - Meja Sample: pratinjau + dialog alasan batal.
  - Meja Cutting: pratinjau pesanan.
  - Pusat Persetujuan: dua keputusan beruntun.
  - Pembanding huruf di layar asal.
  - Skrip `tangkap_mg3.js` (id dicari dari nama) dan log `tangkap_mg3_log.txt`. Data peraga dibuat lewat API akun
    berwenang dan dicatat di log, termasuk satu SO disetujui manajer dan plafon kredit satu pelanggan latihan.
  - `retur_acc` tidak dipotret karena data acuan tidak punya retur yang menunggu.

**Status: selesai, belum digabung ke `main`.** Pembaruan VPS tidak mengubah data. Tidak ada jurnal baru dan tidak ada
migrasi.

## 1. Yang berubah untuk pengguna

Setiap baris di lima meja di bawah ini membuka pop-up berisi **rincian dokumennya**: barang, jumlah, pihak, dan status
berbahasa Indonesia. Keputusan yang bisa diambil di tempat kini selesai **tanpa pindah layar**. Kalau aksi masih harus
pindah layar, tombolnya bertanda ikon "buka layar"; alasannya ada di §4.

| Meja | Dulu | Sekarang |
|---|---|---|
| **Meja Saya — manajer/admin** | Pop-up umum. Tombol "Putuskan" membuka layar lain. | **Setujui/Tolak di tempat**, dengan dialog yang sama seperti Pusat Persetujuan: <br>• SO — dialog menyebut jenis langkahnya: Nilai, Kredit, atau Harga Khusus; <br>• PO; <br>• retur penjualan dan pembelian; <br>• harga khusus. <br>Pratinjau tersedia untuk harga khusus, retur pembelian, pesanan, dan PO. Tombol hanya muncul bila pengguna memegang izin memutus **dan** langkah itu memang gilirannya. Kalau tidak, baris tetap pindah layar seperti dulu. |
| **Meja Saya — sales** | Pop-up umum + "Lihat" pindah layar. | Pop-up pratinjau pesanan miliknya. Mengubah pesanan lewat "Buka layar penuh". |
| **Meja Saya — desainer** | Pindah ke Permintaan Desain. | Panel permintaan desain terbuka di pop-up. Ambil, kerjakan, dan kirim dilakukan di tempat. |
| **Meja Gudang** | Hanya "Buat SPK QC" yang bisa di tempat. | • **Setujui/Tolak transfer** (teks dan endpoint sama dengan layar Transfer; antar-PT ditandai); <br>• **Setujui/Tolak opname**; <br>• **Buat pengiriman** dari SJ terpilih; <br>• **Buka pengiriman**: jadwal, status, foto; <br>• **Tugaskan SPK** inspeksi di pop-up. <br>Pratinjau tersedia untuk transfer, opname, SPK, PO, dan retur. Pekerjaan scan (barang masuk/keluar, tugas WMS, terima retur) tetap di layarnya. |
| **Meja MD** | Semua pindah layar. | • Panel **permintaan desain** dan **sample R&D** terbuka di pop-up, termasuk Putuskan pemenang dan putaran uji; <br>• **Setujui/Tolak PR** yang menunggu giliran pengguna. <br>Pratinjau tersedia untuk SPK makloon, PO bahan, dan pesanan khusus. |
| **Meja Sample** | Pop-up umum. | • Pratinjau pesanan sample, lewat endpoint baca baru `GET /sample-orders/{id}`; peran Sample tidak perlu izin pesanan penjualan; <br>• **Batalkan** kini wajib beralasan, di meja maupun di daftar Pesanan Sample. Dulu langsung batal tanpa konfirmasi. <br>Rincian di daftar dan di meja kini memakai satu komponen yang sama. |
| **Meja Cutting** | Pop-up umum, tanpa "Buka layar penuh". | Pratinjau pesanan sample baris itu, memakai PT pesanan. Ada "Buka layar penuh" ke Pesanan Sample. |

**Ikut berubah di layar asal** (disengaja, rancangan §5.5):

- **Huruf dan warna diseragamkan** (tidak ada lagi huruf di bawah 12 px; warna mentah diganti token) di tujuh dialog yang
  kini dipakai dari meja:
  - dialog keputusan Pusat Persetujuan;
  - Persetujuan Saya;
  - panel Permintaan Desain;
  - panel Sample R&D;
  - panel SPK Inspeksi;
  - rincian dan form Pengiriman.

  Akibatnya, layar asal dialog-dialog itu juga tampil seragam.
- **Pusat Persetujuan:** keputusan beruntun kini mulus. Dulu, sesudah memutus satu dokumen, tombol dokumen berikutnya tetap
  mati dan catatan lama ikut terbawa. Ini bug lama yang ikut diperbaiki.
- **Logistik:** tombol ubah status dan foto pengiriman kini mengikuti izin `logistics.update`, bukan kategori peran
  "sopir". Peran bawaan tidak berubah karena sopir bawaan memegang izin itu. Untuk peran kustom, tombol kini sesuai izinnya.

## 2. Tugas → commit

| Tugas | Isi | Commit |
|---|---|---|
| 1 | Pratinjau harga khusus, retur pembelian, opname, transfer, SPK inspeksi; izin pratinjau "salah satu dari" | `c383900` |
| 2 | Pratinjau permintaan desain, sample R&D, PR, SPK makloon | `1ab35a6` |
| 3 | `GET /sample-orders/{id}`, rincian pesanan sample bersama, Batalkan beralasan, Meja Sample & Cutting | `a1339a9` |
| 4 | `roleDeskActions.js` (satu sumber aksi tiga meja), persetujuan di tempat, `ApprovalDecisionModal` → `DetailModal`, `approval_id` di baris `so_acc` | `124e60b` |
| 5 | Meja Gudang: transfer (`transferDecision.js`, satu sumber dengan layar Transfer), buat/buka pengiriman, tugaskan SPK | `d945d3e` |
| 6 | Meja MD & desainer: panel desain, panel sample R&D, setujui/tolak PR (baris `pr` membawa data persetujuan) | `a293fb8` |
| Tinjauan akhir | Jenis langkah SO, keputusan beruntun, izin pengiriman, tujuh dialog bertoken, 8 perbaikan kecil | `cb3bfc7`, `cb30cb4`, `9109243` |
| Gate | Sapuan peran Meja Saya + penjaga `entity_label` | `039622c`, `5a6d41f` |
| Tangkapan | Angka opname, label status SO, desain bebas tetap pindah layar; 34 potret | `bb22199`, `506dc65` |

Penggabungan sejajar diselesaikan dengan menyatukan kedua sisi pada registri pratinjau dan `RoleDesk`/`roleDeskActions`.

## 3. Uji (apa adanya)

- **Backend `tests_mem` penuh:**
  - `cf18e43` (Tugas 1–6): 3483 lulus, 2 dilewati, 3 xfail, **0 gagal**.
  - Pohon akhir (`4e2b7e9`, kode server akhir — dua commit gate sesudahnya hanya uji & daftar sapuan): 3485 lulus, 2 dilewati, 3 xfail, **0 gagal**.
- **Jest penuh pohon akhir** (`4e2b7e9`, sebelum dua commit gate yang hanya menambah uji dan daftar sapuan): **2404/2405**,
  284/286 suite. Yang gagal: `odItemCancel` dan `phase4R2`, kendala lingkungan yang sama dengan garis dasar.
  - Sesudah `5a6d41f`: `mejaG3SapuanPagar` 4/4; uji pratinjau dan Cutting 50/50.
  - Sesudah `bb22199`: `mejaG3Persetujuan` 13/13, ditambah dua uji temuan tangkapan (bukti merah: tanpa perbaikan, 2 gagal);
    `mejaG3Md` dan `mejaG2DeskPanels` lulus.
- **Uji baru:**
  - jest: `mejaG3PratinjauGudang` (16), `mejaG3PratinjauMd` (10), `mejaG3Sample` (10), `mejaG3Persetujuan`, `mejaG3Gudang`
    (12), `mejaG3Md` (9), `mejaG3HurufPersetujuan`, `mejaG3HurufPanel`, `mejaG3HurufLogistik` (12), `mejaG3SapuanPagar` (4);
  - pytest: `test_MEJA_G3_sample_order` (9), `test_MEJA_G3_baris_persetujuan`, `test_MEJA_G3_baris_pr`.
- **Bukti merah:**
  - setiap perbaikan penting tinjauan akhir (I1–I3) dan uji token gagal dulu sebelum perbaikannya;
  - pagar sapuan: panggilan terlarang disisipkan sementara ke `RoleDesk`, lalu uji gagal 4 dari 4.
- **Catatan:** `test_TXT2_b_meja_finance_tanpa_pesanan_pt_per_surat_jalan` gagal bila dijalankan sendirian, juga di basis
  `cf13166`. Ini ketergantungan urutan uji yang sudah lama; di suite penuh ia lulus.

### 3a. Gate

| Mode | Hasil | Pelanggaran baru (per pelanggaran) |
|---|---|---|
| `--quick` (`4e2b7e9`) | 22 baris FAIL, semuanya sudah merah di garis dasar | **1 → 0**: `guard:entity_label` di `DeskDocPanel.jsx`. Ini tuduhan palsu: id PT dipakai untuk cakupan API, bukan label. Barisnya ditulis ulang di `039622c`; penjaga kini hanya memuat pelanggaran garis dasar (`docEntityRegistry.js`). |
| Sapuan peran (`audit_sales_roles_ux.py`, bagian `--ci`) | sales 3 (garis dasar 5), Admin Sales 4 (6), desainer 1 (2), manajer 2 (4), gudang sama | **3 → 0**: Meja Saya untuk sales, desainer, dan gudang "memanggil" alamat persetujuan dan panel. |

Rincian baris sapuan:

- **Sebabnya:** sapuan membaca impor statis. `RoleDesk` kini mengimpor modul persetujuan, desain, dan R&D untuk aksi di
  tempat.
- **Kenyataannya:** pemuat kotak masuk dan matriks tidak pernah dipanggil di meja, dan panel hanya dibuka bila izinnya
  dipegang.
- **Penanganannya:** semua alamat itu dicatat di `TERGATED_DI_KODE` beserta alamat pagarnya, dan dikunci uji jest
  `mejaG3SapuanPagar` per peran.

Gate `--ci` penuh tidak diulang (uji hemat). Bagiannya yang menyentuh paket ini adalah sapuan peran, dan sapuan itu sudah
dijalankan ulang.

### 3b. Temuan tangkapan

| Temuan | Tindak |
|---|---|
| Desainer: "Ambil" permintaan desain bebas berujung 403 ("…yang ditugaskan kepada Anda") | **Diperbaiki** `bb22199`: permintaan bebas tetap pindah layar dan pop-up-nya memakai panel umum. Pelaku bercakupan sendiri memang ditolak membuka permintaan yang belum ditugaskan. |
| Dialog keputusan opname menampilkan Sistem 0 / Fisik 0 padahal selisih −12,5 / +7,25 | **Diperbaiki** `bb22199`: dialog kini membaca `expected_qty` / `actual_qty` sesi. Bug ini lama dan juga muncul di Pusat Persetujuan. |
| Dialog keputusan SO: "Status SO waiting_approval", "Pembayaran pending" | **Diperbaiki** `bb22199`: label baku Indonesia. Bug lama, juga di Pusat Persetujuan. |
| Pusat Persetujuan: keputusan kedua beruntun | **Terbukti baik** (potret 34): Setujui aktif, catatan kosong. |
| Baris opname tanpa nomor (judul " · …"); judul baris transfer " → " (nama gudang kosong di baris server) | Dicatat (§6). Keduanya baris server lama; isi pratinjaunya benar. |
| Huruf < 12 px masih terukur di beberapa panel yang dibuka dari meja (9,5–11,5 px): pengiriman, SPK, panel desain, panel sample, dialog PR, dialog alasan "Minimal 5 huruf" | Dicatat (§5). Sumbernya komponen bersama dan CSS global di luar tujuh berkas yang dikonversi (label form, dialog alasan bersama, komponen anak panel). Ukuran di meja dan di layar asal sudah sama. |

## 4. Keputusan pelaksanaan (di luar rancangan — periksa)

1. **Transfer di meja tidak memakai `TransferDetailModal`.**
   - Modal itu membutuhkan empat penangan dari layar Transfer.
   - Sebagai gantinya: pratinjau transfer + Setujui/Tolak lewat `transferDecision.js`, satu sumber dengan layar Transfer.
   - Ubah status, batal, dan terima transfer tetap di layar Transfer.
2. **Endpoint baca baru `GET /sample-orders/{id}`** (izin `sample_order.view`, pagar PT dan kepemilikan sama dengan
   daftarnya).
   - Pesanan sample tidak punya endpoint baca satu dokumen.
   - `GET /sales-orders/{id}` menuntut izin pesanan penjualan, yang tidak dipegang peran Sample.
3. **`approval_id` SO memakai aturan endpoint keputusan** (`approval_policy_service.can_decide`).
   - Pusat Persetujuan sendiri tidak menyaring per pelaku.
   - Baris yang langkahnya bukan giliran pelaku tetap pindah layar, sehingga tidak ada dialog yang berujung ditolak.
4. **Baris "Giliran saya" tetap pindah layar**, termasuk jenis persetujuan (rancangan §5.7 menyebut `ApprovalDecisionModal`).
   - Giliran bisa berupa tahap yang bukan persetujuan, misalnya siapkan barang atau kirim.
   - Baris yang sama dengan antrean persetujuan sudah dibuang di meja.
5. **Tetap pindah layar**, karena dialognya bertahap atau berupa kerja scan:
   - SPK makloon dan faktur mitra;
   - pemenuhan pesanan khusus;
   - PO bahan;
   - acuan sample;
   - sample "Menunggu SKU";
   - konversi PR ke PO;
   - eskalasi gudang;
   - barang masuk/keluar dan tugas WMS;
   - terima retur;
   - kiriman pengemudi.
6. **Item persetujuan PR tanpa `step_seq`.** Matriks Persetujuan juga tidak memakainya untuk PR; server menentukan jenjangnya.
   - Tolak PR juga menuntut izin `purchase_requisition.reject`, sama dengan pemeriksaan server.
7. **Pratinjau hanya menampilkan fakta yang benar-benar dikirim server:**
   - harga khusus tanpa nomor SO: ada tombol "Lihat pesanan";
   - retur pembelian: tanpa GR asal;
   - opname: tanpa nomor sesi; lokasi ditampilkan per baris;
   - transfer: PT dari daftar PT konteks;
   - SPK makloon: mitra dan bahan per tahap.
8. **Status sample R&D di pratinjau memakai label layar R&D lebih dulu**, misalnya "Ada yang ACC" dan "Pemenang dipilih".
9. **Warna tanpa padanan token dibiarkan.** Di tujuh dialog masih ada hex mentah yang belum punya token (daftar per berkas di
   laporan perbaikan). Token baru tidak dibuat.

## 5. Untuk pemilik

1. **Rincian pengiriman di HP sopir.** Hurufnya kini 12 px; sebelumnya 9–12 px. Lantai huruf HP adalah 14 px, dan penjaga
   tidak menangkapnya karena berkas itu dipakai bersama desktop. Perlu varian HP?
2. **Satu warna sedikit lebih gelap.** Teks abu di dialog "Persetujuan Saya" kini memakai token teks sekunder, sedikit
   lebih gelap dari sebelumnya. Bila tidak berkenan, mudah dikembalikan.
3. **Sisa huruf < 12 px di komponen bersama.** Label form, dialog alasan bersama ("Minimal 5 huruf"), dan komponen anak
   panel desain, sample, SPK, dan pengiriman masih memakai 9,5–11,5 px. Komponen ini dipakai di seluruh aplikasi, jadi
   konversinya pantas jadi satu paket tersendiri. Setuju dijadwalkan?
4. **Baris SO di dua antrean.** Pesanan dengan langkah harga khusus muncul di "SO menunggu ACC" dan juga di "Harga khusus"
   (antrean server lama). Memutus di salah satunya menghapus keduanya. Perlu disatukan?

## 6. Catatan kecil yang ditunda (tidak memblokir)

- **Tampilan:**
  - judul baris transfer di Meja Gudang " → " bila nama gudang kosong di baris server;
  - garis dan latar peringatan kembar di dialog keputusan;
  - judul pop-up opname diawali " · " karena sesi opname tidak bernomor.
- **Meja:**
  - galat aksi transfer dan batal sample tampil di bilah galat meja, bukan di dalam pop-up; sesudah aksi, seluruh meja dimuat
    ulang, bukan hanya kartunya;
  - "Buat pengiriman" di mode "Semua PT" ditolak pagar tulis gabungan, sama dengan layar Logistik.
- **Server:**
  - `_pr_putus_aktor` memuat antrean cakupan semua PT dengan batas 200 baris;
  - baca kebijakan persetujuan di Meja Saya kini disinggahkan per muat.
- **Uji:** satu salah ketik kosmetik di uji token.
- **Luar paket:**
  - 120 pelanggaran `verify_ui_standard` di berkas lain sudah ada di basis;
  - baseline penjaga ratchet tidak dikencangkan, karena `--update` hanya jalan bila tidak ada kenaikan, sedangkan basisnya
    sudah merah.
