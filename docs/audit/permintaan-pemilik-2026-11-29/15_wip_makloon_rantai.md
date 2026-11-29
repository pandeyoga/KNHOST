# Penelusuran N9–N12 — nilai WIP makloon, pemantauan rantai, logika benang A → jadi A, estimasi hasil

Dasar: `HEAD` `e116d76`. Riset saja: kode tidak diubah, server tidak dijalankan, jadi semua bukti **[dibaca]**. Path
relatif ke `/home/user/KNHOST`. Acuan mengikat: kebutuhan N9–N12 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:429-446`)
dan tiga prinsip pemilik (`:72-125`: wewenang dari izin, nilai aturan = pengaturan bertanggal, peta dampak). Dibaca:
spesifikasi `docs/blueprint/unit/MP-T1.md` … `MP-T5.md` dan hasil `docs/reviews/2026-11-13/hasil/MP-T*.md`. Butir audit
lain hanya dirujuk: angka 0,95 = 05 A4-1 (`05_nilai_aturan_tertanam.md:69`); meja dari kategori peran = 06-D1
(`06_asumsi_nama_peran.md:89`).

Pernyataan pemilik (29 Nov):
1. "bagaimana perhitungan WIP dari maklon? seharusnya nilainya misal benang proses ke greige nilai wipnya masih benang
   jika pembayaran ke suppliernya tempo (belum ada penambahan nilai); jika langsung dibayar maka sudah ada penambahan
   nilai, maka harus singkron juga"
2. "bagaimana monitoring dan update status WIP dari maklon dan terlebih lagi maklon yang berantai (misal benang sampai
   finished) progressnya harus terus update"
3. "bagaimana dengan logic benang a → greige a → pfd/pfp a → finished a? ini agar teratur jadi tidak bisa ngasal"
4. "bagaimana fitur estimasi saya memiliki finished a berapa prakiraan jika saya memiliki benang a atau greige a?"

Jenis: **G-CACAT** (cacat kode berjalan) · **G-BARU** (belum ada rancangan) · **G-DAMPAK** (fitur lain tidak ikut berubah) ·
**G-NILAI** (nilai tertanam / tanpa tanggal berlaku) · **G-IZIN**. Keparahan **T**/**S**/**R**. Ukuran **S** ≤ 1 hari,
**M** 2–4 hari, **L** ≥ 1 minggu.

## 0. Ringkasan

| N | Keadaan sekarang | Cacat berjalan | Gap utama | Ukuran |
|---|---|---|---|---|
| N9 | Nilai jasa masuk ke nilai kain **saat hasil diterima**, tidak bergantung tempo atau tunai. Hutang lahir saat faktur mitra dicocokkan. | N9-01: tagihan "menunggu faktur" bisa dibatalkan tanpa membalik GR/IR | Belum ada jalur selisih harga jasa (N9-02), rekonsiliasi WIP 1-1350 (N9-03), maupun pilihan susut abnormal (N9-05) | M–L |
| N10 | Status berubah per kejadian (kirim, teruskan, terima, catat jasa, klaim). Meja MD punya dua antrean makloon. | N10-01: estimasi hasil akhir basi. N10-02: SPK "Sebagian" hilang dari "akan datang". | Belum ada tenggat per langkah, peringatan terlambat, atau catatan progres mitra (N10-03…06) | M |
| N11 | Rute dan SPK menegakkan **urutan tahap** (benang → greige → PFD/PFP → jadi). | N11-03: produk tanpa tahap lolos | **Identitas "A" tidak ditegakkan**: greige B bisa dipakai untuk jadi A. SPK tidak wajib mengikuti rute utama (N11-01/02). | M |
| N12 | Ada estimasi maju per langkah (GSM) dan mundur dari target (rute). | N12-02: rumus mundur tanpa konversi satuan (1 kg benang = 1 yard) | Belum ada kalkulator "dari stok benang/greige A → jadi A", tabel hasil bertanggal, atau proyeksi stok + WIP | M–L |

Inti:
1. **Pembukuan WIP sudah akrual, dan itu yang benar.** Tempo atau tunai tidak mengubah nilai barang. Yang belum sinkron
   ada empat celah: pembatalan tagihan, faktur berbeda nilai, rekonsiliasi, dan kiriman sebagian (§2.3).
2. **Pemantauan berbasis langkah, belum berbasis waktu.** Tanpa tenggat, "terlambat" tidak dikenal sistem (§3).
3. **Rantai teratur di tingkat tahap, belum di tingkat artikel.** Penghubung lintas tahap ("kain dasar") sudah ada, tetapi
   belum dibaca aturan rute (§4).
4. **Estimasi punya dua rumus yang tidak sepakat**, dan belum ada tampilan "dari stok" (§5).

## 1. Yang sudah dibangun (gelombang MP)

| Unit | Isi yang relevan | Bukti kode |
|---|---|---|
| MP-T1 Rute Produk | Rute per PT/artikel; aturan R1–R10 (urutan tahap, tahap bahan/hasil, mitra mengerjakan proses, kontrak cocok); pilihan langkah tersaring; usulan dari data lama; rencana SPK dari rute | `backend/services/product_route_service.py:76-187` (validate), `:318` step_options, `:361` suggest, `:464-523` plan_makloon |
| MP-T2 Wizard SPK | Isi otomatis dari rute; hasil langkah N wajib = bahan langkah N+1; tahap dicek ke master | `backend/routers/makloon_orders.py:137-143`; `backend/services/makloon_order_service.py:446-456`, `:301-316` |
| MP-T3 R&D → mitra | Putusan sample ke mitra makloon melahirkan kontrak dan rute `origin=rnd`; bahan masuk = varian kain dasar | `backend/services/product_route_service.py:524-559` (kain dasar `:543-549`) |
| MP-T4a | Teruskan mitra → mitra (terima langkah N, kirim roll yang sama ke N+1); validasi klaim; QC tolak membuka klaim | `backend/services/makloon_order_service.py:1841-1900` |
| MP-T4b | Sakelar `makloon.jasa_jadi_hutang` (bawaan `saat_faktur`), GR/IR jasa, cocokkan faktur, klaim per keadaan roll, borongan sekali | `backend/config_catalog_ops.py:400-413`; `backend/services/makloon_ap_service.py:22-148`; `backend/services/gl_service.py:2368-2436` |
| GR/IR per SPK | Baris SPK di Hutang › GR/IR: diterima, difakturkan, klaim, sisa, umur; tanpa kliring | `backend/services/grir_service.py:139-176` |
| MP-T5 | Peruntukan wajib bahan greige/PFD/PFP, surat jalan kirim bahan, PO bahan untuk MD | `backend/services/makloon_order_service.py:213-299`; `backend/config_catalog_ops.py:415-425` |

## 2. N9 — Nilai WIP makloon dan kaitannya dengan pembayaran

### 2.1 Keadaan sekarang, per kejadian

| # | Kejadian | Jurnal (bawaan `saat_faktur`) | Nilai di roll / SPK | Bukti |
|---|---|---|---|---|
| 1 | Kirim bahan ke mitra | Dr 1-1350 WIP makloon / Cr 1-1300 Persediaan, sebesar nilai roll yang dikirim | Roll `subcon`, tetap bernilai biaya rollnya | `makloon_order_service.py:896-909`; `stock_bucket_service.py:283-292`; `gl_service.py:2351-2365` |
| 2 | Selama di mitra | Tidak ada; jasa belum diakui karena belum diterima | WIP = nilai bahan saja. Ongkir (landed cost) atas roll di mitra masuk WIP; klaim atas roll di mitra mengkredit 1-1350 | `gl_service.py:3477-3486`; `landed_cost_service.py:37`; `makloon_ap_service.py:28-35` |
| 3 | Hasil diterima | Jasa: Dr 1-1350 / Cr GR/IR 2-1150, tanpa PPN. Lalu Dr 1-1300 / Cr 1-1350 sebesar hasil + sisa | WIP = bahan + jasa (tarif kontrak × qty aktual) + jasa "jasa murni" tertunda. Tagihan `awaiting_invoice` | `makloon_order_service.py:1300-1334`, `:1344-1366`, `:1383`; `gl_service.py:2381-2391`, `:2439-2455`; `posting_registry.py:154-184` |
| 4 | HPP per satuan | — | (WIP − nilai sisa) ÷ panjang roll terukur; pembulatan di roll terakhir. Susut, termasuk yang tidak wajar, ikut diserap | `makloon_order_service.py:1396-1400`, `:1418-1421` |
| 5 | Barang sisa (sisa benang/greige) | Termasuk jurnal #3 | min(qty sisa × biaya bahan per satuan, **95 %** WIP) | `makloon_order_service.py:1385-1394` |
| 6 | Faktur mitra dicocokkan | Dr 2-1150 + Dr PPN 1-1500 / Cr Hutang 2-1100 | Nilai faktur wajib = tagihan sesudah potongan klaim (±Rp 1) | `makloon_ap_service.py:96-148` (`:121-127`); `gl_service.py:2414-2436` |
| 7 | Bayar (tempo atau tunai) | Dr 2-1100 / Cr Kas; tagihan harus `posted` dulu | Tidak mengubah nilai barang | `ap_payment_service.py:147-148` |
| 8 | Klaim potong bon / ganti rugi | Roll di stok: Cr 1-1300 dan biaya roll turun. Di mitra: Cr 1-1350. Terjual: Cr 4-9200. Debit 2-1150 bila faktur belum dicocokkan, 2-1100 bila sudah | Biaya roll hidup turun, tercatat di riwayat biaya | `makloon_ap_service.py:37-94`; `makloon_claim_service.py:217-235`; `gl_service.py:2487-2540` |
| 9 | Bahan hilang di mitra (SPK batal) | Dr 5-9500 (dalam toleransi) / Dr 1-1260 klaim / Cr 1-1350 | — | `makloon_loss_service.py:1-9`; `gl_service.py:2601-2627` |
| 10 | Jasa tanpa kain (screen) | Ditahan di WIP, diserap kain berikutnya; tak terserap: Dr 5-1200 / Cr 1-1350 | `service_absorption_pending` | `makloon_order_service.py:1155-1156`, `:1378-1383`, `:981-1001`; `gl_service.py:2458-2484` |
| 11 | Rantai berlangkah | Teruskan = terima langkah N lalu kirim lagi; dua jurnal sama nilai | Nilai jasa menumpuk tahap demi tahap | `makloon_order_service.py:1880-1883`; hasil MP-T4a U6 |

Cara lama (`saat_terima`): tagihan langsung `posted`, Dr 1-1350 + PPN / Cr 2-1100 (`gl_service.py:2392-2412`); klaim
selalu ke 4-9200 (`makloon_ap_service.py:3-5`).

### 2.2 Penjelasan akuntansi (bahasa sederhana)

Contoh (angka rekaan): 1.000 kg benang A @ Rp 40.000 = Rp 40 jt dikirim ke penenun; kembali 4.500 yd greige A, jasa
tenun Rp 2.000/yd = Rp 9 jt; greige diteruskan ke pencelup, kembali 4.300 yd jadi A, jasa celup Rp 3.000/yd = Rp 12,9 jt.

| Saat | Nilai barang (persediaan/WIP) | GR/IR jasa | Hutang mitra | Kas |
|---|---|---|---|---|
| Benang dikirim | WIP Rp 40 jt (masih nilai benang) | 0 | 0 | — |
| Greige diterima | Greige Rp 49 jt (Rp 10.889/yd) | +Rp 9 jt | 0 | — |
| Faktur penenun masuk | Tetap Rp 49 jt | −Rp 9 jt | +Rp 9 jt + PPN | — |
| Bayar penenun (hari itu atau 60 hari lagi) | Tetap | — | −Rp 9 jt + PPN | −Rp 9 jt + PPN |
| Greige diteruskan ke pencelup | WIP Rp 49 jt | — | — | — |
| Jadi diterima | Jadi Rp 61,9 jt (Rp 14.395/yd) | +Rp 12,9 jt | — | — |

- **Nilai barang bertambah saat jasanya diterima**, karena saat itulah perusahaan memiliki barang yang lebih bernilai,
  kapan pun dibayarnya.
- **Pembayaran hanya memindah kewajiban**: hutang turun, kas turun. Tempo atau tunai menghasilkan greige bernilai sama
  (Rp 49 jt); yang berbeda hanya tanggal kas keluar.
- Bila nilai menunggu pembayaran, hasilnya salah: greige A dari penenun tempo bernilai Rp 40 jt, greige A yang sama dari
  penenun tunai Rp 49 jt. HPP, margin (N4), dan harga beli komisi (G1 "HPP rata-rata nyata") ikut salah.

Pernyataan pemilik **benar sebagian**: selama kain di mitra, nilai WIP memang masih nilai benang. Alasannya jasa belum
diterima, bukan tempo. Sesudah hasil diterima, nilai sudah bertambah walau belum dibayar. Di sistem, "langsung dibayar"
pun baru bisa sesudah faktur dicocokkan (`ap_payment_service.py:147-148`). Bayar sebelum kerja selesai adalah **uang
muka** (aset terpisah, bukan nilai barang), dan jalurnya belum ada (N9-07).

"**Harus sinkron**" seharusnya berarti:
- (A) **Terima:** persediaan naik = GR/IR jasa naik.
- (B) **Faktur:** GR/IR pindah ke hutang; selisih harga punya jalur jelas, tidak macet.
- (C) **Bayar:** hutang turun = kas turun; uang muka dipotongkan saat faktur.
- (D) **Laporan = buku besar:** Σ WIP per SPK = saldo 1-1350; Σ GR/IR per SPK = saldo 2-1150; Σ sisa tagihan jasa =
  bagian hutang 2-1100.
- (E) **Koreksi** (klaim, susut, batal) menggerakkan nilai barang dan kewajiban bersamaan.

Sudah berjalan: (A), (C) untuk bayar sesudah faktur, dan sebagian (E). Belum: (B), (D), uang muka, dan pagar
pembatalan. Bila maksud pemilik "berapa uang yang sudah keluar per SPK", itu pandangan kas, bukan nilai barang; bisa
ditampilkan berdampingan tanpa mengubah penilaian (usulan §2.5-8).

### 2.3 Cacat dan gap

| ID | Jenis | Kep. | Temuan | Bukti |
|---|---|---|---|---|
| N9-01 | G-CACAT | T | **Tagihan jasa "menunggu faktur" bisa dibatalkan dari Hutang › Tagihan tanpa membalik jurnal GR/IR.** Penjaga makloon hanya untuk `posted`, dan jurnal dibalik hanya bila `posted`, padahal Dr 1-1350 / Cr 2-1150 sudah lahir saat terima. Sesudah dibatal, faktur tidak bisa dicocokkan, sisa GR/IR SPK menetap, baris tidak bisa dikliring, dan hutang tidak pernah lahir. [dibaca, belum diuji] | `backend/routers/vendor_bills.py:799-817` (`:803`, `:807`); `gl_service.py:2381-2391`; `makloon_ap_service.py:113`; `grir_service.py:173` |
| N9-02 | G-BARU | T | **Faktur yang berbeda dari nilai diterima ditolak**, dan tidak ada jalur menaikkan nilai jasa sesudah terima (tidak ada endpoint ubah tarif). Faktur lebih mahal (obat celup nyata, tarif naik) macet di antrean faktur sementara GR/IR menua. Barang PO punya jalur selisih ke `pembelian.selisih_harga`. | `makloon_ap_service.py:121-127`; `backend/routers/makloon_orders.py:153-502`; `gl_service.py:2648-2695` |
| N9-03 | G-DAMPAK | S | **WIP 1-1350 tidak pernah direkonsiliasi.** Rekonsiliasi persediaan hanya membaca `persediaan.persediaan` dan roll fisik + transit, bukan roll `subcon`. 1-1350 dan GR/IR 2-1150 bukan akun kontrol, jadi jurnal manual boleh menyentuhnya. | `gl_service.py:4626`, `:4731-4772`; `gl_mapping_registry.py:30-39`, `:128-129`, `:171-172` (tanpa `control=`); penjaga `gl_service.py:736-761` |
| N9-04 | G-NILAI | S | Batas nilai sisa 95 % tertanam (= 05 A4-1). | `makloon_order_service.py:1393` |
| N9-05 | G-DAMPAK | S | Susut di atas toleransi yang "diterima dengan catatan" atau tidak diklaim diserap ke HPP hasil. Dalam akuntansi, kerugian tidak wajar seharusnya beban. Perlu keputusan. | `makloon_order_service.py:1396`; `makloon_claim_service.py:9-10` |
| N9-06 | G-BARU | S | **Kiriman sebagian ditahan** tanpa roll, stok, dan nilai sampai kiriman akhir; tagihan jasa hanya lahir di penerimaan akhir, jadi faktur per kiriman tak bisa dicocokkan. Kain fisik sudah di gudang sementara buku masih WIP; opname bisa menemukan kain "tak bertuan". | `goods_receipt_close_service.py:337-359`; `makloon_order_service.py:1219-1240`, `:1347-1366` |
| N9-07 | G-BARU | S | Belum ada jalur uang muka ke mitra makloon: bayar hanya untuk tagihan `posted`; pencarian "makloon" di layanan uang muka nihil. | `ap_payment_service.py:147-148`; `backend/services/supplier_advance_service.py` (nihil) |
| N9-08 | G-DAMPAK | R | Tagihan lama `saat_terima` atau tanpa `ap_mode` membukukan klaim ke 4-9200 walau roll masih di stok; nilai roll lama mungkin terlalu tinggi. | `makloon_ap_service.py:3-5`; hasil MP-T4b "CATATAN klaim" |
| N9-09 | G-DAMPAK | R | `service_cost` di ringkasan SPK menjumlah tarif rencana (langkah belum diterima) dengan tarif aktual tanpa pembeda; tidak ada angka "nilai WIP sekarang" per SPK. | `makloon_order_service.py:1712`, `:681` |
| N9-10 | G-DAMPAK | R | Selisih harga benang di faktur PO dibebankan ke akun selisih, tidak menyesuaikan nilai benang yang sedang di mitra. Sah bila dijadikan kebijakan tertulis. | `gl_service.py:2648-2695` |

### 2.4 Peta dampak N9

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Terima, teruskan, catat jasa (`receive_step`, `forward_step`, `record_service_step`) | ikut berubah | Selisih jasa (N9-02); posting per kiriman bila N9-06 = ya | Hitung tangan: hasil + jasa = roll; Σ GR/IR SPK = buku besar |
| Cocokkan faktur (`match_invoice`) | ikut berubah | Toleransi + cabang selisih | Faktur +Rp 200/yd: roll di stok naik, roll terjual ke HPP/selisih |
| Hutang › Tagihan (batal) | ikut berubah | Tolak `awaiting_invoice` jenis `makloon_service` (N9-01) | 409 + pesan; GR/IR tetap |
| Hutang › GR/IR per SPK | ikut berubah | Kolom selisih, umur sejak terima | Kaki tabel = buku besar |
| Rekonsiliasi persediaan, tutup buku, jurnal manual akun kontrol (PK-36) | ikut berubah | Baris WIP makloon; 1-1350 dan 2-1150 jadi akun kontrol (N9-03) | Jurnal manual ke 1-1350 ditolak; Σ roll subcon + jasa tertunda = saldo |
| Klaim, susut di mitra, QC tolak | cukup diverifikasi | Bila N9-05 "ke beban": akun beban susut abnormal | Klaim lama tidak dihitung ulang |
| Uang muka pemasok (E7/VB-4, langkah 10) | ikut berubah | Mitra makloon sebagai pihak uang muka | Potong uang muka saat faktur |
| HPP penjualan, margin N4, komisi harga beli G1, Tanya KN | cukup diverifikasi | Biaya roll bisa berubah sesudah faktur | SO sesudah koreksi memakai biaya baru |
| Landed cost ke roll di mitra; antar-PT; konsolidasi | cukup diverifikasi | Akun sama per PT | Tetap ke 1-1350; konsolidasi tanpa selisih |
| Visibilitas nominal (07, langkah 5) | ikut berubah | Kolom "nilai WIP", "selisih", "sudah dibayar" didaftarkan ke redaktor | Peran tanpa kelompok "pokok/hutang" melihat "Rp ••••" |
| Rincian SPK (HPP berjenjang) | ikut berubah | Blok "Nilai & uang" per langkah (§2.5-8) | Potret 1280/390 |

### 2.5 Usulan N9 (pakai yang ada; izin + pengaturan, tanpa nama peran)

1. **Pagar batal (N9-01).** Tolak pembatalan tagihan `makloon_service` berstatus `awaiting_invoice`, dengan pola pesan
   W2-004 (`vendor_bills.py:803-806`): "Koreksi lewat SPK (klaim potong bon)". Kueri data lama di §2.6.
2. **Selisih harga jasa (N9-02).** Saat mencocokkan faktur, selisih ≤ `makloon.toleransi_selisih_faktur` (Rp atau %, per
   PT, bertanggal) diterima otomatis. Selisih lebih besar diputus pemegang izin baru `makloon_order.invoice_variance`
   (empat mata mengikuti paket "longgar" langkah 3b). Pembagiannya memakai `claim_split` (`makloon_ap_service.py:37-73`)
   dengan arah dibalik: porsi roll di stok ke 1-1300 dan biaya roll naik, porsi di mitra ke 1-1350, porsi yang sudah keluar
   ke akun pemetaan baru `makloon.selisih_harga_jasa`.
3. **Rekonsiliasi WIP (N9-03).** Fungsi kembar `inventory_reconciliation` untuk 1-1350: Σ nilai roll `subcon` milik PT +
   Σ `service_absorption_pending` SPK dibandingkan saldo buku besar; masuk butir tutup buku. `makloon.wip_subcon` dan
   `pembelian.gr_ir` diberi `control=` (ledger baru "wip_makloon" dan "gr_ir" di `CONTROL_LEDGERS`). Pengaturan
   `gl.jurnal_manual_akun_kontrol` tetap berlaku.
4. **0,95 → pengaturan** `makloon.batas_nilai_sisa_pct` (PT, bawaan 95), dikerjakan bersama batch 4a.
5. **Susut abnormal (N9-05).** Pengaturan `makloon.susut_di_atas_toleransi` = `ke_hpp` (bawaan = perilaku sekarang) |
   `ke_beban` (akun pemetaan `makloon.beban_susut_abnormal`). Toleransi tetap dari kontrak, lalu
   `makloon.variance_tolerance_pct` (`config_catalog_ops.py:387`).
6. **Kiriman sebagian (N9-06).** Pengaturan `makloon.posting_kiriman_sebagian` = `ditahan` (sekarang) | `per_kiriman`.
   Pada `per_kiriman`: roll lahir, WIP dikeluarkan proporsional terhadap qty kirim, tagihan jasa per kiriman, dan kiriman
   akhir menyelesaikan sisa.
7. **Uang muka mitra (N9-07).** Masuk paket uang muka E7 + VB-4 (langkah 10); pihaknya `makloons`, dipotong saat faktur.
8. **Pandangan kas per SPK.** Di rincian SPK, per langkah: nilai bahan, jasa diterima, sudah difakturkan, sudah dibayar
   (`amount_paid` tagihan sudah dikirim `makloon_order_detail`, `makloon_order_service.py:2159-2160`), sisa hutang.
   Ini menjawab tempo vs tunai tanpa mengubah penilaian.

### 2.6 Catatan jalur uang, ukuran, dan kueri N9

- Jurnal baru lewat pintu tahan-gagal `posting_registry.durable_makloon_step` (`posting_registry.py:154-190`) dan
  terdaftar di `KINDS` (penjaga INV-POST-01). Periode dicek `periksa_periode_dokumen_409` (`makloon_ap_service.py:129`).
- Akun baru `makloon.selisih_harga_jasa` dan `makloon.beban_susut_abnormal` = titik henti H4 (STOP & ASK,
  `docs/blueprint/00_ATURAN_EKSEKUSI.md` §6). SPK/tagihan lama tidak dihitung ulang; keputusan dipotret di tagihan
  seperti `ap_mode` (`makloon_order_service.py:1358`).
- Kueri cek data (baca saja, data acuan + VPS):
  - (1) `vendor_bills` `bill_type: "makloon_service"`, `status: "cancelled"`, `ap_mode: "saat_faktur"` yang punya jurnal
    `subcon_service` tanpa `subcon_service_invoice`;
  - (2) saldo 1-1350 per PT vs Σ `length_remaining × unit_cost` roll `status: "subcon"` + Σ `service_absorption_pending`.
- Ukuran: N9-01 S · N9-04 S · N9-03 M · N9-02 M · N9-05 S–M · N9-06 L · N9-07 ikut langkah 10 · §2.5-8 S.

### 2.7 Pertanyaan pemilik N9

- **N9-Q1.** Setuju nilai kain bertambah **saat hasil jasa diterima**, sama untuk mitra tempo maupun tunai? Pembayaran
  hanya mengurangi hutang. Contoh: greige dari penenun tempo 60 hari tetap Rp 49 jt, bukan Rp 40 jt.
- **N9-Q2.** Faktur mitra lebih mahal dari kontrak (Rp 2.200/yd, kontrak Rp 2.000): (a) tetap ditolak sampai tarif
  diubah (sekarang); (b) selisih menambah nilai kain yang masih ada, bagian yang terjual masuk "selisih harga jasa";
  atau (c) semua selisih ke beban? Berapa toleransi yang diterima otomatis?
- **N9-Q3.** Ada mitra yang dibayar **di muka** (sebelum kain kembali)? Bila ada, dicatat uang muka lalu dipotong saat
  faktur?
- **N9-Q4.** Kiriman sebagian (2.000 dari 4.500 yd sudah kembali): langsung jadi stok yang bisa dijual dan ditagih per
  kiriman, atau tetap ditahan sampai kiriman terakhir?
- **N9-Q5.** Susut di atas toleransi yang tidak diklaim (toleransi 3 %, susut 8 %, sisa 5 %): masuk nilai kain (HPP
  naik) atau beban kerugian?
- **N9-Q6.** Batas nilai barang sisa 95 % dijadikan pengaturan dengan bawaan 95?
- **N9-Q7.** Selisih harga benang di faktur PO saat benangnya sudah di mitra: tetap ke akun selisih (sekarang) atau
  ditambahkan ke nilai kain?

## 3. N10 — Pemantauan dan pembaruan status WIP, termasuk rantai

### 3.1 Keadaan sekarang

**Status SPK** `draft · in_process · partially_received · completed · cancelled` (`makloon_order_service.py:47-48`)
bergeser bolak-balik: kirim langkah apa pun → `in_process` (`:920`); terima langkah tengah → `partially_received`
(`:1697-1698`); semua diterima tetapi klaim belum diputus → tetap "Sebagian" dengan `completion_hold` (`:1678-1693`).
Langkah: `pending → issued → received` (+ `awaiting_return`); aksi yang sah dihitung server (`:2140-2155`).

**Yang mengubah status** — semuanya aksi manual pemegang izin (`backend/routers/makloon_orders.py`):
- kirim `makloon_order.issue` (`:248-250`); teruskan `makloon_order.forward` (`:153-156`);
- terima langsung atau lewat Kedatangan `makloon_order.receive` (`:282-284`; `goods_receipt_close_service.py:360-365`);
  catat jasa (`:321-330`);
- klaim/QC `makloon_order.claim` dan `.claim_approve` (`:342-400`); batal/kembalikan bahan `makloon_order.cancel`
  (`:402-404`, `:502-506`).

Gate RFID hanya memvalidasi roll keluar ke mitra, tidak mengubah status (`gate_doc_movements.py:25-44`). Kiriman sebagian
hanya tercatat di riwayat (`goods_receipt_close_service.py:345-348`).

**Visibilitas:**
- daftar Order Makloon: batang "x/y langkah diterima" + "est. hasil" (`MakloonOrdersView.jsx:160-172`, `:166`);
- Meja MD (`work_desk_service.py:940`): antrean `makloon_jalan` (`:1044-1063`) dan `makloon_faktur` (`:1065-1083`);
- skor mitra: yield realisasi (`makloon_service.py:22-62`);
- "barang akan datang" memuat hasil akhir SPK berjalan (`stock_figures.py:443-461`);
- notifikasi hanya saat klaim terbuka (`makloon_order_service.py:1563-1564`; `makloon_claim_service.py:81-97`).

**Rantai:** satu SPK berlangkah banyak sudah tersambung lewat teruskan (MP-T4a). SPK terpisah hanya terhubung lewat
silsilah lot (`makloon_order_service.py:1405-1407`).

### 3.2 Cacat dan gap

| ID | Jenis | Kep. | Temuan | Bukti |
|---|---|---|---|---|
| N10-01 | G-CACAT | S | **Estimasi hasil akhir tidak ikut diperbarui.** Sesudah langkah N diterima, hanya langkah N+1 yang dihitung ulang; langkah N+2 dst. tetap angka saat SPK dibuat. `forecast.expected_finished_qty` hanya ditulis saat dibuat, padahal dipakai daftar. Contoh: SPK 3 langkah, hasil tenun kurang 8 % → estimasi jadi di daftar dan "akan datang" tetap angka awal sampai langkah 2 diterima. | `makloon_order_service.py:945-978` (`:952`), `:673-674`; `MakloonOrdersView.jsx:166`; `stock_figures.py:453` |
| N10-02 | G-CACAT | S | **SPK "Sebagian" hilang dari "barang akan datang".** Filter hanya `in_process`, padahal SPK rantai menjadi `partially_received` begitu langkah tengah diterima, sampai langkah berikut dikirim. ETA membaca `expected_date`/`due_date` yang tidak pernah diisi SPK (tidak ada di `makloon_order_service.py`). | `stock_figures.py:346`, `:443-461`; `makloon_order_service.py:1697-1698` |
| N10-03 | G-BARU | T | **Tidak ada tenggat per langkah dan peringatan terlambat.** Lead time ada di mitra dan kontrak, tetapi tidak dibaca SPK. Docstring skor mitra menyebut "on-time" tanpa menghitungnya. | `backend/schemas_makloon.py:40`; `contract_service.py:227`; `makloon_service.py:23`, `:45-60` |
| N10-04 | G-DAMPAK | S | Antrean `makloon_jalan`: umur dari `issued_at` SPK yang tidak ada (jatuh ke `created_at`, bukan saat langkah berjalan dikirim); nilai = biaya jasa rencana, bukan nilai bahan di mitra. Kedua antrean makloon tidak ada di `QUEUE_PERMISSIONS`, jadi tampil untuk semua pemegang meja MD; meja dirakit dari kategori peran (= 06-D1). | `work_desk_service.py:1059-1060`, `:1063`, `:1083`; `makloon_order_service.py:909`; `role_desk_service.py:18-31` |
| N10-05 | G-BARU | S | Rantai lintas SPK (SPK tenun lalu SPK celup) tanpa penghubung induk/rantai (pencarian `parent_mko`/`chain_id` nihil); tidak ada satu tampilan "benang A sampai jadi A". | `makloon_order_service.py:656-697` (dokumen SPK) |
| N10-06 | G-BARU | S | Progres di tengah proses ("60 % sudah ditenun", "janji kirim mundur ke tgl 12") tidak bisa dicatat; hanya ada kiriman sebagian yang ditahan (N9-06). | `goods_receipt_close_service.py:337-359` |
| N10-07 | G-DAMPAK | R | Yield realisasi skor mitra menjumlah qty beda satuan (kg + yard) dalam satu rasio. | `makloon_service.py:35-43` |

### 3.3 Peta dampak N10

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| `_reestimate_next` + `forecast` | ikut berubah | Hitung ulang beruntun sampai langkah terakhir | SPK 3 langkah, langkah 1 −8 % → estimasi jadi turun |
| "Barang akan datang" / Ketersediaan / ATP | ikut berubah | Sertakan `partially_received`; ETA = tenggat langkah terakhir | SPK yang langkah 1-nya diterima tetap muncul |
| Meja MD + `QUEUE_PERMISSIONS` | ikut berubah | Izin per antrean; antrean "Makloon terlambat" | Peran kustom tanpa `makloon_order.view` tidak melihat |
| Notifikasi, ringkasan harian | ikut berubah | Penerima = pemegang izin, bukan peran | H-n dan lewat tenggat |
| Skor mitra (360 Mitra Makloon) | ikut berubah | Tepat waktu + yield per satuan | Rasio per satuan |
| Pesanan Khusus dari makloon; HP 390 px; Tanya KN (`ai_tools` makloon_status) | cukup diverifikasi | ETA/kolom posisi dibaca | `special_order_phase2.mark_ready_if_all_received` tidak berubah; potret 390 |
| Nominal (07) | ikut berubah | Nilai antrean didaftarkan ke kelompok "pokok/hutang" | "Rp ••••" |

### 3.4 Usulan N10

1. **Tenggat langkah**, dihitung saat kirim: tanggal kirim + lead time (langkah > kontrak > mitra > pengaturan
   `makloon.lead_time_bawaan_hari`, PT). Disimpan di langkah; diubah dengan alasan oleh pemegang izin
   `makloon_order.update_due`. Peringatan `makloon.peringatan_sebelum_tenggat_hari` sebelum tenggat; lewat tenggat →
   antrean "Makloon terlambat"; notifikasi ke pemegang izin `makloon_order.receive` di PT itu.
2. **Posisi rantai sebagai label server**, satu fungsi untuk daftar, meja, HP, dan Tanya KN. Contoh: "Di Mitra Celup X ·
   langkah 2/3 · 6 hari · tenggat 12 Des", "Di gudang, menunggu dikirim ke Mitra Y", "QC hasil akhir", "Menunggu faktur",
   "Klaim belum diputus".
3. **Hitung ulang beruntun** (N10-01); "akan datang" mencakup `partially_received` (N10-02); umur antrean dari
   `steps[].issued_at` langkah berjalan.
4. **Catatan progres mitra** tanpa jurnal (qty selesai, janji baru, foto) yang memperbarui ETA.
5. **Rantai lintas SPK**: `chain_ref` diisi saat SPK dibuat dari hasil SPK lain atau dari rencana rute; tampilan "Rantai"
   memakai silsilah lot yang ada.
6. Antrean makloon masuk `QUEUE_PERMISSIONS` (`makloon_jalan` ← `makloon_order.view`; `makloon_faktur` ← `vendor_bill.view`
   atau `makloon_order.view`); meja dirakit dari izin mengikuti 06-D1.

Jalur uang: tidak ada jurnal; hanya kolom nilai wajib ke redaktor nominal. Ukuran: (3) S · (1)+(2) M · (4) S · (5) M ·
(6) ikut 3c/3e.

### 3.5 Pertanyaan pemilik N10

- **N10-Q1.** Tenggat dari lead time kontrak/mitra (contoh: celup 10 hari)? Peringatan berapa hari sebelumnya, dan untuk
  pemegang izin apa?
- **N10-Q2.** Perlu laporan progres di tengah jalan ("60 % selesai", janji kirim baru)? Siapa yang mengetik: MD, admin
  gudang, atau mitra lewat tautan?
- **N10-Q3.** Rantai panjang lebih sering satu SPK berlangkah banyak (benang → jadi) atau SPK terpisah per tahap? Bila
  terpisah, perlu satu tampilan "rantai" yang menggabungkan?

## 4. N11 — Logika rantai benang A → greige A → PFD/PFP A → jadi A

### 4.1 Keadaan sekarang

- **Master Tahapan Proses** (`domain_registry.py:428-481`): benang → yarn; tenun/rajut yarn → grey; pfp grey → pfp; pfd
  grey → pfd; celup pfd → finished; printing pfp → finished; screen pfp → pfp (tidak mengubah kain).
- **Rute** (`product_route_service.py:76-187`): R4 tahap bersambung (`:139-142`); R6 tahap bahan/hasil (`:143-153`); R5
  akhir = tahap artikel (`:182-185`); R7 mitra mengerjakan proses (`:154-165`); R8 kontrak cocok (`:166-178`); R9 BOM
  produksi sendiri aktif (`:129-137`).
- **SPK:** hasil N = bahan N+1 (`makloon_order_service.py:446-453`); tahap dicek (`:454-456` → `:301-316`); rute hanya
  dicek **jenis jalurnya** (makloon vs beli) (`:640-649`; `restock_source_service.py:43-80`).
- **Penghubung lintas tahap yang sudah ada:** kain dasar `base_fabric_template_id` pada artikel dan varian
  (`schemas.py:244`; `base_fabric.py:6-24`), dipakai gerbang R&D dan rute R&D (`product_route_service.py:543-549`);
  silsilah lot sesudah kejadian (`makloon_order_service.py:1405-1407`).

### 4.2 Cacat dan gap

| ID | Jenis | Kep. | Temuan | Bukti |
|---|---|---|---|---|
| N11-01 | G-BARU | T | **Identitas "A" tidak ditegakkan.** Aturan rute hanya membandingkan **tahap**: bahan langkah 1 boleh greige artikel mana pun; hasil langkah n dan bahan langkah n+1 boleh produk berbeda asal tahapnya sama; hasil langkah terakhir hanya dicek tahapnya, bukan milik artikel ini; kain dasar tidak dibaca `validate`. `plan_makloon` diam-diam memakai hasil langkah n sebagai bahan n+1, sehingga rute tersimpan dan rencana bisa berbeda. | `product_route_service.py:139-153`, `:182-185`, `:494-503`; `base_fabric.py:6` |
| N11-02 | G-DAMPAK | S | **SPK tidak wajib mengikuti rute utama.** Yang dicek hanya "jalur makloon diizinkan rute"; bahan, mitra, dan tahap SPK boleh berbeda tanpa alasan. Artikel tanpa rute jatuh ke jalur lama tanpa penegakan. Pembuat rute awal belum dijalankan di data nyata (H3). | `restock_source_service.py:55-80` (`:56-59`); `docs/blueprint/STATUS.md:112` |
| N11-03 | G-CACAT | S | Produk tanpa `stage` lolos pemeriksaan tahap SPK ("Produk lama tanpa tahap tercatat tidak ditolak"). | `makloon_order_service.py:302-303`, `:311` |
| N11-04 | G-NILAI | R | `makloon.contract_mode` bawaan `warn`: SPK tanpa kontrak hanya diberi peringatan, sehingga tarif dan susut jatuh ke isian manual atau kebijakan global — salah satu sumber "asal". | `config_catalog_ops.py:447-459`; `makloon_order_service.py:472-480` |

### 4.3 Peta dampak N11

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Rute Produk (validate, step_options, suggest, pembuat rute awal) | ikut berubah | Aturan R11/R12 (§4.4); saran memakai kain dasar | Rute jadi A dengan greige B → 400 |
| Wizard SPK, `create_makloon_order`, `plan_makloon` | ikut berubah | Cek terhadap rute utama sesuai pengaturan; menyimpang = alasan + izin | SPK greige B → jadi A: 400, atau 200 + alasan tercatat |
| PR makloon, Pesanan Khusus, R&D (MP-T3), restock | cukup diverifikasi | Semua jalur pembuat SPK lewat fungsi yang sama | Uji MP-T3 tetap lulus |
| Master Produk (tahap, kain dasar) | ikut berubah | Tahap wajib bagi produk yang dipakai SPK; layar data lengkap | Kueri produk tanpa tahap / tanpa kain dasar |
| Silsilah lot, label posisi (N10) | cukup diverifikasi | — | — |
| Estimasi N12 | ikut berubah | Rantai artikel jadi kunci tabel hasil | §5 |

### 4.4 Usulan N11

1. **"A" didefinisikan lewat kain dasar.** Artikel tahap lanjut menunjuk artikel tahap sebelumnya lewat
   `base_fabric_template_id`: jadi A → PFP/PFD A → greige A → benang A. Kolomnya sudah ada di template dan varian, dan
   sudah dipakai R&D. Aturan baru:
   - **R11:** bahan langkah n+1 = hasil langkah n (produk sama), kecuali langkah tanpa ubah kain;
   - **R12:** artikel bahan tiap langkah = kain dasar artikel hasil, bila kain dasar diisi.
2. **Penegakan bertingkat.** Pengaturan `makloon.spk_wajib_ikut_rute` = `off` | `warn` | `block` (PT, bertanggal),
   bawaan `warn` dulu supaya data hari ini tidak langsung tertolak. SPK yang menyimpang dari rute utama (bahan, tahap,
   mitra) butuh alasan; pada `block` juga butuh izin baru `makloon_order.deviate_route`. Penyimpangan dipotret di SPK dan
   tampil di antrean "SPK menyimpang rute".
3. **Data dulu.** Kueri produk aktif tanpa `stage`, artikel jadi tanpa kain dasar, dan artikel tanpa rute; lalu pembuat
   rute awal `--dry-run` (H3) sebelum `block` dinyalakan. Produk tanpa tahap ditolak bila
   `makloon.tolak_produk_tanpa_tahap` menyala.
4. Kontrak wajib (`makloon.contract_mode=block`) cukup keputusan pemilik di Pusat Pengaturan, tanpa kode.

Jalur uang: tidak langsung; rantai yang benar menjamin HPP menumpuk di artikel yang benar. Ukuran: (1) M · (2) M · (3)
S + data.

### 4.5 Pertanyaan pemilik N11

- **N11-Q1.** "A" yang sama artinya: (a) satu keluarga lewat kain dasar ("Jadi Lurik Merah" ← "PFD Lurik" ← "Greige
  Lurik" ← "Benang 30s"), atau (b) satu artikel dengan varian per tahap? Usul pelaksana: (a), karena sudah ada di master.
- **N11-Q2.** Satu greige boleh menjadi beberapa artikel jadi (greige Lurik → jadi Merah, jadi Biru)? Satu artikel jadi
  boleh punya dua greige pengganti?
- **N11-Q3.** SPK yang menyimpang dari rute (greige B dipakai karena greige A habis): dilarang, atau boleh dengan alasan
  + izin khusus?
- **N11-Q4.** Produk lama tanpa tahap atau kain dasar: dilengkapi dulu sebelum aturan dinyalakan? Siapa yang mengisi?

## 5. N12 — Estimasi: dari benang A / greige A, berapa jadi A?

### 5.1 Keadaan sekarang

| Sumber data hasil | Isi | Tanggal berlaku | Bukti |
|---|---|---|---|
| Resep proses | `yield_factor`, `waste_pct`, `byproduct_pct` | tidak | `schemas_makloon.py:46-63` |
| Kontrak mitra | `shrinkage_pct`, `yield_factor`, `byproduct_pct`, `tolerance_pct`, `lead_time_days` | `valid_from` / `valid_to` | `contract_service.py:222-230`, `:261-269`, `:362-364` |
| Pengaturan global | `makloon.default_shrinkage_pct` | — | `config_catalog_ops.py:461-469` |
| Produk | GSM + lebar untuk kg ↔ yard | — | `makloon_calc_service.py:107-150` |

- Prioritas susut tertanam di kode: langkah > kontrak > resep > global (`makloon_order_service.py:483-491`). Rute tidak
  menyimpan angka hasil; langkahnya hanya merujuk resep/kontrak (MP-T1 spesifikasi "Data").
- **Mesin maju** per langkah `estimate_output` (GSM, override yield, satuan sama, atau "tidak bisa";
  `makloon_calc_service.py:26-178`), dipakai saat SPK dibuat dan dihitung ulang. **Mesin mundur** `plan_makloon` +
  `_step_factor` (`product_route_service.py:444-523`) lewat `GET /makloon-orders/plan-from-route`, yang butuh izin
  `makloon_order.create` (`routers/makloon_orders.py:137-143`). **Realisasi** yield per mitra (`makloon_service.py:22-62`).
- **Proyeksi:** "akan datang" memuat hasil akhir SPK `in_process`, tidak masuk ATP (`stock_figures.py:443-461`); ATP
  hanya PO (`roll_service.py:378-399`); bahan di mitra tercatat `subcon_qty` (`roll_service.py:223-225`).

### 5.2 Cacat dan gap

| ID | Jenis | Kep. | Temuan | Bukti |
|---|---|---|---|---|
| N12-01 | G-BARU | T | **Belum ada "dari stok saya → berapa jadi"**: yang ada hanya rencana mundur dari target, di balik izin membuat SPK. Tidak ada pencarian "greige A bisa menjadi artikel jadi apa saja". | `routers/makloon_orders.py:137-143`; `product_route_service.py:464-523` |
| N12-02 | G-CACAT | S | **Dua rumus tidak sepakat.** Rencana mundur memakai yield × (1 − susut) resep atau susut kontrak **tanpa konversi satuan**; tanpa resep, benang (kg) → greige (yard) berfaktor 1, jadi 4.500 yd greige "butuh 4.500 kg benang". Estimasi maju SPK memakai GSM dan lebar, sehingga qty bahan dari rute bisa jauh dari estimasi yang tersimpan di SPK. | `product_route_service.py:444-461`, `:509-511`; `makloon_calc_service.py:107-150` |
| N12-03 | G-NILAI | S | Angka hasil per langkah tidak punya satu tempat bertanggal: resep tanpa tanggal berlaku, prioritas tertanam, realisasi tidak dipakai sebagai acuan. | `schemas_makloon.py:46-63`; `makloon_order_service.py:483-491` |
| N12-04 | G-DAMPAK | S | Proyeksi stok + WIP belum lengkap: hanya hasil akhir SPK `in_process` (N10-02), estimasinya basi (N10-01), dan bahan di mitra serta PO benang terbuka tidak diterjemahkan ke "jadi A". | `stock_figures.py:346`, `:443-461` |
| N12-05 | G-DAMPAK | R | Realisasi bercampur satuan (= N10-07), belum layak dijadikan acuan. | `makloon_service.py:35-43` |

### 5.3 Data dan pengaturan yang dibutuhkan

| Data | Bentuk usulan | Catatan |
|---|---|---|
| Hasil per langkah | Tabel "Hasil Proses" per (PT, tahap, artikel bahan atau kain dasar, mitra opsional): susut %, sisa %, yield override, tanggal mulai/sampai | Satu tempat; kontrak tetap boleh menimpa per mitra |
| Konversi kg ↔ yard | GSM dan lebar produk (sudah ada) | Kueri benang/greige tanpa GSM/lebar |
| Sumber yang dipakai | `makloon.sumber_hasil_estimasi` = urutan (`kontrak`, `tabel`, `realisasi`, `global`) | Menggantikan urutan tertanam `:483-491` |
| Realisasi | `makloon.realisasi_jendela_bulan` (bawaan 6), dihitung per satuan | Sekaligus memperbaiki N10-07 |
| Izin | `makloon_estimate.view` "Lihat perkiraan hasil" | Terpisah dari `makloon_order.create` |

### 5.4 Usulan N12

1. **Satu mesin maju/mundur:** `plan_makloon` memanggil `estimate_output` per langkah, sehingga GSM dan konversi satuan
   berlaku; faktor mundur = kebalikan hasil maju (N12-02).
2. **Layar "Perkiraan Hasil"** (Produksi/Makloon, baca saja, izin `makloon_estimate.view`). Pengguna memilih bahan
   (benang A / greige A / PFP A) dan qty; bawaan qty = tersedia + di mitra + PO terbuka, dengan rincian. Sistem mencari
   artikel jadi yang rute utamanya memakai bahan itu lewat kain dasar (N11), lalu menampilkan per langkah: qty masuk,
   susut, hasil, satuan, dan **sumber angka** (kontrak/tabel/realisasi). Arah balik juga tersedia: target jadi →
   kebutuhan bahan. Contoh: 1.000 kg benang A, greige GSM 120 lebar 1,5 m (≈ 0,165 kg/yd) → susut tenun 3 % → 970 kg ≈
   5.893 yd greige → susut celup 4 % (GSM sama) ≈ 5.658 yd jadi A.
3. **Proyeksi stok jadi A** = stok jadi + hasil SPK berjalan (estimasi beruntun, N10-01) + konversi bahan di mitra dan
   stok bahan menurut rute. Ditampilkan terpisah dari ATP; ATP tetap hanya memakai yang pasti, sesuai keputusan horizon.
4. Tanya KN memakai fungsi yang sama, tidak membuat rumus kedua.

Jalur uang: tidak ada jurnal; bila layar menampilkan HPP perkiraan (Rp), kolom itu masuk kelompok nominal "pokok".
Ukuran: (1) S–M · tabel hasil + pengaturan M · (2) M · (3) M.

### 5.5 Pertanyaan pemilik N12

- **N12-Q1.** Angka susut per tahap diambil dari: (a) kontrak tiap mitra, (b) satu tabel per tahap/artikel, atau (c)
  rata-rata hasil nyata 6 bulan? Usul: (b) dasar, (a) menimpa per mitra, (c) tampil sebagai pembanding.
- **N12-Q2.** Perkiraan memakai stok tersedia saja, atau juga kain yang sedang di mitra dan PO benang yang belum datang?
- **N12-Q3.** Benang (kg) → greige (yard): GSM dan lebar setiap greige sudah benar di master? Atau ada angka "yard per kg"
  per artikel yang biasa dipakai?
- **N12-Q4.** Perkiraan perlu menampilkan HPP per yard jadi (Rp)? Siapa yang boleh melihatnya (izin nominal "pokok")?

## 6. Tabel gabungan

| ID | N | Jenis | Kep. | Ringkas | Ukuran | Paket |
|---|---|---|---|---|---|---|
| N9-01 | N9 | G-CACAT | T | Batal tagihan "menunggu faktur" tanpa membalik GR/IR | S | MK-0 |
| N9-02 | N9 | G-BARU | T | Faktur ≠ nilai diterima macet; tidak ada selisih harga jasa | M | MK-2 |
| N9-03 | N9 | G-DAMPAK | S | WIP 1-1350 tanpa rekonsiliasi; 1-1350 dan 2-1150 bukan akun kontrol | M | MK-1 |
| N9-04 | N9 | G-NILAI | S | 0,95 tertanam (= 05 A4-1) | S | 4a |
| N9-05 | N9 | G-DAMPAK | S | Susut abnormal masuk HPP | S–M | MK-2 |
| N9-06 | N9 | G-BARU | S | Kiriman sebagian ditahan tanpa stok/nilai/faktur | L | MK-2 |
| N9-07 | N9 | G-BARU | S | Uang muka mitra makloon | M | langkah 10 |
| N9-08 | N9 | G-DAMPAK | R | Klaim cara lama ke pendapatan walau roll di stok | S (kueri) | MK-1 |
| N9-09 | N9 | G-DAMPAK | R | Biaya SPK mencampur rencana/aktual; tidak ada nilai WIP sekarang | S | MK-1 |
| N9-10 | N9 | G-DAMPAK | R | Selisih harga benang tidak ke nilai kain di mitra | — (keputusan) | MK-2 |
| N10-01 | N10 | G-CACAT | S | Estimasi hasil akhir tidak beruntun; `forecast` basi | S | MK-0 |
| N10-02 | N10 | G-CACAT | S | SPK `partially_received` hilang dari "akan datang"; ETA kosong | S | MK-0 |
| N10-03 | N10 | G-BARU | T | Tidak ada tenggat dan peringatan terlambat | M | MK-4 |
| N10-04 | N10 | G-DAMPAK | S | Umur/nilai antrean salah; antrean tanpa izin (= 06-D1) | S | MK-4 |
| N10-05 | N10 | G-BARU | S | Rantai lintas SPK tidak tersambung | M | MK-4 |
| N10-06 | N10 | G-BARU | S | Progres tengah proses tidak tercatat | S | MK-4 |
| N10-07 | N10 | G-DAMPAK | R | Yield skor mitra campur satuan | S | MK-5 |
| N11-01 | N11 | G-BARU | T | Identitas artikel "A" tidak ditegakkan | M | MK-3 |
| N11-02 | N11 | G-DAMPAK | S | SPK tidak wajib ikut rute utama | M | MK-3 |
| N11-03 | N11 | G-CACAT | S | Produk tanpa tahap lolos | S | MK-3 |
| N11-04 | N11 | G-NILAI | R | Kontrak wajib bawaan "peringatan" | — (pengaturan) | langkah 0 |
| N12-01 | N12 | G-BARU | T | Tidak ada perkiraan "dari stok saya" | M | MK-5 |
| N12-02 | N12 | G-CACAT | S | Rumus mundur tanpa konversi satuan | S–M | MK-0 |
| N12-03 | N12 | G-NILAI | S | Angka hasil tanpa satu tempat bertanggal | M | MK-5 |
| N12-04 | N12 | G-DAMPAK | S | Proyeksi stok + WIP tidak lengkap | M | MK-5 |
| N12-05 | N12 | G-DAMPAK | R | Realisasi campur satuan | S | MK-5 |

| Jenis | Jumlah | T | S | R |
|---|---|---|---|---|
| G-CACAT | 5 | 1 | 4 | 0 |
| G-BARU | 9 | 5 | 4 | 0 |
| G-DAMPAK | 9 | 0 | 5 | 4 |
| G-NILAI | 3 | 0 | 2 | 1 |
| G-IZIN | 0 | 0 | 0 | 0 |
| **Total** | **26** | **6** | **15** | **5** |

Izin muncul di usulan, bukan sebagai temuan: `makloon_order.invoice_variance`, `makloon_order.update_due`,
`makloon_order.deviate_route`, `makloon_estimate.view`, dan antrean makloon di `QUEUE_PERMISSIONS`. Semuanya izin; tidak
ada nama peran.

## 7. Usulan pecahan paket dan tempatnya di urutan `00_RINGKASAN_GAP.md` §(d)

| Paket | Isi | Bergantung | Tempat di §(d) | Alasan |
|---|---|---|---|---|
| — (tanpa kode) | N9-Q1…Q7, N10-Q1…Q3, N11-Q1…Q4, N12-Q1…Q4; kueri §2.6 dan §4.4-3; pilih `makloon.contract_mode` (N11-04); pembuat rute awal `--dry-run` (H3) | — | **Langkah 0**, butir baru (9) | Jawaban N9-Q1/Q2 menentukan bentuk MK-2; data tahap dan kain dasar menentukan MK-3. |
| **MK-0** Perbaikan cepat makloon | N9-01 (pagar batal), N10-01 (estimasi beruntun + `forecast`), N10-02 (`partially_received` + ETA), N12-02 (rumus mundur memakai GSM) | — | **Langkah 1** (perbaikan cepat cacat berjalan) | GR/IR macet dan angka "akan datang" yang salah terjadi setiap hari; perbaikannya kecil dan tanpa keputusan. |
| 0,95 → pengaturan | N9-04 | 4c | **Langkah 4a** (batch nilai tertanam) | Sudah tercatat di 05 A4-1; ikut batch yang sama. |
| Uang muka mitra makloon | N9-07 | 9 | **Langkah 10** (E7 + VB-4 + F8), peta dampaknya ditambah mitra makloon | Satu dokumen uang muka (konflik 2, 00 §c0). |
| **MK-1** Rekonsiliasi WIP makloon | N9-03 (rekonsiliasi + akun kontrol 1-1350/2-1150), N9-08 (kueri + laporan), N9-09 (nilai WIP sekarang per SPK) | 4a, 5 (kolom nominal) | **Langkah 11** (butir tutup buku) | Butir tutup buku dikerjakan sekali di langkah 11; bendera akun kontrol mengubah jurnal manual, jadi diuji bersama tutup buku. |
| **MK-2** Faktur & selisih jasa makloon | N9-02, N9-05, N9-06, N9-10 (sesuai jawaban) | 3b (empat mata), 4c/4d (kunci bertanggal), 5, MK-1, jawaban N9-Q2/Q4/Q5/Q7 | **Langkah 11b baru**, sesudah 11 | Jalur uang; akun baru = H4; butuh rekonsiliasi MK-1 untuk membuktikan Σ = buku besar. |
| **MK-3** Rantai artikel teratur | N11-01…03 (R11/R12, `makloon.spk_wajib_ikut_rute`, izin menyimpang, tolak produk tanpa tahap) | 3a (gerbang izin), 4c, jawaban N11-Q1…Q4, data langkah 0 | **Langkah 8b baru**, sejajar langkah 9 | Bukan jalur uang; cukup fondasi izin dan pengaturan; prasyarat MK-5. |
| **MK-4** Pemantauan makloon | N10-03…06 (tenggat, peringatan, label posisi, catatan progres, rantai lintas SPK, `QUEUE_PERMISSIONS`) | 3c/3e (meja dari izin), 4d (tanggal), 5 | **Sejajar langkah 13/14** | Bukan jalur uang; meja harus sudah dirakit dari izin supaya antrean baru tidak menambah asumsi peran. |
| **MK-5** Perkiraan hasil | N12-01, N12-03…05, N10-07 | MK-3, MK-4 (ETA), 4d, 5 | **Sesudah langkah 14, sejajar 15** | Rantai "A" dan tabel hasil bertanggal harus ada dulu; kalau tidak, perkiraan menghitung dari rantai yang bisa "asal". |

Syarat §(d) berlaku untuk setiap paket: peta dampak (§2.4, §3.3, §4.3, §5 untuk MK-5); wewenang dari izin; kunci baru
mengikuti konvensi langkah 4; kolom uang terdaftar di redaktor nominal sesudah langkah 5.

## 8. Pertanyaan pemilik yang paling menentukan

1. **N9-Q1:** nilai kain bertambah saat jasa **diterima**, sama untuk tempo dan tunai? Pembayaran hanya mengurangi hutang.
2. **N9-Q2:** faktur mitra lebih mahal dari kontrak: ditolak (sekarang), menambah nilai kain yang masih ada, atau beban?
   Berapa toleransinya?
3. **N11-Q1:** "A" yang sama = keluarga lewat **kain dasar** (jadi ← PFD/PFP ← greige ← benang)?
4. **N11-Q3:** SPK yang menyimpang dari rute: dilarang, atau boleh dengan alasan + izin khusus?
5. **N10-Q1:** tenggat dari lead time kontrak/mitra; peringatan H-berapa, dan untuk pemegang izin apa?
6. **N12-Q1/Q2:** angka susut dari tabel per tahap (kontrak menimpa, realisasi sebagai pembanding)? Perkiraan memakai
   stok + di mitra + PO terbuka?
7. **N9-Q4/Q5:** kiriman sebagian langsung jadi stok dan ditagih per kiriman? Susut di atas toleransi masuk HPP atau
   beban?
