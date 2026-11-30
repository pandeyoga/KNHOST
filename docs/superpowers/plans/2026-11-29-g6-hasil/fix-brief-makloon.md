# Gelombang perbaikan tinjauan akhir G6 — wilayah MAKLOON

Baca dulu aturan bersama: `…/scratchpad/g6fin/fix-common.md` (WAJIB). Pesan commit memakai awalan `[G6-fix] <butir>: …`.
Sumber temuan: `…/scratchpad/g6fin/final-review-makloon.md` (bagian Important + Minor), dengan probe di `…/scratchpad/g6fin/probe-makloon/`.
Konteks jalur: rencana `docs/superpowers/plans/2026-11-29-g6-b-selisih-makloon.md`; laporan jalur `…/scratchpad/g6/b-report.md`.

## Langkah 0
- Anda berada di worktree git terpisah. Jalankan `git reset --hard a4061bc` lalu pastikan `git log --oneline -1` = a4061bc.
- Siapkan lingkungan: `cp /home/user/KNHOST/backend/.env backend/.env` dan `ln -sfn /home/user/KNHOST/frontend/node_modules frontend/node_modules`. Keduanya jangan di-commit.
- PERHATIAN: tanggal sekarang sudah lewat 1 Des 2026 WIB. Beberapa uji G6-A/G6-C/G5-B merah karena kalender, bukan karena kode Anda; agen lain memperbaikinya. Untuk uji tetangga yang menyentuh berkas itu, jalankan dengan jam digeser:
  `PYTHONPATH=/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/tmplugin <python> -m pytest -p geser_waktu …` (bawaan 2026-11-30T05:00Z).

## Butir wajib
1. **I-1.** Batal SPK, retur bahan, dan susut bahan sesudah ada kiriman per kiriman harus memakai nilai bahan yang MASIH di mitra (sesudah konsumsi kiriman), bukan nilai saat dikirim.
   - Lokasi: `makloon_order_service.py:2565-2568, :2614`, `makloon_loss_service.py:52-54, :110-112`.
   - Target: rekon MK-1 cocok, 1-1300/1-1350 benar, klaim mitra tidak berlebih.
   - Probe PK1 dan PK2 diangkat jadi uji resmi.
2. **I-2.** Kiriman yang gagal di tengah tidak boleh ditimpa GRN kiriman lain, dan tidak boleh diabaikan penerimaan akhir sesudah admin melepas kunci saga.
   - Pintu kiriman/penerimaan berikutnya menolak (409, pesan Indonesia yang menunjuk GRN tertunda) selama `kiriman_progress` milik kiriman lain belum tuntas. Kiriman yang gagal bisa dilanjutkan dari potretnya.
   - Layar Kunci Saga memperingatkan bila langkah punya kiriman setengah jalan.
   - Lokasi: `makloon_kiriman_service.py:249-260`, `makloon_order_service.py:1709-1718, :2063`, `routers/saga_locks.py:57-80`.
   - Probe PK3 dan PK3b diangkat jadi uji resmi.

## Ikut bila murah (di jalur kode yang sama; sebutkan mana yang dikerjakan)
- **M-6 T2-M1.** `_siapkan_selisih` → `preflight_entry` tanpa tangkapan, sehingga akun nonaktif menghasilkan 500. Jadikan 409/400 dengan pesan jelas.
- **M-3.** Terapkan `tutup_kiriman.per_roll` segera sesudah tulisan akhir `receive_step` (pola selisih/susut). Nominal panel Posting Gagal untuk langkah tutup dibaca dari jurnal yang kurang.
- **M-2.** Pembaca `steps[].tariff` (kartu Ongkos jasa, lencana langkah, skor mitra) memuat jasa kiriman: pakai `service_value − aux_cost` atau simpan `tariff_total`.
- **M-1 (INV-HOME-01).** Daftar `GET /vendor-bills?status=pending_approval` ikut memuat tagihan jasa berpengajuan selisih menunggu, satu definisi dengan QUEUES, atau pasang saringan setara di `QUEUE_PRESETS["vendor_bill"]`. Selaraskan `RECOUNT` di `backend/test_core_f6_approval_coverage_poc.py`. Bila ternyata tidak murah, sebutkan alasannya.
- **M-4.** Konfirmasi "Setujui selisih" menyebut potongan uang muka mitra bila PT mengaktifkannya.
- **M-5.** Label status SPK Bahasa Indonesia di `MakloonWipReconPanel.jsx`.

## Wilayah
Berkas makloon (`makloon_*`, `goods_receipt_close_service`, `routers/makloon_orders.py`, `routers/saga_locks.py`, layar `purchasing/makloon/*`, `MakloonWipReconPanel`), `approval_backlog_service`/`vendor_bills` (hanya untuk M-1).
Agen lain sejajar mengerjakan wilayah tutup buku/aset/berulang/pihak: `recurring_*`, `journal_proposal_service`, `closing_checklist`, `fixed_asset*`, `bill_payment_void_service`, `party_resolver`, `subledger_check_service`, serta uji G6A_T8/T9, G6C, dan G5B. Jangan ubah berkas-berkas itu. Bila butir Anda butuh, sebut di laporan.

Laporan: `…/scratchpad/g6fin/fix-report-makloon.md`.
