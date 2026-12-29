/**
 * PREP-C (keputusan pemilik 8 Nov 2026, K-GDG-01…08 + K-RFID-04) — utilitas murni profil gedung.
 * Data lokasi & gedung belum tervalidasi → semuanya diatur di profil; bentuk data = backend
 * `warehouse_profile_service.normalize_gate_config` / `validate_profile`.
 */
export const STOCK_MODES = [
  { value: "roll_tagged", label: "Per roll bertag (RFID / label QR)" },
  { value: "quantity", label: "Jumlah saja, tanpa tag" },
];
export const STORAGE_FORMS = [
  { value: "rack", label: "Rak bertingkat" },
  { value: "floor", label: "Petak lantai (tumpukan stacker)" },
];
export const CONFIRM_MODES = [
  { value: "gate", label: "Gerbang, alat genggam sebagai cadangan" },
  { value: "handheld", label: "Alat genggam" },
];
export const GATE_LAYOUTS = [
  { value: "", label: "Belum ditentukan" },
  { value: "terpisah", label: "Pintu masuk dan keluar berjauhan" },
  { value: "berdampingan_sekat", label: "Berdampingan, ada sekat" },
  { value: "berdampingan", label: "Berdampingan, tanpa sekat" },
];

/** gate_config tersimpan (baru atau lama `{physical_gate}`) → bentuk baku untuk form. */
export function normalizeGate(gc) {
  const g = gc || {};
  const hasGate = "has_gate" in g ? !!g.has_gate : !!g.physical_gate;
  const mode = hasGate ? (g.confirm_mode === "handheld" ? "handheld" : "gate") : "handheld";
  return {
    has_gate: hasGate,
    confirm_mode: mode,
    pairs: (g.pairs || []).map((p, i) => ({
      id: p.id || "", name: p.name || `Gate ${i + 1}`, in_device_id: p.in_device_id || "",
      out_device_id: p.out_device_id || "", layout: p.layout || "", clear_zone_note: p.clear_zone_note || "",
    })),
  };
}

/** Bentuk kiriman PATCH gate_config (tanpa gate → mode handheld; physical_gate dicerminkan backend). */
export function gatePayload(gate) {
  const g = normalizeGate(gate);
  return { has_gate: g.has_gate, confirm_mode: g.has_gate ? gate.confirm_mode || "gate" : "handheld", pairs: g.pairs };
}

/** Ringkasan satu baris untuk tabel master gudang. */
export function gateSummary(w) {
  if ((w || {}).stock_mode === "quantity") return "Jumlah saja, tanpa tag";
  const g = normalizeGate((w || {}).gate_config);
  if (!g.has_gate) return "Alat genggam";
  if (g.confirm_mode === "handheld") return "Ada gerbang, dicatat dengan alat genggam";
  const n = g.pairs.length;
  return n ? `Gerbang RFID, ${n} pasang` : "Gerbang RFID, alatnya belum dipilih";
}

/** Butuh aturan penengah? (pasangan IN/OUT berdampingan — K-RFID-04). */
export const needsArbitration = (gate) =>
  normalizeGate(gate).pairs.some((p) => p.layout === "berdampingan" || p.layout === "berdampingan_sekat");

/** Kelompok aturan barang gudang, sama dengan `placement_rules.DAFTAR_ATURAN` di server. */
export const DAFTAR_ATURAN = ["categories", "grades", "fabric_types", "template_ids", "owner_entity_ids"];
/** Gudang ini membatasi barangnya. Aturan yang dipilih tetapi kosong (data lama) menerima semua barang. */
export const beraturan = (r) => (r?.mode || "none") !== "none" && DAFTAR_ATURAN.some((k) => (r[k] || []).length > 0);
export const belumDiisi = (r) => (r?.mode || "none") !== "none" && !beraturan(r);

/** Ringkasan barang yang boleh disimpan di gudang. */
export function rulesSummary(rules, names = {}) {
  const r = rules || {};
  if (belumDiisi(r)) return "Belum diisi, menerima semua barang";
  if (!beraturan(r)) return "Semua barang";
  const parts = [];
  if ((r.fabric_types || []).length) parts.push(`kain ${r.fabric_types.join(", ")}`);
  if ((r.categories || []).length) parts.push(`kategori ${r.categories.join(", ")}`);
  if ((r.grades || []).length) parts.push(`grade ${r.grades.join("/")}`);
  if ((r.template_ids || []).length) parts.push(`${r.template_ids.length} artikel`);
  if ((r.owner_entity_ids || []).length) parts.push(`PT ${r.owner_entity_ids.map((e) => names[e] || e).join(", ")}`);
  return `Hanya ${parts.join("; ")}`;
}

/** Hanya isian alamat dari sebuah objek (formulir gudang dan lokasi). */
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
export const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));

export const toggleIn = (list, val) => ((list || []).includes(val) ? list.filter((x) => x !== val) : [...(list || []), val]);

/** Barang pesanan dari gudang ini berangkat lewat mana, menurut server (`jalur_kirim_efektif`). */
export function jalurKirim(w) {
  const j = w.jalur_kirim_efektif;
  if ((w.roles || []).includes("transit")) return "Dimuat ke truk di sini";
  if (!j) return "Belum diketahui";
  return j.cara === "transit" ? `Lewat ${j.transit_nama}` : j.lewat_gerbang ? "Langsung dari sini. Surat jalan terbit sebelum lewat gerbang" : "Langsung dari sini";
}
