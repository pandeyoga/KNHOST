# Rancangan — Greige keluar per yard: saran roll utuh, toleransi, cek muat C5 untuk kirim makloon

Status: rancangan untuk dikerjakan (GRG). Keputusan bisnis sudah diambil pemilik 16 Des 2026 dan tidak dibuka lagi di
sini. Sumbernya: `.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian B dan D.
Fakta kode dibaca di HEAD `db0c7fd7`. Pelaksana wajib membacanya ulang di HEAD saat mulai.

Topik paralel tidak dirancang di sini:
- retur QC dua tahap memegang `return_*`;
- BS kiloan memegang penerimaan hasil makloon (`makloon_order_service` bagian receive/output).

Rancangan ini hanya menyentuh sisi **kirim bahan (issue)**.

---

## 1. Maksud

Klien (Valery) bertanya:

> "permintaan supplier total 5000 yards, handheld 1 palet total 5500 … atau bisa gak dari erpnya auto detect each
> roll 150 yard total 5000yard yg mau diambil"

"Supplier" di sini adalah **mitra makloon** (pencelup, penenun) yang meminta bahan greige. Retur beli ke pemasok
bukan cakupan rancangan ini; itu wilayah topik retur.

Masalah hari ini:
1. Kirim bahan makloon (`POST /api/makloon-orders/{id}/issue`) punya dua jalur:
   - **jumlah**: FEFO, dan roll terakhir **dibelah** di data;
   - **pilih roll**: centang/pindai, tanpa bantuan menghitung kombinasi.

   Tidak ada jalur yang menyarankan **roll utuh** yang jumlahnya mendekati permintaan. Padahal greige tidak dipotong.
2. Selisih antara jumlah dikirim dan jumlah SPK hanya dicatat (`apply_issue_qty` → `issue_deviation`). Tidak ada
   batas dan tidak ada persetujuan.
3. Tidak ada cek muat handheld untuk kiriman makloon. Roll yang benar-benar naik truk bisa berbeda dengan roll yang
   tercatat keluar.

Keputusan pemilik (B):
- roll utuh terdekat ke target, greige tidak dipotong;
- toleransi ±3 % sebagai **pengaturan**; di luar toleransi → ditahan / perlu persetujuan pemegang izin;
- saran roll di dokumen kirim, lengkap nomor roll dan lokasi;
- cek muat C5: target vs ter-scan, roll di luar daftar = "kembalikan", hanya roll yang benar-benar dikirim yang
  tercatat keluar;
- **per roll saja, tanpa entitas palet**;
- roll tanpa panjang/tag tidak disarankan, diberi peringatan, tidak ditebak.

## 2. Sasaran, bukan sasaran, anti-sasaran

**Sasaran**

| # | Sasaran |
|---|---|
| S1 | ERP menyarankan kombinasi **roll utuh** paling dekat jumlah SPK langkah itu, di dalam toleransi bila mungkin, lengkap nomor roll, panjang, lot, rak, EPC |
| S2 | Toleransi kirim = pengaturan per PT `makloon.toleransi_kirim_pct` (bawaan 3). Kiriman dari gudang sendiri di luar batas ditolak, kecuali disetujui pemegang izin baru `makloon_order.approve_issue_deviation` |
| S3 | **Daftar kirim bahan** (dokumen baru per langkah SPK) menyimpan roll pilihan (saran + ubahan admin) dan menjadi dokumen cek muat |
| S4 | Jenis tugas C5 baru `outbound_makloon`: layar target vs ter-scan (jumlah & panjang), roll bukan daftar = merah "KEMBALIKAN", roll lemah = abu-abu "di sekitar" (aturan K-RFID-12 yang sama) |
| S5 | Kirim bahan dari daftar yang sudah dicek memakai **tepat** roll daftar yang terbaca perangkat. Roll daftar yang tidak terbaca tetap di gudang |
| S6 | APK C5 lama (0.2.0-lab) tetap jalan tanpa perubahan perilaku. Server tidak menaikkan `MIN_APP_VERSION` |

**Bukan sasaran**
- Entitas palet, label palet, atau "pindai satu palet = N roll". Keputusan pemilik: ditampung.
- Mengubah jumlah SPK dari layar kirim. Target = jumlah bahan langkah di SPK.
- Memotong roll untuk mencapai target.
- Mengubah logika keputusan gerbang U300 (`gate_evaluator`, `gate_txn_service`).
- Mewajibkan cek muat untuk semua kiriman makloon (§12 KP-4).
- Menutup jalur lama "jumlah" dan "pilih roll". Keduanya tetap ada; toleransi berlaku juga di sana (§6).
- Retur beli ke pemasok, BS kiloan, penerimaan hasil makloon.

**Anti-sasaran** (bila terjadi, tugas gagal)
- Roll yang tidak terbaca C5 tercatat "di mitra".
- Saran memasukkan roll yang panjangnya belum terverifikasi atau tanpa tag aktif.
- APK lama menampilkan galat, ubin kosong, atau kehilangan jenis tugas yang ada.
- Kiriman di luar toleransi lolos tanpa nama penyetuju dan alasan tercatat.
- Satu langkah SPK punya dua daftar kirim aktif.

## 3. Keadaan sekarang (HEAD `db0c7fd7`)

| Hal | Tempat | Isi |
|---|---|---|
| Kirim bahan | `makloon_order_service.issue_step` (:1085) | Langkah harus `pending`. Jalur roll: `makloon_issue_rolls.pick_rolls`, qty = Σ panjang, tidak dibelah. Jalur jumlah: `stock_bucket_service.issue_to_subcon` FEFO + belah. `apply_issue_qty` (:1153) menskalakan estimasi dan menulis `issue_deviation`. Terusan dari mitra (`forward_step` → `sent_from`) memakai jalur roll |
| Kelayakan roll | `makloon_issue_rolls.block_reason` (:47) | Satu aturan untuk layar & server: produk/PT/gudang/panjang>0/status `available`/tahanan QC/cadangan lain/perpindahan/perbaikan |
| Pindah roll utuh | `stock_bucket_service.move_specific_rolls` (:296) | CAS per roll, semua-atau-tidak |
| Cadangan makloon | `makloon_roll_lock` | Kunci per roll FIFO (`_fifo_key`), roll terakhir dikunci sebagian. Roll berkunci cadangan SPK ini boleh dikirim (`own_lock_ids`) |
| Cek muat SO | `loading_check_service` | Sesi `rfid_verify_sessions` kind `loading_check`. Roll asing kuat memblokir, lemah = "di sekitar" (`handheld_range`, K-RFID-12). Hasil mengikat |
| Handheld | `handheld_core.KINDS` (:34) | Delapan jenis. `handheld_tasks` daftar & snapshot, `handheld_sync` batch & selesai, `handheld_range` radio |
| APK lama | `HomeActivity`/`TaskListActivity` | Kode jenis tak dikenal dilewati (`TaskKind.of` → null). `RangeMode.of` hanya membaca baris jenisnya sendiri |
| Gerbang OUT | `gate_evaluator` (:328-343), `gate_txn_service` | Roll `subcon` ber-`bucket_ref` langkah MKO = dokumen keluar → hijau. Roll `available` = `NO_DOCUMENT` merah |
| Pengaturan makloon | `config_catalog_ops.py` sub-judul `makloon` | Sudah 14 kunci (batas KF-T4), jadi kunci baru butuh sub-judul baru |

## 4. Alur baru

```text
Admin (web, Order Makloon › langkah pending)
  └─ "Daftar kirim roll utuh" → ERP menyarankan roll (§5) → admin boleh mencentang/menambah
       ├─ "Kirim sekarang tanpa cek muat"  ─────────────────────────────┐
       └─ "Simpan daftar (cek muat di handheld)"                        │
            └─ C5 "Kirim makloon": Mulai sesi → pindai truk → layar target vs ter-scan
                 · roll daftar terbaca = hijau, dihitung ke total
                 · roll bukan daftar kuat = merah "KEMBALIKAN" (memblokir sampai dikembalikan & dikeluarkan beralasan)
                 · roll bukan daftar lemah = abu-abu "di sekitar" (tidak memblokir)
                 └─ Selesaikan → hasil cek muat di daftar (bersih/tidak; total terkirim vs batas)
                      └─ Admin (web) "Kirim bahan sesuai cek muat" ───────┤
                                                                         ▼
           issue_step(roll_ids = roll yang akan dikirim)  ← penjaga toleransi (§6)
             di dalam batas → terkirim · di luar batas → butuh persetujuan (daftar disetujui / admin berizin + alasan)
                                                                         ▼
                         roll → `subcon` · jurnal · surat jalan kirim bahan (alur lama)
                                                                         ▼
                         Gedung bergerbang: truk lewat gerbang OUT SESUDAH kiriman tercatat (aturan lama)
```

## 5. Saran roll utuh

### 5.1 Kandidat

Roll yang memenuhi semua syarat berikut:
- produk bahan langkah, PT SPK, gudang sumber yang dipilih;
- `status == "available"` dan `block_reason(...) is None` (aturan yang sama dengan validasi kirim);
- punya **tag RFID aktif**;
- `length_verified` tidak bernilai `False`;
- `unit` sama dengan satuan dasar produk;
- `length_remaining > 0,005`.

Roll yang tidak memenuhi syarat masuk **`tidak_disarankan`** dengan alasan persis berikut:

| Kode | Alasan di layar |
|---|---|
| `TANPA_TAG` | `tanpa tag RFID aktif — cetak atau tulis tag dulu` |
| `PANJANG_BELUM_TERVERIFIKASI` | `panjang belum terverifikasi — ukur dulu` |
| `PANJANG_KOSONG` | `panjang kosong — ukur dulu` |
| `SATUAN_BERBEDA` | `satuan roll {unit} berbeda dari satuan bahan {base}` |
| `TERTAHAN` | teks `block_reason` apa adanya (karantina, dipesan dokumen lain, perpindahan, …) |

Roll berstatus `consumed`, `delivered`, `returned_supplier`, atau `subcon` tidak ditampilkan sama sekali (sama dengan
`issue_candidates`). Panjang tidak pernah ditebak.

**Urutan preferensi** kandidat:
1. roll yang dikunci cadangan SPK ini (langkah 1, `own_lock_ids`);
2. lalu FIFO `makloon_roll_lock._fifo_key` (`received_date`/`created_at`, `created_at`, `roll_no`).

Urutan ini sama dengan kunci cadangan dan daftar pilih issue, jadi saran memakai roll yang memang dicadangkan.

### 5.2 Algoritma

Masukan:
- `T` = `step.input_qty` (satuan dasar), harus > 0. Bila ≤ 0 → 400 `JUMLAH_SPK_KOSONG`.
- `p` = toleransi berlaku (§6).
- Batas: `bawah = T·(1−p/100)`, `atas = T·(1+p/100)`.

Langkah:
1. Ambil paling banyak `MAKS_KANDIDAT = 400` kandidat teratas menurut preferensi. `kandidat_dibatasi = True` bila
   ada lebih.
2. **Grid**: `g = 0,01`. Selama `(atas + panjang_terbesar) / g > BIT_MAKS (200.000)`, kalikan `g` dengan 10.
   Bobot roll `w_i = max(1, round(panjang_i / g))`. Batas atas bitset `C = ceil(atas/g) + max(w)`.
3. **Subset-sum bitset**:
   - `R_0 = 1`;
   - `R_i = (R_{i−1} | (R_{i−1} << w_i)) & ((1 << (C+1)) − 1)`;
   - simpan semua `R_i`.

   Biaya: ≤ 400 geser bilangan bulat besar ≤ 200.000 bit (≈ 10 MB, puluhan milidetik).
4. **Jumlah terpilih**: `t = round(T/g)`. Untuk `d = 0, 1, 2, …`, periksa `t+d` lalu `t−d` (bukan 0). Bit pertama yang
   menyala di `R_N` menjadi `s`.
   - Hasilnya: **paling dekat target**.
   - Bila seri, pilih yang **≥ target**, supaya mitra mendapat sekurang-kurangnya permintaannya.
5. **Rekonstruksi** dari `i = N` turun ke 1:
   - bila bit `s` menyala di `R_{i−1}`, roll i dilewati;
   - bila tidak, roll i diambil dan `s −= w_i`.

   Roll paling tidak disukai dilewati lebih dulu, jadi dari semua kombinasi berjumlah sama yang dipilih adalah yang
   memakai roll **cadangan sendiri dan tertua** sebanyak mungkin.
6. **Nilai akhir dihitung dari panjang asli**, bukan grid: `total = Σ panjang`, `selisih = total − T`,
   `selisih_pct = selisih/T·100` (2 desimal). Ketelitian grid ≤ `g/2` per roll.
7. **Status**:
   - `pas` → `bawah ≤ total ≤ atas` (ε 0,005);
   - `stok_kurang` → Σ semua kandidat < `bawah` dan kandidat tidak dibatasi; saran = semua kandidat;
   - `tanpa_kandidat` → tidak ada kandidat;
   - `di_luar_toleransi` → selain itu.
8. **Tampilan**: urut `bin_code` lalu `roll_no` (rute ambil). Urutan pilihan tidak tampil.

Contoh hitung tangan (dipakai uji):
- T 600, p 3 → batas 582–618. Roll FIFO 250, 240, 180, 170, 130. Satu-satunya jumlah 600 = 250+180+170 → `pas`,
  selisih 0.
- T 500, p 3. Roll 260, 250, 245. Kandidat 495 (−5) dan 505 (+5) seri → pilih 505 = 260+245.
- T 300. Roll 150 (tertua), 150, 150 → dua roll **tertua**.

## 6. Toleransi kirim dan persetujuan

### 6.1 Pengaturan

| Kunci | Tipe | Bawaan | min–max | Lingkup | Izin ubah | Bertanggal |
|---|---|---|---|---|---|---|
| `makloon.toleransi_kirim_pct` | `pct` (satuan `%`, step 0,5) | **3** | 0–50 | `("global","entity")` | `("makloon","configure")` | `False` |

- Kelompok `pembelian`, sub-judul baru `makloon-kirim` "Makloon: kirim bahan", disisipkan sesudah `makloon-hasil`.
- Label: `Batas selisih kirim bahan tanpa persetujuan` (43 huruf).
- Help: `Selisih jumlah bahan yang dikirim ke mitra makloon dibanding jumlah di SPK. Di dalam batas kiriman langsung tercatat; di luar batas kiriman ditahan sampai disetujui pemegang izin. 0 = setiap selisih, sekecil apa pun, perlu persetujuan.`
- `risk="high"`, `requires_reason=True`, karena mengubah siapa yang boleh mengeluarkan barang.

**Menyimpang dari standar §2.1 (bawaan = perilaku hari ini) karena** pemilik memutus angka 3 % pada 16 Des 2026.
Perilaku hari ini setara "tanpa batas". PT yang belum siap bisa menaikkan angkanya.

Nilai dibaca **saat aksi**: saat saran, saat tampilan daftar, dan saat kirim. Persetujuan menyimpan potret angkanya
(D3). Bila pengaturan berubah sesudah daftar dibuat, batas di layar ikut angka baru. Persetujuan yang sudah ada tetap
sah untuk roll dan jumlah yang sama.

### 6.2 Penjaga di `issue_step`

Penjaga berlaku untuk **semua kiriman dari gudang sendiri**:
- jalur jumlah dengan satuan dokumen;
- jalur pilih roll;
- jalur daftar kirim.

Kiriman terusan dari mitra (`sent_from` terisi, `forward_step`) tidak dinilai. Di sana jumlah = hasil nyata langkah
sebelumnya.

| Keadaan | Hasil |
|---|---|
| `input_qty` SPK ≤ 0, atau qty kirim di dalam batas | Seperti hari ini. `issue_deviation` tetap dicatat bila ada selisih |
| Di luar batas + persetujuan daftar kirim untuk roll & qty yang sama | Lolos. `issue_deviation.persetujuan = {sumber: "daftar_kirim", oleh, alasan, pada, toleransi_pct, bawah, atas}` |
| Di luar batas + pelaku berizin `approve_issue_deviation` + alasan ≥ 5 huruf | Lolos. `persetujuan.sumber = "langsung"` |
| Selain itu | 409 `DI_LUAR_TOLERANSI`, tanpa tulisan apa pun (dicek sebelum klaim saga) |

Bentuk galat 409 `DI_LUAR_TOLERANSI`:
- `detail` = `{code, message, qty, rencana, bawah, atas, toleransi_pct, satuan, bisa_setujui}`;
- `message` = `Kiriman {qty} {satuan} selisih {±pct}% dari SPK {rencana} {satuan} — di luar toleransi {tol}% ({bawah}–{atas} {satuan}). Minta persetujuan pemegang izin "Setujui kirim bahan di luar toleransi".`;
- bila `bisa_setujui`, `message` ditambah ` Anda memegang izin itu: isi alasan selisih (min. 5 huruf) lalu kirim lagi.`

### 6.3 Izin baru

| Izin | Label (`ACTION_LABEL`) | Bawaan | Dipakai |
|---|---|---|---|
| `makloon_order.approve_issue_deviation` | `Setujui kirim bahan di luar toleransi` | admin, manager, finance | `POST …/issue-plan/approve`, penilaian `can_approve` di `POST …/issue` dan `POST …/issue-plan/issue`, tombol "Setujui selisih" dan kolom alasan di layar |

- Finance ikut karena K-FIN-01 (setara Manajer). Blok izin ditulis sesudah blok K-FIN-01, jadi Finance disebut
  eksplisit (pola LB-T1/PLB-T9).
- Aksi di luar kosakata baku karena `makloon_order.approve` akan terbaca "menyetujui SPK". Polanya mengikuti
  `approve_loss`.

## 7. Daftar kirim bahan

### 7.1 Koleksi `makloon_issue_plans` (awalan `mip_`)

```text
{id, nomor: "<mko_number>/L<seq>", mko_id, mko_number, step_seq, entity_id, warehouse_id, product_id, product_name,
 unit, makloon_id, makloon_name,
 rolls: [{roll_id, roll_no, epc, length, lot, bin_code, asal: "saran"|"tambahan"}],
 saran: {roll_ids, total_qty, status, dibuat_pada},          # potret saran asli (jejak "diubah dari saran")
 status: "draft"|"loading"|"checked"|"issued"|"cancelled",  aktif: true (dihapus saat issued/cancelled),
 rev: int, session_id, check: {…}|null, checks_riwayat: [≤ 20], approval: {…}|null,
 issued: {at, by, qty, roll_ids}|null, cancel: {at, by, alasan}|null,
 created_at, created_by, updated_at, history: [{at, event, by, note}] (≤ 100)}
```

- Target dan batas **tidak disimpan**. Keduanya dihitung saat dibaca dari `step.input_qty` dan pengaturan (§6.1).
- `check` dan `approval` menyimpan potret angka saat keputusan dibuat.
- **Unik**: satu daftar aktif per (`mko_id`, `step_seq`), lewat indeks unik wajib `uq_mip_active`
  `[(mko_id,1),(step_seq,1)]` parsial `{aktif: true}`.

### 7.2 Status

| Dari | Aksi | Ke |
|---|---|---|
| — | simpan | `draft` |
| `draft` / `checked` | C5 mulai sesi | `loading`. Dari `checked`: hasil lama ke `checks_riwayat`, `approval` dihapus |
| `loading` | C5 selesaikan | `checked` |
| `loading` | batalkan cek muat (web) | `draft` (sesi `cancelled`) |
| `draft` / `checked` / `loading` | ubah roll | Status tetap. `loading`: harapan sesi ikut berubah. `checked` → `draft` (hasil cek gugur). `approval` dihapus |
| `draft` / `checked` | kirim | `issued` |
| aktif | batalkan daftar | `cancelled` (sesi terbuka ikut `cancelled`) |
| aktif | **sinkron baca**: SPK batal atau langkah sudah bukan `pending` | `cancelled`, alasan `Langkah sudah dikirim lewat jalur lain / SPK dibatalkan` |

Validasi roll saat simpan memakai aturan yang sama dengan saran (§5.1):

| Kondisi | Galat |
|---|---|
| Tanpa tag | 400 `ROLL_TANPA_TAG` `Roll {no} belum bertag RFID aktif — cetak/tulis tag dulu (daftar kirim dicek dengan handheld).` |
| Panjang belum terverifikasi | 400 `PANJANG_BELUM_TERVERIFIKASI` `Roll {no} panjangnya belum terverifikasi — ukur dulu sebelum masuk daftar kirim.` |
| Satuan berbeda | 400 `SATUAN_ROLL_BERBEDA` |
| `block_reason` | Kode HTTP dan teks `block_reason`, `code: ROLL_TIDAK_BISA_DIKIRIM` |

Simpan ulang membawa `rev`. `rev` beda atau hilang padahal daftar aktif sudah ada → 409 `DAFTAR_KIRIM_BERUBAH`
`Daftar kirim langkah ini baru saja diubah orang lain — muat ulang.` Galat yang sama dipakai saat `DuplicateKeyError`.

**Roll tidak dikunci** oleh daftar (§12 KP-3). Saat kirim, `pick_rolls` dan CAS `move_specific_rolls` memvalidasi
ulang dengan aturan semua-atau-tidak. Galatnya menyebut nomor roll.

### 7.3 Kirim dari daftar

`POST …/issue-plan/issue`:

| Status | Syarat | Galat |
|---|---|---|
| `loading` | — | 409 `CEK_MUAT_BERJALAN` `Cek muat daftar ini masih berjalan di handheld — selesaikan atau batalkan dulu.` |
| `checked` | `result == "clean"`, atau `simulated` dengan `wms.rfid_simulation` PT menyala | 409 `CEK_MUAT_TIDAK_BERSIH` `Cek muat TIDAK BERSIH: {n} roll bukan daftar harus dikembalikan — ulangi cek muat.` · 409 `CEK_MUAT_SIMULASI` |
| `checked` | Roll yang dikirim = `check.shipped_roll_ids`, panjang & status sama dengan `check.manifest` | 409 `ROLL_BERUBAH_SESUDAH_CEK` `Roll {no} berubah sesudah cek muat — ulangi cek muat.` |
| `checked` | `shipped_roll_ids` tidak kosong. Urutan galat bila hasil tidak sah: `kembalikan` tidak kosong → `CEK_MUAT_TIDAK_BERSIH`; selain itu `shipped` kosong → `TIDAK_ADA_ROLL_TERBACA` | 409 `TIDAK_ADA_ROLL_TERBACA` |
| `draft` | Roll yang dikirim = semua roll daftar | — |

Lalu:
1. Panggil `issue_step(mko_id, seq, from_warehouse_id=plan.warehouse_id, roll_ids=…, actor_name,
   can_approve_deviation, deviation_reason, pre_approval=plan.approval)`.
2. Tandai daftar `issued` (CAS status).
3. **Lanjut aman**: bila `issue_step` menjawab 409 karena langkah sudah dikirim dan `issued_roll_ids` langkah sama
   dengan roll yang hendak dikirim, daftar ditandai `issued` (proses mati di antara dua tulisan). Kiriman tidak
   diulang.

Teks galat lain (persis):

| Kode | HTTP | Teks |
|---|---|---|
| `JUMLAH_SPK_KOSONG` | 400 | `Jumlah bahan langkah {seq} belum diisi — saran roll butuh jumlah SPK.` |
| `DAFTAR_KIRIM_TIDAK_ADA` | 404 | `Belum ada daftar kirim aktif untuk langkah ini.` |
| `LANGKAH_SUDAH_DIKIRIM` | 409 | `Langkah {seq} sudah dikirim atau selesai — daftar kirim tidak bisa diubah.` |
| `SATUAN_ROLL_BERBEDA` | 400 | `Roll {no} bersatuan {unit}, bahan memakai {base} — tidak bisa masuk daftar kirim.` |
| `CEK_MUAT_SIMULASI` | 409 | `Cek muat hanya berisi pindaian simulasi — ulangi dengan handheld.` |
| `TIDAK_ADA_ROLL_TERBACA` | 409 | `Tidak ada roll daftar yang terbaca di cek muat — tidak ada yang bisa dikirim.` |

`POST …/issue-plan/approve` (izin `approve_issue_deviation`, alasan wajib):
- hanya bila qty yang akan dikirim (`check.shipped_qty` atau total daftar) **di luar** batas; selain itu 409
  `PERSETUJUAN_TIDAK_PERLU` `Kiriman ini di dalam toleransi — tidak perlu persetujuan.`;
- menyimpan `approval = {by, by_id, at, alasan, qty, rencana, bawah, atas, toleransi_pct, selisih_pct, roll_ids,
  session_id}`;
- tidak ada kontrol dua orang (§12 KP-7).

### 7.4 Endpoint (router baru `backend/routers/makloon_daftar_kirim.py`, prefix `/api`)

| Metode & jalur | Izin |
|---|---|
| `GET /makloon-orders/{id}/steps/{seq}/roll-suggestion?warehouse_id=` | `makloon_order.view` |
| `GET /makloon-orders/{id}/steps/{seq}/issue-plan` → `{plan: …|null}` (sesudah sinkron, + progres sesi) | `makloon_order.view` |
| `POST /makloon-orders/{id}/steps/{seq}/issue-plan` `{warehouse_id, roll_ids[1..500], rev?}` | `makloon_order.issue` |
| `POST …/issue-plan/cancel` `{alasan}` | `makloon_order.issue` |
| `POST …/issue-plan/check/cancel` `{alasan}` | `makloon_order.issue` |
| `POST …/issue-plan/approve` `{alasan}` | `makloon_order.approve_issue_deviation` |
| `POST …/issue-plan/issue` `{alasan_selisih?}` (kunci idempotensi, `IDEMPOTENT_PATTERNS`) | `makloon_order.issue` |
| `POST /makloon-orders/{id}/issue` (lama) + `deviation_reason` opsional | `makloon_order.issue` (+ `can_approve` dari izin baru) |

Entitas selalu dari dokumen SPK (`assert_entity_access`, N1). Gudang yang dipilih diperiksa
`warehouse_scope_service.assert_usable`, seperti `/issue`.

## 8. Cek muat C5 untuk kirim makloon

### 8.1 Jenis tugas `outbound_makloon`

`KINDS["outbound_makloon"] = {"label": "Keluar · Makloon", "hint": "Cek muat kirim bahan ke mitra makloon",
"perm": ("wms","update"), "complete": True, "order": 9}`. Izinnya sama dengan cek muat SO, karena tugas ini hanya
merekam bukti. Kirim tetap dari web dengan `makloon_order.issue`.

- **Dokumen** = daftar kirim (`doc_id = plan.id`).
- **Daftar tugas**:
  - isi: daftar `draft`/`loading`/`checked` di gudang perangkat ∩ lokasi pengguna dan PT pengguna;
  - `number` = `nomor`; `title` = `{mitra} · {produk}`;
  - `subtitle` = `{n} roll · target {T} {unit} (±{p}%)`;
  - status label: `Siap muat` / `Sedang dicek` / `Sudah dicek · tunggu kirim di ERP`;
  - `counts_as_task` hanya untuk `draft`/`loading`.
- **Snapshot** (`expected`):
  - baris = harapan sesi (atau roll daftar bila sesi belum mulai, `needs_start`), masing-masing dengan `qty`, `unit`,
    `lot`, `bin_code`;
  - `labels_allowed: false`;
  - blok baru `makloon: {target_qty, unit, toleransi_pct, batas_bawah, batas_atas, mitra, mko_number, step_seq,
    plan_status, gerbang_out, last_check}`;
  - `gerbang_out` = `loading_check_service.gate_out_state(gudang)["configured"]`.
- **Sesi**:
  - `rfid_verify_sessions` kind baru `makloon_loading` `{plan_id, mko_id, mko_number, step_seq, owner_entity_id,
    warehouse_id, expected[{epc, roll_id, roll_no, sku, product_name}], untagged[], …}`;
  - pindai lewat `rfid_print_service.scan_session` (generik per kind);
  - radio lewat `handheld_range` (preset, asing kuat/lemah, dikeluarkan beralasan, ditolak). `LOADING_KINDS` diperluas.
  - Alasan "removed" tampil di C5 sebagai "Sudah dikembalikan / dikeluarkan dari truk". Kodenya sama dengan SO,
    jadi server tidak berubah.
- **Selesai**:
  - harapan dihitung ulang dari roll daftar (tag aktif saat itu);
  - bukti = `proof_epcs` (perangkat). Pindaian `manual` bukan bukti; `simulated` → hasil `simulated`;
  - `kembalikan` = asing kuat yang tidak dikeluarkan + pengecualian yang ditolak ERP (aturan DS-FR4 yang sama);
  - `result` = `evidence_result(clean)`, dengan `clean` = tidak ada `kembalikan`, tidak meluap, dan ≥ 1 roll daftar
    terbaca;
  - roll daftar yang tidak terbaca masuk `tidak_dimuat` dan **tidak** membuat hasil kotor; roll itu hanya tidak ikut
    terkirim;
  - `check = {session_id, result, shipped_roll_ids, shipped_qty, shipped_count, tidak_dimuat[], kembalikan[],
    excluded_count, nearby_count, manifest[{roll_id,length}], dalam_toleransi, selisih_qty, selisih_pct, checked_at,
    checked_by, device}`;
  - jawaban C5 menambah blok `makloon: {shipped_qty, shipped_count, dalam_toleransi, selisih_pct, kembalikan_count}`.
- **Bawaan radio**: profil `rfid.range.outbound_makloon` = baris muat (near 8 / normal 10 / far 14, preset `near`,
  `strong_rssi_dbm` −60), sama dengan `outbound_so` (K-RFID-13: cek muat ±2 m). Admin menyetelnya di layar "Radio C5".
- **Sinyal seketika**: rute `/api/makloon-orders/...` otomatis bertopik `makloon-orders`. Baris `IMPACT` baru
  menambahkan `makloon-orders` ke rute `/api/handheld/`, supaya panel daftar di web berubah saat C5 mengirim. C5
  berlangganan `makloon-orders`.

### 8.2 Layar C5

Jenis baru `OUTBOUND_MAKLOON` (alur BULK, butuh Selesaikan, tidak memutasi saat kirim). Ubin: "Kirim makloon", ikon
truk. Kartu cara pakai: `Di web: Order Makloon › Daftar kirim. 1. Pilih daftar, tekan Mulai sesi, pindai semua roll di truk. 2. Roll MERAH = bukan daftar: KEMBALIKAN ke rak, lalu keluarkan dengan alasan. 3. Selesaikan. Hanya roll daftar yang terbaca yang dicatat keluar — admin menekan Kirim bahan di ERP.`

- **Kartu target** di atas penghitung. Contoh: `Terpindai 4.980 / 5.000 yard · 32 roll · batas 4.850–5.150`, dengan
  warna:
  - abu-abu = kurang dari batas bawah;
  - hijau = di dalam batas;
  - merah = di atas batas atas.

  Total = Σ `qty` baris daftar yang terbaca (lokal) atau sudah `done` (server).
- Baris asing kuat: `Bukan daftar kirim · KEMBALIKAN ke rak`. Lemah: aturan abu-abu "di sekitar" yang ada.
- Hasil:
  - bersih: `Cek muat BERSIH — {n} roll · {qty} {unit}. Admin menekan Kirim bahan di ERP.` Bila `gerbang_out`, tambah
    `Truk lewat gerbang SESUDAH kiriman tercatat di ERP.`;
  - tidak bersih: `Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat.`

Logika yang bisa diuji di host ada di kelas inti baru `core/LoadTarget.java`. `ScanActivity.java` (1.509 baris) hanya
mendapat kait.

## 9. Dampak gerbang OUT

**Logika keputusan gerbang tidak berubah.** Akibat untuk kiriman makloon:

| Kejadian | Hasil gerbang (aturan lama) |
|---|---|
| Roll terkirim (status `subcon`, `bucket_ref` langkah MKO) lewat | Hijau `MOVEMENT_OUT` |
| Roll "kembalikan" atau roll daftar yang tidak dimuat ikut lewat (masih `available`) | Merah `NO_DOCUMENT` = pelanggaran nyata (K-RFID-09) |
| Truk lewat **sebelum** admin menekan Kirim bahan | Semua roll merah `NO_DOCUMENT`. SOP: kiriman dicatat dulu. C5 mengingatkan bila gedung bergerbang |

Cek muat makloon tidak menggantikan gerbang. Di gedung bergerbang, cek muat adalah bukti tambahan sebelum dokumen
terbit. Gerbang tetap memvalidasi per trip sesudahnya (K-GDG-02).

## 10. Layar web

Di kartu langkah `pending` (izin `makloon_order.issue`), komponen slot baru `MkoDaftarKirimSlot` dipasang dengan satu
baris di `MakloonOrderDetailPanel.jsx` (489 baris, batas 500).

**Tombol** `Daftar kirim roll utuh` membuka pop-up baku `FormModal` `MkoDaftarKirimModal`:
- **Isian**: gudang sumber (opsi = stok per gudang).
- **Ringkasan**: `Target SPK {T} {unit} · batas {bawah}–{atas} ({p}%) · terpilih {n} roll = {total} {unit} (selisih {±x} {unit} / {±p}%)`.
- **Cip status**:
  - `Di dalam toleransi`;
  - `Di luar toleransi — perlu persetujuan`;
  - `Stok kurang`;
  - `Tidak ada roll yang bisa disarankan`.
- **Tabel roll**: centang, nomor roll, panjang, lot, rak. Total dihitung ulang di layar saat dicentang.
- **Tambah roll**: lewat `MkoIssueRollPicker` yang ada (pindai/centang roll lain).
- **Kotak peringatan** `Tidak disarankan ({n})` dengan alasan per roll (§5.1).
- **Tombol**:
  - `Simpan daftar (cek muat di handheld)`;
  - `Kirim sekarang tanpa cek muat`. Konfirmasi menyebut jumlah roll, qty, produk, mitra. Bila di luar toleransi dan
    pengguna berizin, kolom alasan muncul.

**Panel** `MkoDaftarKirimPanel`:
- isi: nomor daftar, status, progres sesi (`{matched}/{expected}` saat `loading`), hasil cek (bersih/tidak,
  `kembalikan`, `tidak dimuat`, total vs batas), persetujuan (siapa, alasan);
- tombol menurut status dan izin: `Kirim bahan sesuai cek muat` / `Kirim bahan sesuai daftar`, `Setujui selisih`,
  `Batalkan cek muat`, `Ubah daftar`, `Batalkan daftar`;
- mendengar `useLive(["makloon-orders"])`.

Pop-up Issue lama (`IssueModal`) mendapat kolom `Alasan selisih (wajib bila kiriman di luar toleransi)`, hanya untuk
pemegang izin. Galat ditampilkan lewat `apiErrorText`, karena `detail` kini bisa berupa objek.

Layar "Radio C5" (`handheldRadioProfile.js`) mendapat baris `["outbound_makloon", "Cek muat makloon"]` dan baris
bawaan yang sama.

## 11. Kompatibilitas, migrasi, indeks produksi

| Hal | Rancangan aman |
|---|---|
| APK 0.2.0-lab | Kode `outbound_makloon` di `kinds` (`/device/config`, `/me`, `/tasks/summary`) dilewati APK lama (sudah terbukti dari kode). Baris profil `range.outbound_makloon` diabaikan. Endpoint batch/complete jenis lama tidak berubah. `MIN_APP_VERSION` tetap `"0.1.0"`. Ada uji regresi |
| APK baru | `versionName '0.3.0-lab'`, `versionCode 3`. Bekerja dengan server lama? Tidak perlu: server dirilis lebih dulu |
| Profil perangkat tersimpan | `profile_of` = gabung dalam dengan bawaan, jadi baris baru muncul sendiri tanpa migrasi |
| Izin | Pasangan baru masuk instalasi lama sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`) |
| Pengaturan | Dibaca dari registri (bawaan 3), tanpa tulisan DB |
| Koleksi baru | `makloon_issue_plans`: indeks kinerja `[(entity_id,1),(status,1),(warehouse_id,1)]`, `[(mko_id,1),(step_seq,1)]`, indeks `id` unik-parsial. Indeks unik wajib `uq_mip_active` dibuat di koleksi kosong, jadi tidak ada data kembar yang bisa menggagalkan start. Mode `enforce` aman |
| Dokumen lama | Langkah SPK dan sesi verifikasi lama tidak diubah. Field baru (`issue_deviation.persetujuan`, kind `makloon_loading`) hanya untuk tulisan baru |
| Perilaku berubah sejak rilis | Kiriman bahan dari gudang dengan selisih > 3 % dari SPK kini butuh persetujuan. Diumumkan di laporan hasil sebagai langkah pemilik |

## 12. Keputusan perancang (apa — alasan — biaya bila salah)

| # | Keputusan | Alasan | Biaya bila salah |
|---|---|---|---|
| KP-1 | Target = `step.input_qty` SPK, tidak bisa diketik di layar kirim | Mencegah toleransi dilangkahi dengan mengubah target. Permintaan mitra = SPK | Bila mitra sering minta jumlah lain: tiap kiriman butuh persetujuan. Perbaikannya fitur ubah jumlah SPK (unit terpisah) |
| KP-2 | Subset-sum bitset, grid adaptif ≤ 200.000 bit, ≤ 400 kandidat, paling dekat target, seri → ≥ target, lalu cadangan sendiri → FIFO | Tepat (bukan rakus), cepat di Python murni, deterministik untuk uji. FIFO = urutan cadangan & issue yang ada | Grid kasar (target > 20.000 satuan) bisa meleset ≤ `g/2` per roll dari optimum. Kandidat > 400 hanya dari yang tertua. Hanya memengaruhi saran; admin bisa mengubah |
| KP-3 | Daftar kirim **tidak mengunci** roll | Kunci baru = skema kedua di samping `length_reservations` (FIX-9 melarang). Greige jarang dipesan SO (`catalog.sales_hidden_stages` bawaan menyembunyikan greige). Cadangan SPK sendiri sudah melindungi sebagian besar roll | Roll daftar diambil dokumen lain sebelum kirim → kirim 409 menyebut nomornya, padahal roll mungkin sudah di truk. Bongkar 1 roll, ubah daftar. Bila sering: pindahkan kunci cadangan SPK ke roll daftar (perluasan `makloon_roll_lock`, unit terpisah) |
| KP-4 | Cek muat makloon **opsional**. Bila dijalankan, hasilnya mengikat. `loading_check_policy` gudang tidak diterapkan ke makloon | Aturan baru = paling tidak membatasi. Jalur lama tidak ditutup (bukan sasaran), jadi mewajibkan cek muat hanya di jalur baru tidak menutup apa pun | Gedung tanpa gerbang bisa mencatat roll yang tidak dimuat bila admin memilih "kirim tanpa cek muat". Perbaikan: satu penjaga yang membaca `loading_check_policy` di `issue_step` |
| KP-5 | Toleransi berlaku untuk **semua kiriman dari gudang sendiri** (jumlah, pilih roll, daftar). Terusan mitra dikecualikan | Kalimat pemilik "sekarang ERP hanya memberi catatan selisih" merujuk catatan `issue_deviation` yang lahir dari ketiga jalur | Kiriman parsial (ACC-34) > 3 % kini butuh persetujuan admin/manajer/finance. Bila terlalu ketat: naikkan pengaturan per PT |
| KP-6 | Jalur "jumlah" (membelah roll) **tidak ditutup** untuk greige. Layar menawarkan "Daftar kirim roll utuh" di sampingnya | Menutupnya mengubah 6+ alur yang diuji (G2F, MK0, MPT2, seed) dan data latihan. Keputusan pemilik menyangkut saran | Greige masih bisa terbelah di data bila admin memilih jalur jumlah. Perbaikan: pengaturan `makloon.kirim_roll_utuh_tahap` (list tahap, unit terpisah) |
| KP-7 | Persetujuan selisih = satu orang (pemegang izin), tanpa `dual_control` | Bawaan standar §2.3 = satu orang. Aksi ini tidak berakibat uang langsung | Penyetuju bisa menyetujui daftar buatannya sendiri. Perbaikan: tambah `kontrol.makloon_selisih_kirim.*` + `potret_keputusan` |
| KP-8 | Roll tanpa tag aktif tidak bisa masuk daftar kirim (bukan hanya tidak disarankan). Tidak ada pengecualian label di cek muat makloon | Daftar kirim = dokumen cek muat RFID. Pengecualian label membuka "manual bukan bukti" (K-B3b-02). Tag bisa ditulis C5 di tempat | Roll tanpa tag harus ditag dulu atau dikirim lewat jalur lama "pilih roll" |
| KP-9 | Satu daftar aktif per langkah, simpan ulang wajib `rev` | Mencegah dua admin saling menimpa diam-diam | Klik ganda dari pop-up basi → 409 yang meminta muat ulang |
| KP-10 | Hasil cek muat: roll daftar yang tidak terbaca = "tidak dimuat" (tidak mengotori hasil). Roll asing kuat = kotor | Keputusan pemilik: hanya yang benar-benar dikirim yang tercatat. Kekurangan tercermin di total vs toleransi | Operator lupa memindai 1 roll yang sebenarnya di truk → roll itu tetap `available`, lalu gerbang OUT (bila ada) memerahkannya. Di gedung tanpa gerbang: selisih fisik ditemukan saat opname |
| KP-11 | Batas toleransi dihitung saat dibaca. Hanya persetujuan & hasil cek yang dipotret | Satu aturan berlaku (penjaga `issue_step` membaca nilai saat ini) | Bila pengaturan diturunkan sesudah persetujuan: persetujuan tetap sah untuk roll yang sama (disengaja) |
| KP-12 | Jenis tugas memakai izin `wms.update` | Sama dengan cek muat SO; tugas hanya merekam bukti | Operator gudang tanpa `makloon_order.view` melihat nama mitra & produk di C5 (bukan nominal) |

## 13. Risiko

1. **Penjaga toleransi mengubah jalur kirim yang sudah dipakai** sejak hari rilis (KP-5). Kiriman parsial > 3 % yang
   kemarin lolos kini 409 bagi petugas tanpa izin. Mitigasi:
   - pesan menuntun;
   - penyetuju bawaan admin/manajer/finance;
   - pengaturan per PT;
   - diumumkan di laporan hasil.
2. **Kait di `ScanActivity.java` tanpa alat fisik**. Regresi cek muat SO di APK baru hanya terlihat di perangkat.
   Mitigasi:
   - logika di `core/` diuji host;
   - build + lint;
   - uji alat pemilik mencakup SO **dan** makloon;
   - APK lama tetap bisa dipasang ulang.
3. **Daftar tanpa kunci roll** (KP-3). Kirim bisa gagal sesudah truk dimuat. Mitigasi: galat menyebut nomor roll,
   semua-atau-tidak, preferensi roll cadangan sendiri.
4. **Berkas bersama dengan topik BS** (`makloon_order_service.py`, `routers/makloon_orders.py`,
   `schemas_makloon.py`). Perubahan GRG dibatasi pada tanda tangan `issue_step`, dua blok kait, satu field skema, dan
   dua argumen router. Rebase sebelum merge.

## 14. Uji

**Backend** (`backend/tests_mem`):
- algoritma (hitung tangan §5.2);
- toleransi per PT & izin (peran Tanpa Acuan / Manajer Kosong);
- daftar kirim (simpan, ganti, rev, batal, setujui, kirim, lanjut aman, sinkron);
- cek muat (asing kuat/lemah/dikeluarkan, tidak dimuat, simulasi, roll berubah);
- handheld (jenis baru + regresi jenis lama + `min_app_version`).

**Web**: jest `--maxWorkers=1`.

**C5**: `test-host.ps1` (kelas inti baru) dan `build-debug.ps1 -Lint`.

**Langkah pemilik** (perangkat fisik tidak tersedia bagi pelaksana):
1. Pasang APK 0.3.0-lab.
2. Isi "Radio C5" baris Cek muat makloon.
3. Uji muat nyata ±5 roll greige + roll asing dekat/jauh.
4. Kirim di ERP.
5. Di gedung bergerbang: lewat gerbang OUT hijau.
6. Ulangi cek muat SO untuk regresi.
