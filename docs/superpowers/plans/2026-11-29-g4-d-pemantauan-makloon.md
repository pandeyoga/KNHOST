# G4-D Pemantauan makloon + stok WIP di mitra terlacak (MK-4 lanjutan) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Pemilik (29 Nov): "ketika barang ada di supplier (WIP) pastikan stocknya juga bisa di track dan monitoring".
Sebagian besar MK-4 SUDAH ada di BASIS `c5c7411` (G2-F, G1-D, G3-A, G3-C). Paket ini menutup SISA yang diminta jalur ini:
(1) posisi kain di mitra juga per **artikel** (selain per mitra / SPK / tahap) lewat SATU fungsi agregat yang nanti dipakai
MK-1 (rekonsiliasi G6-A) dan MK-5 (hasil/susut G5-D); (2) **riwayat** catatan progres per SPK (siapa, kapan, isi) dengan
**lampiran opsional** (foto/PDF); (3) tampilan **rantai artikel** benang → greige → PFD/PFP → jadi dengan posisi tiap mata
rantai (stok gudang · di mitra · menuju); (4) Tanya KN `makloon_status` memuat posisi & tenggat; (5) layar untuk semuanya.

**Architecture:** Tidak ada koleksi/akun/jurnal baru. Semua bangun di atas `services/makloon_wip_service.py` dan
`routers/makloon_wip.py` (G2-F) — **tidak ada mekanisme stok kedua**: sisa di mitra tetap = roll `status: subcon` per
`bucket_ref.id` langkah (`_roll_di_mitra`), baris posisi tetap dari `_baris` / `langkah_di_mitra`. Penambahan:
* `agregat_posisi(rows, kunci)` — fungsi murni, satu-satunya pengelompok baris posisi (mitra | artikel | tahap | spk);
  `per_mitra` lama diturunkan darinya (bentuk keluaran tidak berubah).
* Baris posisi mendapat `artikel_id` / `artikel_nama` (artikel jadi SPK: `final_output_product_id` / `final_output_name`) dan
  `output_product_id`.
* Lampiran progres disimpan di `makloon_orders.progress_attachments[]` (larik tingkat dokumen, `$push` aman tanpa penyaring
  larik) berlabel `note_id` + `seq`; berkas lewat `storage_service` (validasi tipe/ukuran/tanda-tangan yang sama dengan
  lampiran retur/LPJ).
* Rantai artikel = keluarga template lewat kain dasar (G2-E `article_chain_service.leluhur` + penelusuran turun) — bukan
  tebakan nama; tiap mata rantai membawa posisi dari roll (gudang `available`, di mitra `subcon`) dan dari langkah berjalan
  (menuju).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (`makloon/MakloonWipView.jsx`,
`FormModal`, `DetailPopup`), jest.

## Spec (laporan audit sumber)

`docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §3 (N10: pemantauan & status WIP termasuk rantai; peta
dampak §3.3, usulan §3.4), §6–§7 baris MK-4. Keputusan `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O: O10-1
(tenggat dari lead time; peringatan H-2, pengaturan), O10-2 (catatan progres MD/admin gudang), O10-3 **menunggu pemilik**
(satu SPK banyak langkah atau SPK terpisah → keduanya sudah tertampil; paket ini menambah tampilan keluarga artikel yang
berlaku untuk dua bentuk itu), O11-1/2 (keluarga lewat kain dasar), O12-3 menunggu pemilik (bukan jalur ini).

### Cek ulang tiap butir di BASIS `c5c7411`

| Butir | Keadaan di BASIS | Putusan |
|---|---|---|
| N10-01 estimasi beruntun | `_reestimate_next` memanggil sampai langkah terakhir (`makloon_order_service.py:1125-1138`); uji `test_MK0_makloon_cepat T2` | **tidak berlaku — bukti** uji MK0 T2 (dijalankan ulang di tetangga) |
| N10-02 "Sebagian" di barang akan datang | G1-D | **tidak berlaku — bukti** uji MK0 T3 |
| N10-03 tenggat per langkah + peringatan | G2-F T1/T5 (`steps[].due_date`, job `makloon_tenggat_reminder`, kunci `makloon.peringatan_sebelum_tenggat_hari`) | **tidak berlaku — bukti** `test_G2F_stok_wip_mitra.py` T1/T5 |
| N10-04 antrean meja (umur, nilai, izin, antrean tenggat) | G3-A: `makloon_jalan` + `makloon_tenggat` ada di `QUEUE_PERMISSIONS` (3 peta), `nominal_registry.ANTREAN` (`md`, `me`), `work_desk_service.makloon_queues` | **tidak berlaku — bukti** uji G3-A / `test_G3C_T4_meja`, `test_G3C_T6_penjaga` (dijalankan ulang di tetangga) |
| N10-05 rantai lintas SPK | G2-F T4 (`rantai(mko_id)` dari roll) | sudah ada; **sisa**: tampilan keluarga ARTIKEL (T3) |
| N10-06 progres di tengah proses | G2-F T2 menyimpan catatan + ringkasan; layar hanya menampilkan catatan TERAKHIR; tanpa lampiran | **berlaku sebagian** → T2 |
| Tambahan 4: posisi per mitra × SPK × tahap | G2-F T3 | sudah ada; **sisa**: per ARTIKEL → T1 |
| Satu fungsi posisi untuk MK-1/MK-5 | `langkah_di_mitra` ada tetapi pengelompokan `per_mitra` ditulis tangan di `posisi_di_mitra` | **berlaku** → T1 (`agregat_posisi`) |
| Tanya KN `makloon_status` | daftar SPK tanpa posisi/tenggat (`ai_tools.py`, `rt == "makloon_orders"`) | **berlaku** → T4 |
| N10-07 skor mitra beda satuan | milik MK-5 (G5-D) | bukan jalur ini |

## Antarmuka bersama untuk MK-1 (G6-A) dan MK-5 (G5-D)

Kedua paket itu WAJIB memakai fungsi ini, bukan menghitung ulang dari roll/langkah:

```python
# services/makloon_wip_service.py
async def langkah_di_mitra(orders, today="") -> list[dict]          # sudah ada (G3-A): baris posisi per (SPK × langkah)
def agregat_posisi(rows, kunci: str = "mitra") -> list[dict]        # BARU (T1): kunci ∈ mitra | artikel | tahap | spk
#   baris keluaran: {kunci_id, kunci_nama, baris, spk, sisa: [{unit, qty}], sisa_roll, lewat, nilai_di_mitra}
#   (nilai_di_mitra = Σ nilai roll di mitra = bahan + jasa yang melekat — SAMA dengan Σ saldo 1-1350 per PT)
```
Baris posisi memuat (untuk MK-5): `input_product_id`, `output_product_id`, `artikel_id`, `dikirim_qty`, `sisa_qty`,
`kembali_qty`, `retur_qty`, `susut_qty`, `input_unit`, `output_unit`, `estimasi_hasil`. Nilai selalu dihitung di sini dan
disamarkan pemanggil tanpa `costing.view` (kelompok nominal `harga_pokok`).

## Global Constraints

- Bahasa Indonesia; LF; tanpa nama model di berkas repo; tanpa jurnal; tanpa koleksi baru; `deploy/`, `middleware/`, gate
  RFID, `.env` tidak disentuh.
- Wewenang hanya dari izin: lihat = `makloon_order.view`; catat progres + unggah lampiran = `makloon_order.update` (sudah
  ada, G2-F); kolom nilai = `costing.view`; jumlah stok gudang di rantai artikel = `inventory.view`. Tanpa izin, server
  TIDAK mengirim angkanya (`None`). Tidak ada kunci pengaturan baru: tidak ada nilai aturan bisnis baru (batas lampiran
  memakai batas bersama `storage_service`: 10 MB, JPG/PNG/WEBP/GIF/PDF; tiga lampiran per catatan = batas teknis tampilan,
  bukan aturan bisnis). Tidak ada izin baru ⇒ tidak menambah `DEFAULT_PAIRS`/`JUMLAH_MIGRASI` (PRT9 tetap; lead tidak
  perlu menyelaraskan). Tidak ada kunci pengaturan baru ⇒ `test_KFT1` tidak berubah.
- Nominal (G3-C): kolom nilai baru (`per_artikel[].nilai_di_mitra`, `rantai-artikel[].nilai_di_mitra`) sudah tercakup
  `KUNCI_WIP` + pola `^/api/makloon-wip(/|$)` → kelompok `harga_pokok`; ditambah uji bahwa tanpa `costing.view` bernilai
  `None`. Layar memakai formatter "Rp ••••" yang ada (`NominalText`/pola `MakloonWipView`).
- Data lama: SPK tanpa `final_output_product_id` → `artikel_id` kosong, dikelompokkan "Tanpa artikel"; tidak ada
  migrasi/skrip (tidak menyentuh data nyata).
- Wilayah berkas: `services/makloon_wip_service.py`, `routers/makloon_wip.py`, `features/purchasing/makloon/*`,
  `ai_tools.py` (satu cabang `makloon_orders`), uji baru `test_G4D_pemantauan_makloon.py`. **Tidak** menyentuh
  `vendor_bill*`, kartu pihak, `payment_report_service.py`, tugas/todo, `work_desk_service.py` (antrean sudah jadi).

## Review Focus

- T1: Σ per_artikel = Σ per_mitra = Σ baris (qty per satuan, roll, nilai); tanpa `costing.view` nilai `None` dan urutan
  tidak membocorkan peringkat nilai.
- T2: lampiran terikat catatan & langkah yang benar; peran tanpa `update` ditolak; berkas bukan gambar/PDF ditolak; unduh
  memeriksa cakupan PT dokumen.
- T3: rantai ditelusuri dari kain dasar master (bukan nama); posisi tiap mata rantai dari roll (bukan isian); stok gudang
  tidak dikirim tanpa `inventory.view`; PT di luar cakupan tidak ikut terhitung.
- T4: tidak ada angka uang baru di jawaban Tanya KN.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| `GET /api/makloon-wip` (layar Stok di Mitra) | ikut berubah | baris + `artikel_id/nama`, `output_product_id`; `per_artikel`; saringan `artikel` | T1-U1…U3; G2-F tetap hijau |
| `per_mitra` | ikut berubah (refaktor) | diturunkan dari `agregat_posisi`; bentuk keluaran sama | G2-F T3-U4 tetap hijau |
| Antrean Meja MD / Meja Saya `makloon_jalan`, `makloon_tenggat` | cukup diverifikasi | memakai `langkah_di_mitra` (baris bertambah field, tidak dibaca) | uji G3-A / G3C T4/T6 dijalankan ulang |
| Buku besar WIP (`buku_besar_wip`) & MK-1 | tidak terdampak | antarmuka dicatat di atas; rekonsiliasi = G6-A | — |
| Skor mitra / hasil-susut MK-5 | tidak terdampak | antarmuka dicatat; N10-07 = G5-D | — |
| Rincian SPK (catatan progres terakhir `MkoStepDeadline`) | ikut berubah | tautan "Riwayat progres" + jumlah lampiran | jest T5 |
| Timeline SPK (`event: progress`) | tidak berubah | lampiran dicatat sebagai baris timeline baru ("lampiran … ditambahkan") | T2-U1 |
| Dokumen SPK `makloon_orders` | ikut berubah | larik `progress_attachments[]` (tingkat dokumen) | T2; `ENTITY_REGISTRY.md` |
| Tanya KN `makloon_status` | ikut berubah | kolom Posisi + Tenggat; tanpa uang | T4-U1 |
| Stok & ATP / "barang akan datang" | tidak terdampak | hanya dibaca (`posisi_label`) | MK0 T3 dijalankan ulang |
| Rantai artikel master (G2-E) | tidak terdampak | hanya dibaca (`leluhur`) | G2-E tetap hijau |
| Pesanan Khusus dari makloon | tidak terdampak | tidak membaca baris posisi | — |
| Inventaris dokumen/cetak (G3-D) | tidak terdampak | tidak ada jenis cetak baru | — |

---

### Task 1: Posisi per artikel + fungsi agregat bersama

**Files:** `backend/services/makloon_wip_service.py` (`_baris`, `agregat_posisi`, `posisi_di_mitra`),
`backend/routers/makloon_wip.py` (param `artikel`), `backend/tests_mem/test_G4D_pemantauan_makloon.py` (baru).

**Interfaces:**
- `agregat_posisi(rows, kunci="mitra") -> list[dict]` (lihat bagian Antarmuka). `kunci` tak dikenal → `ValueError`.
- `GET /api/makloon-wip?artikel=<product_id>` menyaring baris; respons + `per_artikel[]` (sama bentuk `per_mitra`, kunci
  `artikel_id/artikel_nama`).

- [x] U1 MERAH: dua SPK (artikel jadi V dan artikel W) di mitra → `per_artikel` dua kelompok; qty per satuan, roll, jumlah
  SPK, `lewat` benar; Σ `per_artikel` = Σ `per_mitra` = Σ baris (hitung tangan).
- [x] U2 MERAH: `artikel=<V>` hanya baris V; `ringkasan` ikut; param tak dikenal id → daftar kosong.
- [x] U3 MERAH: tanpa `costing.view` → `per_artikel[].nilai_di_mitra` `None` dan urutan kelompok = nama (tidak
  membocorkan nilai); `agregat_posisi(rows, "x")` → `ValueError`; `agregat_posisi(rows, "tahap")` mengelompokkan per
  `stage_label`.
- [x] Implementasi → HIJAU; tetangga `test_G2F_stok_wip_mitra.py`.
- [x] Commit `[G4-D] T1 posisi per artikel + agregat_posisi bersama`.

### Task 2: Riwayat catatan progres + lampiran opsional

**Files:** `makloon_wip_service.py` (`riwayat_progres`, `tambah_lampiran`, `ambil_lampiran`), `routers/makloon_wip.py`,
uji.

**Interfaces:**
- `GET /api/makloon-wip/{mko_id}/progress` (izin `makloon_order.view`; entitas dokumen) → `{mko_id, mko_number, catatan:
  [{id, seq, stage_label, makloon_name, at, by, pct, qty_done, promised_date, note, lampiran:[{id, filename, content_type,
  size, uploaded_by, uploaded_at}]}]}` terbaru dulu. Tanpa angka uang.
- `POST /api/makloon-wip/{mko_id}/steps/{seq}/progress/{note_id}/lampiran` (multipart `file`; izin `makloon_order.update`;
  ≤ 3 lampiran per catatan; hanya catatan milik langkah itu) → entri lampiran. Tulisan `$push progress_attachments` + baris
  timeline.
- `GET /api/makloon-wip/{mko_id}/progress/{note_id}/lampiran/{att_id}?download=` (izin `view`) → berkas (inline untuk
  gambar).
- Entri lampiran `{id, note_id, seq, filename, path, content_type, size, uploaded_by, uploaded_at}` di
  `makloon_orders.progress_attachments[]`; jawaban/riwayat tidak mengirim `path`.

- [x] U1 MERAH: peran kustom `{makloon_order: [view, update]}` mencatat progres lalu mengunggah JPG kecil sah → 200; riwayat
  memuat catatan + lampiran; timeline memuat baris lampiran; unduh = byte yang sama.
- [x] U2 MERAH: peran `{makloon_order: [view]}` → unggah 403 berpesan manusia, tetapi riwayat & unduh 200; catatan
  bukan milik langkah di URL → 404; berkas teks/rusak → 400; lampiran ke-4 → 400.
- [x] U3 MERAH: riwayat urut terbaru dulu lintas langkah; SPK PT lain → 403/404 (cakupan PT); SPK tanpa catatan → daftar
  kosong.
- [x] Implementasi → HIJAU. Commit `[G4-D] T2 riwayat progres + lampiran opsional`.

### Task 3: Rantai artikel dengan posisi tiap mata rantai

**Files:** `makloon_wip_service.py` (`rantai_artikel`), `routers/makloon_wip.py`, uji.

**Interfaces:**
- `GET /api/makloon-wip/rantai-artikel/{product_id}` (izin `makloon_order.view`) → `{product_id, nodes:[{template_id,
  nama, tahap, tahap_label, produk_ids[], titik: bool, induk[], anak[], gudang: {qty:[{unit,qty}], roll} | None, di_mitra:
  {qty:[{unit,qty}], roll, spk, lewat, nilai_di_mitra|None}, menuju: {qty:[{unit,qty}], spk}}], lengkap: bool,
  nilai_terlihat, gudang_terlihat}`. Node berurut tahap (benang < greige < PFD/PFP < jadi), lalu nama. `lengkap` false
  bila keluarga putus (template tanpa kain dasar selain benang). Keluarga = leluhur (`article_chain_service.leluhur`) +
  turunan (template yang menyebut node sebagai kain dasar utama/pengganti) sampai 6 tingkat.
- `gudang` = Σ `length_remaining` roll `available` produk node di PT dalam cakupan (hanya pemegang `inventory.view`, selain itu
  `None`); `di_mitra` = Σ baris `langkah_di_mitra` dengan `input_product_id` ∈ produk node; `menuju` = Σ `estimasi_hasil`
  langkah di mitra yang `output_product_id` ∈ produk node.

- [x] U1 MERAH: fixture benang → greige → PFD → jadi (dua jadi dari satu greige, O11-2): SPK tenun benang→greige di mitra:
  node benang `di_mitra` = sisa kg; node greige `menuju` = estimasi hasil; node jadi kosong; urutan tahap benar; `titik` pada
  node produk yang diminta.
- [x] U2 MERAH: stok gudang greige (roll fixture) tampil di node greige; peran tanpa `inventory.view` → `gudang` `None`;
  tanpa `costing.view` → `nilai_di_mitra` `None`.
- [x] U3 MERAH: keluarga putus (greige tanpa kain dasar) → `lengkap` false + node tetap tampil; produk tanpa template →
  satu node saja; id tak ada → 404; SPK PT lain tidak terhitung.
- [x] Implementasi → HIJAU. Commit `[G4-D] T3 rantai artikel dengan posisi tiap mata rantai`.

### Task 4: Tanya KN `makloon_status` memuat posisi & tenggat

**Files:** `backend/services/ai_tools.py` (cabang `rt == "makloon_orders"`), uji.

- [x] U1 MERAH: jawaban `makloon_status` memuat kolom `Posisi` (dari `posisi_label`) dan `Tenggat` (langkah berjalan);
  tanpa kolom uang; SPK selesai/batal tetap tidak ikut.
- [x] Implementasi → HIJAU. Commit `[G4-D] T4 Tanya KN makloon_status: posisi & tenggat`.

### Task 5: Layar — per artikel, riwayat progres + lampiran, rantai artikel

**Files:** `features/purchasing/makloon/MakloonWipView.jsx` (kartu/tab "Per artikel" dan saringan artikel),
`MkoProgressModal.jsx` (pilih lampiran opsional, diunggah sesudah catatan tersimpan), `MkoProgressHistory.jsx` (baru,
`DetailPopup`), `MkoArticleChainPopup.jsx` (baru), `MkoStepDeadline.jsx` (tautan riwayat), `makloonApi.js`,
`__tests__/makloonPemantauan.test.js` (baru).

- [x] Jest MERAH: baris punya tombol "Riwayat" yang membuka daftar catatan + lampiran (tautan unduh); tombol "Rantai
  artikel" membuka node berurut tahap dengan angka gudang/di mitra/menuju; kolom nilai tidak dirender tanpa
  `nilai_terlihat`; modal progres mengunggah lampiran setelah catatan tersimpan dan menampilkan galat unggah tanpa
  menghilangkan catatan.
- [x] Implementasi (pola `04_POLA_UI` — `DetailPopup`, `FormModal`, `StatusBadge`, `NominalText`) → HIJAU.
- [x] Penjaga: `verify_ui_standard` (tidak ada baris baru untuk berkas jalur ini), `verify_entity_label`,
  `verify_custom_modals`.
- [x] Commit `[G4-D] T5 layar pemantauan makloon`.

### Task 6: Dokumen

- [x] `ENTITY_REGISTRY.md` (`progress_attachments[]`), `memory/PRD.md`, centang rencana + catatan pelaksanaan; bangkitkan
  `CODEBASE_MAP.md`/`petaEndpointIzin.json` lokal bila uji penjaga meminta (konflik diselesaikan lead). Commit `docs(...)`.

## Catatan pelaksanaan (30 Nov)

- **Cek ulang BASIS menyempitkan jalur ini**: N10-01/02/03/04 dan notifikasi/antrean meja sudah dibangun G1-D, G2-F, G3-A, G3-C
  (uji pembukti dijalankan ulang: `test_MK0_makloon_cepat`, `test_G2F_stok_wip_mitra`, `test_G3A_T4_makloon_meja`,
  `test_G3C_T4_meja`, `test_G3C_T6_penjaga`, `test_G2fix_makloon_*`). Yang dikerjakan = sisa: per artikel, riwayat + lampiran,
  rantai artikel, Tanya KN, layar.
- **T1** — `per_mitra` diturunkan dari `agregat_posisi` (bentuk keluaran lama dipertahankan, ditambah `kunci_id/kunci_nama`).
  Artikel = artikel jadi SPK (`final_output_product_id`); SPK per tahap (greige → PFD) dikelompokkan menurut keluaran akhirnya
  sendiri — gabungan keluarga lintas SPK ada di rantai artikel (T3).
- **T2** — lampiran disimpan sesudah catatan lahir (dua panggilan: catat, lalu unggah) supaya galat unggah tidak menggagalkan
  catatan; layar menampilkan pesan jelas dan lampiran bisa ditambah dari Riwayat. Batas 3 per catatan = batas teknis tampilan
  (bukan aturan bisnis, bukan pengaturan). Pembacaan lampiran memakai `makloon_order.view` + cakupan PT dokumen.
- **T3** — keluarga = leluhur (G2-E `leluhur`) + turunan produk yang diminta; saudara dari leluhur yang sama tidak ikut
  (rantai jadi Merah tidak menampilkan jadi Biru; dari benang keduanya tampil). `lengkap` false bila keluarga putus.
  Stok gudang hanya roll `available` milik PT dalam cakupan, dan hanya untuk `inventory.view`.
- **T4** — kolom `Posisi` memakai `posisi_label` yang sama dengan layar; `Tenggat` = janji/tenggat paling awal langkah di mitra.
- **T5** — uji jest ditulis sesudah komponen baru (merah = berkas belum ada), sisanya bukti hijau; `MkoStepDeadline` mendapat
  tautan "Riwayat progres" (hanya baca). Berkas bangkitan `petaEndpointIzin.json` dibangkitkan ulang lokal (4 endpoint baru);
  `CODEBASE_MAP.md` tidak dibangkitkan (lead).
- **Tidak dikerjakan (sengaja)**: N10-07 (yield beda satuan, milik MK-5/G5-D), rekonsiliasi WIP ↔ akun kontrol (MK-1/G6-A),
  tautan progres untuk mitra (O10-2 "tautan untuk mitra di tahap berikut" — butuh keputusan jalur akses luar; STOP & ASK).
