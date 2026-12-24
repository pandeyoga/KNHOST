/** SupplierLabelPatternEditor — cara membaca label roll pemasok (GS1 / QR JSON / teks berpemisah / regex) + uji scan contoh. */
import { useState } from "react";
import useUomConversions from "../../hooks/useUomConversions";   // INV-UOM-02 — satuan dari master
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import apiErrorText from "../../utils/apiError";
import { Bagian, DaftarNilai, Isian } from "./daftarBagian";

export const DEFAULT_LABEL_PATTERN = {
  format: "auto", length_unit: "yard", delimiter: "|",
  fields: ["supplier_sku", "lot", "roll_no", "length", "weight_kg", "color_code"],
  regex: "", json_keys: {}, gs1_ai_map: {},
};

const FORMATS = [
  { value: "auto", label: "Otomatis" },
  { value: "gs1", label: "GS1" },
  { value: "qr_json", label: "QR berisi JSON" },
  { value: "delimited", label: "Teks dengan pemisah, contoh SKU|LOT|ROLL" },
  { value: "regex", label: "Pola teks khusus (regex)" },
];
const GS1_FIELDS = [
  { key: "supplier_sku", label: "Kode barang", def: "240" }, { key: "lot", label: "Lot", def: "10" },
  { key: "roll_no", label: "Nomor roll", def: "21" }, { key: "length_yd", label: "Panjang, yard", def: "323" },
  { key: "length_m", label: "Panjang, meter", def: "311" }, { key: "weight_kg", label: "Berat, kg", def: "310" },
  { key: "color_code", label: "Kode warna", def: "91" },
];
const LABELS = { supplier_sku: "Kode barang", gtin: "GTIN", lot: "Lot", roll_no: "No. roll", length: "Panjang", length_unit: "Satuan", weight_kg: "Berat, kg", color_code: "Warna", count: "Jumlah", format: "Format" };

export default function SupplierLabelPatternEditor({ value, onChange }) {
  const { unitOptions: _uomOpts } = useUomConversions();   // INV-UOM-02
  const uomLengthOptions = _uomOpts("length");
  const p = { ...DEFAULT_LABEL_PATTERN, ...(value || {}) };
  const set = (patch) => onChange({ ...p, ...patch });
  const [sample, setSample] = useState("");
  const [result, setResult] = useState(null);
  const aiFor = (f) => Object.entries(p.gs1_ai_map || {}).find(([, v]) => v === f.key)?.[0] ?? f.def;
  const setAi = (f, ai) => {
    const m = Object.fromEntries(Object.entries(p.gs1_ai_map || {}).filter(([, v]) => v !== f.key));
    if (ai.trim() && ai.trim() !== f.def) m[ai.trim()] = f.key;
    set({ gs1_ai_map: m });
  };

  const test = async () => {
    try {
      const r = await axios.post(`${API}/suppliers/label-pattern/test`, { raw: sample, pattern: p });
      setResult(r.data);
    } catch (e) { setResult({ ok: false, error: apiErrorText(e, "Belum bisa dicoba.") }); }
  };

  return (
    <Bagian judul="Label roll pemasok" testId="supplier-label-pattern">
      <div className="grid gap-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Bentuk label">
            <KNSelect data-testid="label-pattern-format" value={p.format} onValueChange={(v) => set({ format: v })} className="field" options={FORMATS} />
          </Isian>
          <Isian label="Satuan panjang bila tidak tertulis">
            <KNSelect data-testid="label-pattern-unit" value={p.length_unit} onValueChange={(v) => set({ length_unit: v })} className="field" options={uomLengthOptions} />
          </Isian>
          {(p.format === "delimited" || p.format === "auto") && (
            <>
              <Isian label="Pemisah"><input data-testid="label-pattern-delimiter" value={p.delimiter} onChange={(e) => set({ delimiter: e.target.value })} className="field font-mono" maxLength={3} /></Isian>
              <Isian label="Urutan kolom, pisahkan dengan koma">
                <input data-testid="label-pattern-fields" value={(p.fields || []).join(",")} className="field font-mono"
                  onChange={(e) => set({ fields: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })}
                  placeholder="supplier_sku,lot,roll_no,length,weight_kg,kode_warna" />
              </Isian>
            </>
          )}
          {p.format === "regex" && (
            <Isian label="Pola, contoh (?P<supplier_sku>…) (?P<lot>…) (?P<roll_no>…) (?P<length>…)" className="sm:col-span-2">
              <input data-testid="label-pattern-regex" value={p.regex} onChange={(e) => set({ regex: e.target.value })} className="field font-mono" />
            </Isian>
          )}
        </div>
        {(p.format === "gs1" || p.format === "auto") && (
          <details open={Object.keys(p.gs1_ai_map || {}).length > 0}>
            <summary className="cursor-pointer text-fs-14 font-semibold text-kn-action">Nomor kode GS1</summary>
            <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {GS1_FIELDS.map((f) => (
                <Isian key={f.key} label={f.label}>
                  <input data-testid={`label-pattern-ai-${f.key}`} value={aiFor(f)} onChange={(e) => setAi(f, e.target.value)} className="field font-mono" placeholder={f.def} />
                </Isian>
              ))}
            </div>
          </details>
        )}
        <div className="flex items-end gap-2">
          <Isian label="Coba dengan satu scan" className="flex-1">
            <input data-testid="label-pattern-sample" value={sample} onChange={(e) => setSample(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); test(); } }}
              className="field font-mono" placeholder="(240)ABC-01(10)DL77(21)R0001(3230)00012000" />
          </Isian>
          <Button testId="label-pattern-test-btn" onClick={test} disabled={!sample.trim()}>Coba</Button>
        </div>
        {result && (
          <div data-testid="label-pattern-test-result">
            {result.ok
              ? <DaftarNilai isi={Object.entries(result.decoded).filter(([k]) => k !== "raw").map(([k, v]) => [LABELS[k] || k, v === null || v === "" ? "" : String(v)])} />
              : <p className="text-fs-14 text-kn-danger-text">{String(result.error)}</p>}
          </div>
        )}
      </div>
    </Bagian>
  );
}
