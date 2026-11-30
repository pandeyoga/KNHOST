# Laporan G7-B — Showroom (rancangan c4, langkah §(d) 14) — DIHENTIKAN DI TITIK AMAN

Worktree: `/home/user/KNHOST/.claude/worktrees/agent-a21009a9374d86d0f` · BASIS `8287c67` · commit terakhir `09c3d15`.
Tidak di-push, tidak di-merge. Pohon kerja bersih.

Rancangan: `docs/superpowers/specs/2026-11-30-showroom-design.md` (11 isi wajib c4).
Rencana rinci: `docs/superpowers/plans/2026-11-29-g7-b-showroom.md` (T1–T9).

## Titik henti (perintah pemilik: G7 dihentikan di titik aman)

### Tugas selesai (rentang commit per tugas, untuk tinjauan per tugas)

| Tugas | Commit | Isi |
|---|---|---|
| Fase A | `85e1acc` | Rancangan showroom (11 isi wajib c4) + rencana rinci T1–T9 |
| T1 | `7dbb7ae` | Showroom = bidang `warehouse_sites.showroom` bertuan satu PT; rekening kasir/kas kecil lokasi lewat pintu rekening yang ada (kontrol dua orang dihormati); pemeriksaan aktivasi 7 langkah (rekonsiliasi bersih → akun per rekening B2 → kas kasir lokasi B3 → kas lama B5 → uang muka pemasok B4 → kas kecil lokasi → rekening setor); aktivasi = sakelar tulis H5 bawaan mati; izin `showroom.view/configure`; skrip lapor baca-saja `scripts/showroom_cek_aktivasi.py`; kerangka migrasi `g7b:izin-kasir` |
| T2 | `de0c993` | `sale_site_id` di pesanan (isian / lokasi kerja tunggal akun yang showroom aktif), kwitansi (isian / lokasi jual bersama pesanan), kas (`site_id` potret lokasi rekening di `create_cash` + `sale_site_id`), opname (`site_id`); tunai di showroom aktif → kas kasir lokasi jual (satu otomatis, banyak wajib pilih 409, di luar lokasi 400) |
| T3 | `50f7915` | `ar_receipt.receive_cash` gantikan `cash.create` di `mode_tunai`; `order.allocate_held` gantikan `payment_report.decide` di pagar Lapor Bayar B3 (kwitansi dari Terima laporan tetap lewat pemutusnya); HP & panel Bayar sebelum gudang ikut |
| T4 | `9be0a81` | Pecahan izin kas `cash_count.*`, `fund_transfer.*`, `petty_float.create` (rute & layar menerima pecahan ATAU `cash.*` lama selama peralihan) |
| T5 | `3c8c9ef` | Pagar lokasi kas `cash.all_locations` (`services/kas_lokasi.py`): rekening, buku rekening, daftar kas, opname, Pindah Dana, kwitansi tunai, antrean opname |
| T6 | `fc238d3` | 6 kunci C6 berlapis grup→PT→lokasi (`config_catalog_showroom.py`), `GET /api/showrooms/{id}/setor` usulan setor, aturan tujuan & opname sebelum setor di Pindah Dana, kas kasir showroom aktif hanya keluar untuk setor/opname/pengembalian dana retur |
| T7 | `09c3d15` | Antrean `kas_kasir_setor` (Meja Keuangan & Meja Saya, berizin, terpagar lokasi, nominal kas_bank) |

### Tugas belum dikerjakan
- **T8 Jual langsung** (pesanan + kwitansi kasir + lepas ke gudang; tutup jalur tunai NON-AR di lokasi jual showroom aktif; kunci
  `showroom.jual_langsung_batas` & `showroom.termin_jual_langsung`; koleksi niat `showroom_sales`). Baru tahap membaca kode
  (`routers/sales_orders.create_order`, `so_lifecycle_service.confirm_core`, `so_verify_service`) — **belum ada perubahan kode,
  tidak ada WIP**.
- **T9** Rekap per lokasi + chip Showroom di Kas & Bank › Rekening & Saldo + kotak Jual langsung di POS.

### Keadaan WIP
Tidak ada. T8 dihentikan sebelum berkas apa pun diubah; pohon kerja bersih sesudah `09c3d15`.

### Uji terakhir yang hijau (database tiruan, `-n 0`, terarah — BUKAN suite penuh)
- `test_G7B_T1…T7` semua hijau (T1 6, T2 8, T3 5, T4 6, T5 6, T6 8, T7 5).
- Tetangga hijau sesudah tugas masing-masing: PRT9, KFIN01, KFT1, PRT5/PRT2 sapuan, KB1_2/KB1_4/KB1_6, KB3_1…KB3_5, PK20, PMT3,
  PMT4, G1A_T1, LB1…LB6, G4B_T1/T2, G5A_T2, G5C_T1, G2A_T3/T4, CRT3, F1_3/F1_4, G2C2_T1/T2/T3/T10, G3A_T1/T2/T6*, G3B_T7/T8,
  G3C_T4/T6/FX4 (± 600 uji).
- Jest: lb7RincianPesanan, lb8MejaHp, f10DispatchPaymentGate, kb1KasBank, kb3Opname, kb3DanaTetap, mejaG2C2*, mnt2LayarKeuangan,
  mejaG2KeuanganAksi, mejaDeskFrame, kb4Pd — hijau.
- Penjaga: INV-PERM-01 (`verify_permission_checked`) 0 pelanggaran; INV-ROLE-03 (`verify_role_gate_api`) 0; INV-CFG-TXT 0;
  INV-CFG-KONV 0; `audit_config_wiring.py` ✅.
- **Merah yang diketahui (berkas bangkitan, bukan kode)**: `test_G2C2_T5_sapuan_alat::test_SW06_peta_endpoint_izin_tidak_basi`
  dan `test_G3A_T6_panel_403::test_peta_endpoint_izin_tidak_basi` — `petaEndpointIzin.json` basi karena rute baru
  `/showrooms/*` dan izin rute opname/Pindah Dana berubah. Pembangkitnya `scripts/audit_sales_roles_ux.py --ekspor-peta`
  dilarang dijalankan jalur → lead membangkitkan saat gabung.

### Yang perlu dilakukan untuk melanjutkan
1. T8 sesuai rencana (§5 rancangan): `services/jual_langsung_service.py` (`jalankan(site_id, body, request, actor)`), rute
   `POST /api/showrooms/{site_id}/jual-langsung` + `GET /api/showrooms/jual-langsung/{jual_id}`, dua kunci `showroom.*` di
   `config_catalog_showroom.py` (KFT1 `G7B_KUNCI` 6 → 8), tolak termin NON-AR (`kontan/tunai/cash`, mis. `CASH`) bila
   `sale_site_id` showroom aktif di `create_order`, JENIS nominal `jual_langsung`, ENTITY_REGISTRY `showroom_sales`.
   Catatan teknis: uji tiruan wajib memakai roll utuh (mongomock tidak mendukung `array_filters` di
   `roll_service.set_order_rolls_status` untuk reservasi sebagian roll); `verification` pesanan diset `status: verified`
   + `approval_required: False` lalu `so_transition reserved→approved` + `set_order_rolls_status(committed)` + `confirm_core`.
2. T9 rekap + layar.
3. Lead: bangkitkan ulang `petaEndpointIzin.json` / `configKeyIndex.json` / fixture fe03 / `CODEBASE_MAP.md`; selaraskan
   `JUMLAH_MIGRASI` PRT9 (jalur ini 27 → 28, migrasi `g7b:izin-kasir`) dan `KFT1` (`G7B_KUNCI = 6`) dengan jalur lain.

## Pengaturan & izin baru

| Kunci | Bawaan | Lingkup | Bertanggal | Izin ubah |
|---|---|---|---|---|
| `kas.setor_cara` | `bank_harian` (M15 a) | grup·PT·lokasi | tidak | settings.manage |
| `kas.kasir_modal_kembalian` | 0 | grup·PT·lokasi | **ya** | settings.manage |
| `kas.kasir_batas_saldo` | 0 (tanpa batas) | grup·PT·lokasi | tidak | settings.manage |
| `kas.setor_tenggat_jam` | 24 (hari yang sama) | grup·PT·lokasi | tidak | settings.manage |
| `kas.opname_sebelum_setor` | tidak | grup·PT·lokasi | tidak | settings.manage |
| `kas.kasir_boleh_bayar_lain` | tidak (M15 b) | grup·PT·lokasi | tidak | settings.manage |

Izin baru: `showroom.view/configure` (Admin, Manajer, Finance via K-FIN-01); `ar_receipt.receive_cash` (pemegang `cash.create`);
`order.allocate_held` (pemegang `payment_report.decide`; syarat lihat `nominal.harga_jual`); `cash_count.view/create/approve`,
`fund_transfer.view/create/approve/delete`, `petty_float.create` (pemegang `cash.*` padanan); `cash.all_locations` (pemegang
`cash.view`). Migrasi sekali `g7b:izin-kasir` (`custom_role_service.migrate_g7b_izin_kasir`, dipanggil bootstrap) →
`JUMLAH_MIGRASI` PRT9 = 28.

## Menyimpang dari rencana/standar (+ alasan)
1. **T4 pecahan izin kas sebagai ALTERNATIF** (`require_any_permission([(baru), (cash.* lama)])`), bukan pengganti penuh: pemegang
   `cash.create` lama tetap bisa opname/Pindah Dana. Tujuan c4-7 (kasir tanpa kas manual) tercapai; pencabutan pembaca lama
   dititipkan ke paket izin sisa G9-B. `approval_kinds` & `kontrol.*` (`selisih_kas`, `pindah_dana`) masih menyebut `cash.approve`.
2. **T5 pagar lokasi hanya bila pelaku PUNYA lokasi kerja** (tanpa lokasi = belum ditetapkan = tanpa pagar, konvensi pagar gudang
   `location_scope`) — rencana awal "tanpa lokasi = tanpa rekening" mematahkan peran kustom lama (KB3_3). Review Focus #3 berubah.
   Rekening bank tidak dipagar; kas besar tunai tanpa lokasi tersembunyi bagi pelaku terpagar.
3. **T3**: kwitansi dari Terima laporan bayar (`payment_report_id`) tetap dibebaskan oleh `payment_report.decide` (pemutus laporan
   = jalan Lapor Bayar itu sendiri), selain `order.allocate_held`.
4. **Modal kembalian** = pengaturan lokasi bertanggal, bukan bidang rekening (M13 c memilih lingkup lokasi).
5. **Toleransi selisih opname** tetap kunci per PT yang ada (`kontrol.selisih_kas.batas_nominal`, M7 c) — tidak ditambah lapisan lokasi.
6. Antrean `kas_kasir_setor` adalah antrean MEJA berbasis saldo, bukan antrean persetujuan beranda → tidak ada pasangan
   `verify_home_kpi.EXPECT` (penjaga itu memeriksa `approval_backlog_service.QUEUES`).
7. Uji lama yang menyematkan izin rute/tabel diselaraskan (bukan dilonggarkan): KB1_4, KB3_2, KB3_4 (daftar izin ditolak kini
   "pecahan,lama"), lb7/lb8 jest (Finance memegang `order.allocate_held`), G2C2_T1/G3C_T4 (pembangun antrean baru), G3A_T2
   (sumber "kas" + antrean setor).

## Peta dampak yang sudah dikerjakan
Lapor Bayar/tahan bayar (T3), titipan sales D1 & setoran ke kasir (T3 izin, T5 pagar, T2 potret), HP sales (T2 bawaan lokasi jual +
T3 layar HP), Meja Keuangan/Meja Saya per lokasi (T5, T7), opname per lokasi (T2 potret), Pindah Dana/setor (T4, T6), retur tunai
(T6 U6: pengembalian dana retur dari kas kasir tetap boleh), nominal kas & bank (T6, T7). **Belum** (T8/T9): komisi walk-in, plafon
kredit walk-in, titipan per PT pada jual langsung, rekap. Tutup buku: tidak dikerjakan (wilayah G6-A `closing_checklist.py`) —
usul butir "kas kasir belum disetor".

## Titik henti H yang ditemui
- H5: aktivasi showroom di PT nyata tidak dinyalakan (bawaan tidak ada showroom aktif; skrip lapor baca-saja saja).
- H3: tidak ada skrip data nyata dijalankan. H7: serah terima jual langsung direncanakan lewat alur ambil yang ada (gate RFID tidak dilewati).

## Kekhawatiran
- `cash_ledger.create_cash` (pintu kas tunggal) kini memanggil `showroom_service.periksa_keluar_kasir` untuk setiap kas keluar
  (satu baca rekening/lokasi tambahan) — hanya berakibat di kas kasir showroom aktif, tetapi menyentuh jalur semua modul uang.
- Keunikan/perilaku bersamaan (aktivasi CAS, potret) hanya teruji di mongomock — "belum teruji" di MongoDB asli.
- Layar showroom (chip) belum ada; kotak antrean "Setor" di Meja Keuangan belum diuji jalan di peramban.
