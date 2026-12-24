/**
 * paymentApi — FASE G-2 · jembatan tipis ke endpoint **Rencana Pembayaran & Denda**.
 *
 * Tanpa React (pola `amendmentApi.js` / `traceApi.js`) supaya panel detail SO bisa
 * mengimpornya tanpa menarik bundel layar keuangan.
 */
import axios, { API } from "../../../services/apiClient";
import { formatCurrency } from "../../../utils/formatters";
import { moneyPatch, moneyPost } from "../../../utils/moneyRequest";

/* PK-12 — semua tulis ke jalur uang (rencana bayar, denda, selisih) lewat `moneyPost`/`moneyPatch`; argumen terakhir
 * `key` = Idempotency-Key dari `useIntentKey` pemanggil (kirim ulang isi sama → server memutar ulang jawaban pertama).
 * `previewPlan` & `assessVariance` hanya menghitung (tanpa efek): lewat pintu yang sama, pemanggil tidak wajib berkunci. */

export const PENALTY_STATUS_META = {
  draft: { label: "Usulan (belum berjurnal)", fg: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  issued: { label: "Terbit (berjurnal)", fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  adjusted: { label: "Nominal diubah", fg: "var(--kn-action)", bg: "var(--kn-special-soft)" },
  waived: { label: "Dibebaskan", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
  paid: { label: "Sudah dibayar", fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
};

export function penaltyMeta(status) {
  return PENALTY_STATUS_META[status] || { label: status || "—", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" };
}

export const LINE_STATUS_META = {
  open: { label: "Belum dibayar", fg: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  partial: { label: "Sebagian", fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  paid: { label: "Lunas", fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
};

export function lineMeta(status) {
  return LINE_STATUS_META[status] || LINE_STATUS_META.open;
}

export function errText(e, fallback = "Terjadi kesalahan.") {
  return e?.response?.data?.detail || e?.message || fallback;
}

export function money(n) {
  return formatCurrency(n);   // 23 Okt — format rupiah baku
}

export async function fetchMeta(entityId = "", customerId = "") {
  const r = await axios.get(`${API}/payment-plans/meta`, {
    params: { entity_id: entityId && entityId !== "all" ? entityId : "", customer_id: customerId },
  });
  return r.data || {};
}

export async function previewPlan(body, key) {
  const r = await moneyPost(`${API}/payment-plans/preview`, body, key);
  return r.data || {};
}

export async function planByDoc(docType, docId) {
  const r = await axios.get(`${API}/payment-plans/by-doc/${docType}/${docId}`);
  return r.data || {};
}

export async function createPlan(body, key) {
  const r = await moneyPost(`${API}/payment-plans`, body, key);
  return r.data || {};
}

export async function updatePlan(planId, body, key) {
  const r = await moneyPatch(`${API}/payment-plans/${planId}`, body, key);
  return r.data || {};
}

export async function voidPlan(planId, reason, key) {
  const r = await moneyPost(`${API}/payment-plans/${planId}/void`, { reason }, key);
  return r.data || {};
}

export async function accrueNow(planId, key) {
  const r = await moneyPost(`${API}/payment-plans/${planId}/accrue`, null, key);
  return r.data || {};
}

export async function listPlans(params = {}) {
  const r = await axios.get(`${API}/payment-plans`, { params });
  return r.data || { items: [] };
}

export async function listPenalties(params = {}) {
  const r = await axios.get(`${API}/penalties`, { params });
  return r.data || { items: [], stats: {} };
}

export async function issuePenalty(id, key) {
  const r = await moneyPost(`${API}/penalties/${id}/issue`, null, key);
  return r.data || {};
}

export async function waivePenalty(id, body, key) {
  const r = await moneyPost(`${API}/penalties/${id}/waive`, body, key);
  return r.data || {};
}

export async function adjustPenalty(id, body, key) {
  const r = await moneyPost(`${API}/penalties/${id}/adjust`, body, key);
  return r.data || {};
}

// PK-08 — bayar denda lewat kas: rekening wajib + Idempotency-Key (kirim ulang tidak mencatat dua kali).
export async function payPenalty(id, body, key = "") {
  const r = await moneyPost(`${API}/penalties/${id}/pay`, body, key);
  return r.data || {};
}

/** PK-08 — rekening aktif milik PT nota denda (penerima pembayaran denda). */
export async function penaltyAccounts(entityId) {
  const r = await axios.get(`${API}/bank-accounts`, { params: entityId ? { entity_id: entityId } : {} });
  return (r.data || []).filter((a) => a.status !== "inactive" && a.is_active !== false
    && (!entityId || a.entity_id === entityId));
}

/* ── FASE G-3 — Selisih Pembayaran (lebih & kurang bayar) ───────────────────
 * Setiap selisih di luar toleransi WAJIB punya keputusan berlabel. Jembatan ini
 * dipakai dialog di layar kwitansi maupun antrean "Selisih Bayar" di Keuangan.
 */
export const VARIANCE_KIND_META = {
  outstanding: { label: "Sisa tetap jadi piutang", fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  reschedule: { label: "Jadwal diubah", fg: "var(--kn-action)", bg: "var(--kn-special-soft)" },
  writeoff: { label: "Sisa dihapus", fg: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
  deposit: { label: "Jadi deposit pelanggan", fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  allocate: { label: "Dialokasikan ke pesanan lain", fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  refund: { label: "Dana dikembalikan", fg: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  rounding_writeoff: { label: "Pembulatan — sisa dihapus", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
  rounding_deposit: { label: "Pembulatan — jadi deposit", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
  ap_outstanding: { label: "Sisa tetap hutang supplier", fg: "var(--kn-action)", bg: "var(--kn-action-soft)" },
  ap_writeoff: { label: "Sisa hutang ditutup", fg: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
  ap_advance: { label: "Jadi uang muka supplier", fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  ap_rounding_writeoff: { label: "Pembulatan — hutang ditutup", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
  ap_rounding_advance: { label: "Pembulatan — uang muka", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
};

export function varianceKindMeta(kind) {
  return VARIANCE_KIND_META[kind] || { label: kind || "—", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" };
}

export const DIRECTION_META = {
  under: { label: "Kurang bayar", fg: "var(--kn-danger-text)", bg: "var(--kn-danger-soft)" },
  over: { label: "Lebih bayar", fg: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  rounding: { label: "Pembulatan", fg: "var(--kn-text-2)", bg: "var(--kn-neutral-soft)" },
  none: { label: "Pas", fg: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
};

export function directionMeta(dir) {
  return DIRECTION_META[dir] || DIRECTION_META.none;
}

export async function varianceMeta(entityId = "", customerId = "") {
  const r = await axios.get(`${API}/payment-variances/meta`, {
    params: { entity_id: entityId && entityId !== "all" ? entityId : "", customer_id: customerId },
  });
  return r.data || {};
}

export async function assessVariance(body, key) {
  const r = await moneyPost(`${API}/payment-variances/assess`, body, key);
  return r.data || {};
}

export async function listVariances(params = {}) {
  const r = await axios.get(`${API}/payment-variances`, { params });
  return r.data || { items: [], pending: [], stats: {} };
}

export async function pendingVariances(params = {}) {
  const r = await axios.get(`${API}/payment-variances/pending`, { params });
  return r.data || { items: [] };
}

export async function varianceByReceipt(receiptId) {
  const r = await axios.get(`${API}/payment-variances/receipt/${receiptId}`);
  return r.data || {};
}

export async function decideVariance(receiptId, body, key) {
  const r = await moneyPost(`${API}/payment-variances/receipt/${receiptId}/decide`, body, key);
  return r.data || {};
}

export async function reverseVariance(decisionId, reason, key) {
  const r = await moneyPost(`${API}/payment-variances/${decisionId}/reverse`, { reason }, key);
  return r.data || {};
}
