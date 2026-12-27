# 🧾 GATE RECEIPT — Kain Nusantara

> Bukti verifikasi otomatis. Dihasilkan `scripts/gate.sh`. JANGAN edit manual.

- **Waktu:** 2026-12-28 05:32:25
- **Mode:** `quick`  ·  **Durasi total:** 1424s  ·  **Pekerja statik:** 2
- **Backend:** DOWN / tidak diperiksa (mode quick atau Phase 0)

| Gate | Hasil |
|------|-------|
| guard:auth_coverage (INV-AUTH-01) | PASS (8s) |
| guard:auth_coverage SELF-TEST (bukti-merah penjaga auth) | PASS (1s) |
| guard:satu_pintu SELF-TEST (INV-PINTU-01…08, tiap pemeriksa bisa memerah dan tidak salah tuduh) | PASS (0s) |
| guard:satu_pintu (INV-PINTU-01…08, satu pekerjaan satu pintu) | PASS (84s) |
| validate_compliance (file/naming/docs/api/env) | FAIL (12s) |
| check_nav_map (navigasi vs SSOT) | FAIL (0s) |
| guard:modal_dismiss (INV-UI-01, modal auto-close) | PASS (1s) |
| guard:nama_layar SELF-TEST (bukti-merah nama yang lupa diimpor) | PASS (7s) |
| guard:nama_layar (INV-NAMA-01, nama yang dipakai layar ada) | PASS (68s) |
| guard:knselect_contract (FE-02, pilihan wajib onValueChange) | PASS (0s) |
| guard:access_catalog_nav (FE-03, katalog modul ↔ menu) | PASS (1s) |
| guard:access_catalog_nav SELF-TEST (KP-T9, bukti-merah aturan 1–4) | PASS (0s) |
| guard:desk_targets (FE-06, target antrean ke layar nyata) | PASS (0s) |
| guard:create_modal SELF-TEST (bukti-merah penjaga create pop-up) | PASS (0s) |
| guard:create_modal (INV-UI-05, tombol Buat = pop-up konsisten) | FAIL (2s) |
| guard:blocking_dialogs SELF-TEST (bukti-merah + anti tuduh palsu) | PASS (0s) |
| guard:blocking_dialogs (INV-UI-06, alert/confirm/prompt dilarang) | PASS (9s) |
| guard:list_export SELF-TEST (bukti-merah + CSV rusak harus memerah) | PASS (0s) |
| guard:list_export (INV-UI-07, daftar berhalaman wajib bisa diunduh) | PASS (5s) |
| guard:money_idempotency SELF-TEST (bukti-merah axios langsung ke jalur uang) | PASS (0s) |
| guard:money_idempotency (INV-MONEY-IDEM-01, form uang ber-Idempotency-Key) | PASS (2s) |
| guard:detail_modal SELF-TEST (bukti-merah + anti tuduh palsu) | PASS (0s) |
| guard:detail_modal (INV-UI-08, panel rincian wajib pop-up) | PASS (5s) |
| guard:picker_portal SELF-TEST (bukti-merah + anti tuduh palsu, 16 kasus) | PASS (20s) |
| guard:picker_portal (INV-UI-09, pemilih wajib ber-portal · pop-up bukan anak <label>) | PASS (22s) |
| guard:escape_layers SELF-TEST (bukti-merah + anti tuduh palsu, 13 kasus) | PASS (4s) |
| guard:escape_layers (INV-UI-10, Esc menutup lapisan teratas saja) | PASS (4s) |
| guard:custom_modals SELF-TEST (ratchet dua arah, 9 kasus) | PASS (0s) |
| guard:custom_modals (INV-UI-11, pop-up buatan sendiri hanya boleh berkurang) | PASS (4s) |
| guard:page_tabs SELF-TEST (ratchet dua arah + batas tab hub + tab tingkat ketiga, 14 kasus) | PASS (0s) |
| guard:page_tabs (INV-UI-12/13/14, tab maks 2 tingkat · maks 6 tab per hub · tanpa tab tingkat ketiga) | PASS (8s) |
| guard:ui_baku SELF-TEST (ratchet dua arah, 13 kasus) | PASS (0s) |
| guard:ui_baku (INV-UI-15, layar memakai komponen baku) | PASS (9s) |
| guard:isian_angka SELF-TEST (dua arah, 16 kasus) | PASS (0s) |
| guard:isian_angka (INV-UI-16, isian berkoma tidak memakai type=number) | PASS (14s) |
| guard:jendela_aman SELF-TEST (dua arah, 15 kasus) | PASS (1s) |
| guard:jendela_aman (INV-UI-17, jendela tertutup hanya bila berhasil & tidak mengosongkan diri) | FAIL (14s) |
| guard:ui_satu_bentuk SELF-TEST (dua arah, 20 kasus) | PASS (0s) |
| guard:ui_satu_bentuk (INV-UI-18, satu bentuk untuk layar, jendela, dan HP) | PASS (6s) |
| guard:definisi_penjualan SELF-TEST (dua arah, 17 kasus) | PASS (0s) |
| guard:definisi_penjualan (INV-JUAL-01, angka penjualan dari satu modul) | PASS (31s) |
| guard:view_aliases SELF-TEST (bukti-merah dua arah, 8 kasus) | PASS (0s) |
| guard:view_aliases (INV-NAV-02, alias layar tidak memutus pintu/hak) | PASS (0s) |
| guard:config_text SELF-TEST (bukti-merah satu kasus per aturan T1–T7) | PASS (0s) |
| guard:config_text (INV-CFG-TXT, teks Pengaturan awam & bersub-judul) | PASS (3s) |
| config_key_index (KF-T4, indeks kunci layar selaras registry) | PASS (3s) |
| guard:config_convention SELF-TEST (bukti-merah tujuh kasus) | PASS (0s) |
| guard:config_convention (INV-CFG-KONV, kunci baru menyebut izin, lingkup, bertanggal) | PASS (4s) |
| guard:payment_vocab SELF-TEST (bukti-merah dua arah, 18 kasus) | PASS (0s) |
| guard:payment_vocab (INV-PAY-VOCAB-01, pilihan cara bayar dari daftar induk) | PASS (36s) |
| guard:to_list_bound SELF-TEST (bukti-merah dua arah, 11 kasus) | PASS (28s) |
| guard:to_list_bound (INV-PERF-01, to_list(n>20000) dilarang) | PASS (31s) |
| guard:hari_wib SELF-TEST (bukti-merah + anti tuduh palsu, 26 kasus) | PASS (0s) |
| guard:hari_wib (INV-HARI-WIB-01, hari ini = hari WIB) | PASS (85s) |
| guard:pintu_cari SELF-TEST (bukti-merah + anti tuduh palsu, 16 kasus) | PASS (1s) |
| guard:pintu_cari (INV-CARI-01, kode/nama barang dicari seperti terlihat) | PASS (174s) |
| guard:samar_berkas SELF-TEST (bukti-merah + anti tuduh palsu, 11 kasus) | PASS (1s) |
| guard:samar_berkas (INV-SAMAR-BERKAS-01, unduhan dan cetakan seperti terlihat) | PASS (32s) |
| guard:nama_modul SELF-TEST (bukti-merah + anti tuduh palsu, 15 kasus) | PASS (0s) |
| guard:nama_modul (INV-NAMA-MODUL-01, modul.nama benar-benar ada) | PASS (81s) |
| guard:codebase_map SELF-TEST (bukti-merah dua arah, 6 kasus) | PASS (28s) |
| guard:codebase_map (INV-DOC-01, CODEBASE_MAP.md selaras kode) | PASS (18s) |
| guard:atomic_claim SELF-TEST (bukti-merah dua arah, 64 kasus) | FAIL (41s) |
| guard:atomic_claim (INV-ATOMIC-01, saga/CAS endpoint multi-koleksi) | FAIL (44s) |
| guard:posting_coverage SELF-TEST (bukti-merah dua arah, 13 kasus) | PASS (23s) |
| guard:posting_coverage (INV-POST-01, jurnal dokumen lewat pintu tahan-gagal) | PASS (21s) |
| guard:cash_single_door SELF-TEST (bukti-merah dua arah, 15 kasus) | PASS (21s) |
| guard:cash_single_door (INV-CASH-01, kas lewat satu pembuat) | PASS (18s) |
| guard:uang_mundur SELF-TEST (bukti-merah dua arah, 15 kasus) | PASS (0s) |
| guard:uang_mundur (INV-CASH-03, batal kas satu pintu + titipan bertanda langkah) | PASS (19s) |
| guard:akun_kas_satu_pintu SELF-TEST (bukti-merah dua arah, 13 kasus) | PASS (20s) |
| guard:akun_kas_satu_pintu (INV-CASH-02, akun kas jurnal lewat satu pembantu) | PASS (17s) |
| guard:akun_uang_muka_pemasok SELF-TEST (bukti-merah dua arah, 19 kasus) | PASS (1s) |
| guard:akun_uang_muka_pemasok (INV-UMP-01, uang muka pemasok lewat satu pembantu) | PASS (2s) |
| guard:pesanan_ke_gudang SELF-TEST (bukti-merah dua arah, 13 kasus) | PASS (311s) |
| guard:pesanan_ke_gudang (INV-KE-GUDANG-01, lepas ke gudang + terima pindah + saldo satu pintu) | PASS (15s) |
| guard:akun_hutang_satu_pintu SELF-TEST (bukti-merah dua arah) | PASS (1s) |
| guard:akun_hutang_satu_pintu (INV-HB-01, akun hutang lewat satu pembantu) | PASS (3s) |
| guard:party_journal SELF-TEST (bukti-merah dua arah) | PASS (0s) |
| guard:party_journal (INV-PIHAK-01, jenis jurnal terklasifikasi di pemeta pihak) | PASS (91s) |
| guard:roll_status_writer SELF-TEST (bukti-merah dua arah, 14 kasus + ratchet) | PASS (0s) |
| guard:roll_status_writer (INV-ROLL-02, satu penulis status roll) | PASS (37s) |
| guard:alokasi_pesanan SELF-TEST (bukti-merah dua arah) | PASS (1s) |
| guard:alokasi_pesanan (INV-LOT-01, pencadangan roll pesanan satu pintu) | PASS (53s) |
| guard:baris_pesanan SELF-TEST (bukti-merah dua arah) | PASS (0s) |
| guard:baris_pesanan (INV-BARIS-01, angka pesanan per baris + pelepas roll) | PASS (44s) |
| guard:susun_po SELF-TEST (bukti-merah dua arah) | PASS (0s) |
| guard:susun_po (INV-PO-BELI-01, satu penyusun PO + satu pencari harga beli) | PASS (44s) |
| guard:hak_roll SELF-TEST (bukti-merah dua arah) | PASS (1s) |
| guard:hak_roll (INV-JANJI-01, roll bebas menghormati janji ke pesanan) | PASS (104s) |
| ux_audit SELF-TEST (bukti-merah baseline UX + anti tuduh palsu) | PASS (0s) |
| ux_audit --strict (INV-UX-01, loading/empty/chart baseline) | FAIL (15s) |
| config_wiring (INV-CFG-01/04, satu sumber kebenaran) | PASS (25s) |
| config_wiring SELF-TEST (bukti-merah guardrail) | PASS (293s) |
| guard:config_fallback SELF-TEST (bukti-merah cadangan ≠ bawaan, konstanta, pengecualian basi) | FAIL (136s) |
| guard:config_fallback (INV-CFG-09, cadangan = bawaan registry) | FAIL (64s) |
| guard:config_entity SELF-TEST (bukti-merah value_of tanpa PT dokumen) | PASS (91s) |
| guard:config_entity (INV-CFG-10, nilai PT diteruskan) | PASS (56s) |
| audit_doc_refs SELF-TEST (bukti-merah relasi dokumen) | PASS (1s) |
| guard:ref_unlink SELF-TEST (bukti-merah dua arah, 8 kasus) | PASS (3s) |
| guard:ref_unlink (INV-REF-04, hapus dokumen wajib sapu tautan balik) | FAIL (69s) |
| guard:notif_audience SELF-TEST (bukti-merah dua arah, 14 kasus) | PASS (1s) |
| guard:notif_audience (INV-NOTIF-02, alamat notifikasi dari WEWENANG) | PASS (51s) |
| audit_i18n_id (label antarmuka Bahasa Indonesia) | FAIL (14s) |
| audit_i18n_id SELF-TEST (bukti-merah guardrail bahasa) | PASS (1s) |
| fix_i18n_id SELF-TEST (codemod tak boleh sentuh kode) | PASS (0s) |
| guard:entity_label (INV-UI-02, id entitas tak boleh tampil) | PASS (9s) |
| guard:error_notice (INV-UI-03, error tak boleh senyap) | PASS (1s) |
| guard:tanpa_skrip_luar (INV-UI-LUAR-01, tanpa berkas pihak luar) | PASS (4s) |
| guard:pemilih_alamat (INV-ALAMAT-01, satu pemilih alamat pelanggan) | PASS (10s) |
| guard:role_label (INV-ROLE-01, peran dari registry & izin) | PASS (11s) |
| guard:role_gate_ui SELF-TEST (bukti-merah sisipan roleIs/includes(role)) | PASS (16s) |
| guard:role_gate_ui (INV-ROLE-02, tombol dari izin) | PASS (15s) |
| guard:role_gate_api SELF-TEST (bukti-merah sisipan role_in/== admin) | PASS (0s) |
| guard:role_gate_api (INV-ROLE-03, wewenang backend dari izin) | PASS (34s) |
| guard:doc_fence SELF-TEST (bukti-merah dua arah) | PASS (1s) |
| guard:doc_fence (INV-SCOPE-02, dokumen lewat pagar PT & pemilik) | PASS (5s) |
| guard:permission_checked SELF-TEST (bukti-merah sisipan izin tanpa pemeriksa) | PASS (42s) |
| guard:permission_checked (INV-PERM-01, izin di katalog diperiksa server) | PASS (39s) |
| guard:izin_layar SELF-TEST (bukti-merah hak yang tidak ada di katalog) | PASS (1s) |
| guard:izin_layar (INV-PERM-03, hak yang ditanyakan layar ada di katalog) | PASS (6s) |
| guard:derived_fields (INV-UI-04, field turunan tak boleh dari respons daftar) | PASS (3s) |
| audit_entity_isolation SELF-TEST (bukti-merah pagar isolasi) | PASS (7s) |
| guard:write_scope SELF-TEST (INV-ENTITY-02, mode gabungan hanya-lihat) | PASS (0s) |
| guard:warehouse_scope SELF-TEST (E4.1, gudang khusus badan usaha) | FAIL (8s) |
| guard:numeric_bounds (INV-NUM-01, statik+runtime) | FAIL (1s) |
| seed_realistic | SKIP |
| verify_data_integrity | SKIP |
| gate runtime (IDOR/race/state/sweep/health) | SKIP |
| config_roundtrip (INV-CFG-08, tiap kunci tulis→baca tiga jalur) | SKIP |
| INV-GATE-01 anti-residu | SKIP |

## ❌ VERDICT: MERAH — ADA GATE GAGAL. Lihat memory/BUG_REGISTRY.md. Perbaiki lalu jalankan ulang.

**Tingkatan:** `--quick` (statik ~7s) · default (~25s) · `--ci` (default + receipt JSON) · `--full` (+POC fase ~95s).

_Catatan: SKIP bukan PASS. Gate runtime harus dijalankan ulang saat backend hidup._
