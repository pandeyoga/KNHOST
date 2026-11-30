# Tinjauan akhir gelombang G6 — kursi 1 (makloon: G6-A MK-1 rekonsiliasi WIP & GR/IR + G6-B MK-2)

- Pohon: `wtRvG6` (detached `a4061bc`). Diff gelombang `8287c67..a4061bc`. Paket kursi `lane-makloon.diff` dibaca dalam
  beberapa putaran (layanan → router/registri → layar → uji). Kode di luar diff dibaca untuk pintu lama yang membaca data
  yang sama (disebut per temuan). `git status` pohon bersih sesudah tinjauan. Tidak ada commit, server, gate, atau skrip
  runtime.
- Probe di `/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/g6fin/probe-makloon/`
  (conftest memuat `backend/tests_mem/conftest.py` pohon ini). Dijalankan dari akar `wtRvG6`:
  `…/venv311/bin/python -m pytest <berkas> -n 0 -q -p no:cacheprovider -s`.
- Uji yang ada (bukan suite penuh), dijalankan sekali di pohon ini: G6-B T1–T7 + `test_G6_gabung_B_pihak` +
  `test_G6A_T6_rekon_wip` → **81 passed**; tetangga makloon (G2D_T10, G5B_T8, G5D_T5, G6A_T11, G6A_T5, MK0, MPT4a, MPT4b,
  PK28) → **71 passed**.

## 1. Putusan

**Siap dengan perbaikan.** Rekon MK-1 dan buku pembantu hutang per mitra tetap cocok di semua jalur G6-B yang berjalan
maju: selisih faktur naik/turun lewat tagihan kiriman, tutup langkah, susut, dan klaim. Itu terbukti oleh uji G6-B dan
probe PK4. Masalahnya ada di dua pintu yang tidak ikut disesuaikan dengan kiriman per kiriman:

1. **Batal SPK lalu retur/susut bahan** masih memakai nilai bahan bruto, padahal sebagian bahan sudah keluar dari WIP
   lewat kiriman per kiriman.
2. **Pemulihan saga kiriman sesudah gagal di tengah** membiarkan kemajuan kiriman yang gagal ditimpa atau diabaikan.

Keduanya memutus buku besar dari buku pembantu sebesar puluhan juta tanpa jejak di Posting Gagal. Keduanya juga ada di
balik sakelar `makloon.posting_kiriman_sebagian = per_kiriman`, yang bawaannya `ditahan`. Jadi tidak ada kerugian pada data
hari ini, tetapi sakelar itu tidak boleh dinyalakan sebelum keduanya diperbaiki.

## 2. Temuan

### Kekuatan (singkat)
- **Satu sumber angka.** Potret pembagian (`invoice_variance.split`, `tutup_kiriman`, `effect.susut_abnormal`) dipakai
  bersama oleh efek roll dan jurnal. Pengulangan dari Posting Gagal tepat sekali karena idempoten per `ref`/`source_id`,
  dan indeks `uq_je_source_active` menjaga dari jurnal kembar.
- **Rekon MK-1 tidak menghitung ulang.** `makloon_rekon_service` membaca pemilik angka (`buku_besar_wip`,
  `langkah_di_mitra`, `grir_by_po`). Sisa sen ikut ke "tak terhubung", jadi Σ bagian = saldo.
- **`bagi_nilai` R2** menaruh sisa sen pada porsi roll hidup. Buku besar = Σ perubahan nilai roll ±1 sen per roll, jauh
  di bawah toleransi Rp 1.
- **Klaim kiriman berversi `kiriman_n` + potret `kiriman_progress.hit` + CAS `lama_asli`.** Pengulangan GRN yang SAMA
  aman (U27/U29), dan dua kiriman berurutan cocok.
- **Selisih faktur berpihak mitra.** Probe PK4: baris 2-1100 `party_id` = mitra, `party_status` `ada`. Cek harian
  `hutang_usaha` tetap hijau dan per mitra tanpa beda, naik maupun turun. Rekon GR/IR dan WIP tidak bergeser.

### Critical
Tidak ada.

### Important

**I-1 · Batal SPK sesudah kiriman per kiriman: retur bahan dan susut/hilang bahan di mitra membalik nilai bahan BRUTO,
termasuk bagian yang sudah jadi roll kiriman.**

Lokasi:
- `backend/services/makloon_order_service.py:2565-2568` dan `:2614` (`_return_material_locked`: `remaining_value =
  material_value − Σ retur − Σ susut`).
- `backend/services/makloon_loss_service.py:110-112` (`_execute`, rumus sama) dan `:52-54` (`_issued_total`, dasar
  toleransi tanpa qty kiriman).
- Pintu masuk: `cancel_order` (`makloon_order_service.py:2289-2295`). Ia hanya menolak langkah `received`, sedangkan
  langkah ber-kiriman per kiriman masih `issued`.

Kenapa: `material_value` adalah nilai bahan saat DIKIRIM. Kiriman per kiriman mengeluarkan sebagian bahan dari WIP lewat
jurnal `subcon_receipt …:k<n>` (`steps.kiriman_material`). Rumus lama tidak mengurangkannya. Dengan mode `ditahan` rumus itu
benar, karena tidak ada bahan keluar sebelum penerimaan akhir. Peta dampak G6-B T5 melewatkan kedua pintu ini.

Skenario: mitra mengirim 2.000 dari 5.000 yd (f 0,4: benang Rp 16 jt jadi kain), lalu SPK dibatalkan dan sisa 600 kg
(Rp 24 jt) ditarik pulang atau dicatat hilang.

| Jalur | Yang terjadi | Akibat |
|---|---|---|
| **Retur** | Jurnal pembalik Dr 1-1300 / Cr 1-1350 **Rp 40 jt** untuk benang senilai Rp 24 jt | WIP SPK −16 jt, 1-1300 lebih Rp 16 jt dari Σ nilai roll |
| **Susut** | Nilai susut **Rp 40 jt** | Beban/klaim mitra 1-1260 lebih Rp 16 jt (mitra ditagih berlebih) |

Retur sebagian salah dengan faktor yang sama (Rp 40 jt × qty ÷ sisa qty).

Probe `probe-makloon/test_probe_mk_batal.py` — **2 failed** (merah):

| Probe | Hasil | Rekon WIP selisih |
|---|---|---|
| PK1 retur | `retur value 40000000.0`, nilai roll yang kembali `24000000.0`, jurnal pembalik 1-1350 `-40000000.0`, WIP SPK `-16000000.0` | 0 → −16.000.000 |
| PK2 susut | `susut value 40000000.0` (jurnal 1-1350 −40 jt), nilai roll yang hilang `24000000.0` | −16.000.000 → −32.000.000 |

Usul perbaikan:
- Nilai retur/susut diambil dari roll yang benar-benar bergerak (Σ `length_remaining × unit_cost` roll `subcon` langkah
  itu = buku pembantu WIP, cara yang sama dengan `_konsumsi`). Paling sedikit, kurangkan `steps.kiriman_material` di kedua
  rumus.
- `_issued_total` ikut menambah `Σ consumed_qty` kiriman.
- Tambah uji: per kiriman → batal → retur utuh, retur sebagian, dan susut, dengan asersi rekon MK-1 tetap.
- Catatan: memakai nilai roll juga menutup kelas pra-ada "roll diteruskan yang biayanya naik oleh selisih/tutup lalu SPK
  penerimanya dibatalkan".

**I-2 · Pemulihan saga kiriman per kiriman: sesudah kunci dilepas, kemajuan kiriman yang gagal ditimpa GRN kiriman lain
atau diabaikan penerimaan akhir/tutup langkah. Bahan yang sudah dipotong hilang dari buku pembantu tanpa jurnal.**

Lokasi:
- `backend/services/makloon_kiriman_service.py:249-260`: `if prog.get("grn_id") != grn["id"] …: prog = {…}` menimpa
  `kiriman_progress` milik GRN lain tanpa memeriksa efeknya (`consumed`/`bill_id`/`lots`).
- `backend/services/makloon_order_service.py:1709-1718` (`receive_step`; juga `tutup_langkah_kiriman` `:2063`): klaim
  hanya mensyaratkan `kiriman_n`, dan `kiriman_progress` yang tertinggal tidak diperiksa.
- `backend/routers/saga_locks.py:57-80`: `inspect_effects` mencari efek dengan kunci `id/number/…` SPK. Efek kiriman
  (mutasi `source_document = issue_ref`, jurnal `…:k<n>`, tagihan `receive_op_id = kiriman:<GRN>`) tidak terbaca.
  Akibatnya layar Kunci Saga melepas kunci TANPA peringatan "efek sudah terposting".

Pemicu: bukan hanya proses mati. Galat apa pun sesudah efek pertama memicu `mark_failed`, yang bisa dilepas admin
langsung. Contohnya 409 CAS bahan di tengah lingkaran roll, atau galat buat roll/QC. Pesan "tutup ulang GRN" tidak
ditegakkan server.

Skenario: GRN A 2.000 yd gagal sesudah 400 kg benang (Rp 16 jt) dipotong. Admin melepas kunci. Berikutnya:

| Jalur | Yang terjadi |
|---|---|
| **PK3** — GRN B 1.000 yd ditutup lebih dulu, lalu GRN A diulang | A dihitung ulang sebagai kiriman ke-2 dari sisa yang sudah terpotong, sehingga bahan dipotong dua kali. Σ bahan kiriman tercatat + sisa di mitra = Rp 24 jt dari Rp 40 jt. Rp 16 jt hilang dari buku pembantu, sedangkan 1-1350 tetap memuatnya |
| **PK3b** — penerimaan akhir 2.900 yd lebih dulu | Langkah `received` dengan 0 kiriman tercatat, `kiriman_progress` tertinggal. GRN A diulang → **409 "Langkah sudah tidak menunggu kiriman"** selamanya: kain 2.000 yd tidak pernah jadi stok dan Rp 16 jt tertinggal di 1-1350 |

Probe `probe-makloon/test_probe_mk_saga.py` — **2 failed** (merah):

| Probe | Hasil | WIP SPK jurnal | Rekon WIP selisih |
|---|---|---|---|
| PK3 | `Σ bahan kiriman tercatat 14400000.0`, sisa di mitra `9600000.0` | 25.600.000, pembantu 9.600.000 | 0 → +16.000.000 |
| PK3b | `kiriman tercatat 0`, `kiriman_progress tertinggal True`, `GRN A ulang: 409` | 16.000.000, sisa di mitra 0 | +16.000.000 lagi |

Bila kegagalan terjadi sesudah roll lahir, roll kiriman lama tertinggal sebagai stok bernilai tanpa jurnal. Ini kain
"kembar" yang bisa dijual. Kesimpulan ini hasil penalaran dari kode (`create_inbound_roll` dengan id `k<n>` baru), tidak
diprobe.

Usul perbaikan (kecil):
- `terima_per_kiriman`: bila `kiriman_progress.grn_id` ≠ GRN ini dan kemajuannya sudah berefek, tolak 409 tanpa tulisan:
  "Kiriman GRN X belum selesai — tutup ulang GRN X dulu".
- `receive_step`/`tutup_langkah_kiriman`: tolak bila langkah masih membawa `kiriman_progress`.
- `inspect_effects` untuk `makloon_orders`: tambahkan pencarian per `issue_ref` langkah, `source_id` berawalan id SPK, dan
  `vendor_bills.receive_op_id`.
- Tambah uji varian PK3/PK3b.

### Minor

**M-1 · INV-HOME-01: angka papan "Tagihan supplier menunggu ACC" ≠ daftar layar tujuannya**

Lokasi: `approval_backlog_service.py:145-149` vs `VendorBillsView.jsx:60` (tab "Menunggu Persetujuan" =
`GET /vendor-bills?status=pending_approval`).

- Papan menghitung tagihan jasa `awaiting_invoice` berpengajuan selisih. Tautan papan "Buka Tagihan Supplier →" membuka
  layar yang tidak memuatnya. Tautan per baris (R2/R3) benar dan membuka Order Makloon.
- Probe `test_probe_mk_papan.py` PK5 **failed** (merah): papan memuat `vb_g6bt2_…`, tab Menunggu Persetujuan memuat 0
  baris.
- Pendapat ketiga `backend/test_core_f6_approval_coverage_poc.py:104` (`RECOUNT["vendor_bill"] = {"status":
  "pending_approval"}`) tidak ikut diperbarui. POC itu sudah tertinggal sejak G4-C mengecualikan tagihan biaya, dan
  memerah begitu data punya pengajuan selisih.
- Usul: daftar `status=pending_approval` di server ikut memuat tagihan berpengajuan selisih menunggu (satu definisi dengan
  QUEUES, beri tombol "Buka Order Makloon"), atau pasang `QUEUE_PRESETS["vendor_bill"]` ke saringan yang setara. Lalu
  selaraskan `RECOUNT`.

**M-2 · Biaya jasa SPK dan skor mitra tidak memuat jasa kiriman per kiriman**

- `receive_step` menyimpan `steps[].tariff` = jasa bagian akhir saja (`makloon_order_service.py:1968`, kumulatif − jasa
  kiriman). `service_value` sudah total.
- Pembaca `tariff`:
  - `_recompute_status_and_costing` (`:2235`), yang menjadi kartu "Ongkos jasa" Order Makloon (`MakloonOrderDetailPanel.jsx:220`);
  - lencana "Ongkos" langkah (`:374`);
  - skor mitra `makloon_service.py:40` (`total_service_cost`).
- Langkah per kiriman jadi tampil dengan ongkos jasa terlalu kecil. Contoh T5: Rp 2,9 jt, bukan Rp 4,9 jt. Rincian
  biaya SPK juga tidak lagi berjumlah HPP hasil.
- Tanpa dampak buku besar.
- Usul: pembaca memakai `service_value − aux_cost`, atau simpan `tariff_total`.

**M-3 · Efek roll nilai penutup (tutup langkah) hanya dijalankan di dalam resep jurnal**

Lokasi: `posting_registry.py:239-246`.

- Selisih faktur dan susut menerapkan biaya roll segera. Tutup baru menerapkannya bila resep sampai ke situ. Bila jurnal
  yang lebih dulu di resep gagal (jasa tagihan akhir, terima akhir), biaya roll kiriman tertunda sampai Ulang. Roll yang
  terjual di sela itu memakai biaya lama, sedangkan jurnal tutup kemudian men-debit 1-1300 penuh, sehingga `stok_cocok`
  bergeser.
- Panel Posting Gagal menampilkan nominal `makloon_step_amount` (`posting_registry.py:174-176`). Untuk langkah tutup
  nilainya = nilai sisa (sering Rp 0), bukan nilai jurnal yang gagal.
- Tidak diprobe.
- Usul: terapkan `tutup_kiriman.per_roll` segera sesudah tulisan akhir `receive_step` (pola selisih/susut). Nominal panel
  dibaca dari jurnal yang kurang.

**M-4 · Konfirmasi "Setujui selisih" tidak menyebut potongan uang muka mitra (G5-B)**

- Konfirmasi menulis "Hutang ke mitra menjadi Rp net+PPN" (`MkoSelisihFakturPutus.jsx:55`). Padahal `_jalankan_cocok`
  langsung memotong uang muka mitra (`potong_saat_faktur`) bila PT mengaktifkannya.
- Prinsipnya sama dengan putusan lead G5 T5 M2 untuk Bayar/Asisten.
- Teks saja. Modal cocokkan lama juga diam soal ini (pra-ada).

**M-5 · Panel rekonsiliasi WIP (G6-A) menampilkan kode status SPK mentah**

- Kolom "Status" per SPK berisi `in_process` / `partially_received` / `cancelled` (`MakloonWipReconPanel.jsx:80`), bukan
  label Bahasa Indonesia (`mkoStatus`).

**M-6 · Butir lama G6-B yang masih terbuka di HEAD (pernah dicatat Minor, belum dikerjakan)**

- T2-M1: `_siapkan_selisih` → `preflight_entry` tanpa tangkapan. Akun selisih terpetakan tetapi nonaktif menghasilkan
  **500** (tanpa tulisan; tidak ada penangan global, `grep exception_handler` nihil).
- T2-M2: preflight bertanggal faktur, sedangkan jurnal bertanggal saat dicocokkan.
- T4 Minor: `approve_claim` menerapkan biaya roll susut di luar pintu tahan-gagal (`makloon_claim_service.py:289`).
- RR5: cadangan `lama_asli` untuk kemajuan lama. Tidak ada data nyata yang terkena.

## 3. Triage ledger

Untuk butir ber-label "Ruling", "Deferred", atau "Minor (deferred)" di `ledger-g6.md`, dan butir tertunda G6-B dari laporan
per tugas yang menyangkut kursi ini.

**Wajib sebelum gelombang ditutup:**

| Butir | Alasan |
|---|---|
| **I-1** (baru) | Perbaikan dua rumus. Kalau tidak, buku besar rusak begitu `per_kiriman` dinyalakan dan SPK dibatalkan |
| **I-2** (baru) | Penjaga kecil (409 + cek kemajuan). Hanya boleh ditunda ke G9 dengan syarat keras tertulis di tracker/H5: `per_kiriman` TIDAK dinyalakan untuk PT mana pun sebelum I-2 selesai. Saran: kerjakan sekarang bersama I-1 |

**Aman menyusul ke G9 pengerasan:**

| Butir ledger | Putusan |
|---|---|
| Ruling parkir M8-2 + N-1…N-5 (G5) | Aman G9. G6-B tidak memperburuk M8-2: `potong_saat_faktur` dipanggil dari tempat yang sama dan selisih hanya mengubah usulan. Pemakaian yatim terdeteksi cek harian G6-D (INV-SUB) |
| Ruling G6-B T3-I3 (sinyal penyetuju = baris papan `vendor_bill`, tanpa antrean baru) | Putusan sah. Akibat sampingnya M-1 (layar tujuan papan) aman G9 karena tautan baris benar |
| Ruling (e): "keluar" termasuk roll `consumed` lintas SPK → selisih faktur ke akun selisih, nilai penutup tutup ke HPP | Aman G9, tanpa kerugian permanen (penilaian di bawah tabel) |
| Ruling (f) sisa sen | Aman. Penyimpangan ±1 sen per roll per operasi, di bawah toleransi Rp 1. R2 justru memperbaikinya (buku besar = to_cents(Σ porsi hidup)) |
| Ruling (a)(ii) bagian terjual ke HPP; (c) tolak selisih memakai `vendor_bill.approve` | Bukan cacat |
| Deferred/pertanyaan G6-A: layar Hutang › GR/IR per PO masih menampilkan potongan `match_variance` sebagai "tak terhubung" | Aman G9 / keputusan pemilik PK-28. Butir tutup buku dan rekon MK-1 sudah memisahnya (`potongan_kontrabon`). Risikonya koreksi ganda manual, karena akun kontrol 2-1150 menolak jurnal manual secara bawaan |
| Catatan gabung G6 (akun kontrol G6-A T5 × G6-D T5) | Selesai. Satu daftar `control=` di registri. Dua pengaturan dengan makna berbeda (jurnal manual vs pihak wajib) itu sah |
| Ruling G6-D T3 (pembalik dikecualikan dari `tolak`) | Tidak ada jurnal makloon G6-B yang terkena. Jurnal G6-B baru tidak punya pembalik, dan `subcon_issue_reversal` tidak menyentuh akun pihak |
| Ruling stok_cocok disamarkan; ruling void per tagihan; ruling penyatuan batal bayar | Sudah dikerjakan. Tidak ada temuan di kursi ini |
| M-1…M-6 kursi ini | Aman G9 |

Penilaian ruling (e) — apakah kerugiannya lebih besar dari perkiraan:
- **Besarnya.** Untuk tutup, angkanya bisa jauh lebih besar dari "selisih faktur". Nilai penutup = sisa bahan (berasal
  dari f berbasis perkiraan; hasil 20 % di bawah perkiraan → sekitar 20 % bahan) + jasa lot. Untuk roll kiriman yang sudah
  dipakai SPK lain dan sudah diterima, seluruh bagiannya jatuh ke HPP sekarang, sedangkan hasil SPK pemakai kurang nilai
  sebesar itu sampai terjual.
- **Sifatnya.** Ini salah golongan dan salah waktu (laba periode berjalan lebih kecil, persediaan lebih kecil), bukan nilai
  yang hilang dari buku. Rekon MK-1 dan `stok_cocok` tetap cocok.
- **Lingkup.** Di dalam satu SPK hal ini mustahil, karena langkah berikut mensyaratkan langkah sebelumnya `received`.
- **Usul G9.** Timeline/`tutup_kiriman` menyebut nominal `out_amount` yang masuk HPP supaya Finance sadar. Silsilah biaya
  lintas SPK tetap di luar MK-2.

**Di luar kursi (tidak dinilai di sini):**
- Ruling G5 lain: jaminan di RK pemasok, pintu kas kecil, dua agen.
- G5 kas kecil N-1…N-4.
- G6-A M1–M3 (batal bayar) → kursi tutup.
- G6-C M1–M4 → kursi tutup.
- G6-D M1–M4 → kursi pihak.

## 4. Luar cakupan (pra-ada)

- **Tulisan dokumen SPK utuh menimpa tulisan bersamaan.**
  - `makloon_claim_service._save` = `replace_one` seluruh SPK (`:360`), dan `receive_step` `_tulisan_akhir_saga` `$set
    steps` dari potret (`makloon_order_service.py:2183-2196`). Kelas ini pra-ada, tetapi G6-B menambah penulis uang baru
    pada langkah `issued` (kiriman per kiriman) dan penanda `steps.$.gl_status` dari pencocokan faktur di SPK yang sama.
  - Contoh 1: klaim langkah 1 diputus saat kiriman langkah 2 sedang berjalan. Potret klaim bisa menghapus entri kiriman,
    atau melepas kunci kiriman sesudah efeknya terjadi.
  - Contoh 2: penerimaan akhir yang berjalan bersamaan dengan pencocokan faktur yang jurnal selisihnya gagal bisa
    mengembalikan `gl_status=failed` ke nilai potret, sehingga baris Posting Gagal hilang.
  - Tidak diprobe: database tiruan tidak menguji balapan.
  - Usul G9: klaim makloon memakai klaim saga + `$set` terarah pada langkahnya.
- **Tanggal jurnal faktur jasa vs potongan uang muka.** `post_subcon_service_invoice` bertanggal saat dicocokkan, sedangkan
  pemakaian uang muka mitra (`potong_saat_faktur` → `post_uang_muka_pemakaian`) bertanggal `invoice_date`. Bila tanggal
  faktur di bulan sebelumnya (masih terbuka), Dr 2-1100 jatuh sebulan sebelum Cr-nya, sehingga hutang per mitra di akhir
  bulan itu bersaldo debit. Asalnya MP-T4b × G5-B, dan G6-B tidak mengubahnya.
- **Visibilitas nominal lanjutan (sudah diparkir G9).** Rincian SPK `/api/makloon-orders/{id}` (belum terdaftar di
  registri) kini juga memuat nilai kiriman, selisih faktur, dan nilai penutup. Ini perluasan kecil di jalur yang memang
  sudah penuh nominal, jadi tidak dianggap memperburuk.

## Tidak dinilai (disisihkan, satu baris per butir)

- Logika layar selain teks/aliran keputusan: jest tidak dijalankan. Laporan pelaksana menyebut hijau.
- Benar-tidaknya angka gate runtime (`verify_home_kpi` terhadap server, POC F6): dilarang dijalankan. Hanya definisi
  `EXPECT`/`RECOUNT` yang dibandingkan.
- Kebijakan bisnis sakelar O9-4/O9-5 dan toleransi per PT (H5 / keputusan Finance).
- Perilaku bersamaan sungguhan (balapan) di MongoDB asli: mongomock tidak mendukungnya. Lihat butir pertama Luar cakupan.

## Probe (ringkas)

| Berkas | Isi | Hasil |
|---|---|---|
| `test_probe_mk_batal.py` | PK1 retur bahan sesudah batal; PK2 susut bahan sesudah batal | 2 failed (I-1) |
| `test_probe_mk_saga.py` | PK3 GRN lain sesudah lepas kunci; PK3b penerimaan akhir sesudah lepas kunci | 2 failed (I-2) |
| `test_probe_mk_pihak.py` | PK4 selisih faktur kiriman ±80.000: pihak di baris 2-1100, cek harian hutang per mitra, rekon GR/IR & WIP | 2 passed (fokus 3 aman) |
| `test_probe_mk_papan.py` | PK5 papan `vendor_bill` vs tab Menunggu Persetujuan | 1 failed (M-1) |
