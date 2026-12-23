/**
 * DS-T21 — logika murni layar "Radio C5" (spec §14): jenis tugas × preset jangkauan, batas nilai, penyusun profil.
 * Profil dikirim sebagai PENIMPA (`handheld_profile`): kunci yang tidak dikenal layar ini dibiarkan apa adanya (digabung).
 */
export const PRESETS = [["near", "Dekat"], ["normal", "Normal"], ["far", "Jauh"]];
export const PRESET_LABEL = Object.fromEntries(PRESETS);

// Jenis tugas handheld (sama dengan `handheld_core.KINDS`) + baris bawaan.
export const JOB_KINDS = [
  ["default", "Lainnya (bawaan)"], ["putaway_in", "Masuk · Putaway"], ["outbound_so", "Cek muat SO"],
  ["outbound_sample", "Cek muat sampel"], ["transfer_in", "Transfer masuk"], ["cutting", "Potong sampel"],
  ["cycle_count", "Stock Opname RFID"], ["print_verify", "Verifikasi cetak"], ["registration", "Daftar Awal"],
  ["outbound_makloon", "Cek muat makloon"],   // GRG-T6 — cek muat kirim bahan ke mitra makloon (C5 `outbound_makloon`)
];

export const EXCLUDE_REASON = { removed: "Sudah dikeluarkan dari truk", nearby: "Bacaan nyasar — roll di sekitar, tidak dimuat", other: "Lainnya" };

// Titik awal (sama dengan bawaan server) — dipakai bila perangkat belum membawa profil gabungan.
export const FALLBACK_RFID = {
  min_power_dbm: 5, max_power_dbm: 30, write_power_dbm: 10, locate_power_dbm: 30, locate_hold_ms: 3000,
  range: {
    default: { near: 14, normal: 20, far: 30, default_preset: "normal" },
    outbound_so: { near: 8, normal: 10, far: 14, default_preset: "near", strong_rssi_dbm: -60 },
    outbound_sample: { near: 8, normal: 10, far: 14, default_preset: "near", strong_rssi_dbm: -60 },
    // GRG-T6 — baris muat yang sama dengan cek muat SO (spec §8.1, K-RFID-13: cek muat ±2 m).
    outbound_makloon: { near: 8, normal: 10, far: 14, default_preset: "near", strong_rssi_dbm: -60 },
    cycle_count: { near: 14, normal: 20, far: 30, default_preset: "far" },
  },
};
export const STRONG_RSSI = [-90, -30];
export const HOLD_MS = [500, 10000];

/** Profil `rfid` efektif = bawaan ← profil gabungan perangkat (bila ada) ← penimpa tersimpan. */
export function effectiveRfid(device) {
  const rf = { ...FALLBACK_RFID, ...(device?.profile?.rfid || {}), ...(device?.profile_overrides?.rfid || {}) };
  const range = { ...FALLBACK_RFID.range, ...(device?.profile?.rfid?.range || {}), ...(device?.profile_overrides?.rfid?.range || {}) };
  return { ...rf, range };
}

/** Isian layar (semua teks) dari profil efektif. */
export function formFromDevice(device) {
  const rf = effectiveRfid(device);
  const rows = {};
  JOB_KINDS.forEach(([kind]) => {
    const r = rf.range[kind];
    if (!r && kind !== "default") return;
    const base = r || rf.range.default;
    rows[kind] = { near: String(base.near), normal: String(base.normal), far: String(base.far),
      default_preset: base.default_preset || "normal",
      strong_rssi_dbm: base.strong_rssi_dbm !== undefined && r ? String(base.strong_rssi_dbm) : undefined };
  });
  return { rows, locate_power_dbm: String(rf.locate_power_dbm), locate_hold_ms: String(rf.locate_hold_ms),
    write_power_dbm: String(rf.write_power_dbm) };
}

const isInt = (v) => /^-?\d+$/.test(String(v).trim());
const inRange = (v, lo, hi) => isInt(v) && Number(v) >= lo && Number(v) <= hi;

/** Pesan galat per isian (kunci: `<jenis>.<preset>`, `<jenis>.strong`, `locate`, `hold`, `write`). Kosong = sah. */
export function validateForm(form, device) {
  const rf = effectiveRfid(device);
  const [lo, hi] = [rf.min_power_dbm, rf.max_power_dbm];
  const msg = `Isi bilangan bulat ${lo}–${hi} dBm.`;
  const errs = {};
  Object.entries(form.rows).forEach(([kind, r]) => {
    PRESETS.forEach(([p]) => { if (!inRange(r[p], lo, hi)) errs[`${kind}.${p}`] = msg; });
    if (r.strong_rssi_dbm !== undefined && !inRange(r.strong_rssi_dbm, STRONG_RSSI[0], STRONG_RSSI[1])) {
      errs[`${kind}.strong`] = `Isi bilangan bulat ${STRONG_RSSI[0]} sampai ${STRONG_RSSI[1]} dBm.`;
    }
  });
  if (!inRange(form.locate_power_dbm, lo, hi)) errs.locate = msg;
  if (!inRange(form.write_power_dbm, lo, hi)) errs.write = msg;
  if (!inRange(form.locate_hold_ms, HOLD_MS[0], HOLD_MS[1])) errs.hold = `Isi bilangan bulat ${HOLD_MS[0]}–${HOLD_MS[1]} ms.`;
  return errs;
}

/** Penimpa profil untuk PUT: gabungkan ke penimpa tersimpan — kunci lain (trigger, batch, …) tidak disentuh. */
export function buildProfile(form, device) {
  const old = device?.profile_overrides || {};
  const range = { ...(old.rfid?.range || {}) };
  Object.entries(form.rows).forEach(([kind, r]) => {
    const row = { ...(range[kind] || {}), near: Number(r.near), normal: Number(r.normal), far: Number(r.far),
      default_preset: r.default_preset };
    if (r.strong_rssi_dbm !== undefined) row.strong_rssi_dbm = Number(r.strong_rssi_dbm);
    range[kind] = row;
  });
  return { ...old, rfid: { ...(old.rfid || {}), range, locate_power_dbm: Number(form.locate_power_dbm),
    locate_hold_ms: Number(form.locate_hold_ms), write_power_dbm: Number(form.write_power_dbm) } };
}
