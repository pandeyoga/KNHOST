# Tinjauan akhir G6: kursi 2 (tutup buku, hutang, tagihan berulang, tagihan dari mutasi, aset)

- Pohon: `wtRvG6`, detached di `a4061bc`.
- Diff gelombang: `8287c67..a4061bc`, dibaca dari paket `g6fin/lane-tutup.diff` (13.825 baris).
- Cakupan: G6-A (VB-3 templat berulang, butir tutup buku T7/T9, T1–T4 batal tagihan/bayar/kontrabon) dan G6-C (RB-2
  tagihan dari mutasi, AT-2 siklus aset, satu layanan batal bayar).
- Cara baca:
  - layanan baru dibaca utuh: `recurring_template_service`, `kas_void_klaim`, `bill_payment_void_service`, rute templat;
  - bagian diff lainnya dibaca per hunk: `closing_checklist`, `ap_payment_service`, `bank_line_booking_service`,
    `expense_bill_service`, `contra_bon_service`, `journal_proposal_service`, `posting_registry`, `gl_service`
    (pelepasan), `fixed_asset_service` (lepas, ADP, pelunasan, susut bulan lepas), `scheduler_service`,
    `cash_flow_service`, `depreciation_methods`, `indexes`, `nominal_registry`, `routers/vendor_bills`,
    `routers/fixed_assets`;
  - frontend hanya diperiksa untuk tanggal bawaan (`todayWib`) dan isian pihak.
- Probe ada di `g6fin/probe-tutup/` dan dijalankan dari akar `wtRvG6` dengan venv311, `-n 0`.
- Tidak ada server yang dinyalakan, gate tidak dijalankan, dan tidak ada commit.

## 1. Putusan

**Siap dengan perbaikan.**

Fokus 1 (UTC vs WIB): produk tidak cacat.
- Di jalur kursi ini, tanggal buku selalu `book_date.tanggal_buku()` (WIB):
  - job dan validasi templat berulang;
  - `periodic_posting`, preflight periode, dan tanggal lepas aset;
  - penjadwal (zona Asia/Jakarta);
  - layar (`todayWib`).
- Probe berjam tetap `2026-11-30T17:20Z` hijau 5/5 (`test_pt_jam_batas.py`).

Yang rusak adalah ujinya:
- 16 uji G6 adalah **bom waktu kalender**. Uji itu merah permanen mulai 1 Des 2026 00:00 WIB, bukan hanya pukul
  00.00–07.00 WIB.
- 2 uji G5-B rapuh pada jendela UTC/WIB setiap tanggal 1.

Suite penuh pada pohon akhir tidak bisa hijau sebelum uji itu diperbaiki (I-1).

Ledger G6-C M1 (kas pelepasan yatim) masih merah di `a4061bc` dan wajib ditutup di gelombang ini (M-1). Perbaikannya
murah, dan akibatnya uang senyap.

Tidak ada temuan Critical.

### Yang sudah baik (diperiksa, bukan hanya dibaca)

- **Satu tanggal buku WIB.**
  - `recurring_template_service._hari_ini` dan `_mulai` (bulan ini) memakai WIB.
  - `lahirkan()` tanpa argumen pada 00:20 WIB melahirkan draf 1 Des.
  - Draf jurnal bertanggal 31 Des.
  - Jurnal tagihan bertanggal 1 Des.
  - Lepas tanpa tanggal bertanggal 1 Des.
  - Susut bulan lepas Desember lolos `assert_period_started` (WIB).
  - Bukti: probe J0–J3 hijau.
- **Satu pintu batal bayar.**
  - Per tagihan, tagihan biaya, dan tagihan dari mutasi memakai `bill_payment_void_service`.
  - Potongan uang muka G5-B lewat `uang_muka_pemakaian_service.batalkan_potongan`.
  - Kontrabon memakai `contra_bon_service.void_payment` di atas `kas_void_klaim` yang sama.
  - Tidak ada penulis `payments.$.voided` lain (grep).
- **Pihak D di jurnal baru A/C.** Probe `test_pt_pihak.py` hijau. Baris 2-1120 membawa `party_id` pemasok di:
  - jurnal tagihan dari draf berulang;
  - pembalik kas batal bayar (`cash_transaction_void`, lewat `kas_void_klaim`);
  - pembalik batal tagihan (`vendor_bill_reversal`).
- **Piutang pelepasan tidak bisa dipetakan ke akun kontrol.**
  - `aset.piutang_pelepasan` dan `aset.dalam_penyelesaian` ber-`tolak_kontrol=True` (`gl_mapping_registry.py:301-308`).
  - Jadi 1-1270 (akun kontrol sejak G6-D T5) ditolak saat dipetakan. Pertanyaan "piutang 1-1270?" di berkas kursi
    terjawab.
- **Aset menghormati tutup buku A.** PERIKSA periode ada sebelum efek di:
  - Lepas (`_preflight_period` + `preflight_pelepasan`);
  - susut bulan lepas (`preflight_posting` per periode);
  - selesaikan ADP (`_preflight_period` + `preflight_entry`);
  - pelunasan piutang pelepasan (`create_cash` → `preflight_posting`);
  - pembalik batal tagihan berbaris aset (`_periksa_pembalik`).
  - Pindah lokasi tanpa jurnal.
- **Idempotensi draf berulang.**
  - Ada klaim CAS `next_period` + token, id tetap, dan `uq_recurring_key` (wajib-ada).
  - Duplikat selain kunci draf dilempar dan templat tidak maju (perbaikan T8 I-1).
  - Tanggal di periode tertutup dipindah ke tanggal terbuka pertama dengan jejak `dipindah_dari`, dan tampil di butir
    `draf_berulang`.
  - Jeda lalu lanjut tidak menyusul.
- **Kontrol dua orang draf.**
  - Draf tagihan lewat `expense_bill_service.ajukan`: potret kontrol, pembanding = pembuat templat + pengubah templat
    + pengaju.
  - Draf jurnal lewat `journal_proposal_service.setujui`: pembanding = pengusul + pengubah draf; klaim draf bersyarat
    `updated_at`.

## 2. Temuan

### Critical

Tidak ada.

### Important

#### I-1. 16 uji G6 adalah bom waktu kalender (merah permanen sejak 1 Des 2026 WIB), dan 2 uji G5-B rapuh di jendela UTC/WIB tanggal 1

Produk konsisten. Cacatnya ada di uji.

**Berkas:baris**

- `backend/tests_mem/test_G6A_T8_tagihan_berulang.py`:
  - `:34-36,54`: `mulai` bawaan = `_bulan_ini()`, yaitu bulan WIB jam nyata;
  - `:94-95` dan seterusnya: tanggal lahir tertulis mati `2026-11-30`, `2027-01-20`, dan seterusnya.
  - Mulai Desember, templat bermula `2026-12`, sehingga `lahirkan(2026-11-30)` tidak melahirkan apa pun. Ada 11 uji:
    U1–U8, U10, U12, U13.
- `backend/tests_mem/test_G6A_T9_jurnal_berulang.py`:
  - `:33-35,41` dengan `:100,123,158,207` (pola yang sama);
  - 4 uji gagal mulai Desember (U1_U3, U4, U6, U8);
  - U5 ikut gagal mulai 10 Jan 2027, karena `berakhir="2027-01-10"` sudah lewat.
- `backend/tests_mem/test_G6C_T8_lokasi_aset.py:32,79`:
  - aset diperoleh `2026-11-02` lalu dilepas tanpa tanggal (= hari ini);
  - mulai Desember, November belum disusutkan, sehingga Lepas 409 "penyusutan tertinggal". Ini perilaku R1.9
    (ruling T11), bukan galat jam.
  - Probe J4 memastikan kalimat 409-nya, dan J3 menunjukkan Lepas 200 bila November disusutkan dulu.
- `backend/tests_mem/test_G5B_T7_kembali_hangus.py:110` dan `test_G5B_R1_2_batal_potongan.py:149`:
  - uji menutup periode `now_iso()[:7]` (bulan **UTC**);
  - hangus / pembalik potongan bertanggal `tanggal_buku()` (WIB, lewat `_insert_entry` → `tanggal_buku`);
  - pada pukul 00.00–07.00 WIB tanggal 1, keduanya beda bulan, sehingga 200, bukan 409.

**Skenario gagal**

Suite penuh pada pohon akhir hari ini (30 Nov 17:xx UTC = 1 Des WIB) sudah merah 18. Mulai sekarang, setiap
jalankan sesudah 1 Des 2026 merah 16; mulai 10 Jan 2027 merah 17. Gate dan suite penutupan G6 tidak bisa hijau.

**Probe**

Plugin `geser_waktu`, lima berkas di atas atau seluruh `test_G6A_*` + `test_G6C_*`:

| Jam (UTC) | Hasil | Berkas keluaran |
|---|---|---|
| `2026-11-30T17:20` | 18 gagal (sama dengan temuan lead) | – |
| `2026-11-30T05:00` | 35 lulus | – |
| `2026-12-15T05:00` | 16 gagal / 142 lulus | `probe-tutup/run_1215.txt` |
| `2027-02-15T05:00` | 17 gagal | `probe-tutup/run_0215.txt` |
| `2026-12-31T17:20` | 18 gagal | – |
| `2026-11-20T05:00` | 167 lulus, 0 gagal (`test_G6A_*` + `test_G6C_*` + dua berkas G5B) | `probe-tutup/run_1120.txt` |

Jadi satu-satunya sebab merah adalah jam.

`probe-tutup/test_pt_jam_batas.py` (jam tetap 17:20Z) **5 lulus**: J0 hari ini WIB, J1 draf tagihan 1 Des, J2 draf
jurnal 31 Des, J3 lepas 1 Des, J4 409 tunggakan November. Ini bukti produknya konsisten.

**Usul perbaikan**

- Bekukan jam per modul T8/T9 dengan fixture `time_machine.travel("2026-11-20T05:00:00+00:00", tick=True)` (pola
  `jam_tetap` di probe J). Atau turunkan semua tanggal dari `_bulan_ini()`. Pembekuan lebih sederhana dan tidak
  mengubah harapan.
- G6C T8 U4: beri `date` November pada Lepas, atau jalankan penyusutan November dulu.
- G5-B U3 (dua berkas): `period_key=tanggal_buku()[:7]`.
- Saran proses: tambahkan satu putaran uji lintas ber-`GESER_WAKTU` di batas bulan (17:20Z hari terakhir) ke
  pemeriksaan penutupan gelombang.

### Minor

#### M-1. Ledger G6-C M1 masih terbuka: kas hasil pelepasan yatim bila proses mati di antara `create_cash` dan penanda niat

Triage: **wajib sekarang**.

**Berkas:baris**

- `backend/services/fixed_asset_service.py:1417-1436`: `create_cash` meng-upsert kas, lalu penanda
  `disposal_intent.cash_txn_id` ditulis sesudahnya.
- `:1338` `_lepas_berefek` dan `:1366` cabang ambil alih memakai penanda itu.
- `posting_registry` `fixed_asset_disposal.failed_query` juga memakai penanda itu.

**Skenario**

1. Proses mati tepat sesudah kas Rp 5 jt tersimpan.
2. Aset tertahan `disposing` + `disposal_gl_status: pending`, tanpa penanda.
3. Akibatnya:
   - (a) aset itu tidak tampil di Posting Gagal;
   - (b) sesudah 10 menit, Lepas berikutnya mengambil alih. Bila Lepas ulang tanpa hasil, hasilnya 200 `disposed`:
     jurnal pelepasan rugi 9 jt tanpa baris kas, sementara kas Rp 5 jt tetap `posted`/`not_required` tanpa jurnal
     mana pun. Buku kas ≠ buku besar, tanpa jejak di layar mana pun.

**Probe**

`probe-tutup/test_pt_m1_kas_pelepasan.py`: **2 merah**.
- M1a: tidak terlihat di Posting Gagal.
- M1b: kas `PRM1/CASH-00002` Rp 5.000.000 posted, 0 jurnal sendiri; jurnal lepas
  `[1-2100 Cr 12 jt, 1-2900 Dr 3 jt, 6-9500 Dr 9 jt]`.

**Usul**

- Tulis id kas tetap `cash_ledger.cash_id("fixed_asset_disposal", aset, "in", seq)` ke niat dalam tulisan klaim
  `disposing`, yaitu niat sebelum efek.
- `resume_disposal` (`:1452`) memastikan kas ada lewat `create_cash` yang sama (idempoten per id tetap) sebelum
  jurnal.
- Alternatif paling kecil: di cabang ambil alih (`:1366`), kas tidak-`void` di id tetap = "berefek" → 409
  `PESAN_LEPAS_TERTAHAN`, dan tulis id itu ke niat supaya tampil di Posting Gagal.

#### M-2. Butir tutup buku G6-A T7 membandingkan stempel UTC mentah dengan akhir hari tanpa zona

**Berkas:baris**

- `backend/services/closing_checklist.py:271` `tunai_belum_disetor`: `received_at <= "<akhir>T23:59:59.999999"`.
- `closing_checklist.py:252` `kas_menunggu`: `txn_date` kas keluar manual, yang terisi `now_iso()` bila tanggal tidak
  diketik.
- `received_at` titipan = `receipt_date` atau `now_iso()` UTC (`cash_holding_service.py:202`;
  `ar_receipt_service.py:748`).

**Skenario**

Titipan atau PKK yang lahir pada 1 Des 00.00–06.59 WIB (stempel `…-11-30T17:xxZ`) tercantum di daftar periksa
**November** sebagai menunggu atau belum disetor. Akibatnya hanya peringatan di bulan yang salah, tidak memblokir.

**Probe**

`probe-tutup/test_pt_lintas.py::test_K1`: **merah**. `TTP-PROBE-K1` (received_at `2026-11-30T17:20Z`) tercantum di
butir November.

**Usul**

Ambil kandidat dengan batas longgar (≤ akhir hari berikutnya), lalu saring di Python dengan
`tanggal_buku(nilai) <= k.end`. Atau simpan tanggal buku WIB di dokumen saat lahir.

#### M-3. Templat dan draf jurnal berulang membuang pihak baris (G6-A T9 × G6-D T6)

**Berkas:baris**

- `backend/services/journal_proposal_service.py:130` `_baris` hanya menyalin `account_code/debit/credit/description`.
- Dipakai di templat (`periksa_isi_templat`), draf lahir (`draf_dari_templat`), dan ubah draf (`ubah_draf`).
- Layar draf (`JournalProposalsPanel.jsx:189-195`) dan `RecurringTemplateModal.jsx` tidak punya pemilih pihak.

**Skenario**

- (a) Jurnal berulang di akun pihak opsional (1-1400 PD/uang muka karyawan, 2-1650 hutang reimburse, 1-1290 kurang
  kas) selalu terposting tanpa pihak.
- (b) Di PT yang menyalakan `gl.jurnal_manual_akun_kontrol=izinkan`, templat di akun pihak wajib ditolak 400 "wajib
  memilih pemasok", padahal form templat tidak bisa mengisinya.

Uang tetap aman: cek harian tidak menghitung akun opsional, dan akun wajib ditolak di depan.

**Probe**

`test_pt_lintas.py::test_K2`: **merah**. `_baris` membuang `party_type/party_id`.

**Usul**

Pertahankan `party_type/party_id` di `_baris`; `create_manual_entry` sudah memeriksanya lewat
`_periksa_pihak_manual`. Lalu tambahkan pemilih pihak di dua layar. Pilihan lain: tolak akun pihak di templat dengan
kalimat yang jelas.

#### M-4. Batal bayar selalu menulis `payment_status: "unpaid"`

**Berkas:baris**

`backend/services/bill_payment_void_service.py:145`: `payment_status: "unpaid"` ditulis walau tagihan masih punya
pembayaran lain yang sah (seharusnya `partial`).

**Akibat**

Tidak ada. Pembaca menghitung ulang lewat `bill_financials`, dan kueri memakai `!= "paid"`. Field simpanannya saja
yang menyesatkan ekspor mentah.

**Usul**

Hapus field itu dari `$set`, atau hitung dari `bill_financials` sesudah `$inc`.

## 3. Triage ledger

| Butir ledger | Putusan | Alasan |
|---|---|---|
| **G6-C M1**: kas pelepasan ditulis sebelum penanda | **WAJIB sekarang** | Masih merah di `a4061bc` (M-1). Uang senyap (kas ≠ buku besar, tak terlihat di Posting Gagal), dan perbaikannya 3–6 baris + 1 uji. |
| **G6-C M2**: pesan ulang batal sesudah pembalik tagihan gagal | Aman ditunda ke G9 | Hanya galat infrastruktur, karena pembalik tagihan sudah di-PERIKSA. Buku konsisten, dan jalan pulih ada (Batalkan di Hutang, lalu Catat lagi). Masalahnya teks. |
| **G6-C M3**: FA-6 menghitung pelunasan berjurnal kas gagal | Aman ditunda | Positif-palsu invarian hanya pada keadaan Posting Gagal yang sah, dan tidak ada di data acuan. Murah, jadi boleh ikut bila berkas disentuh. |
| **G6-C M4**: niat bayar hanya dianotasi `voided_*` | Aman ditunda | Perilaku benar; ini soal deskripsi. Catatan: niat `done` + kunci tetap per generasi adalah sebab replay di M2. |
| **G6-A M1**: batal bayar terputus sesudah pembalik terbit → 409 "Tidak ada yang dibatalkan" | Aman ditunda ke G9, dengan catatan | Probe `test_pt_a_m1.py` (lulus, keadaan antara dicetak): 409 "…Tidak ada yang dibatalkan", kas `void` + `void_klaim` + `void_gl_status=failed`, 1 pembalik terbit, tagihan tetap `paid` 700.000, dan tidak muncul di Posting Gagal. Mengulang Batalkan → 200, tetap 1 pembalik, tagihan terbuka. Jadi pulih sendiri bila diulang, dan selisih GL hutang ≠ pembantu (pembalik berpihak, probe P1) tertangkap cek harian G6-D. Kalimat 409-nya **salah** (sesuatu sudah dibalik). Bila `kas_void_klaim` disentuh untuk alasan lain, ubah cabang `_sudah_dibalik` (`kas_void_klaim.py:152-156`) menjadi "pembalik sudah terbit — ulangi Batalkan pembayaran" (murah). |
| **G6-A M2**: kas `void` tanpa penanda dianggap sudah dibalik | Aman ditunda | Hanya data lama (cacat X-1) atau rusak. `kas_void_klaim._sudah_dibalik` sudah ada dan bisa dipakai `bpv.periksa` di G9. |
| **G6-A M3**: pesan 409 STATE_CHANGED umum | Aman ditunda | Teks. |
| **Deferred G6-A**: GR/IR per PO menampilkan potongan match_variance sebagai "tak terhubung" | Tunda, keputusan pemilik PK-28 | Wilayah rekon MK-1 (kursi makloon). |
| **Deferred G6-A**: kunci saga batal bayar per tagihan tertahan bila proses mati | Aman ditunda | `saga_lock_watch` + layar Kunci Saga. `bpv.jalankan` menangani kunci yang dicabut paksa di tengah (409, ulang tidak membalik kas dua kali). |
| **Ruling G6-C**: T11 409 bila periode tertinggal | Bukan cacat | Justru inilah sebab G6C T8 U4 merah sejak Desember (I-1), jadi ujinya yang harus mengikuti. |
| **Ruling G6-C**: O6-5 sumber hutang ditutup + skrip lapor | Bukan cacat | Kerugian nyata tidak ditemukan. |
| **Ruling**: stok_cocok disamarkan | Bukan cacat | – |
| **Pertanyaan pemilik G6-C**: PPN keluaran pelepasan (H8), aset dari tagihan PO | Tetap pertanyaan | Risiko yang perlu disebut ke pemilik: pelepasan `tax_mode=ppn` mengkredit PPN keluaran di buku besar tanpa faktur pajak keluaran, sehingga rekonsiliasi PPN/SPT harus manual sampai H8 diputus. |

## 4. Luar cakupan (pra-ada, bukan regresi G6)

- **Butir `posting_gagal` memakai `tgl[:10]`** (`closing_checklist.py:120-122`) dari `FIELD_TANGGAL` yang berujung
  `created_at` UTC. Ini kelas batas yang sama dengan M-2, tetapi pra-ada.
- **Daftar periksa tutup buku hanya menyebut draf menunggu yang berulang** (`draf_berulang`). Dokumen menunggu yang
  bertanggal di periode itu tidak disebut:
  - tagihan biaya biasa `pending_approval`;
  - usulan jurnal `pending` biasa;
  - UMP menunggu.
  Sesudah tutup buku, persetujuan dokumen itu 409. Saran untuk G9: satu butir "dokumen menunggu persetujuan
  bertanggal di periode ini".
- **`kas_void_klaim.pulihkan` tidak menghapus `void_gl_status=failed`** di kas yang dipulihkan. Kosmetik: tidak ada
  jenis Posting Gagal yang membacanya.
- **`batal_catat` (mutasi) mensyaratkan periode tanggal mutasi terbuka**, walau semua pembaliknya bertanggal hari ini.
  Ini desain G3 untuk semua jenis dokumen dari mutasi.
- **Kunci niat bayar dari mutasi tetap per generasi** (Minor 2 tinjauan awal G6-C) bisa me-replay niat yang sudah
  dibatalkan bila pengguna menekan Catat sesudah batal bayar di Hutang. Ini sudah tercatat, dan jalan pulih ada.

## Ditolak dinilai (declined to judge)

- **Rekon MK-1, selisih/kiriman G6-B, butir `wip_makloon_cocok`**: kursi makloon.
- **Cap pihak G6-D secara umum, cek harian, dan skrip isi pihak**: kursi pihak. Di sini hanya jurnal baru A/C yang
  diperiksa (probe P1).
- **Visibilitas nominal** (`nominal_registry` templat/tutup buku): diparkir ke G9. G6 tidak memperburuknya, karena
  kelompok `rencana` sama dengan pola lama.
- **Layar frontend selain tanggal bawaan dan pemilih pihak**: tidak ada uji jest yang dijalankan.

## Probe (semua di `…/scratchpad/g6fin/probe-tutup/`)

| Berkas | Hasil | Arti |
|---|---|---|
| `test_pt_jam_batas.py` (jam tetap 2026-11-30T17:20Z) | 5 lulus | Produk WIB konsisten. |
| `test_pt_m1_kas_pelepasan.py` | 2 merah | M-1 / ledger G6-C M1. |
| `test_pt_lintas.py` | 2 merah | K1 = M-2, K2 = M-3. |
| `test_pt_pihak.py` | 1 lulus | Pihak pada jurnal baru A/C. |
| `test_pt_a_m1.py` | 1 lulus, dengan cetak keadaan antara | Triage G6-A M1. |
| `run_1215.txt`, `run_0215.txt`, `run_1120.txt` | – | Keluaran uji G6-A/G6-C (+G5B) di jam geser. |
