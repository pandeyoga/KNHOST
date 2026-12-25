import { useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import ProductSelect, { STAGE_LABELS } from "../../components/ProductSelect";
import MakloonSelect from "../../components/MakloonSelect";
import useProcessTypes from "../../hooks/useProcessTypes";
import apiErrorText from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import { adaNilai, angkaKirim } from "../../utils/isianTertutup";
import { Angka, Bagian, Isian } from "./daftarBagian";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

const STAGE_OPTS = Object.entries(STAGE_LABELS).map(([value, label]) => ({ value, label }));
export const TARIFF_UNITS = [{ value: "output", label: "Per satuan hasil" }, { value: "input", label: "Per satuan bahan" }, { value: "roll", label: "Per roll" }];
// UAT 24 Okt (audit UI tahap 2) — G4-23: nama manusia untuk variabel rumus (dulu snake_case mentah).
const RECIPE_VARS = [
  { code: "input_qty", label: "Jumlah bahan" },
  { code: "yield_factor", label: "Rendemen" },
  { code: "waste_pct", label: "Susut" },
  { code: "byproduct_pct", label: "Barang sisa" },
  { code: "gramasi", label: "Gramasi" },
  { code: "lebar", label: "Lebar" },
];

/** RecipeFormModal (M1) — buat/ubah resep konversi + preview forecast inline. */
export default function RecipeFormModal({ editTarget, makloons = [], selectedEntity, onClose, onSaved, onError }) {
  // FASE T (4a) — jenis proses dari registry hidup: `screen`/`rajut`/`pre_treatment`
  // dulu tidak ada di daftar hardcode, jadi resepnya tidak bisa dibuat dari layar ini.
  const { options: processOptions } = useProcessTypes();
  const PROC_OPTS = processOptions();
  const isEdit = !!editTarget;
  const [f, setF] = useState(() => ({
    name: editTarget?.name || "", process_type: editTarget?.process_type || "tenun",
    input_product_id: editTarget?.input_product_id || "", input_name: editTarget?.input_name || "", input_stage: editTarget?.input_stage || "yarn",
    output_product_id: editTarget?.output_product_id || "", output_name: editTarget?.output_name || "", output_stage: editTarget?.output_stage || "grey",
    byproduct_product_id: editTarget?.byproduct_product_id || "", byproduct_name: editTarget?.byproduct_name || "",
    yield_factor: editTarget?.yield_factor != null ? teksBaku(editTarget.yield_factor) : "1",
    waste_pct: editTarget?.waste_pct != null ? teksBaku(editTarget.waste_pct) : "0",
    byproduct_pct: editTarget?.byproduct_pct != null ? teksBaku(editTarget.byproduct_pct) : "0",
    default_makloon_id: editTarget?.default_makloon_id || "", default_makloon_name: editTarget?.default_makloon_name || "",
    // G4-23 — nol = kosong (dulu "0" memunculkan pratinjau "Rp 0" ganda di bawah dua isian).
    default_tariff: adaNilai(editTarget?.default_tariff) ? teksBaku(editTarget.default_tariff) : "",
    tariff_unit: editTarget?.tariff_unit || "output",
    aux_cost_default: adaNilai(editTarget?.aux_cost_default) ? teksBaku(editTarget.aux_cost_default) : "",
    formula: editTarget?.formula || "", notes: editTarget?.notes || "",
    entity_id: editTarget?.entity_id || (selectedEntity && selectedEntity !== "all" ? selectedEntity : ""),
  }));
  const [saving, setSaving] = useState(false);
  const [modalErr, setModalErr] = useState("");   // galat tampil di modal ini
  const [testQty, setTestQty] = useState("100");
  const [preview, setPreview] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const runForecast = async () => {
    try {
      const res = await axios.post(`${API}/process-recipes/forecast`, {
        input_qty: parseDecimal(testQty) || 0, yield_factor: parseDecimal(f.yield_factor) || 0,
        waste_pct: parseDecimal(f.waste_pct) || 0, byproduct_pct: parseDecimal(f.byproduct_pct) || 0, formula: f.formula,
      });
      setPreview(res.data);
    } catch (e) { setModalErr(apiErrorText(e, "Perkiraan belum bisa dihitung.")); }
  };

  const save = async () => {
    if (!f.name.trim()) { setModalErr("Isi dulu nama resepnya."); return; }
    if (!f.input_product_id || !f.output_product_id) { setModalErr("Pilih dulu bahan dan hasilnya."); return; }
    setSaving(true);
    const payload = {
      name: f.name, process_type: f.process_type,
      input_product_id: f.input_product_id, input_stage: f.input_stage,
      output_product_id: f.output_product_id, output_stage: f.output_stage,
      byproduct_product_id: f.byproduct_product_id,
      yield_factor: parseDecimal(f.yield_factor) || 0, waste_pct: parseDecimal(f.waste_pct) || 0,
      byproduct_pct: parseDecimal(f.byproduct_pct) || 0, default_makloon_id: f.default_makloon_id,
      default_tariff: angkaKirim(f.default_tariff), tariff_unit: f.tariff_unit,
      aux_cost_default: angkaKirim(f.aux_cost_default), formula: f.formula, notes: f.notes, entity_id: f.entity_id,
    };
    try {
      if (isEdit) await axios.patch(`${API}/process-recipes/${editTarget.id}`, { data: payload });
      else await axios.post(`${API}/process-recipes`, payload);
      onSaved?.();
    } catch (e) { setModalErr(apiErrorText(e, "Resep belum tersimpan. Coba lagi.")); setSaving(false); }
  };

  const ubah = (k) => (v) => setF((p) => ({ ...p, [k]: v }));
  const angka = (k, label, testId) => <Isian label={label}><Angka penuh label={label} testId={testId} step="any" value={f[k]} onChange={ubah(k)} /></Isian>;
  const tahap = (k, label, testId) => <Isian label={label}><KNSelect data-testid={testId} className="field" value={f[k]} onValueChange={ubah(k)} options={STAGE_OPTS} /></Isian>;
  const barang = (idKey, nameKey, label, testId, sisa = {}) => (
    <Isian label={label}>
      <ProductSelect triggerTestId={testId} value={f[idKey]} valueName={f[nameKey]} label="Pilih barang" {...sisa}
        onSelect={(p) => setF((x) => ({ ...x, [idKey]: p.id, [nameKey]: `${p.name} (${p.sku})` }))} />
    </Isian>
  );
  return (
    <FormModal open onClose={onClose} size="lg" testId="recipe-form-modal" busy={saving} error={modalErr}
      title={isEdit ? "Ubah resep proses" : "Buat resep proses"}
      footer={<div className="kn-modal-actions">
        <Button onClick={onClose} disabled={saving}>Batal</Button>
        <Button jenis="utama" testId="recipe-form-save" sibuk={saving} onClick={save}>Simpan resep</Button>
      </div>}>
      <div className="grid gap-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Nama *"><input data-testid="recipe-name-input" className="field" value={f.name} onChange={set("name")} placeholder="Contoh: Tenun benang jadi grey" /></Isian>
          <Isian label="Jenis proses"><KNSelect data-testid="recipe-process-type" className="field" value={f.process_type} onValueChange={ubah("process_type")} options={PROC_OPTS} /></Isian>
          {tahap("input_stage", "Tahap bahan", "recipe-input-stage")}
          {barang("input_product_id", "input_name", "Bahan *", "recipe-input-product", { stage: f.input_stage })}
          {tahap("output_stage", "Tahap hasil", "recipe-output-stage")}
          {barang("output_product_id", "output_name", "Hasil *", "recipe-output-product", { stage: f.output_stage })}
        </div>

        <Bagian judul="Hasil dan susut">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {angka("yield_factor", "Hasil per 1 bahan", "recipe-yield")}
            {angka("waste_pct", "Susut, %", "recipe-waste")}
            {angka("byproduct_pct", "Barang sisa, %", "recipe-byproduct")}
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <Isian label="Coba dengan bahan sebanyak" className="w-52"><Angka penuh label="Jumlah bahan untuk dicoba" testId="recipe-test-qty" value={testQty} onChange={setTestQty} /></Isian>
            <Button testId="recipe-forecast-btn" onClick={runForecast}>Hitung</Button>
            {preview && (
              <p className="pb-2 text-fs-14" data-testid="recipe-forecast-result">
                Hasil <b className="tabular-nums">{formatQty(preview.expected_output)}</b>, sisa <b className="tabular-nums">{formatQty(preview.expected_byproduct)}</b>
                {preview.warnings?.length > 0 && <span className="block text-fs-12 text-kn-warning-text">{preview.warnings[0]}</span>}
              </p>
            )}
          </div>
        </Bagian>

        <Bagian judul="Mitra dan ongkos">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Mitra yang biasa mengerjakan">
              <MakloonSelect triggerTestId="recipe-makloon" processType={f.process_type} value={f.default_makloon_id} valueName={f.default_makloon_name}
                onSelect={(m) => setF({ ...f, default_makloon_id: m.id, default_makloon_name: m.name })} label="Pilih mitra" />
            </Isian>
            {barang("byproduct_product_id", "byproduct_name", "Barang sisanya dicatat sebagai", "recipe-byproduct-product")}
            <Isian label="Ongkos biasanya, Rp"><MoneyInput testId="recipe-tariff" className="field" value={f.default_tariff} onChange={ubah("default_tariff")} /></Isian>
            <Isian label="Ongkos dihitung"><KNSelect data-testid="recipe-tariff-unit" className="field" value={f.tariff_unit} onValueChange={ubah("tariff_unit")} options={TARIFF_UNITS} /></Isian>
            <Isian label="Biaya bahan pembantu, Rp"><MoneyInput testId="recipe-aux" className="field" value={f.aux_cost_default} onChange={ubah("aux_cost_default")} /></Isian>
          </div>
        </Bagian>

        <details open={Boolean(f.formula)}>
          <summary className="cursor-pointer text-fs-14 font-semibold text-kn-action">Rumus perkiraan hasil khusus</summary>
          <div className="mt-2 grid gap-2">
            <input data-testid="recipe-formula" aria-label="Rumus perkiraan hasil" className="field font-mono" value={f.formula} onChange={set("formula")} placeholder="Kosong = bahan × hasil per 1 bahan, dikurangi susut" />
            {/* G4-23 — variabel rumus berlabel manusia (klik untuk menyisipkan; nama teknis di keterangan). */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-12" data-testid="recipe-formula-vars">
              <span className="text-kn-text-2">Sisipkan</span>
              {RECIPE_VARS.map((v) => (
                <button key={v.code} type="button" className="link-button" title={`Nama di rumus: ${v.code}`} data-testid={`recipe-formula-var-${v.code}`}
                  onClick={() => setF({ ...f, formula: `${(f.formula || "").trimEnd()}${f.formula?.trim() ? " " : ""}${v.code}` })}>{v.label}</button>
              ))}
            </div>
          </div>
        </details>

        <Isian label="Catatan"><textarea data-testid="recipe-notes" className="field" rows="2" value={f.notes} onChange={set("notes")} placeholder="Boleh kosong" /></Isian>
      </div>
    </FormModal>
  );
}
