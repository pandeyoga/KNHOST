// F4 — SSOT Status SO 2-level (MIRROR backend services/so_status.py) untuk FE.
// STAGE (induk linear) + SUB-STATUS (anak kontekstual). Dipakai sebagai FALLBACK
// bila backend belum mengirim `stage`/`sub_status` (order legacy). Kode menang:
// bila BE mengirim field, FE memakainya apa adanya.
// Fase 4 · R8 (keputusan pemilik #2, 26 Okt 2026) — "Pending" (dulu "Backorder"/"Menunggu stok") = SO berstatus
// `waiting_stock` SAJA (`menunggu_stok`); SO tahap lain yang masih bersisa = `sebagian_menunggu_stok` ("Sebagian Pending"),
// sama dengan `features/orders/soStatusView.hasPartialBackorder` & `alert_ops_service.BACKORDER_STATUS`.

export const STAGE_FLOW = ["Reserved", "Approved", "Confirmed", "Picked", "Shipped", "Delivered"];
export const STAGE_CANCELLED = "Cancelled";

export const SUBSTATUS_LABELS = {
  menunggu_validasi: "Belum diverifikasi Admin Sales",
  menunggu_approval_nilai: "Menunggu approval nilai",
  menunggu_approval_kredit: "Menunggu approval kredit",
  menunggu_approval_harga: "Menunggu approval harga khusus",
  menunggu_approval_makloon: "Menunggu approval stok cadangan makloon",
  menunggu_persetujuan_bayar_sample: "Menunggu persetujuan bayar sample (Finance/Admin Sample)",
  siap_disahkan: "Siap disahkan",
  menunggu_stok: "Pending (menunggu barang)",           // status `waiting_stock` (R8), atau disetujui tanpa satu roll pun (PP-28)
  barang_dilepas: "Barangnya sudah dilepas",            // draf lama; Pesan ulang barangnya di rincian pesanan (PP-28)
  sebagian_menunggu_stok: "Sebagian Pending",     // SO tahap lain yang masih bersisa kurang stok (R8)
  siap_confirm: "Stok siap — bisa dikonfirmasi",
  siap_pick: "Siap diambil (gudang)",
  sedang_pick: "Sedang dipick",
  sebagian_dipick: "Sebagian dipick",
  siap_kirim: "Siap kirim",
  sebagian_dikirim: "Sebagian dikirim",
  dibatalkan: "Dibatalkan",
  kedaluwarsa: "Kedaluwarsa",
  tahan_kredit: "Tahan kredit",                        // CR-T3 — `credit_hold` (gerbang kredit menahan pesanan)
  menunggu_bayar: "Menunggu bayar",                    // LB-T2 — `pay_hold` (wajib bayar dulu, dicek Finance)
};

export function subStatusLabel(key) {
  return SUBSTATUS_LABELS[key] || String(key || "").replaceAll("_", " ");
}

/** PP-28 (C19) — yang tercatat sudah penuh, tetapi lewat giro atau cek yang belum cair: yang ditunggu bank, bukan bayaran toko. */
const lewatGiro = (o) => Number(o?.grand_total || 0) > 0 && Number(o?.paid_total || 0) + 0.01 >= Number(o.grand_total)
  && (o.payments || []).some((p) => ["giro", "cek", "bilyet_giro"].includes(p.method) && Number(p.amount || 0) > 0 && !p.reversed_by);

/** Kalimat alasan berhenti untuk satu pesanan: sama dengan `subStatusLabel`, kecuali menunggu bayar yang sebenarnya menunggu cair. */
export const labelAlasan = (order, key) => (key === "menunggu_bayar" && lewatGiro(order) ? "Menunggu giro cair" : subStatusLabel(key));

// Meta stage: label tampil + class warna (mengikuti palet status-pill existing).
export const STAGE_META = {
  Reserved: { label: "Dipesan", cls: "stage-reserved" },
  Approved: { label: "Disetujui", cls: "stage-approved" },
  Confirmed: { label: "Terkonfirmasi", cls: "stage-confirmed" },
  Picked: { label: "Sudah Diambil", cls: "stage-picked" },
  // Cek UI UAT v3 (S2) — dulu tampil "Shipped"/"Delivered" (Inggris) di kolom TAHAP & lencana detail.
  Shipped: { label: "Dikirim", cls: "stage-shipped" },
  Delivered: { label: "Selesai", cls: "stage-delivered" },
  Cancelled: { label: "Dibatalkan", cls: "stage-cancelled" },
};

// Label panjang untuk timeline (lebih deskriptif).
export const STAGE_LABEL_LONG = {
  Reserved: "Dipesan",
  Approved: "Disetujui",
  Confirmed: "Terkonfirmasi (stok dikunci)",
  Picked: "Sudah diambil (siap kirim)",
  Shipped: "Dikirim",
  Delivered: "Selesai (diterima)",
};

export function stageMeta(stage) {
  return STAGE_META[stage] || { label: stage || "—", cls: "stage-reserved" };
}

export function stageIndex(stage) {
  return STAGE_FLOW.indexOf(stage); // -1 bila Cancelled / unknown
}

/** G5-C — Admin Sales sudah memeriksa pesanan ini (cermin `so_status.sudah_diverifikasi`). */
export const sudahDiverifikasi = (o) => Boolean(o?.admin_verified) || o?.verification?.status === "verified";

function approvalSubs(order) {
  const subs = [];
  const map = {
    nilai: "menunggu_approval_nilai",
    kredit: "menunggu_approval_kredit",
    special_price: "menunggu_approval_harga",
    makloon: "menunggu_approval_makloon",
    pembayaran_sampel: "menunggu_persetujuan_bayar_sample",
  };
  for (const pa of order.pending_approvals || []) {
    if (pa.status === "pending") subs.push(map[pa.type] || "menunggu_approval_nilai");
  }
  if (!subs.length && order.required_approval_role) subs.push("menunggu_approval_nilai");
  return subs.length ? subs : ["menunggu_validasi"];
}

// CR-T3 — "Tahan kredit" mendahului alasan lain selama pesanan belum selesai dikirim (mirror backend).
// LB-T2 — `pay_hold` pada pesanan Disetujui → "Menunggu bayar" menggantikan "Stok siap — bisa dikonfirmasi".
const HOLD_SKIP = ["cancelled", "expired", "done", "delivered", "shipped", "dispatched"];
export function deriveStageSub(order) {
  const [stage, base] = deriveStageSubBase(order);
  const o = order || {};
  // C5 — tugas gudangnya menunggu bayar (`tugas_tertahan`) juga "Menunggu bayar" (mirror backend)
  const subs = (o.pay_hold && o.status === "approved") || ((o.tugas_tertahan?.sebab || []).includes("bayar") && !HOLD_SKIP.includes(o.status || ""))
    ? ["menunggu_bayar", ...base.filter((k) => k !== "menunggu_bayar" && k !== "siap_confirm")] : base;
  return o.credit_hold && !HOLD_SKIP.includes(o.status || "") ? [stage, ["tahan_kredit", ...subs.filter((k) => k !== "siap_confirm")]] : [stage, subs];
}

/** Sebab "Tahan kredit" di tengah kalimat, mengikuti alasan yang tersimpan di pesanannya (cermin `syarat_kirim.sebab_kredit`). Plafon hanya
 *  menahan di gudang bila pengaturannya dinyalakan, jadi hanya disebut bila memang itu sebabnya. */
const SEBAB_KREDIT = { TELAT: "pelanggan menunggak", LEWAT_PLAFON: "batas kredit pelanggan terlampaui", BLOKIR_MANUAL: "pelanggan sedang diblokir" };
export const sebabKredit = (o) => (o?.credit_hold_info?.reasons || []).map((r) => SEBAB_KREDIT[r.code]).filter(Boolean).join(" dan ") || "menunggu izin kredit";

/** Masa pesannya masih bisa habis: belum disetujui dan barangnya tidak sedang menunggu syarat bayar (cermin `inventory_service.expire_old_reservations`). */
export const masaPesanBerjalan = (o) => Boolean(o?.reservation_expires_at) && !o.tugas_tertahan && ["reserved", "waiting_approval"].includes(o.status);

/** PP-28 (C32) — barangnya ditahan menurut batas menunggu manajer (cermin `masa_tahan.menunggu`). */
export const menungguPutusan = (o) => ["reserved", "waiting_approval"].includes(o?.status)
  && (o.pending_approvals || []).some((p) => p.status === "pending" && p.type !== "pembayaran_sampel");

/** Tidak ada satu roll pun yang ditahan (cermin `so_status._tanpa_barang`). */
export const tanpaBarang = (o) => Array.isArray(o.allocations) && !o.allocations.some((a) => Number(a.quantity || 0) > 0.001);

// Mirror backend derive_stage_substatus(order) → [stage, [sub_status]].
function deriveStageSubBase(order) {
  const o = order || {};
  const status = o.status || "reserved";
  // KN-D14 (mirror BE) — baris backorder `fulfilled` tetap di daftar: hitung yang sisa qty-nya > 0.
  const hasBo = Boolean(o.has_backorder)
    || (o.backorders || []).some((b) => Number(b.backorder_qty || 0) > 0.001 && b.status !== "fulfilled");
  const bo = hasBo ? ["sebagian_menunggu_stok"] : [];   // Trial 22 Okt (E4) / R8 — sisa kurang stok di tahap lain
  const apprReq = Boolean(o.approval_required);
  switch (status) {
    case "cancelled": return ["Cancelled", ["dibatalkan"]];
    case "expired": return ["Cancelled", ["kedaluwarsa"]];
    case "done":
    case "delivered": return ["Delivered", []];
    case "shipped":
    case "dispatched": return ["Shipped", []];
    case "partially_shipped": return ["Shipped", ["sebagian_dikirim", ...bo]];
    case "picked": return ["Picked", ["siap_kirim"]];
    case "partially_picked": return ["Picked", ["sebagian_dipick", ...bo]];
    case "confirmed": return ["Confirmed", ["siap_pick", ...bo]];
    case "approved": return hasBo && tanpaBarang(o) ? ["Approved", ["menunggu_stok"]] : hasBo ? ["Approved", ["sebagian_menunggu_stok"]] : ["Approved", ["siap_confirm"]];
    case "waiting_approval": return ["Reserved", approvalSubs(o)];
    case "waiting_stock": return ["Reserved", ["menunggu_stok"]];
    case "draft": return ["Reserved", ["barang_dilepas"]];   // PP-28 — pesanan lama yang barangnya sudah dilepas
    case "reserved": return ["Reserved", [apprReq && !sudahDiverifikasi(o) ? "menunggu_validasi" : "siap_disahkan"]];
    default: return ["Reserved", []];
  }
}

// Gunakan field BE bila ada (SSOT); jika tidak, derive (fallback aman).
export function getStage(order) {
  if (order && order.stage) return order.stage;
  return deriveStageSub(order)[0];
}

// R8 — `sub_status` tersimpan sebelum keputusan pemilik #2 (atau dari backend lama) bisa menyebut `menunggu_stok` untuk
// SO tahap lain → dibaca "Sebagian Pending" (mirror `so_status.read_sub_status`).
function readSubStatus(order) {
  let subs = order.sub_status;
  if (order.status === "draft") return ["barang_dilepas"];
  if (order.status === "reserved" && sudahDiverifikasi(order)) {
    subs = subs.map((k) => (k === "menunggu_validasi" ? "siap_disahkan" : k));   // tersimpan sebelum diperiksa
  }
  if (!order.status || order.status === "waiting_stock" || (order.status === "approved" && tanpaBarang(order))) return subs;
  return [...new Set(subs.map((k) => (k === "menunggu_stok" ? "sebagian_menunggu_stok" : k)))];
}

export function getSubStatus(order) {
  if (order && Array.isArray(order.sub_status)) return readSubStatus(order);
  return deriveStageSub(order)[1];
}
