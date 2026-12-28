/** marketingShared — konstanta & helper modul Sosial Media & Konten. */
import axios, { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";
import { todayWib } from "../../utils/formatters";
import { domainLabels, statusTone } from "../../utils/statusVocab";
import StatusBadge from "../../components/StatusBadge";

/** Nama kanal sosial media. Kanal = teks biasa, bukan warna: warna di layar marketing hanya berarti status. */
export const PLATFORM = { instagram: "Instagram", tiktok: "TikTok", facebook: "Facebook", whatsapp: "WA Status", shopee: "Shopee", youtube: "YouTube" };
export const namaPlatform = (kode) => PLATFORM[kode] || kode;
export const PILIHAN_PLATFORM = Object.entries(PLATFORM).map(([key, label]) => ({ key, label }));
/** Status konten — label dan warnanya dari `utils/statusVocab.js` (ranah "konten"). */
export const STATUS_KONTEN = domainLabels("konten");
const LATAR = { neutral: "bg-kn-neutral-soft text-kn-text", info: "bg-kn-action-soft text-kn-text", success: "bg-kn-success-soft text-kn-text", warning: "bg-kn-warning-soft text-kn-text", danger: "bg-kn-danger-soft text-kn-text" };
/** Latar kotak konten di kalender, searti dengan warna lencananya. */
export const latarStatus = (status) => LATAR[statusTone(status, "konten")] || LATAR.neutral;
export const NEXT_ACTIONS = {
  idea: [{ to: "draft", label: "Jadikan draf" }],
  draft: [{ to: "review", label: "Ajukan untuk ditinjau", primary: true }],
  review: [{ to: "approved", label: "Setujui", primary: true, approver: true }, { to: "draft", label: "Kembalikan", reason: true }],
  approved: [{ to: "scheduled", label: "Jadwalkan", primary: true }, { to: "draft", label: "Kembalikan", reason: true }],
  scheduled: [{ to: "published", label: "Tandai tayang", primary: true, url: true }, { to: "approved", label: "Batal jadwal", reason: true }],
  published: [],
  cancelled: [{ to: "idea", label: "Hidupkan lagi" }],
};
export const METRIC_LABEL = { likes: "Suka", comments: "Komentar", shares: "Bagikan", saves: "Simpan", reach: "Jangkauan", impressions: "Tayangan", clicks: "Klik", followers_gained: "Pengikut baru", sales_leads: "Prospek" };

export const fmtN = (n) => new Intl.NumberFormat("id-ID").format(Math.round(n || 0));
// 15 Nov — tanpa argumen = bulan berjalan WIB (dulu zona perangkat). Dengan argumen: Date kalender lokal hasil
// aritmetika (new Date(y, m, 1)) — tidak bergantung zona.
export const monthKey = (d) => (d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}` : todayWib().slice(0, 7));
export const MONTHS_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];
export const monthLabel = (m) => `${MONTHS_ID[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`;
export const fmtWhen = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)} ${s.slice(11, 16) || ""}` : "—");

export const namaKanal = (kode) => (kode || []).map(namaPlatform).join(", ");
export const StatusKonten = ({ status, testId }) => <StatusBadge domain="konten" status={status || "idea"} testId={testId} />;

export const mktApi = {
  meta: () => axios.get(`${API}/marketing/meta`).then((r) => r.data),
  posts: (params) => axios.get(`${API}/marketing/posts`, { params }).then((r) => r.data),
  post: (id) => axios.get(`${API}/marketing/posts/${id}`).then((r) => r.data),
  createPost: (b) => axios.post(`${API}/marketing/posts`, b).then((r) => r.data),
  updatePost: (id, b) => axios.patch(`${API}/marketing/posts/${id}`, b).then((r) => r.data),
  transition: (id, b) => axios.post(`${API}/marketing/posts/${id}/transition`, b).then((r) => r.data),
  metrics: (id, b) => axios.post(`${API}/marketing/posts/${id}/metrics`, b).then((r) => r.data),
  deletePost: (id) => axios.delete(`${API}/marketing/posts/${id}`).then((r) => r.data),
  upload: (id, file, caption = "") => { const fd = new FormData(); fd.append("file", file); fd.append("caption", caption); return axios.post(`${API}/marketing/posts/${id}/attachments`, fd).then((r) => r.data); },
  removeAttachment: (id, fid) => axios.delete(`${API}/marketing/posts/${id}/attachments/${fid}`).then((r) => r.data),
  attachmentUrl: (id, fid) => `${API}/marketing/posts/${id}/attachments/${fid}`,
  campaigns: (params) => axios.get(`${API}/marketing/campaigns`, { params }).then((r) => r.data),
  createCampaign: (b) => axios.post(`${API}/marketing/campaigns`, b).then((r) => r.data),
  updateCampaign: (id, b) => axios.patch(`${API}/marketing/campaigns/${id}`, b).then((r) => r.data),
  costs: (id) => axios.get(`${API}/marketing/campaigns/${id}/costs`).then((r) => r.data),
  // PK-12 — tulis ke jalur uang (biaya & tagihan vendor kampanye) lewat moneyRequest; argumen akhir `key` dari useIntentKey.
  recordCost: (id, b, key) => moneyPost(`${API}/marketing/campaigns/${id}/costs`, b, key).then((r) => r.data),
  budgetSummary: () => axios.get(`${API}/marketing/campaigns/budget-summary`).then((r) => r.data),
  vendorOptions: () => axios.get(`${API}/marketing/vendor-options`).then((r) => r.data),
  createBill: (id, b, key) => moneyPost(`${API}/marketing/campaigns/${id}/vendor-bills`, b, key).then((r) => r.data),
  uploadBukti: (billId, file) => { const fd = new FormData(); fd.append("file", file); return axios.post(`${API}/vendor-bills/${billId}/attachments`, fd).then((r) => r.data); },
  approveBill: (id, billId, key) => moneyPost(`${API}/marketing/campaigns/${id}/vendor-bills/${billId}/approve`, undefined, key).then((r) => r.data),
  rejectBill: (id, billId, b, key) => moneyPost(`${API}/marketing/campaigns/${id}/vendor-bills/${billId}/reject`, b, key).then((r) => r.data),
  voidCost: (id, costId, b, key) => moneyPost(`${API}/marketing/campaigns/${id}/costs/${costId}/void`, b, key).then((r) => r.data),
  assets: (q) => axios.get(`${API}/marketing/assets`, { params: { q } }).then((r) => r.data),
  analytics: (params) => axios.get(`${API}/marketing/analytics`, { params }).then((r) => r.data),
  reschedule: (id, publish_at, dari) => axios.post(`${API}/marketing/posts/${id}/reschedule`, { publish_at, dari }).then((r) => r.data),
  duplicate: (id, b) => axios.post(`${API}/marketing/posts/${id}/duplicate`, b).then((r) => r.data),
  templates: () => axios.get(`${API}/marketing/templates`).then((r) => r.data),
  createTemplate: (b) => axios.post(`${API}/marketing/templates`, b).then((r) => r.data),
  useTemplate: (id) => axios.post(`${API}/marketing/templates/${id}/use`).then((r) => r.data),
  deleteTemplate: (id) => axios.delete(`${API}/marketing/templates/${id}`).then((r) => r.data),
};

const pad = (n) => String(n).padStart(2, "0");
export const dayKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
/** Senin dari minggu yang memuat tanggal `d` (YYYY-MM-DD). Tanpa argumen = minggu yang memuat hari ini WIB. */
export const weekStart = (d) => {
  const [y, m, dd] = d ? [d.getFullYear(), d.getMonth() + 1, d.getDate()] : todayWib().split("-").map(Number);
  const x = new Date(y, m - 1, dd); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return dayKey(x);
};
export const weekDays = (start) => { const [y, m, dd] = start.split("-").map(Number); return Array.from({ length: 7 }, (_, i) => dayKey(new Date(y, m - 1, dd + i))); };
export const shiftDays = (key, n) => { const [y, m, d] = key.split("-").map(Number); return dayKey(new Date(y, m - 1, d + n)); };
export const weekLabel = (start) => { const days = weekDays(start); const a = days[0]; const b = days[6]; return `${Number(a.slice(8))} ${MONTHS_ID[Number(a.slice(5, 7)) - 1].slice(0, 3)} – ${Number(b.slice(8))} ${MONTHS_ID[Number(b.slice(5, 7)) - 1].slice(0, 3)} ${b.slice(0, 4)}`; };
