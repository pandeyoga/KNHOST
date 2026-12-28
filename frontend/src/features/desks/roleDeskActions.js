/**
 * roleDeskActions — aksi di tempat tiga meja `RoleDesk` (Meja Saya, Meja Gudang, Meja MD), satu sumber (Meja gelombang 3,
 * pola `sales_admin/deskRowActions.js`). Server mengirim baris ber-`action_kind: "open"` (pindah layar); di sini aksinya
 * DITUKAR menurut izin pengguna — izin yang sama dengan pemeriksaan server (alamatnya di komentar tiap aksi). Tanpa izin
 * → baris tak diubah (navigasi lama, tombol bertanda ikon pindah layar).
 *
 * Jenis aksi Meja Gudang (Tugas 5): `approve_transfer`/`reject_transfer` (`transferDecision.js`, satu sumber dengan layar
 * Transfer) · `create_delivery` (`DeliveryCreateModal`) · `open_delivery` (`DeliveryDetailModal`) · `assign_inspection`
 * (`InspectionDetailPanel` di `DetailModal`). Tetap pindah layar: `outbound`, `tugas_wms`, `sampel_potong`, `inbound`,
 * `po_terima`, `retur_terima_qc` (kerja scan RFID/penerimaan), `kiriman` pengemudi (baris `shipment` tanpa id pengiriman).
 *
 * Jenis aksi: `create_qc_spk` (Buat SPK QC, Meja Gudang) · `decide_approval` (Setujui/Tolak lewat
 * `ApprovalDecisionModal`, endpoint sama dengan Pusat Persetujuan) · `view` (pop-up saja; ubah = "Buka layar penuh").
 * Yang SENGAJA tetap pindah layar:
 *  · `giliran_saya` — notifikasi giliran lintas jenis dokumen; membuka layar tautan notifikasinya;
 *  · `eskalasi_keputusan` — keputusannya memilih kembalikan status atau ubah qty, di layar Eskalasi Gudang;
 *  · `so_acc` tanpa `approval_id` — server tidak menemukan langkah yang boleh diputus pelaku ini (bukan dialog gagal);
 *  · antrean MD `od_pemenuhan`, `makloon_jalan`, `makloon_faktur`, `po_bahan`, `acuan`, sample `sku_pending`, PR
 *    draf/disetujui (konversi ke PO) dan PR menunggu yang bukan giliran pelaku (Tugas 6) — dialognya bergantung pada
 *    layar asal; kerja scan/penerimaan (`outbound`, `inbound`, `tugas_wms`, `po_terima`, `sampel_potong`,
 *    `retur_terima_qc`) dan `kiriman` pengemudi tetap di layarnya.
 */
import { can } from "../../config/roles";
import { CAN_DECIDE, KIND_META, SO_KIND_BY_TYPE } from "../approvals/approvalInboxData";
import { inPlaceOf } from "../sales_admin/DeskQueueCard";

export const IN_PLACE_ROLE_DESK = [
  "create_qc_spk", "decide_approval",
  // Meja MD & desainer (Tugas 6)
  "work_design", "work_sample", "approve_pr", "reject_pr",
  // Meja Gudang (Tugas 5)
  "approve_transfer", "reject_transfer", "create_delivery", "open_delivery", "assign_inspection",
];
export const inPlaceRoleDesk = inPlaceOf(IN_PLACE_ROLE_DESK);

/** Antrean persetujuan → meja tempatnya (kunci antrean hanya dipakai di meja itu). */
const PUTUS_DI = { so_acc: "me", po_acc: "me", retur_acc: "me", harga_khusus: "me", persetujuan_gudang: "warehouse_admin" };
/** Sales (Meja Saya): "Lihat" = pop-up saja. */
const LIHAT_SALES = ["so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya"];

/**
 * Baris meja → item `ApprovalDecisionModal` (bentuk item Pusat Persetujuan, `approvalInboxData.js`), atau `null` bila
 * baris itu bukan persetujuan yang bisa diputus di tempat. `kind` = kunci `CAN_DECIDE`/`detailUrl`/`submitDecision`.
 */
export function approvalItemOf(row, queueId) {
  const r = row?._raw || row || {};
  const info = { title: row?.number || row?.title || "Dokumen", subtitle: row?.title || "" };
  if (queueId === "so_acc") {
    // `approval_type` = tipe entri langkah yang sama dengan `approval_id` (server `role_desk_service._so_acc_rows`).
    return r.approval_id ? { kind: "so", id: r.approval_id, orderId: r.ref_id, isSO: true, approvalType: r.approval_type || "", ...info } : null;
  }
  if (queueId === "po_acc") return { kind: "po", id: r.ref_id, ...info };
  if (queueId === "retur_acc" && (r.ref_type === "sales_return" || r.ref_type === "purchase_return")) {
    return { kind: r.ref_type, id: r.ref_id, ...info };
  }
  // Harga khusus: nomor baris = nomor SO atau "Harga langganan" — judul = pelanggan · produk (seperti Pusat Persetujuan).
  if (queueId === "harga_khusus") return { kind: "price", id: r.ref_id, title: info.subtitle || info.title, subtitle: row?.number || "" };
  if (queueId === "persetujuan_gudang" && r.ref_type === "cycle_count") return { kind: "cycle", id: r.ref_id, ...info };
  return null;
}

/**
 * Baris `pr` Meja MD → item `MyApprovalDecisionModal` (bentuk item Matriks Persetujuan, tahap `purchase_request`).
 * Hanya bidang yang dipakai dialog & `approvePr/rejectPr` (`stage,id,number,title,amount,requester`); PR tidak punya
 * `step_seq` (hanya klaim makloon) dan keputusannya hanya mengirim `notes`.
 */
export function prApprovalItemOf(row) {
  const r = row?._raw || row || {};
  return { stage: "purchase_request", id: r.ref_id, number: r.number || "", title: r.title || "",
    amount: Number(r.value) || 0, requester: r.requester || "" };
}

/**
 * Tampilan dialog keputusan dari `KIND_META` Pusat Persetujuan. Langkah SO: jenis langkah dari `approvalType`
 * (`SO_KIND_BY_TYPE`, sama dengan Pusat Persetujuan: "SO · Kredit" / "SO · Nilai Pesanan" / "SO · Harga Khusus"); label
 * umum "Pesanan Penjualan" hanya bila tipenya tidak dikenal.
 */
export function approvalMetaOf(item) {
  if (item?.isSO) return KIND_META[SO_KIND_BY_TYPE[item.approvalType]] || { ...KIND_META.so_nilai, label: "Pesanan Penjualan" };
  return KIND_META[item?.kind] || null;
}

/**
 * Meja Gudang — baris yang bisa dikerjakan di tempat (izin = pemeriksaan server; alamatnya di komentar). Baris di luar
 * itu → `undefined` (dilanjutkan pemeriksaan umum).
 */
function barisGudang(row, queueId, perms) {
  // Transfer menunggu persetujuan. `POST /transfers/{id}/approve` — `transfer.approve` (backend/routers/transfers.py:447);
  // `POST /transfers/{id}/reject` — `transfer.reject` (:580). Ada izin setuju → "Setujui" utama, "Tolak" tambahan bila
  // berizin tolak; hanya izin tolak → "Tolak" jadi aksi utama. Tanpa keduanya → pindah layar (baris tak diubah).
  if (queueId === "persetujuan_gudang" && row.ref_type === "warehouse_transfer") {
    const setuju = can(perms, "transfer", "approve");
    const tolak = can(perms, "transfer", "reject");
    if (setuju) {
      return { ...row, action_kind: "approve_transfer",
        ...(tolak ? { _moreActions: [...(row._moreActions || []), { label: "Tolak", row: { ...row, action: "Tolak", action_kind: "reject_transfer" } }] } : {}) };
    }
    return tolak ? { ...row, action: "Tolak", action_kind: "reject_transfer" } : { ...row, _butuh: { izin: [["transfer", "approve"]], mati: true } };
  }
  // `POST /logistics/deliveries` — `logistics.manage` (backend/routers/logistics.py:236-238). Tanpa izin → `open`
  // (baris `shipment`: pindah ke Logistik dengan pencarian nomor SJ), bukan dialog yang berujung 403.
  if (row.action_kind === "create_delivery") {
    return can(perms, "logistics", "manage") ? row : { ...row, action_kind: "open", _butuh: { izin: [["logistics", "manage"]], mati: true } };
  }
  // `GET /logistics/deliveries/{id}` — `logistics.view` (logistics.py:251). Aksi di dalam rincian dijaga server dan
  // diatur `canManage`/`canUpdate` (rumus `LogisticsView.jsx:41-44`) di RoleDesk.
  if (queueId === "logistik" && row.ref_type === "logistics_delivery") {
    return can(perms, "logistics", "view") ? { ...row, action_kind: "open_delivery" } : undefined;
  }
  // `POST /inspections/{id}/assign` — `inspection.assign` (backend/routers/inspections.py:236); membaca SPK
  // (`GET /inspections/{id}`, `/inspections/meta`) butuh salah satu izin lihat `_VIEW_ANY` (inspections.py:57).
  if (queueId === "spk" && row.ref_type === "inspection" && bisaLihatSpk(perms)) {
    return can(perms, "inspection", "assign") ? { ...row, action_kind: "assign_inspection" } : { ...row, _butuh: { izin: [["inspection", "assign"]], mati: true } };
  }
  // GQ-1 — pesanan yang menunggu hasil QC: SPK-nya sudah ada, dibuka di jendela yang sama (petugas, hasil per roll).
  if (queueId === "qc_pesanan" && row.inspection_id && bisaLihatSpk(perms)) return { ...row, action_kind: "assign_inspection" };
  return undefined;
}

/** SPK-nya bisa dibuka akun ini? `GET /inspections/{id}` dan `/inspections/meta` menerima salah satu izin lihat (`_VIEW_ANY`). */
const bisaLihatSpk = (perms) => can(perms, "inspection", "view") || can(perms, "md_quality", "view") || can(perms, "qc", "view");

function barisRoleDesk(row, queueId, desk, perms) {
  if (desk === "warehouse_admin") {
    const g = barisGudang(row, queueId, perms);
    if (g) return g;
  }
  // `POST /inspections` — `inspection.create` (backend/routers/inspections.py:221); hanya Meja Gudang. Tanpa izin →
  // pindah layar ke QC & Inspeksi (`rowLink`, `link_view: "inspections"`).
  if (row.action_kind === "create_qc_spk") {
    return desk === "warehouse_admin" && can(perms, "inspection", "create") ? row
      : { ...row, action_kind: "open", _butuh: { izin: [["inspection", "create"]], mati: true } };
  }
  if (desk === "me" && LIHAT_SALES.includes(queueId)) return { ...row, action_kind: "view" };
  // Permintaan desain: Meja MD `desain`, Meja Saya desainer `desain_saya` (aksi "Kerjakan"). `desain_bebas` ("Ambil") TETAP
  // pindah layar: pelaku bercakupan sendiri hanya boleh membuka permintaan yang ditugaskan kepadanya
  // (`routers/design_requests.py` `_get_guarded` → 403), sedangkan permintaan bebas belum ditugaskan.
  // `GET /design-requests/{id}` — `design_request.view` (backend/routers/design_requests.py); tombol di dalam panelnya
  // dijaga izin masing-masing (`DesignRequestDetailPanel`).
  if ((desk === "md" && queueId === "desain") || (desk === "me" && queueId === "desain_saya")) {
    return can(perms, "design_request", "view") ? { ...row, action_kind: "work_design" } : row;
  }
  // Sample R&D: `GET /rnd/samples/{id}` — `rnd.view`. `sku_pending` (lengkapi spesifikasi) tetap pindah layar.
  if (desk === "md" && queueId === "sample" && !row.sku_pending) {
    return can(perms, "rnd", "view") ? { ...row, action_kind: "work_sample" } : row;
  }
  // PR menunggu: `POST /purchase-requisitions/{id}/approve` — `purchase_requisition.approve` (routers/purchase_requisitions.py:182),
  // `.../reject` — `purchase_requisition.reject` (:205). `awaiting_approval` dikirim server hanya bila Matriks Persetujuan
  // menyatakan pelaku boleh memutus (`work_desk_service._pr_putus_aktor`); selain itu pindah layar.
  if (desk === "md" && queueId === "pr" && row.awaiting_approval && can(perms, "purchase_requisition", "approve")) {
    const tolak = can(perms, "purchase_requisition", "reject")
      ? [{ label: "Tolak", row: { ...row, action: "Tolak", action_kind: "reject_pr" } }] : [];
    return { ...row, action: "Setujui", action_kind: "approve_pr", _moreActions: [...(row._moreActions || []), ...tolak] };
  }
  if (desk === "md" && queueId === "pr" && row.badge === "menunggu persetujuan" && !can(perms, "purchase_requisition", "approve")) {
    return { ...row, _butuh: { izin: [["purchase_requisition", "approve"]], kerja: "Persetujuan permintaan ini" } };
  }
  // Izin = `CAN_DECIDE` dialog = pemeriksaan server:
  //  · SO   `POST /sales-orders/{id}/approvals/{aid}/decide` — `order.approve` (backend/routers/so_approvals.py:302);
  //         `approval_id` hanya dikirim bila langkahnya milik pelaku (`role_desk_service._so_approval_id`);
  //  · PO   `POST /purchase-orders/{id}/approve|reject` — `purchase_order.approve` (routers/purchase_orders.py:911);
  //  · retur `POST /sales-returns/{id}/approve` — `sales_return.approve` (routers/sales_returns.py:363),
  //         `POST /purchase-returns/{id}/approve` — `purchase_return.approve` (routers/purchase_returns.py:134);
  //  · harga `POST /price-approvals/{id}/approve` — `price_approval.approve` (routers/price_approvals.py:382);
  //  · opname `POST /cycle-count/sessions/{id}/approve|reject` — `inventory.approve_count` (routers/cycle_count.py:311).
  // G2-C2 (12-IZ-04) — server menulis `can_decide` per baris dari pemeriksa yang sama dengan pintu keputusannya (izin +
  // Aturan Persetujuan per jenis, PT, nilai, jenjang); bila ada, itu yang dipakai — `false` = tetap pindah layar.
  if (PUTUS_DI[queueId] === desk) {
    const item = approvalItemOf(row, queueId);
    const boleh = typeof row.can_decide === "boolean" ? row.can_decide : !!item && can(perms, ...CAN_DECIDE[item.kind]);
    if (item && boleh) return { ...row, action_kind: "decide_approval" };
    if (item && !can(perms, ...CAN_DECIDE[item.kind])) return { ...row, _butuh: { izin: [CAN_DECIDE[item.kind]], mati: desk !== "me" } };
  }
  return row;
}

/**
 * Nama tombol baris: server menulis "Buka" untuk baris yang pindah layar, jadi pengguna tidak tahu pekerjaan apa yang menunggu.
 * Di sini "Buka" diganti nama pekerjaannya menurut antrean dan keadaan barisnya. `izin` = pekerjaan itu butuh izin ini; tanpa
 * izinnya tombol menyebut "Lihat …" saja. Aksi yang sudah bernama ("Terima", "Tugaskan", …) tidak disentuh.
 */
const NAMA_KERJA = {
  desain: {
    "belum ditugaskan": { nama: "Tugaskan", izin: ["design_request", "assign"] },
    "perlu diputuskan": { nama: "Putuskan desain", izin: ["design_request", "decide"] },
    lihat: "Lihat desain",
  },
  sample: {
    "perlu diputuskan": { nama: "Putuskan sample", izin: ["rnd", "decide"] },
    "dikirim ke pelanggan": { nama: "Catat jawaban", izin: ["rnd", "assess"] },
    "SKU belum lahir · lengkapi spesifikasi": { nama: "Lengkapi SKU", izin: ["rnd", "create"] },
    lihat: "Lihat putaran",
  },
  od_pemenuhan: { lihat: "Pilih jalur" },
  pr: {
    draf: { nama: "Ajukan", izin: ["purchase_requisition", "create"] },
    "disetujui · belum direalisasi": { nama: "Buat PO", izin: ["purchase_order", "create"] },
    lihat: "Lihat permintaan",
  },
  makloon_tanpa_po: { "PO bahan belum dibuat": { nama: "Buat PO bahan", izin: ["makloon_order", "create"] }, lihat: "Lihat order" },
  makloon_jalan: { lihat: "Lihat SPK" },
  makloon_tenggat: { lihat: "Tindak lanjuti" },
  makloon_faktur: { lihat: "Lihat tagihan" },
  po_bahan: { lihat: "Lihat PO" },
  acuan: { lihat: "Pilih acuan" },
  retur_terima_qc: { lihat: "Periksa barang" },
  logistik: { gagal: { nama: "Atur ulang", izin: ["logistics", "update"] }, lihat: "Lihat kiriman" },
  outbound: { lihat: "Siapkan barang" },
};
const POLOS = ["Buka", "Buka WMS"];

export function namaKerja(row, queueId, perms) {
  const kamus = NAMA_KERJA[queueId];
  if (!kamus || !POLOS.includes(row.action)) return row;
  const khusus = kamus[row.badge];
  if (khusus && can(perms, ...khusus.izin)) return { ...row, action: khusus.nama };
  return { ...row, action: kamus.lihat, ...(khusus ? { _butuh: { izin: [khusus.izin], kerja: `"${khusus.nama}"` } } : {}) };
}

/** Antrean server → antrean meja (baris ditukar aksinya menurut izin). `desk` = kunci meja `RoleDesk`. */
export function roleDeskQueues(queues, desk, perms) {
  return (Array.isArray(queues) ? queues : []).map((q) => ({
    ...q, rows: (Array.isArray(q.rows) ? q.rows : []).map((r) => namaKerja(barisRoleDesk(r, q.id, desk, perms), q.id, perms)),
  }));
}
