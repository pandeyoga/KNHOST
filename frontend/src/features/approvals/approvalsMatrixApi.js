/**
 * approvalsMatrixApi (PS-20 / D-14) — satu pintu akses API **matriks persetujuan**.
 *
 * Layar "Persetujuan Saya" hanya MEMBACA antrean dari `/approvals/my-queue`, tetapi
 * KEPUTUSAN tetap dikirim ke endpoint dokumen aslinya (spesifikasi R&D, PR, pesanan
 * khusus) supaya tidak ada dua jalur penulisan status.
 * Semua path ditulis literal supaya lolos gate `verify_api_contract` CHECK B.
 */
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";

/** Matriks + tingkat + kebijakan penegakan yang berlaku. */
export const approvalMatrix = (params) =>
  axios.get(`${API}/approvals/matrix`, { params }).then((r) => r.data);

/** Antrean lintas tahap: apa yang menunggu keputusan saya. */
export const myApprovalQueue = (params) =>
  axios.get(`${API}/approvals/my-queue`, { params }).then((r) => r.data);

/** Jejak keputusan & pelanggaran (audit matriks). */
export const approvalMatrixLog = (params) =>
  axios.get(`${API}/approvals/matrix-log`, { params }).then((r) => r.data);

// ── Keputusan per tahap (endpoint dokumen asli) ──────────────────────────
export const approveSpec = (id, body) =>
  axios.post(`${API}/rnd/specs/${id}/approve`, body).then((r) => r.data);

export const rejectSpec = (id, body) =>
  axios.post(`${API}/rnd/specs/${id}/reject`, body).then((r) => r.data);

export const approvePr = (id, body) =>
  axios.post(`${API}/purchase-requisitions/${id}/approve`, body).then((r) => r.data);

export const rejectPr = (id, body) =>
  axios.post(`${API}/purchase-requisitions/${id}/reject`, body).then((r) => r.data);

// G1-H — order makloon di atas batas (tanpa PR, atau nilainya naik sesudah lahir): tahap yang sama dengan PR, pintunya di ordernya.
export const approveMakloonOrder = (id, body) =>
  axios.post(`${API}/makloon-orders/${id}/approve`, body).then((r) => r.data);

export const rejectMakloonOrder = (id, body) =>
  axios.post(`${API}/makloon-orders/${id}/reject`, body).then((r) => r.data);

/** Kabar sesudah satu putusan order makloon; yang bertingkat menyebut siapa berikutnya. */
export const kabarOrder = (o) => o.pesan || (o.approval_status === "pending"
  ? `${o.mko_number} disetujui di tingkat ini. Masih menunggu ${o.approval?.waiting_for || "tingkat berikutnya"}.` : `${o.mko_number} disetujui.`);

// PO Custom (pesanan khusus): BUKAN di sini — fase 3 · P3 (D-07) memakai `services/approvalDecisions.js`
// (satu dialog + endpoint `/special-orders/{id}/approve|reject` untuk Pesanan Khusus, HP & Matriks divisi).

// T8 — klaim selisih makloon menempel pada langkah SPK (butuh `step_seq`).
export const approveMakloonClaim = (id, body) =>
  axios.post(`${API}/makloon-orders/${id}/claim/approve`, body).then((r) => r.data);

export const rejectMakloonClaim = (id, body) =>
  axios.post(`${API}/makloon-orders/${id}/claim/reject`, body).then((r) => r.data);

/** Pesan galat yang bisa dibaca pemilik usaha (bukan stack trace) — SELALU kalimat (string). KODE (22 Des): ACC
 * spesifikasi tanpa induk artikel dijawab `detail` objek `{code: "INDUK_WAJIB", message}`; dulu objek itu diteruskan
 * apa adanya ke `setError` lalu dirender → React melempar "Objects are not valid as a React child". */
export function apiErr(e, fallback = "Terjadi kesalahan.") {
  return apiErrorText(e, fallback) || fallback;
}
