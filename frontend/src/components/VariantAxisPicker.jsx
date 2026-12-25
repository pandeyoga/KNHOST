import { useMemo, useState, useEffect } from "react";
import { Check } from "lucide-react";
import { variantLabel, variantAttributes } from "../utils/variants";
import TitikWarna from "./TitikWarna";

/** Semua dimensi yang ada dipilih secara eksplisit; tidak pernah fallback ke SKU lain. */
export default function VariantAxisPicker({ variants = [], selectedId, onSelect, testIdPrefix = "axis" }) {
  const selected = variants.find(v => v.id === selectedId);
  const [choices, setChoices] = useState(() => variantAttributes(selected));
  useEffect(() => { if (selected) setChoices(variantAttributes(selected)); }, [selectedId]); // eslint-disable-line
  const axes = useMemo(() => {
    const keys = [...new Set(variants.flatMap(v => Object.keys(variantAttributes(v))))];
    return keys.map(key => ({ key, values: [...new Set(variants.map(v => String(variantAttributes(v)[key] ?? "")))].sort() }));
  }, [variants]);
  const pick = (key, value) => {
    const next = { ...choices, [key]: value };
    setChoices(next);
    const matches = variants.filter(v => axes.every(a => String(variantAttributes(v)[a.key] ?? "") === String(next[a.key] ?? "")));
    // L01 — POV tanpa grade: varian beda grade tampak sama → pilih stok terbanyak (alokasi grade di server).
    const best = [...matches].sort((a, b) => Number(b.stock_available ?? b.stock ?? 0) - Number(a.stock_available ?? a.stock ?? 0))[0];
    onSelect(matches.length === 1 ? matches[0] : (matches.length > 1 && !matches.some((m) => m.grade) ? best : null));
  };
  const labels = { color: "Warna", grade: "Grade", origin: "Asal", lebar: "Lebar", size: "Ukuran", material: "Material", quality: "Kualitas" };
  return <div data-testid={`${testIdPrefix}-axes`} className="space-y-3">
    {axes.filter(a => a.values.length > 1).map(a => <fieldset key={a.key}>
      <legend className="mb-1.5 text-fs-13 font-semibold" data-testid={`${testIdPrefix}-label-${a.key}`}>{labels[a.key] || a.key.replaceAll("_", " ")}</legend>
      <div className="flex flex-wrap gap-2">{a.values.map((value, i) => {
        const active = String(choices[a.key] ?? "") === value;
        const sample = variants.find(v => String(variantAttributes(v)[a.key] ?? "") === value);
        return <button type="button" data-testid={`${testIdPrefix}-${a.key}-${i}`} key={value} onClick={() => pick(a.key, value)} aria-pressed={active}
          className={`inline-flex min-h-10 max-sm:min-h-touch items-center gap-2 rounded-md border px-3 py-2 text-fs-13 transition-colors ${active ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-divider hover:bg-kn-neutral-soft"}`}>
          {a.key === "color" && <TitikWarna barang={sample} nama={value} ukuran={16} />}
          {value || "Standar"}{active && <Check size={12} />}
        </button>;
      })}</div>
    </fieldset>)}
    {!selected && <p role="status" data-testid={`${testIdPrefix}-unavailable`} className="notice-bar warning">Kombinasi tidak tersedia atau belum unik. Pilih kombinasi lain.</p>}
    {selected && <p data-testid={`${testIdPrefix}-selection`} className="text-fs-13 text-kn-text-2">{variantLabel(selected)} <span className="text-kn-text">{selected.sku}</span></p>}
  </div>;
}
