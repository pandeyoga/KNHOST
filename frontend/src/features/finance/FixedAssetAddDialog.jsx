/**
 * Tambah Aset Tetap (dipindah dari FixedAssetsParts supaya berkas < 500 baris; FixedAssetsParts mengekspornya ulang).
 *
 * PK-23 (FY-03) — sumber dana WAJIB dipilih (tanpa bawaan). Pilihan yang akun lawannya belum ditetapkan di Pemetaan
 * Akun tampil mati dengan alasannya (dari server: `meta.funding_sources`). Sumber kas/bank → isian Rekening.
 * G3-E2 (AT-1, O6-1) — kategori dari pengaturan PT (`meta.categories`) mengisi metode, masa manfaat, nilai sisa (%),
 * dan tarif; metode bisa ditimpa per aset ("Khusus aset ini"). Nilai sisa kosong = persen bawaan kategori (dihitung
 * server). Perkiraan penyusutan = pratinjau server (satu mesin hitung), bukan rumus di layar.
 */
import MoneyInput from "../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import { useState } from "react";
import { Plus } from "lucide-react";
import { todayWib, formatDecimal } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../components/CashAccountField";   // PK-23
import { entityFullById } from "../../utils/entityLabel";
import { MethodFields, normalizeCategories, SchedulePreviewLine, useSchedulePreview } from "./FixedAssetMethodParts";
import { parseDecimal } from "../../utils/decimalInput";

const FUNDING_FALLBACK = [
  { value: "kas", label: "Dibayar dari kas/bank", available: true, reason: "" },
  { value: "hutang", label: "Dibeli secara hutang", available: true, reason: "" },
  { value: "saldo_awal", label: "Saldo awal (aset lama)", available: true, reason: "" },
];

export function AddAssetDialog({ meta, entities = [], selectedEntity, busy, error = "", onCancel, onSubmit }) {
  const cats = normalizeCategories(meta);
  const accounts = meta?.asset_accounts || [];
  const funding = Array.isArray(meta?.funding_sources) && meta.funding_sources.length
    ? meta.funding_sources : FUNDING_FALLBACK;
  // PK-23 (N1) — PT = PT yang sedang dipilih (tombol Tambah mati di "Semua PT"); server memeriksanya lagi.
  const entityId = selectedEntity && selectedEntity !== "all" ? selectedEntity : (entities[0]?.id || "");
  const awal = cats[0];

  const [form, setForm] = useState({
    name: "", category: awal.name, acquisition_cost: "", acquisition_date: todayWib(),
    useful_life_months: awal.life_months || 60, salvage_value: "", gl_account_asset: awal.asset_account || "",
    notes: "", funding_source: "", account_id: "", method: awal.method, declining_rate_pct: awal.rate_pct || "",
    units_total: "", unit_label: awal.unit_label || "",
    location_id: "", holder_name: "", serial_number: "",   // G6-C (AT-2, 14-AT-13)
  });
  const [accState, setAccState] = useState("");
  const [localErr, setLocalErr] = useState("");
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const cat = cats.find((c) => c.name === form.category) || awal;

  // G3-E2 — kategori mengisi isian penyusutan bawaannya (masih bisa diganti).
  const onCategory = (name) => {
    const c = cats.find((x) => x.name === name) || awal;
    setForm((f) => ({ ...f, category: c.name, gl_account_asset: c.asset_account || f.gl_account_asset,
      method: c.method, useful_life_months: c.life_months || f.useful_life_months,
      declining_rate_pct: c.rate_pct || "", unit_label: c.unit_label || "" }));
  };

  const biaya = parseDecimal(form.acquisition_cost || 0) || 0;
  const salvage = parseDecimal(form.salvage_value || 0) || 0;
  const life = parseInt(form.useful_life_months || 0, 10) || 0;
  const salvageBad = form.salvage_value !== "" && biaya > 0 && salvage >= biaya;
  const isKas = form.funding_source === "kas";
  const rateBad = form.method === "declining_balance"
    && !(Number(form.declining_rate_pct) >= 1 && Number(form.declining_rate_pct) <= 100);
  const unitsBad = form.method === "units_of_production" && !(Number(form.units_total) > 0);
  const preview = useSchedulePreview(entityId, form, biaya);

  function submit() {
    if (!form.name.trim()) { setLocalErr("Nama aset wajib diisi."); return; }
    if (biaya <= 0) { setLocalErr("Harga perolehan harus lebih besar dari 0."); return; }
    if (life <= 0) { setLocalErr("Masa manfaat (bulan) harus lebih besar dari 0."); return; }
    if (salvage < 0 || salvageBad) { setLocalErr("Nilai residu harus ≥ 0 dan < harga perolehan."); return; }
    if (!form.funding_source) { setLocalErr("Pilih sumber dana perolehan aset."); return; }
    setLocalErr("");
    onSubmit({
      name: form.name.trim(), category: form.category, acquisition_cost: biaya,
      acquisition_date: form.acquisition_date, useful_life_months: life,
      salvage_value: form.salvage_value === "" ? null : salvage,   // kosong = persen bawaan kategori
      entity_id: entityId, gl_account_asset: form.gl_account_asset, notes: form.notes.trim(),
      funding_source: form.funding_source, account_id: isKas ? form.account_id : "",
      method: form.method,
      declining_rate_pct: form.method === "declining_balance" ? Number(form.declining_rate_pct) : null,
      units_total: form.method === "units_of_production" ? Number(form.units_total) : null,
      unit_label: form.method === "units_of_production" ? form.unit_label.trim() : "",
      location_id: form.location_id, holder_name: form.holder_name.trim(), serial_number: form.serial_number.trim(),
    });
  }

  // UAT 24 Okt (audit UI tahap 2) — G1-25: Simpan nonaktif sampai Nama & Harga Perolehan & masa manfaat terisi.
  // PK-23 — juga sampai sumber dana dipilih dan (kas/bank) rekeningnya bisa ditentukan; alasannya ditulis di bawah.
  const accBlocked = isKas && cashAccountBlocked(accState, form.account_id);
  const cannotSave = salvageBad || rateBad || unitsBad || !form.name.trim() || biaya <= 0 || life <= 0
    || !form.funding_source || accBlocked;
  const saveReason = !form.name.trim() || biaya <= 0 || life <= 0 ? "Isi nama, harga perolehan, dan masa manfaat."
    : salvageBad ? "Nilai residu harus lebih kecil dari harga perolehan."
      : rateBad ? "Isi tarif saldo menurun (1–100% per tahun)."
        : unitsBad ? "Isi kapasitas total untuk metode unit produksi."
          : !form.funding_source ? "Pilih sumber dana perolehan."
            : accBlocked ? cashAccountBlockReason(accState) : "";
  return (
    <FormModal open onClose={onCancel} title="Tambah Aset Tetap" icon={Plus} size="md"
      subtitle="Perolehan dijurnal otomatis: debit akun aset, kredit sesuai sumber dana."
      testId="add-asset-dialog" onSubmit={submit} busy={busy} error={error}
      submitDisabled={cannotSave} submitLabel="Simpan Aset"
      submitTestId="add-asset-submit-btn" cancelTestId="add-asset-cancel-btn">
        {localErr && <div className="notice-bar danger mb-2" data-testid="add-asset-error"><span>{localErr}</span></div>}

        <div className="grid gap-3">
          <p className="text-fs-12 text-kn-text-2" data-testid="asset-entity-line">
            PT pemilik aset: <b className="text-kn-text">{entityFullById(entities, entityId)}</b>
          </p>
          <label className="grid gap-1">
            <span className="field-label">Nama Aset *</span>
            <input data-testid="asset-name-input" className="field" value={form.name}
              placeholder="Mesin Tenun Otomatis TX-200" onChange={(e) => set("name", e.target.value)} />
          </label>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1">
              <span className="field-label">Kategori</span>
              <KNSelect data-testid="asset-category-select" className="field" value={form.category}
                onValueChange={onCategory} aria-label="Kategori aset"
                options={cats.map((c) => ({ value: c.name, label: c.name }))} />
            </label>
            <label className="grid gap-1">
              <span className="field-label">Akun Aset</span>
              <KNSelect data-testid="asset-account-select" className="field" value={form.gl_account_asset}
                onValueChange={(v) => set("gl_account_asset", v)} aria-label="Akun aset"
                placeholder="(akun kategori)"
                options={accounts.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))} />
            </label>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1">
              <span className="field-label">Harga Perolehan (Rp) *</span>
              <MoneyInput testId="asset-cost-input" className="field" value={form.acquisition_cost} placeholder="mis. 12.000.000"
                onChange={(v) => set("acquisition_cost", v)} />
            </label>
            <label className="grid gap-1">
              <span className="field-label">Tanggal Perolehan</span>
              <KNDatePicker data-testid="asset-date-input" value={form.acquisition_date}
                onChange={(v) => set("acquisition_date", v)} clearable={false} />
            </label>
          </div>

          <fieldset className="grid gap-1.5" data-testid="asset-funding">
            <legend className="field-label">Sumber Dana *</legend>
            {funding.map((f) => (
              <label key={f.value} data-testid={`asset-funding-row-${f.value}`}
                className={`flex items-start gap-2 rounded-md border border-kn-divider px-3 py-2 ${f.available
                  ? "cursor-pointer" : "cursor-not-allowed bg-kn-neutral-soft"}`}>
                <input type="radio" name="asset-funding" className="mt-0.5" value={f.value}
                  data-testid={`asset-funding-${f.value}`} checked={form.funding_source === f.value}
                  disabled={!f.available} onChange={() => set("funding_source", f.value)} />
                <span className="grid">
                  <span className={`text-fs-13 ${f.available ? "text-kn-text" : "text-kn-text-2"}`}>{f.label}</span>
                  {!f.available && (
                    <span className="text-fs-12 text-kn-text-2" data-testid={`asset-funding-reason-${f.value}`}>
                      {f.reason || "Akun lawannya belum ditetapkan di Pemetaan Akun."}
                    </span>
                  )}
                </span>
              </label>
            ))}
          </fieldset>
          {isKas && (
            <>
              <CashAccountField entityId={entityId} value={form.account_id} onChange={(v) => set("account_id", v)}
                onState={setAccState} testId="asset-cash-account" />
              <p className="text-fs-12 text-kn-text-2" data-testid="asset-lewat-tagihan">Ada faktur atau PPN? Batalkan, lalu catat lewat Hutang › Tagihan Biaya dengan
                baris aset, supaya pemasok, nomor faktur, dan PPN-nya tercatat dan PPN tidak ikut disusutkan.</p>
            </>
          )}

          <MethodFields form={form} set={set} cat={cat} methods={meta?.methods} />

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1">
              <span className="field-label">Masa Manfaat (bulan) *</span>
              <input data-testid="asset-life-input" className="field tabular-nums" type="number" min={1}
                value={form.useful_life_months} onChange={(e) => set("useful_life_months", e.target.value)} />
            </label>
            <label className="grid gap-1">
              <span className="field-label">Nilai Residu (Rp)</span>
              <MoneyInput testId="asset-salvage-input" className="field" value={form.salvage_value}
                placeholder={cat.salvage_pct ? `kosong = ${formatDecimal(cat.salvage_pct)}% dari harga perolehan` : "opsional"}
                invalid={salvageBad} hint={salvageBad ? "Residu harus lebih kecil dari harga perolehan" : undefined}
                onChange={(v) => set("salvage_value", v)} />
            </label>
          </div>

          {/* G6-C (AT-2, 14-AT-13) — lokasi kerja, pemegang, nomor seri; lokasi diubah kemudian lewat Pindah lokasi */}
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="grid gap-1">
              <span className="field-label">Lokasi kerja</span>
              <KNSelect data-testid="asset-lokasi-select" value={form.location_id} className="field" placeholder="Pilih lokasi"
                onValueChange={(v) => set("location_id", v || "")}
                options={[{ value: "", label: "— Tanpa lokasi —" }, ...(meta?.lokasi || []).map((x) => ({ value: x.id, label: x.name }))]} />
            </label>
            <label className="grid gap-1">
              <span className="field-label">Pemegang</span>
              <input data-testid="asset-pemegang-input" className="field" maxLength={80} value={form.holder_name}
                onChange={(e) => set("holder_name", e.target.value)} />
            </label>
            <label className="grid gap-1">
              <span className="field-label">Nomor seri</span>
              <input data-testid="asset-seri-input" className="field" maxLength={60} value={form.serial_number}
                onChange={(e) => set("serial_number", e.target.value)} />
            </label>
          </div>

          <label className="grid gap-1">
            <span className="field-label">Catatan</span>
            <input data-testid="asset-notes-input" className="field" value={form.notes}
              placeholder="opsional" onChange={(e) => set("notes", e.target.value)} />
          </label>

          <SchedulePreviewLine preview={preview} life={life} />
          {cannotSave && saveReason && (
            <p className="text-fs-12 text-kn-text-2" data-testid="add-asset-save-reason">Simpan aktif sesudah: {saveReason}</p>
          )}
        </div>
    </FormModal>
  );
}

export default AddAssetDialog;
