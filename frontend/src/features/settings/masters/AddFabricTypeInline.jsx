import { useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import useUomConversions from "../../../hooks/useUomConversions";
import { apiErrorText } from "../../../utils/apiError";
import { uomSelectOptions } from "../../../utils/uomCatalog";

/** L01 — tambah jenis kain yang ditolak impor langsung ke master (dengan satuan kendali). */
export default function AddFabricTypeInline({ value, onAdded, onError }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(value.charAt(0).toUpperCase() + value.slice(1));
  const [uom, setUom] = useState("meter");
  const [busy, setBusy] = useState(false);
  // Fase 3 · P2 — satuan kendali dari MASTER satuan (INV-UOM-02), bukan daftar yang diketik di kode.
  useUomConversions();
  const uomOpts = uomSelectOptions({ dimensions: ["length", "weight"], extra: [uom] })
    .map((o) => ({ ...o, label: `dihitung per ${o.label}` }));
  const save = async () => {
    setBusy(true);
    try {
      await axios.post(`${API}/master/fabric-types`, { code: value.toLowerCase().replace(/[^a-z0-9_]/g, "_").replace(/^_+|_+$/g, ""), name: name.trim(), control_uom: uom });
      setOpen(false);
      onAdded?.();
    } catch (e) { onError?.(apiErrorText(e, "Gagal menambah jenis kain.")); }
    finally { setBusy(false); }
  };
  if (!open) return <Button kecil icon={Plus} testId={`cds-add-fabric-${value}`} onClick={() => setOpen(true)}>Daftarkan</Button>;
  return (
    <span className="inline-flex flex-wrap items-center gap-2" data-testid={`cds-add-fabric-form-${value}`}>
      <input className="field !w-40" aria-label="Nama jenis kain" value={name} onChange={(e) => setName(e.target.value)} data-testid={`cds-add-fabric-name-${value}`} />
      <KNSelect className="field !w-auto" value={uom} onValueChange={setUom} data-testid={`cds-add-fabric-uom-${value}`} aria-label="Satuan hitung" options={uomOpts} />
      <Button jenis="utama" kecil sibuk={busy} disabled={!name.trim()} testId={`cds-add-fabric-save-${value}`} onClick={save}>Simpan</Button>
      <Button kecil onClick={() => setOpen(false)}>Batal</Button>
    </span>
  );
}
