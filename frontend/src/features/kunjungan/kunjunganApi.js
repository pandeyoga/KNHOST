/**
 * Kunjungan sales (G6-D): panggilan API, tanggal minggu, lokasi HP, dan kalimat jarak. Dipakai layar komputer
 * (`hr/VisitsView`) dan aplikasi HP (`sales/mobile` › Kunjungan).
 */
import axios, { API } from "../../services/apiClient";
import { formatDateId } from "../../components/KNDatePicker";
import { formatDecimal, todayWib } from "../../utils/formatters";

const ambil = (url, params) => axios.get(`${API}${url}`, params ? { params } : undefined).then((r) => r.data);

export const ambilSaya = () => ambil("/hr/visits/me");
export const ambilMinggu = (week, sales) => ambil("/visit-plans", { week, ...(sales ? { sales_id: sales } : {}) });
export const ambilTim = (week, entity) => ambil("/visit-plans/team", { week, ...(entity ? { entity_id: entity } : {}) });
export const ambilUsulan = (week, sales) => ambil("/visit-plans/suggestions", { week, ...(sales ? { sales_id: sales } : {}) });
export const ambilKunjungan = (id) => ambil(`/sales-visits/${id}`);
export const ambilTindakLanjut = (params) => ambil("/follow-ups", params);
export const ambilProspekAktif = () => ambil("/crm/leads").then((d) => (Array.isArray(d) ? d : d?.items || []).filter((l) => !l.customer_id && !["won", "lost"].includes(l.stage)));
export const ambilBahanSelesai = (id) => ambil(`/hr/visits/${id}/linkable`);

export const tambahRencana = (isi) => axios.post(`${API}/visit-plans`, isi);
export const ubahRencana = (id, isi) => axios.patch(`${API}/visit-plans/${id}`, isi);
export const hapusRencana = (id) => axios.delete(`${API}/visit-plans/${id}`);
export const urutkanRencana = (isi) => axios.post(`${API}/visit-plans/order`, isi);
export const kirimFoto = (id, file) => {
  const f = new FormData();
  f.append("file", file);
  return axios.post(`${API}/hr/visits/${id}/photo`, f).then((r) => r.data);
};
export const catatTindakLanjut = (isi) => axios.post(`${API}/follow-ups`, isi);
export const selesaikanTindakLanjut = (id, note) => axios.post(`${API}/follow-ups/${id}/done`, { note });
export const undurTindakLanjut = (id, date, note) => axios.post(`${API}/follow-ups/${id}/reschedule`, { date, note });

/** Foto kunjungan untuk `AttachmentGallery` (berkas dimuat dengan akses akun, bukan alamat terbuka). */
export const fotoKunjungan = (v) => (v?.photos || []).map((f, i) => ({
  url: `${API}/hr/visits/${v.id}/photo/${f.id}`, content_type: "image/jpeg", filename: `Foto ${i + 1}` }));

// ── Tanggal ───────────────────────────────────────────────────────────────────────────────────────────────────────
export const hariIni = () => todayWib();
export const geserHari = (tgl, n) => new Date(Date.parse(`${tgl}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
export const seninDari = (tgl) => geserHari(tgl, -((new Date(`${tgl}T00:00:00Z`).getUTCDay() + 6) % 7));
export const tujuhHari = (senin) => [0, 1, 2, 3, 4, 5, 6].map((n) => geserHari(senin, n));
export const namaHari = (tgl) => formatDateId(tgl, "EEEE, d MMM");
export function namaMinggu(senin) {
  const akhir = geserHari(senin, 6);
  return `${formatDateId(senin, senin.slice(0, 7) === akhir.slice(0, 7) ? "d" : "d MMM")}–${formatDateId(akhir, "d MMM yyyy")}`;
}
export const jam = (iso) => (iso && iso.length >= 16 ? iso.slice(11, 16).replace(":", ".") : "");
export const lama = (menit) => {
  const m = Math.max(0, Math.round(Number(menit) || 0));
  return m < 60 ? `${m} mnt` : `${Math.floor(m / 60)} jam${m % 60 ? ` ${m % 60} mnt` : ""}`;
};
export const menitSejak = (iso) => { const t = Date.parse(iso || ""); return Number.isNaN(t) ? 0 : Math.max(0, Math.floor((Date.now() - t) / 60000)); };

// ── Lokasi ────────────────────────────────────────────────────────────────────────────────────────────────────────
/** Lokasi HP sekarang; tidak didapat = {} (kunjungan tetap jalan). */
export const lokasiSekarang = (batasMs = 8000) => new Promise((res) => {
  if (!navigator.geolocation) { res({}); return; }
  navigator.geolocation.getCurrentPosition(
    (p) => res({ lat: +p.coords.latitude.toFixed(6), lon: +p.coords.longitude.toFixed(6),
      ...(p.coords.accuracy == null ? {} : { accuracy: +Number(p.coords.accuracy).toFixed(1) }) }),
    () => res({}), { enableHighAccuracy: true, timeout: batasMs, maximumAge: 30000 });
});
export const teksMeter = (m) => (m < 1000 ? `${formatDecimal(m, 0)} m` : `${formatDecimal(m / 1000, 1)} km`);
/** Kalimat jarak satu titik masuk/keluar; "" = kunjungan lama yang belum mencatat jarak. */
export function teksJarak(t) {
  if (!t) return "";
  if (t.distance_m != null) return `${teksMeter(t.distance_m)} dari toko`;
  if (t.lat == null) return "Lokasi tidak tercatat";
  return t.store_located === false ? "Lokasi toko belum tercatat" : "";
}
