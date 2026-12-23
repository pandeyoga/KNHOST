/**
 * RFID-C (rancangan paket C, 20 Des 2026) — logika murni layar "Perangkat handheld" (C5).
 *
 *  · Status = UMUR DETAK terakhir terhadap ambang server (`stale_after_sec`, bawaan 300 dtk = panel Keamanan RFID),
 *    bukan `status` tersimpan yang tidak pernah basi (audit-ux-reader H12). Umur = umur dari server saat daftar dimuat
 *    + waktu yang berlalu di layar sejak itu — jam peramban tidak dibandingkan dengan jam server.
 *  · Versi profil radio: ERP (`profile_version`) vs yang terakhir diambil alat (`profile_seen`, dicatat server saat
 *    `GET /device/config`). Setelan lokal ber-PIN di alat tidak dilaporkan → layar menuliskannya.
 *  · Alamat server di QR pemasangan = asal API yang dicapai C5 (bukan asal halaman bila berbeda).
 *  · `qrSummary` membaca alamat & kode dari teks QR untuk ditampilkan — TIDAK pernah mengembalikan kunci.
 */
import { PRESET_LABEL } from "./handheldRadioProfile";

export const STALE_AFTER_SEC = 300;
export const REVOKE_MIN = 5;   // sama dengan server (`handheld_devices.revoke`) & `confirmService.REASON_MIN_LENGTH`

export const SCOPE_OPTS = [
  { value: "site", label: "Semua gudang di area yang sama" },
  { value: "warehouse", label: "Gudang ini saja" },
];

export function scopeText(d) {
  if ((d?.scope_level || "site") === "warehouse") return "gudang ini saja";
  return d?.site_name ? `semua gudang di area ${d.site_name}` : "semua gudang di area yang sama";
}

export function fmtAgo(sec) {
  if (sec === null || sec === undefined || !Number.isFinite(sec)) return "";
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s} dtk lalu`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} mnt lalu`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} jam lalu`;
  return `${Math.floor(h / 24)} hari lalu`;
}

/** Umur detak SEKARANG (detik) atau null bila alat belum pernah melapor. */
export function heartbeatAge(d, fetchedAt, now) {
  const lewat = Math.max(0, ((now || 0) - (fetchedAt || 0)) / 1000);
  if (typeof d?.heartbeat_age_sec === "number") return d.heartbeat_age_sec + lewat;
  const t = d?.last_heartbeat ? Date.parse(d.last_heartbeat) : NaN;   // server lama tanpa `heartbeat_age_sec`
  return Number.isFinite(t) ? Math.max(0, ((now || Date.now()) - t) / 1000) : null;
}

/** Status layar: { code, label, tone, icon, age }. Urutan: dicabut › nonaktif › tanpa kunci › detak. */
export function statusOf(d, { fetchedAt = 0, now = 0, staleAfterSec = STALE_AFTER_SEC } = {}) {
  if (d?.enabled === false) {
    return d?.revoked_at ? { code: "revoked", label: "Dicabut", tone: "danger", icon: "ban", age: null }
      : { code: "disabled", label: "Nonaktif", tone: "neutral", icon: "pause", age: null };
  }
  if (d?.has_api_key === false) return { code: "no_key", label: "Belum punya kunci", tone: "warning", icon: "alert", age: null };
  const age = heartbeatAge(d, fetchedAt, now);
  if (age === null) return { code: "never", label: "Belum pernah tersambung", tone: "neutral", icon: "circle", age: null };
  if (age <= staleAfterSec) return { code: "online", label: `Tersambung · ${fmtAgo(age)}`, tone: "success", icon: "check", age };
  return { code: "offline", label: `Tidak melapor · ${fmtAgo(age)}`, tone: "warning", icon: "clock", age };
}

const short = (v) => String(v || "").slice(0, 6);

/** Profil radio ERP vs alat: { state: unreported|same|different, erp, device, text }. */
export function profileInfo(d) {
  const erp = short(d?.profile_version);
  const seen = d?.profile_seen;
  if (!seen?.version) return { state: "unreported", erp, device: "", text: "belum dilaporkan" };
  if (seen.version === d?.profile_version) return { state: "same", erp, device: short(seen.version), text: "sama dengan ERP" };
  return { state: "different", erp, device: short(seen.version), text: "berbeda — alat belum mengambil profil terbaru" };
}

/** "Keluar · SO · Dekat 8 dBm · 12 bacaan" (bagian yang tidak dilaporkan dilewati). */
export function lastBatchText(b) {
  if (!b) return "";
  const radio = [PRESET_LABEL[b.range_preset] || "", typeof b.power_dbm === "number" ? `${b.power_dbm} dBm` : ""]
    .filter(Boolean).join(" ");
  const bacaan = typeof b.reads_count === "number" ? `${b.reads_count} bacaan` : "";
  return [b.kind_label || b.kind || "", radio, bacaan].filter(Boolean).join(" · ");
}

/** Asal API yang dicapai alat: `REACT_APP_BACKEND_URL` bila absolut, selain itu asal halaman (+ jalur relatif). */
export function apiBaseUrl(backendUrl, origin) {
  const b = String(backendUrl || "").trim().replace(/\/+$/, "");
  if (/^https?:\/\//i.test(b)) return b;
  const o = String(origin || "").replace(/\/+$/, "");
  return `${o}${b && !b.startsWith("/") ? `/${b}` : b}`;
}

export function baseUrlError(url) {
  const u = String(url || "").trim();
  if (!u) return "Isi alamat server yang dicapai C5 (mis. https://erp.contoh.id).";
  return /^https?:\/\/[^\s/?#]+(\/[^\s?#]*)?$/i.test(u) ? "" : "Alamat server harus diawali http:// atau https://";
}

export function registerErrors(form) {
  const e = {};
  if (!String(form?.name || "").trim()) e.name = "Nama wajib diisi.";
  if (!form?.warehouse_id) e.warehouse_id = "Pilih gudang.";
  const u = baseUrlError(form?.base_url);
  if (u) e.base_url = u;
  return e;
}

/** Alamat & kode dari teks QR untuk ditampilkan di samping gambar — tanpa kunci. */
export function qrSummary(qrText) {
  try {
    const o = JSON.parse(qrText || "");
    return { url: String(o?.url || ""), code: String(o?.code || "") };
  } catch (_) {
    return { url: "", code: "" };
  }
}
