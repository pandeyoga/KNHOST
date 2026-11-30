# G6-A — Templat berulang (VB-3) + tutup buku + rekonsiliasi WIP makloon (MK-1) — rencana rinci

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Biaya rutin lahir sendiri sebagai draf (tagihan & jurnal) tanpa terbit ganda; daftar periksa tutup buku memuat
butir kas, hutang, WIP makloon, dan draf berulang; WIP makloon 1-1350 dan GR/IR 2-1150 menjadi akun kontrol yang
direkonsiliasi per PT; empat butir parkir hutang/kontrabon dari tinjauan akhir G4 ditutup.

**Architecture:** Templat berulang = koleksi baru `recurring_templates` + satu layanan (`recurring_template_service`) +
job `recurring_drafts` (penjadwal). Draf lahir sebagai dokumen ASLI (tagihan biaya `draft` lewat
`expense_bill_service.terbit_dari_templat`, usulan jurnal `draft` di `journal_proposals`) dengan id & `recurring_key`
turunan `templat:periode` + indeks unik wajib-ada → ulang/serentak/zona waktu tetap satu draf. Butir tutup buku memakai
dekorator `@butir` yang sudah ada. MK-1 = penanda `control=` di registri akun + layanan rekonsiliasi baca-saja
(`makloon_rekon_service`) di atas `makloon_wip_service` (hanya baca) dan `grir_by_po`.

**Tech Stack:** FastAPI + Motor (MongoDB; uji mongomock `backend/tests_mem`), React (CRA/craco, jest).

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(d) langkah 11, §(e) baris 11;
`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §5.7, §5.11, §8 VB-3; `…/09_gap_kas_bank_hutang.md` BR-05,
DP-05, DP-06, NL-07; `…/14_keuangan_rekon_aset_kas_gaji.md` §6 (butir tutup buku); `…/15_wip_makloon_rantai.md` N9-03,
N9-08, N9-09, §2.5-3, §2.6; keputusan `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` F7, M19, M23 (§O: semua
usul disetujui); butir parkir tinjauan akhir G4 (`docs/superpowers/plans/2026-11-29-g4-hasil.md` "Ke G6-A").

## Global Constraints

- Wewenang hanya dari izin: templat tagihan `expense_bill.view|create|update`; templat jurnal `accounting.view|create`;
  rekonsiliasi & daftar periksa `accounting.view`. Tidak ada izin baru (PRT9 tidak berubah).
- Nilai aturan = pengaturan; satu kunci baru `tagihan_biaya.pengingat_akhir_templat_hari` (int, bawaan 30, 0 = tanpa
  pengingat, `scopes=("global","entity")`, `permission=("settings","manage")`, `bertanggal=False`) → `G6A_KUNCI = 1` di
  `test_KFT1_izin_pengaturan.py`.
- Draf tidak pernah memposting sendiri (F2/F7); pengajuan/persetujuan tetap lewat pintu yang ada (`expense_bill_service.
  ajukan|setujui`, `journal_proposal_service.setujui`) dengan kontrol dua orang yang ada.
- Pembanding orang kedua draf berulang = pembuat templat + pengubah draf (+ pengaju).
- M23: draf yang tanggalnya jatuh di periode tertutup dipindah ke tanggal terbuka pertama ≥ tanggal itu, dengan jejak
  (`dipindah_dari`), dan tampil di butir tutup buku `draf_berulang`.
- Akun baru tidak ditebak (H4). MK-1 tidak menambah akun: memakai `makloon.wip_subcon` (1-1350) & `pembelian.gr_ir`
  (2-1150) yang sudah ada.
- Isian uang baru terdaftar di `backend/nominal_registry.py`: `/api/recurring-bills` → `hutang`;
  `/api/recurring-journals` → `laporan_keuangan`; `/api/finance/closing/wip-makloon` → `laporan_keuangan` + `harga_pokok`;
  `/api/finance/closing/checklist` → `laporan_keuangan` (teks).
- Tanpa antrean meja baru (spesifikasi §5.11 "tidak ada antrean baru") → `desk_queue_access`/`verify_home_kpi` tidak
  berubah. Hub Hutang menjadi 6 tab (batas L3), hub Buku Besar 4 tab.
- Hindari berkas G5 kecuali titik sambung bernama di tugas: `ap_payment_service.pay_payable` (satu panggilan, T2),
  `contra_bon_service` (T3, T4), `expense_bill_service` (T2, T8). Tidak menyentuh `gl_service` inti posting pihak (G6-D).
- Uji: `$S/venv311/bin/python -m pytest backend/tests_mem/<berkas> -n 0 -q -p no:cacheprovider` (S = scratchpad).

## Review Focus

1. Job berulang dijalankan dua kali bersamaan / diulang sesudah mati di tengah → tetap satu draf per templat × periode
   (uji T8 U1, U7; T9 U3).
2. Server mati beberapa bulan dan bulan-bulan itu sudah ditutup → draf lahir satu per periode, bertanggal terbuka pertama,
   tercatat `dipindah_dari` (uji T8 U2, U8).
3. Templat diubah/jeda/akhiri sementara draf bulan ini sudah lahir → draf yang ada tidak berubah; jeda lalu lanjut tidak
   menyusul (uji T8 U5, U6).
4. Jurnal manual / reklas suspense ke 1-1350 atau 2-1150 sesudah jadi akun kontrol → ditolak, tetapi jurnal makloon & kliring
   GR/IR sistem tetap terbit (uji T5 U1–U3).
5. Pembayaran kontrabon berjalan sementara pengguna menyengketakan/membatalkan/menambah potongan → ditolak 409 tanpa tulisan
   (uji T4).

---

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Hutang › Tagihan (daftar, rincian) | ikut berubah | Draf berulang berlabel "Berulang · <bulan>" (T10); data `recurring_template_id`, `period`, `nominal_mode` |
| Tagihan biaya: ubah/ajukan/setujui/batal/lampiran | cukup diverifikasi | Draf berulang memakai pintu yang sama (T8 U4: nominal diubah → jurnal nilai baru, jejak dua nilai) |
| Bayar tagihan biaya (`pay_payable`) | ikut berubah | T2: tanggal bayar ≥ tanggal tagihan |
| Kontrabon: bayar, batal bayar, sengketa, batal, potongan | ikut berubah | T3, T4 |
| Batal tagihan usaha (`cancel_vendor_bill`) | ikut berubah | T1 |
| Usulan jurnal (`journal_proposals`, panel Jurnal › usulan) | ikut berubah | Status baru `draft` (ubah, setujui, tolak); daftar menampilkan "Draf" (T9, T10) |
| Pusat Persetujuan / Meja | cukup diverifikasi | Draf tidak masuk antrean "menunggu orang kedua"; tagihan biaya menunggu tetap antrean `expense_bill` |
| Posting Gagal | cukup diverifikasi | Tidak ada jenis posting baru (draf memakai `_post_bill` / `create_manual_entry`) |
| Periode tertutup (`preflight_posting`) | cukup diverifikasi | M23 memindah tanggal draf; ajukan/setujui tetap ditolak di periode tertutup |
| Daftar periksa tutup buku | ikut berubah | Butir baru `kas_menunggu`, `tunai_belum_disetor`, `reimbursement_belum_dibayar`, `hutang_cocok`, `wip_makloon_cocok`, `draf_berulang`; `bank_cocok` menyebut mutasi keluar (T6, T7, T9) |
| Layar Tutup Buku (seksi lipat) | ikut berubah | Seksi "WIP makloon & GR/IR" (T10) |
| Asisten Keuangan paket tutup buku (lembar Pencocokan) | ikut berubah | Baris WIP makloon & GR/IR (T11) |
| Jurnal manual, reklas suspense, pembalikan manual | ikut berubah | 1-1350/2-1150 ditolak (T5) |
| Pemilih akun yang menolak akun kontrol (kas kecil, catat dari mutasi, sumber dana aset, ongkir retur, setor pajak, komponen gaji, pemetaan `tolak_kontrol`) | cukup diverifikasi | Ikut menolak 1-1350/2-1150 (dikehendaki); uji T5 U4 satu pintu |
| Jurnal sistem makloon (kirim, terima, faktur, klaim, susut) & kliring GR/IR | cukup diverifikasi | Tidak lewat `assert_no_control_accounts` (uji T5 U2–U3) |
| Stok di Mitra (`/api/makloon-wip`, `buku_besar_wip`) | cukup diverifikasi | Hanya dibaca MK-1 |
| Tanya KN ringkasan hutang | cukup diverifikasi | Draf/menunggu tidak dihitung hutang (pembaca `open_payables` posted saja) |
| Visibilitas nominal | ikut berubah | Jalur baru terdaftar (Global Constraints) |
| Penjadwal | ikut berubah | Job `recurring_drafts` (06:40 WIB) |

---

### Task 1: Batal tagihan USAHA memeriksa pemegang kontrabon (butir parkir 1, uang)

**Files:**
- Modify: `backend/routers/vendor_bills.py` (`cancel_vendor_bill`)
- Test: `backend/tests_mem/test_G6A_T1_batal_tagihan_kontrabon.py`

**Interfaces:**
- Consumes: `contra_bon_service.active_holder_of(bill_id)`, `atomic_claim.claim/release`.

- [ ] **Step 1: Uji merah** — `test_G6A_T1_U1_tagihan_dipegang_kontrabon_409`: tagihan PO terposting dalam kontrabon draf →
  `POST /vendor-bills/{id}/cancel` = 409, kalimat memuat nomor kontrabon dan "keluarkan dulu"; tagihan tetap `posted`, tanpa
  jurnal `vendor_bill_reversal`, tanpa `saga_lock`. `U2_kontrabon_lahir_sesudah_pemeriksaan`: monkeypatch
  `active_holder_of` mengembalikan None pada panggilan pertama lalu kontrabon pada panggilan kedua → 409, kunci dilepas,
  tanpa pembalik. `U3_tanpa_kontrabon_tetap_batal` (perilaku lama).
- [ ] **Step 2:** jalankan → U1/U2 merah.
- [ ] **Step 3:** di jalur usaha `cancel_vendor_bill`: periksa pemegang SEBELUM klaim (409 kalimat sama dengan
  `expense_bill_service.batalkan._dipegang`) dan SESUDAH klaim (lepas kunci + 409) — pola M-5.
- [ ] **Step 4:** jalankan T1 + `test_G4fix_U_M5_klaim_dulu.py` + `test_G4C_R1_I6_batal.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T1 batal tagihan usaha memeriksa pemegang kontrabon sebelum & sesudah klaim`.

### Task 2: Tagihan biaya tidak bisa dibayar sebelum tanggal tagihannya (butir parkir 2, uang)

**Pilihan:** "tanggal bayar ≥ tanggal tagihan" (bukan "tanggal tagihan ≤ hari ini") — tanggal tagihan maju sudah disetujui
di perbaikan G4 I-2 (uji `test_G4fix_U_I2_*`), jadi yang ditutup adalah Dr 2-1120 sebelum Cr-nya.

**Files:**
- Modify: `backend/services/expense_bill_service.py` (fungsi baru), `backend/services/ap_payment_service.py` (`pay_payable`,
  satu panggilan sebelum rencana)
- Test: `backend/tests_mem/test_G6A_T2_tanggal_bayar.py`

**Interfaces:**
- Produces: `async def alasan_tolak_tanggal_bayar(bills: List[dict], tanggal_bayar: str) -> str` ("" = boleh; hanya tagihan
  `bill_type == "expense"`; tanggal bayar = `tanggal_buku(paid_at or hari ini)`).

- [ ] **Step 1: Uji merah** — `U1`: tagihan biaya bertanggal hari ini + 20 hari, terposting; bayar hari ini → 409 "…dibukukan
  per <tgl>…", tanpa niat bayar, kas, jurnal. `U2`: bayar dengan `paid_at` = tanggal tagihan → 200 (Dr 2-1120 / Cr kas pada
  tanggal itu). `U3`: kontrabon biaya memuat tagihan maju → bayar kontrabon hari ini 409. `U4`: tagihan usaha (PO) dengan
  `paid_at` sebelum `posted_at` tetap 200 (perilaku lama tidak berubah).
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** implementasi helper; `pay_payable` memanggilnya untuk `[doc]` (vendor_bill) atau tagihan kontrabon, lalu
  `ApPaymentError(msg, 409)`.
- [ ] **Step 4:** jalankan T2 + `test_G4C_T7_bayar_kontrabon.py` + `test_G4fix_U_I2_tanggal_pembalik.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T2 tagihan biaya tidak bisa dibayar sebelum tanggal tagihannya`.

### Task 3: Batal bayar kontrabon mengklaim kas bersyarat sebelum pembalik (butir parkir 3, uang)

**Files:**
- Create: `backend/services/kas_void_klaim.py`
- Modify: `backend/services/contra_bon_service.py` (`void_payment`)
- Test: `backend/tests_mem/test_G6A_T3_void_kas_bersyarat.py`

**Interfaces:**
- Produces: `async def klaim(txn_id: str, token: str, *, alasan: str, oleh: str) -> str` → `"diklaim"` | `"sudah_void"` |
  `"tercocok"`; `async def pulihkan(txn_id: str, token: str) -> None`; `async def selesai(txn_id: str, token: str,
  void_journal_entry_id: str) -> None`. Klaim = satu `update_one` bersyarat `{status: <dibaca>, status≠void,
  reconciled_amount ¬> 0}` → `status: void`, `void_klaim: token`, `status_sebelum_void`. Kas `void` dengan `void_klaim`
  (klaim kita yang terputus) TIDAK dianggap "sudah void lama": pembalik dijalankan (idempoten `_reverse_once`).

- [ ] **Step 1: Uji merah** — `U1_pencocokan_di_sela_pembalik`: monkeypatch `gl.post_cash_void` untuk mencocokkan kas lewat
  CAS pencocok (`status $ne void`) sebelum membalik → pencocok GAGAL (kas sudah void-terklaim) dan batal bayar selesai;
  kas `void`, satu pembalik. `U2_pembalik_gagal_kas_pulih`: `post_cash_void` melempar → 409, kas kembali `posted` tanpa
  `void_klaim`, kontrabon tanpa kunci, pembayaran belum batal. `U3_ulang_sesudah_putus`: kas `void` + `void_klaim` tanpa
  pembalik (simulasi mati) → batal bayar ulang menerbitkan pembalik (satu). `U4`: kas tercocok sebelum klaim → 409 (lama).
- [ ] **Step 2:** jalankan → U1, U3 merah.
- [ ] **Step 3:** `void_payment`: `ensure_posted` → `klaim` → pembalik `post_durable` (gagal → `pulihkan` + lepas kunci + 409)
  → `selesai`. Ganti blok "baca ulang + update void" lama.
- [ ] **Step 4:** jalankan T3 + `test_G4fix_U_NB3_kas_sesudah_klaim.py` + `test_G4fix_U_X1_batal_bayar_kontrabon.py` +
  `test_G4fix_U_NB1_potongan_diterapkan.py` → hijau (NB3 boleh menyesuaikan cara tiruan bila tiruannya bergantung urutan
  lama — harapan tidak diubah).
- [ ] **Step 5:** commit `[G6-A] T3 batal bayar kontrabon mengklaim kas bersyarat sebelum jurnal pembalik`.

### Task 4: Sengketa/batal/potongan kontrabon menghormati saga bayar berjalan (butir parkir 4, uang)

**Files:**
- Modify: `backend/services/contra_bon_service.py` (`_save`, `add_deduction`, `remove_deduction`, `dispute`, `cancel`)
- Test: `backend/tests_mem/test_G6A_T4_kontrabon_saga.py`

**Interfaces:**
- Produces: `_save(cb, *, tanpa_saga: bool = False)` — `tanpa_saga=True` menambah syarat `saga_lock` tidak ada; pesan
  `PESAN_SEDANG_DIBAYAR = "Pembayaran kontrabon ini sedang diproses. Tunggu selesai, lalu ulangi."` (`ContraBonConflict`).

- [ ] **Step 1: Uji merah** — untuk tiap aksi (sengketa, batal, tambah potongan, hapus potongan): kontrabon disetujui +
  `saga_lock` pembayaran terpasang → 409 berkalimat, dokumen tidak berubah (versi & status sama). `U5_kunci_terpasang_di_sela`:
  aksi membaca tanpa kunci, kunci dipasang sebelum `_save` (monkeypatch) → 409, tanpa tulisan.
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** cek dini `cb.get(_saga.LOCK)` + `_save(cb, tanpa_saga=True)` di empat aksi.
- [ ] **Step 4:** jalankan T4 + `test_G4C_T7_bayar_kontrabon.py` + `test_G4fix_U_NB1_potongan_diterapkan.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T4 sengketa, batal, dan potongan kontrabon ditolak selama pembayaran berjalan`.

### Task 5: MK-1a — 1-1350 WIP makloon & 2-1150 GR/IR menjadi akun kontrol (uang)

**Files:**
- Modify: `backend/services/gl_mapping_registry.py` (`CONTROL_LEDGERS` + `control=` di `makloon.wip_subcon`,
  `pembelian.gr_ir`), `backend/config_catalog_period.py` (teks bantu `gl.jurnal_manual_akun_kontrol` menyebut WIP makloon &
  GR/IR)
- Test: `backend/tests_mem/test_G6A_T5_akun_kontrol_wip_grir.py`

**Interfaces:**
- Produces: buku pembantu `wip_makloon` {label "WIP makloon (barang di mitra)", dokumen "Order Makloon (kirim, terima,
  klaim, susut)"} dan `gr_ir` {label "barang/jasa diterima belum ditagih (GR/IR)", dokumen "Penerimaan Barang, Tagihan
  Pemasok, Cocokkan Faktur Makloon, atau Kliring GR/IR"}.

- [ ] **Step 1: Uji merah** — `U1`: `POST /api/gl/journal` Dr 1-1350 / Cr 6-4000 dan Dr 6-4000 / Cr 2-1150 → 422 berkalimat
  "akun kontrol"; reklas suspense ke 1-1350 → ditolak. `U2`: kirim bahan + terima hasil makloon (alur pembantu uji makloon yang
  ada) tetap menerbitkan Dr 1-1350 / Cr 2-1150. `U3`: kliring GR/IR PO (`grir_service.clear`) tetap terbit. `U4`: pengaturan
  `gl.jurnal_manual_akun_kontrol = izinkan` → U1 diterima (pintu pengaturan lama). `U5`: `control_accounts(PT)` memuat 1-1350 &
  2-1150.
- [ ] **Step 2:** jalankan → U1, U5 merah.
- [ ] **Step 3:** registri + teks pengaturan (lolos `verify_config_text`).
- [ ] **Step 4:** jalankan T5 + `test_PK36_*` + uji makloon/GR-IR tetangga (`test_PK28_*`, `test_MPT4b_*`) → hijau;
  `python scripts/guardrails/verify_config_text.py` tanpa baris baru.
- [ ] **Step 5:** commit `[G6-A] T5 WIP makloon 1-1350 dan GR/IR 2-1150 menjadi akun kontrol (MK-1)`.

### Task 6: MK-1b — rekonsiliasi WIP makloon & GR/IR per PT + butir tutup buku

**Files:**
- Create: `backend/services/makloon_rekon_service.py`
- Modify: `backend/routers/closing.py` (`GET /api/finance/closing/wip-makloon`), `backend/services/closing_checklist.py`
  (butir `wip_makloon_cocok`), `backend/nominal_registry.py`
- Test: `backend/tests_mem/test_G6A_T6_rekon_wip.py`

**Interfaces:**
- Consumes: `makloon_wip_service.buku_besar_wip`, `.langkah_di_mitra`, `.agregat_posisi(rows,"spk")`,
  `vendor_bill_service.grir_by_po`, `.grir_ledger_balance`.
- Produces: `async def rekonsiliasi(entity_id: str) -> dict` →
  `{entity_id, dinilai_per, wip: {akun, saldo_akun, roll_di_mitra, terikat_langkah, roll_yatim, jasa_murni_tertunda,
  buku_pembantu, selisih, cocok}, per_spk: [{mko_id, mko_number, status, nilai_di_mitra, jasa_murni_tertunda,
  nilai_wip}], gr_ir: {akun, saldo_akun, po, makloon, tak_terhubung, tagihan_jasa_menunggu_faktur, selisih_makloon,
  selisih, cocok}}` (rupiah 2 desimal; selisih = buku besar − buku pembantu; GR/IR `selisih` = tak terhubung +
  selisih makloon). Toleransi = `finance.rounding_tolerance_rupiah`.

- [ ] **Step 1: Uji merah** — hitungan tangan di komentar: roll subcon A Rp 4.000.000 (terikat langkah), roll subcon yatim
  Rp 1.000.000, jasa murni tertunda Rp 250.000, saldo 1-1350 Rp 5.250.000 → `selisih 0`, `roll_yatim 1.000.000`,
  `cocok True`; jurnal manual (fixture, izinkan) Dr 1-1350 Rp 100.000 → `selisih 100.000`, butir `wip_makloon_cocok`
  `warning`. GR/IR: tagihan jasa menunggu faktur net Rp 900.000 = sisa GR/IR SPK Rp 900.000, baris tak terhubung Rp 50.000 →
  `selisih 50.000`. Endpoint: Tanpa Acuan + `accounting.view` → 200; tanpa izin → 403; "Semua PT" → 400.
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** layanan + rute + butir (link `{"view": "closing", "preset": {"seksi": "wip-makloon"}}`, label "Saldo WIP
  makloon & GR/IR sama dengan buku pembantunya", nilai = jumlah selisih dalam rupiah, kalimat "(keadaan hari ini)") + jalur
  nominal.
- [ ] **Step 4:** jalankan T6 + `test_PK43_*` (daftar periksa) + `test_G3C_T6_penjaga.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T6 rekonsiliasi WIP makloon dan GR/IR per PT + butir tutup buku (MK-1)`.

### Task 7: Butir tutup buku kas & hutang (BR-05, laporan 14)

**Files:**
- Modify: `backend/services/closing_checklist.py`
- Test: `backend/tests_mem/test_G6A_T7_butir_tutup_buku.py`

**Interfaces:**
- Produces butir (semua `warning`, tidak menghalangi): `kas_menunggu` (PKK `menunggu_persetujuan`, opname
  `menunggu_persetujuan`, pengeluaran kas kecil menunggu; bertanggal ≤ akhir periode), `tunai_belum_disetor` (titipan
  `dipegang`/`sebagian_disetor` + setoran `diajukan`; rincian nominal), `reimbursement_belum_dibayar` (klaim disetujui,
  hutang `open`), `hutang_cocok` (per jenis: `_ap_reconciliation` usaha & `_ap_reconciliation_biaya` atas sisa tagihan PT,
  keadaan hari ini). `bank_cocok` menambah `rincian.keluar` (mutasi keluar belum dicocokkan) tanpa mengubah hitungan.

- [ ] **Step 1: Uji merah** — per butir: keadaan kosong → `ok` 0; satu dokumen menunggu → `warning` 1 dengan nomornya di
  kalimat; dokumen PT lain / sesudah akhir periode tidak terhitung. `hutang_cocok`: tagihan usaha Rp 1.000.000 terposting
  + jurnal manual (fixture, izinkan) Cr 2-1100 Rp 10.000 → selisih usaha Rp 10.000 `warning`; biaya cocok.
  Pembukti "tidak berlaku" (sudah di BASIS, G5-B): `uang_muka_cocok` sudah memuat UMP belum dibayar & pemakaian uang muka
  gagal (c1 butir 12) — uji membuktikan satu UMP `approved` muncul di `rincian.uang_muka_pemasok_belum_dibayar`; 09-CC-05
  (Meja hutang jatuh tempo dari `open_payables`) sudah G1-A.
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** implementasi butir (dekorator `@butir`, sumber angka = pemilik angkanya); UNIT layar di T10.
- [ ] **Step 4:** jalankan T7 + `test_PK43_*` + `test_G5B_T4_buku_pembantu.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T7 butir tutup buku: kas menunggu, tunai belum disetor, reimbursement, hutang cocok`.

### Task 8: VB-3a — templat tagihan berulang + job lahir draf (uang)

**Files:**
- Create: `backend/services/recurring_template_service.py`, `backend/routers/recurring_templates.py`
- Modify: `backend/services/expense_bill_service.py` (`terbit_dari_templat`), `backend/indexes.py` (id index
  `recurring_templates`; wajib-ada `vendor_bills.uq_recurring_key`), `backend/services/scheduler_service.py` (job
  `recurring_drafts` 06:40, tautan `recurring-bills`), `backend/server.py` (router), `backend/nominal_registry.py`
- Test: `backend/tests_mem/test_G6A_T8_tagihan_berulang.py`

**Interfaces:**
- Produces (layanan):
  - `async def buat(kind: str, body: dict, actor: dict, entity_id: str) -> dict` (kind `tagihan` | `jurnal`); `ubah(t, body,
    actor)`, `jeda(t, actor)`, `lanjut(t, actor)`, `akhiri(t, actor, alasan)`, `daftar(kind, scope, status, page,
    page_size)`, `ambil(tid)`.
  - Dokumen `recurring_templates`: `id rtpl_*`, `kind`, `entity_id`, `name`, `vendor_id` (tagihan), `lines[]`,
    `tax_mode`, `ppn_amount`, `nominal_mode` `tetap|perkiraan`, `hari_terbit` 1–28, `jatuh_tempo_hari` 0–365,
    `mulai` YYYY-MM (≥ bulan ini), `berakhir` YYYY-MM-DD (wajib tagihan), `status` `aktif|jeda|selesai`, `next_period`,
    `versi`, `riwayat[]`, `created_by_id/name`, `editors[]`.
  - `async def lahirkan(tanggal: Optional[date] = None) -> dict` (job): per templat aktif, selama `next_period` P ≤ bulan
    `tanggal` dan tanggal lahir P (`hari_terbit`) ≤ `tanggal` dan P ≤ bulan `berakhir`: sisip draf ber-id
    `vbill_rec_<sha1(templat:P)[:12]>` + `recurring_key = "<templat>:<P>"` (sudah ada / DuplicateKey = sudah lahir) → CAS
    `next_period: P → P+1`. P > `berakhir` → `selesai`. PT `tagihan_biaya.aktif` mati → dilewati tanpa memajukan.
  - `expense_bill_service.terbit_dari_templat(t, period, tanggal) -> dict`: isi lewat `_isi` (vendor, baris, PPN pada tanggal
    tagihan), status `draft`, `created_by_id` = pembuat templat, `editors` = pembuat + pengubah templat,
    `recurring_template_id`, `recurring_key`, `period`, `nominal_mode`, `dipindah_dari` (M23).
  - `async def tanggal_terbuka(entity_id: str, tgl: str) -> str` — tanggal ≥ `tgl` di luar periode tertutup.
- Rute: `GET/POST /api/recurring-bills`, `GET/PATCH /api/recurring-bills/{id}`, `POST …/{id}/pause|resume|end`
  (`expense_bill.view|create|update`; PT = PT aktif sesi, `guard_doc`).

- [ ] **Step 1: Uji merah** (hari ini dibekukan lewat `services.book_date._sekarang`) — `U1` job 2× hari yang sama → satu draf;
  `U2` mati 2 bulan → dua draf berurutan; `U3` bulan sesudah `berakhir` → tanpa draf, templat `selesai`; `U4` draf diubah
  nominalnya lalu diajukan → jurnal nilai baru, jejak memuat nilai templat & draf; `U5` templat diubah sesudah draf lahir →
  draf lama tetap; `U6` draf dibatalkan tidak lahir ulang; jeda lalu lanjut → `next_period` = bulan berjalan, periode
  terlewat dicatat di riwayat; `U7` dua `lahirkan` serentak (`asyncio.gather`) → satu draf; `U8` periode lahir sudah ditutup →
  draf bertanggal tanggal terbuka pertama + `dipindah_dari`; `U9` validasi simpan (vendor produk, akun bukan beban,
  `mulai` lampau, `berakhir` kosong, `hari_terbit` 29) → 400/422 tanpa tulisan; `U10` izin: Tanpa Acuan + `expense_bill.*` →
  200, Manajer Kosong → 403; pembuat templat tidak boleh menyetujui draf di atas batas bila `min_orang = 2`.
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** implementasi layanan, `terbit_dari_templat`, rute, indeks, job, jalur nominal.
- [ ] **Step 4:** jalankan T8 + `test_G4C_T5_*`, `test_G4C_T6_*` + `test_G4E_T6_berulang.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T8 templat tagihan berulang: draf lahir sekali per periode, periode tertutup dipindah (VB-3)`.

### Task 9: VB-3b — templat jurnal berulang (draf usulan jurnal) + pengingat + butir tutup buku (uang)

**Files:**
- Modify: `backend/services/recurring_template_service.py`, `backend/services/journal_proposal_service.py` (status `draft`,
  `ubah_draf`, `setujui`/`tolak` menerima draf), `backend/routers/recurring_templates.py` (`/api/recurring-journals`),
  `backend/routers/gl.py` (`PATCH /api/gl/journal-proposals/{id}` draf), `backend/indexes.py`
  (`journal_proposals.uq_recurring_key`), `backend/config_catalog_vendor_biaya.py` (kunci pengingat),
  `backend/services/closing_checklist.py` (`draf_berulang`), `backend/tests_mem/test_KFT1_izin_pengaturan.py` (`G6A_KUNCI`)
- Test: `backend/tests_mem/test_G6A_T9_jurnal_berulang.py`

**Interfaces:**
- Produces: usulan draf `{status: "draft", recurring_template_id, recurring_key, period, payload{date = journal_date(PT,P)
  atau tanggal terbuka (M23), description, lines}, proposed_by_id = pembuat templat, editors[]}`; `ubah_draf(pid, payload,
  actor)` (izin `accounting.create`); `setujui` menerima `draft` dengan pembanding `[proposed_by_id, *editors]`.
  Validasi templat jurnal = `create_manual_entry(hanya_periksa=True)` (akun kontrol & rekening ditolak; 2-1120 dengan kalimat
  "hutang ke vendor dicatat lewat Tagihan Berulang").
- Pengingat: lahir draf → notifikasi ke pembuat templat; H-`tagihan_biaya.pengingat_akhir_templat_hari` sebelum `berakhir`
  sekali (`pengingat_akhir_at`); `selesai` → notifikasi.
- Butir `draf_berulang`: draf/menunggu dari templat dengan `period` = periode ini atau `dipindah_dari` di periode ini.
- M19 (sewa/asuransi dibayar di muka dibebankan bulanan) = templat jurnal Dr beban / Cr akun biaya dibayar di muka yang
  DIPILIH Finance di baris templat — tidak ada akun baru yang ditebak (H4).

- [ ] **Step 1: Uji merah** — `U1` draf jurnal bertanggal akhir periode (K-13) dan baris templat; `U2` templat berakun kontrol
  / akun rekening / 2-1120 → 400 berkalimat; `U3` lahir 2× → satu draf; `U4` draf diubah lalu disetujui → jurnal manual
  nilai baru, `approved_by`; `min_orang = 2` → pembuat templat 403, orang lain 200; `U5` pengingat sekali; kunci 0 = tanpa
  pengingat; PT lain tidak ikut (putaran `t1_config`); `U6` butir `draf_berulang` warning memuat nomor draf; `U7` izin
  `accounting.*` (Tanpa Acuan 200, Manajer Kosong 403).
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** implementasi.
- [ ] **Step 4:** jalankan T9 + `test_KFT6_*` (usulan jurnal) + `test_KFT1_izin_pengaturan.py` + `verify_config_convention.py`,
  `verify_config_text.py` → hijau.
- [ ] **Step 5:** commit `[G6-A] T9 templat jurnal berulang, pengingat akhir templat, butir draf berulang (VB-3)`.

### Task 10: Layar — Tagihan Berulang, Jurnal Berulang, label draf, seksi WIP, satuan butir

**Files:**
- Create: `frontend/src/features/finance/RecurringTemplatesView.jsx` (satu komponen, prop `kind`),
  `frontend/src/features/finance/RecurringTemplateModal.jsx`, `frontend/src/features/finance/MakloonWipReconPanel.jsx`,
  `frontend/src/features/finance/__tests__/g6aBerulang.test.js`
- Modify: `frontend/src/config/hubTabs.js` (`recurring-bills` di `accounts-payable`, `recurring-journals` di `ledger`),
  `frontend/src/config/navMeta.js`, `frontend/src/AppViewRouter.jsx`, `backend/access_modules.py` (nav), fixture bangkitan
  izin layar, `frontend/src/features/finance/ClosingParts.jsx` (seksi `wip-makloon`),
  `frontend/src/features/finance/ClosingChecklistPanel.jsx` (UNIT/RUPIAH butir baru),
  `frontend/src/features/finance/JournalProposalsPanel.jsx` (status Draf), daftar Tagihan (label "Berulang · <bulan>")

- [ ] **Step 1: Uji merah (jest)** — daftar templat memuat kolom (nama, PT, nominal tetap/perkiraan, hari terbit, berlaku s.d.,
  berikutnya, status) dan tombol menurut `can(...)`; modal mengirim isian; `checkValueText` butir baru; panel WIP menampilkan
  selisih; label "Berulang · Des 2026".
- [ ] **Step 2:** jalankan → merah.
- [ ] **Step 3:** implementasi (pop-up baku, banner PT, tombol mati saat Semua PT, memuat/galat/kosong).
- [ ] **Step 4:** jest pola `g6aBerulang|ClosingChecklist|roleReach`; `verify_ui_standard.py`, `verify_custom_modals`,
  `verify_entity_label.py` tanpa baris baru untuk berkas ini.
- [ ] **Step 5:** commit `[G6-A] T10 layar Tagihan Berulang, Jurnal Berulang, seksi WIP makloon di Tutup Buku`.

### Task 11: Paket tutup buku Asisten + dokumen + skrip mode lapor

**Files:**
- Modify: `backend/services/ai_finance_reports.py` (`_sheet_recon`: baris WIP makloon & GR/IR dari
  `/api/finance/closing/wip-makloon`), `ENTITY_REGISTRY.md` (`recurring_templates`, field baru), `scripts/verify_contract.py`
  bila perlu
- Create: `scripts/cek_data_2026_11_30_g6a_wip_makloon.py` (mode lapor: kueri §2.6 (1)(2) + N9-08)
- Test: `backend/tests_mem/test_G6A_T11_paket_dan_lapor.py`

- [ ] **Step 1: Uji merah** — lembar Pencocokan memuat "WIP makloon (1-1350)" dan "GR/IR (2-1150)" dengan selisih dari
  layanan T6; skrip tanpa `--apply` tidak menulis apa pun (jumlah dokumen semua koleksi sama).
- [ ] **Step 2–4:** implementasi; jalankan T11 + `test_G4fix_U_I1_paket_hutang_per_jenis.py` + `test_AGT4_*` → hijau.
- [ ] **Step 5:** commit `[G6-A] T11 paket tutup buku memuat WIP makloon & GR/IR; skrip cek data mode lapor`.

### Task 12: Verifikasi akhir & laporan

- [ ] Jalankan seluruh berkas uji G6-A + tetangga (daftar di laporan), penjaga statik terkait, jest terarah.
- [ ] Tulis laporan `…/scratchpad/g6/a-report.md`.
