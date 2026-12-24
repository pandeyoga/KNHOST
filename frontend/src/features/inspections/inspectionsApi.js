/**
 * inspectionsApi — FASE I · satu pintu pemanggilan API **Inspeksi & QC** (`<ENT>/INS-#####`).
 *
 * Label & kelas warna ditaruh di sini (bukan di tiap komponen) supaya daftar, pop-up
 * rincian, dan pop-up isi hasil tidak pernah menyebut satu status/hasil dengan dua
 * nama berbeda — kelas cacat yang sudah tiga kali muncul di repo ini.
 *
 * CATATAN PENTING: kosakata **yang berlaku** (jenis · status · keputusan · hasil warna
 * & handfeel) tetap datang dari server lewat `inspectionsMeta()`. Peta di bawah hanya
 * cadangan untuk baris yang belum termuat metanya, karena kebijakan warna/handfeel
 * bisa berbeda per badan usaha dan layar tidak boleh menebaknya.
 */
import axios, { API } from "../../services/apiClient";
import { DOMAIN_LABELS } from "../../utils/statusVocab";
import { apiErrorText } from "../../utils/apiError";

export const apiText = apiErrorText;

/** Urutan papan — cermin `inspection_service.BOARD_ORDER`. */
export const INS_BOARD_ORDER = ["draft", "assigned", "in_progress", "done", "closed"];

// FIX-8 (KN_37 §8) — label status SPK dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "inspection", istilah
// sama persis). Lencana = StatusBadge (nada & ikon dari kosakata).
export const INS_STATUS_LABEL = DOMAIN_LABELS.inspection;

/** Kelas pil status — memakai kosakata `status-pill` yang sudah ada (tanpa warna baru). */
export const INS_STATUS_CLASS = {
  draft: "pill-muted",
  assigned: "pill-info",
  in_progress: "pill-warning",
  done: "pill-success",
  closed: "pill-muted",
};

export const INS_KIND_LABEL = {
  po_receipt: "Inspeksi Penerimaan PO",
  makloon_output: "Inspeksi Hasil Makloon",
  return_customer: "Inspeksi Retur Pelanggan",
  return_supplier: "Inspeksi Retur ke Supplier",
  replacement: "Inspeksi Barang Pengganti",
  random_check: "Cek Acak Stok",
  sales_order: "QC Permintaan Pesanan (SO)",
  qc_4point: "SPK QC 4-point",
};

/** Nama pendek untuk chip penyaring — judul panjang membuat bilah filter melipat. */
export const INS_KIND_SHORT = {
  po_receipt: "Penerimaan PO",
  makloon_output: "Hasil Makloon",
  return_customer: "Retur Penjualan (dari pelanggan)",
  return_supplier: "Retur Pembelian (ke pemasok)",
  replacement: "Barang Pengganti",
  random_check: "Cek Acak",
  sales_order: "QC Pesanan",
  qc_4point: "QC 4-point",
};

/** P05 IMP-16 — jenis yang warna & handfeel-nya milik MD Quality (cadangan bila meta belum termuat). */
export const MD_QUALITY_KINDS = ["po_receipt", "makloon_output"];

export const INS_COLOR_LABEL = {
  sesuai: "Sesuai sample",
  beda_shade: "Beda shade",
  tolak: "Warna ditolak",
};

export const INS_HANDFEEL_LABEL = {
  sesuai: "Sesuai sample",
  beda: "Beda rasa/konstruksi",
  tolak: "Handfeel ditolak",
};

export const INS_DECISION_LABEL = {
  terima: "Diterima seluruhnya",
  terima_sebagian: "Diterima sebagian",
  turun_grade: "Diterima dengan turun grade",
  tolak: "Ditolak",
};

/** Kelas pil untuk hasil banding sample: "sesuai" hijau, sisanya menuntut perhatian. */
export function resultPill(value) {
  if (!value) return "pill-muted";
  if (value === "sesuai") return "pill-success";
  if (value === "tolak") return "pill-danger";
  return "pill-warning";
}

export async function inspectionsMeta(entityId = "") {
  const r = await axios.get(`${API}/inspections/meta`, {
    params: entityId && entityId !== "all" ? { entity_id: entityId } : {},
  });
  return r.data || {};
}

export async function getInspection(id) {
  const r = await axios.get(`${API}/inspections/${id}`);
  return r.data || null;
}

export async function createInspection(payload) {
  const r = await axios.post(`${API}/inspections`, payload);
  return r.data || null;
}

export async function assignInspection(id, assigned_to, bagian = "", spk_date = "") {
  const r = await axios.post(`${API}/inspections/${id}/assign`,
    { assigned_to, bagian, spk_date });
  return r.data || null;
}

export async function startInspection(id) {
  const r = await axios.post(`${API}/inspections/${id}/start`, {});
  return r.data || null;
}

/** G3-C — petugas lain sudah mengisi roll ini sesudah layar dibuka (409 `BARIS_BERUBAH`) → hasilnya; selain itu `null`. */
export const hasilLain = (e) => { const d = e?.response?.data?.detail; return d?.code === "BARIS_BERUBAH" ? d.tercatat || {} : null; };
export const kalimatHasilLain = (t, tombol = "Simpan") => {
  const isi = [t.grade && `grade ${t.grade}`, t.points !== undefined && t.points !== null && `${t.points} poin`, t.decision && (t.decision === "tolak" ? "tidak lolos" : "lolos"),
    t.color_result && `warna ${INS_COLOR_LABEL[t.color_result] || t.color_result}`, t.handfeel_result && `handfeel ${INS_HANDFEEL_LABEL[t.handfeel_result] || t.handfeel_result}`, t.remark].filter(Boolean).join(", ");
  return `${t.by || "Petugas lain"} sudah memeriksa roll ini sesudah Anda membukanya${isi ? `: ${isi}` : ""}. Tekan ${tombol} sekali lagi bila hasil Anda yang dipakai, atau muat ulang untuk memakai hasil itu.`;
};
/** Tanda hasil yang sudah terlihat di layar ini; server menolak bila sementara itu ada hasil lain. */
export const sudahTerlihat = (line) => [line?.qc_at, line?.md_quality_at].filter(Boolean);

export async function inspectLine(id, lineId, payload) {
  const r = await axios.post(`${API}/inspections/${id}/lines/${lineId}/inspect`, payload);
  return r.data || null;
}

export async function releaseHold(id, lineId, reason) {
  const r = await axios.post(`${API}/inspections/${id}/lines/${lineId}/release-hold`,
    { reason });
  return r.data || null;
}

export async function rejectHold(id, lineId, reason) {
  const r = await axios.post(`${API}/inspections/${id}/lines/${lineId}/reject-hold`, { reason });
  return r.data || null;
}

/** G3-A — kunci kirim ulang (`useIntentKey`): SPK yang sama tidak terbit dua kali saat jaringan putus. */
const kepalaKunci = (kunci) => (kunci ? [{ headers: { "Idempotency-Key": kunci } }] : []);

/** Trial 22 Okt (E9) — SPK QC 4-point tersendiri: { inspection_id } | { task_id } | { roll_ids }. */
export async function createQc4point(payload, kunci) {
  const r = await axios.post(`${API}/inspections/qc-4point`, payload, ...kepalaKunci(kunci));
  return r.data || null;
}

export async function createRandomCheck(payload, kunci) {
  const r = await axios.post(`${API}/inspections/random-check`, payload, ...kepalaKunci(kunci));
  return r.data || null;
}

/** F-14 — `extra` = { reject_disposition, rejected_roll_ids } untuk SPK penerimaan PO (memutus karantina). */
export async function finishInspection(id, decision, remark = "", extra = {}) {
  const r = await axios.post(`${API}/inspections/${id}/finish`, { decision, remark, ...extra });
  return r.data || null;
}

export async function reopenInspection(id, reason) {
  const r = await axios.post(`${API}/inspections/${id}/reopen`, { reason });
  return r.data || null;
}

/**
 * Tugas QC yang BELUM punya SPK — jaring pengaman, bukan pintu kedua.
 *
 * Dokumen `po_receipt` lahir OTOMATIS saat barang masuk antrean QC. Daftar ini ada
 * supaya kalau otomatisasi itu pernah gagal (mis. penerimaan sebelum FASE I), kepala
 * gudang MELIHATNYA — bukan menemukannya setahun kemudian saat barang sudah terjual.
 */
export async function qcTasksWithoutDoc() {
  const r = await axios.get(`${API}/inspections/queue/qc-tasks`);
  return Array.isArray(r.data) ? r.data : [];
}

/**
 * Pilihan DOKUMEN SUMBER untuk pop-up "Buat SPK" — dilayani modul inspeksi SENDIRI.
 *
 * Versi pertama layar ini memanggil `/api/sales-returns`, `/api/purchase-returns`, dan
 * `/api/makloon-orders` langsung. Terukur 2026-08-23: petugas **gudang** — yang punya
 * `inspection.view` tetapi TIDAK punya `sales_return.view` — dijawab **403**, jadi
 * pemilih dokumennya mati tanpa satu kalimat penjelasan (`audit_sales_roles_ux`:
 * `warehouse → inspections → /sales-returns`). Menyembunyikan pemilihnya untuk gudang
 * bukan obat: penilaian layar memakai penutupan IMPOR, dan yang salah memang
 * arsitekturnya — pelajaran FASE D, "endpoint baru jangan menumpang modul API bersama".
 *
 * Jawabannya ringkas & seragam: `{ items: [{value, label, spk_number, spk_status}] }`
 * (nomor + nama pihak saja — nilai transaksi tidak dikirim ke peran yang tak berhak
 * melihatnya), sehingga label pemilih SAMA dengan isi dokumen yang nanti lahir.
 */
export async function refDocOptions(kind) {
  if (!kind || kind === "po_receipt") return [];
  const r = await axios.get(`${API}/inspections/meta/ref-docs`, { params: { kind } });
  return Array.isArray(r.data?.items) ? r.data.items : [];
}
