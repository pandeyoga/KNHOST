/** L03 LN-034 — hasil teknis uji ulang (lulus/gagal) untuk satu supplier: tanpa harga, tanpa kontrak baru. */
import { useEffect, useState } from "react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { formatDate } from "../../utils/formatters";
import { Field, Footer, Hint, PilihSatu } from "./RndField";
import { revalContractOptions } from "./rndApi";

const TYPE = { purchase: "pembelian", makloon: "makloon" };
// AUD-RND-03 — keputusan owner 2026-10-21: kontrak tidak aktif boleh jadi referensi historis (diberi label).
const HISTORIC = { terminated: "dihentikan", expired: "kedaluwarsa", cancelled: "batal" };

function ContractField({ sampleId, value, onChange }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    revalContractOptions(sampleId).then((r) => setRows(r?.items || [])).catch(() => setRows([]));
  }, [sampleId]);
  return (
    <Field label="Kontrak harga yang diuji">
      <KNSelect data-testid="reval-contract-select" className="field" value={value} searchable
        options={[{ value: "", label: rows.length ? "Tanpa kontrak" : "Pemasok ini belum punya kontrak" },
          ...rows.map((c) => ({ value: c.id, label: [c.contract_number, TYPE[c.contract_type] || c.contract_type, !c.product_id && "umum", c.valid_to && `sampai ${formatDate(c.valid_to)}`, HISTORIC[c.status]].filter(Boolean).join(", ") }))]}
        onValueChange={onChange} />
    </Field>
  );
}

export default function RevalDecideModal({ sample, onClose, onConfirm, busy, error = "" }) {
  const rv = sample.revalidation || {};
  const rounds = (sample.rounds || []).filter((r) => r.supplier_id === rv.supplier_id && r.result);
  const hasAcc = rounds.some((r) => r.result === "acc");
  const [result, setResult] = useState(hasAcc ? "pass" : "fail");
  const [note, setNote] = useState("");
  const [contractId, setContractId] = useState("");
  const noteOk = result === "pass" || note.trim().length >= 5;
  const passBlocked = result === "pass" && !hasAcc;
  return (
    <FormModal open onClose={onClose} size="md" testId="reval-decide-modal" error={error}
      title="Hasil uji ulang" subtitle={[sample.number, rv.supplier_name, `uji ke-${rv.cycle_no || 1}`].filter(Boolean).join(", ")}
      footer={<Footer onClose={onClose} onConfirm={() => onConfirm({ result, note, contract_id: contractId })} busy={busy}
        testId="reval-decide-confirm" confirmLabel={result === "pass" ? "Simpan, lulus" : "Simpan, gagal"}
        disabled={!noteOk || passBlocked} title={passBlocked ? "Belum ada ronde ACC dari pemasok ini" : !noteOk ? "Tulis temuannya dulu" : ""} />}>
      <div className="grid gap-4">
        <p className="text-fs-14 text-kn-text-2" data-testid="reval-decide-info">Hanya untuk {rv.supplier_name}. Harga, kontrak, dan barang {sample.product_sku} tidak berubah.</p>
        <PilihSatu label="Hasil" testId="reval-result-picker" awalan="reval-result" value={result} onChange={setResult} sebaris
          options={[{ key: "pass", label: "Lulus" }, { key: "fail", label: "Gagal" }]} />
        {passBlocked && <Hint tone="warn" testId="reval-no-acc">Belum ada ronde ACC dari pemasok ini, jadi hanya bisa dinyatakan gagal.</Hint>}
        {result === "fail" && <Hint tone="warn" testId="reval-fail-info">Hasil gagal menunggu keputusan penanggung jawab. Produksi, stok, dan kontrak tetap berjalan.</Hint>}
        <Field label={result === "fail" ? "Temuan *" : "Catatan"}>
          <textarea className="field" rows={3} data-testid="reval-decide-note" value={note} onChange={(e) => setNote(e.target.value)}
            placeholder={result === "fail" ? "Contoh: warna meleset, kain lebih kasar" : "Boleh kosong"} />
        </Field>
        <ContractField sampleId={sample.id} value={contractId} onChange={setContractId} />
      </div>
    </FormModal>
  );
}
