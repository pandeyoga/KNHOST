// REVISI SAMPEL — batas sample per baris (cermin backend `sample_sale_service.SAMPLE_LIMITS`):
// woven maks 5 yard · knitting maks 2 kg. Default qty saat pilih "Order Sample" = maksimum.
export const SAMPLE_LIMITS = {
  woven: { max_qty: 5, unit: "yard", label: "woven" },
  knit: { max_qty: 2, unit: "kg", label: "knitting" },
};

// L06 LN-060 — batas MAKSIMAL per jenis sample (cermin backend SAMPLE_KINDS); bukan qty wajib.
export const SAMPLE_KINDS = {
  standard: { label: "Standar", limits: { woven: 5, knit: 2 } },
  hanger: { label: "Hanger", limits: { woven: 0.5, knit: 2 } },
};

/** Nama jenis contoh di semua layar; katalog dibuat lewat jendelanya sendiri, jadi tidak ada di pilihan `SAMPLE_KINDS`. */
export const namaJenisSample = (kind) => (kind === "catalogue" ? "Katalog" : (SAMPLE_KINDS[kind || "standard"]?.label || kind));

/** Kalimat potongan dari server, angkanya tidak terpisah dari satuannya saat barisnya patah. */
export const rapatPotong = (teks) => String(teks || "").replace(/(\d+) potong (\S+) (\S+)/g, "$1\u00a0potong\u00a0$2\u00a0$3");

/** Isi satu paket potong menurut jenisnya: "2 Hanger, 1 Standar" (banyaknya = potongan). `tugas` = tugas potong yang membawa `sample_potong` dari server. */
export function ringkasJenisPotong(tugas) {
  const n = new Map();
  (tugas || []).forEach((t) => { const p = t.sample_potong; if (p) n.set(p.label, (n.get(p.label) || 0) + (p.potong?.length || 1)); });
  return [...n].map(([label, banyak]) => `${banyak}\u00a0${label}`).join(", ");
}

// Benang (tahap yarn) bukan kain — tidak bisa dipotong jadi sample (cermin backend SAMPLE_NOT_ALLOWED).
export const SAMPLE_BLOCKED_STAGES = ["yarn"];
export const canSample = (product) => !SAMPLE_BLOCKED_STAGES.includes(String(product?.stage || "").toLowerCase());

export function sampleLimit(product, kind = "standard") {
  const ft = String(product?.fabric_type || "woven").toLowerCase();
  const rule = SAMPLE_LIMITS[ft] || SAMPLE_LIMITS.woven;
  const max = (SAMPLE_KINDS[kind] || SAMPLE_KINDS.standard).limits[ft in SAMPLE_LIMITS ? ft : "woven"];
  return { ...rule, max_qty: max, kind, fabric_type: ft, base_unit: product?.base_unit || rule.unit };
}

export function clampSampleQty(product, qty, kind = "standard") {
  const { max_qty } = sampleLimit(product, kind);
  const n = Number(qty);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.min(max_qty, Math.round(n * 100) / 100);
}

export const isSampleCart = (cart) => cart.length > 0 && cart.every((i) => i.is_sample);
export const isRegularCart = (cart) => cart.length > 0 && cart.every((i) => !i.is_sample);

export const SAMPLE_STATUS_LABEL = {
  waiting_approval: "Menunggu ACC bayar",
  approved: "Siap ke gudang",
  confirmed: "Di gudang (potong)",
  partially_picked: "Sebagian dipotong",
  picked: "Dipotong · packing",
  partially_shipped: "Sebagian dikirim",
  shipped: "Dikirim / diambil",
  delivered: "Diterima",
  done: "Selesai",
  cancelled: "Dibatalkan",
};
