# Gap D — rencana & rancangan 29 Nov vs prinsip pemilik (izin · nilai · peta dampak)

Riset saja; tidak ada berkas repo yang diubah. Tinjauan sebagai reviewer atas dokumen perencanaan, diuji terhadap jawaban
pemilik dan tiga prinsip 29 Nov. HEAD `0591943`. Singkatan (semua path relatif ke `/home/user/KNHOST`):

| Singkatan | Berkas |
|---|---|
| DPT | `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` (mengikat) |
| DK25 | `docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md` (mengikat) |
| KP | `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` |
| RK1 | `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md`, masih disunting agent lain; nomor baris = potret 359 baris, md5 `27779835` (berkas terus berubah selama tinjauan; cari juga lewat nama Tugas) |
| VB | `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` |
| A01…A06 | `docs/audit/permintaan-pemilik-2026-11-29/0N_*.md` |

Prinsip yang dipakai sebagai ukuran:
- **izin saja** (DPT:79-87): rancangan yang menyebut "Finance mengelola / MD tidak" dibaca sebagai izin bawaan (DPT:85-86);
- **semua nilai bisnis = pengaturan, bertanggal berlaku bila berubah menurut waktu** (DPT:97-111);
- **peta dampak wajib sebelum membangun** (DPT:120-125).

## 0. Ringkasan

| Kategori | Jumlah | Paling berat |
|---|---|---|
| P-IZIN | 18 | Pengecualian "Admin tetap dua orang" ditanam di KP & VB, padahal pemilik minta keamanan lebih longgar; pagar lokasi GRN bergantung kategori `gudang` |
| P-NILAI | 22 | Seluruh angka komisi belum punya wadah bertanggal; umur hutang VB memakai literal 30/60/90 yang luput dari A05 |
| P-DAMPAK | 35 | **Tidak satu pun** dokumen (KP, RK1, VB, A02, A03) memuat bagian "Peta dampak" (grep "Peta dampak" = 0 hasil) |
| P-KONFLIK | 14 | Dua kartu pemasok (KP vs VB); dokumen UMP dipakai bersama dengan akun, potong otomatis, dan persetujuan yang berbeda |
| P-URUTAN | 6 | Kartu Bagian 2–4 tidak ada di urutan usulan; fondasi nominal/izin harus mendahului layar uang baru |
| P-HILANG | 15 | Belum ada rancangan untuk showroom, komisi, izin, nilai, visibilitas nominal; D1, D2/D3/D6, dan B5/B10/B12 belum punya rencana |

## 1. P-IZIN — wewenang yang masih ditulis sebagai peran

Kolom "Rumusan izin + preset" adalah usulan penulisan ulang. Preset = isi awal yang bisa diubah di Pusat Pengaturan › Peran.

| ID | Dokumen:baris | Bunyi sekarang | Rumusan izin + preset bawaan yang bisa diubah |
|---|---|---|---|
| IZ-01 | VB:16, VB:25 | "diurus Finance"; "Dibuat Finance; MD tidak (F3)" | `vendor_biaya.view/create/update/delete` dan `expense_bill.create/update`. Preset: Admin, Manajer, Finance. MD, gudang, dan sales tanpa izin |
| IZ-02 | VB:47 | Anti-tujuan "Finance kehilangan akses … MD mendapat akses baru" | "Preset peran bawaan hanya bertambah pasangan VBX; peran kustom tidak berubah otomatis (`pending_defaults`, VB:300-302)" |
| IZ-03 | VB:298, VB:403 | Uji "MD → 403"; "untuk MD tanpa non-produk, untuk Finance dengan" | Uji utama memakai izin: Tanpa Acuan + `vendor_biaya.view` → 200, Manajer Kosong → 403. Uji MD/Finance diberi label "uji preset" |
| IZ-04 | VB:216-219, VB:409-410, VB:472-473 | `kontrol.tagihan_biaya` masuk `admin_tetap_dua_orang` ("Admin pun tidak boleh"); uji "Admin pembuat → 403" | Pengecualian "boleh menyetujui buatan sendiri" menjadi izin (A06:55 P5; kode kini `_is_admin`, `backend/services/dual_control.py:107-111,130-132`). Daftar aksi tetap dua orang = pengaturan (`backend/config_catalog_kontrol.py:314`). Bawaan menunggu KF-01 |
| IZ-05 | KP:173-175 | `kontrol.uang_muka_pemasok_langsung.min_orang` bawaan 2, masuk `admin_tetap_dua_orang` | Sama dengan IZ-04 |
| IZ-06 | KP:255-256 | "peran keuangan bawaan: view/create/pay; penyetuju bawaan: view/approve/reject" | Tabel preset per id peran bawaan (finance, manager, …). "Penyetuju bawaan" belum didefinisikan |
| IZ-07 | KP:313-314, KP:317-318 | "Admin menambahkan"; "Finance diberi tahu dalam catatan rilis" | "Pemegang izin kelola peran menambahkan"; pemberitahuan ke pemegang `accounting.manage` (pola alamat-izin, A06:56 P6) |
| IZ-08 | VB:388, VB:447 | "Finance atau Admin menyalakan `tagihan_biaya.aktif`" | Setiap kunci baru menyebut `permission=`, seperti katalog yang ada (`backend/config_catalog_payment.py:152`). Tabel pengaturan VB:304-310 dan pengaturan KP:181, KP:208 belum punya kolom izin dan lingkup |
| IZ-09 | VB:97 | "Finance mewarisi menu Manajer (`roles.js:266-311`)" | Menu tidak bertumpu pada warisan K-FIN-01 `SETARA_PERAN` (A06:69 F5), tetapi pada `MODULE_CATALOG.nav` (VB:292-293) |
| IZ-10 | VB:313, VB:333, VB:336 | Tab baru Vendor Non-produk, Tagihan Berulang, Jurnal Berulang | Tab di hub yang ada membawa `roles: ["admin","manager"]` (`frontend/src/config/hubTabs.js:87-99`). Tab baru tanpa daftar nama peran, agar utang D2 tidak bertambah (A06:90) |
| IZ-11 | VB:40, VB:220; A04:164 | Bukan tujuan: "persetujuan berjenjang per peran"; "mekanisme G"; "Finance membuat, Manajer menyetujui" | Jenjang lewat baris Aturan Persetujuan `vendor_bill.biaya` yang bisa diedit per rentang nominal. Baris bawaan = satu jenjang pemegang `expense_bill.approve`. Prinsip menyebut jenjang sebagai pengaturan (DPT:81-82) |
| IZ-12 | RK1:159-160, RK1:175; KP:339-340 | GRN dipagari `location_scope.narrow`; risiko 8: "peran keuangan … daftar kosong" | Pagar keras hanya untuk kategori `gudang` (`backend/services/location_scope.py:32,76`), jadi risiko 8 terbalik: peran keuangan **tidak** dipagari. Rumusan: pagar = sifat peran "dibatasi lokasi" (A06:78 W1). Kartu ikut berubah saat W1 dikerjakan |
| IZ-13 | KP:33 | "`strip_cost_fields` masih membaca nama peran (Z2)" | A06:110 R1: himpunan diturunkan dari izin `costing.view` (`backend/core_utils.py:429-432`). Kalimat KP dikoreksi (lihat KF-06) |
| IZ-14 | RK1:345-355 | Sapuan "peran gudang", "keuangan" | Boleh sebagai contoh preset. Kriteria terima = matriks izin (Tanpa Acuan berizin pas) |
| IZ-15 | A02:138-139 | Pagar kasir: "kategori kerja baru atau izin per lokasi" | Kategori kerja = gerbang kategori yang dilarang (DPT:79-80). Pakai `users.location_site_ids` + sifat "dibatasi lokasi" + izin lihat semua lokasi (preset pimpinan) |
| IZ-16 | A02:147; DPT:19, DPT:164 | "kasir tetap" | "Pemegang `cash.create` di lokasi showroom". Penentu titipan sekarang memang izin `cash.create` (`backend/services/cash_holding_service.py:90-92`). Preset "Kasir Showroom" opsional |
| IZ-17 | A03:144-145; A06:99 | Sales dikenali dari kategori peran; komisi hanya untuk kategori `sales` (`backend/services/hr_payroll_service.py:351`) | Pengaturan "peran/pengguna berkomisi", bertanggal. "Sales dalam/luar" = atribut karyawan (A03:196), bukan peran |
| IZ-18 | DPT:145, DPT:148, DPT:269 | B8 "termasuk Admin"; B11 "admin tetap dua orang"; H1 "Admin/manager/finance sudah otomatis" | Seluruhnya menjadi preset izin. H lanjutan: "tidak ada perubahan bawaan; diatur sendiri lewat Peran" (DPT:51-52) |

## 2. P-NILAI — angka bisnis di rencana

Kolom: **J** = jenis (A = aturan bisnis → pengaturan; T = teknis; U = tampilan). **L** = lingkup. **B** = perlu tanggal
berlaku. Mesin bertanggal hanya membaca riwayat untuk kunci `bertanggal=True` (9 dari 490 kunci, A05:124-130).

| ID | Dokumen:baris | Nilai | J | L | B | Catatan |
|---|---|---|---|---|---|---|
| NL-01 | VB:25-26, VB:216-217, VB:309 | Rp1.000.000 batas orang kedua tagihan biaya | A | grup + PT (B9, DPT:146) | tidak | Dinilai saat ajukan, lalu dibekukan (pola `dua_orang`, `backend/services/dual_control.py:114-125`) |
| NL-02 | VB:275, VB:487 | `kas.batas_biaya_kas_manual` 0, usul Rp1.000.000 | A | PT | tidak | Angka dari pemilik (STOP & ASK data nyata) |
| NL-03 | VB:158, VB:485; KP:179 | 2-1120, 1-1420, 1-1400/1-1410 | A | PT lewat Pemetaan Akun | tidak | Sudah pengaturan. Penjaga INV-HB-01 (VB:169) mencari literal "2-1100"; perlu juga menolak literal 2-1120 |
| NL-04 | VB:264 | Pengingat H-30 sebelum akhir kontrak | A | PT | tidak | Kunci baru, mis. `tagihan_biaya.pengingat_akhir_kontrak_hari` |
| NL-05 | VB:255; KP:221 | Job 06:40 WIB dan 00.40 WIB | T | — | — | Waktu mesin (A05:101-102); cukup bisa diubah/dimatikan di Penjadwal |
| NL-06 | VB:198 | `ppn_amount ≤ DPP × tarif PT` | A | PT | **ya** | `tax.ppn_rate` tidak bertanggal (A05:135). Tagihan lintas rezim → baca tarif pada `bill_date` |
| NL-07 | VB:347 | Umur hutang "`AP_AGING_KEYS` yang sama" | A | PT | tidak | Literal 30/60/90 di `backend/services/vendor_bill_service.py:247`. **Luput dari A05** (A05:41-43 hanya tower/uang muka/GRIR) → `ap.aging_buckets` |
| NL-08 | KP:174 | `min_orang` UMP bawaan 2 | A | grup + PT | tidak | Nilai bawaan bertentangan dengan "lebih longgar" (KF-01) |
| NL-09 | KP:181-182 | `finance.potong_uang_muka_pemasok` bawaan ya | A | grup + PT? | tidak | Lingkup tidak ditulis |
| NL-10 | KP:208-209 | `gl.pihak_wajib_akun_kontrol` laporkan/tolak | A | PT | tidak | Lingkup tidak ditulis |
| NL-11 | KP:221-222 | Cek harian hijau/kuning/merah | A | PT | tidak | Ambang warna tidak didefinisikan → toleransi selisih Rp sebagai pengaturan |
| NL-12 | KP:127-128; RK1:7, RK1:265 | Rekening koran bawaan 12 bulan | U | pengguna | — | Bukan aturan bisnis; boleh konstanta (opsional preferensi) |
| NL-13 | RK1:12, RK1:33; KP:23 | 10 per halaman, 20 barang, 1.400 px | U | — | — | Tampilan |
| NL-14 | KP:311-312; RK1:357 | Waktu baca > 2 detik | T | — | — | Ambang laporan uji |
| NL-15 | DPT:58, DPT:245-246 (G3/G4) | Yard 0–1.499 → 75 · 1.500–1.999 → 100 · ≥2.000 → 150. Kg ≤2.500 → 300 · ≤3.000 → 400 · >3.000 → 600 | A | grup + PT | **ya** | Pemilik: "jenjangnya bisa dikonfigurasi". Potret per baris saat pesanan dibuat (G18, DPT:260) |
| NL-16 | DPT:62-69 (G11), A03:188 | Tambahan +25/+50 woven (1,5 M / 2 M), +150/+200 knitting | A | grup + PT | **ya** | Dibaca `at=` akhir bulan, lalu dibekukan bersama `commission_period_rules` (A03:274-276) |
| NL-17 | A03:189; DPT:69 | Insentif revenue 1,2 / 1,5 / 2,2 M → 1 / 1,75 / 3 jt | A | grup + PT | **ya** | Sama dengan NL-16 |
| NL-18 | A03:190; DPT:35 | <300 jt hangus · 300–800 jt potong 500 rb · 800 jt–1,2 M normal | A | grup + PT | **ya** | Ditambah sakelar "potongan dibawa ke bulan berikutnya" = tidak (G12) |
| NL-19 | A03:192 | Trip 15–19 / 20–34 / ≥35 M per tahun | A | grup | ya | Laporan saja (G15) |
| NL-20 | A03:193; DPT:259 | Tarif toko (75/400, 100/400, …) berlaku per tanggal | A | data tarif | **ya** | `incentive_rates` tanpa `effective_from` (A05:139); daftar bersih G17 belum diterima |
| NL-21 | DPT:28-29 (G1); DPT:37 (G14) | "Daftar harga beli rata-rata" awal; ambang per sales per PT | A | artikel × PT; grup | ya / tidak | Data harga beli baru. Dasar agregasi per PT/grup jadi pengaturan, bawaan per PT |
| NL-22 | DPT:56-57 (C6); DPT:25 (D1) | Modal kembalian tetap, batas saldo kasir, setor harian, opname; batas & tenggat titipan sales | A | rekening/lokasi; PT | tidak | Kunci D1 sudah ada (`pembayaran.titipan_batas_nominal` dan `…_tenggat_setor_hari`, `backend/config_catalog_payment.py:162,172`, bawaan 0). Angka belum ada |

## 3. P-DAMPAK — butir peta dampak yang hilang

Prinsip 3 menuntut status per fitur, perubahan, dan uji (DPT:120-125). Hasil grep "Peta dampak" di KP, VB, RK1, dan A01–A06:
nol. Daftar di bawah adalah butir yang harus masuk peta. **Ikut** = dikerjakan di paket yang sama; **Verif** = cukup diuji.

**Kartu pihak (KP/RK1)**
- DP-K1 **Masking nominal tidak seragam** (Ikut).
  - Baris Pesanan membawa `paid` dan `outstanding` hanya dengan `order.view` (RK1:101, RK1:105-106).
  - Nilai tagihan SJ butuh `payment_plan.view` (RK1:117).
  - Kepala E5 dibuka dengan `payment_plan.view ∨ credit_profile.view` (KP:252), padahal komponen titipan & saldo kredit
    di kartu sekarang butuh `ar_receipt.view` (`backend/services/party_card.py:27`).
  - K-18 ("tanpa izin keuangan tidak melihat nominal", `party_card.py:8-9`) belum dipetakan ke tiap bidang baru.
- DP-K2 **E6 Terima titipan vs D1 titipan sampai disetor** (Ikut).
  - Siapa pun tanpa `cash.create` yang mencatat tunai otomatis menjadi "titipan di tangan sales"
    (`backend/services/cash_holding_service.py:95-105`).
  - Satu kwitansi E6 tunai bisa melahirkan dua "titipan" sekaligus: deposit pelanggan dan uang di tangan sales.
  - KP:164 hanya menyebut "D1"; uji gabungan belum ada.
- DP-K3 **E6 vs showroom kasir** (Ikut di paket showroom). Rekening tunai dipilih per PT, bukan menurut lokasi
  (A02:55-63). C3 meminta kwitansi masuk kasir lokasi penjualan (DPT:164).
- DP-K4 **E6/E5 vs komisi** (Verif).
  - `insentif.isi_pencairan` menghitung "deposit dan titipan bank" sebagai uang masuk
    (`backend/config_catalog_insentif.py:31-32`).
  - Titipan tanpa SO tidak boleh terhitung revenue dua kali (saat diterima dan saat dipakai).
- DP-K5 **E5 vs D2** "kelebihan jadi titipan" (DPT:176): sumber titipan baru di posisi bersih (Verif).
- DP-K6 **E5 vs P1 titipan per PT** (KP:372-374).
  - Pemilik menjawab C1 "showroom satu PT" (DPT:15), tetapi P1 sendiri belum ditanyakan di DPT.
  - Selama belum dijawab, cek harian tetap kuning untuk titipan lintas PT (KP:328-329).
- DP-K7 **E7 vs VB-4** (Ikut): akun (KP:178 vs VB:238-240), jaminan tidak dipotong otomatis (VB:242-244 vs KP:362), persetujuan
  hangus (VB:187).
- DP-K8 **E7 vs pindah saldo B4** (DPT:141, awal bulan). UMP dibuat sebelum dan sesudah pindah saldo di PT yang sama
  (KP:179, KP:191-193). Uji lintas tanggal B4 (Verif).
- DP-K9 **E7 vs tutup buku.** UMP diajukan/disetujui tetapi belum dibayar, dan potongan berjurnal gagal, belum menjadi butir
  daftar periksa. Daftar sekarang hanya punya `uang_muka_cocok` (`backend/services/closing_checklist.py:204`) (Ikut).
- DP-K10 **E8 vs Hutang Biaya** (Ikut).
  - Akun pihak = enam kunci (KP:202-204, KP:365) tanpa `hutang.biaya` dan `hutang.uang_muka_vendor_biaya` (VB:158).
  - Rumus cek hutang "tagihan bersisa − nota debit" (KP:219) akan memasukkan tagihan biaya → merah palsu.
- DP-K11 **E8 vs antar-PT.** `antar_pt` adalah akun kontrol (`backend/services/gl_mapping_registry.py:35`) dengan pihak = PT
  lawan, dan sudah dicek `antar_pt_cocok` (`closing_checklist.py:258`). KP tidak menyatakan antar-PT di luar cakupan.
  Showroom C2 (barang lewat transfer antar-PT, DPT:17-18) menambah volumenya (Verif, nyatakan).
- DP-K12 **E8 `--apply` vs cadangan.** KP:271-272 butuh `mongodump`; K2 (jadwal cadangan & uji pulih, DPT:292) belum ada
  rencananya (Ikut sebagai prasyarat).
- DP-K13 **Kartu vs izin Fase 2.** Pagar lokasi GRN berubah perilaku saat W1 dikerjakan (IZ-12) (Verif di paket izin).

**Vendor biaya (VB)**
- DP-V1 **Belanja kecil showroom C5(2)** (DPT:55) **vs F8 vs LPJ.**
  - F8 hanya menjaga kas manual; LPJ/PD tidak (VB:281-282).
  - VB mengakui risiko pengeluaran berpindah ke PD/LPJ (VB:459).
  - Kas kecil showroom = satu per lokasi (C4, DPT:20). Rancangan showroom harus memilih jalurnya (Ikut di showroom).
- DP-V2 **Tagihan biaya dibayar dari kas kecil/kasir showroom.** Pembayaran boleh dari rekening kas mana pun milik PT
  (A02:94-95). Dokumen kas tidak menyimpan lokasi (A02:69-71), sehingga rekap per lokasi C7 tidak bisa (Verif).
- DP-V3 **Templat berulang vs tutup buku** (Ikut).
  - Job melahirkan semua periode terlewat (VB:262-264), padahal periode itu bisa sudah ditutup.
  - Draf yang diajukan sesudah periode tutup gagal `preflight_posting` (VB:211).
  - Tidak ada butir tutup buku "draf berulang/tagihan biaya menunggu" (`closing_checklist.py:81-309`); sejenis B10
    (DPT:147).
- DP-V4 **Empat mata vs "lebih longgar"** (VB:216-219; DPT:46-50) (Ikut, lihat KF-01).
- DP-V5 **Umur hutang** memakai literal (NL-07) (Ikut).
- DP-V6 **Masking.**
  - Baca tagihan biaya cukup `vendor_bill.view` ∨ `expense_bill.view` (VB:296).
  - Baris vendor non-produk hanya untuk `vendor_biaya.view` (VB:365-366).
  - Akibatnya pemegang `vendor_bill.view` saja melihat nominal tagihan, tetapi tidak melihat vendornya (Ikut).
- DP-V7 **Menu & peran kustom.** Jalan menu untuk peran kustom ber-Akuntansi tanpa modul baru, sejenis B12 (DPT:149) (Verif).
- DP-V8 **Pelatihan J2** (DPT:285): materi kas manual berubah lagi karena batas F8 (Ikut di catatan rilis).
- DP-V9 **Biaya bersama lintas PT.** Vendor non-produk dipakai semua PT (VB:144); sewa satu kantor untuk beberapa PT tidak
  dibahas (bebankan ulang lewat antar-PT?) (Verif/pertanyaan).

**Komisi (A03 → rancangan berikutnya)** — contoh pemilik sendiri (DPT:115-116, DPT:122-123)
- DP-C1 **Co-sales.** Bobot `split_pct` per anggota (`backend/services/sales_force_service.py:615-621`). A03 tidak
  menjelaskan apakah ambang omzet, tambahan, insentif, dan penalti per sales memakai bagian split (Ikut).
- DP-C2 **Pindah sales.** Pesanan tanpa `sales_team` mengikuti pemegang pelanggan saat ini (A03:290-291) (Verif).
- DP-C3 **Batal/tutup sisa (BTP-5) vs dasar omzet G10.**
  - Omzet = nilai SO saat dibuat (DPT:34).
  - Koreksi BTP dipotong di bulan peristiwa dan dibawa ke bulan berikutnya (A03:112-117).
  - Potongan penalti tidak dibawa (DPT:35). Ada dua aturan bawa yang berbeda; jenjang tambahan bulan asal sudah beku (Ikut).
- DP-C4 **Gaji.**
  - Gerbang kategori `sales` (`hr_payroll_service.py:351`).
  - Galat mesin ditelan menjadi 0 (`hr_payroll_service.py:360-361`; A03:288-289) (Ikut).
- DP-C5 **Baca dipotong diam-diam.** `to_list(2000)` pelanggan dan `to_list(8000)` pesanan per sales
  (`sales_force_service.py:598,604`) melanggar `02` D4 untuk sales besar (Ikut).
- DP-C6 **Harga beli antar-PT & landed cost.** Margin dihitung dari HPP yang memuat harga internal (A03:170-171). Showroom C2
  (transfer antar-PT) memperbanyak kasus ini (Verif).
- DP-C7 **Printing yard/kg** (DPT:70): satuan dasar pesanan menentukan tarif (A03:57-61) (Ikut, cek master).
- DP-C8 **Showroom walk-in.** Pelanggan `shared_walk_in` satu per PT dipakai semua sales (A02:53-54); atribusi komisi
  penjualan showroom belum jelas (pertanyaan).
- DP-C9 **Visibilitas nominal & HP.** Sales hanya melihat lembar yang disahkan (asumsi KM-T5); tampilan HP belum dibahas (Ikut).

**Showroom (A02 → rancangan berikutnya)**
- DP-S1 **Lapor Bayar CBD** "tahan sebelum gudang" (DK25:29-39) vs C5(1) jual tunai, barang langsung dibawa (DPT:54) (Ikut).
- DP-S2 **Pagar lokasi keuangan** butuh W1 (IZ-15) (Ikut).
- DP-S3 **Opname kasir harian.** Kunci jarak per jenis kas, bukan per lokasi (A02:86) (Verif).
- DP-S4 **Rekap per lokasi C7.** Butuh `site_id` potret di kas, kwitansi, dan opname (A02:136-137) (Ikut).

## 4. P-KONFLIK — kontradiksi & tumpang tindih antardokumen

- KF-01 **"Keamanan lebih longgar" vs rancangan.**
  - Pemilik: "aturan keamanan dibuat lebih longgar dulu". Tafsiran pelaksana: Admin boleh menyetujui buatannya sendiri
    secara bawaan (DPT:46-50).
  - Sebaliknya:
    - B8 "termasuk Admin" (DPT:145);
    - B11 menambah aksi ke "admin tetap dua orang" (DPT:148);
    - KP:174 dan VB:217-218 memasukkan aksi baru ke daftar itu;
    - bawaan kode sudah berisi 8 aksi (`backend/config_catalog_kontrol.py:230-231`; `admin_boleh_sendiri` bawaan benar `:305`).
  - Tafsiran pelaksana belum dikonfirmasi pemilik.
- KF-02 **Satu benda, banyak nama.**
  - Pelanggan: "deposit" (DPT:202; DK25:106), "titipan" (KP:160, KP:360), "uang muka pelanggan"
    (`penjualan.uang_muka_pelanggan`, KP:152), "Titipan & saldo kredit" (KP:56).
  - Kata "titipan" juga dipakai untuk uang tunai di tangan sales (`config_catalog_payment.py:150`).
  - Pemasok: "uang muka pemasok", "UMP", "uang muka pemasok langsung" (KP:174), "piutang/deposit ke vendor" (DPT:221),
    "Uang Muka & Jaminan Vendor Biaya" (VB:158).
  - Perlu satu glosarium (KP:243 menyebut `KN_32`).
- KF-03 **Dua kartu pemasok.**
  - VB:319-324 membangun "Kartu vendor non-produk" dengan rekening koran dan posisi bersih sendiri.
  - KP Bagian 2 membangun `GET /suppliers/{id}/statement` dan `net-position` (KP:238).
  - Akibatnya dua rumus posisi bersih dan dua rekening koran. Usul: satu kartu pemasok, bagian dipilih menurut `vendor_kind`.
- KF-04 **Dokumen UMP dipakai bersama tetapi aturannya beda.**
  - Akun: KP:178 `akun_uang_muka_pemasok(PT)` vs VB:238-240 `akun_uang_muka_vendor(PT, vendor)`.
  - Jurnal potong: KP:188 Dr hutang vs VB:185 Dr 2-1120.
  - Potong otomatis: KP:362 "semua uang muka" vs jaminan tidak dipotong (VB:243).
  - Persetujuan: KP:173 vs "seperti tagihan biaya" (VB:187).
  - Akun UMP non-produk di PT yang `tagihan_biaya.aktif = tidak` tidak dijawab.
- KF-05 **Cakupan E8 tidak cocok dengan klaim VB.** VB:356-357 mengandaikan cek harian E8 ikut mencakup Hutang Biaya, padahal
  KP:202-204 dan KP:365 tidak memuat kuncinya (DP-K10).
- KF-06 **`strip_cost_fields`.** KP:33 menyebutnya pelanggaran nama peran; A06:110 menilainya benar karena diturunkan dari
  `costing.view` (`backend/core_utils.py:429-432`).
- KF-07 **DPT §L tertinggal.**
  - L1 menyebut "E1–E7" (DPT:302), padahal KP memuat E8 (KP:97).
  - L tidak memuat paket izin dan nilai, D1, D2/D3/D6, atau B5/B10/B12.
- KF-08 **Premis F3 basi.**
  - DPT:213 ("Finance hanya bisa melihat pemasok") dan A04:25 bertentangan dengan VB:100-105: Finance sudah memegang
    `supplier.*` dan `vendor_bill.create`.
  - Pemilik menjawab F3 (DPT:219) di atas premis lama. Akibatnya, sesudah VB, Finance tetap mengelola pemasok produk lewat
    K-FIN-01.
- KF-09 **A03 vs jawaban G** (A03 adalah arsip, tetapi rancangan komisi wajib mengikuti jawaban).
  - Pembebas 10 toko baru (A03:191, A03:266) **dilewati** (G13, DPT:36).
  - Komisi pada persetujuan harga khusus (A03:195, A03:265) → **tidak ada perubahan** (G19, DPT:39).
  - Penalti dibawa ke bulan berikutnya (A03:190; rekomendasi G12) → **tidak dibawa** (DPT:35).
  - G10 rekomendasi "saat bayar" (DPT:252) → omzet = **SO saat dibuat** (DPT:34).
  - P4 sales luar (A03:267) **ditunda** (DPT:59).
- KF-10 **A02 vs jawaban C.**
  - Rekomendasi C1 beberapa PT (DPT:162) dan model "opsional `entity_ids`" (A02:133-134) → pemilik: **satu PT** (DPT:15).
  - Rekomendasi C2 "zona di gudang" (DPT:163) → barang **dari mana saja**, aturan sama (DPT:17-18).
- KF-11 **Tiga mekanisme "berlaku sejak".**
  - Kunci `bertanggal` (A05:124-130).
  - Versi definisi insentif (`backend/config_catalog_insentif.py:22`).
  - Potret per baris pesanan (A05:142-145).
  - Rancangan komisi harus memilih satu per jenis nilai: per baris → potret; bulanan → bertanggal + beku.
- KF-12 **Ketergantungan urutan VB ↔ KP.**
  - VB:462-463 "kartu lebih dulu, VB-1 menyambung", padahal yang dipakai VB adalah Bagian 2 (rekening koran, posisi bersih),
    bukan Bagian 1.
  - VB:241 "VB-4 membangun dokumen E7" bila E7 belum ada, padahal E7 bergantung Bagian 2 (KP:96).
  - Risiko dibangun dua kali.
- KF-13 **Penomoran fase izin.** A06 punya Fase 0–4 (A06:203-222). Usulan "tahap 1–2 / 3–4" tidak menempatkan Fase 0 (ratchet
  backend, gerbang layar → `can`).
- KF-14 **H vs DK25 H5.** DK25:102 menyebut "Admin/manager/finance otomatis" sebagai fakta kode. H lanjutan (DPT:51-52)
  meminta peran diatur sendiri. Sisa pengecualian nama (A06 F1, F3, P4) harus diselesaikan sebelum H dianggap tuntas.

## 5. P-URUTAN — menilai urutan usulan

Usulan terakhir: kartu Bagian 1 → izin tahap 1–2 + nilai → vendor biaya → komisi sales dalam → showroom → izin tahap 3–4.

1. **Kartu Bagian 2–4 hilang dari urutan.** VB-4 bergantung E7 (VB:399), cek VB bergantung E8 (VB:356-357), kartu VB
   bergantung Bagian 2 (KF-03). Ketiganya harus ditempatkan.
2. **Bagian 1 boleh tetap pertama.**
   - Isinya hanya baca, tanpa jalur uang (RK1:81), dan rencananya hampir siap.
   - Dua tambalan: masking `paid/outstanding` (DP-K1), dan catatan bahwa pagar GRN ikut W1 (IZ-12).
3. **"Izin tahap 1–2" terlalu besar** untuk ditaruh utuh sebelum vendor biaya.
   - Fase 2 memuat D1 meja kerja (L) dan menu (A06:212-216).
   - Yang harus mendahului layar uang baru hanya fondasinya:
     - Fase 0 (ratchet, `can`);
     - P5 izin setujui sendiri + keputusan "lebih longgar";
     - aturan visibilitas nominal (K-18 umum);
     - konvensi kunci (izin, lingkup, `bertanggal`).
   - Butir Fase 2 lain ditarik ke paket yang dibatasinya (prinsip DPT:124):
     - H1/H2 ke komisi;
     - W1 ke showroom;
     - S2 ke komisi bila atribusi diubah.
4. **"Nilai ke pengaturan"** dipecah.
   - Sebelum VB: S-items A05 (umur hutang termasuk NL-07; `or N`).
   - Sebelum komisi: tanggal berlaku umum dan tarif ber-versi (A05:156-158), karena NL-15…NL-20 wajib bertanggal.
   - PPN bertanggal (NL-06) sebelum VB-2 bila tagihan lintas rezim mungkin.
5. **Komisi vs showroom.**
   - Komisi P2 (tarif toko) tertahan G17 (DPT:31, DPT:259, belum dijawab).
   - Showroom sudah lengkap jawabannya (C1–C8, DPT:15-24, DPT:53-57).
   - Usul: komisi P0+P1+P3 berjalan; P2 menyusul saat daftar G17 datang; showroom boleh sejajar atau lebih dulu.
6. **Prasyarat operasi** harus lebih dulu dari setiap `--apply` dan tidak butuh kode:
   - K2 cadangan + uji pulih (sebelum E8 `--apply`, F10 `--apply`);
   - K1 PK-03;
   - D1 sakelar per PT;
   - B2–B4 awal bulan.

## 6. P-HILANG — kebutuhan 29 Nov tanpa rencana

| ID | Kebutuhan | Dasar | Keadaan |
|---|---|---|---|
| HL-01 | Rancangan showroom | DPT:15-24, DPT:53-57; A02 | Hanya telusur; pertanyaan A02:143-153 sudah dijawab tetapi belum dituangkan |
| HL-02 | Visibilitas nominal (aturan umum) | DPT:123; K-18 `docs/blueprint/01_KEPUTUSAN.md:51` | Ditangani tambal sulam per layar (RK1:117, KP:252) |
| HL-03 | Rancangan komisi sales dalam | DPT:28-40, DPT:58-69; A03 | Hanya telusur; harus memuat peta dampak co-sales dkk. |
| HL-04 | Rancangan/rencana izin per fase | A06:201-227 | Hanya rencana di audit |
| HL-05 | Perbaikan nilai tertanam + tanggal berlaku | A05:154-159 | Hanya urutan rekomendasi |
| HL-06 | D2 terima + kelebihan jadi titipan | DPT:176, DPT:26 | Tanpa rencana |
| HL-07 | D3 empat mata Lapor Bayar | DPT:177 | Tanpa rencana; bawaannya bergantung KF-01 |
| HL-08 | D6 satu antrean harga khusus | DPT:180 | Tanpa rencana |
| HL-09 | B5 layar penetapan kas lama | DPT:142 | Tanpa rencana |
| HL-10 | B10 pengajuan kas keluar di daftar periksa tutup buku | DPT:147 | Tanpa rencana (`closing_checklist.py` tanpa butir itu) |
| HL-11 | B12 jalan menu Akun per rekening dari Akuntansi | DPT:149 | Tanpa rencana (mirip A06 D2) |
| HL-12 | C4/D1 titipan sampai disetor di semua PT | DPT:25; DK25:48 | Mekanisme sudah ada (`config_catalog_payment.py:148-151`, bawaan `kas_langsung`); belum ada runbook per PT + angka batas/tenggat |
| HL-13 | "Keamanan lebih longgar" | DPT:46-50 | Tanpa rencana; menyentuh B8, B11, KP, VB, D3 |
| HL-14 | Cek satuan printing yard/kg | DPT:70; A03:57-61 | Tanpa kueri cek |
| HL-15 | K1 skrip PK-03; K2 cadangan | DPT:291-292 | Tanpa rencana; K2 menjadi prasyarat KP:271-272 dan VB:385 |

## 7. Hasil

### (a) Suntingan per dokumen, urut prioritas

**KP — rancangan kartu pihak**
1. Tambah §"Peta dampak" berisi DP-K1…DP-K13: status, perubahan, uji.
2. Ganti "masuk `admin_tetap_dua_orang`" (KP:174) dengan izin setujui-sendiri + bawaan menunggu KF-01; bawaan 2 jadi
   pertanyaan.
3. E7 memakai satu pembantu `akun_uang_muka_vendor(PT, vendor)`, saringan `jenis`, dan aturan persetujuan yang sama dengan
   VB §5.6 (KF-04).
4. E8 memasukkan `hutang.biaya` dan `hutang.uang_muka_vendor_biaya`; rumus hutang dipisah per `ap_ledger`; antar-PT
   dinyatakan di luar cakupan dengan rujukan `antar_pt_cocok`.
5. Masking per komponen di E5 (DP-K1).
6. Koreksi KP:33 (KF-06) dan KP:339-340 (IZ-12).
7. Pindahkan P1–P3 ke DPT.
8. Lingkup, izin, dan ambang warna untuk tiap pengaturan baru (NL-09…NL-11).

**RK1 — rencana kartu Bagian 1**
1. `paid` dan `outstanding` di baris Pesanan dipagari `payment_plan.view` (atau aturan HL-02), dengan uji `U7` versi Pesanan.
2. Catatan dampak W1 pada pagar GRN.
3. Ringkasan peta dampak Bagian 1 di laporan hasil.

**VB — rancangan vendor biaya**
1. Tambah §"Peta dampak" (DP-V1…DP-V9).
2. KF-01: hapus kepastian "Admin pun tidak boleh" (VB:217-218, VB:409-410, VB:472-473).
3. Satu kartu pemasok (KF-03) yang memakai ulang KP Bagian 2.
4. Umur hutang lewat pengaturan (NL-07).
5. Templat berulang × periode tutup (DP-V3) + butir daftar periksa.
6. Kolom izin & lingkup pada tabel §5.10.
7. Uji izin dulu, uji preset MD/Finance sesudahnya (IZ-03).
8. Tab baru tanpa `roles:` (IZ-10).
9. Jenjang lewat Aturan Persetujuan (IZ-11).
10. Tarif PPN pada `bill_date` (NL-06).

**DPT — daftar pertanyaan**
1. Perbarui §L (KF-07).
2. Koreksi premis F3 (KF-08).
3. Tambah pertanyaan bagian (c).

**Paket berikutnya**
- A02 → rancangan showroom: jawaban C1–C8, IZ-15, IZ-16, DP-S1…DP-S4, DP-V1.
- A03 → rancangan komisi: KF-09, NL-15…NL-21, DP-C1…DP-C9.
- A05 + A06 → rancangan "fondasi izin & nilai": Fase 0, P5, aturan nominal, konvensi kunci bertanggal, NL-07.

### (b) Urutan induk paket yang dianjurkan

| # | Paket | Bergantung | Alasan |
|---|---|---|---|
| 0 | Operasi tanpa kode: K2 cadangan + uji pulih, K1 PK-03, D1 sakelar & angka per PT, cek satuan printing, tanggal B2–B4 | jawaban pemilik | Prasyarat `--apply` (KP:271-272, VB:385); D1 mekanismenya sudah ada |
| 1 | Kartu Bagian 1 (+ tambalan RK1) | — | Baca saja, rencana hampir siap |
| 2 | Fondasi izin & nilai: Fase 0, P5 setujui-sendiri + keputusan "lebih longgar", visibilitas nominal (HL-02), konvensi kunci, S-items A05 (NL-07, `or N`) | 0 (keputusan KF-01) | Semua layar uang baru dan aturan empat mata baru bertumpu di sini |
| 3 | Kartu Bagian 2 (E5/E6, `party_resolver`, rekening koran pemasok) | 1, 2; P1 dijawab | Wadah kartu pemasok untuk VB (KF-03) |
| 4 | VB-1 + VB-2 (jenis vendor, tagihan biaya, Hutang Biaya) | 2, 3 | Akun & ledger lebih dulu dari E8 |
| 5 | E7 + VB-4 sebagai satu paket UMP (+ F8) | 3, 4 | Satu dokumen, satu pembantu akun (KF-04) |
| 6 | VB-3 templat berulang + butir tutup buku (B10 ikut) | 4 | DP-V3 |
| 7 | Kartu Bagian 4 (E8) — tulis baru; `--apply` hanya sesudah 0 + izin pemilik | 4, 5, 0 | Kunci pihak lengkap sejak awal (KF-05) |
| 8 | Paket kecil sisa jawaban: D2, D3, D6, B5, B12 | 2 | Kecil; D3 bergantung keputusan empat mata |
| 9 | Nilai bertanggal untuk komisi: tarif ber-versi, tabel bertanggal + beku, H1/H2 peran berkomisi | 2 | Prasyarat NL-15…NL-20, IZ-17 |
| 10 | Komisi sales dalam P0 + P1 + P3, peta dampak DP-C1…DP-C9; P2 tarif toko sesudah G17 | 9 | G17 belum dijawab |
| 11 | Showroom (lokasi showroom satu PT, kasir lokasi, kas kecil, beli/jual tunai, setor, rekap) + W1 pagar lokasi | 2, 3, 5; D1 di 0 | Boleh sejajar dengan 9–10 karena jawaban C sudah lengkap |
| 12 | Izin sisa: Fase 1 (enum penyetuju, `can_decide`, notifikasi), Fase 2 sisa (meja kerja D1), Fase 3 menu, Fase 4 `SETARA_PERAN` | 2 | Besar; tidak menahan paket uang |

### (c) Pertanyaan pemilik yang belum diajukan dan mengubah apa yang dibangun

1. **Dasar komisi per yard/kg.** Volume SO yang dibuat bulan itu (sesuai G10 omzet), atau bagian yang sudah dibayar (mesin
   sekarang)? Contoh G11 tidak bisa membedakannya karena omzet = revenue = 3 M (DPT:60-69).
2. **G5 vs G11.** Baris jual rugi tanpa komisi per satuan, tetapi nilainya tetap dihitung untuk ambang omzet/tambahan dan
   revenue/insentif? Di G11, "komisi omzet" dipakai untuk komisi per satuan (DPT:32, DPT:67).
3. **Co-sales.** Ambang omzet, tambahan, insentif, dan penalti tiap sales memakai bagian `split_pct`-nya? Tambahan per satuan
   dikali bagian split?
4. **BTP vs komisi baru.** Sisa pesanan yang batal mengurangi omzet bulan pesanan dibuat (sudah final) atau bulan peristiwa?
   Saldo potongan BTP tetap dibawa walau penalti tidak dibawa?
5. **Printing.** Printing yard ikut ambang woven dan printing kg ikut knitting, atau lini sendiri?
6. **Keamanan lebih longgar.**
   - Aksi empat mata baru (UMP, tagihan biaya, D3) bawaannya Admin boleh sendiri?
   - B8 dan B11 dibatalkan?
   - Pengecualian "setujui sendiri" bisa diberikan ke peran selain Admin?
7. **Visibilitas nominal bawaan.** Sales boleh melihat total & sisa SO miliknya di kartu, tetapi tidak melihat
   titipan/piutang pelanggan? Kasir hanya melihat lokasinya?
8. **Showroom.**
   - Soreang punya gudang beberapa PT. Showroom = lokasi baru atau tanda di lokasi yang ada?
   - PT lain di Soreang tetap punya kas kecil sendiri?
9. **Jual tunai showroom vs Lapor Bayar CBD.** Pesanan yang tunainya diterima kasir dibebaskan dari "tahan sebelum gudang"
   dan kedaluwarsa 3 hari?
10. **Belanja kecil showroom C5(2).** Hanya biaya, atau juga barang/stok? Lewat LPJ/PD atau kas manual, sehingga kena batas F8?
11. **Templat berulang & periode tutup.** Draf untuk periode yang sudah ditutup dipindah ke periode terbuka pertama, atau
    ditahan sampai periode dibuka?
12. **Biaya bersama lintas PT** (sewa/listrik satu kantor): satu PT membayar lalu membebankan ulang lewat antar-PT, atau
    tagihan dipecah per PT?
13. **"K: ya" (DPT:42).** Berarti izin menjalankan K5 (`--apply` Aturan Persetujuan) dan jadwal cadangan K2? Ini mengubah
    paket 0 dan 2.
14. **Kartu P1–P3 dan VB §12 butir 1–5** (KP:372-379, VB:489-499) belum masuk DPT. P1 menentukan buku titipan per PT di
    Bagian 2; VB butir 3 (satu vendor satu jenis) menentukan model data VB-1.
