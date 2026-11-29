# G2-C1 "Izin putus sendiri + Fase 0 izin" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hak "boleh memutuskan dokumen buatan sendiri" menjadi **izin per aksi** (bawaan di peran Admin, bisa diberikan ke
peran lain), aturan empat mata mengikuti **jumlah pemegang izin di PT** (O0-1), paket "longgar" M7(a)/(c) dipasang sebagai
bawaan kode, dan gerbang nama peran Fase 0 (audit 06 §6) di layar dan backend diganti izin/sifat peran, dijaga ratchet
backend baru.

**Architecture:**
- Satu pintu tetap `services/dual_control.py` (`periksa` / `tolak_bila_pelaku_sama`, 49 titik pasang tidak disentuh).
  Pengecualian `role == "admin"` (`approval_matrix_service.is_admin`) diganti dua jalan yang tercatat di jejak:
  1. **izin putus sendiri** — sumber daya izin baru `putus_sendiri`, satu aksi per aksi kontrol (`setujui_po`,
     `kas_keluar_manual`, …), bawaan semua aksi di peran Admin;
  2. **satu-satunya pemegang izin** — bila di PT itu tidak ada orang lain (aktif, ditugaskan di PT itu) yang memegang izin
     memutus aksi tersebut, pelaku boleh memutus sendiri (O0-1). Izin memutus per aksi = kolom baru `izin` di
     `config_catalog_kontrol.KONTROL_AKSI`.
  Keduanya bisa dimatikan per PT (pengaturan) dan tidak berlaku untuk aksi di daftar "selalu dua orang"
  (`kontrol.admin_tetap_dua_orang`, kunci lama dipertahankan supaya isian VPS tetap terbaca).
- "Longgar" = bawaan kode: `kas_keluar_manual` dan `pengecualian_retur` keluar dari daftar selalu-dua-orang; selisih opname
  menjadi aksi bernominal dengan toleransi per PT (bawaan Rp5.000). Isian tersimpan di VPS tidak diubah (H3): skrip mode lapor.
- Fase 0: tuple/nama peran → `has_permission` atau sifat peran (`data_scope`, `kategori_kerja`); dua izin baru
  (`inventory.override_grade`, `logistics.view_pickup_code`); ratchet `scripts/guardrails/verify_role_gate_api.py`.
- Layar: tab Kontrol dua orang (bagian "Memutuskan dokumen sendiri"); gerbang layar → `can(...)`/jawaban server
  (`GET /api/approval-policies/can-decide/me` diperluas dengan penilaian kontrol dua orang, tanpa rute baru).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL; penjaga statik Python.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md` §1 (P5, P7, F4, F7, H5, H6, R3, S4, S5, S6, W2, W6),
  §6 "Fase 0";
- `docs/audit/permintaan-pemilik-2026-11-29/08_gap_rencana_vs_prinsip.md` — KF-01, IZ-04, IZ-05, NL-08, (c)6;
- `docs/audit/permintaan-pemilik-2026-11-29/09_gap_kas_bank_hutang.md` — IZ-01, NL-02, BR-03, Q1, Q2, Q7;
- `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` — DP-09, Q-A10 (D3 hanya mekanismenya);
- `docs/audit/permintaan-pemilik-2026-11-29/12_gap_meja_izin_visibilitas.md` — IZ-04 (sisi tombol PO), konteks saja.

**Keputusan pemilik yang dipakai** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- **M7 (a):** longgar untuk kas keluar di atas batas, pengecualian retur, E7, tagihan biaya, D3; pindah saldo (sekali per PT)
  tetap dua orang; B8/B11 diganti. **(b):** izin per aksi, bawaan di peran Admin, bisa ditambahkan ke peran lain.
  **(c):** selisih opname sampai toleransi per PT (mis. Rp5.000) dibukukan sendiri; di atasnya orang kedua.
- **O0-1:** ≥ 2 pemegang izin setuju di PT → wajib orang kedua; hanya 1 → boleh sendiri, tercatat.
- **Prinsip 29 Nov:** wewenang hanya dari izin; pengecualian juga berupa izin/pengaturan; peran bawaan = paket awal.
- `00_ATURAN_EKSEKUSI.md` §4.1 butir 3: kontrol dua orang = pengaturan, bawaan satu orang.

## Cek ulang di HEAD `a75ae29`

| Butir | Bukti di HEAD | Status |
|---|---|---|
| P5 / 09-IZ-01 | `dual_control.py:107-111,130-131` `_is_admin` → `approval_matrix_service.is_admin` (`role == "admin"`) | berlaku |
| 08-IZ-04/05, NL-08 | rancangan VB:218,473 dan kartu-pihak:174,315 memasukkan aksi baru ke `admin_tetap_dua_orang` | berlaku (dokumen) |
| 10-DP-09 / Q-A10 | `config_catalog_kontrol.py:230-231` daftar awal memuat `kas_keluar_manual`, `pengecualian_retur` | berlaku |
| 09-NL-02 | `selisih_kas` tanpa nominal, bawaan "2" (`config_catalog_kontrol.py:114`) | berlaku |
| O0-1 | tidak ada penghitung pemegang izin di `dual_control` | berlaku (baru) |
| S4 | `routers/home.py:51-53` nama `admin`/`manager` + `SETARA_PERAN` | berlaku |
| S5 | `routers/internal_requests.py:34-46` `CROSS_ENTITY_ROLES` lewat `role_in` | berlaku |
| F4 | `services/grade_service.py:17,30-34` `OVERRIDE_ROLES` + `SETARA_PERAN` (peran kustom beracuan Manajer pun ditolak) | berlaku |
| W2 | `services/logistics_service.py:48,303-307` `PICKUP_CODE_HIDDEN_ROLES` lewat `role_in` | berlaku |
| H6 | `routers/marketing.py:87` (`role $in […]`), `services/ai_tools.py:391` (`["sales","sales_admin"]`) | berlaku |
| R3 | `routers/scheduler.py:99` tuple 4 peran; `server.py:435` `role_in(…, ("admin","manager"))` | berlaku |
| P7/F7/H5/S6/W6 | `verify_role_gate_ui.py --list`: 18 baris di 15 berkas (rincian di Tugas 7) | berlaku |
| ratchet backend | tidak ada (`scripts/guardrails/` tanpa penjaga `role_in`/`category_of`/`== "admin"`) | berlaku |
| D3, E7, tagihan biaya | belum dibangun (G4-B, G5-B, G4-C) — hanya mekanismenya + catatan rancangan | bukan lingkup kode |

## Global Constraints

- Wewenang hanya dari izin (`has_permission`/`require_permission`, layar `can(perms, …)`); cakupan data dari sifat peran
  (`data_scope`), bukan nama/kategori. Tidak ada `role ==` / `role_in(` baru — ratchet backend memastikannya.
- Nilai aturan = pengaturan berlapis global → PT. Penyimpangan dari "bawaan = perilaku hari ini" hanya yang diputus pemilik
  (M7, O0-1) dan ditulis di komentar katalog.
- **Tidak menyentuh:** `scripts/audit_sales_roles_ux.py`, `services/work_desk_service.py`, `services/role_desk_service.py`
  (`QUEUE_PERMISSIONS`; G2-C2), komisi/`hr_payroll_service`/`incentive_*` (G2-B), instruksi bayar/`payment_report_*`
  (G2-A), `middleware/`, berkas RFID (H7: `features/rfid/*`, `StockOpnameTab.jsx` — W6 ditahan), `deploy/`.
- Data nyata (H3): tidak ada tulisan ke isian tersimpan; skrip `scripts/blueprint/lapor_kontrol_longgar.py` hanya membaca
  (mode lapor) — `--terapkan` disediakan, tidak dijalankan.
- ~~Migrasi izin sekali jalan pola PR-T4 untuk W2~~ — **menyimpang (pelaksanaan):** tidak dibuat. Izin baru hanya
  lewat jalur bawaan (`sync_permission_modules` + "Ikuti peran dasar"); peran kustom tanpa acuan / bermodul diubah yang
  hari ini melihat kode ambil akan melihatnya tersembunyi sampai Admin menambahkan izin `logistics.view_pickup_code`
  (arah aman: kode tidak tampil). Alasan: migrasi matriks izin tersimpan = menyentuh data nyata (H3); dicatat di laporan.
- Uji hemat: berkas uji terkait + tetangga dekat; tidak menjalankan suite penuh, gate, server, atau sapuan.

## Review Focus

1. **Siapa "pemegang izin"** (O0-1): pengguna aktif yang perannya memegang salah satu pasangan `izin` aksi itu dan PT
   dokumen ada di `allowed_entities_for`-nya, selain pelaku. Admin lintas PT ikut terhitung → di PT yang punya Admin,
   aturan satu-pemegang hanya berlaku bila Admin tidak memegang izin itu. Jalan untuk "Finance satu-satunya" = beri peran
   Finance izin putus sendiri (M7 b). Asumsi ini ditulis di laporan.
2. **Daftar selalu-dua-orang** memblokir kedua jalan (izin dan satu-pemegang). Isi bawaan sesudah M7: `susut_makloon`,
   `klaim_desain`, `registrasi_stok_awal`, `pindah_saldo_kas`, `selisih_kas`, `pindah_uang_muka_pemasok`.
3. **Selisih opname**: nominal = |selisih yang dipotret|; ≤ toleransi → penghitung boleh menyetujui/menolak/membatalkan
   sendiri; di atasnya tetap orang kedua (juga Admin, karena `selisih_kas` tetap di daftar selalu-dua-orang).
4. **Isian VPS**: daftar `kontrol.admin_tetap_dua_orang` yang tersimpan di VPS tetap memuat `kas_keluar_manual` dan
   `pengecualian_retur` sampai pemilik menjalankan `--terapkan` (H3).
5. **Fase 0**: tidak ada akses yang hilang untuk peran bawaan; perubahan untuk peran kustom ditulis di Peta dampak.

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| 49 titik `tolak_bila_pelaku_sama` / `periksa` (PO, tagihan, kas, opname, retur, gaji, …) | ikut berubah (lewat satu pintu) | tidak ada sunting per titik; uji pintu + 4 titik nyata (PO, kas keluar manual, pengecualian retur, opname) + uji lintas pemanggil G1-A tetap hijau |
| Jejak `approval_matrix_log` (riwayat persetujuan, Pusat Persetujuan) | ikut berubah | `outcome` baru "diputuskan sendiri — izin putus sendiri" / "— satu-satunya pemegang izin"; `action` = tindakan sebenarnya (G1-A); `reasons[0].code` |
| Antrean/tombol yang membaca `kontrol.ditolak` (kas keluar, opname, pindah dana, pindah saldo) | cukup diverifikasi | bentuk `kontrol` tetap; kunci tambahan `alasan_sendiri` |
| Tab Pengaturan › Kontrol dua orang (`GET /api/kontrol/aturan`, `DualControlView`) | ikut berubah | label + kunci baru `kontrol.satu_pemegang_boleh_sendiri`; uji jest |
| Pusat Pengaturan (registry, `verify_config_text`, `test_KFT6_kontrol` putaran kunci) | ikut berubah | +2 kunci (`satu_pemegang`, `selisih_kas.batas_nominal`); hitungan uji diperbarui dengan alasan |
| Editor peran (katalog modul, label, aksi sensitif, E1–E3 kenaikan hak) | ikut berubah | modul baru "Memutuskan dokumen sendiri"; uji peran kustom tanpa acuan |
| Sinkron izin bawaan (`sync_permission_modules`, `defaults_applied`, KFIN01 Finance=Manajer) | cukup diverifikasi | izin baru hanya Admin (bukan Manajer) → Finance tidak ikut; uji |
| Sapuan izin (`sapuan_izin.py`) | tidak terdampak | tanpa rute baru (perluasan `can-decide/me` berparameter opsional) |
| Opname kas (`cash_count_service` setujui/tolak/batal/periksa) | ikut berubah | `nominal=abs(selisih)` di keempat titik; uji ≤/> toleransi, PT lain |
| Kas keluar manual (pengajuan PKK) | ikut berubah (bawaan) | Admin pengaju boleh menyetujui sendiri (tercatat) |
| Pengecualian retur | ikut berubah (bawaan) | Admin pengaju boleh memutus sendiri (tercatat) |
| Pindah saldo kas / uang muka pemasok | cukup diverifikasi | tetap dua orang, juga Admin; uji |
| Rancangan VB (tagihan biaya) & kartu pihak E7 | ikut berubah (dokumen) | catatan revisi M7 di spesifikasi: aksi baru tidak masuk daftar selalu-dua-orang |
| D3 Lapor Bayar (G4-B) | tidak dibangun | mekanisme tersedia; catatan di laporan |
| Performa Saya `GET /home/sales?sales_id=` (S4) | ikut berubah | aturan `boleh_lihat_komisi_sales` (izin `order.view_sales_kpi` / tim); Admin Sales kini boleh memilih sales (memegang izin itu) |
| Permintaan internal (S5) | ikut berubah | `internal_request.convert` menggantikan nama peran (Finance tetap lolos: memegang izin) |
| Koreksi grade (F4) + `RollGradePanel` | ikut berubah | izin baru `inventory.override_grade` (Admin, Manajer, Finance); pintu endpoint + layar |
| Kode ambil sendiri (W2) — 5 endpoint logistik | ikut berubah | izin baru `logistics.view_pickup_code`; migrasi sekali jalan untuk peran kustom |
| PIC kampanye (H6), pencari sales asisten (H6) | ikut berubah | dari pemegang izin (`marketing.update`, `order.create`) |
| Pratinjau ringkasan harian (R3), WebSocket pelacakan (R3) | ikut berubah | peran dari registry; bawaan langganan = `hr.view` |
| Lonceng notifikasi + HP (P7), PO kompak/detail/persetujuan (P7), amandemen (F7), kampanye (F7), kunjungan (H5), pelanggan/portal/HP sales (S6) | ikut berubah | `can(...)`, jawaban server `can-decide/me`, sifat `data_scope`/`kategori_kerja`; uji jest |
| Berkas RFID (W6: 4 baris) | ditahan H7 | tidak disentuh; tetap di garis dasar |

## Pengaturan & izin baru

| Kunci / izin | Bawaan | Catatan |
|---|---|---|
| izin `putus_sendiri.<aksi>` (46 aksi) | Admin: semua | modul baru "Memutuskan Dokumen Sendiri" (Organisasi), sensitif |
| `kontrol.satu_pemegang_boleh_sendiri` (bool, global/PT) | ya | O0-1 |
| `kontrol.selisih_kas.batas_nominal` (money, global/PT) | 5.000 | M7(c); `kontrol.selisih_kas.min_orang` bawaan → "1" |
| `kontrol.admin_tetap_dua_orang` (kunci lama) | tanpa `kas_keluar_manual`, `pengecualian_retur` | label baru "Aksi yang selalu dua orang" |
| `kontrol.admin_boleh_sendiri` (kunci lama) | ya | label baru: berlakunya izin putus sendiri |
| izin `inventory.override_grade` | Admin, Manajer, Finance | F4 |
| izin `logistics.view_pickup_code` | semua pemegang `logistics.view` kecuali Gudang & Sopir | W2 |

---

### Task 1: Katalog izin "putus sendiri" per aksi + izin memutus per aksi

**Files:**
- Modify: `backend/permissions_config.py` (blok G2-C1 di atas blok K-FIN-01: `PUTUS_SENDIRI_AKSI`, bawaan Admin)
- Modify: `backend/access_modules.py` (modul `putus_sendiri`, `RESOURCE_LABEL`, `ACTION_LABEL["putus_sendiri.<aksi>"]`,
  `_SENSITIVE_GROUPS`)
- Modify: `backend/config_catalog_kontrol.py` (`_IZIN` aksi → pasangan izin memutus; field `izin` di `KONTROL_AKSI`)
- Create (Tugas 2): `backend/kontrol_aksi.py` — daftar aksi kontrol jadi data murni (dibaca izin & label tanpa memuat
  registry; impor dari `access_modules` ke katalog kontrol menggeser urutan pendaftaran kunci)
- Modify: `scripts/guardrails/verify_permission_checked.py` (`DINAMIS[("putus_sendiri","*")]`)
- Test: `backend/tests_mem/test_G2C1_T1_izin_putus_sendiri.py`

**Interfaces:**
```python
# permissions_config
PUTUS_SENDIRI_AKSI: tuple[str, ...]            # = id KONTROL_AKSI (uji penjaga drift)
# config_catalog_kontrol
AKSI_BY_ID[aksi]["izin"]: tuple[tuple[str, str], ...]   # pasangan izin yang berwenang memutus aksi itu
def izin_putus(aksi: str) -> tuple[tuple[str, str], ...]
```

- [ ] Tulis uji: daftar aksi izin = `KONTROL_AKSI`; Admin memegang semua, peran bawaan lain tidak satu pun (Finance tidak
      ikut lewat K-FIN-01); setiap aksi punya ≥ 1 pasangan `izin` yang dipegang peran bawaan mana pun; modul katalog
      bertingkat Mati/Nyala, berlabel per aksi, sensitif; `POST /api/access/roles` peran tanpa acuan
      `{"putus_sendiri": ["setujui_po"]}` → 200 dan `GET /api/auth/me` memuatnya; peran yang meminta aksi tak dikenal
      dibuang `clean_permissions`.
- [ ] Jalankan → MERAH (sumber daya/kolom belum ada).
- [ ] Implementasi; `python scripts/guardrails/verify_permission_checked.py` hijau (DINAMIS menunjuk `dual_control.py`
      penanda `has_permission(aktor, "putus_sendiri", aksi)` — penanda dipasang di Tugas 2, jadi entri DINAMIS dan
      pemeriksanya masuk commit Tugas 2 bila penjaga menuntut penanda; Tugas 1 menambah izinnya bersama uji katalog).
- [ ] HIJAU; commit `[G2-c1-putus-sendiri] T1 izin putus sendiri per aksi + izin memutus per aksi`.

### Task 2: Satu pintu — izin putus sendiri menggantikan nama Admin + aturan jumlah pemegang izin (O0-1)

**Files:**
- Modify: `backend/services/dual_control.py` (`periksa`, `tolak_bila_pelaku_sama`, `pemegang_lain`, `aturan`)
- Modify: `backend/config_catalog_kontrol.py` (kunci `kontrol.satu_pemegang_boleh_sendiri`; label/help kunci Admin lama)
- Modify: `backend/routers/approval_policies.py` (`can-decide/me` + `kontrol`, `pengaju_id`, `nominal` opsional)
- Modify: `scripts/guardrails/verify_permission_checked.py` (DINAMIS)
- Modify (uji lama, kalimat jejak/hitungan kunci): `backend/tests_mem/test_KFT6_kontrol.py`, `test_KFT6_pengalihan.py`
- Test: `backend/tests_mem/test_G2C1_T2_putus_sendiri.py`

**Interfaces:**
```python
async def pemegang_lain(aksi: str, entity_id: str, aktor: dict) -> int
async def periksa(...) -> {"dua_orang","sendiri","admin_sendiri","alasan_sendiri","ditolak","pesan"}
# alasan_sendiri ∈ {"", "izin_putus_sendiri", "satu_pemegang"}; admin_sendiri = (alasan_sendiri != "") (nama lama)
OUTCOME_IZIN = "diputuskan sendiri — izin putus sendiri"
OUTCOME_SATU = "diputuskan sendiri — satu-satunya pemegang izin"
GET /api/approval-policies/can-decide/me?...&kontrol=<aksi>&pengaju_id=&nominal=  → {..., "kontrol": periksa(...)}
```

- [ ] Uji (fixture peran §6): U1 peran **Tanpa Acuan** `purchase_order.approve` + `putus_sendiri.setujui_po`, membuat PO
      lalu menyetujuinya → 200, jejak `outcome` izin, `action="approve"`; U2 tanpa izin putus sendiri (ada pemegang lain) →
      403 pesan baku; U3 tolak sendiri tercatat `action="reject"`; U4 satu-satunya pemegang (pemegang lain dinonaktifkan
      sebagai fixture) → 200, jejak `outcome` satu-pemegang; U5 sakelar `satu_pemegang` mati di PT itu → 403, PT lain tetap
      lolos; U6 aksi di daftar selalu-dua-orang → 403 untuk kedua jalan; U7 `admin_boleh_sendiri` mati → Admin 403;
      U8 `kecualikan_admin=False` → kedua jalan mati; U9 Admin (izin bawaan) tetap lolos seperti hari ini; U10
      `can-decide/me?kontrol=setujui_po&pengaju_id=<saya>` → `kontrol.ditolak` jujur; U11 putaran `t1` kunci baru.
- [ ] MERAH di kode lama (`_is_admin`).
- [ ] Implementasi; uji lama KF-T6 diperbarui (kalimat jejak, jumlah kunci) dengan komentar alasan; uji lintas pemanggil
      G1-A (`test_G1A_T6_butir_rendah.py`) hijau.
- [ ] HIJAU; commit `[G2-c1-putus-sendiri] T2 satu pintu putus sendiri: izin per aksi + satu-satunya pemegang izin`.

### Task 3: Paket "longgar" M7(a) + toleransi selisih opname M7(c) + skrip mode lapor

**Files:**
- Modify: `backend/config_catalog_kontrol.py` (`ADMIN_TETAP_DUA_ORANG_AWAL`, `selisih_kas` bernominal + `_BATAS_KHUSUS`)
- Modify: `backend/services/cash_count_service.py` (`nominal=abs(selisih)` di periksa/setujui/tolak/batal)
- Create: `scripts/blueprint/lapor_kontrol_longgar.py` (mode lapor; `--terapkan` tidak dijalankan)
- Modify (dokumen): `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md`, `…-kartu-pihak-design.md` (catatan M7)
- Modify (uji lama yang mengunci bawaan B8): `test_KFT6_kontrol.py`, `test_KFT6_pengalihan.py`, `test_KB2_2_pengajuan.py`,
  `test_KB3_1_fondasi.py`, `test_KB3_3_opname.py` (hanya baris bawaan; alasan di komentar)
- Test: `backend/tests_mem/test_G2C1_T3_longgar.py`

- [ ] Uji: U1 Admin mengajukan kas keluar manual > batas lalu menyetujui sendiri → 200 + jejak; U2 Admin pengecualian retur
      sendiri → 200; U3 pindah saldo kas & uang muka pemasok: Admin penyiap → 403; U4 opname selisih Rp3.000 → penghitung
      menyetujui sendiri 200; U5 selisih Rp7.000 → 403 (juga Admin); U6 toleransi PT A Rp10.000 → selisih Rp7.000 PT A
      lolos, PT B tetap 403; U7 skrip lapor di DB tiruan berisi daftar lama: melaporkan perubahan, tidak menulis.
- [ ] MERAH; implementasi; HIJAU; commit `[G2-c1-putus-sendiri] T3 paket longgar M7: kas keluar, pengecualian retur, toleransi opname`.

### Task 4: Layar Kontrol dua orang — "Memutuskan dokumen sendiri"

**Files:**
- Modify: `frontend/src/features/settings/kontrol/DualControlView.jsx`
- Modify: `frontend/src/features/__tests__/kft6DualControl.test.js`, `polaUiPengaturan.test.js`

- [ ] Uji jest: bagian berjudul "Memutuskan dokumen sendiri" (bukan "Pengecualian Admin"); tiga baris (izin putus sendiri
      berlaku, satu-satunya pemegang izin, aksi yang selalu dua orang); `itemsPerubahan` mengirim
      `kontrol.satu_pemegang_boleh_sendiri`; tanpa kata "Admin" sebagai syarat.
- [ ] MERAH; implementasi; HIJAU; `verify_ui_standard`/`verify_custom_modals` tanpa baris baru untuk berkas ini; commit
      `[G2-c1-putus-sendiri] T4 layar Kontrol dua orang: memutuskan dokumen sendiri`.

### Task 5: Fase 0 backend — tuple nama peran → izin (S4, S5, F4, W2, H6, R3)

**Files:**
- Modify: `backend/routers/home.py` (S4), `backend/routers/internal_requests.py` (S5), `backend/services/grade_service.py`
  + `backend/routers/qc_inspection.py` (F4), `backend/services/logistics_service.py` + `backend/routers/logistics.py` (W2),
  `backend/routers/marketing.py` + `backend/services/ai_tools.py` (H6), `backend/routers/scheduler.py` + `backend/server.py` (R3)
- Modify: `backend/permissions_config.py`, `backend/access_modules.py` (dua izin baru, label) — tanpa migrasi (lihat
  Global Constraints)
- Modify: `frontend/src/features/wms/RollGradePanel.jsx` (izin baru F4)
- Test: `backend/tests_mem/test_G2C1_T5_fase0_backend.py`

- [ ] Uji per butir dengan peran **Tanpa Acuan** berizin → boleh, tanpa izin → ditolak/disembunyikan; peran bawaan tetap
      sama (Sales tidak memilih sales lain; Gudang/Sopir tidak melihat kode ambil; Manajer & Finance boleh koreksi grade;
      Admin Gudang tidak); R3: pratinjau ringkasan untuk peran kustom 200, peran tak dikenal 400.
- [ ] MERAH; implementasi; HIJAU; commit `[G2-c1-putus-sendiri] T5 Fase 0 backend: tuple peran → izin`.

### Task 6: Ratchet backend gerbang nama peran

**Files:**
- Create: `scripts/guardrails/verify_role_gate_api.py`, `scripts/guardrails/baselines/role_gate_api.json`
- Modify: `scripts/gate.sh` (dua baris: self-test + penjaga)

- [ ] Self-test: sisipan `role_in(`, `reg.role_in(`, `category_of(`, `== "admin"`, `!= 'admin'` tertangkap; komentar,
      definisi di `role_registry.py`, berkas uji, seed, dan baris `# tata-letak:` tidak dihitung; naik/berkas baru = merah.
- [ ] `--init` sesudah Tugas 5 (garis dasar = hitungan sekarang); penjaga hijau.
- [ ] Commit `[G2-c1-putus-sendiri] T6 ratchet backend gerbang nama peran`.

### Task 7: Fase 0 layar — gerbang nama peran → izin/jawaban server (P7, F7, H5, S6)

**Files:**
- Modify: `frontend/src/components/NotificationCenter.jsx`, `features/sales/mobile/MobileNotifSheet.jsx`, `App.js` (P7)
- Modify: `frontend/src/features/admin/po/POCompactPanel.jsx`, `PODetailPanel.jsx`, `features/purchasing/PurchaseApprovalView.jsx`,
  `frontend/src/hooks/useCanDecide.js` (P7)
- Modify: `features/finance/amendments/AmendmentDetailPanel.jsx`, `features/marketing/Campaigns.jsx` (F7)
- Modify: `features/hr/VisitsView.jsx` (H5); Delete: `features/hr/AiIllustrationPanel.jsx` (yatim; bukti `grep`)
- Modify: `features/crm/CustomerList.jsx`, `features/sales/SalesPortal.jsx`, `features/sales/mobile/MobileSalesHome.jsx`,
  `frontend/src/config/roles.js` (`dataScopeOf`) (S6)
- Modify: `scripts/guardrails/baselines/role_gate_ui.json` (`--update`)
- Test: `frontend/src/features/__tests__/g2c1Fase0Layar.test.js` + uji lama terkait

- [ ] Uji jest: `canActOn(perms, jenis)`; PO tombol Setujui dari `can-decide/me` (bukan peringkat); pembuat PO dengan
      `kontrol.ditolak=false` (izin putus sendiri) tidak terblokir, dengan `ditolak=true` terblokir; amandemen dari
      `can-decide/me`; kampanye dari `vendor_bill.approve`; `dataScopeOf` dari `/api/roles`.
- [ ] MERAH; implementasi; `verify_role_gate_ui.py` turun 18 → 4 (sisa RFID H7), `--update`; HIJAU.
- [ ] Commit `[G2-c1-putus-sendiri] T7 Fase 0 layar: gerbang nama peran → izin`.

### Task 8: Dokumen & laporan

- [ ] `CODEBASE_MAP.md` (penjaga baru), glosarium `KN_32` bila ada istilah baru ("putus sendiri"), laporan scratchpad.
- [ ] Commit `[G2-c1-putus-sendiri] T8 dokumen`.
