/**
 * makloonApi (FASE D) — satu pintu akses API makloon rantai proses.
 * Semua endpoint ber-prefix /api (REACT_APP_BACKEND_URL) via apiClient.
 */
import axios, { API } from "../../../services/apiClient";
import { withKey } from "../../../utils/moneyRequest";   // GRG-T6 — header Idempotency-Key kirim dari daftar

// ── Estimasi & simulasi (wizard) ─────────────────────────────────────────────
export const estimateStep = (body) =>
  axios.post(`${API}/makloon-orders/estimate`, body).then((r) => r.data);

export const tariffPreview = (body) =>
  axios.post(`${API}/supplier-contracts/tariff-preview`, body).then((r) => r.data);

export const resolveContract = (params) =>
  axios.post(`${API}/supplier-contracts/resolve`, null, { params }).then((r) => r.data);

// ── Kontrak mitra/supplier ───────────────────────────────────────────────────
export const listContracts = (params) =>
  axios.get(`${API}/supplier-contracts`, { params }).then((r) => r.data);
export const contractStats = (params) =>
  axios.get(`${API}/supplier-contracts/stats`, { params }).then((r) => r.data);
export const createContract = (body) =>
  axios.post(`${API}/supplier-contracts`, body).then((r) => r.data);
export const patchContract = (id, body) =>
  axios.patch(`${API}/supplier-contracts/${id}`, body).then((r) => r.data);
// `dari` = status yang terlihat di layar; bila sudah diputus orang lain, server menolak dengan penjelasan.
export const setContractStatus = (id, status, reason = "", dari = "") =>
  axios.post(`${API}/supplier-contracts/${id}/status`, { status, reason, dari }).then((r) => r.data);
export const deleteContract = (id) =>
  axios.delete(`${API}/supplier-contracts/${id}`).then((r) => r.data);

// ── Kebijakan makloon (D-05/D-09) ────────────────────────────────────────────
// FASE G-0: `updatePolicy` DIHAPUS — kebijakan makloon hanya diubah lewat Pusat
// Pengaturan (kelompok "Produksi & Makloon"). Pembacaan tetap boleh, karena layar
// kontrak menampilkan kebijakan yang sedang berlaku.
export const getPolicy = () => axios.get(`${API}/supplier-contracts/policy`).then((r) => r.data);

// ── Klaim selisih (PS-11 · D-09) ─────────────────────────────────────────────
export const listClaims = (params) =>
  axios.get(`${API}/makloon-orders/claims`, { params }).then((r) => r.data);
export const claimStats = (params) =>
  axios.get(`${API}/makloon-orders/claims/stats`, { params }).then((r) => r.data);
export const proposeClaim = (mkoId, body) =>
  axios.post(`${API}/makloon-orders/${mkoId}/claim`, body).then((r) => r.data);
export const approveClaim = (mkoId, body) =>
  axios.post(`${API}/makloon-orders/${mkoId}/claim/approve`, body).then((r) => r.data);
export const rejectClaim = (mkoId, body) =>
  axios.post(`${API}/makloon-orders/${mkoId}/claim/reject`, body).then((r) => r.data);
export const partnerScorecard = (params) =>
  axios.get(`${API}/makloon-partners/scorecard`, { params }).then((r) => r.data);

// ── Registry enum (tanpa hardcode di FE — R7) ────────────────────────────────
export const fetchEnum = (name) => axios.get(`${API}/enums/${name}`).then((r) => r.data);

// ── FASE T — TAHAPAN PROSES dari master (keputusan pemilik 4a) ────────────────
// `spk_only` menyaring tahap yang memang bisa jadi langkah SPK (jenis makloon &
// sampling); `line` menyaring menurut lini kerja bila layarnya sedang berlini.
// Dipakai wizard & modal 1-langkah supaya keduanya membaca daftar yang SAMA.
export const fetchStages = (params = {}) =>
  axios.get(`${API}/process-stages`, { params: { spk_only: 1, ...params } }).then((r) => r.data);

/** Issue mode "Pilih roll" — roll bahan di gudang sumber (boleh dipilih + tertahan beserta alasan, dengan EPC). */
export const fetchIssueRolls = (mkoId, seq, warehouseId) =>
  axios.get(`${API}/makloon-orders/${mkoId}/steps/${seq}/issue-rolls`, { params: { warehouse_id: warehouseId || "" } })
    .then((r) => r.data);

// ── GRG-T6 — daftar kirim roll utuh: saran, simpan, batal, setujui selisih, kirim dari daftar (spec §7.4) ─────────
const rencanaUrl = (mkoId, seq) => `${API}/makloon-orders/${mkoId}/steps/${seq}/issue-plan`;
const denganRev = (body, rev) => (rev === null || rev === undefined ? body : { ...body, rev });
/** Saran roll utuh terdekat jumlah SPK di satu gudang → `{target_qty, bawah, atas, status, rolls, tidak_disarankan…}`. */
export const fetchRollSuggestion = (mkoId, seq, warehouseId) =>
  axios.get(`${API}/makloon-orders/${mkoId}/steps/${seq}/roll-suggestion`, { params: { warehouse_id: warehouseId || "" } })
    .then((r) => r.data);
/** Daftar kirim aktif langkah (sesudah sinkron server) → `{plan: …|null}`. */
export const fetchIssuePlan = (mkoId, seq) => axios.get(rencanaUrl(mkoId, seq)).then((r) => r.data);
/** Simpan/ganti roll daftar. `rev` = versi yang ditampilkan (wajib bila daftar sudah ada) → `{plan}`. */
export const saveIssuePlan = (mkoId, seq, { warehouse_id, roll_ids, rev }) =>
  axios.post(rencanaUrl(mkoId, seq), denganRev({ warehouse_id, roll_ids }, rev)).then((r) => r.data);
export const cancelIssuePlan = (mkoId, seq, alasan) =>
  axios.post(`${rencanaUrl(mkoId, seq)}/cancel`, { alasan }).then((r) => r.data);
export const cancelIssueCheck = (mkoId, seq, alasan) =>
  axios.post(`${rencanaUrl(mkoId, seq)}/check/cancel`, { alasan }).then((r) => r.data);
/** PP-03 — kirim tanpa cek muat di gudang yang mewajibkannya (izin `wms.approve`, alasan wajib), untuk roll di daftar ini saja. */
export const izinkanTanpaCek = (mkoId, seq, alasan, rev) =>
  axios.post(`${rencanaUrl(mkoId, seq)}/check/override`, denganRev({ alasan }, rev)).then((r) => r.data);
/** Setujui selisih di luar toleransi (izin `makloon_order.approve_issue_deviation`) — `rev` yang ditampilkan. */
export const approveIssuePlan = (mkoId, seq, alasan, rev) =>
  axios.post(`${rencanaUrl(mkoId, seq)}/approve`, denganRev({ alasan }, rev)).then((r) => r.data);
/** Kirim bahan sesuai daftar/cek muat → `{plan, order}`. `idemKey` dari `useIntentKey("mkoplan")`. */
export const issueFromPlan = (mkoId, seq, { alasan_selisih = "", rev } = {}, idemKey = "") =>
  axios.post(`${rencanaUrl(mkoId, seq)}/issue`, denganRev({ alasan_selisih }, rev), withKey({}, idemKey))
    .then((r) => r.data);

/** FASE T — selesaikan langkah "jasa murni": tagihan mitra lahir, kain tidak bergerak. */
export const recordService = (mkoId, body) =>
  axios.post(`${API}/makloon-orders/${mkoId}/record-service`, body).then((r) => r.data);

// ── G5-D (MK-5) — Aturan Hasil (susut/sisa/hasil per tahap × artikel × mitra, bertanggal) + Perkiraan Hasil Jadi ───
export const fetchYieldRules = (params) => axios.get(`${API}/makloon-hasil/aturan`, { params }).then((r) => r.data);
export const fetchYieldRuleHistory = (params) =>
  axios.get(`${API}/makloon-hasil/aturan/riwayat`, { params }).then((r) => r.data);
export const saveYieldRule = (body) => axios.post(`${API}/makloon-hasil/aturan`, body).then((r) => r.data);
export const cancelYieldRule = (id, alasan) =>
  axios.post(`${API}/makloon-hasil/aturan/${id}/batal`, { alasan }).then((r) => r.data);
export const fetchEstimate = (productId) =>
  axios.get(`${API}/makloon-perkiraan`, { params: { product_id: productId } }).then((r) => r.data);
/** GUDANG-2 — bahan untuk sekian barang: tiap tingkat dari barang jadi ke bahan pertama. `bahanId` = pilihan orang bila belum ada rutenya. */
export const fetchKebutuhan = (productId, qty, bahanId = "") =>
  axios.get(`${API}/makloon-perkiraan/kebutuhan`, { params: { product_id: productId, qty, ...(bahanId ? { bahan_id: bahanId } : {}) } }).then((r) => r.data);
export const fetchEstimateFromMaterial = (productId, qty) =>
  axios.get(`${API}/makloon-perkiraan/dari-bahan`, { params: { product_id: productId, ...(qty != null ? { qty } : {}) } })
    .then((r) => r.data);
/** Label tingkat aturan (sama dengan `makloon_hasil_service.LABEL_TINGKAT`). */
export const TINGKAT_LABEL = {
  mitra_artikel: "Mitra × artikel", mitra_tahap: "Mitra (semua artikel)", artikel_tahap: "Artikel (semua mitra)",
  tahap: "Tahap (semua artikel & mitra)",
};
export const STATUS_BERLAKU = {
  berlaku: { label: "Berlaku", tone: "success" }, mendatang: { label: "Mendatang", tone: "info" },
  digantikan: { label: "Digantikan", tone: "neutral" }, dibatalkan: { label: "Dibatalkan", tone: "neutral" },
  diakhiri: { label: "Diakhiri", tone: "warning" },
};

// ── G2-F — stok WIP di mitra (posisi, rantai lintas SPK, catatan progres) ─────────────────────────────────────────
export const fetchWip = (params) => axios.get(`${API}/makloon-wip`, { params }).then((r) => r.data);
export const fetchChain = (mkoId) => axios.get(`${API}/makloon-wip/rantai/${mkoId}`).then((r) => r.data);
export const recordProgress = (mkoId, seq, body) =>
  axios.post(`${API}/makloon-wip/${mkoId}/steps/${seq}/progress`, body).then((r) => r.data);

// ── G4-D — riwayat catatan progres + lampiran opsional, rantai artikel dengan posisi tiap mata rantai ────────────────
export const fetchProgressHistory = (mkoId) => axios.get(`${API}/makloon-wip/${mkoId}/progress`).then((r) => r.data);
export const uploadProgressAttachment = (mkoId, seq, noteId, file) => {
  const fd = new FormData();
  fd.append("file", file);
  return axios.post(`${API}/makloon-wip/${mkoId}/steps/${seq}/progress/${noteId}/lampiran`, fd).then((r) => r.data);
};
/** URL unduh lampiran progres (dimuat sebagai blob oleh `MediaLightbox`, jadi header badan usaha ikut). */
export const progressAttachmentUrl = (mkoId, noteId, attId) =>
  `${API}/makloon-wip/${mkoId}/progress/${noteId}/lampiran/${attId}`;
export const fetchArticleChain = (productId, params = {}) =>
  axios.get(`${API}/makloon-wip/rantai-artikel/${productId}`, { params }).then((r) => r.data);

/** Status tenggat langkah (server `makloon_wip_service.status_tenggat`) → label, nada & ikon `StatusBadge`. */
export const TENGGAT_META = {
  lewat: { label: "Lewat tenggat", tone: "danger", icon: "alert" },
  mendekati: { label: "Mendekati tenggat", tone: "warning", icon: "clock" },
  aman: { label: "Dalam tenggat", tone: "success", icon: "check" },
  tanpa: { label: "Tanpa tenggat", tone: "neutral", icon: "circle" },
};

export const CLAIM_STATUS_META = {
  none: { label: "—", cls: "pill-muted" },
  open: { label: "Selisih terbuka", cls: "pill-warning" },
  pending_approval: { label: "Menunggu persetujuan", cls: "pill-info" },
  approved: { label: "Disetujui", cls: "pill-success" },
  rejected: { label: "Ditolak", cls: "pill-danger" },
};

export const CLAIM_ACTION_LABELS = {
  potong_bon: "Potong bon (kurangi tagihan jasa)",
  tagih_ganti: "Tagih ganti rugi ke mitra",
  terima_catatan: "Terima dengan catatan",
};

export const CONTRACT_STATUS_META = {
  draft: { label: "Draf", cls: "pill-muted" },
  active: { label: "Aktif", cls: "pill-success" },
  expired: { label: "Kedaluwarsa", cls: "pill-warning" },
  terminated: { label: "Dihentikan", cls: "pill-danger" },
};

/** Label basis tarif — diambil dari registry, fallback aman bila offline. */
export const FALLBACK_BASIS_LABELS = {
  pick: "Per pick (PPI × tarif)", kg: "Per kilogram", meter: "Per meter", yard: "Per yard",
  ball: "Per ball", cone: "Per cone", roll: "Per roll", lot: "Per lot (borongan)",
  lumpsum: "Borongan / lumpsum", custom: "Formula custom",
};

export const AUX_BASIS_OPTIONS = [
  { value: "lumpsum", label: "Sekali (lumpsum)" },
  { value: "per_roll", label: "Per roll" },
  { value: "per_color", label: "Per warna (screen)" },
  { value: "per_repeat", label: "Per repeat" },
  { value: "per_kg", label: "Per kg" },
  { value: "per_meter", label: "Per meter" },
  { value: "per_output_unit", label: "Per satuan output" },
];
