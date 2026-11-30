# Gelombang perbaikan tinjauan akhir G6 — wilayah TUTUP BUKU / BERULANG / ASET / PIHAK

Baca dulu aturan bersama di `…/scratchpad/g6fin/fix-common.md` (WAJIB). Pesan commit diawali `[G6-fix] <butir>: …`.

Sumber temuan (bagian Important + Minor; probe ada di folder `probe-*` masing-masing):
- `…/scratchpad/g6fin/final-review-tutup.md`, probe `…/g6fin/probe-tutup/`
- `…/scratchpad/g6fin/final-review-pihak.md`, probe `…/g6fin/probe-pihak/`

## Langkah 0
- Anda berada di worktree git terpisah. Jalankan `git reset --hard a4061bc` dan pastikan `git log --oneline -1` = a4061bc.
- Jalankan `cp /home/user/KNHOST/backend/.env backend/.env` dan `ln -sfn /home/user/KNHOST/frontend/node_modules frontend/node_modules` (jangan di-commit).
- Plugin geser jam: `PYTHONPATH=/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/tmplugin <python> -m pytest -p geser_waktu …` dengan env `GESER_WAKTU=<ISO>` (bawaan 2026-11-30T05:00Z).

## Butir wajib
1. **Tutup I-1: bom waktu kalender di uji.** Ada 16 uji G6 yang merah permanen sejak 1 Des 2026 WIB:
   - `test_G6A_T8_tagihan_berulang` ×11;
   - `test_G6A_T9_jurnal_berulang` ×4, plus U5 yang merah mulai 10 Jan 2027;
   - `test_G6C_T8_lokasi_aset` U4.

   Bekukan jam per modul (time_machine sudah ada di venv; pakai fixture/penanda yang lazim di repo bila ada) atau turunkan tanggal dari jam yang sama dengan kode. Dua uji G5-B (`test_G5B_T7_kembali_hangus` U3, `test_G5B_R1_2_batal_potongan` U3) memakai `tanggal_buku()[:7]` untuk bulan yang ditutup.

   Kode produk tidak diubah untuk butir ini; menurut peninjau produknya benar. Bukti: jalankan semua uji G6A/G6C/G5B pada tiga jam — tanpa geser, `GESER_WAKTU=2026-11-30T17:20:00+00:00`, dan `GESER_WAKTU=2027-01-15T03:00:00+00:00`. Ketiganya harus hijau.

   Sapu juga uji `test_G6*` lain untuk pola yang sama dengan jalan yang sama, lalu sebutkan hasilnya.
2. **G6-C M1 (tutup M-1): kas pelepasan yatim.** Saat ini kas yatim bila proses mati di antara `create_cash` dan penanda niat (`disposal_intent.cash_txn_id`). Tulis penanda/id kas lebih dulu (id kas ditetapkan sebelum dibuat), atau pakai klaim, supaya ulang melanjutkan kas yang sama. Angkat probe dari `…/g6/probe-c*` atau probe-tutup.
3. **Pihak I-1: satu rumus hutang.** Cek harian buku pembantu (`subledger_check_service.py:205-213`, `used_deduction_refs`) harus memakai rumus hutang yang SAMA dengan rekonsiliasi hutang G6-A (`hutang_cocok` / `_ap_reconciliation`). Akibat yang harus hilang: retur beli di kontrabon draf/belum lunas tidak lagi membuat merah palsu. Angkat probe `test_p1_retur_kontrabon.py` dan `test_p1b_retur_kontrabon_api.py`.
4. **Pihak I-2: tagihan bertanggal maju.** Untuk buku selain piutang, buku besar dan buku pembantu dibaca dengan batas tanggal yang sama (usul peninjau: tanpa batas tanggal untuk buku selain piutang), sehingga tagihan biaya bertanggal maju tidak merah palsu. Angkat probe `test_p3_tagihan_maju.py`.
5. **Pihak I-3: pasang butir tutup buku `buku_pembantu_cocok`.** Butir ini diminta rancangan E8, dan fungsinya `butir_tutup_buku` sudah ada; pasang di `closing_checklist.CHECKS` dengan penyamaran nominal lewat registri. Angkat probe `test_p2_butir_tutup_buku.py`. Hitungan uji butir tutup buku diselaraskan dengan pembenar.

## Ikut bila murah (sebutkan mana yang dikerjakan)
- **Tutup M-2:** butir `tunai_belum_disetor` dan `kas_menunggu` membandingkan stempel UTC dengan akhir hari tanpa zona. Saring dengan `tanggal_buku(nilai) <= akhir` (probe `test_pt_lintas.py::test_K1`).
- **Tutup M-3 = Pihak M-1:** templat dan draf jurnal berulang membuang pihak baris (`journal_proposal_service._baris`). Pertahankan `party_type/party_id` dan pasang pemilih pihak di `RecurringTemplateModal.jsx` dan `JournalProposalsPanel.jsx`, memakai pola `JournalEntryModal` / `GET /gl/party-options`. Bila layarnya mahal, tolak akun pihak di templat dengan kalimat yang jelas dan sebutkan di laporan. Probe K2/P4.
- **Tutup M-4:** batal bayar menulis `payment_status: "unpaid"` walau masih ada pembayaran lain; hitung dari `bill_financials` atau hapus field itu.
- **Pihak M-2:** dokumen yang masih di Posting Gagal membuat buku merah tanpa sebab terjelaskan. Jadikan sebab terjelaskan ("posting gagal menunggu ulang").
- **Pihak luar cakupan:** `finance_case_actions.act_setor_dari_karyawan` tidak meneruskan `customer_id` (`:918`); cukup satu argumen.

## Wilayah
Berkas yang boleh diubah: `subledger_check_service`, `closing_checklist`, `journal_proposal_service`, `recurring_*`, `fixed_asset_service`, `bill_payment_void_service`, `finance_case_actions`, layar `finance/recurring/*`, `JournalProposalsPanel`, `SubledgerCheckPanel`, dan uji G6A/G6C/G6D/G5B.

Agen lain bekerja sejajar di wilayah MAKLOON: `makloon_*`, `goods_receipt_close_service`, `routers/makloon_orders.py`, `routers/saga_locks.py`, `approval_backlog_service`, dan daftar `vendor_bills` untuk status `pending_approval`. Jangan ubah berkas-berkas itu.

Laporan ditulis ke `…/scratchpad/g6fin/fix-report-tutup.md`.
