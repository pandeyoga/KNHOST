// G4-E (N5-1) — klien API Tugas Saya (`/api/todo/*`). Wewenang dijaga server (izin `task.*`); layar hanya menyembunyikan tombol.
import axios, { API } from "../../services/apiClient";

export const PRIORITAS = [
  { value: "tinggi", label: "Tinggi" },
  { value: "normal", label: "Normal" },
  { value: "rendah", label: "Rendah" },
];
export const STATUS_TUGAS = {
  terbuka: { label: "Terbuka", tone: "info", icon: "dot" },
  menunggu_periksa: { label: "Menunggu diperiksa", tone: "warning", icon: "clock" },
  selesai: { label: "Selesai", tone: "success", icon: "check" },
  batal: { label: "Dibatalkan", tone: "neutral", icon: "x" },
};
export const HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];

const data = (r) => r.data;
export const buatTugas = (body) => axios.post(`${API}/todo/tasks`, body).then(data);
export const rincianTugas = (id) => axios.get(`${API}/todo/tasks/${id}`).then(data);
export const aksiTugas = (id, aksi, body = {}) => axios.post(`${API}/todo/tasks/${id}/${aksi}`, body).then(data);
export const daftarOrang = (q = "") => axios.get(`${API}/todo/people`, { params: q ? { q } : {} }).then(data);
export const buatTemplat = (body) => axios.post(`${API}/todo/templates`, body).then(data);
export const ubahTemplat = (id, body) => axios.patch(`${API}/todo/templates/${id}`, body).then(data);

/** Kalimat jadwal templat untuk layar ("Tiap Senin", "Tanggal 5 tiap bulan", …). */
export function teksJadwal(j) {
  if (!j) return "";
  if (j.jenis === "harian") return "Setiap hari";
  if (j.jenis === "mingguan") return `Tiap ${HARI[j.hari_minggu] || "minggu"}`;
  return j.tanggal === "akhir_bulan" ? "Akhir tiap bulan" : `Tanggal ${j.tanggal} tiap bulan`;
}
export function teksTarget(t) {
  if (!t) return "";
  if (t.jenis === "izin") return `Pemegang izin ${t.resource}.${t.action}`;
  return `${(t.user_ids || []).length} akun`;
}
/** Tinjauan akhir G4 Tugas I-3 — penerima yang dilewati saat tugas terakhir dilahirkan (server: `penerima_dilewati`). */
export function teksDilewati(rows) {
  const r = rows || [];
  if (!r.length) return "";
  return `Dilewati ${r.length} akun: ${r.map((x) => `${x.name} (${x.alasan})`).join(", ")}`;
}
