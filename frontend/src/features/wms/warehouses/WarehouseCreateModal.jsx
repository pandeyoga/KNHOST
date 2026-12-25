/** Formulir "Gudang baru". Isian dan aturan simpannya milik `WarehouseMasterView`. */
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import LocationFields from "../../../components/LocationFields";
import PemilikBarang from "../../../components/PemilikBarang";
import { entityFullById } from "../../../utils/entityLabel";
import { Pilihan } from "../formParts";

export default function WarehouseCreateModal({
  open, onClose, form, setForm, pickLoc, locTried, saving, canWrite, writeBlockHint, entities, selectedEntity,
  pemilik = null, onSubmit, error,
}) {
  return (
    <FormModal open={open} onClose={onClose} title="Gudang baru" size="lg" testId="wh-create-form" busy={saving} error={error}
      footer={({ tutup }) => (
        <>
          {!canWrite && <p data-testid="wh-form-scope-note" className="mr-auto text-fs-12 text-kn-warning-text">{writeBlockHint}</p>}
          <Button onClick={tutup} disabled={saving}>Batal</Button>
          <Button jenis="utama" testId="wh-form-save" onClick={onSubmit} sibuk={saving} disabled={!canWrite && form.sharing_mode === "dedicated"}
            title={canWrite ? undefined : writeBlockHint}>Simpan gudang</Button>
        </>
      )}>
      <div className="grid gap-2 sm:grid-cols-2">
        {[["code", "Kode gudang *", "mis. WH-SMG"], ["name", "Nama gudang *", "mis. Gudang Semarang"],
          ["bin_code", "Kode bin pertama", "mis. A1-01"]].map(([key, label, ph]) => (
          <label key={key} className="block">
            <span className="field-label">{label}</span>
            <input data-testid={`wh-form-${key}`} className="field" placeholder={ph}
              value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
          </label>
        ))}
        <label className="block">
          <span className="field-label">Kapasitas bin pertama (roll)</span>
          <input data-testid="wh-form-bin_capacity" className="field" type="number"
            value={form.bin_capacity}
            onChange={(e) => setForm({ ...form, bin_capacity: e.target.value })} />
        </label>
        <LocationFields testId="wh-form-loc" compact showErrors={locTried} value={pickLoc(form)} onChange={(p) => setForm((f) => ({ ...f, ...p }))} />
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="field-label">Lintang (opsional)</span>
            <input data-testid="wh-form-lat" className="field" type="number" step="0.0001"
              placeholder="mis. -6.9175" value={form.lat}
              onChange={(e) => setForm({ ...form, lat: e.target.value })} />
          </label>
          <label className="block">
            <span className="field-label">Bujur (opsional)</span>
            <input data-testid="wh-form-lng" className="field" type="number" step="0.0001"
              placeholder="mis. 107.6191" value={form.lng}
              onChange={(e) => setForm({ ...form, lng: e.target.value })} />
          </label>
        </div>
      </div>

      <fieldset className="mt-4 grid gap-2">
        <legend className="field-label">Siapa yang boleh memakai?</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          <Pilihan name="wh-mode" testId="wh-form-mode-shared" checked={form.sharing_mode === "shared"} label="Semua PT"
            ket="Dipakai bersama oleh semua PT." onChange={() => setForm({ ...form, sharing_mode: "shared" })} />
          <Pilihan name="wh-mode" testId="wh-form-mode-dedicated" checked={form.sharing_mode === "dedicated"}
            label={`Khusus ${pemilik?.tampil && !selectedEntity ? "satu PT" : entityFullById(entities, selectedEntity)}`}
            ket="PT lain tidak melihat gudang ini." onChange={() => setForm({ ...form, sharing_mode: "dedicated" })} />
        </div>
        {form.sharing_mode === "dedicated" && <PemilikBarang pemilik={pemilik} label="Khusus untuk PT" testId="wh-form-pt" />}
      </fieldset>
    </FormModal>
  );
}
