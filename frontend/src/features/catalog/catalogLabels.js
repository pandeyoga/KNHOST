/**
 * UAT 24 Okt (audit UI tahap 2) — G4-19: label manusia untuk jenis kain, tahap bahan & sumbu varian di
 * layar Produk & Varian. Dulu subjudul/kartu/tab Informasi mencetak kode mentah ("woven"), sumbu
 * "color × size × material", dan satu tahap bernama tiga cara ("Kain Jadi", "Finished (…)", "Kain jadi").
 * Sumber label = registri domain (`useDomainEnums`) supaya SAMA dengan isian form & filter.
 */
import useDomainEnums from "../../hooks/useDomainEnums";

// Nilai tahap lama di data induk → kode registri.
const LEGACY_STAGE = { greige: "grey", dyed: "finished" };
// Cadangan selama registri belum termuat (label sama dengan registri backend).
const FALLBACK = {
  fabric_type: { woven: "Woven (Tenun)", knit: "Knit (Rajut)" },
  stage: { yarn: "Benang (Yarn)", grey: "Grey / Greige (Kain Mentah)", finished: "Finished (Jadi, dyed/printed)" },
};
// Pola UI 16 Nov (M22) — label RINGKAS untuk kepala rincian & kartu katalog. Dulu lencana di foto menulis label registri
// lengkap ("Finished (Jadi — Dyed/Printed) · Woven (Tenun)") yang dibaca sebagai istilah teknis. Label lengkap tetap
// dipakai di isian, saringan, dan tab Informasi; kode di luar peta ini memakai label registri.
const SHORT = {
  stage: { yarn: "Benang", grey: "Kain mentah", pfd: "Kain siap celup", pfp: "Kain siap cetak", finished: "Kain jadi", remnant: "Sisa potongan", byproduct: "Hasil samping" },
  fabric_type: { woven: "Tenun", knit: "Rajut" },
};
// PRODUK-1 (T-15) — tab Informasi menyebut tahapnya dengan kata sehari-hari, bukan "Finished (Jadi, dyed/printed)".
const TAHAP_PANJANG = { grey: "Kain mentah, belum dicelup", finished: "Kain jadi, dicelup atau dicetak" };
// Sumbu varian yang labelnya masih kunci Inggris.
const AXIS_LABEL = {
  color: "Warna", colour: "Warna", warna: "Warna", size: "Ukuran", material: "Material", grade: "Grade",
  lebar: "Lebar", width: "Lebar", motif: "Motif", gramasi: "Gramasi", pattern: "Motif",
};

export const axisLabel = (a) => {
  const raw = String(a?.label || "").trim();
  const key = String(a?.key || "").trim().toLowerCase();
  return AXIS_LABEL[raw.toLowerCase()] || (raw && raw.toLowerCase() !== key ? raw : AXIS_LABEL[key] || raw || key);
};

export const axesText = (axes) => (axes || []).map(axisLabel).join(" × ");

export function useCatalogLabels() {
  const { labelOf } = useDomainEnums();
  const label = (name, v) => {
    if (!v) return "—";
    const hit = labelOf(name, v);
    return hit && hit !== v ? hit : FALLBACK[name]?.[v] || v;
  };
  const short = (name, v) => (v ? SHORT[name][v] || label(name, v) : "");
  return {
    stageLabel: (v) => label("stage", LEGACY_STAGE[v] || v),
    fabricLabel: (v) => label("fabric_type", v),
    stageShort: (v) => short("stage", LEGACY_STAGE[v] || v),
    fabricShort: (v) => short("fabric_type", v),
    tahapPanjang: (v) => TAHAP_PANJANG[LEGACY_STAGE[v] || v] || short("stage", LEGACY_STAGE[v] || v) || "Belum diisi",
  };
}
