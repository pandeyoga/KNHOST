# Analisis celah — Kas, Bank & Hutang (permintaan pemilik 29 Nov)

Dasar: `main` HEAD `0591943`, baca-saja (tanpa server, tanpa mengubah berkas repo). Path relatif ke `/home/user/KNHOST`.
Acuan mengikat: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` (jawaban pemilik + tiga prinsip, `:72-125`),
`docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md`. Butir audit yang SUDAH dicatat tidak diulang, hanya dirujuk:
`05_nilai_aturan_tertanam.md` (A2-x, D), `06_asumsi_nama_peran.md` (P5, F5, W1, D2), `02_showroom_kas_lokasi.md` (§6 celah 1–7),
`04_vendor_non_produk.md` (§4–§7).

Jenis: **G-IZIN** (wewenang/peran), **G-NILAI** (nilai aturan & tanggal berlaku), **G-DAMPAK** (fitur lain tidak ikut berubah),
**G-BARU** (permintaan 29 Nov tanpa rancangan), **G-CACAT** (cacat kode yang sudah dibangun). Keparahan: Tinggi / Sedang / Rendah.

## 0. Ringkasan

| Jenis | Jumlah | Tinggi | Sedang | Rendah |
|---|---|---|---|---|
| G-IZIN | 7 | 1 | 4 | 2 |
| G-NILAI | 7 | 0 | 3 | 4 |
| G-DAMPAK | 12 | 3 | 6 | 3 |
| G-BARU | 6 | 2 | 3 | 1 |
| G-CACAT | 6 | 1 | 2 | 3 |
| **Total** | **38** | 7 | 18 | 13 |

Inti: (1) jawaban B "keamanan lebih longgar dulu" berlawanan dengan bawaan yang sudah dipasang (empat aksi kas "Admin pun
dua orang") dan dengan dua rancangan terencana yang menambah aksi serupa; (2) tiga jalur uang muka (KB-4 1-1410, E7 UMP,
VB-4 1-1420) belum satu sumber akun; (3) pindah saldo per PT belum jalan di data nyata, padahal showroom (rekening otomatis)
akan memicu penetapan kas lama dan penahan opname; (4) jalur hutang yang menulis akun kontrol tanpa dokumen pembantu
(ongkir retur, aset dibeli hutang) dan B7 yang belum dipasang; (5) kedua rancangan terencana belum punya **Peta dampak**
(prinsip 3, `2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:120-125`; grep "dampak" di kedua berkas rancangan: nihil).

## 1. Verifikasi fitur terbangun di HEAD (ringkas)

| Fitur | Bukti kode HEAD | Catatan terhadap prinsip 29 Nov |
|---|---|---|
| Akun per rekening + pindah saldo (KB-1) | `backend/routers/cash_account_cutover.py:49-88` (`accounting.manage`), mode per PT `backend/services/cash_account_mode.py:32` | Belum dijalankan di PT nyata (B2 "awal bulan", `2026-11-29_DAFTAR…:50,139`) |
| Pindah Dana (KB-1) | `backend/routers/fund_transfers.py:52,71,81,93` | Izin `cash.*` kasar (IZ-02) |
| Kas manual tanpa Pembelian/Gaji + PKK > Rp1jt (KB-2) | batas `backend/config_catalog_kontrol.py:263-271`; aksi `:110`; persetujuan `backend/routers/cash_out_requests.py:73,86` | Admin-tetap-dua-orang (IZ-01); tanpa Aturan Persetujuan (IZ-03) |
| Kas kasir, dana tetap, opname (KB-3) | penerimaan tunai `backend/services/ar_receipt_service.py:149-172`; opname `backend/routers/cash_counts.py:62-120`; dana tetap `backend/services/bank_service.py:463-496` | Tanpa lokasi jual (DP-03); selisih tanpa toleransi (NL-02) |
| PD batas & tenggat LPJ (KB-4) | `backend/services/cash_advance_service.py:24-31,474-485,490-491,669-685`; kunci `backend/config_catalog_finance.py:108,118` | Pemegang PD orang lain (IZ-04) |
| Uang muka pemasok 1-1410 (KB-4) | `backend/routers/supplier_advance_cutover.py:54-93`; butir tutup buku `backend/services/closing_checklist.py:204-232` | Tumpang tindih E7/VB-4 (DP-02); B7 belum (CC-01) |
| Kontrol dua orang + pengecualian Admin | `backend/services/dual_control.py:100-134`; daftar `backend/config_catalog_kontrol.py:230-231,305-320` | Admin = nama peran `backend/services/approval_matrix_service.py:145-147` → audit 06 **P5** (tidak diulang) |
| Hutang: tagihan, kontrabon, bayar, landed cost, antar-PT | rekonsiliasi `backend/routers/vendor_bills.py:181-223`; bayar `backend/services/ap_payment_service.py:88-108` | Akun kontrol tanpa dokumen (CC-02); butir tutup buku hutang tidak ada (DP-05) |

## 2. Temuan

### 2.1 G-IZIN

**IZ-01 · Bawaan "Admin pun dua orang" bertentangan dengan "keamanan lebih longgar dulu" · Tinggi**
- Bukti: pemilik "aturan keamanan dibuat lebih longgar dulu … Admin boleh menyetujui buatannya sendiri secara bawaan"
  (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:46-49`). Kode memasang sebaliknya untuk empat aksi kas:
  `ADMIN_TETAP_DUA_ORANG_AWAL` memuat `pindah_saldo_kas`, `kas_keluar_manual`, `selisih_kas`, `pindah_uang_muka_pemasok`
  (`backend/config_catalog_kontrol.py:230-231`), dan tiga di antaranya bawaan `min_orang "2"` (`:102,114,118`).
  Rancangan terencana menambah lagi: tagihan biaya "masuk bawaan admin_tetap_dua_orang" (`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md:217-218,472-473`)
  dan UMP E7 bawaan 2 orang + admin-tetap (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:174,313-316`).
- Selain soal nama peran (P5), yang baru: (a) pengecualian harus per aksi DAN per pemegang izin (prinsip 1 butir 2,
  `2026-11-29_DAFTAR…:81-82`); (b) jawaban B8/B11 lama ("termasuk Admin", `:145,148`) kini bertabrakan dengan catatan B.
- Rekomendasi: izin `kontrol.putus_sendiri` (preset peran Admin) + pengaturan per aksi "pemegang izin ini boleh memutus
  sendiri" (ganti daftar `kontrol.admin_tetap_dua_orang`); bawaan longgar untuk aksi kas rutin; pindah saldo sekali-per-PT
  tetap dua orang sampai pemilik memutus (Q1). Ubah VB/E7 sebelum dibangun (§4).

**IZ-02 · Sumber daya `cash` terlalu kasar untuk peran kasir showroom · Sedang**
- Bukti: aksi `cash` hanya view/create/delete/configure (`backend/permissions_config.py:82`) + `approve` (`:862`).
  `cash.create` sekaligus membuka kas manual, Pindah Dana (`backend/routers/fund_transfers.py:52,71`), opname
  (`backend/routers/cash_counts.py:62`), isi ulang dana tetap (`backend/routers/petty_float.py:62`). `cash.approve` sekaligus
  PKK (`backend/routers/cash_out_requests.py:73,86`), selisih opname setujui/tolak/batal (`backend/routers/cash_counts.py:93,106,120`)
  dan Pindah Dana (`backend/routers/fund_transfers.py:81`). `cash.delete` = batal kas, batal PDN (`:93`), batal PKK orang lain
  (`backend/routers/cash_out_requests.py:99-102`).
- Dampak: peran kustom "kasir showroom: terima kwitansi + opname, tanpa kas manual/Pindah Dana" tidak bisa dibuat (prinsip 1).
- Rekomendasi: sumber daya `fund_transfer`, `cash_count`, `petty_float`, `cash_out_request` (aksi create/approve/cancel); preset =
  pemegang `cash.*` hari ini (sinkron sekali pola PR-T9), sehingga perilaku tidak berubah.

**IZ-03 · Persetujuan Kas & Bank tidak memakai Aturan Persetujuan (jenjang/penyetuju tak bisa dipilih) · Sedang**
- Bukti: grep `approval_policy|assert_can_decide` di `cash_out_request_service.py`, `cash_count_service.py`,
  `fund_transfer_service.py`, `petty_float_service.py`, `cash_account_cutover_service.py`, `supplier_advance_cutover_service.py`: nihil.
  Penyetuju = siapa pun pemegang `cash.approve`/`accounting.manage` (`backend/routers/cash_account_cutover.py:49-88`,
  `backend/routers/supplier_advance_cutover.py:54-82`). Pembanding: PD sudah memakai `assert_can_decide`
  (`backend/services/cash_advance_service.py:343-344`).
- Rekomendasi: jenis `cash_out_request`, `cash_count_variance`, `fund_transfer` di `approval_kinds` dengan baris bawaan
  `any_holder` (perilaku sama), supaya pemilik bisa menambah jenjang per nominal/PT tanpa kode.

**IZ-04 · Membuat PD atas nama karyawan lain cukup `cash_advance.create` · Sedang**
- Bukti: layar `bolehPilihKaryawan = can(…,"cash_advance","create")` (`frontend/src/features/pettycash/CashAdvanceForm.jsx:45,177-181`);
  server menerima karyawan HR mana pun di PT (`backend/services/cash_advance_service.py:615-653`). Bawaan `cash_advance.create`
  dipegang sales (`backend/permissions_config.py:147`) dan sales_admin (`:320`). Laporan hasil menyebut "Finance/Admin bisa
  memilih" (`docs/superpowers/plans/2026-11-28-kas-bank-4-hasil.md:24`) — kenyataannya lebih luas.
- Rekomendasi: aksi `cash_advance.create_for_other` (preset finance/manager/admin); tanpa itu pemegang = pembuat.

**IZ-05 · Bayar & uang muka tidak bisa dipisah per jenis vendor · Sedang**
- Bukti: VB memakai `vendor_bill.pay` untuk tagihan biaya (`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md:227,296`);
  E7 satu sumber daya `supplier_prepayment` untuk produk dan non-produk (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:254-257`),
  dan VB-4 memakai dokumen E7 itu (`vendor-biaya-design.md:235-237`).
- Dampak: "Finance mengelola non-produk, Pembelian/MD tidak" (F3) hanya berlaku di master & tagihan; bayar dan uang muka tetap campur.
- Rekomendasi: `expense_bill.pay` + `supplier_prepayment` bercakupan `ap_ledger` (usaha|biaya), atau catat sebagai keputusan pemilik.

**IZ-06 · Aturan penyebaran izin baru ke peran kustom berbeda antar rancangan · Rendah**
- Bukti: VB "peran kustom ber-dasar Finance/Manajer ikut bila modulnya belum diubah" (`vendor-biaya-design.md:300-302`); E7
  "peran kustom tidak otomatis mendapatnya — Admin menambahkan" (`kartu-pihak-design.md:313-314`).
- Rekomendasi: satu aturan di `02_STANDAR.md` §3 (prinsip 3: bawaan = preset saja), dipakai kedua paket.

**IZ-07 · Kalimat dan dokumen masih menyebut peran sebagai pemegang wewenang · Rendah**
- Bukti: "Minta admin menetapkan rekening kas lama itu dulu" (`backend/services/bank_service.py:325-330,346-348`); "Admin dapat
  mengubah aturan ini" (`backend/services/dual_control.py:96-97`); docstring basi "admin override semua tahap"
  (`backend/services/cash_advance_service.py:17-18`); VB "Finance atau Admin menyalakan" (`vendor-biaya-design.md:388`).
- Rekomendasi: "pemegang izin … (Pusat Pengaturan › Peran)"; perbarui docstring.

### 2.2 G-NILAI

**NL-01 · Pita umur hutang utama tertanam (tidak tercatat di audit 05) · Sedang**
- Bukti: `AP_AGING_KEYS` dan `ap_aging_bucket` 30/60/90 (`backend/services/vendor_bill_service.py:247-256`), dipakai Hutang per
  Pemasok (`backend/services/ap_party_service.py:83-117`) dan direncanakan dipakai ulang VB (`vendor-biaya-design.md:346-347`).
  Audit 05 A2-1 hanya menyebut `finance_tower_service.py:56`, uang muka, GR/IR.
- Rekomendasi: kunci `ap.aging_buckets` (global/PT) dibaca pembaca ini; uji snapshot ringkasan.

**NL-02 · Selisih opname tanpa toleransi/nominal · Sedang**
- Bukti: aksi `selisih_kas` tanpa nominal, bawaan 2 orang (`backend/config_catalog_kontrol.py:114`); setiap selisih ≠ 0 menunggu
  orang kedua (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:27,149-150`).
- Dampak: kasir showroom opname harian (C6, `2026-11-29_DAFTAR…:56`) → persetujuan tiap hari untuk selisih receh; berlawanan dengan "longgar dulu".
- Rekomendasi: `kontrol.selisih_kas.batas_nominal` + `kas.opname_toleransi_rp` per PT (≤ toleransi dibukukan penghitung ke 6-9200, tercatat).

**NL-03 · Nilai C6 belum ada; dana tetap tanpa tanggal berlaku · Sedang**
- Bukti: pemilik "setor harian + peringatan batas saldo + modal kembalian tetap … angkanya dijadikan pengaturan"
  (`2026-11-29_DAFTAR…:56`; prinsip 2 menyebut "modal kembalian & batas saldo kasir", `:105`). Tidak ada kunci; padanan hanya
  untuk titipan sales `pembayaran.titipan_batas_nominal`, `titipan_tenggat_setor_hari` (`backend/services/cash_holding_service.py:35-36`).
  `dana_tetap` = bidang rekening (`backend/services/bank_service.py:463-478`), diubah lewat ubah rekening
  (`backend/services/bank_account_change_service.py:23-25`) tanpa `berlaku_mulai`.
- Rekomendasi: bidang rekening `modal_kembalian`, `batas_saldo` (bawaan dari kunci PT `kas.kasir_modal_kembalian`,
  `kas.kasir_batas_saldo`, `kas.setor_tenggat_jam`), perubahan lewat ubah rekening berjejak + tanggal berlaku.

**NL-04 · Ambang tidak bertanggal; keselamatan bergantung pada potret per dokumen · Rendah**
- Bukti: PKK membekukan "butuh orang kedua" saat diajukan (`backend/services/dual_control.py:120-125`;
  `docs/superpowers/plans/2026-11-27-kas-bank-2-hasil.md:69`); tenggat LPJ dipotret saat cair (`backend/services/cash_advance_service.py:474-485`).
  VB hanya "PERIKSA saat ajukan dan setujui" (`vendor-biaya-design.md:206-219`) tanpa potret batas.
- Rekomendasi: aturan baku "keputusan dipotret di dokumen" di `02_STANDAR.md` §2 dan di VB/E7; perubahan berjadwal
  (`effective_from`) untuk `kontrol.*` (mesin ada, audit 05 §D).

**NL-05 · Batas PD terbuka dihitung lintas PT tetapi nilainya dari PT dokumen · Rendah**
- Bukti: `backend/services/cash_advance_service.py:24-28`; `docs/superpowers/plans/2026-11-28-kas-bank-4-hasil.md:94-95`.
- Dampak: orang yang sama bisa ditolak di PT A (batas 1) tetapi lolos di PT B (batas 2) atas PD yang sama-sama terbuka.
- Rekomendasi: pilih satu (kunci global "batas per orang" atau hitung per PT); tulis di bantuan pengaturan.

**NL-06 · Ambang per transaksi bisa dipecah · Rendah**
- Bukti: `butuh_orang_kedua` membandingkan satu `nominal` (`backend/services/dual_control.py:62-65`); F8 juga per kas
  (`vendor-biaya-design.md:275-282`).
- Rekomendasi: opsi `kontrol.kas_keluar_manual.batas_harian` (bawaan 0 = mati, sesuai "longgar dulu") dan laporan pemecahan.

**NL-07 · Angka tertanam di rancangan VB · Rendah**
- Bukti: pengingat "H-30 sebelum berakhir" (`vendor-biaya-design.md:264`), `hari_terbit` 1–28 (`:250`); batas PPN
  "≤ DPP × tarif PT" (`:198`) memakai `tax.ppn_rate` yang tidak bertanggal (audit 05 §D).
- Rekomendasi: `recurring.pengingat_akhir_kontrak_hari`; cek PPN memakai tarif pada `bill_date` begitu kunci pajak bertanggal.

### 2.3 G-DAMPAK

**DP-01 · Pindah saldo per PT belum jalan; showroom & fitur baru bergantung padanya · Tinggi**
- Bukti: setiap PT tetap mode lama sampai pindah saldo disetujui (`docs/superpowers/plans/2026-11-27-kas-bank-1-hasil.md:11-13`);
  B2–B4 "awal bulan" tanpa daftar PT (`2026-11-29_DAFTAR…:50,139-141`). Rekening kas sejenis kedua memicu penetapan kas lama
  (`backend/services/bank_service.py:253-300`, dipanggil `:664`); di PT mode per rekening sisa "tertinggal" menahan opname &
  isi ulang (`:325-330,335-348`). Refund retur tunai dari kasir di PT mode lama ditolak (B6; `backend/services/return_logistics_service.py:39-42`,
  `docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:140-141`). Penjualan tunai tanpa SJ di PT aktif = "belum tertaut"
  (`backend/services/gl_service.py:292-301,1967-1972`).
- Dampak: C1 "rekening kasir & kas kecil showroom dibuat otomatis" (`2026-11-29_DAFTAR…:15-16`) akan memicu penetapan di
  setiap PT yang punya kas lama, dan retur tunai showroom tertolak sampai PT pindah.
- Rekomendasi: urutan per PT wajib: rekonsiliasi bersih → B2 → B3 → layar B5 → B4 → aktivasi showroom; preflight aktivasi
  showroom menolak PT yang belum melewati urutan itu.

**DP-02 · Tiga jalur uang muka pemasok belum satu sumber akun (KB-4 · E7 · VB-4) · Tinggi**
- Bukti: KB-4 `akun_uang_muka_pemasok(PT)` (dirujuk `kartu-pihak-design.md:178-179`); VB-4 `akun_uang_muka_vendor(PT, vendor)` →
  non-produk 1-1420 (`vendor-biaya-design.md:238-241`). Pindah saldo KB-4 menghitung per pemasok tanpa jenis
  (`docs/superpowers/plans/2026-11-28-kas-bank-4-hasil.md:104-107`). Butir "Uang muka cocok" hanya 1-1400/1-1410
  (`backend/services/closing_checklist.py:190-232`). Reklas kasus Dr uang muka / Cr `ACC_HUTANG` (`backend/services/finance_case_actions.py:575-580`).
  Jaminan "tidak dipotong otomatis" (`vendor-biaya-design.md:242-244`) tetapi pembaca E7 memuat semua uang muka (`kartu-pihak-design.md:180-182`).
  Ubah jenis tidak ditahan sisa uang muka (`vendor-biaya-design.md:150-152`).
- Dampak: uang muka vendor yang direklasifikasi tercatat di 1-1410, dipotong dari 1-1420 → 1-1420 negatif, 1-1410 lebih.
- Rekomendasi: satu pembantu sejak E7 hari pertama, akun dipotret di setiap dokumen uang muka (UMP, `ap_advance`, kasus);
  pindah saldo KB-4 memisah per `vendor_kind`; ubah jenis ditolak bila sisa uang muka ≠ 0; `uang_muka_cocok` + baris 1-1420;
  `uang_muka_tersedia` menyaring `jenis=jaminan`.

**DP-03 · Kasir menurut lokasi: lokasi ambil barang ≠ lokasi jual (C2) · Tinggi**
- Bukti: usulan audit 02 = kasir dari lokasi pesanan (`docs/audit/permintaan-pemilik-2026-11-29/02_showroom_kas_lokasi.md:120-121`),
  padahal `fulfillment_site_id` = lokasi gudang pengambilan (`02_…:32-36`). C2: barang boleh dari gudang lokasi lain,
  pesanan tertunda, atau transfer antar-PT (`2026-11-29_DAFTAR…:17-18`). Kwitansi tunai hari ini memilih jenis `kas_kasir`
  tanpa lokasi (`backend/services/ar_receipt_service.py:149-172`); kasir tunggal PT selalu menang (R4,
  `docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:104-107`).
- Rekomendasi: bidang `selling_site_id` (lokasi jual / sesi POS) di pesanan & kwitansi; kasir dipilih dari lokasi jual;
  R4 dibatasi per lokasi; potret `site_id` di dokumen kas (celah 4 audit 02).

**DP-04 · Kas kasir bebas dipakai untuk pengeluaran · Sedang**
- Bukti: bayar hutang dari rekening aktif PT mana pun, termasuk kasir (`backend/services/ap_payment_service.py:88-97,102-108`);
  pemeriksa rekening kas hanya PT & aktif (`backend/services/cash_ledger.py:164-189`).
- Dampak: "usulan setor = saldo − modal kembalian" (C6) dan opname kasir kacau bila kasir membayar biaya/pemasok dari uang pelanggan.
- Rekomendasi: pengaturan per jenis kas "jalur keluar yang diizinkan" (bawaan kasir: Pindah Dana/setor, refund retur).

**DP-05 · Pemisahan Hutang Biaya: pembaca yang belum ada di VB · Sedang**
- Bukti: kartu Meja "Hutang jatuh tempo" hanya membaca `purchase_orders` (`backend/services/work_desk_service.py:714-727`);
  Menara Keuangan umur & hutang terbesar dari tagihan campur (`backend/services/finance_tower_service.py:50-56`);
  daftar periksa tutup buku tanpa butir hutang (`backend/services/closing_checklist.py:81-309`, 13 butir) walau
  `_ap_reconciliation` ada (`backend/routers/vendor_bills.py:181-223`); `_entity_financials` `ap` (`backend/services/gl_service.py:5187,5246`).
  VB §5.12 hanya ringkasan, neraca, `cashflow_forecast`, kontrol harian (`vendor-biaya-design.md:345-358`).
- Rekomendasi: masukkan ke Peta dampak VB: Meja dari `open_payables` (per ledger), butir tutup buku "Hutang usaha cocok" &
  "Hutang biaya cocok", Menara per ledger, konsolidasi `ap_biaya`.

**DP-06 · Templat berulang vs periode tertutup & tutup buku · Sedang**
- Bukti: job melahirkan semua periode terlewat mulai tertua (`vendor-biaya-design.md:262-264`), `bill_date` = tanggal lahir
  (`:265`), jurnal bertanggal K-13 (`:270`); posting diperiksa `preflight_posting` (`:211`).
- Dampak: draf untuk periode yang sudah ditutup tidak bisa diajukan; tidak ada butir tutup buku "draf berulang periode ini".
- Rekomendasi: draf periode tertutup → bertanda + pilihan tanggal periode terbuka berjejak; butir tutup buku peringatan.

**DP-07 · Penahan ubah jenis vendor (F10/V5) belum lengkap · Sedang**
- Bukti: hanya PO terbuka, kontrabon draf/menunggu, templat aktif (`vendor-biaya-design.md:150-152`; skrip `:381,386`);
  potongan retur beli tidak berlaku di ledger biaya (`:230-231`).
- Dampak: nota debit retur terbuka, uang muka tersisa (DP-02), voucher landed cost terbuka tertinggal tanpa jalan pakai.
- Rekomendasi: tambah penahan: nota debit belum dipotong, sisa uang muka/UMP, voucher landed cost terbuka, kontrabon usaha terbuka.

**DP-08 · Dua ambang untuk satu jalur kas manual (PKK vs F8) · Sedang**
- Bukti: `kontrol.kas_keluar_manual.batas_nominal` Rp1jt (`backend/config_catalog_kontrol.py:263-271`) dan `kas.batas_biaya_kas_manual`
  (`vendor-biaya-design.md:275-282`), dicek sebelum PKK (`:280`); usul pemilik keduanya Rp1jt (`:487`).
- Dampak: untuk akun beban, jalur PKK menjadi mati (semua > Rp1jt ditolak dulu); PD/LPJ tidak dijaga (`:459`).
- Rekomendasi: satu panel "Kas keluar manual" di Pusat Pengaturan dengan urutan berlaku jelas; validasi F8 ≥ batas PKK atau sebaliknya.

**DP-09 · Kartu "Opname kas jatuh tempo" & daftar kas tidak berpagar lokasi · Sedang**
- Bukti: pagar lokasi hanya kategori gudang dan bidang gudang (audit 06 W1; audit 02 celah 6); opname per rekening
  (`backend/routers/cash_counts.py:53-62`) tanpa saringan lokasi.
- Dampak: C8 (kasir hanya lokasinya, `2026-11-29_DAFTAR…:24`) tidak tercapai di Meja, Transaksi Kas, Opname, Dana tetap.
- Rekomendasi: sifat/izin "dibatasi lokasi kas" per peran, berlaku untuk `bank_accounts`, `cash_transactions`, `cash_counts`,
  `fund_transfers`, `ar_receipts` tunai, kartu Meja.

**DP-10 · Landed cost & ekspedisi tetap di Hutang Usaha · Rendah**
- Bukti: F9 "landed cost tetap dikapitalisasi" (`2026-11-29_DAFTAR…:225`); penyedia teks & hutang voucher ke 2-1100 (non-tujuan
  `vendor-biaya-design.md:38-40`; audit 04 `:49,105`).
- Dampak: hutang forwarder (vendor non-produk) tetap di neraca "Hutang Usaha" — bertentangan dengan F1.
- Rekomendasi: pemilik memutus (Q9); kapitalisasi (sisi debit) tidak menentukan akun hutang (sisi kredit).

**DP-11 · Tagihan biaya vs anggaran & kampanye · Rendah**
- Bukti: sasaran anggaran hanya dimensi akun (`backend/services/budget_service.py:839-849,852-859`); realisasi kampanye
  dibaca dari `campaign_id` (`backend/services/marketing_cost_service.py:37-56`).
- Dampak: tagihan biaya berakun pemasaran tanpa kampanye tak masuk realisasi kampanye; anggaran per lokasi showroom tidak ada.
- Rekomendasi: `campaign_id` opsional per baris tagihan biaya (atau akun kampanye hanya lewat tagihan kampanye).

**DP-12 · Jaminan sewa sebagai aset tidak lancar terbaca sebagai aset tetap · Rendah**
- Bukti: pertanyaan VB 4 (`vendor-biaya-design.md:496-497`); pilihan akun aset tetap = semua `1-2…` postable
  (`backend/services/fixed_asset_service.py:100-102`); arus kas `1-2…` = investasi (`backend/services/cash_flow_service.py:51`).
- Rekomendasi: bila akun jaminan tidak lancar dipakai, kecualikan dari pemilih aset tetap dan beri klasifikasi arus kas sendiri.

### 2.4 G-BARU

**BR-01 · Rancangan showroom & kas per lokasi belum ada · Tinggi**
- Dasar: C1–C8 (`2026-11-29_DAFTAR…:15-24,53-56`); antrean L4 (`:305`). Isi wajib di luar celah audit 02:
  (a) PT pemilik showroom satu (C1) padahal lokasi bisa dipakai gudang PT lain (`02_…:16-19`) → C2 lintas PT lewat antar-PT;
  (b) rekening otomatis/tautan: kontrol `ubah_rekening` (`backend/services/bank_account_change_service.py:23-25`), satu kas kecil
  per lokasi tanpa penjaga atomik (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:112-113`), penetapan kas lama (DP-01);
  (c) lokasi jual (DP-03); (d) C5(1) jual kecil tunai: jalur lama tanpa SJ harus ditutup (CC-03); (e) C5(2) belanja dari kas
  kecil (Q8); (f) C6 (BR-02); (g) C7 rekap per lokasi butuh potret `site_id`; (h) C8 pagar (DP-09); (i) kartu Meja, notifikasi,
  butir tutup buku; (j) hub Kas & Bank sudah 6 tab tampil (`frontend/src/config/hubTabs.js:172-195`) → layar baru = chip.

**BR-02 · C6: opsi setoran showroom & pengaturannya · Tinggi**
- Pemilik minta solusi lengkap dengan beberapa opsi (`2026-11-29_DAFTAR…:22,56`). Belum ada dokumen setor kasir selain
  Pindah Dana umum (`backend/routers/fund_transfers.py:52-93`) dan setoran titipan sales (`backend/services/cash_holding_service.py:1-9`).
- Usulan opsi (untuk rancangan): **A** setor harian ke bank PT lewat Pindah Dana kasir→bank, nominal usulan = saldo − modal
  kembalian, opname wajib sebelum setor, "dalam perjalanan" 1-1150 bila bank masuk H+1; **B** kirim ke pusat (kasir → kas besar
  PT pusat), lalu pusat setor; **C** campuran (bawaan A, B bila bank tutup). Pengaturan: mode (A/B/C), modal kembalian, batas
  saldo (peringatan Meja + pemberitahuan), tenggat jam setor, opname wajib sebelum setor (ya/tidak), toleransi selisih (NL-02).

**BR-03 · Paket "keamanan lebih longgar" belum dirancang · Sedang**
- Bukti: tafsiran pelaksana (`2026-11-29_DAFTAR…:47-50`); kode & bawaan IZ-01; VPS menyimpan daftar sendiri sehingga bawaan
  baru tidak berlaku (`docs/superpowers/plans/2026-11-27-kas-bank-1-hasil.md:141-143`, `-2-hasil.md:103-104`,
  `2026-11-28-kas-bank-3-hasil.md:183-185`, `-4-hasil.md:128-129`).
- Isi: izin putus-sendiri, ubah bawaan, migrasi isian VPS (data nyata = STOP & ASK), revisi VB/E7, uji peran kustom.

**BR-04 · Layar penetapan kas lama (B5) belum ada · Sedang**
- Bukti: penetapan hanya otomatis saat rekening sejenis kedua lahir (`backend/services/bank_service.py:253-300,664`); tidak ada
  rute penetapan manual (grep `tetapkan_kas_tanpa_rekening` di `backend/routers`: nihil); keadaan ambigu menahan opname & isi
  ulang (`:335-348`); PT mode per rekening butuh jurnal pindah akun (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:144-148`).
- Rekomendasi: layar per PT × jenis kas: pratinjau kas lama, pilih rekening, dua orang (aksi baru), jurnal pindah akun bila mode per rekening.

**BR-05 · Butir tutup buku B10 dan butir kas lain belum ada · Sedang**
- Bukti: 13 butir (`backend/services/closing_checklist.py:81,88,99,109,137,146,157,168,204,258,279,289,309`), tanpa PKK menunggu;
  diparkir (`docs/superpowers/plans/2026-11-27-kas-bank-2-hasil.md:77-78,85`), disetujui B10 (`2026-11-29_DAFTAR…:147`).
- Rekomendasi: butir "PKK menunggu", "opname berselisih menunggu", "titipan sales belum disetor", "kasir di atas modal/belum
  setor" (setelah BR-02), "hutang cocok" (DP-05). Perbaiki sekalian CC-05.

**BR-06 · Jalan menu B12 belum dibuat dan perlu diperluas · Rendah**
- Bukti: tab tersembunyi `kas-per-rekening` dan `uang-muka-pemasok` beralias Kas & Bank (`frontend/src/config/hubTabs.js:186,194`),
  tetapi rutenya `accounting.manage` (`backend/routers/cash_account_cutover.py:49`, `backend/routers/supplier_advance_cutover.py:54`);
  daftar uang muka terbuka butuh `cash.view` (`backend/routers/supplier_advance_cutover.py:93`). B12 hanya menyebut akun per rekening
  (`2026-11-29_DAFTAR…:149`).
- Rekomendasi: jalan dari Akuntansi untuk kedua alat; pindah saldo uang muka juga dari Hutang.

### 2.5 G-CACAT

**CC-01 · B7 belum dipasang: refund uang muka pemasok lewat kasus lintas PT · Tinggi**
- Bukti: cek memakai `suppliers.advance_balance` (satu angka semua PT) (`backend/services/finance_case_actions.py:584-595`;
  `backend/services/supplier_advance_service.py:11-12`), pengurang global (`backend/services/finance_case_actions.py:1078-1087`),
  lalu Cr `akun_uang_muka_pemasok` PT kasus (`:1090-1105`). B7 disetujui (`2026-11-29_DAFTAR…:144`).
- Dampak: refund di PT B atas uang muka PT A → 1-1410/1-1400 PT B negatif, PT A lebih; risiko naik karena VB memaksa vendor
  non-produk `entity_id="all"` (`vendor-biaya-design.md:144`).
- Rekomendasi: cek terhadap sisa per (pemasok, PT) dari buku pembantu (`supplier_advance_service`), tolak bila PT ≠ asal; uji.

**CC-02 · Hutang ditulis ke akun kontrol tanpa dokumen pembantu · Sedang**
- Bukti: pilihan akun bayar ongkir retur memuat semua kewajiban `2-1…` termasuk 2-1100 (`backend/services/return_logistics_service.py:34-46`),
  pemeriksaan simpan hanya keanggotaan daftar (`:152-153`), tanpa `assert_no_control_accounts`. Aset "Dibeli secara hutang"
  ke `aset.sumber_hutang` bawaan 2-1100 (`backend/services/gl_mapping_registry.py:207-208`; `backend/services/fixed_asset_service.py:48-52,111-124`)
  tanpa pemasok/tagihan. Rekonsiliasi hutang tidak menghitung keduanya (`backend/routers/vendor_bills.py:181-223`); pintu bayar
  hanya tagihan/kontrabon; jurnal manual ke akun kontrol ditolak bawaan (`backend/config_catalog_period.py:38`; `backend/services/gl_service.py:735-748`).
- Dampak: hutang tak bisa dibayar lewat pintu baku, selisih "unexplained"; sesudah VB, 2-1120 ikut ditawarkan.
- Rekomendasi: keluarkan akun kontrol dari pilihan ongkir; hutang aset & ekspedisi lewat tagihan biaya vendor (VB).

**CC-03 · Penjualan tunai tanpa SJ masih Dr Kas Besar, bukan kas kasir · Sedang**
- Bukti: `post_sales_order` cabang tunai → `akun_kas_tanpa_dokumen(…, "kas_besar")` (`backend/services/gl_service.py:1967-1972,292-301`);
  kwitansi tidak dibuat untuk pesanan tunai tanpa SJ (`backend/services/ar_receipt_service.py:507-518`). R6 diparkir "sampai paket
  C1" (`docs/superpowers/plans/2026-11-27-kas-bank-1-hasil.md:86`), tetapi KB-3 tidak menutupnya.
- Dampak: uang jual kecil showroom (C5(1)) masuk akun kas besar tanpa dokumen kas; opname kasir & rekap lokasi tidak melihatnya.
- Rekomendasi: tutup jalur lama untuk PT berkasir (wajib kwitansi ke kasir) atau beri dokumen kas kasir.

**CC-04 · Jejak "putus sendiri" selalu `approve` · Rendah**
- Bukti: `amx.record(…, action="approve", …)` untuk semua aksi (`backend/services/dual_control.py:155-161`); dicatat
  (`docs/superpowers/plans/2026-11-28-kas-bank-3-hasil.md:162`).
- Dampak: dengan bawaan longgar, tolak/batal sendiri tercatat sebagai setuju.
- Rekomendasi: teruskan aksi sebenarnya ke `tolak_bila_pelaku_sama`.

**CC-05 · Meja "Hutang jatuh tempo" melewatkan tagihan tanpa PO · Rendah**
- Bukti: hanya PO ber-`payment_due_date` (`backend/services/work_desk_service.py:714-727`).
- Dampak: tagihan kampanye, jasa makloon, voucher landed cost (dan nanti tagihan biaya) tak pernah tampil jatuh tempo.
- Rekomendasi: baca `open_payables`.

**CC-06 · Butir "Uang muka cocok" menilai keadaan hari ini, bukan akhir periode · Rendah**
- Bukti: kalimat "(keadaan hari ini)" (`backend/services/closing_checklist.py:221-230`); butir lain memakai `k.end` (`:174`).
- Dampak: menutup Oktober di pertengahan November memberi sinyal salah.
- Rekomendasi: hitung per `k.end` atau beri label tegas di layar.

## 3. (a) Tabel prioritas

| # | ID | Jenis | Kep. | Ringkas | Tindakan |
|---|---|---|---|---|---|
| 1 | IZ-01 / BR-03 | IZIN/BARU | Tinggi | Bawaan "Admin pun dua orang" vs "longgar dulu" | Paket izin putus-sendiri; revisi VB/E7 sebelum dibangun |
| 2 | DP-02 | DAMPAK | Tinggi | 1-1410 / UMP / 1-1420 belum satu sumber | Pembantu tunggal + potret akun sejak E7 |
| 3 | CC-01 | CACAT | Tinggi | B7 belum: refund uang muka lintas PT | Cek sisa per (pemasok, PT) |
| 4 | DP-01 | DAMPAK | Tinggi | Pindah saldo belum jalan; showroom memicu penetapan | Urutan per PT + preflight |
| 5 | DP-03 | DAMPAK | Tinggi | Kasir dari lokasi ambil ≠ lokasi jual | `selling_site_id` |
| 6 | BR-01 / BR-02 | BARU | Tinggi | Rancangan showroom + opsi C6 | Tulis rancangan (berisi Peta dampak) |
| 7 | CC-02 | CACAT | Sedang | Hutang ke akun kontrol tanpa dokumen | Tutup pilihan; lewat tagihan biaya |
| 8 | DP-05 / CC-05 | DAMPAK | Sedang | Pembaca hutang di luar VB | Masukkan Peta dampak VB |
| 9 | IZ-02 | IZIN | Sedang | `cash.*` kasar | Pecah sumber daya, preset sama |
| 10 | CC-03 | CACAT | Sedang | Jual tunai tanpa SJ → kas besar | Tutup jalur lama di PT berkasir |
| 11 | IZ-03 | IZIN | Sedang | KB tanpa Aturan Persetujuan | Jenis persetujuan baru |
| 12 | IZ-04 | IZIN | Sedang | PD atas nama orang lain | Aksi `create_for_other` |
| 13 | DP-04 | DAMPAK | Sedang | Kasir bebas untuk pengeluaran | Jalur keluar per jenis kas |
| 14 | DP-07 | DAMPAK | Sedang | Penahan ubah jenis vendor | Tambah penahan |
| 15 | DP-06 | DAMPAK | Sedang | Berulang vs periode tertutup | Aturan tanggal + butir |
| 16 | DP-08 | DAMPAK | Sedang | Dua ambang kas manual | Satu panel, urutan jelas |
| 17 | DP-09 | DAMPAK | Sedang | Pagar lokasi kas | Sifat/izin lokasi kas |
| 18 | NL-01 | NILAI | Sedang | Pita umur hutang tertanam | `ap.aging_buckets` |
| 19 | NL-02 | NILAI | Sedang | Selisih opname tanpa toleransi | Batas + toleransi per PT |
| 20 | NL-03 | NILAI | Sedang | Nilai C6 & dana tetap tanpa tanggal | Bidang rekening + kunci PT |
| 21 | BR-04 | BARU | Sedang | Layar B5 | Layar penetapan |
| 22 | BR-05 | BARU | Sedang | Butir tutup buku B10 dkk. | 5 butir |
| 23 | IZ-05 | IZIN | Sedang | Bayar/uang muka campur jenis | Cakupan ledger |
| 24 | IZ-06, IZ-07, NL-04…NL-07, DP-10…DP-12, BR-06, CC-04, CC-06 (12 butir) | campuran | Rendah | lihat §2 | Dikerjakan bersama paket terkait |

## 4. (b) Perubahan wajib pada rancangan terencana

### 4.1 `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md`
1. Tambah bagian **Peta dampak** (prinsip 3): minimal Meja Keuangan, Menara, tutup buku, konsolidasi, kontrabon & pengingat,
   kasus keuangan, ongkir retur, aset, landed cost, kampanye, anggaran, E7, KB-4 pindah saldo, kas manual/PKK, Asisten (DP-05,
   DP-08, DP-10–DP-12, CC-02, CC-05).
2. §5.4 & §11.6: hapus "masuk bawaan `kontrol.admin_tetap_dua_orang`" (`:217-218,472-473`); ikuti paket BR-03; potret
   keputusan "butuh orang kedua" saat diajukan (NL-04).
3. §2 bukan-tujuan "persetujuan berjenjang per peran" (`:40`): ganti menjadi "jenjang lewat Aturan Persetujuan `vendor_bill.biaya`,
   bawaan satu jenjang" (prinsip 1/2).
4. §5.6: akun uang muka dipotret di setiap dokumen; pindah saldo KB-4 dipisah per `vendor_kind`; `uang_muka_cocok` +
   "Uang muka terbuka" memuat 1-1420; `uang_muka_tersedia` mengecualikan jaminan (DP-02).
5. §5.1 & §6: penahan ubah jenis/skrip F10 + nota debit terbuka, sisa uang muka, voucher landed cost terbuka, kontrabon usaha (DP-07).
6. §5.7: aturan draf untuk periode tertutup; butir tutup buku draf berulang; hari pengingat dari pengaturan (DP-06, NL-07).
7. §5.12: pita umur dari `ap.aging_buckets` (NL-01); Meja "Hutang jatuh tempo" dari `open_payables`; butir tutup buku
   "Hutang usaha/biaya cocok"; Menara per ledger (DP-05).
8. §5.8: satu panel PKK + F8 dengan urutan; validasi antar-nilai (DP-08).
9. §5.9: pisahkan bayar per ledger atau catat keputusan (IZ-05); kalimat "Finance atau Admin" → pemegang izin (IZ-07).
10. Bukan-tujuan aset/landed cost (`:38-40`): tetap boleh, tetapi tambahkan penjaga — akun kontrol 2-1100/2-1120 tidak boleh
    dipakai jalur tanpa dokumen pembantu (CC-02); sebut keputusan Q9/Q10.
11. Pertanyaan 4 jaminan: bila aset tidak lancar, kecualikan dari pemilih aset tetap dan arus kas investasi (DP-12).
12. Vendor `entity_id="all"`: semua pembaca uang muka per (vendor, PT), bukan `advance_balance` (CC-01).

### 4.2 `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` — Bagian 3 (E7)
1. Tambah **Peta dampak** E7: KB-4 pindah saldo & penahannya, butir `uang_muka_cocok`, kasus refund, kontrabon, bayar tagihan,
   VB-4 1-1420, kartu pemasok.
2. `:178-179`: ganti `akun_uang_muka_pemasok(PT)` dengan `akun_uang_muka_vendor(PT, vendor)` dan **potret akun di UMP** sejak
   bagian 3 dibangun; sediakan bidang `jenis` (uang_muka|jaminan) agar VB-4 tidak mengubah skema.
3. `:174` & `:313-316`: bawaan dua orang + admin-tetap mengikuti paket BR-03 (izin putus-sendiri), bukan nama peran.
4. `:194-195` pengembalian lewat kasus: pasang B7 (cek sisa per PT dari buku pembantu, tolak PT lain) — sekaligus menutup CC-01.
5. `:180-182` `uang_muka_tersedia`: saring jaminan & ledger; reklas kasus `finance_case_actions.py:575-580` lewat pembantu hutang/uang muka.
6. `:254-257` izin: cakupan ledger (IZ-05); aturan penyebaran izin disamakan dengan VB (IZ-06).

## 5. (c) Pertanyaan pemilik yang mengubah apa yang dibangun (baru)

| No | Pertanyaan | Usul | Mengubah |
|---|---|---|---|
| Q1 | "Longgar dulu": empat aksi kas yang kini "Admin pun dua orang" (kas keluar > batas, selisih opname, pindah saldo kas, pindah saldo uang muka) ikut dilonggarkan? B8/B11 sebelumnya "ya, termasuk Admin". | Longgarkan kas keluar & selisih opname; pindah saldo sekali-per-PT tetap dua orang | IZ-01, BR-03, VB, E7 |
| Q2 | Hak "boleh memutus buatan sendiri" diberikan sebagai izin: hanya preset Admin, atau juga Finance (PT dengan satu orang Finance)? | Preset Admin; Finance bisa ditambah per peran | BR-03 |
| Q3 | Urutan per PT: pindah saldo uang muka pemasok (B4) sebelum atau sesudah reklasifikasi vendor biaya (F10)? | F10 dulu, lalu B4 dipisah per jenis | DP-02 |
| Q4 | Showroom: kasir dipilih menurut **lokasi jual**, walau barang diambil dari gudang/PT lain (C2)? Uang masuk kasir PT showroom, barang PT lain lewat antar-PT? | Ya, lokasi jual | DP-03, BR-01 |
| Q5 | Setor showroom (C6): opsi A/B/C mana bawaan; ke rekening bank tetap per showroom atau dipilih; tenggat jam; besar modal kembalian per showroom? | A bawaan, rekening tetap, H+0 | BR-02, NL-03 |
| Q6 | Kasir boleh membayar biaya/pemasok dari uang pelanggan, atau hanya setor & refund retur? | Hanya setor & refund | DP-04 |
| Q7 | Selisih opname kecil (mis. ≤ Rp5.000) dibukukan kasir tanpa orang kedua? | Ya, angka = pengaturan per PT | NL-02 |
| Q8 | C5(2) "pembelian kecil dari kas kecil" termasuk barang yang masuk stok (perlu "Beli tunai" PO cepat), atau hanya biaya? | Hanya biaya; barang lewat Beli tunai | BR-01 |
| Q9 | Hutang forwarder/ekspedisi (landed cost, ongkir retur) ke vendor non-produk: Hutang Biaya bervendor atau tetap Hutang Usaha? | Hutang Biaya bervendor; biaya tetap dikapitalisasi | DP-10, CC-02 |
| Q10 | Aset dibeli secara hutang dicatat lewat tagihan vendor (bisa dibayar & masuk kartu vendor)? | Ya | CC-02 |
| Q11 | Siapa boleh membuat PD atas nama karyawan lain? Batas PD terbuka per orang berlaku gabungan semua PT atau per PT? | Izin khusus (preset Finance/Admin/Manajer); per orang gabungan dengan satu angka grup | IZ-04, NL-05 |
| Q12 | Jenjang persetujuan per nominal untuk kas keluar, selisih opname, Pindah Dana perlu sekarang? | Sediakan wadahnya, bawaan satu jenjang | IZ-03 |
| Q13 | Pecah izin `cash` (kas manual, Pindah Dana, opname, isi ulang) dengan pemegang lama otomatis mendapat semuanya? | Ya | IZ-02 |

## 6. Catatan metode
- Dibaca: dua daftar keputusan, audit 02/04/05/06, lima laporan hasil, dua rancangan terencana; kode di HEAD lewat `grep`/`sed`
  pada berkas yang dirujuk. Tidak menjalankan server/uji. Baris yang dikutip dari laporan/rancangan ditandai berkasnya.
- Butir yang sudah ada di audit lain hanya dirujuk: P5 (nama `admin` di kontrol dua orang), W1 (pagar lokasi kategori gudang),
  A2-1/A2-10 (pita umur & cakrawala Meja), audit 02 §6 celah 1–7, audit 04 §4.3.
- `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md` sedang dikerjakan agen lain (pohon kerja berubah selama analisis); tidak dibaca/diubah.
