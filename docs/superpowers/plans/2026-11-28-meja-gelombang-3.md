# Meja gelombang 3 — Meja Saya, Gudang, MD, Sample, Cutting di tempat — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Setiap baris Meja Saya, Meja Gudang, Meja MD, Meja Sample, dan Meja Cutting membuka pop-up berisi rincian
dokumen yang benar. Keputusan yang bisa diambil di tempat (setujui/tolak, buat pengiriman, tugaskan SPK, kerjakan
desain/sample, setujui PR) selesai tanpa pindah layar.

**Architecture:** Gelombang 2 sudah menyediakan registri pratinjau dokumen (`docType → muat + isi`, `frontend/src/features/documents/preview/`)
dan pemetaan meja `DESK_DOC_OF` (`frontend/src/features/desks/deskPanels.js`). Gelombang 3 menambah:
- sepuluh docType baru (pratinjau ringkas hanya-baca);
- satu sumber penukaran aksi untuk tiga meja `RoleDesk`, berkas baru `frontend/src/features/desks/roleDeskActions.js` (pola `sales_admin/deskRowActions.js`);
- pemasangan dialog/panel yang sudah ada di meja.

Pop-up meja tetap satu dalam satu waktu: `DeskRowDetail` menutup dirinya dulu sebelum aksi membuka dialognya
(`DeskRowDetail.jsx:22`).

**Tech Stack:** React 18 + Tailwind (token `text-fs-*`, warna `kn-*`), axios, Jest + RTL (`frontend/src/features/__tests__/`); FastAPI + pytest `backend/tests_mem`.

**Spec:** `docs/superpowers/specs/2026-11-25-meja-kerja-di-tempat-design.md` (disetujui pemilik 25 Nov) — §5.3, §5.5,
§5.7 (baris Meja Saya, Gudang, MD, Sample), §6 gelombang 3.

**Bahan lain:**
- Keputusan pelaksanaan gelombang 2: `docs/superpowers/plans/2026-11-25-meja-gelombang-2-hasil.md` §4. Pratinjau baru
  ringkas, bukan panel lama; satu pop-up dalam satu waktu; "Buka layar penuh" hanya bila ada layar tujuan baku.
- Inventaris faktual kode HEAD `1acef0a`: `inventaris.md` di ruang kerja SDD (disalin pengendali dari
  `scratchpad/mg3_inventaris.md`). Rujukan §-nya dipakai di bawah: §1 infrastruktur, §2 per meja, §3 komponen, §4
  endpoint baca, §5 Meja Sample, §7 pola uji, §8 penjaga, §9 tabel celah.

## Global Constraints

- **Bahasa dan berkas:** Bahasa Indonesia untuk UI, komentar, dan pesan commit. Line ending LF.
- **Pop-up:**
  - hanya `DetailModal` / `FormModal` / `ConfirmModal` (`askConfirm`/`askReason`);
  - tidak memakai `DetailPopup` di berkas baru;
  - tidak ada `alert/confirm/prompt`, tidak ada `keydown/Escape` sendiri;
  - tidak boleh ada dua overlay bertumpuk dari meja.
- **Endpoint:**
  - aksi di tempat memakai endpoint dan pemeriksaan yang sama dengan layar asalnya; **tidak ada endpoint baru untuk aksi yang sudah ada**;
  - isi pratinjau memakai endpoint baca yang sudah ada (inventaris §4);
  - satu-satunya endpoint baca baru: `GET /api/sample-orders/{order_id}` (Tugas 3).
- **Izin:**
  - wewenang dari izin (`can(perms, resource, action)`), bukan nama peran;
  - aksi ditukar ke "di tempat" hanya bila pengguna memegang izin yang sama dengan pemeriksaan server (alamat server ditulis di komentar);
  - tanpa izin, baris tidak diubah (navigasi lama).
- **Huruf:**
  - hanya `text-fs-12/13/14/16/20`, minimal 12 px;
  - judul kartu 14/600; nomor dokumen 13/600; nama pihak 13/400; nilai 13/600; lencana & umur 12/500; label kolom 12/600 tanpa huruf besar;
  - maksimal dua unsur semi-tebal per baris.
- **Berkas BARU:** nol `text-[Npx]`, nol hex mentah, nol `<button>` bergaya sendiri (pakai `primary-button`/`secondary-button`/`link-button`/`icon-button`), nol `|| x.id` sebagai label.
- **Berkas lama yang disentuh:** hitungan ratchet (`verify_ui_standard.py`) tidak boleh naik.
- **Pratinjau:**
  - struktur `{ label, perm:[resource,action], load(id,{entityId}), Body({doc,push,canPush,currentUser}), full(doc)→link|null }` (`docPreviewRegistry.js:1-17`);
  - Body memakai `PreviewFacts`/`PreviewLines`/`PreviewTotals` (`previewParts.jsx`);
  - `full` = `null` bila tidak ada layar tujuan baku untuk satu dokumen itu;
  - status dokumen memakai label baku `utils/docStatus.js` (tambah kunci yang belum ada, jangan tampilkan kode mentah).
- **Aksi yang masih pindah layar:** tombolnya bertanda ikon `ExternalLink` (pola `DeskRowDetail`), dan alasannya dicatat di laporan tugas. Jejak Dokumen tetap tersedia dari pop-up.
- **Uji hemat:** uji terarah selama bekerja (jest `--maxWorkers=1` di worktree, pytest `-n 0`); suite penuh + gate sekali di Tugas 7.
- **Larangan:**
  - jangan sentuh `deploy/`, `.env`, `memory/GATE_RECEIPT.*`, `frontend/yarn.lock`, arsip `docs/reviews/*/`;
  - jangan commit `.superpowers/` atau symlink `node_modules`;
  - jangan push.

## Review Focus

1. **Pengguna yang tidak memegang izin memutuskan.** Contoh: manajer dengan `order.view` tanpa `order.approve`.
   - Harapan: baris tetap memakai aksi lama "Putuskan" (pindah layar). Tidak ada tombol yang berujung 403.
   - Uji: Tugas 4.
2. **Dokumen sudah diputuskan orang lain** di antara muat meja dan klik (server 400/409).
   - Harapan: pesan server tampil di dialog, lalu meja dimuat ulang. Tidak ada keputusan ganda.
   - Uji: Tugas 4 dan Tugas 5 (transfer).
3. **Persetujuan SO yang tahapnya bukan milik pengguna.** Server tidak mengirim `approval_id` untuk baris itu.
   - Harapan: baris jatuh ke navigasi lama, bukan dialog yang gagal.
   - Uji: Tugas 4, pytest + jest.
4. **Peran Sample tanpa `order.view`** membuka pratinjau pesanan sample.
   - Harapan: memakai `GET /sample-orders/{id}` (`sample_order.view`); pesanan PT lain yang tidak diizinkan → 404/403, ditampilkan `ErrorNotice`.
   - Uji: Tugas 3.
5. **Mode "Semua PT".** Baris dari PT lain membuka pratinjau dengan `entityId` baris (pola `rememberDocEntities`), dan
   aksi di tempat mengenai PT dokumen itu.
   - Uji: Tugas 1 (satu docType mewakili) dan Tugas 4.
6. **Pusat Persetujuan sesudah `ApprovalDecisionModal` dipindah ke `DetailModal`.** Urutan antrean (`queuePos`/`queueTotal`),
   Esc/klik latar menutup, dan keputusan tetap memuat ulang kotak masuk.
   - Uji: Tugas 4 (jest `ApprovalInbox` yang sudah ada tetap lulus, plus satu uji baru).

## Urutan & kesejajaran

- **Gelombang A (sejajar, empat worktree):** Tugas 1 ∥ 2 ∥ 3 ∥ 4.
  - Tugas 1–3 sama-sama menambah entri di `docLoaders.js`, `docPreviewRegistry.js`, `deskPanels.js`. Ketiganya hanya
    menambah (urut abjad di dalam blok); pengendali menyatukan saat gabung.
- **Gelombang B (sejajar, sesudah Tugas 4 digabung):** Tugas 5 ∥ 6. Keduanya menambah cabang di `roleDeskActions.js` dan
  penangan di `RoleDesk.jsx`, juga hanya menambah.
- **Tugas 7:** pohon akhir.
- **Jalur uang:** tidak ada di paket ini; tidak ada jurnal baru. Persetujuan transfer antar-PT memicu jurnal antar-PT yang
  sudah ada lewat endpoint yang sama. Karena itu tidak ada tinjauan per tugas (perintah pemilik 27 Nov); cukup tinjauan
  seluruh cabang di akhir.

---

### Task 1: Pratinjau persetujuan & gudang — harga khusus, retur pembelian, opname, transfer, SPK inspeksi

**Files:**
- Modify: `frontend/src/features/documents/preview/docLoaders.js`, `docPreviewRegistry.js`
- Create: `frontend/src/features/documents/preview/bodies/PriceApprovalPreview.jsx`, `PurchaseReturnPreview.jsx`,
  `CycleCountPreview.jsx`, `WarehouseTransferPreview.jsx`, `InspectionPreview.jsx`
- Modify: `frontend/src/features/desks/deskPanels.js` (`DESK_DOC_OF`)
- Modify: `frontend/src/utils/docStatus.js` (label status yang belum ada saja)
- Test: `frontend/src/features/__tests__/mejaG3PratinjauGudang.test.js`

**Interfaces:**
- Produces docType (kunci registri = `ref_type` baris meja):

| docType | GET (inventaris §4) | perm | Isi ringkas | `full` |
|---|---|---|---|---|
| `price_approval` | `/price-approvals/{id}` | `price_approval.view` | pelanggan, nomor SO, barang, harga normal → diminta, selisih %, peminta, alasan | `ROLE_DESK_TARGET.price_approval` (`price-approvals`) fokus id |
| `purchase_return` | `/purchase-returns/{id}` | `purchase_return.view` | pemasok, PO/GR asal, baris barang (qty, satuan, harga), total, alasan | `null` bila tidak ada tujuan baku di `ROW_TARGET`/`ROLE_DESK_TARGET` |
| `cycle_count` | `/cycle-count/sessions/{id}` | `inventory.cycle_count` | gudang, lokasi, pencacah, baris selisih (sistem vs hitung vs selisih), jumlah baris berselisih | `operations` tab `cycle` |
| `warehouse_transfer` | `/transfers/{id}` | `transfer.view` | gudang asal → tujuan, PT asal → tujuan (antar-PT ditandai), baris barang, pemohon, catatan | `operations` tab `transfer` |
| `inspection` | `/inspections/{id}` | `inspection.view` | jenis SPK (`_ins_kind_label` padanan FE), dokumen asal, petugas, status, ringkasan baris (roll/qty/hasil) | `inspections` fokus id |

- `perm` untuk `inspection`: server menerima salah satu dari `inspection.view`/`md_quality.view`/`qc.view`
  (`inspections.py:57`). Bila `perm` registri hanya satu pasangan, `canPreview` memakai pembantu "salah satu" yang
  ditambahkan sekecil mungkin di `docPreviewRegistry.js`, misalnya `perm: [["inspection","view"],["md_quality","view"],["qc","view"]]`
  plus `canPreview` yang menerima larik pasangan. Bentuk lama tetap berlaku.
- `DESK_DOC_OF`: `price_approval`, `purchase_return`, `cycle_count`, `warehouse_transfer`, `inspection` → `dari(<docType>, "ref_id")`.
  Antrean `persetujuan_gudang` mencampur dua jenis; ia otomatis terpetakan lewat `ref_type` per baris.

- [ ] **Step 1: Tulis uji gagal** (pola `mejaG2DocPreview*.test.js`, mock axios per path):
  - `price_approval menampilkan harga normal → diminta dan nomor SO`;
  - `cycle_count hanya menampilkan baris berselisih lebih dulu`;
  - `transfer antar-PT ditandai`;
  - `inspection terbaca dengan izin md_quality.view saja`;
  - `tanpa izin baca → panel umum` (salah satu docType, lewat `DeskRowDetail`);
  - `baris PT lain memuat dengan entityId baris` (Review Focus 5);
  - `404 → ErrorNotice + Coba lagi`.
- [ ] **Step 2:** jalankan `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/mejaG3PratinjauGudang.test.js` → FAIL.
- [ ] **Step 3:** implementasi (loader → Body → entri registri → `DESK_DOC_OF`). Bentuk respons dibaca dari router
  masing-masing; jangan menebak nama bidang.
- [ ] **Step 4:** uji tugas + `mejaG2DocPreview*.test.js`, `mejaG2DeskPanels.test.js` → PASS. Lalu
  `python scripts/guardrails/verify_ui_standard.py` → berkas baru nol.
- [ ] **Step 5: Commit** `feat(meja): pratinjau harga khusus, retur pembelian, opname, transfer, SPK inspeksi`.

### Task 2: Pratinjau MD — permintaan desain, sample R&D, PR, SPK makloon

**Files:**
- Modify: `docLoaders.js`, `docPreviewRegistry.js`, `deskPanels.js`, `utils/docStatus.js` (seperti Tugas 1)
- Create: `bodies/DesignRequestPreview.jsx`, `bodies/RndSamplePreview.jsx`, `bodies/PurchaseRequisitionPreview.jsx`, `bodies/MakloonOrderPreview.jsx`
- Test: `frontend/src/features/__tests__/mejaG3PratinjauMd.test.js`

**Interfaces:**

| docType | GET | perm | Isi ringkas | `full` |
|---|---|---|---|---|
| `design_request` | `/design-requests/{id}` | `design_request.view` | pelanggan/pemohon, jenis, tenggat, desainer, jumlah revisi, status | `design-requests` fokus id |
| `md_sample` | `/rnd/samples/{id}` | `rnd.view` | produk/kode sample, putaran terakhir & hasil, biaya total, status (termasuk `sku_pending` → "Menunggu SKU") | `rnd-samples` fokus id |
| `purchase_requisition` | `/purchase-requisitions/{id}` | `purchase_requisition.view` | pemohon, gudang, baris barang (qty, satuan, perkiraan harga), status persetujuan, PO hasil konversi | `purchase-requisitions` fokus id |
| `makloon_order` | `/makloon-orders/{id}` | `makloon_order.view` | mitra, tahap rute (urut + status), bahan dikirim/diterima, biaya jasa rencana, faktur mitra tertaut | `makloon-orders` fokus id |

- `DESK_DOC_OF`: keempat kunci → `dari(<docType>, "ref_id")`. Antrean `makloon_faktur` memakai `ref_id` = id MKO
  (inventaris §2.3), jadi cukup lewat `ref_type`.
- Tujuan `full` memakai pola `ROLE_DESK_TARGET` yang sudah ada (`workDeskApi.js:311-335`). Tambah tujuan baru hanya bila
  `activeView`-nya sudah ada di `AppViewRouter.jsx` (penjaga `verify_desk_targets.py`).

- [ ] **Step 1: Tulis uji gagal:**
  - `md_sample sku_pending berlabel Menunggu SKU`;
  - `PR menampilkan baris dan status persetujuan`;
  - `makloon menampilkan tahap rute berurutan`;
  - `design_request tanpa desainer menulis "Belum ditugaskan"`;
  - `baris makloon_faktur membuka pratinjau SPK makloon`;
  - `tanpa rnd.view → panel umum`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementasi. **Step 4:** → PASS (+ uji G2 pratinjau); `verify_ui_standard.py` dan
  `python scripts/guardrails/verify_desk_targets.py` hijau.
- [ ] **Step 5: Commit** `feat(meja): pratinjau permintaan desain, sample R&D, PR, SPK makloon`.

### Task 3: Pesanan sample — baca satu dokumen, rincian bersama, Meja Sample & Meja Cutting

**Files:**
- Modify: `backend/routers/sample_orders.py`. Tambah `GET /sample-orders/{order_id}` **di akhir berkas, sesudah semua
  GET statis** (`/limits`, `/kinds`, `/desk`, `/stats/summary`, `/catalogue/*`), supaya rute statis tidak tertelan.
- Create: `frontend/src/features/samples/SampleOrderDetailBody.jsx`
- Modify: `frontend/src/features/samples/SampleOrdersView.jsx` (aside :212-288 memakai komponen bersama; "Batalkan" kini
  lewat `askReason`)
- Modify: `frontend/src/features/samples/samplesApi.js` (atau berkas API sample yang ada) — `getSampleOrder(id, {entityId})`
- Modify: `docLoaders.js`, `docPreviewRegistry.js` (docType `sample_order`), `deskPanels.js`
- Create: `frontend/src/features/documents/preview/bodies/SampleOrderPreview.jsx` (membungkus `SampleOrderDetailBody` tanpa aksi)
- Modify: `frontend/src/features/samples/SampleAdminDesk.jsx`, `frontend/src/features/samples/CuttingDesk.jsx`
- Test: `backend/tests_mem/test_MEJA_G3_sample_order.py`, `frontend/src/features/__tests__/mejaG3Sample.test.js`

**Interfaces:**
- **Server `GET /sample-orders/{order_id}`:**
  - urutan: `require_permission(request, "sample_order", "view")` → `_load(order_id, request)` (404, 400 bukan sample,
    penjaga PT aktif) → pemeriksaan kepemilikan yang sama dengan `GET /sales-orders/{id}`;
  - pemeriksaan kepemilikan memakai pemanggil `sales_ownership` yang dipakai di `sales_orders.py:847`, sehingga sales
    hanya membuka miliknya bila daftarnya tersaring "mine";
  - respons: `strip_cost_fields([norm_backorder(order)], actor.role)[0]`, bentuk satu item yang sama dengan
    `GET /sample-orders`.
- **`SampleOrderDetailBody({ order, perms, busyId, onApprovePay, onForward, onCancel })`:**
  - isi aside lama: item + status potong, total/PPN, status bayar `sampleKurangBayar`, riwayat penyesuaian, linimasa;
  - tombol aksi hanya bila callback diberikan, dengan syarat tampil yang sama (inventaris §5 tabel);
  - huruf/warna token: berkas baru nol hex dan nol `text-[Npx]`; isi dipindah dari aside, bukan disalin.
- **Batalkan** (daftar dan meja):
  - `askReason({ title: "Batalkan pesanan sample <nomor>?", reasonLabel: "Alasan pembatalan", reasonMinLength: 5, confirmLabel: "Batalkan pesanan" })`;
  - lalu `POST /sample-orders/{id}/cancel` `{note: alasan}`;
  - batal di dialog → tanpa panggilan.
- **Registri** `sample_order`:
  - `perm: ["sample_order","view"]`, `load` = `getSampleOrder`, Body = `SampleOrderPreview`;
  - `full` = `sampleLink` yang sudah dipakai `SampleAdminDesk` (fokus `sample_order` di `sample-orders`).
- **`DESK_DOC_OF`:**
  - `sample_order` → `ref_id`;
  - Cutting: `queue:awaiting_internal`, `queue:to_receive`, `queue:ready` → `dari("sample_order","order_id")`.
- **Meja Sample:**
  - baris `bayar_sampel`/`siap_gudang` yang statusnya `waiting_approval`/`approved` dan pengguna memegang
    `sample_order.cancel` mendapat `_moreActions` "Batalkan" (`action_kind: "cancel_sample"`, di tempat);
  - sukses → `toast` + `reloadQueue(qid)`.
- **Meja Cutting:**
  - `CuttingDesk` meneruskan `currentUser` dan `onOpenFull` (→ `sampleLink` pesanan baris) ke `DeskQueueCard`;
  - `SampleOrdersView` meneruskan `currentUser` ke `CuttingDesk`.

- [ ] **Step 1: Tulis uji gagal.**
  - pytest (pola fixture `test_MEJA_G2_tagih_sample.py`):
    - `test_baca_satu_pesanan_sample_dengan_sample_order_view` (peran tanpa `order.view`);
    - `test_bukan_sample_400`;
    - `test_pt_lain_ditolak`;
    - `test_rute_statis_tidak_tertelan` (`GET /sample-orders/desk` dan `/stats/summary` tetap 200);
    - `test_biaya_disembunyikan_untuk_peran_tanpa_biaya`.
  - jest:
    - `pratinjau sample_order memakai /sample-orders/{id}`;
    - `baris Cutting to_receive membuka pratinjau pesanan`;
    - `Batalkan meminta alasan, batal → tanpa POST`;
    - `Batalkan sukses → POST note + muat ulang antrean`;
    - `aside daftar Pesanan Sample memakai komponen bersama` (testid lama `sample-order-detail` tetap ada).
- [ ] **Step 2:** → FAIL (pytest `cd backend && python -m pytest tests_mem/test_MEJA_G3_sample_order.py -n 0 -q`, jest berkas tugas).
- [ ] **Step 3:** implementasi.
- [ ] **Step 4:** uji tugas + `mejaBayarSample`, `mejaKonfirmasiGudang`, `mejaCutting`, `f15SamplePaymentReapproval`,
  `test_MEJA_G2_tagih_sample.py` → PASS; ratchet `SampleOrdersView.jsx`/`CuttingDesk.jsx` tidak naik.
- [ ] **Step 5: Commit** `feat(meja): pesanan sample bisa dibaca satu dokumen; rincian bersama daftar & meja; Batalkan beralasan`.

### Task 4: Persetujuan di tempat — Meja Saya (manajer/admin), opname di Meja Gudang, "Lihat" untuk sales

**Files:**
- Create: `frontend/src/features/desks/roleDeskActions.js`
- Modify: `frontend/src/features/desks/RoleDesk.jsx`
- Modify: `frontend/src/features/approvals/ApprovalDecisionModal.jsx` (overlay sendiri → `DetailModal`; hapus `useEscapeClose`/`overlayDismiss` lokal)
- Modify: `frontend/src/features/approvals/ApprovalInbox.jsx` hanya bila penyesuaian props diperlukan
- Modify: `backend/services/role_desk_service.py` (baris `so_acc` membawa `approval_id`)
- Modify: `scripts/guardrails/baselines/custom_modals.json` (turunkan hitungan `ApprovalDecisionModal` lewat `--update` skrip penjaganya, bukan edit tangan)
- Test: `frontend/src/features/__tests__/mejaG3Persetujuan.test.js`, `backend/tests_mem/test_MEJA_G3_baris_persetujuan.py`

**Interfaces:**
- **`roleDeskActions.js`** (meniru `deskRowActions.js`):
  - `export const IN_PLACE_ROLE_DESK = [...]` dan `export const inPlaceRoleDesk = inPlaceOf(IN_PLACE_ROLE_DESK)`;
    gabungkan dengan `create_qc_spk` yang sudah ada di `RoleDesk.jsx:79-80`;
  - `export function roleDeskQueues(queues, desk, perms) → queues`: memanggil `barisRoleDesk(row, queueId, desk, perms)`
    per baris;
  - `export function approvalItemOf(row, queueId) → {kind, id, orderId, isSO, title} | null`, berbentuk item `approvalInboxData.js:91-157`.
- **Tukar aksi di Tugas 4** (`action_kind: "decide_approval"`):

| Antrean | Syarat | `approvalItemOf` |
|---|---|---|
| `so_acc` | `row.approval_id` ada & `can(perms,"order","approve")` | `{kind:"so", id: row.approval_id, orderId: row.ref_id, isSO:true}` |
| `po_acc` | `can(perms,"purchase_order","approve")` | `{kind:"po", id: row.ref_id}` |
| `retur_acc` | `ref_type` `sales_return` & `sales_return.approve`, atau `purchase_return` & `purchase_return.approve` | `{kind: row.ref_type, id: row.ref_id}` |
| `harga_khusus` | `price_approval.approve` | `{kind:"price", id: row.ref_id}` |
| `persetujuan_gudang` (baris `ref_type==="cycle_count"`) | `inventory.approve_count` | `{kind:"cycle", id: row.ref_id}` |

  - `kind` harus sama dengan kunci `CAN_DECIDE`/`detailUrl`/`submitDecision` di `ApprovalDecisionModal.jsx:25-70`;
    periksa ejaannya di sana dan pakai yang tertulis.
  - Sales (`desk==="me"`, antrean `so_menunggu`, `so_konfirmasi`, `so_ditolak`, `sampel_saya`): `action_kind: "view"`
    (pop-up saja, ubah = "Buka layar penuh").
- **`RoleDesk.onAction`:**
  - `decide_approval` → `ApprovalDecisionModal` dengan `item = approvalItemOf(...)`, `meta` dari `KIND_META` yang sama
    dengan `ApprovalInbox`, `onOpenFull` = navigasi lama;
  - `onDecided` → `toast` + muat ulang meja.
- **`ApprovalDecisionModal`:**
  - cangkang diganti `DetailModal` (judul, kaki aksi) dengan props luar tetap;
  - perilaku Pusat Persetujuan tidak berubah: urutan, keputusan, muat ulang;
  - hitungan ratchet font/hex/btn berkas ini tidak naik.
- **Server `so_acc`:**
  - baris membawa `approval_id` = id langkah persetujuan SO yang **menunggu dan bisa diputuskan aktor ini**, memakai
    aturan yang sama dengan Pusat Persetujuan (`approval_backlog_service`/sumber kotak masuk yang dipakai `ApprovalInbox`);
  - bila tidak ada, bidang tidak ditulis (Review Focus 3).

- [ ] **Step 1: Tulis uji gagal.**
  - pytest:
    - `test_so_acc_membawa_approval_id_langkah_aktor`;
    - `test_so_acc_tanpa_langkah_aktor_tanpa_approval_id`.
  - jest:
    - `manajer dengan order.approve memutuskan SO di tempat (POST decide berisi approval_id)`;
    - `tanpa order.approve → tombol Putuskan pindah layar` (RF1);
    - `baris so_acc tanpa approval_id → pindah layar` (RF3);
    - `opname disetujui di tempat; transfer di antrean sama tidak tertukar`;
    - `server 409 → pesan tampil, meja dimuat ulang` (RF2);
    - `sales: SO miliknya hanya pop-up (tanpa tombol aksi kaki)`;
    - `Pusat Persetujuan: ApprovalDecisionModal satu DetailModal, Esc menutup, urutan queuePos tampil` (RF6).
- [ ] **Step 2:** → FAIL. **Step 3:** implementasi.
- [ ] **Step 4:** uji tugas + semua jest `approval*`/`Approval*` yang ada, `mejaDedupe`, `mejaDeskFrame`, `mejaCetakSpk`,
  `phase4R6`, pytest `test_MEJA*.py` → PASS. `python scripts/guardrails/verify_ui_standard.py` dan penjaga `custom_modals`
  turun (baseline diperbarui lewat skripnya).
- [ ] **Step 5: Commit** `feat(meja): persetujuan SO/PO/retur/harga/opname di tempat dari Meja Saya & Meja Gudang`.

### Task 5: Aksi gudang di tempat — transfer, buat pengiriman, pengiriman, tugaskan SPK

**Files:**
- Create: `frontend/src/features/wms/transfer/transferDecision.js`
- Modify: `frontend/src/features/wms/TransferManagement.jsx` (memakai `transferDecision.js`, perilaku sama)
- Modify: `frontend/src/features/desks/roleDeskActions.js`, `frontend/src/features/desks/RoleDesk.jsx`
- Test: `frontend/src/features/__tests__/mejaG3Gudang.test.js`

**Interfaces:**
- Consumes: `roleDeskQueues`, `inPlaceRoleDesk` (Tugas 4); docType `warehouse_transfer`, `inspection` (Tugas 1).
- **`transferDecision.js`:**
  - `setujuiTransfer(transfer, user, ruleReason) → Promise<string|null>` — `askConfirm` dengan teks persis dari
    `TransferManagement.jsx:241-246`, lalu `POST /transfers/{id}/approve` `{approved_by, rule_exception_reason}`;
    batal → `null`, sukses → pesan sukses, galat dilempar;
  - `tolakTransfer(transfer, user) → Promise<string|null>` — `askReason` dengan teks `TransferManagement.jsx` (min 5, testId
    `transfer-reject-confirm`), lalu `POST /transfers/{id}/reject`;
  - kedua fungsi perlu objek transfer penuh: meja memuatnya dulu dengan `GET /transfers/{id}`;
  - bila transfer memerlukan alasan pengecualian aturan (bidang yang membuat `TransferDetailModal` menampilkan isian
    alasan), meja meminta alasan lewat `askReason`; selain itu `ruleReason` = `null`.
- **Tukar aksi:**

| Antrean · syarat | `action_kind` | Di tempat |
|---|---|---|
| `persetujuan_gudang` baris `warehouse_transfer` · `transfer.approve` | `approve_transfer`; `_moreActions` "Tolak" (`reject_transfer`) bila `transfer.reject` | `setujuiTransfer`/`tolakTransfer` |
| `sj_belum_diangkut` · `logistics.manage` | `create_delivery` (sudah ada, kini di tempat) | `DeliveryCreateModal preselectShipmentId={row.ref_id} params={{entity_id: row.entity_id}}` |
| `logistik` · `logistics.view` | `open_delivery` | `DeliveryDetailModal id={row.ref_id}` dengan `canManage = can(perms,"logistics","manage")`, `canUpdate` (rumus `LogisticsView.jsx:41-44`), `canOpenOrder = can(perms,"order","view")` |
| `spk` · `inspection.assign` | `assign_inspection` | `DetailModal` berisi `InspectionDetailPanel doc meta currentUser onChanged onClose`; `doc` dari `getInspection(row.ref_id)`, `meta` dari `inspectionsMeta()` |

- Sesudah sukses/berubah: `toast` + muat ulang meja.
- **Tetap pindah layar** (catat di laporan): `outbound`, `tugas_wms`, `sampel_potong`, `inbound`, `po_terima`,
  `retur_terima_qc` (kerja scan RFID/penerimaan); `kiriman` pengemudi (baris `shipment` tanpa id pengiriman);
  `eskalasi_keputusan`.

- [ ] **Step 1: Tulis uji gagal:**
  - `transfer disetujui di tempat — konfirmasi teks antar-PT, POST approve`;
  - `transfer ditolak dengan alasan; batal → tanpa POST`;
  - `transfer sudah diputuskan orang lain (409) → pesan + muat ulang` (RF2);
  - `TransferManagement tetap memakai teks & endpoint yang sama` (uji yang ada lulus);
  - `Buat pengiriman membuka DeliveryCreateModal dengan shipment terpilih, tanpa navigasi`;
  - `tanpa logistics.manage → Buat pengiriman pindah layar`;
  - `Tugaskan SPK membuka InspectionDetailPanel di DetailModal`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementasi. **Step 4:** → PASS (+ uji transfer yang ada, `mejaCetakSpk`, uji Tugas 4).
- [ ] **Step 5: Commit** `feat(meja): Meja Gudang — setujui/tolak transfer, buat & buka pengiriman, tugaskan SPK di tempat`.

### Task 6: Aksi MD & desainer di tempat — desain, sample R&D, PR

**Files:**
- Modify: `frontend/src/features/desks/roleDeskActions.js`, `frontend/src/features/desks/RoleDesk.jsx`
- Modify: `backend/services/work_desk_service.py` (baris `pr` di `md_desk` membawa isian yang dibutuhkan item persetujuan)
- Test: `frontend/src/features/__tests__/mejaG3Md.test.js`, `backend/tests_mem/test_MEJA_G3_baris_pr.py`

**Interfaces:**
- Consumes: `roleDeskQueues`, `inPlaceRoleDesk` (Tugas 4); docType `design_request`, `md_sample`, `purchase_requisition` (Tugas 2).
- **Tukar aksi:**

| Antrean · syarat | `action_kind` | Di tempat |
|---|---|---|
| MD `desain`, Meja Saya desainer `desain_saya`/`desain_bebas` · `design_request.view` | `work_design` | `DetailModal` + `DesignRequestDetailPanel doc meta onChanged onClose`; `doc` dari `GET /design-requests/{id}`, `meta` dari `/design-requests/meta` (pemanggil yang dipakai `DesignRequestsView`) |
| MD `sample` · `rnd.view` | `work_sample` | `DetailModal` + `SampleDetailPanel sampleId={row.ref_id} currentUser types onChanged onClose`; `types` dari `rndMeta` (cara `RndSamplesView`) |
| MD `pr` · `purchase_requisition.approve` & PR menunggu persetujuan | `approve_pr`; `_moreActions` "Tolak" (`reject_pr`) | `MyApprovalDecisionModal modal={{item, action}}` dengan `item = {stage:"purchase_request", id: row.ref_id, number, title, amount: row.value, requester, step_seq}` |

- **Server baris `pr`:** membawa `extra.awaiting_approval: bool`, `extra.requester` (nama), dan `extra.step_seq` (langkah
  yang menunggu), diambil dari sumber yang dipakai Matriks Persetujuan untuk item `purchase_request`. Bila datanya tidak
  ada, bidang tidak ditulis dan baris tetap pindah layar.
- **Tetap pindah layar** (catat di laporan): `od_pemenuhan` (bertahap, keputusan G2), `makloon_jalan`/`makloon_faktur`
  (aksi bertahap & pencocokan faktur), `po_bahan` (ACC/revisi PO di layar PO), `acuan` (penetapan acuan di layar
  Inspeksi), sample `sku_pending` (lengkapi spesifikasi), konversi PR ke PO.

- [ ] **Step 1: Tulis uji gagal.**
  - pytest:
    - `test_pr_menunggu_membawa_step_seq_dan_pemohon`;
    - `test_pr_draf_tanpa_awaiting_approval`.
  - jest:
    - `Kerjakan desain membuka DesignRequestDetailPanel di DetailModal, perubahan memuat ulang meja`;
    - `sample R&D membuka SampleDetailPanel di DetailModal`;
    - `PR menunggu: Setujui lewat MyApprovalDecisionModal (POST approve dengan step_seq)`;
    - `Tolak PR alasan < 5 huruf ditolak di form`;
    - `tanpa purchase_requisition.approve → pindah layar`;
    - `Meja Saya desainer: Ambil/Kerjakan di tempat`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementasi. **Step 4:** → PASS (+ uji Tugas 4, `mejaDedupe`, `test_MEJA*.py`).
- [ ] **Step 5: Commit** `feat(meja): Meja MD & desainer — desain, sample R&D, setujui/tolak PR di tempat`.

### Task 7: Uji penuh, gate, tangkapan, laporan

**Files:**
- Create: `docs/superpowers/plans/2026-11-28-meja-gelombang-3-hasil.md` (pola `2026-11-25-meja-gelombang-2-hasil.md`:
  §1 yang berubah untuk pengguna, §2 tugas → commit, §3 uji apa adanya, §4 keputusan pelaksanaan, §5 untuk pemilik, §6
  catatan ditunda)
- Create: folder `docs/superpowers/plans/2026-11-28-meja-gelombang-3-hasil/` berisi skrip tangkapan (id dicari dari nama, pola `tangkap_kb4.js`), tangkapan, dan log
- Modify: `CODEBASE_MAP.md` (berkas baru), `SESSION_HANDOFF.md` dan `memory/SESSION_HANDOFF.md` (entri teratas)

- [ ] **Step 1:** `backend` `python -m pytest tests_mem -n 0 -q` penuh → catat angka apa adanya.
- [ ] **Step 2:** jest penuh `--maxWorkers=2`, dijalankan sendirian, tidak sejajar dengan uji lain → catat. Kegagalan
  garis dasar (`odItemCancel`, `phase4R2`) disebut apa adanya.
- [ ] **Step 3:** `bash scripts/gate.sh --quick` sekali, lalu bandingkan per pelanggaran:
  `scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-11-15_gate_quick.log <log>`.
  Kemudian, sesudah `restore_demo`, jalankan sapuan peran `python scripts/audit_sales_roles_ux.py` (pratinjau baru
  memanggil endpoint baru dari meja) dan bandingkan dengan `2026-11-15_gate_ci.log`. Target: 0 pelanggaran baru.
  - Bila ada pelanggaran baru: pagari di kode lalu daftarkan alamatnya di `TERGATED_DI_KODE`, dengan uji jest pengunci.
- [ ] **Step 4: Tangkapan** data acuan (Playwright). Untuk setiap meja, potret sesudah perubahan:
  - Meja Saya: manajer `so_acc` pop-up + dialog keputusan; sales "Lihat";
  - Meja Gudang: transfer pop-up + konfirmasi, buat pengiriman, opname, SPK;
  - Meja MD: desain, sample, PR, makloon;
  - Meja Sample: pratinjau + Batalkan beralasan;
  - Meja Cutting: pratinjau pesanan.

  Potret sebelum diambil dari tangkapan gelombang 1/2 bila ada; selain itu dari `git stash`/worktree di basis paket.
  Temuan tangkapan diperbaiki atau dicatat.
- [ ] **Step 5: Commit** laporan + tangkapan + peta kode + serah-terima.
