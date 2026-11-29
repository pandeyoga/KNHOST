# G2-A "Instruksi bayar ↔ pesanan berubah" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Instruksi bayar yang sudah dikirim ke pelanggan tidak pernah lagi menyebut angka yang salah. Kode bayar ikut
nilai pesanan dan jadwal tagihan yang berubah, dan statusnya lunas/batal ditulis. Harga dan jumlah pesanan tidak bisa
diubah selama instruksi bayar berlaku atau laporan bayar menunggu (keputusan pemilik M4 "tidak bisa"). Uang tidak
diterima biasa dan barang tidak dilepas otomatis selama pesanan sedang diajukan batal/tutup sisa.

**Architecture:** Semua perubahan memakai jalur yang sudah ada:
- satu pembaca keadaan kode bayar (`payment_code_service.keadaan_kode`), dipakai instruksi bayar (layar, cetak, WA) dan
  pembetul (`segarkan`);
- satu pembaca jatuh tempo (`billing_schedule_service.lines_for_orders`) untuk sisa baris tagihan;
- satu hitungan gerbang bayar (`pay_hold_service.persen_kode` → `dispatch_payment_gate.evaluate`) untuk persen kode
  tingkat pesanan;
- satu pagar uang ke pesanan (`ar_receipt_service.pagar_lapor_bayar`) dan satu pintu tahan permintaan batal
  (`so_cancel_service`);
- satu pintu lepas ke gudang (`so_lifecycle_service.confirm_core`, `so_release_service.try_release`).

Tidak ada koleksi baru, endpoint baru, menu baru, atau jurnal baru. Satu pengaturan baru.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` — CC-02 (§6), DP-05 dan DP-06 (§4);
- `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(b) baris 18–19, §(d) langkah 2a.

**Keputusan pemilik yang dipakai** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- **M4 (mengikat):** "tidak bisa". Pesanan tidak boleh diubah sesudah instruksi bayar dikirim atau saat laporan bayar
  menunggu. Uang tidak diterima biasa untuk pesanan yang sedang diajukan batal.
- **B1 (lapor bayar):** instruksi bayar berkode sejak pesanan disetujui. Jadi "dikirim" = kode bayar sudah ada dan
  instruksinya tampil di dokumen.
- **Prinsip 2:** aturan bisnis = pengaturan. Aturan M4(a) menjadi pengaturan dengan bawaan = keputusan M4.

## Cek ulang di HEAD `a75ae29`

Semua temuan masih berlaku.

| Butir | Bukti di HEAD |
|---|---|
| 10-CC-02 | `payment_code_service.ensure_for_order` hanya membetulkan nominal bila dipanggil dengan `percent` (dari `pay_hold_service.start` dan `confirm_core`). `ensure_for_line` mengembalikan kode yang sudah ada apa adanya. `amendment_service._apply` hanya memanggil gerbang kredit; jadwal tagihan tidak disinkronkan. `instruction_for` menampilkan `c.amount` (nominal lahir), bukan sisa. Status `lunas`/`batal` tidak pernah ditulis (diakui di hasil F1 §6). |
| 10-DP-05 | `amendment_service.is_issued` hanya menilai faktur pajak, pembayaran, status kirim, dan jurnal. `preview`/`propose`/`decide` dan `so_override_service.apply` tidak melihat instruksi bayar atau laporan bayar menunggu. |
| 10-DP-06 | `bank_auto_receipt_service.nilai_baris` hanya menolak `DEAD_STATUSES`. `payment_report_service.terima` hanya menolak pesanan mati. `ar_receipt_service.pagar_lapor_bayar` tidak melihat `cancel_request`. `so_release_service.try_release`/`confirm_core` tidak melihat `cancel_request`, sehingga lepas otomatis membuat tugas gudang yang langsung tertahan. |

## Global Constraints

- Wewenang hanya dari izin. Tidak ada `role ==` baru.
- Nilai aturan bisnis = pengaturan berlapis global → PT. `sales.ubah_pesanan_sesudah_instruksi_bayar` bawaannya `tolak`
  (keputusan M4), bukan perilaku hari ini; penyimpangan ditulis di komentar katalog.
- Tidak ada jurnal baru, tidak ada akun baru. Kode bayar bukan dokumen berjurnal.
- Tidak menyentuh mesin komisi (G2-B), `sales_ownership` (G2-B), `dual_control` (G2-C1), `desk_*`/`work_desk_service`
  (G2-C), `deploy/`, `middleware/`.
- Berkas bersama yang disentuh sedikit (satu blok per berkas): `ar_allocation_service._segarkan`,
  `inventory_service` (kedaluwarsa), `payment_plan_service` (ubah jadwal manual), `so_line_cancel_service`,
  `frontend/src/features/sales_admin/workDeskApi.js` (label kartu + pesan lepas).
- Uji hemat: hanya berkas uji terkait + tetangga dekat; tidak menjalankan suite penuh, gate, atau server.

## Tafsiran yang dipakai (ditulis di laporan, bukan keputusan baru)

1. **"Instruksi bayar dikirim"** = `instruction_for(order)` menghasilkan sedikitnya satu butir: kode bayar aktif yang
   tagihannya belum terpenuhi, cara bayar ber-rekening bank, dan rekening tujuan tampil di dokumen (aturan yang sama
   dengan cetak, salin, dan WA). Sesudah kode lunas, instruksi itu tidak berlaku lagi, jadi koreksi lewat nota kembali
   boleh. Pesanan tanpa instruksi transfer (tunai, rekening tidak tampil) tidak terkunci.
2. **"Diubah"** = harga, diskon, jumlah, tambah/hapus baris, dan termin (mengubah nominal instruksi). Alamat, tanggal,
   catatan, cara bayar dan rekening tidak dikunci M4.
3. **Tutup sisa dan batal** bukan "mengubah harga/jumlah"; keduanya tetap boleh, dan kode bayar dibetulkan sesudahnya.
4. **Laporan bayar menunggu selalu mengunci** (juga pada nilai `boleh`): Finance memutus dulu.
5. **"Sedang diajukan batal"** = `cancel_request.status == "pending"`, untuk aksi batal **dan** tutup sisa (satu pintu
   tahan BTP-3, satu teks).
6. **Lapor bayar tetap boleh dibuat** selama permintaan batal menunggu (pelanggan memang sudah membayar; laporan menunggu
   adalah "kartu Finance"); yang ditolak adalah Terima.

## Review Focus

1. **Satu pembaca keadaan kode.** Instruksi bayar (layar, cetak, WA) dan pembetul memakai `keadaan_kode` yang sama.
   Jumlah di instruksi = sisa yang belum dibayar (sama dengan harapan F1), bukan nominal saat kode lahir.
2. **Pembetul tidak pernah menggagalkan dokumen pemicunya** (`segarkan_aman`), tulisannya bersyarat nilai lama (CAS),
   dan idempoten (panggilan ulang tanpa tulisan & tanpa notifikasi).
3. **M4(a) di semua pintu ubah nilai:** pratinjau/usul amandemen, putus amandemen, usul harga dari override, override
   jumlah/baris/termin.
4. **M4(b) di semua pintu uang:** pagar uang tunggal (semua pelaku, termasuk Finance dan tunai baru), Terima laporan,
   F1. Eksekusi batal/tutup sisa sendiri (pindah uang muka ke titipan) tidak lewat pagar dan tetap jalan.
5. **Lepas ditunda, bukan hilang:** ditolak/ditarik → lepas otomatis berjalan lagi bila Admin Sales sudah "Periksa &
   lepas".

## Peta dampak

| Fitur yang membaca/menulis data yang sama | Butir | Status | Perubahan / uji |
|---|---|---|---|
| Instruksi bayar di detail pesanan (`OrderPaymentInstructionCard`), salin, cetak Konfirmasi Pesanan/Faktur (`pdf_resolvers` → `blocks_for_document`), WA (dokumen yang sama) | CC-02 | ikut berubah | `instruction_for` memakai `keadaan_kode`: jumlah = sisa; kode lunas/batal tidak tampil. T1-U5 |
| Kode bayar saat tahan bayar dimulai / konfirmasi (`pay_hold_service.start`, `confirm_core` → `ensure_for_order`) | CC-02 | cukup diverifikasi | rumus nominal sama; `test_LB2`, `test_PMT2` tetap hijau |
| Kode per baris jadwal (`billing_schedule_service.sync_order` → `ensure_for_line`), termasuk kode per SJ (G1-E) | CC-02 | ikut berubah | `sync_order` memanggil pembetul di semua jalan keluar. T2-U1/U5 |
| Amandemen (`amendment_service._apply`) | CC-02, DP-05 | ikut berubah | jadwal disinkronkan + pembetul + tahan bayar disegarkan. T2-U6; kunci M4 T3 |
| Override SO (`so_override_service.apply`, `override-context`, `SalesOrderOverrideDialog`) | CC-02, DP-05 | ikut berubah | kunci jumlah/harga/termin; pembetul sesudahnya; layar menampilkan alasan terkunci. T3-U4/U8, jest |
| Tutup sisa (`so_close_remaining_service._sesudah` → `on_order_changed`) | CC-02 | ikut berubah (lewat `sync_order`) | T2-U5 |
| Batal pesanan (`so_transition` → `on_order_changed`), kedaluwarsa (`inventory_service`) | CC-02 | ikut berubah | kode aktif → `batal`. T2-U3/U4 |
| Batal item Pesanan Khusus (`so_line_cancel_service`) | CC-02 | ikut berubah | `on_order_changed` sesudah baris keluar. T2-U7 |
| Ubah jadwal manual (`payment_plan_service.create_plan/update_plan/void_plan/reschedule_line`) | CC-02 | ikut berubah | kode baris jadwal yang di-void → `batal`. T2-U8 |
| Uang masuk/keluar pesanan (`ar_allocation_service._segarkan`, `remove_unborn`): kwitansi, batal kwitansi, nota kredit, titipan, keputusan selisih, kasus | CC-02 | ikut berubah | status lunas/aktif ditulis. T2-U1/U2 |
| Pengingat tagihan Meja Kredit (`credit_desk_service.reminder_text`: kode `aktif` per baris) | CC-02 | cukup diverifikasi | baris terbuka selalu berkode aktif. `test_CRT5_meja_kredit` hijau |
| Kwitansi `pay_codes` (`periksa_uang_masuk`: `$ne batal`), skrip latih | CC-02 | tidak terdampak | — |
| F1 kwitansi otomatis dari mutasi (`nilai_baris`, `find_in_text` tanpa saring status) | CC-02, DP-06 | ikut berubah | kartu baru `diajukan_batal`; kode lunas/batal tetap dikenali (kartu `sudah_lunas`/`pesanan_mati` seperti dulu). T4-U4; `test_F1_*` hijau |
| Lapor Bayar LB-T1…T9: buat laporan, Terima, Tolak, penyapu batas | DP-05, DP-06 | ikut berubah | laporan menunggu mengunci ubah nilai (T3-U1); Terima ditolak selama diajukan batal (T4-U3); buat laporan & Tolak tetap boleh |
| Kwitansi manual Finance / sales (`create_receipt` → `_pagar_lapor_bayar` → `pagar_lapor_bayar`), penebusan saldo kredit, titipan dana bank, kasus keuangan, keputusan selisih "alokasikan" | DP-06 | ikut berubah | alokasi ke pesanan diajukan batal → 409 untuk semua pelaku. T4-U1/U2/U5/U6 |
| Eksekusi batal / tutup sisa (uang muka → titipan) | DP-06 | cukup diverifikasi | tidak lewat pagar. `test_BTP2`, `test_BTP4` hijau |
| Lepas ke gudang (`try_release`, `auto_release`, `confirm_core`, `/confirm`, `review-release`), pesan Meja Admin Sales (`releaseMessage`) | DP-06 | ikut berubah | ditunda selama menunggu, `release_state.waiting = "batal"`; lanjut sesudah tolak/tarik. T5 |
| Pintu tahan gudang BTP-3 (kirim, ambil, maju tahap, eskalasi) | DP-06 | cukup diverifikasi | `test_BTP3` hijau |
| Meja Keuangan: antrean lapor bayar & kartu mutasi berkode | DP-06 | ikut berubah | label kartu `diajukan_batal` (workDeskApi). Antrean tidak diubah (wilayah G2-C) |
| Portal pelanggan | — | tidak terdampak | tidak ada di HEAD (grep `portal` di `routers/`/`services/`: tidak ada instruksi bayar) |
| Komisi | — | tidak terdampak | kode bayar tidak dibaca mesin komisi; jalur G2-B |
| Data acuan (`seed_realistic.seed_amendments`) | DP-05 | cukup diverifikasi | usul amandemen dibungkus `try` + peringatan; amandemen pada pesanan berinstruksi berlaku bisa dilewati (dicatat di laporan) |

## Pengaturan baru

| Kunci | Tipe | Bawaan | Alasan bawaan |
|---|---|---|---|
| `sales.ubah_pesanan_sesudah_instruksi_bayar` | enum `tolak` · `boleh`, global → PT | `tolak` | Keputusan M4 ("tidak bisa"). `boleh` = usul awal M4(a): diubah, kode bayar ikut nilai baru, sales diberi tahu untuk mengirim ulang instruksi |

Tidak ada izin baru.

---

### Task 1: 10-CC-02 bagian 1 — satu pembaca keadaan kode + pembetul tunggal

**Files:**
- Modify: `backend/services/payment_code_service.py`, `ENTITY_REGISTRY.md`
- Test: `backend/tests_mem/test_G2A_T1_pembetul_kode.py`

**Interfaces:**
- `keadaan_kode(order, codes=None) -> List[dict]` (tanpa tulisan): per kode `{id, code, status, amount, sisa, alasan}`
  hasil hitung.
  - Pesanan `TUTUP` → kode aktif `batal`.
  - Kode baris: jadwal void / baris hilang / nilai 0 → `batal`; selain itu nominal = nilai baris, sisa = sisa baris
    `lines_for_orders`.
  - Kode tingkat pesanan tanpa baris: persen = gerbang (`persen_kode`) atau termin; persen 0 → `batal`. Nominal =
    nilai tagihan × persen (hanya kode yang belum lunas). Sisa = nominal − terbayar.
  - Status `lunas` bila sisa ≤ Rp 0,01, selain itu `aktif`. Kode `lunas` yang terbayarnya turun kembali `aktif`.
- `segarkan(order_id, *, actor=None, alasan="") -> dict` — tulis per kode bersyarat nilai lama; `riwayat[]` per
  perubahan; notifikasi sales pemilik bila nominal kode yang tetap aktif berubah ("instruksi bayar berubah").
- `segarkan_aman(...)` — sama, galat dicatat, tidak dilempar.
- `instruction_for` memakai `keadaan_kode`: butir hanya kode aktif bersisa; `amount` butir = sisa.

- [ ] U1 (merah): kode pesanan CBD Rp1.000.000; nilai pesanan turun ke Rp800.000 → `segarkan` → nominal Rp800.000,
  `riwayat` satu butir, sales diberi tahu sekali; panggilan kedua tanpa tulisan & tanpa notifikasi.
- [ ] U2 (merah): terbayar Rp800.000 → `lunas`; pembayaran dicabut → `aktif` lagi.
- [ ] U3 (merah): pesanan `cancelled` → kode aktif `batal`; kode `lunas` tetap `lunas`.
- [ ] U4 (merah): kode baris: nilai baris berubah → nominal ikut; baris terbayar → `lunas`; nilai baris 0 → `batal`;
  jadwal void → `batal`.
- [ ] U5 (merah): instruksi bayar sesudah bayar sebagian menyebut sisa (Rp600.000 dari Rp1.000.000), bukan nominal.
- [ ] Hijau. Tetangga: `test_PMT2_instruksi_bayar.py`, `test_LB2_tahan_gudang.py`, `test_CRT2_jadwal_saldo.py`.
- [ ] Commit `[G2-a-instruksi-bayar] T1 …`.

### Task 2: 10-CC-02 bagian 2 — pembetul dipanggil di setiap perubahan

**Files:**
- Modify: `backend/services/billing_schedule_service.py` (`sync_order`), `backend/services/ar_allocation_service.py`,
  `backend/services/amendment_service.py` (`_apply`), `backend/services/so_override_service.py` (`apply`),
  `backend/services/payment_plan_service.py`, `backend/services/so_line_cancel_service.py`,
  `backend/services/inventory_service.py` (kedaluwarsa), `backend/services/pay_hold_service.py`
- Test: `backend/tests_mem/test_G2A_T2_pembetul_dipanggil.py`

**Interfaces:**
- `pay_hold_service.segarkan_sesudah_ubah(order_id, actor)`: pesanan `approved` → `start` (perbarui `required`) lalu
  `clear_if_paid`. Galat dicatat.

- [ ] U1 (merah): kwitansi Finance melunasi CBD → kode `lunas`. U2: kwitansi dibatalkan → `aktif`.
- [ ] U3 (merah): batal langsung (belum bayar) → `batal`. U4: kedaluwarsa → `batal`.
- [ ] U5 (merah): tutup sisa CBD terbayar penuh → nominal = nilai baru, `lunas`.
- [ ] U6 (merah): pengaturan `boleh`: amandemen menurunkan nilai CBD tertahan → nominal kode baru, sales diberi tahu,
  `pay_hold.required` ikut.
- [ ] U7: batal item Pesanan Khusus → nominal kode ikut nilai baru.
- [ ] U8 (merah): rencana cicilan manual menggantikan jadwal mesin → kode baris jadwal lama `batal`.
- [ ] Hijau. Tetangga: `test_BTP2`, `test_BTP4`, `test_PK19_alur`, `test_PK32_nota_kredit`, `test_CRT2_*`,
  `test_LB5_batas`.
- [ ] Commit `[G2-a-instruksi-bayar] T2 …`.

### Task 3: 10-DP-05 / M4(a) — harga & jumlah terkunci selama instruksi bayar berlaku atau laporan menunggu

**Files:**
- Modify: `backend/config_catalog_core.py`, `backend/services/payment_code_service.py`,
  `backend/services/amendment_service.py`, `backend/services/so_override_service.py`, `backend/routers/so_override.py`,
  `frontend/src/features/orders/SalesOrderOverrideDialog.jsx`
- Test: `backend/tests_mem/test_G2A_T3_kunci_ubah.py`, `frontend/src/features/orders/__tests__/g2aOverrideTerkunci.test.jsx`

**Interfaces:**
- `payment_code_service.alasan_kunci_ubah(order) -> str` ("" = boleh). Laporan menunggu → kalimat laporan (selalu);
  pengaturan `tolak` + `instruction_for` berbutir → kalimat instruksi + jalan keluar.
- `amendment_service.preview` dan `decide(approve)` → `AmendmentError(alasan)`.
- `so_override_service.apply` → `OverrideError(alasan)` bila jumlah/baris/harga/termin berubah; header lain tetap boleh.
- `override-context` → `value_locked_reason`.

- [ ] U1 (merah): laporan bayar menunggu → pratinjau amandemen 400 menyebut nomor laporan dan "menerima atau
  menolaknya"; sesudah ditolak Finance → pratinjau 200.
- [ ] U2 (merah): CBD disetujui, instruksi transfer berlaku → pratinjau 400 menyebut kode, nominal, dan jalan keluar.
- [ ] U3 (merah): pengaturan `boleh` untuk PT itu → pratinjau 200; PT lain tetap 400.
- [ ] U4 (merah): override jumlah → 400; override alamat saja → 200.
- [ ] U5 (merah): usulan amandemen sebelum kode lahir, diputus sesudah instruksi berlaku → 400; tolak tetap boleh.
- [ ] U6: tanpa instruksi (cara bayar tunai; kode lunas) → boleh.
- [ ] U7: kunci terdaftar (tipe, bawaan, pilihan); nilai tak sah ditolak.
- [ ] U8: `override-context.value_locked_reason` terisi; jest: dialog menampilkan alasannya.
- [ ] Hijau. Tetangga: `test_PK32`, `test_PK37`, `test_PK38`, `test_PMT1`, `test_PMT2`, `test_agF_amandemen_*`,
  `test_CRT3_*`, `test_TXT1`, `test_TXT2`. Lalu `verify_config_text`, `audit_config_wiring`.
- [ ] Commit `[G2-a-instruksi-bayar] T3 …`.

### Task 4: 10-DP-06 / M4(b) bagian uang — uang tidak diterima biasa selama diajukan batal

**Files:**
- Modify: `backend/services/so_cancel_service.py`, `backend/services/ar_receipt_service.py`,
  `backend/services/payment_report_service.py`, `backend/services/bank_auto_receipt_service.py`,
  `frontend/src/features/sales_admin/workDeskApi.js`
- Test: `backend/tests_mem/test_G2A_T4_uang_diajukan_batal.py`

**Interfaces:**
- `so_cancel_service.pagar_uang(order_ids)` → 409 `PESAN_UANG_DITAHAN` (nomor pesanan + aksi) bila ada yang menunggu.
- Dipanggil di `pagar_lapor_bayar` (sebelum pengecualian izin) dan `_pagar_lapor_bayar` (sebelum pengecualian F1/tunai).
- `payment_report_service.terima` → 409 sebelum klaim.
- F1: kode kartu `diajukan_batal` sesudah pemeriksaan pesanan mati.

- [ ] U1 (merah): kwitansi Finance beralokasi ke pesanan diajukan batal → 409, tanpa kwitansi/kas/jurnal.
- [ ] U2 (merah): kwitansi FIFO yang jatuh ke pesanan itu → 409.
- [ ] U3 (merah): Terima laporan → 409, laporan tetap `menunggu`; permintaan ditolak → Terima 200.
- [ ] U4 (merah): F1 → kartu `diajukan_batal`, tanpa kwitansi; sesudah ditarik → keputusan cocok.
- [ ] U5 (merah): tunai baru sales tetap 409.
- [ ] U6: `pagar_lapor_bayar` dengan pelaku Finance → 409.
- [ ] Hijau. Tetangga: `test_F1_2_penilai`, `test_F1_3_pelaksana`, `test_LB3_lapor`, `test_LB4_putus`, `test_BTP2`,
  `test_BTP4`, `test_PK19_alur`, `test_PK25_kasus_keuangan`, `test_PMT4_titipan_sales`.
- [ ] Commit `[G2-a-instruksi-bayar] T4 …`.

### Task 5: 10-DP-06 / M4(b) bagian barang — lepas ke gudang ditunda selama diajukan batal

**Files:**
- Modify: `backend/services/so_lifecycle_service.py` (`confirm_core`), `backend/services/so_release_service.py`,
  `backend/services/so_cancel_service.py` (tolak/tarik), `frontend/src/features/sales_admin/workDeskApi.js`
  (`releaseMessage`)
- Test: `backend/tests_mem/test_G2A_T5_lepas_ditunda.py`, jest `g2aPesanLepas.test.js`

**Interfaces:**
- `so_cancel_service.DiajukanBatal(HTTPException 409)`; `confirm_core` melemparnya.
- `try_release` → `{released: False, waiting: "batal"}`; `release_state.waiting = "batal"`.
- `so_cancel_service.decide(reject)` dan `withdraw` → `so_release_service.auto_release(...)`.

- [ ] U1 (merah): pesanan disetujui + "Periksa & lepas" diminta + permintaan batal menunggu → lepas otomatis tidak
  membuat tugas gudang; `release_state.waiting == "batal"`.
- [ ] U2 (merah): `/confirm` langsung → 409 berpesan tahan.
- [ ] U3 (merah): permintaan ditolak → pesanan dilepas otomatis (tugas gudang lahir). U4: ditarik → sama.
- [ ] U5: disetujui → batal, tanpa tugas gudang.
- [ ] Jest: `releaseMessage` untuk `waiting: "batal"`.
- [ ] Hijau. Tetangga: `test_BTP2`, `test_BTP3`, `test_LB2_tahan_gudang`, `test_LB4_putus`.
- [ ] Commit `[G2-a-instruksi-bayar] T5 …`.
