# G3-E1 "Catat dari mutasi" (RB-1) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Di halaman Rekonsiliasi Bank, satu tombol **Catat dari mutasi** pada baris yang belum cocok membuat dokumen
yang tepat (biaya berakun pilihan, biaya bank, bunga, pendapatan lain, prive, Pindah Dana, Setor pajak, setoran PPh 21 /
BPJS), memostingnya, dan mencocokkan barisnya dalam satu aksi. Batal = jurnal balik + baris kembali belum cocok.
Permintaan pemilik N6 dan tambahan pemilik 29 Nov butir 2 ("jurnal dan akunnya langsung terbuat otomatis").

**Architecture:**
- Satu layanan baru `backend/services/bank_line_booking_service.py` ("catat dari mutasi"): katalog jenis, pilihan per
  baris, pemeriksaan, pencatatan, pengajuan orang kedua, batal, lampiran. Ia **tidak** menjurnal sendiri: kas lewat
  `cash_ledger.create_cash` (P1/P5), dokumen lewat layanan dokumennya (`fund_transfer_service`, `tax_remittance_service`,
  `hr_remittance_service`), tautan lewat `bank_recon_service._link` / `_unlink`.
- Jenis "langsung" (biaya bank, bunga, biaya, pendapatan lain, prive) memakai jalur `book_charge` yang sudah ada,
  diperumum: kas `ref_type="bank_statement_line"`, `seq=<jenis>`, lawan akun eksplisit `contra_account_code`; baris
  menyimpan `charge{jenis,…}` dan `match_type="charge"` sehingga pembalik `_unlink → _reverse_charge` tetap satu.
- Jenis "dokumen" (Pindah Dana, Setor pajak, setoran gaji) membuat dokumen ber-id tetap dari id baris (+ generasi),
  lalu menautkan baris ke kas dokumen (`match_type="dokumen"`, `dari_mutasi{…}`).
- Di atas batas orang kedua (`kontrol.catat_mutasi.*`, G2-C1) jenis langsung keluar menjadi **pengajuan di baris**
  (`ajuan_catat`, tanpa kas); orang kedua (`bank_line.approve`) menyetujui → kas + jurnal + tautan.
- Router: endpoint baru di `backend/routers/bank_reconciliation.py`. Layar: pop-up baru
  `frontend/src/features/finance/bank/CatatMutasiModal.jsx`, dipanggil dari `ReconLinesTable.jsx`.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):** `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §1
(1.1 keadaan, 1.2 jenis baris, 1.3 gap 14-RB-01…07, 1.4 peta dampak, 1.5 usulan, 1.6 catatan jalur uang).

**Keputusan pemilik** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O5, "semua usul disetujui"):
- **O5-1** orang kedua di atas batas = sama dengan kas keluar: Rp1.000.000 per PT (pengaturan) + aturan jumlah pemegang
  izin O0-1 (`dual_control.alasan_putus_sendiri`, G2-C1).
- **O5-2** di atas batas F8 wajib lewat tagihan biaya dengan vendor tercatat. Tagihan biaya belum ada (G4-C) → di atas
  batas F8 jenis Biaya ditolak dengan pesan jelas; bawaan batas 0 = tanpa batas (perilaku hari ini, `00` §4.1).
- **O5-3** setor pajak memakai dokumen G1-B `tax_remittance`.
- **O5-4** pinjaman bank: belum dijawab → **tidak dibangun** (tidak ada jenis "Pinjaman").
- **O5-5** lampiran wajib di atas batas orang kedua, opsional di bawahnya (pengaturan).
- **M44** pemegang izin lama otomatis mendapat izin baru (perilaku hari pertama sama).

## Cek ulang di HEAD `429edbc`

| Butir | Keadaan di HEAD | Status |
|---|---|---|
| 14-RB-01 beban lain tak bisa dicatat dari baris | `ReconLinesTable.jsx:386-412` hanya Catat biaya bank / Bayar pemasok / bunga / titipkan | berlaku |
| 14-RB-02 biaya bank tanpa batas/orang kedua/lampiran | `bank_recon_service.py:1350-1437` tanpa pemeriksaan itu; rute `cash.create` `bank_reconciliation.py:487-502` | berlaku |
| 14-RB-03 pindah dana tak bisa dari baris | tidak ada aksi; `fund_transfer_service.buat` ber-id acak | berlaku |
| 14-RB-04 setor PPN tanpa dokumen | **sudah ditutup G1-B** (`tax_remittance_service.py`, pagar kas manual `routers/cash.py`) | dipakai ulang (jenis Setor pajak) |
| 14-RB-05 kartu meja mutasi keluar | di luar lingkup jalur ini | tidak dikerjakan |
| 14-RB-06 aturan bank membawa jenis+akun | di luar lingkup (usulan 1.5 butir 6) | tidak dikerjakan |
| 14-RB-07 F8 bisa dilewati dari rekonsiliasi | belum ada batas F8 di kode mana pun | ditutup untuk jenis Biaya (T2) |
| Prive `ekuitas.prive` (G1-A) | `gl_mapping_registry.py:246`, `cash_ledger.periksa_kategori_arah` | dipakai ulang |
| Setoran gaji | `hr_remittance_service.create_remittance(idem_key=…)` | dipakai ulang |

## Global Constraints

- Wewenang hanya dari izin (`has_permission`/`require_permission`), tidak dari nama peran (`02` §3, Prinsip 1).
- Nilai aturan = pengaturan di registry (`02` §2), dibaca dengan `entity_id` baris. Bawaan = perilaku hari ini, kecuali
  yang diputus pemilik (O5-1 batas Rp1.000.000, O5-5 lampiran di atas batas).
- Akun: dari Pemetaan Akun per PT atau dari daftar akun yang diisi Finance per PT. Daftar bawaan **kosong** → jenis
  Biaya/Pendapatan lain ditolak dengan pesan sampai diisi (H4). Akun kontrol ditolak (P10).
- Kontrak posting `02` §1: PERIKSA tanpa tulisan → KLAIM baris (`atomic_claim`) → kas/dokumen ber-id tetap → jurnal
  lewat pintu tahan-gagal → tautan → SELESAI. Ulang dengan id baris yang sama meneruskan, tidak menggandakan.
- Uji tiap aksi posting: periode tertutup, akun nonaktif, jurnal dipaksa gagal → ulang → satu kas, satu jurnal.
- Tidak menyentuh: kas manual (`routers/cash.py`), `deploy/`, `middleware/`, gate RFID, `.env`.

## Review Focus

- Jurnal biaya bank/bunga lama identik (akun, arah, nominal, `seq`, kategori).
- Tidak ada jalur kas/jurnal di luar `create_cash` / layanan dokumen.
- Pengajuan di atas batas: tidak ada kas sebelum disetujui; pengaju tidak menyetujui sendiri kecuali lewat
  `alasan_putus_sendiri` (tercatat).
- Batal jenis dokumen: tautan dilepas dulu (layanan dokumen menolak kas yang tercocok), lalu dokumen dibatalkan.
- Izin per jenis; peran kustom tanpa acuan berizin → 200, Manajer-kosong → 403.

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| `book_charge` + `_reverse_charge` | ikut berubah | Jalur umum `_catat_langsung`. Uji: biaya bank & bunga → baris jurnal identik dengan rekaman lama (T2) |
| `_unlink` (Lepas) | ikut berubah | `match_type="dokumen"` → tautan lepas tanpa membatalkan dokumen; `dari_mutasi` dikosongkan (T4) |
| `auto_match` | ikut berubah | Baris berpengajuan (`ajuan_catat`) tidak dicocokkan otomatis (T3) |
| Rute `book-charge` | ikut berubah | Izin `cash.create` → `bank_line.post`; pemegang `cash.create` otomatis mendapatkannya (migrasi M44) (T2) |
| Kontrol dua orang (`kontrol_aksi`, `config_catalog_kontrol`, tab Kontrol dua orang) | ikut berubah | Aksi baru `catat_mutasi` (C, 1 orang, batas Rp1.000.000) — tab membaca `KONTROL_AKSI`, tanpa layar baru (T1/T3) |
| Izin `putus_sendiri.catat_mutasi` | ikut berubah (otomatis) | Lahir dari `KONTROL_AKSI` (`permissions_config.PUTUS_SENDIRI_AKSI`); diverifikasi T3 |
| Pindah Dana (`fund_transfer_service`) | ikut berubah | `buat(doc_id=…, dari_mutasi=…)` idempoten; sesudah terbit (disetujui) baris asal ditautkan. Uji dua klik → satu PDN; menunggu persetujuan → tertaut saat disetujui (T4) |
| Setor pajak (`tax_remittance_service`) | cukup diverifikasi | Dipakai lewat `buat_draf(idem_key)` + `posting`; batal ditolak bila kas tercocok → kita lepas dulu. Uji (T5) |
| Setoran gaji (`hr_remittance_service`) | cukup diverifikasi | `create_remittance(idem_key)`; `void_remittance`. Uji (T6) |
| Posting Gagal "Transaksi Kas" (`posting_registry._retry_cash`) | ikut berubah | Ulang kas `ref_type="bank_statement_line"` atau kas dokumen dari mutasi → baris ikut tertaut (T2, T5) |
| Butir tutup buku `bank_cocok` | cukup diverifikasi | Baris berpengajuan tetap `unmatched` → tetap terhitung belum cocok (T3) |
| Invarian bank `verify_data_integrity` (INV-BNK-01/03) | cukup diverifikasi | Dijalankan di akhir T4 terhadap data uji |
| Arus kas | cukup diverifikasi | Klasifikasi dari jenis akun (`cash_flow_service.py:53-55`: ekuitas → pendanaan), prive ikut otomatis |
| Anggaran | cukup diverifikasi | Tidak memblokir (uang sudah keluar dari bank, sama dengan biaya bank hari ini); realisasi membaca jurnal |
| Kas manual + F8 | tidak terdampak (kode) | Kunci F8 baru `kas.batas_biaya_tanpa_tagihan` dipakai jenis Biaya; kas manual memakainya di VB-4 (catatan untuk lead) |
| Mesin kwitansi otomatis F1 | tidak terdampak | Hanya baris masuk berkode; jenis masuk (bunga/pendapatan) tidak pernah menjadi pengajuan |
| Meja Keuangan | tidak terdampak | Kartu mutasi keluar = 14-RB-05, di luar lingkup |
| Visibilitas nominal (G3-C sejajar) | catatan | Isian uang baru: `ajuan_catat.nominal`, `charge`/`dari_mutasi` — didaftarkan lead saat G3-C bergabung |
| `ENTITY_REGISTRY.md` | ikut berubah | Field baru `bank_statement_lines` (T7) |

## Pengaturan & izin baru

| Kunci / izin | Tipe | Bawaan | Arti |
|---|---|---|---|
| `kontrol.catat_mutasi.min_orang` | enum 1·2 | "1" | Pola `kontrol.*` |
| `kontrol.catat_mutasi.batas_nominal` | money | 1.000.000 | O5-1; "di atas" = lebih dari |
| `bank.catat_mutasi_akun_keluar` | list text | [] | Akun beban yang boleh dipilih untuk jenis Biaya (per PT) |
| `bank.catat_mutasi_akun_masuk` | list text | [] | Akun pendapatan untuk jenis Pendapatan lain (per PT) |
| `bank.catat_mutasi_lampiran` | enum | `di_atas_batas` | `tidak` · `di_atas_batas` (O5-5) · `selalu` |
| `kas.batas_biaya_tanpa_tagihan` | money | 0 | F8: jenis Biaya di atas nilai ini ditolak (tagihan biaya belum ada) |
| `bank_line.post` | izin | Admin, Manajer, Finance + pemegang `cash.create` (migrasi) | Catat & batalkan jenis langsung |
| `bank_line.approve` | izin | Admin, Manajer, Finance + pemegang `cash.approve` (migrasi) | Setujui/tolak pengajuan |

Jenis dokumen memakai izin dokumennya: Pindah Dana `cash.create` (batal `cash.delete`); Setor pajak `cash.create` +
`tax_remittance.create` + `tax_remittance.post` (batal `tax_remittance.void`); setoran gaji `cash.create` + `payroll.pay`
(batal `payroll.void`) — pola F1 kwitansi dari mutasi (`cash.create` + izin dokumen).

---

### Task 1: Fondasi — pengaturan, aksi kontrol, pilihan jenis per baris

**Files:** `backend/kontrol_aksi.py`, `backend/config_catalog_kontrol.py`, `backend/config_catalog_bank.py`,
`backend/config_registry.py` (sub-judul), `backend/services/bank_line_booking_service.py` (baru: `JENIS`, `pilihan`,
`akun_pilihan`, `wajib_lampiran`, `batas_f8`), `backend/routers/bank_reconciliation.py` (GET `catat-pilihan`),
`backend/tests_mem/test_G3E1_1_fondasi.py`.

**Interfaces:** `GET /api/bank-reconciliation/lines/{id}/catat-pilihan` (`cash.view`) →
`{line, jenis: [{id,label,arah,tersedia,alasan,akun:[…],…}], batas:{orang_kedua, f8}, lampiran_wajib_di_atas}`.

- [x] Uji MERAH: kunci terdaftar dengan bawaan; `kontrol.catat_mutasi.*` ada di `/settings/dual-control`; pilihan baris
  keluar memuat biaya bank, biaya, prive, pindah dana, setor pajak, setoran gaji, tagihan biaya (tidak tersedia);
  baris masuk memuat bunga, pendapatan lain, pindah dana; daftar akun kosong → Biaya tidak tersedia berpesan; akun
  kontrol di daftar disaring; PT lain tidak ikut.
- [x] Implementasi → HIJAU; `verify_config_text` 0 pelanggaran untuk kunci baru.
- [x] Commit `[G3-e1-catat-mutasi] T1 …`.

### Task 2: Catat langsung (biaya bank, bunga, biaya, pendapatan lain, prive) + izin `bank_line.post`

**Files:** layanan baru (`catat`, `_catat_langsung`, `periksa_akun`, `lanjut_dari_kas`), `bank_recon_service.book_charge`
(memanggil jalur umum), router (`POST /lines/{id}/catat`, `book-charge` → `bank_line.post`), `permissions_config.py`,
`access_modules.py`, `services/custom_role_service.py` + `bootstrap.py` (migrasi M44), `services/posting_registry.py`
(kait ulang), `backend/tests_mem/test_G3E1_2_langsung.py`.

- [x] Uji MERAH: tiap jenis → satu kas, satu jurnal, akun benar, baris tercocok; biaya bank/bunga identik dengan jalur
  lama; periode tertutup / akun nonaktif / akun di luar daftar / akun kontrol / prive tanpa pemetaan / arah salah /
  F8 terlampaui → 4xx tanpa tulisan; jurnal dipaksa gagal → kas `failed`, baris tidak tertaut → ulang dari baris dan
  dari Posting Gagal → satu kas, satu jurnal, tertaut; Lepas → jurnal balik, baris belum cocok; peran tanpa acuan
  `bank_line.post` → 200, Manajer-kosong → 403; migrasi memberi `bank_line.post` ke pemegang `cash.create`.
- [x] Implementasi → HIJAU (+ uji lama PK15/PK21/PK37 tetap hijau). Commit T2.

### Task 3: Orang kedua di atas batas + lampiran

**Files:** layanan (`ajukan`, `setujui`, `tolak`, `batal_ajuan`, `tambah_lampiran`, `ambil_lampiran`, `hapus_lampiran`),
`bank_recon_service.auto_match` (lewati baris berpengajuan), `config_catalog_kontrol._TITIK`, izin `bank_line.approve`
(4 tempat + migrasi), router (`/catat/setujui`, `/catat/tolak`, `/catat/batal-ajuan`, `/lampiran`),
`backend/tests_mem/test_G3E1_3_orang_kedua.py`.

- [x] Uji MERAH: ≤ batas → langsung; > batas → `diajukan`, tanpa kas; tanpa lampiran > batas → 400; pengaju tanpa izin
  putus sendiri menyetujui → 403; orang lain → kas + jurnal + tercocok (kas dibuat atas nama pengaju); satu-satunya
  pemegang izin → boleh, tercatat; tolak (alasan) / batal ajuan → kembali bisa dicatat; baris dicocokkan lain sementara
  → setujui 409; pengaturan lampiran `tidak`/`selalu`, batas PT lain tidak ikut; butir tutup buku tetap menghitung.
- [x] Implementasi → HIJAU. Commit T3.

### Task 4: Pindah dana dari mutasi (dua sisi)

**Files:** layanan (`_catat_pindah_dana`, `_batal_dokumen`), `fund_transfer_service.buat` (`doc_id`, `dari_mutasi`) +
`_terbit` (tautkan sesudah disetujui), `bank_recon_service._unlink` (`dokumen`), router (`/catat/batal`),
`backend/tests_mem/test_G3E1_4_pindah_dana.py`.

- [x] Uji MERAH: baris keluar rek A + rekening lawan B → satu PDN sekali jalan, Dr B / Cr A bersih, baris tercocok ke kas
  kirim, pasangan masuk di B tertaut ke kas terima; dua klik → satu PDN; rekening lawan beda dengan PDN yang ada → 409;
  `kontrol.pindah_dana` 2 → menunggu, disetujui orang lain → baris tertaut; batal → PDN batal (jurnal balik), kedua
  baris belum cocok; invarian bank hijau.
- [x] Implementasi → HIJAU. Commit T4.

### Task 5: Setor pajak dari mutasi

**Files:** layanan (`_catat_setor_pajak`), `backend/tests_mem/test_G3E1_5_setor_pajak.py`.

- [x] Uji MERAH: Dr hutang PPN / Cr bank, setoran `diposting`, baris tercocok; akun hutang belum dipetakan → 409 tanpa
  draf/kas; jurnal gagal → ulang dari Posting Gagal → setoran diposting + baris tertaut; dua klik → satu setoran; batal →
  jurnal balik, baris belum cocok, catat lagi → setoran baru (generasi).
- [x] Implementasi → HIJAU. Commit T5.

### Task 6: Setoran PPh 21 / BPJS dari mutasi

**Files:** layanan (`_catat_setor_gaji`), `backend/tests_mem/test_G3E1_6_setor_gaji.py`.

- [x] Uji MERAH: Dr hutang PPh 21 / Cr bank, baris tercocok; melebihi sisa kewajiban → 400 tanpa tulisan; batal → void
  setoran, baris belum cocok; izin `payroll.pay` wajib.
- [x] Implementasi → HIJAU. Commit T6.

### Task 7: Layar — tombol "Catat dari mutasi", pop-up jenis, pengajuan, batal

**Files:** `frontend/src/features/finance/bank/CatatMutasiModal.jsx` (baru), `ReconLinesTable.jsx`,
`BankReconciliationView.jsx`, `frontend/src/features/finance/bank/__tests__/CatatMutasiModal.test.js`,
`ENTITY_REGISTRY.md`.

- [x] Uji MERAH (jest): tombol tampil untuk baris belum cocok bila berizin; pop-up memuat jenis dari server (yang tidak
  tersedia mati berpesan); kirim Biaya mengirim `jenis`+`account_code`+kunci idempotensi; pengajuan tampil dengan
  Setujui/Tolak menurut izin; baris dokumen punya "Batalkan pencatatan".
- [x] Implementasi → HIJAU; `verify_ui_standard`, `verify_entity_label`, `verify_custom_modals` tanpa baris baru.
- [x] Commit T7.
