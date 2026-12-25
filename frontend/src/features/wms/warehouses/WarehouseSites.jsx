/** Lokasi (kawasan) gudang: satu lokasi bisa berisi beberapa gudang. Daftar, tambah, dan hapus yang masih kosong. */
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import LocationFields from "../../../components/LocationFields";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { notifySuccess } from "../../../utils/feedback";
import { createSite, deleteSite, errText, seedBlueprint } from "./warehouseApi";
import { pickLoc } from "./warehouseProfileUtils";

export default function WarehouseSites({ sites, canCreate, canDelete, onClose, onChanged }) {
  const [baru, setBaru] = useState(null);
  const [error, setError] = useState("");
  const jalan = async (fn, ok, gagal) => {
    setError("");
    try { const r = await fn(); notifySuccess("Tersimpan", typeof ok === "function" ? ok(r) : ok); onChanged(); return true; }
    catch (e) { setError(errText(e, gagal)); return false; }
  };
  const simpan = async () => {
    if (!baru.name.trim()) { setError("Nama lokasi wajib diisi."); return; }
    if (await jalan(() => createSite({ name: baru.name.trim(), ...pickLoc(baru) }), "Lokasi ditambahkan.", "Gagal menambah lokasi.")) setBaru(null);
  };
  return (
    <>
      <DetailPopup open onClose={onClose} testId="wh-sites" title="Lokasi gudang" maxWidth="max-w-xl" footer={canCreate && (
        <>
          {!sites.length && (
            <Button testId="wh-seed-blueprint" onClick={() => jalan(seedBlueprint, (r) => `${r.created_sites} lokasi dan ${r.created_warehouses} gudang dibuat.`, "Gagal membuat susunan awal.")}>Buat susunan awal</Button>
          )}
          <Button jenis="utama" icon={Plus} testId="wh-site-add" onClick={() => { setError(""); setBaru({ name: "", city: "" }); }}>Tambah lokasi</Button>
        </>
      )}>
        {!baru && <ErrorNotice message={error} onDismiss={() => setError("")} testId="wh-sites-error" />}
        <ResponsiveTable testId="wh-sites-list" rows={sites} rowTestId={(s) => `wh-site-chip-${s.id}`} what="lokasi" empty="Belum ada lokasi."
          actions={canDelete ? (s) => (s.warehouse_count === 0
            ? <IconButton kecil icon={Trash2} label={`Hapus ${s.name}`} testId={`wh-site-del-${s.id}`} onClick={() => jalan(() => deleteSite(s.id), `Lokasi ${s.name} dihapus.`, "Gagal menghapus lokasi.")} />
            : null) : undefined}
          columns={[
            { key: "name", header: "Lokasi", render: (s) => <b>{s.name}</b> },
            { key: "city", header: "Kota", mobile: "subtitle" },
            { key: "warehouse_count", header: "Gudang", align: "right", mobile: "amount", render: (s) => `${s.warehouse_count} gudang` },
          ]} />
      </DetailPopup>
      {baru && (
        <FormModal open onClose={() => setBaru(null)} title="Lokasi baru" size="sm" onSubmit={simpan} submitLabel="Simpan lokasi" error={error} testId="wh-site-form" submitTestId="wh-site-save">
          <div className="grid gap-3">
            <label className="block"><span className="field-label">Nama lokasi</span>
              <input data-testid="wh-site-name" className="field w-full" value={baru.name} onChange={(e) => setBaru({ ...baru, name: e.target.value })} />
            </label>
            <LocationFields testId="wh-site-loc" compact value={pickLoc(baru)} onChange={(p) => setBaru((s) => ({ ...s, ...p }))} />
          </div>
        </FormModal>
      )}
    </>
  );
}
