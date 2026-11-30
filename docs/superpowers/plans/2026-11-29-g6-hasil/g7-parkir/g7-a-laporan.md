# Laporan jalur G7-A — Komisi KB-1 + KB-2 + N1-b

BASIS `8287c67` · worktree `agent-a39413ca30ed59b89` · cabang `worktree-agent-a39413ca30ed59b89` · tidak di-push/merge.
Rencana rinci: `docs/superpowers/plans/2026-11-29-g7-a-komisi-kb1-kb2.md`.

## Status

Selesai untuk KB-1, KB-2 (kecuali satu butir ditahan, lihat "Ditahan"), dan N1-b. Semua aturan baru berbawaan
**netral** (= perilaku hari ini): basis harga tetap "Diskon baris", lapisan bulanan mati. Banding dua pohon kode di data uji:
pengaturan bawaan → angka lama = baru; bulan beku tidak berubah.

## Commit per tugas (rentang untuk tinjauan per tugas)

| Tugas | Commit | Judul |
|---|---|---|
| Rencana | `a7cfd7e` | docs(rencana): G7-A komisi KB-1 + KB-2 + N1-b — rencana rinci & peta dampak |
| T1 | `8854945` | [G7-A] T1 KB-1 jenjang selisih harga jual−beli sebelum PPN (D-21…D-24, D-02) |
| T2 | `db41ff3` | [G7-A] T2 KB-1 potret baris amandemen & jenjang bertanggal pada waktu pesanan (D-10, D-40) |
| T3 | `f493d3d` | [G7-A] T3 KB-1 rincian jenjang tanpa harga beli + layar Skema & Tarif (D-35) |
| T4 | `bd610cb` | [G7-A] T4 KB-2 kunci lapisan bulanan + angka omzet/revenue per kelompok (D-03, D-04, D-25) |
| T5 | `1e331fe` | [G7-A] T5 KB-2 lapisan bulanan di mesin: tambahan, insentif, penalti per porsi per PT (D-33, D-34) |
| T6 | `ffdd774` | [G7-A] T6 KB-2 bulan final membaca potret lapisan bulanan + butir tutup buku (D-30, D-45) |
| T7 | `2d43121` | [G7-A] T7 N1-b kartu Capaian & Estimasi Saya dari mesin yang sama (D-36) |
| T8 | `06d5970` | [G7-A] T8 banding mesin komisi KB-1/KB-2 di data uji |
| docs | `261cee2` | docs(prd): G7-A komisi KB-1 + KB-2 + N1-b |
| bangkitan | `2ebc208` | [G7-A] berkas bangkitan: configKeyIndex.json (kunci komisi baru) |
| T1 (perbaikan) | `848858a` | [G7-A] T1 perbaikan: pemakai kunci jenjang selisih = pembaca bertanggal aturan_pt (INV G3-B T2) |

Rentang per tugas untuk tinjauan: T1 = `8854945` + `848858a`; tugas lain satu commit masing-masing.

Tinjauan per tugas: `git diff <commit>~1 <commit>`. Tiap uji baru dijalankan dulu di pohon `8287c67` (salinan
`git archive`): MERAH (gagal/galat karena fitur belum ada), lalu HIJAU di pohon ini.

## Tabel butir

| ID | Status | Uji pembukti |
|---|---|---|
| D-21 basis selisih jual−beli, sebelum PPN | selesai | `test_G7A_T1` U1 (batas 1.499/1.500/2.000, pembulatan rupiah), U2 (PPN termasuk = belum termasuk), U3 (kg 2.500/2.501/3.000/3.001) |
| D-22 sumber harga beli | selesai | T1 U9 (potret: HPP > 0 → `hpp`; 0 → rata-rata daftar harga pemasok `daftar_beli`), U5 (tidak ada → tarif biasa, G2); mesin tidak membaca WAC saat hitung untuk jenjang |
| D-23 harga khusus tidak dipotong dua kali | selesai | T1 U6 (harga khusus 17.000/beli 15.500, pengali tetap 0,5 diabaikan → 100/yd) |
| D-24 batas margin, pembulatan | selesai | T1 U4 (selisih 0 → 75, batas margin dilewati; jual rugi → 0), U1 (1.499,4 / 1.499,5) |
| D-25 kelompok satuan | selesai | `test_G7A_T4` U4 (yard→Woven, kg→Knitting, meter hanya omzet total) |
| D-02 porsi split | cukup diverifikasi | T1 U7 (60/40 → 60.000/40.000) |
| D-10 potret baris amandemen | selesai | `test_G7A_T2` U2 (sumber `amandemen`, jenjang waktu pesanan, harga beli), U3 (basis bawaan = isi awal bootstrap) |
| D-40 pita & ambang bertanggal | selesai | T2 U1 (jadwal "mulai 1 Des" tidak mengubah pesanan 30 Nov); `test_G7A_T6` U2 (pengaturan mundur tidak mengubah bulan final); T5 U8 |
| D-35 rincian tanpa harga beli | selesai | `test_G7A_T3` U1 ("Jenjang selisih harga 2 dari 3", jual rugi, kartu sales tanpa angka), U2 (`selisih_rp` hanya `incentive.view_margin`), U3 (harga beli potret dibuang untuk peran tanpa HPP — sudah benar di BASIS lewat kunci HPP) |
| D-03 omzet & tambahan co-sales | selesai | T4 U1 (contoh G11: tambahan 5 jt), U2 (sebelum PPN), U3 (nilai awal); `test_G7A_T5` U2, U3 |
| D-04 insentif & penalti co-sales | selesai | T5 U3 (co-sales porsi kecil hangus, O0-5), T4 U5 (batas 300 jt / 800 jt) |
| D-33 urutan potong, saldo, penalti tidak dibawa | selesai | T5 U4 (potong → 0 tidak dibawa; utang koreksi −300.000 tidak dihangus, tetap dibawa) |
| D-34 per sales per PT | selesai | T5 U5 (1,2 M di dua PT → tanpa tambahan; Semua PT = Σ per PT) |
| D-30 pembekuan bulan | selesai | `test_G7A_T6` U1 (bulan final tetap sesudah pesanan bulan itu batal), U3 (final tanpa potret = netral) |
| D-13/D-14 omzet beku | selesai | T6 U1 |
| D-43 bulan peralihan (M34) | selesai | T5 U8 (revenue Des memuat bayar pesanan Nov; Nov tetap) |
| D-32 slip berkomponen (antarmuka PY-6a) | disiapkan | T5 U2/U3 (`komponen` Σ = total); slip gaji tidak diubah — hanya meneruskan `lapisan_bulan` ke catatan final |
| D-36 API, HP, beranda | selesai | T5 U7 (beranda = mesin), `test_G7A_T7` U1 (kartu total = komisi berjalan) |
| D-37 papan peringkat | tidak berlaku — bukti | T7 U5 (SO 50/50 → porsi; sudah benar sejak KB-0) |
| D-38 Capaian/Lembar/ekspor | cukup diverifikasi | T7 U6 (revenue bruto lapisan = uang masuk Capaian) |
| D-45 butir tutup bulan | selesai | T6 U5a/U5b (peringatan "1 sales belum difinalkan" → ok); `test_PK43` urutan butir |
| N1-b kartu Capaian & Estimasi Saya | selesai | `test_G7A_T7` U1–U4; jest `g7aKomisi` (meter, "kurang Rp X", penalti, tidak tampil saat mati) |
| Banding mesin | selesai | `test_G7A_T8`; skrip pada dua pohon (lihat bawah) |
| M26 dasar komisi per satuan "SO bulan berjalan" | **ditahan** | lihat "Ditahan" |

## Peta dampak yang dikerjakan

Mengikuti tabel rencana. Ringkas: mesin (`commission_rules`, `sales_force_service`) · potret pesanan (+ baris amandemen
`so_override_service._new_item`) · simulasi tarif & `/sales/commission` & Beranda Sales (angka selisih disaring) · kartu
sales `incentive_me` (+ `capaian_estimasi`) · akrual/slip/posting gaji (satu baris penerus `lapisan_bulan` ke catatan final)
· saldo potongan BTP-5 (urutan D-33) · co-sales (porsi KB-0) · daftar tutup buku · nominal (`/api/incentive/me` →
`komisi_gaji`) · Skema & Tarif (jenjang di bagian 3, bagian 6 "Komisi bulanan") · rincian HP/desktop (`rincianKomisi.js`).
Tidak terdampak/dicatat: Tanya KN, ekspor Rapor Sales (definisi uang lama — KB-5).

## Pengaturan & izin baru

Semua `permission=("settings","manage")`, `scopes=("global","entity")`, `bertanggal=True`. Hitungan `test_KFT1`:
`G7A_KUNCI = 6` (U02 dan U04 — lead menyelaraskan dengan jalur lain).

| Kunci | Bawaan |
|---|---|
| `commission.price_basis` (+ pilihan `selisih_beli`; kunci lama, tetap tidak bertanggal) | `diskon_baris` (tidak berubah) |
| `commission.jenjang_selisih` (tabel satuan/mulai/tarif) | yard 0/1.500/2.000 → 75/100/150 · kg 0/2.501/3.001 → 300/400/600 |
| `commission.lapisan_bulanan` | `False` |
| `commission.kelompok_satuan` | yard → Woven · kg → Knitting |
| `commission.tambahan_omzet` | Woven 1,5 M → 25, 2 M → 50 · Knitting 1,5 M → 150, 2 M → 200 |
| `commission.insentif_revenue` | 1,2 M → 1 jt · 1,5 M → 1,75 jt · 2,2 M → 3 jt |
| `commission.penalti_revenue` | < 300 jt hangus · < 800 jt potong 500.000 |

Sub-judul baru `komisi-bulanan` ("Komisi sales: bulanan") di `config_registry.GROUPS` kelompok `penjualan`. Tidak ada izin
baru (angka selisih memakai `incentive.view_margin` yang ada) → `test_PRT9` / `JUMLAH_MIGRASI` tidak berubah.
Nominal: jalur `^/api/incentive/me$` → jenis `komisi_saya` kelompok `komisi_gaji` (rencana; tidak ada yang disamarkan hari
ini). Harga beli potret = kunci HPP `unit_cost`/`hpp_source` (dibuang `strip_cost_fields`).

## Keputusan pelaksanaan (boleh dikoreksi pemilik)

1. Selisih per satuan dibulatkan ke **rupiah terdekat** (setengah ke atas) sebelum memilih jenjang; jenjang = baris dengan
   `mulai` terbesar ≤ selisih; di bawah baris terendah = jual rugi (0). Tabel bertuliskan batas pemilik "2.501", "3.001".
2. Jenjang memberi **tarif tetap** (menggantikan tarif kategori), hanya untuk baris yang punya tarif; satuan tanpa baris
   jenjang dan harga beli tidak ada → tarif biasa (G2). Pengali capaian tetap mengalikan.
3. Harga beli "daftar rata-rata" (G1) = rata-rata harga daftar pemasok aktif & berlaku pada tanggal pesanan, satu entri
   per pemasok (jumlah minimum terkecil), PT pesanan (cadangan semua PT), diubah ke satuan dasar; dianggap sebelum PPN.
4. Omzet = nilai AWAL baris (potret `commission_rule.awal` saat pesanan dibuat) × rasio sebelum PPN × porsi; pesanan mati
   dan baris tambahan amandemen tidak ikut; pesanan lama tanpa potret → dasar komisi asli (tutup sisa) atau baris sekarang.
5. Tambahan = tarif × **seluruh qty kelompok bulan itu dari omzet** (G11), termasuk baris jual rugi (G5 "tetap mendapat
   komisi omzet").
6. Urutan D-33: komisi = mentah + saldo masuk + tambahan; penalti hanya bila komisi > 0; hangus menolkan juga insentif
   ("seluruh komisi bulan itu"); potong dijepit 0, tidak dibawa; utang koreksi tetap dibawa (menjawab praktis M29 c/Q-11:
   saldo potongan tetap dibawa saat bulan hangus — pertanyaan pemilik masih terbuka).
7. Bulan final tanpa potret lapisan (difinalkan sebelum paket ini atau saat lapisan mati) = lapisan netral.

## Menyimpang dari rencana / standar

- Uji MERAH dibuktikan dengan menjalankan berkas uji baru di salinan pohon `8287c67` (bukan menulis uji sebelum kode di
  pohon yang sama) — hasil merah tercatat di bawah.
- T3 U3 (harga beli dibuang dari respons pesanan) sudah hijau di BASIS: dipenuhi lewat penamaan kunci HPP — "tidak berlaku
  — bukti".
- Berkas di luar wilayah (satu-dua baris, penerus/pengait): `gl_service.incentive_accrual_rincian_lengkap`,
  `hr_payroll_service._commission_for` + potret slip `commission_engine`, `posting_registry._rincian_komisi_slip`
  (`lapisan_bulan` ke catatan final, D-30); `so_override_service._new_item` (D-10); `routers/crm.py` `/sales/commission`,
  `routers/incentive_rates.py` simulasi, `home_service.sales_home` (saring `selisih_rp`); `config_resolver.set_value` (satu
  baris kait pemeriksa → `commission_rules.KUNCI_DIPERIKSA`); `config_registry` (impor katalog + sub-judul);
  `config_catalog_core` (pilihan basis). `closing_checklist.py` TIDAK diubah: butir didaftarkan lewat `@butir` dari
  `services/komisi_tutup_buku.py` (diimpor `routers/incentive.py`).
- Uji lama yang disesuaikan karena perubahan disengaja: `test_PK43_alur_layar.py` (urutan butir + "komisi_final"),
  jest `kaSkemaTarif`/`kaSkemaTarifLanjutan` (daftar kunci bagian Pengali harga + `commission.jenjang_selisih`),
  `test_KFT1` (hitungan kunci).
- "Coba dulu" Pusat Pengaturan untuk basis `selisih_beli` (`config_simulator`, `commission_price`) tidak membaca tabel
  jenjang → menghitung tarif biasa (catatan, bukan diperbaiki; simulasi Skema & Tarif memakai mesin penuh).
- Tarif baris (`incentive_rates`) belum bertanggal: baris amandemen memakai jenjang pada waktu pesanan, tetapi tarif
  kategori/artikel saat ditambahkan (tarif berversi = KB-3).

## Ditahan

**Dasar komisi per satuan "SO bulan berjalan" (M26).** Pemilik memutus komisi per yard/kg = penjualan bulan berjalan.
Bawaan wajib tetap "terbayar" (hari ini). Pilihan baru butuh pembekuan per pesanan: amandemen qty sesudah bulan pesanan
final akan mengubah bulan final (mesin KB-0 menghitung ulang bulan final dari data). Usulan bentuk (untuk KB-3/G8-C):
pesanan berbasis "SO bulan berjalan" (dibaca dari pengaturan bertanggal akhir bulan pesanan dibuat) diperlakukan seperti
punya satu "bayar maya" senilai nilai pesanan bertanggal `created_at`, sehingga mesin BTP-5/retur yang ada memberi komisi
penuh di bulan pesanan dan koreksi di bulan batal/retur/tutup sisa; amandemen sesudah final dicatat sebagai peristiwa
bertanggal (koreksi ±) agar bulan final tidak bergeser. Belum ada uji/kode.

Kartu tahunan meter jenjang trip (G15/O1-4) — tidak dikerjakan (KB-5).

## Titik henti yang ditemui

- H3: tidak ada skrip data nyata yang dijalankan. Banding data acuan/nyata (mode lapor, hanya membaca) untuk lead:
  ```bash
  git archive 8287c67 backend | tar -x -C /tmp/lama
  python scripts/komisi/banding_mesin_komisi.py hitung --backend /tmp/lama/backend --keluaran lama.jsonl --akhir 2026-11
  python scripts/komisi/banding_mesin_komisi.py hitung --backend backend --keluaran baru.jsonl --daftar lama.jsonl
  python scripts/komisi/banding_mesin_komisi.py banding lama.jsonl baru.jsonl   # harapan: 0 beda (pengaturan bawaan)
  ```
- H5: sakelar `commission.price_basis = selisih_beli` dan `commission.lapisan_bulanan` untuk PT nyata tidak dinyalakan.

## Uji yang dijalankan (hasil apa adanya)

Uji MERAH di pohon `8287c67` (berkas uji baru disalin ke salinan pohon lama): T1 18 gagal/4 lulus · T2 3 galat ·
T3 2 gagal/1 lulus (U3 sudah benar di BASIS) · T4 13 gagal · T5 8 galat · T6 6 galat · T7 1 gagal/5 galat.
HIJAU di pohon ini: `test_G7A_T1…T8` semua lulus (22 + 3 + 3 + 13 + 8 + 6 + 6 + 1).

Putaran akhir terarah (bukan suite penuh), `-n 0`: 58 berkas `test_G7A_*`, `test_KA*`, `test_KMT*`, `test_G2B_*`,
`test_BTP5_*`, `test_PK43_*`, `test_G3C_T4/T6`, `test_KFT1_*`, `test_G1A_T5_*`, `test_PK22_*`, `test_PYT*`, `test_G3B_T*`
→ **546 lulus, 1 gagal** (`test_G3B_T2_U1`: kunci bertanggal baru mendaftarkan pemakai yang bukan pembaca `nilai_pada`) →
diperbaiki `848858a`; ulang `test_G3B_T2_satu_pembaca.py`, `test_KFT4_registry.py`, `test_G7A_T1_*` → semua lulus.
Tambahan selama kerja: `test_G3C_T1/T2/T3*` (28 lulus), `test_G3C_FX_I4_override`, `test_G2A_T3_kunci_ubah`,
`test_PK38_wewenang`, `test_KB4_4a/4`, `test_G3E1_3`, `test_KB4_3`, `test_KB1_4`, `test_G5B_T4`, `test_G1A_T6` — lulus.

Banding skenario (basis data tiruan, dua pohon):
- `--modul skenario_kb12`: 11 baris; kelompok bawaan 9 baris SAMA; `KB12_aktif_g11` 27.000.000 → 35.000.000 (disengaja:
  lapisan menyala di PT uji); bulan beku (2 baris) tetap; pelanggaran 0.
- `--modul skenario_kb0` (skenario G2-B, termasuk akrual): keluaran pohon lama dan baru **byte-identik** (20 baris).

Penjaga: `verify_config_text` 0 pelanggaran · `verify_config_convention` 0 · `audit_config_wiring` hijau ·
`verify_role_gate_api` (INV-ROLE-03) 0 · `verify_custom_modals` 0 · `verify_ui_standard`: total sensus sama dengan
BASIS (tidak ada pola usang baru; "berkas BARU" untuk `rincianKomisi.js`/`MyIncentiveCard.jsx` sudah ada di BASIS) ·
`verify_entity_label`: 1 pelanggaran lama (`services/docEntityRegistry.js`, bukan berkas jalur ini).
Jest: `g7aKomisi`, `kaSkemaTarif`, `kaSkemaTarifLanjutan`, `kaRincianSales` (41 lulus) + `decisionsD4`, `kmt5KartuSales`,
`g3fixNominalSusulan2`, `mobileShell`, `mejaG2KeuanganAksi`, `decisionsD1`, `prt7TombolIzin`, `g3fixNominalTerakhir`,
`g2bCapaianSatu` (87 lulus). Belum diuji jalan di peramban (layar Skema & Tarif bagian 6, kartu estimasi).

## Catatan gabung untuk lead

- `test_PK43_alur_layar.py` `URUTAN_BULANAN` + "komisi_final" — G6-A (tutup buku) kemungkinan juga menambah butir;
  urutan akhir = urutan impor modul pendaftar (`komisi_tutup_buku` diimpor `routers/incentive.py`).
- `test_KFT1_izin_pengaturan.py` `G7A_KUNCI = 6` (U02 + U04).
- `configKeyIndex.json` dibangkitkan ulang di pohon ini (`2ebc208`); bangkitkan lagi sesudah gabung.
- `nominal_registry.py`: `KUNCI_KOMISI_SAYA`, jenis `komisi_saya`, jalur `/api/incentive/me`.
- Hasil banding: `/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/g7a/banding/`
  (`kb12_lama.jsonl`, `kb12_baru.jsonl`, `kb0_lama.jsonl`, `kb0_baru.jsonl`).

## Pertanyaan terbuka (untuk pemilik)

1. M29 (c)/Q-11: bulan hangus — saldo potongan koreksi tetap dibawa (dipakai sekarang) atau dihapus?
2. M32 (komisi sesudah sales keluar) — masih terbuka dari KB-0.
3. Apakah tambahan omzet juga untuk qty baris tanpa tarif komisi (sekarang: seluruh qty kelompok, G11)?
4. Daftar harga pemasok: dianggap sebelum PPN — benar?
5. Pembulatan selisih ke rupiah terdekat sebelum memilih jenjang — benar?
