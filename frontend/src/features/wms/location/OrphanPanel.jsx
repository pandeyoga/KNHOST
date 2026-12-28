/** Roll fisik yang kotaknya sudah tidak ada di data gudang. Membetulkan alamat wajib beralasan dan tercatat. */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import HelpTip from "../../../components/HelpTip";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";

export default function OrphanPanel({ whId, binOptions, segar = 0, onChanged }) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [edit, setEdit] = useState(null);
  const load = () => { setErr(null); return axios.get(`${API}/warehouses/${whId}/orphans`).then((r) => setRows(r.data.rolls)).catch(setErr); };
  useEffect(() => { if (whId) { setRows(null); load(); } }, [whId]); // eslint-disable-line
  useEffect(() => { if (segar && rows) load(); }, [segar]); // eslint-disable-line
  return (
    <div className="space-y-2">
      <ListToolbar testId="lp-orphan-bar" count={rows ? `${formatQty(rows.length)} roll` : ""}>
        <HelpTip testId="lp-orphan-help" text="Roll ini tetap terhitung sebagai stok. Cek dulu letaknya di gudang, lalu betulkan alamatnya. Barang tidak dipindah otomatis." />
      </ListToolbar>
      <ResponsiveTable testId={rows && !rows.length ? "lp-orphans-empty" : "lp-orphans"} rows={rows || []} rowTestId={(r) => `lp-orphan-${r.id}`} what="roll"
        loading={!rows && !err} error={err} onRetry={load} empty="Semua roll di gudang ini punya alamat yang terdaftar."
        actions={(r) => <Button kecil testId={`lp-orphan-open-${r.id}`} onClick={() => setEdit(r)}>Betulkan alamat</Button>}
        columns={[
          { key: "roll_no", header: "Roll", render: (r) => <b>{r.roll_no}</b> },
          { key: "sku", header: "Barang", mobile: "subtitle", lebar: 300, render: (r) => r.product_name || r.sku },
          { key: "qty", header: "Sisa", align: "right", mobile: "amount", render: (r) => `${q(r.length_remaining)} ${r.unit || ""}` },
          { key: "bin_id", header: "Alamat lama", render: (r) => <span className="font-mono">{r.bin_id}</span> },
        ]} />
      {edit && <BetulkanAlamat roll={edit} binOptions={binOptions} onClose={() => setEdit(null)} onDone={() => { setEdit(null); load(); onChanged?.(); }} />}
    </div>
  );
}

function BetulkanAlamat({ roll, binOptions, onClose, onDone }) {
  const [bin, setBin] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setErr(""); setBusy(true);
    try {
      await axios.post(`${API}/inventory/rolls/${roll.id}/fix-location`, { bin_id: bin, reason });
      notifySuccess("Alamat dibetulkan", roll.roll_no);
      onDone();
    } catch (e) { setErr(apiErrorText(e, "Gagal membetulkan alamat")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="sm" testId={`lp-orphan-form-${roll.id}`} title={`Betulkan alamat ${roll.roll_no}`}
      subtitle={`Alamat lama ${roll.bin_id}`} onSubmit={submit} submitLabel="Simpan alamat" submitDisabled={reason.trim().length < 5} busy={busy} error={err}>
      <div className="space-y-3 text-fs-13">
        <label className="block"><span className="field-label">Kotak baru</span>
          <KNSelect data-testid={`lp-orphan-bin-${roll.id}`} value={bin} onValueChange={setBin} className="field w-full" searchable
            options={[{ value: "", label: "Kosongkan, jadi belum punya rak" }, ...binOptions]} />
        </label>
        <label className="block"><span className="field-label">Alasan (hasil cek di gudang)</span>
          <input value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`lp-orphan-reason-${roll.id}`} className="field w-full" />
        </label>
      </div>
    </FormModal>
  );
}
