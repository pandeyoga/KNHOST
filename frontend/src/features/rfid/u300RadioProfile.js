/**
 * RFID-D — logika murni form "Pengaturan reader" U300 (tanpa React): isian dari server ↔ isian layar, pemeriksaan di
 * layar, perkiraan EIRP, label. Server tetap penentu: aturan radio pemilik dihitung ulang di
 * `backend/services/rfid_v2_radio.py` saat pratinjau dan saat terbit (layar hanya memberi tahu lebih awal).
 *
 * Aturan pemilik 20 Des 2026 "Bebas sampai 30 dBm dengan peringatan": 0–30 dBm per port; di atas batas aman 16 dBm
 * (antena 12 dBi) = peringatan dengan EIRP ≈ dBm + gain antena − rugi kabel vs petunjuk regulasi ±26 dBm, alasan wajib.
 */

export const POSITION_OPTIONS = [
  { value: "atas", label: "Atas" }, { value: "kiri", label: "Kiri" },
  { value: "kanan", label: "Kanan" }, { value: "lainnya", label: "Lainnya" },
];
export const CHECK_OPTIONS = [
  { value: "block", label: "Blokir — tidak memancar bila antena tidak terdeteksi (bawaan)" },
  { value: "warn", label: "Peringatan saja — tetap memancar (wajib alasan)" },
];
export const BUILTIN_OPTIONS = [
  { value: "block", label: "Blokir — layanan bawaan aktif = tidak mulai (bawaan)" },
  { value: "block_after_init", label: "Blokir sesudah init — dicoba matikan dulu" },
  { value: "warn", label: "Peringatan saja — tetap mulai (wajib alasan)" },
];
export const SESSION_OPTIONS = [
  { value: "", label: "Bawaan alat (tidak disentuh)" },
  { value: "0", label: "S0" }, { value: "1", label: "S1" }, { value: "2", label: "S2" }, { value: "3", label: "S3" },
];
export const TARGET_OPTIONS = [
  { value: "", label: "Bawaan alat (tidak disentuh)" }, { value: "0", label: "A" }, { value: "1", label: "B" },
];
export const GPI_OPTIONS = ["GPI1", "GPI2", "GPI3", "GPI4"].map((v) => ({ value: v, label: v }));
export const ACTIVE_OPTIONS = [{ value: "1", label: "1 (tinggi)" }, { value: "0", label: "0 (rendah)" }];
export const OUTPUT_OPTIONS = ["1", "2", "3", "4"].map((v) => ({ value: v, label: `Keluaran ${v}` }));
export const OPTIONAL_OUTPUT_OPTIONS = [{ value: "0", label: "Tidak dipasang" }, ...OUTPUT_OPTIONS];
export const OUTPUTS = [
  ["green_output", "Lampu hijau", false], ["yellow_output", "Lampu kuning", true],
  ["red_output", "Lampu merah", false], ["buzzer_output", "Buzzer", true],
];
export const DIRECTION_LABEL = { in: "Masuk", out: "Keluar", bidirectional: "Dua arah" };
export const CHECK_LABEL = { block: "Blokir", warn: "Peringatan saja" };
export const BUILTIN_LABEL = { block: "Blokir", block_after_init: "Blokir sesudah init", warn: "Peringatan saja" };

/** Keadaan baca-balik agent (server `readback.state`) → teks & nada lencana. */
export const READBACK_STATE = {
  no_profile: { label: "Profil belum diterbitkan", tone: "neutral", icon: "circle" },
  no_report: { label: "Belum ada laporan dari alat", tone: "neutral", icon: "circle" },
  pending: { label: "Menunggu alat mengambil profil", tone: "warning", icon: "clock" },
  no_readback: { label: "Alat belum melaporkan setelan radio", tone: "warning", icon: "clock" },
  ok: { label: "Radio sesuai profil", tone: "success", icon: "check" },
  mismatch: { label: "Beda dengan profil", tone: "danger", icon: "alert" },
};

/** Perkiraan EIRP (dBm) = daya konduksi + gain antena − rugi kabel, satu desimal. */
export function eirp(dbm, gain, loss) {
  if (!Number.isInteger(dbm) || !Number.isFinite(gain) || !Number.isFinite(loss)) return null;
  return Math.round((dbm + gain - loss) * 10) / 10;
}

/** Batas daya konduksi versi baru (sama dengan server `derived_cap`): daya tertinggi, tidak di bawah batas lama ≤ 16. */
export function derivedCap(oldCap, dbms, safe) {
  const top = dbms.length ? Math.max(...dbms) : 0;
  return Math.max(Math.min(oldCap, safe), top);
}

const text = (v) => (v === null || v === undefined ? "" : String(v));

/** Bilangan bulat dari isian ("" → null; selain angka bulat → NaN). */
export function parseWhole(value) {
  const s = String(value ?? "").trim();
  if (s === "") return null;
  return /^\d+$/.test(s) ? Number(s) : NaN;
}

/** Angka berdesimal (koma atau titik) dari isian ("" → null; bukan angka → NaN). */
export function parseDecimal(value) {
  const s = String(value ?? "").trim().replace(",", ".");
  if (s === "") return null;
  return /^\d+(\.\d+)?$/.test(s) ? Number(s) : NaN;
}

/** Isian form dari server (`radio.form`) → keadaan layar (isian angka sebagai teks). */
export function stateFromForm(f) {
  return {
    ports: (f.ports || []).map((p) => ({ port: p.port, enabled: !!p.enabled, dbm: text(p.dbm), position: p.position || "lainnya" })),
    region: text(f.region_code),
    gain: text(f.antenna_gain_dbi),
    loss: text(f.cable_loss_db),
    check: f.antenna_connect_check || "block",
    builtin: f.builtin_action || "block",
    session: text(f.gen2?.query_session),
    target: text(f.gen2?.query_target),
    startQ: text(f.gen2?.start_q),
    photo: { enabled: !!f.photo_eye?.enabled, a: f.photo_eye?.a || "GPI1", b: f.photo_eye?.b || "GPI2",
      active: text(f.photo_eye?.active_state ?? 1) },
    ind: Object.fromEntries([["enabled", !!f.indicators?.enabled],
      ...OUTPUTS.map(([k]) => [k, text(f.indicators?.[k] ?? 0)])]),
    commissioned: !!f.commissioned,
    apply: !!f.radio_apply,
    legacy: !!f.legacy_04,
    oldCap: Number.isInteger(f.max_conducted_dbm) ? f.max_conducted_dbm : 16,
    direction: f.direction,
    gateId: f.logical_gate_id,
  };
}

/** Pemeriksaan di layar (pesan per isian). Kosong = boleh pratinjau; server memeriksa ulang semuanya. */
export function validateState(s, limits) {
  const max = limits?.owner_max_dbm ?? 30;
  const errs = {};
  const active = s.ports.filter((p) => p.enabled);
  if (!active.length) errs.ports = "Minimal satu port antena aktif.";
  for (const p of active) {
    const dbm = parseWhole(p.dbm);
    if (dbm === null || Number.isNaN(dbm) || dbm > max) {
      errs[`port.${p.port}.dbm`] = `Daya wajib bilangan bulat 0–${max} dBm.`;
    }
  }
  if (s.region === "" || Number.isNaN(parseWhole(s.region))) errs.region = "Pilih region.";
  const [gLo, gHi] = limits?.gain_range || [0, 20];
  const [lLo, lHi] = limits?.loss_range || [0, 20];
  const gain = parseDecimal(s.gain);
  if (gain === null || Number.isNaN(gain) || gain < gLo || gain > gHi) errs.gain = `Gain antena ${gLo}–${gHi} dBi.`;
  const loss = parseDecimal(s.loss);
  if (loss === null || Number.isNaN(loss) || loss < lLo || loss > lHi) errs.loss = `Rugi kabel ${lLo}–${lHi} dB.`;
  const q = parseWhole(s.startQ);
  if (Number.isNaN(q) || (q !== null && q > 15)) errs.startQ = "Q awal 0–15, atau kosong (bawaan alat).";
  if (s.photo.enabled && s.photo.a === s.photo.b) errs.photo = "Sensor A dan B wajib input berbeda.";
  if (s.ind.enabled) {
    const used = OUTPUTS.map(([k]) => s.ind[k]).filter((v) => v !== "0");
    if (new Set(used).size !== used.length) errs.ind = "Keluaran indikator tidak boleh sama.";
    if (s.ind.green_output === "0" || s.ind.red_output === "0") errs.ind = "Lampu hijau dan merah wajib dipasang.";
  }
  return errs;
}

/** Keadaan layar → isian form untuk server (`POST …/radio/preview` & `…/radio`). */
export function toPayload(s) {
  const whole = (v) => { const n = parseWhole(v); return n === null || Number.isNaN(n) ? null : n; };
  return {
    ports: s.ports.map((p) => ({ port: p.port, enabled: p.enabled, dbm: p.enabled ? whole(p.dbm) : null,
      position: p.enabled ? p.position : null })),
    region_code: whole(s.region),
    antenna_gain_dbi: parseDecimal(s.gain),
    cable_loss_db: parseDecimal(s.loss),
    antenna_connect_check: s.check,
    builtin_action: s.builtin,
    gen2: { query_session: whole(s.session), query_target: whole(s.target), start_q: whole(s.startQ) },
    photo_eye: s.photo.enabled
      ? { enabled: true, a: s.photo.a, b: s.photo.b, active_state: whole(s.photo.active) }
      : { enabled: false },
    indicators: s.ind.enabled
      ? { enabled: true, ...Object.fromEntries(OUTPUTS.map(([k]) => [k, whole(s.ind[k])])) }
      : { enabled: false },
    commissioned: s.commissioned,
    radio_apply: !!s.apply,
  };
}

/** M-5/M-6 (review A–D) — peringatan dari perubahan terhadap isian awal (versi aktif), cermin `_compare` server. */
function compareWarnings(s, initial, cap, safe) {
  const out = [];
  if (s.apply && !initial.apply) {
    out.push({ code: "APPLY_ON", message: "Reader kini MENYETEL region, daya per port, dan Gen2 ke alat saat mulai (sebelumnya hanya memeriksa)." });
  }
  if (!s.apply) {
    const old = new Map(initial.ports.filter((p) => p.enabled).map((p) => [p.port, parseWhole(p.dbm)]));
    const changed = s.region !== initial.region || s.session !== initial.session || s.target !== initial.target
      || s.startQ !== initial.startQ
      || s.ports.some((p) => p.enabled && (!old.has(p.port) || old.get(p.port) !== parseWhole(p.dbm)));
    if (changed) {
      out.push({ code: "VERIFY_ONLY_CHANGED", message: "Reader hanya memeriksa (tidak menyetel): nilai baru wajib sudah terpasang di alat — bila tidak, reader berhenti saat profil diambil." });
    }
  }
  const a = initial.photo;
  const b = s.photo;
  if (a.enabled && !b.enabled) {
    out.push({ code: "PHOTO_EYE_OFF", message: "Photo-eye dimatikan: gate memakai mode cadangan RF — cara gate memutuskan lintasan berubah." });
  } else if (a.enabled && b.enabled && (a.a !== b.a || a.b !== b.b || a.active !== b.active)) {
    out.push({ code: "SENSOR_CHANGED", message: "Input photo-eye atau keadaan aktifnya diubah — salah kabel/polaritas membuat lintasan tidak terbaca." });
  }
  if (initial.oldCap < safe && cap > initial.oldCap) {
    out.push({ code: "CAP_RAISED", message: `Batas daya konduksi naik dari ${initial.oldCap} ke ${cap} dBm — batas lama sengaja di bawah ${safe} dBm.` });
  }
  return out;
}

/**
 * Perkiraan di layar (cermin `review` server): batas daya otomatis, EIRP per port, peringatan yang mewajibkan alasan.
 * `initial` = isian saat form dibuka (versi aktif) untuk peringatan perubahan. Hanya umpan balik seketika — pratinjau
 * server yang menentukan.
 */
export function localReview(s, limits, initial) {
  const safe = limits?.safe_cap_dbm ?? 16;
  const hint = limits?.eirp_hint_dbm ?? 26;
  const max = limits?.owner_max_dbm ?? 30;
  const gain = parseDecimal(s.gain);
  const loss = parseDecimal(s.loss);
  const ports = [];
  const warnings = [];
  for (const p of s.ports) {
    const dbm = parseWhole(p.dbm);
    if (!p.enabled || dbm === null || Number.isNaN(dbm)) continue;
    const est = eirp(dbm, gain ?? NaN, loss ?? NaN);
    ports.push({ port: p.port, dbm, eirp: est, aboveSafe: dbm > safe, aboveHint: est !== null && est > hint });
    if (dbm > max) warnings.push({ code: "POWER_ABOVE_OWNER_MAX", message: `Port ${p.port}: ${dbm} dBm di atas batas pemilik ${max} dBm — tidak diizinkan.` });
    else if (dbm > safe) warnings.push({ code: "POWER_ABOVE_SAFE", message: `Port ${p.port}: ${dbm} dBm di atas batas aman ${safe} dBm — EIRP ≈ ${est ?? "?"} dBm (petunjuk regulasi ±${hint} dBm).` });
    else if (est !== null && est > hint) warnings.push({ code: "EIRP_ABOVE_HINT", message: `Port ${p.port}: EIRP ≈ ${est} dBm melebihi petunjuk regulasi ±${hint} dBm.` });
  }
  const region = (limits?.regions || []).find((r) => String(r.code) === s.region);
  if (region && !region.proven) warnings.push({ code: "REGION_NOT_PROVEN", message: `Region ${region.label} belum terbukti untuk Indonesia.` });
  if (s.check === "warn") warnings.push({ code: "ANTENNA_CHECK_WARN", message: "Cek sambungan antena = peringatan saja: reader tetap memancar walau antena tidak terdeteksi." });
  if (s.builtin === "warn") warnings.push({ code: "BUILTIN_WARN", message: "Layanan UHF bawaan = peringatan saja: pembacaan tetap dimulai walau layanan bawaan aktif." });
  const cap = derivedCap(s.oldCap, ports.map((p) => p.dbm), safe);
  if (initial) warnings.push(...compareWarnings(s, initial, cap, safe));
  return { cap, ports, warnings, needsReason: warnings.length > 0 };
}

/** Pilihan region dari server; kode tersimpan di luar tabel tetap tampil (berlabel) agar tidak hilang diam-diam. */
export function regionOptions(limits, current) {
  const rows = (limits?.regions || []).map((r) => ({ value: String(r.code), label: `${r.label} · kode ${r.code}` }));
  if (current !== "" && current !== undefined && !rows.some((o) => o.value === String(current))) {
    rows.push({ value: String(current), label: `Kode ${current} (tidak ada di tabel SDK — ditolak)` });
  }
  return rows;
}

/** Ringkas daftar port untuk riwayat: "1:15 · 2:15 · 3:15 dBm". */
export function portsText(ports) {
  if (!ports?.length) return "—";
  return `${ports.map((p) => `${p.port}:${p.dbm ?? "—"}`).join(" · ")} dBm`;
}
