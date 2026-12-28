// P02 — utilitas lokasi: istilah tampilan, normalisasi struktur lama/baru, format per satuan.
export const uid = (p) => `${p}_${Math.random().toString(36).slice(2, 9)}`;
const nf = new Intl.NumberFormat("id-ID");
export const q = (v) => nf.format(Math.round((v || 0) * 100) / 100);

// Istilah tampilan (pemilik, 28 Des 2026): alamat hanya BARIS (`zone` di data) dan nomor RAK (`rack`), mis. A-01.
// Tingkat (`level`) dan kotak (`bin`) pilihan: hanya tampil di gudang yang raknya memang dibagi-bagi. Rak tanpa tingkat = satu `bin` di dalamnya.
export const TERMS = { site: "Lokasi", warehouse: "Gudang", zone: "Baris", rack: "Rak", level: "Tingkat", bin: "Kotak" };

/** Nama tingkat yang tersimpan "Level 4" dibaca "Tingkat 4"; nama lain apa adanya. Data tidak diubah. */
export const namaTingkat = (n) => String(n || "").replace(/^level\s+(?=\d+$)/i, "Tingkat ");
/** Sama, untuk alamat dari server: "Zona W/Rak W01/Level 4/W01-L4-01". */
export const alamatTingkat = (p) => String(p || "").replace(/(^|\/)level\s+(?=\d+(?:\/|$))/gi, "$1Tingkat ");

export const FUNCTION_OPTIONS = [
  { value: "", label: "Ikut induk" },
  { value: "storage", label: "Penyimpanan" },
  { value: "qc", label: "QC / Karantina" },
  { value: "staging", label: "Staging" },
  { value: "return", label: "Retur" },
];
export const FUNCTION_LABEL = { storage: "Penyimpanan", qc: "QC / Karantina", staging: "Staging", return: "Retur" };

// PREP-C (K-GDG-05) — `storage_form` zona (rak / petak lantai; kosong = ikut gedung) ikut dipertahankan.
const keep = (n) => ({ function: n.function || "", rules: n.rules || {}, ...(n.storage_form ? { storage_form: n.storage_form } : {}) });
export const ZONE_FORM_OPTIONS = [
  { value: "", label: "Ikut gedung" },
  { value: "rack", label: "Rak bertingkat" },
  { value: "floor", label: "Petak lantai (stacker)" },
];

// Rak lama (rack.bins langsung) → satu Tingkat ber-id tetap `${rack.id}_lv1` (sama dengan skrip migrasi).
export function normalizeZones(zones) {
  return (zones || []).map((z) => ({
    ...keep(z), id: z.id || uid("zone"), name: z.name || "", code: z.code || "",
    racks: (z.racks || []).map((r) => {
      let levels = r.levels;
      if ((!levels || levels.length === 0) && (r.bins || []).length) {
        levels = [{ id: `${r.id}_lv1`, name: "Tingkat 1", bins: r.bins }];
      }
      return {
        ...keep(r), id: r.id || uid("rack"), name: r.name || "", code: r.code || "", ...(r.pos ? { pos: r.pos } : {}),
        levels: (levels || []).map((l) => ({
          ...keep(l), id: l.id || uid("level"), name: l.name || "", code: l.code || "",
          bins: (l.bins || []).map((b) => ({
            ...keep(b), id: b.id || uid("bin"), code: b.code || "",
            capacity: Number(b.capacity || 0), capacity_rolls: b.capacity_rolls || null,
          })),
        })),
      };
    }),
  }));
}

// Isi per satuan — meter, yard dan kg TIDAK pernah dijumlahkan (DEV-F03).
export function fmtUnits(byUnit) {
  const e = Object.entries(byUnit || {}).filter(([, v]) => v);
  return e.length ? e.map(([u, v]) => `${q(v)} ${u}`).join(" · ") : "—";
}

/** Pohon stok satu PT → angka kartu (rak, belum ditempatkan, alamat tak terdaftar) dengan bentuk yang sama seperti `/locations`. */
export function angkaPt(tree) {
  const kosong = () => ({ rolls: 0, by_unit: {} });
  const out = { binned: kosong(), unassigned: kosong(), orphan: kosong() };
  (tree?.children || []).forEach((n) => {
    const t = { zone: out.binned, unassigned: out.unassigned, orphan: out.orphan }[n.kind];
    if (!t) return;   // dalam perjalanan: belum ada di gudang ini
    t.rolls += n.rolls || 0;
    Object.entries(n.by_unit || {}).forEach(([u, v]) => { t.by_unit[u] = (t.by_unit[u] || 0) + (v.total || 0); });
  });
  return out;
}

/** Pohon stok (satu PT atau semua) → { idBin: jumlah roll }. */
export function rollPerBin(tree) {
  const out = {};
  const jalan = (n) => { if (n.kind === "bin") out[n.id] = n.rolls || 0; (n.children || []).forEach(jalan); };
  if (tree) jalan(tree);
  return out;
}

export function ruleSummary(rules) {
  const r = rules || {};
  const parts = [];
  if ((r.categories || []).length) parts.push(`Kategori: ${r.categories.join(", ")}`);
  if ((r.grades || []).length) parts.push(`Grade: ${r.grades.join(", ")}`);
  if ((r.fabric_types || []).length) parts.push(`Kain: ${r.fabric_types.join(", ")}`);
  if ((r.template_ids || []).length) parts.push(`${r.template_ids.length} artikel`);   // PREP-C (K-GDG-08)
  if ((r.owner_entity_ids || []).length) parts.push(`${r.owner_entity_ids.length} PT`);
  if (r.single_lot) parts.push("1 lot per rak");
  else if (r.single_sku) parts.push("1 barang per rak");
  return parts.join(" · ");
}
