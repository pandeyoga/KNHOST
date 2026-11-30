# Tinjauan akhir G6 — kursi 3: pihak pada jurnal & cek harian buku pembantu (G6-D E8) × semua jurnal baru G6

Pohon: `wtRvG6` (detached `a4061bc`). Diff gelombang `8287c67..a4061bc`; paket kursi `g6fin/lane-pihak.diff` dibaca per
bagian, lalu kode di HEAD untuk jalur A/B/C yang menulis atau membaca data yang sama. Kursi ini hanya membaca: tidak ada
berkas produk yang diubah dan tidak ada commit. Probe ada di `g6fin/probe-pihak/` dan dijalankan dari akar `wtRvG6` dengan
`venv311 … -m pytest <berkas> -n 0 -q -p no:cacheprovider`. Shim `conftest.py` di folder itu memuat conftest
`backend/tests_mem`.

## 1. Putusan

**SIAP DENGAN PERBAIKAN.** Temuan: 0 Critical · 3 Important · 3 Minor.

Pencapan ID pihak pada jurnal baru G6 sudah benar. Semua jenis jurnal baru A/B/C yang menyentuh akun pihak berpihak
sama dengan pihak di buku pembantu, dan pembaliknya mewarisi pihak itu. Mode `tolak` tidak menggagalkan alur sah A/B/C.

Masalahnya ada di **cek harian buku pembantu**. Untuk dua alur sah, cek harian melaporkan MERAH (pemberitahuan *critical*
tiap malam), padahal rekonsiliasi hutang G6-A (`hutang_cocok` / Hutang › Tagihan) menyatakan cocok untuk keadaan yang
sama:
- retur beli yang sudah masuk kontrabon tetapi kontrabonnya belum dibayar (I-1);
- tagihan biaya bertanggal maju (I-2).

Selain itu, butir tutup buku `buku_pembantu_cocok` yang diminta rancangan belum dipasang siapa pun (I-3).

Ketiganya perbaikan kecil dan satu wilayah (`subledger_check_service` + satu butir `closing_checklist`). Tidak ada uang
yang salah dibukukan. Namun I-1/I-2 membuat pemberitahuan *critical* harian menjadi palsu untuk alur biasa. Itu merusak
kepercayaan pada alat yang justru dipakai sebagai jaring pengaman M8-2 dan G6-A M1.

### Cara meninjau (beberapa lintasan, tanpa subagen)
1. Membaca paket kursi, `party_resolver`, `_cap_pihak`/`_insert_entry`/`_reverse_once_ex`/`periksa_pihak_kas`, dan
   `subledger_check_service` di HEAD.
2. Menelusuri setiap jenis jurnal baru G6 sampai ke dokumen sumbernya:
   - A: tagihan/jurnal berulang, kontrabon potongan bertanggal bayar, `kas_void_klaim`;
   - B: `subcon_invoice_variance`, `makloon_susut_abnormal`, `subcon_tutup_kiriman`, tagihan jasa & terima per kiriman;
   - C: tagihan biaya dari mutasi + bayar-kait, aset dari tagihan/ADP, pelepasan & pelunasan piutang pelepasan,
     `bill_payment_void_service`.
3. **Sapuan otomatis** (plugin `probe-pihak/plugin/sapu_pihak.py`): sesudah setiap modul uji G6-A/B/C/D, G6-gabung,
   G5-A/B/C/F (95 modul, 605 uji), semua jurnal di DB tiruan diperiksa:
   - baris akun pihak wajib tanpa pihak;
   - pihak baris ≠ pemeta dokumen;
   - `slc.periksa` per PT, dengan buku merah dicatat.

   Hasil di `probe-pihak/sapu.jsonl`.
4. **Uji mode tolak menyeluruh** (plugin `probe-pihak/plugin/tolak_bawaan.py`: bawaan `gl.pihak_wajib_akun_kontrol` =
   `tolak`, + `geser_waktu` pemimpin) atas semua uji G6-A/B/C, dibanding dasar tanpa tolak.
5. Probe terarah P1–P5 untuk temuan dan klaim ledger.

## Kekuatan
- **Satu pemeta, dipakai di semua tempat.** `party_resolver.cap_baris` dipakai pintu posting, skrip jurnal lama, dan
  cek harian. Rekening koran juga mendahulukan ID pihak di baris. Hasil sapuan: di 95 modul uji tidak ada satu pun jurnal
  dari alur produk yang barisnya `belum` atau berpihak beda dengan dokumennya. Yang tertangkap hanya sisipan fixture uji:
  jurnal tanpa dokumen, atau uji U3 G6-D yang sengaja memberi pihak pemanggil.
- **Jenis jurnal baru G6 terklasifikasi dengan benar:**
  - `subcon_invoice_variance` → mitra di tagihan jasa (`vendor_bills.supplier_id` = id mitra, sama dengan `open_payables`);
  - `makloon_susut_abnormal` dan `subcon_tutup_kiriman` → `tanpa`;
  - tagihan per kiriman → `subcon_service` dengan `source_id` = tagihan kiriman, yang membawa `supplier_id = makloon_id`;
  - kas bayar dari mutasi → `ref_type="vendor_bill"`.

  Penjaga INV-PIHAK-01 di HEAD: PASS, 161 cek.
- **Pembalik G6 mewarisi pihak.** Pembalik di jalur G6 semuanya lewat `_reverse_once_ex`
  (`ref.reverses_entry_id` + salin `PIHAK_FIELDS`, `gl_service.py:1578-1625`): `kas_void_klaim` → `post_cash_void`,
  `bill_payment_void_service`, dan `reverse_vendor_bill` dari batal dari mutasi. Pembalik juga dibebaskan dari `tolak`.
- **Mode `tolak` tidak mematahkan alur sah G6** (probe 4):
  - dasar (+`geser_waktu`): 230/230 lulus;
  - `tolak`: 226/230.

  Empat yang gagal semuanya sisipan fixture tanpa dokumen sumber, bukan alur produk:
  - `G6A_T11_U4` dan `G6A_T6_U6` (`_jurnal` fixture);
  - `G6A_T7_U4` (jurnal "manual" lewat `_insert_entry`);
  - `G6B_T1_U6` (`post_vendor_bill` atas tagihan yang tidak disimpan).

  Urutan tulis di G6 benar: tagihan disimpan sebelum dijurnal, kas memeriksa pihak sebelum disimpan.
- **Cek harian cocok untuk alur G6 lain:**
  - selisih faktur makloon: `grand_total = diterima + selisih + PPN` sama dengan jurnal faktur + jurnal selisih;
  - kiriman per kiriman;
  - tagihan biaya dari mutasi dan pembatalannya;
  - kolam uang muka G5-B;
  - titipan per PT G5-A.

  Semuanya hijau di sapuan. Merah yang muncul hanya dari fixture, dari jurnal yang dipaksa gagal (lihat M-2), dan dari
  tanggal maju (I-2).
- **Skrip jurnal lama aman (H3).** `isi_pihak_jurnal.py` bawaannya `--cek` (baca-saja). `--apply` mewajibkan sidik yang
  sama, lewat `data_fix_guard`, menulis bersyarat per jurnal, dan hanya bila akun/debit/kredit identik. Pemetanya
  `cap_baris` yang sama dengan jurnal baru. `cek_pihak_jurnal_vps.js` hanya menghitung.

## 2. Temuan

### Critical
Tidak ada.

### Important

**I-1 — Cek harian MERAH palsu selama retur beli (nota debit) berada di kontrabon yang belum dibayar. Rumus hutang usaha
berbeda dengan rekonsiliasi hutang G6-A/PK-41.**

Letak:
- `backend/services/subledger_check_service.py:205-213`: `dipakai = cbsvc.used_deduction_refs()`, lalu
  `sisa = total − dipakai`.
- `backend/services/contra_bon_service.py:449`: `used_deduction_refs` menghitung semua kontrabon `HOLDING_STATUSES`
  (draft, submitted, approved, scheduled_payment, paid).

Mekanismenya:
- Potongan retur `posts_gl: False` (`contra_bon_service.py:95`). Akun hutang sudah turun saat retur disetujui, dan sisa
  tagihan baru turun saat kontrabon LUNAS.
- Begitu retur dimasukkan ke kontrabon draf, cek harian berhenti mengurangkan nota debit itu, padahal tagihannya belum
  turun.
- Rekonsiliasi G6-A (`routers/vendor_bills.py:246-289`, dipakai butir `hutang_cocok`) memakai jurnal retur dikurangi
  potongan di kontrabon **berstatus paid**. Rumus itu benar.

Skenario: tagihan 1.000.000; retur 200.000 disetujui, sehingga GL 2-1100 = 800.000 dan cek hijau.
- Retur ditambahkan ke kontrabon lewat API `POST /contra-bons/{id}/deductions`. Kontrabon `draft`, pembantu = 1.000.000,
  GL = 800.000 → tak terjelaskan −200.000 → **merah**, pemberitahuan *critical* ke semua pemegang `accounting.view` setiap
  malam sampai kontrabon dibayar (siklus tukar faktur → bayar bisa beberapa minggu).
- `hutang_cocok` G6-A untuk keadaan yang sama: unexplained 0.
- INV-SUB-02 di `verify_data_integrity` ikut WARN.

Probe:
- `probe-pihak/test_p1_retur_kontrabon.py`: MERAH (fixture kontrabon `approved`). Cetakan: `sesudah kontrabon (belum
  lunas): merah akun 800000 pembantu 1000000 tak -200000 … G6-A unexplained 0.0`.
- `probe-pihak/test_p1b_retur_kontrabon_api.py`: MERAH lewat ALUR API (kontrabon `draft`).

Usul: buku `hutang_usaha` memakai rumus yang sama dengan `_ap_reconciliation`:
- nota debit terbuka = Σ jurnal retur di akun hutang − potongan retur di kontrabon `paid`;
- angkat ke satu fungsi bersama, sehingga `hutang_cocok`, Hutang › Tagihan, dan cek harian tidak bisa berbeda warna. Ini
  sekaligus menghapus ketergantungan pada `ap_basis` dokumen (retur lama tanpa `ap_basis` dianggap "hutang").
- Pertimbangkan juga satu toleransi untuk keduanya. Kini `hutang_cocok` memakai `finance.rounding_tolerance_rupiah`,
  cek harian memakai `gl.cek_buku_pembantu_toleransi`.

Per pihak, perbaikan yang sama juga membetulkan baris "pihak berbeda".

**I-2 — Cek harian MERAH palsu untuk tagihan biaya bertanggal MAJU (dan untuk setiap dokumen/pembayaran bertanggal
depan).** Penyebabnya: buku besar dibaca "≤ hari ini", sedangkan buku pembantu dibaca "sekarang".

Letak (`backend/services/subledger_check_service.py`):
- `:90-91`: `_buku_besar` dengan `date ≤ tanggal`;
- `:289`: `saldo_akun_sen(key, [eid], tgl)`;
- `:181-217`: pembantu tanpa tanggal (`open_payables`, buku saldo kredit, denda, titipan, kolam uang muka).

Mekanismenya:
- Tagihan biaya dijurnal **pada tanggal tagihan** (`gl_service.py:3156-3158`), dan tanggal maju sah:
  - perbaikan G4 I-2;
  - G6-A T2 `expense_bill_service.py:844-849`: "tanggal tagihan maju tetap bisa dicatat";
  - uji `G6A_T2` sendiri mencatat tagihan H+20/H+30.
- G6-A `hutang_cocok` membaca saldo **tanpa batas tanggal** (`closing_checklist.py:381-401` →
  `saldo_akun_sen(..., None)`). Jadi dua fitur untuk data yang sama memberi warna berbeda.

Skenario: tagihan sewa 300.000 bertanggal hari ini + 7, sehingga GL 2-1120 ≤ hari ini = 0 dan pembantu = 300.000 →
tak terjelaskan −300.000 → **merah** dan *critical* tiap malam selama 7 hari. Varian yang sama terjadi untuk:
- kas bayar / kwitansi / potongan kontrabon bertanggal depan (G6-A T2 kini menanggalkan potongan pada `paid_at`);
- tagihan usaha dengan `paid_at` depan, bila pintunya membolehkan (tidak saya probe tersendiri).

Probe:
- `probe-pihak/test_p3_tagihan_maju.py`: MERAH. Cetakan: `cek harian hutang_biaya: merah akun 0.0 pembantu 300000.0 tak
  -300000.0 · G6-A unexplained 0.0`.
- Sapuan `test_G6A_T2_tanggal_bayar` (alur API): `hutang_biaya akun 0 · pembantu 1.400.000` (dua tagihan maju belum
  dibayar).

Usul: karena semua pembaca pembantu selain piutang hanya punya keadaan "sekarang", baca buku besar buku-buku itu **tanpa
batas tanggal**, sama dengan G6-A. Piutang tetap per tanggal, karena `cbs.compute` per tanggal. Jika dipilih sebaliknya
(pembantu tanpa dokumen bertanggal depan), lakukan di satu rumus bersama dengan I-1.

**I-3 — Butir tutup buku `buku_pembantu_cocok` (rancangan §6) tidak dipasang di pohon integrasi.**

Letak:
- Rancangan `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:225`.
- Rencana G6-D, peta dampak #6 (`docs/superpowers/plans/2026-11-29-g6-d-kartu-bagian-4.md:110,139`): "dipasang G6-A/lead".
- Titik sambungnya `subledger_check_service.butir_tutup_buku` (`:406-419`) tersedia.
- `closing_checklist.CHECKS` di HEAD berisi 19 butir tanpa butir itu.
- Ledger hanya mencatatnya sebagai "Menyimpang" G6-D, tanpa ruling penundaan.

Skenario: piutang denda berselisih tanpa sumber, sehingga cek harian MERAH dan `butir_tutup_buku` = `warn`. Saat menutup
November, semua butir daftar periksa `ok`. Tidak ada butir lain yang mencakup denda, titipan, atau saldo kredit, jadi
periode ditutup tanpa peringatan apa pun.

Probe: `probe-pihak/test_p2_butir_tutup_buku.py` MERAH (`'buku_pembantu_cocok' not in CHECKS`; seluruh status butir
`ok`/blocking periode_berakhir).

Usul: tambah `@butir("buku_pembantu_cocok", …, {"view": "posting-failures", …})` yang memanggil `slc.butir_tutup_buku`.
- Peringatan, tidak menahan.
- Nominal di `rincian` lewat jenis `cek_buku_pembantu` / kelompok `laporan_keuangan`.
- Kerjakan bersama I-1/I-2. Tanpa keduanya, butir baru ini ikut memperingatkan palsu.

### Minor

**M-1 — Templat jurnal berulang (G6-A) membuang pihak baris (G6-D).**

Letak: `backend/services/journal_proposal_service.py:130-137`. `_baris` hanya menyimpan
akun/debit/kredit/uraian. Dipakai oleh `periksa_isi_templat` (`:155`), `draf_dari_templat` (`:174`), dan `ubah_draf`
(`:208`). Layar templat dan `JournalDraftModal` (`JournalProposalsPanel.jsx:180-227`) tidak punya pemilih pihak.

Akibat:
- (a) baris akun pihak opsional, misalnya 1-1290 kekurangan kas karyawan: jurnal berulang terbit tanpa karyawan;
- (b) PT yang menyalakan katup `gl.jurnal_manual_akun_kontrol = izinkan`: templat/draf ke akun pihak wajib ditolak
  "wajib memilih pelanggan" walau pelanggan dikirim. Jalan buntu, karena layar tidak bisa mengisinya.

Probe: `probe-pihak/test_p4_templat_jurnal_pihak.py` MERAH (P4a: `party_id` hilang; P4b: 400 "Baris akun 2-1450 … wajib
memilih pelanggan").

Usul: `_baris` meneruskan `party_type`/`party_id` (diperiksa `_periksa_pihak_manual` seperti jurnal manual). Pemilih
pihak di modal templat/draf memakai `GET /gl/party-options`. Aman ke G9: bawaan katup `tolak` mencegah (b), dan (a) hanya
akun opsional.

**M-2 — Dokumen di Posting Gagal membuat buku MERAH tanpa sebab terjelaskan.**

Letak: `subledger_check_service.py:227-243`. Daftar sebab hanya INV-BAL-02 + titipan belum per PT.

Contoh dari sapuan `test_G6C_T6_aset_dari_tagihan` U3: tagihan biaya `posted` dengan jurnal gagal, hasilnya
`hutang_biaya akun 86,5 jt · pembantu 98,5 jt`. Selisihnya nyata, dan memang harus tampil. Namun tiap malam ia menjadi
*critical* ganda atas butir yang sudah ada di Posting Gagal.

Usul: sebab "dokumen menunggu Posting Gagal" (Σ sisa tagihan/dokumen `gl_status=failed` per buku) → kuning + tautan.
Aman ke G9.

**M-3 — PERIKSA tidak memeriksa pihak.** `gl_service.preflight_entry` (`:1115-1126`) mengaku memeriksa "yang SAMA dengan
`_insert_entry`", tetapi tidak memanggil `_cap_pihak`.

Akibat: di PT `tolak`, alur yang dokumennya tanpa pihak lolos PERIKSA, lalu gagal di JURNAL sesudah EFEK. Hasilnya masuk
Posting Gagal, bukan 409 tanpa tulisan. Pengecualiannya kas (`periksa_pihak_kas`).

Di G6 tidak ditemukan alur produk yang kena (probe 4, 230 uji). Dokumen G6 selalu berpihak sebelum dijurnal, jadi ini
masih teoritis.

Usul: satu `preflight_entry(..., source_type, source_id, ref)` yang menjalankan `_cap_pihak` hanya bila PT `tolak`.
Kerjakan bersama M2 G6-D di G9.

## 3. Triage ledger

| Butir ledger | Keputusan | Alasan / bukti |
|---|---|---|
| Menyimpang G6-D: butir tutup buku `buku_pembantu_cocok` belum dipasang ("G6-A/lead") | **HARUS sebelum G6 ditutup** (I-3) | Bagian rancangan E8; tanpa ruling penundaan; probe P2 |
| G6-D M1 — penjaga tidak memeriksa penimpa `TwinSide.source_type` | Aman ke G9 | G6 tidak menambah penimpa per-sisi (hanya `fixed_asset_transfer_service.py:78`, terklasifikasi); penjaga PASS 161 cek |
| G6-D M2 — pembalik buatan dokumen non-PK-10 ditolak `tolak` bila dokumen tanpa pihak | Aman ke G9, **dengan syarat** dicatat di laporan pemilik: jangan pilih `tolak` per PT sebelum M2+M-3 diperbaiki | G6 tidak menambah pembalik non-PK-10 (pembalik G6 semua lewat `_reverse_once_ex`); bawaan `laporkan`; hanya data rusak |
| G6-D M3 — `periksa_pihak_kas` membaca pengaturan tanpa `try` | Aman ke G9 | Galat DB lebih dulu menggagalkan `preflight_posting`; satu baris cadangan `laporkan` |
| G6-D M4 — pesan pelanggan nonaktif menyesatkan | Aman ke G9 | Teks saja |
| G6-D luar cakupan — `act_setor_dari_karyawan` tidak meneruskan `customer_id` (`finance_case_actions.py:918`) | Aman ke G9 (murah: satu argumen; boleh ikut gelombang perbaikan) | `laporkan`: baris 2-1450 `belum` (kuning). `tolak`: setengah aksi. Masih ada di HEAD |
| Ruling M8-2 (uang muka `dipesan` yatim) → G9 | Tetap G9; **klaim "terdeteksi cek harian" benar untuk varian yang membuat GL ≠ pembantu, yaitu potongan tagihan/faktur makloon** | Probe P5 HIJAU (deteksi benar): faktur makloon mati sesudah `$inc amount_paid` → `hutang_usaha` merah, tak terjelaskan 300.000 (pembantu kolam membaca dokumen berjurnal saja, jadi buku uang muka sendiri tetap sama). Varian kembali/hangus tidak terlihat di cek harian. Pada kembali, `kas_id` ditulis saat `pesan`, sehingga kas yang sempat terbit terbaca pembantu. Pada hangus, tanpa jurnal tidak ada gerak GL. Keduanya tidak menimbulkan selisih GL ↔ pembantu, hanya cadangan kolam/status UMP yang tertahan → sebut di laporan pemilik bahwa varian itu tidak terdeteksi cek harian. Catatan: I-1/I-2 membuat merah palsu yang menenggelamkan sinyal M8-2 → alasan tambahan I-1/I-2 diperbaiki sekarang |
| Ruling G6-D T3 — pembalik dikecualikan `tolak`, mewarisi pihak/status | Benar, tidak ada kerugian | Probe 4 + sapuan: pembalik A/C berpihak sama dengan asal |
| Catatan gabung — akun kontrol G6-A (1-1350/2-1150) & G6-D (2-1400/2-1450/1-1270) satu daftar & satu pengaturan | Terlaksana | `CONTROL_LEDGERS` memuat keduanya; satu kunci `gl.jurnal_manual_akun_kontrol` |
| G6-A Minor M1 — batal bayar terputus sesudah pembalik terbit → GL ≠ pembantu, tak tampil di Posting Gagal | Aman ke G9 | Kini tertangkap cek harian (buku hutang merah tak terjelaskan), jadi ada sinyal. Bergantung pada I-1/I-2 supaya sinyalnya tidak tenggelam |
| Ruling G6-A/G6-C lain (stok_cocok, batal dari mutasi, O6-5, dst.) | Di luar kursi ini | — |

## 4. Luar cakupan (pra-ada atau kursi lain)
- **Uji G6 bergantung jam.** Di luar `geser_waktu`, setelah 17.00 UTC 30 Nov (tanggal WIB berganti bulan) gagal:
  - `G6A_T8` (11 uji) dan `G6A_T9` (4);
  - `G6C_T8_U4`;
  - `G5B_R1_2_U3` dan `G5B_T7_U3`.

  Dengan `geser_waktu` pemimpin semuanya lulus (dasar 230/230). Rapuh terhadap tanggal, tetapi bukan cacat produk kursi
  ini.
- **Penggolong jenis hutang berbeda.** `hutang_cocok` G6-A menggolongkan tagihan ke "biaya" bila
  `bill_type == "expense"` **atau** `ap_ledger == "biaya"` (`vendor_kind.ledger_tagihan`), sedangkan buku besar dan cek
  harian memakai `ap_ledger` saja (`gl_service.akun_hutang_dokumen`). Untuk data G4-C keduanya selalu bersama, jadi
  hanya catatan untuk rumus bersama I-1.
- `bill_payment_void_service.jalankan` menulis `payment_status: "unpaid"` walau tagihan masih punya pembayaran lain.
  Pembantu tetap benar karena memakai `amount_paid`; laporan status tagihan menjadi tidak tepat (kursi tutup buku/batal
  bayar).

## Ditolak dinilai (declined to judge)
- Piutang pelepasan aset (`aset.piutang_pelepasan`) bukan akun pihak, dan cek harian tidak mencakupnya. Ini sesuai
  rancangan (pembeli teks bebas; dijaga FA-6/6b G6-C), jadi tidak dinilai sebagai cacat.
- Kebenaran akuntansi angka selisih faktur/susut/penutup kiriman (pembagian roll, akun selisih): kursi makloon.
- Antar-PT (`antar_pt_cocok`, DP-K11) di luar cek harian menurut rancangan.
- Akun pihak opsional karyawan (1-1400/2-1650/1-1290) tidak dibandingkan cek harian; sesuai rancangan (opsional).
- Beban job `cek_buku_pembantu` pada data VPS (`_pelanggan_titipan_lama` memindai semua pelanggan per PT): tidak diukur,
  karena server tidak boleh dinyalakan.

## Lampiran — probe
| Berkas | Isi | Hasil |
|---|---|---|
| `probe-pihak/test_p1_retur_kontrabon.py` | I-1, kontrabon `approved` (fixture) | MERAH (cek harian merah, G6-A cocok) |
| `probe-pihak/test_p1b_retur_kontrabon_api.py` | I-1 lewat API kontrabon + potongan | MERAH |
| `probe-pihak/test_p2_butir_tutup_buku.py` | I-3 butir tidak ada | MERAH |
| `probe-pihak/test_p3_tagihan_maju.py` | I-2 tagihan biaya H+7 | MERAH |
| `probe-pihak/test_p4_templat_jurnal_pihak.py` | M-1 templat membuang pihak / buntu di `izinkan` | MERAH |
| `probe-pihak/test_p5_m82_terdeteksi.py` | Ledger M8-2 terdeteksi | HIJAU (deteksi benar) |
| `probe-pihak/plugin/sapu_pihak.py` → `sapu.jsonl`, `sapu_run.log` | Sapuan pihak & cek harian sesudah 95 modul | 0 baris produk `belum`/salah pihak; merah hanya fixture, M-2, I-2 |
| `probe-pihak/plugin/tolak_bawaan.py` → `tolak_run.log` vs `dasar_run.log` | Semua uji G6-A/B/C dengan bawaan `tolak` | 226/230 vs 230/230; 4 gagal = fixture tanpa dokumen |
