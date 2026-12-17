/** RQC-T13 — biaya kiriman (izin `sales_return.post_logistics`, Finance): nominal + PPN + akun bayar. Konfirmasi persis
 *  "Catat biaya kiriman {nomor} Rp {nominal} untuk PT {pt}?"; satu niat = satu kunci idempoten, klik ganda ditahan.
 *  Akun bayar dari endpoint logistik retur yang ada (`GET /sales-returns/{id}/logistics` → `pay_accounts`), memakai retur
 *  pertama di kiriman (PT-nya sama dengan kiriman). */
import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPut } from "../../../utils/moneyRequest";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm } from "../../../services/confirmService";
import { entityFullById } from "../../../utils/entityLabel";
import { formatCurrency } from "../../../utils/formatters";
import { rp } from "./qc2Labels";

export const namaPt = (entities, id) => String(entityFullById(entities, id)).replace(/^PT\s+/i, "");

export default function ReturnManifestCost({ manifest, onSaved }) {
  const cost = manifest.cost || {};
  const [amount, setAmount] = useState(cost.amount ? String(cost.amount) : "");
  const [vat, setVat] = useState(cost.vat_amount ? String(cost.vat_amount) : "");
  const [pay, setPay] = useState(cost.pay_account_code || "");
  const [accounts, setAccounts] = useState([]);
  const [entities, setEntities] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const lock = useRef(false);
  const intent = useIntentKey("krt-biaya");
  const firstReturn = (manifest.rolls || [])[0]?.return_id || "";

  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setEntities(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => setEntities([]));
    if (!firstReturn) return;
    axios.get(`${API}/sales-returns/${firstReturn}/logistics`).then((r) => setAccounts(r.data?.pay_accounts || [])).catch(() => setAccounts([]));
  }, [firstReturn]);

  const nominal = Number(amount) || 0;
  async function simpan() {
    if (lock.current) return;
    if (nominal <= 0) { setErr("Isi biaya kiriman lebih dari 0."); return; }
    lock.current = true; setBusy(true); setErr("");
    try {
      const ok = await askConfirm({ title: `Catat biaya kiriman ${manifest.number} ${rp(nominal)} untuk PT ${namaPt(entities, manifest.entity_id)}?`,
        description: "Jurnal dibuat satu kali dan dibagi ke tiap retur menurut jumlah rolnya. Mengubah biaya membalik jurnal lama.", confirmLabel: "Catat biaya" });
      if (!ok) return;
      const body = { amount: nominal, vat_amount: Number(vat) || 0, pay_account_code: pay };
      const res = await intent.send(body, (k) => moneyPut(`${API}/sales-returns-manifests/${manifest.id}/cost`, body, k));
      onSaved?.(res.data);
    } catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(false); }
  }

  const f = "block text-[10.5px] font-semibold uppercase tracking-wide text-[#6B6B73]";
  return (
    <div className="rounded-lg border border-[#EFF0F2] bg-[#FAFBFC] p-3" data-testid="krt-cost-box">
      <p className="mb-2 text-[12px] font-semibold">Biaya kiriman{cost.amount ? ` · tercatat ${formatCurrency(cost.amount)}` : ""}</p>
      <div className="grid gap-2 sm:grid-cols-3">
        <label className={f}>Biaya (Rp)<input data-testid="krt-cost-amount" type="number" min="0" className="field mt-1 text-right tabular-nums" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label className={f}>PPN (Rp)<input data-testid="krt-cost-vat" type="number" min="0" className="field mt-1 text-right tabular-nums" value={vat} onChange={(e) => setVat(e.target.value)} /></label>
        <label className={f}>Akun pembayaran
          <KNSelect searchable data-testid="krt-cost-pay" className="field mt-1 text-xs" value={pay} onValueChange={(v) => setPay(v || "")}
            options={[{ value: "", label: "Bawaan (Pemetaan Akun)" }, ...accounts.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} /></label>
      </div>
      {!accounts.length && <p className="mt-1 text-[11px] text-[#6B6B73]" data-testid="krt-cost-pay-hint">Belum ada daftar akun bayar — biaya memakai akun bawaan di Pemetaan Akun.</p>}
      {err && <p className="mt-2 text-[11.5px] text-[#A8221A]" role="alert" data-testid="krt-cost-error">{err}</p>}
      <button type="button" className="primary-button mt-2" disabled={busy} data-testid="krt-cost-save" onClick={simpan}>{cost.amount ? "Ubah biaya" : "Catat biaya"}</button>
    </div>
  );
}
