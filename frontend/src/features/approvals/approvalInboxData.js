/**
 * approvalInboxData — pemuat data Pusat Persetujuan (diekstrak dari `ApprovalInbox.jsx`, fase 3 · P3, < 500 baris).
 *
 * Satu panggilan `loadInbox()` → `{ items, amendments, backlog, unavailable }`:
 *  · `items`       — baris daftar inbox (SO nilai/kredit/harga, PO, harga khusus mandiri, retur, opname, kredit
 *                    pelanggan), terurut dari yang paling lama menunggu.
 *  · `amendments`  — amandemen menunggu keputusan. D-06: TIDAK masuk daftar (keputusannya hanya di Pusat Amandemen);
 *                    dipakai untuk hitungan kartu tautan tab "Amandemen".
 *  · `backlog`     — ringkasan SELURUH antrean (`GET /approvals/backlog`, sumber sama dengan KPI beranda).
 *  · `unavailable` — kategori yang GAGAL dibaca (izin/jaringan) — disebut di layar, bukan diam-diam kosong.
 *
 * PR-T7 (tabel 2) — `loadInbox(perms)`: hanya kategori yang izin lihatnya DIPEGANG yang dipanggil (pasangan yang sama
 * dengan gerbang endpoint-nya). Kategori di luar izin peran bukan "gagal dibaca" → tidak dihitung "belum lengkap"
 * (dulu enam kategori dijawab 403 untuk peran penagihan dan layar memperingatkan "Daftar ini belum lengkap").
 */
import { Tag, ShoppingCart, RotateCcw, ClipboardCheck, ShieldCheck, CreditCard, FileEdit, Ban } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can, roleLabel } from "../../config/roles";
import { formatCurrency } from "../../utils/formatters";
import { HARGA_BELUM } from "../purchasing/hargaRetur";
import { docGrandTotal, docPpn } from "../../utils/taxBreakdown";
import { discountInfo } from "../sales/priceApprovals/priceApprovalText";
import { SO_DEAD_STATUSES } from "./inboxTabs";

// Warna jenis = token bersama (tanpa warna sendiri).
export const NADA = {
  info: { fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  ok: { fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  warn: { fg: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  danger: { fg: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
  special: { fg: "var(--kn-special-text)", bg: "var(--kn-special-soft)" },
};
// kind → tampilan (label, ikon, warna) + tab grup
export const KIND_META = {
  so_nilai:         { label: "SO · Nilai Pesanan",  icon: ShieldCheck,    ...NADA.special, group: "sales_order" },
  so_kredit:        { label: "SO · Kredit",       icon: CreditCard,     ...NADA.danger, group: "sales_order" },
  so_special_price: { label: "SO · Harga Khusus", icon: Tag,            ...NADA.warn, group: "sales_order" },
  po:              { label: "PO Pembelian",  icon: ShoppingCart,   ...NADA.info, group: "po" },
  price:           { label: "Harga Khusus",  icon: Tag,            ...NADA.special, group: "price" },
  sales_return:    { label: "Retur Penjualan",    icon: RotateCcw,      ...NADA.warn, group: "returns" },
  purchase_return: { label: "Retur Pembelian",    icon: RotateCcw,      ...NADA.info, group: "returns" },
  cycle:           { label: "Stok Opname",   icon: ClipboardCheck, ...NADA.ok, group: "cycle" },
  // IA 2026-10 (B9) — override kredit pelanggan (dulu hanya di CRM › Persetujuan Kredit).
  credit:          { label: "Izin Kredit", icon: CreditCard, ...NADA.info, group: "credit" },
  // BTP-7 — permintaan batal / tutup sisa pesanan; diputus di rincian pesanan (bilah persetujuan).
  so_cancel:       { label: "Batal / Tutup Sisa", icon: Ban, ...NADA.danger, group: "so_cancel" },
  // FASE G-1 — koreksi angka dokumen keuangan; D-06: hanya untuk tampilan sisa (tidak dirender di daftar).
  amendment:       { label: "Amandemen Dokumen", icon: FileEdit,   ...NADA.special, group: "amendment" },
};

/** Siapa yang diminta memutus: butir ber-`role` = nama peran; butir tanpa `role` (pembatalan pesanan) diputus oleh
 * pemegang IZIN, bukan peran tertentu (02_STANDAR Z2) — teksnya berbasis izin. */
export const butuhLabel = (it) => (it?.role ? roleLabel(it.role) : (it?.needs || roleLabel("manager")));

/** Tipe entri langkah SO (`pending_approvals[].type`) → kunci `KIND_META`; dipakai juga dialog meja (`roleDeskActions`). */
export const SO_KIND_BY_TYPE = { nilai: "so_nilai", kredit: "so_kredit", special_price: "so_special_price" };

/**
 * Jenis keputusan → izin yang membolehkan tombol keputusan tampil (server tetap penjaga akhir). Satu peta untuk
 * `ApprovalDecisionModal` (diekspor ulang di sana) dan meja (`desks/roleDeskActions.js`) — di modul data ini agar modul
 * murni tidak bergantung pada komponen dialog.
 */
export const CAN_DECIDE = {
  so: ["order", "approve"],
  po: ["purchase_order", "approve"],
  price: ["price_approval", "approve"],
  sales_return: ["sales_return", "approve"],
  purchase_return: ["purchase_return", "approve"],
  cycle: ["inventory", "approve_count"],
  amendment: ["finance_amendment", "approve"],
  credit: ["customer", "update"],
};
const arr = (d) => (Array.isArray(d) ? d : (Array.isArray(d?.items) ? d.items : []));
const byAt = (a, b) => new Date(a.at || 0) - new Date(b.at || 0);

// Izin lihat tiap kategori = gerbang endpoint-nya ("salah satu dari" → salah satu pasangan cukup).
const QUEUE_PERMS = [["order", "approve"], ["approval", "view"]];   // /approvals/queue, /approvals/backlog
export const CATEGORY_PERMS = {
  "Pesanan Penjualan": QUEUE_PERMS,
  "Pembelian (PO)": [["purchase_order", "view"]],
  "Harga Khusus": [["price_approval", "view"]],
  "Retur Penjualan": [["sales_return", "view"], ["wms", "scan"], ["qc", "inspect"]],
  "Retur Pembelian": [["purchase_return", "view"]],
  "Stock Opname": [["inventory", "cycle_count"]],
  "Amandemen": [["finance_amendment", "propose"]],
  "Ringkasan Antrean": QUEUE_PERMS,
  "Pembatalan Pesanan": [["order", "approve_cancel"]],   // BTP-7 — GET /sales-orders/cancel-requests
  "Kredit Pelanggan": [["credit_override", "view"]],   // CR-T3 — GET /credit-overrides (dulu customer.view)
};

export async function loadInbox(perms) {
  const gagal = [];
  const boleh = (label) => (CATEGORY_PERMS[label] || []).some(([m, a]) => can(perms, m, a));
  /** Ambil satu sumber; catat namanya bila tak boleh/gagal (bukan diam-diam kosong). Tanpa izin lihat = tidak dipanggil. */
  const grab = (label, call) => (!boleh(label) ? Promise.resolve({ data: [], _skipped: true }) : call().catch((e) => {
    gagal.push(label);
    return { data: [], _failed: e };
  }));
  const [queueRes, poRes, prRes, srRes, purRes, ccRes, amdRes, blRes, coRes, bcRes] = await Promise.all([
    grab("Pesanan Penjualan", () => axios.get(`${API}/approvals/queue`)),
    grab("Pembelian (PO)", () => axios.get(`${API}/purchase-orders`, { params: { status: "waiting_approval" } })),
    grab("Harga Khusus", () => axios.get(`${API}/price-approvals`, { params: { status: "pending" } })),
    grab("Retur Penjualan", () => axios.get(`${API}/sales-returns`, { params: { status: "pending_approval" } })),
    grab("Retur Pembelian", () => axios.get(`${API}/purchase-returns`, { params: { status: "pending_approval" } })),
    grab("Stock Opname", () => axios.get(`${API}/cycle-count/sessions`, { params: { status: "submitted", limit: 500 } })),
    grab("Amandemen", () => axios.get(`${API}/amendments`, { params: { status: "pending_approval" } })),
    // FASE F-6 — `?oldest=` sekalian membawa DOKUMEN paling lama menunggu dari SEMUA antrean (termasuk antrean
    // yang layar ini tidak muat: transfer gudang, kontrabon, permintaan internal, cuti, lembur, …).
    grab("Ringkasan Antrean", () => axios.get(`${API}/approvals/backlog`, { params: { oldest: 50 } })),
    grab("Kredit Pelanggan", () => axios.get(`${API}/credit-overrides`, { params: { status: "pending" } })),
    grab("Pembatalan Pesanan", () => axios.get(`${API}/sales-orders/cancel-requests`, { params: { status: "pending" } })),
  ]);

  // FASE 5 — Sales Order approvals (SSOT pending_approvals): nilai / kredit / harga khusus.
  // Fase 4 · R5 — entri milik SO mati (batal/kedaluwarsa) tidak ikut: sama dengan baris antrean `sales_order` server.
  const liveSo = arr(queueRes.data).filter((q) => !SO_DEAD_STATUSES.includes(q.order_status));
  const soApprovals = liveSo.map((q) => ({
    kind: SO_KIND_BY_TYPE[q.type] || "so_nilai",
    id: q.id, orderId: q.order_id,
    title: q.order_number || "Sales Order",
    subtitle: q.customer_name || "Customer",
    meta: q.type === "special_price"
      ? `${q.product_name || "Item"} · ${formatCurrency(q.normal_price)} → ${formatCurrency(q.requested_price)}`
      : (q.reason || q.type_label || ""),
    amount: q.type === "special_price" ? q.requested_price : (q.amount ?? q.grand_total),
    requester: q.requested_by, role: q.required_role || "manager",
    at: q.requested_at, isSO: true,
  }));
  // ID SO yang punya approval khusus harga lewat SSOT (untuk dedup dgn price_approvals lama).
  const soPriceRefIds = new Set(liveSo.filter((q) => q.type === "special_price").map((q) => q.ref_id));

  const pos = arr(poRes.data).filter((p) => p.status === "waiting_approval").map((p) => ({
    kind: "po", id: p.id, title: p.po_number, subtitle: p.supplier_name,
    meta: `${p.warehouse_name || ""} · ${p.items?.length || 0} item`,
    // Keputusan pemilik K-03 — nilai PO = termasuk PPN, sama dengan layar Persetujuan Pembelian dan surat PO.
    amount: docGrandTotal(p), amountNote: docPpn(p) > 0 ? "termasuk PPN" : "", requester: p.created_by, role: p.required_approval_role,
    at: p.created_at, target: "purchase-approval",
  }));

  // Harga khusus STANDALONE saja (yang TIDAK tertaut SO) — yang tertaut SO tampil di grup Sales Order.
  const prices = arr(prRes.data).filter((p) => !p.so_id && !soPriceRefIds.has(p.id)).map((p) => ({
    kind: "price", id: p.id, title: p.product_name || p.sku, subtitle: p.customer_name,
    // UAT 24 Okt (audit UI tahap 2, dari G2-02) — harga di ATAS normal dulu "(--3064%)"; kini "+3.064% di atas harga normal".
    meta: `${formatCurrency(p.normal_price)} → ${formatCurrency(p.requested_price)}${discountInfo(p.discount_percent) ? ` (${discountInfo(p.discount_percent).long})` : ""}`,
    amount: p.requested_price, requester: p.requested_by_name || p.requested_by, role: "manager",
    at: p.created_at, target: "price-approvals",
  }));

  const salesReturns = arr(srRes.data).filter((r) => r.status === "pending_approval").map((r) => ({
    kind: "sales_return", id: r.id, title: r.number, subtitle: r.customer_name || "Customer",
    meta: `Order ${r.order_number || "—"} · ${r.items?.length || 0} item`,
    amount: null, requester: r.created_by, role: "manager",
    at: r.created_at, target: "returns",
  }));

  const purchaseReturns = arr(purRes.data).filter((r) => r.status === "pending_approval").map((r) => ({
    kind: "purchase_return", id: r.id, title: r.number, subtitle: r.supplier_name || "Supplier",
    meta: `${r.po_number ? `dari ${r.po_number} · ` : ""}${r.items?.length || 0} item${r.harga_belum_diisi ? ` · ${HARGA_BELUM.toLowerCase()}` : ""}`,
    amount: r.harga_belum_diisi ? null : r.total_amount, requester: r.created_by, role: "manager",
    at: r.created_at, target: "purchase-returns",
  }));

  const cycleCounts = arr(ccRes.data).filter((s) => s.status === "submitted").map((s) => ({
    kind: "cycle", id: s.id, title: s.name || "Cycle Count", subtitle: s.warehouse_name || "Gudang",
    meta: `${s.item_count ?? s.items?.length ?? 0} item dihitung`,
    amount: null, requester: s.submitted_by || s.created_by, role: "manager",
    at: s.submitted_at || s.created_at, target: "wms-cycle", targetView: "operations", targetTab: "cycle",
  }));

  // Fase 4 · R5 — hanya override MANDIRI (tanpa SO). Yang tertaut SO = entri kredit SO itu (grup Pesanan Penjualan,
  // diputus lewat entri SO supaya status SO ikut) — dulu tampil DUA kali; sama dengan baris `credit_override` server.
  // CR-T3 — izin lingkup pesanan yang diajukan dari kartu pelanggan/checkout (tanpa entri persetujuan di pesanan) ikut di
  // sini; yang punya entri persetujuan pesanan (`has_so_entry`, atau izin lama ber-pesanan) diputus lewat entri itu.
  const credits = arr(coRes.data).filter((c) => !c.order_id || (c.scope === "pesanan" && !c.has_so_entry)).map((c) => ({
    kind: "credit", id: c.id, title: c.customer_name || "Pelanggan",
    subtitle: c.order_number || c.reason_label || c.reason || "Izin kredit",
    meta: c.reason || "", amount: c.amount ?? c.requested_amount ?? null,
    requester: c.requested_by, role: "manager", at: c.created_at,
    // MN-T1 — sub-tab CRM "Persetujuan Kredit" kini Keuangan › Piutang › Kredit & Plafon.
    target: "ar-aging", targetView: "credit-overrides",
  }));

  // BTP-7 — satu permintaan = satu butir; "Tinjau" membuka rincian pesanan (keputusan di bilah persetujuan pesanan).
  const cancels = arr(bcRes.data).map((c) => ({
    kind: "so_cancel", id: c.request_id, orderId: c.order_id, openOrder: true,
    title: c.number || "Pesanan", subtitle: c.customer_name || "Pelanggan",
    meta: `${c.action === "close_remaining" ? "Tutup sisa" : "Batal"}${c.reason ? ` · ${c.reason}` : ""}`,
    amount: c.amount ?? null, requester: c.requested_by, needs: "persetujuan pembatalan", at: c.requested_at,
  }));

  const items = [...soApprovals, ...pos, ...prices, ...salesReturns, ...purchaseReturns, ...cycleCounts, ...credits, ...cancels]
    .sort(byAt);
  return {
    items,
    amendments: arr(amdRes.data),
    backlog: blRes?.data && !Array.isArray(blRes.data) ? blRes.data : null,
    unavailable: gagal,
  };
}
