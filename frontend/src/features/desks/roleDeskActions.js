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
 *  · antrean MD/desainer (Tugas 6) — dialognya bergantung pada layar asal; kerja scan/penerimaan (`outbound`,
 *    `inbound`, `tugas_wms`, `po_terima`, `sampel_potong`, `retur_terima_qc`) dan `kiriman` pengemudi tetap di layarnya.
 */
import { can } from "../../config/roles";
import { CAN_DECIDE } from "../approvals/ApprovalDecisionModal";
import { KIND_META } from "../approvals/approvalInboxData";
import { inPlaceOf } from "../sales_admin/DeskQueueCard";

export const IN_PLACE_ROLE_DESK = [
  "create_qc_spk", "decide_approval",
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
    return r.approval_id ? { kind: "so", id: r.approval_id, orderId: r.ref_id, isSO: true, ...info } : null;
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
 * Tampilan dialog keputusan dari `KIND_META` Pusat Persetujuan. Langkah SO: baris meja tidak membawa jenis langkahnya
 * (nilai/kredit/harga khusus), jadi warna grup pesanan penjualan dengan label umum.
 */
export function approvalMetaOf(item) {
  if (item?.isSO) return { ...KIND_META.so_nilai, label: "Pesanan Penjualan" };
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
    return tolak ? { ...row, action: "Tolak", action_kind: "reject_transfer" } : undefined;
  }
  // `POST /logistics/deliveries` — `logistics.manage` (backend/routers/logistics.py:236-238). Tanpa izin → `open`
  // (baris `shipment`: pindah ke Logistik dengan pencarian nomor SJ), bukan dialog yang berujung 403.
  if (row.action_kind === "create_delivery") {
    return can(perms, "logistics", "manage") ? row : { ...row, action_kind: "open" };
  }
  // `GET /logistics/deliveries/{id}` — `logistics.view` (logistics.py:251). Aksi di dalam rincian dijaga server dan
  // diatur `canManage`/`canUpdate` (rumus `LogisticsView.jsx:41-44`) di RoleDesk.
  if (queueId === "logistik" && row.ref_type === "logistics_delivery") {
    return can(perms, "logistics", "view") ? { ...row, action_kind: "open_delivery" } : undefined;
  }
  // `POST /inspections/{id}/assign` — `inspection.assign` (backend/routers/inspections.py:236); membaca SPK
  // (`GET /inspections/{id}`, `/inspections/meta`) butuh salah satu izin lihat `_VIEW_ANY` (inspections.py:57).
  if (queueId === "spk" && row.ref_type === "inspection" && can(perms, "inspection", "assign")
      && (can(perms, "inspection", "view") || can(perms, "md_quality", "view") || can(perms, "qc", "view"))) {
    return { ...row, action_kind: "assign_inspection" };
  }
  return undefined;
}

function barisRoleDesk(row, queueId, desk, perms) {
  if (desk === "warehouse_admin") {
    const g = barisGudang(row, queueId, perms);
    if (g) return g;
  }
  // `POST /inspections` — `inspection.create` (backend/routers/inspections.py:221); hanya Meja Gudang. Tanpa izin →
  // pindah layar ke QC & Inspeksi (`rowLink`, `link_view: "inspections"`).
  if (row.action_kind === "create_qc_spk") {
    return desk === "warehouse_admin" && can(perms, "inspection", "create") ? row : { ...row, action_kind: "open" };
  }
  if (desk === "me" && LIHAT_SALES.includes(queueId)) return { ...row, action_kind: "view" };
  // Izin = `CAN_DECIDE` dialog = pemeriksaan server:
  //  · SO   `POST /sales-orders/{id}/approvals/{aid}/decide` — `order.approve` (backend/routers/so_approvals.py:302);
  //         `approval_id` hanya dikirim bila langkahnya milik pelaku (`role_desk_service._so_approval_id`);
  //  · PO   `POST /purchase-orders/{id}/approve|reject` — `purchase_order.approve` (routers/purchase_orders.py:911);
  //  · retur `POST /sales-returns/{id}/approve` — `sales_return.approve` (routers/sales_returns.py:363),
  //         `POST /purchase-returns/{id}/approve` — `purchase_return.approve` (routers/purchase_returns.py:134);
  //  · harga `POST /price-approvals/{id}/approve` — `price_approval.approve` (routers/price_approvals.py:382);
  //  · opname `POST /cycle-count/sessions/{id}/approve|reject` — `inventory.approve_count` (routers/cycle_count.py:311).
  if (PUTUS_DI[queueId] === desk) {
    const item = approvalItemOf(row, queueId);
    if (item && can(perms, ...CAN_DECIDE[item.kind])) return { ...row, action_kind: "decide_approval" };
  }
  return row;
}

/** Antrean server → antrean meja (baris ditukar aksinya menurut izin). `desk` = kunci meja `RoleDesk`. */
export function roleDeskQueues(queues, desk, perms) {
  return (Array.isArray(queues) ? queues : []).map((q) => ({
    ...q, rows: (Array.isArray(q.rows) ? q.rows : []).map((r) => barisRoleDesk(r, q.id, desk, perms)),
  }));
}
