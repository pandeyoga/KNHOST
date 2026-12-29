/** RQC-T13 — biaya kiriman (izin `sales_return.post_logistics`, Finance): nominal + PPN + akun bayar. Konfirmasi persis
 *  "Catat biaya kiriman {nomor} Rp {nominal} untuk PT {pt}?"; satu niat = satu kunci idempoten, klik ganda ditahan.
 *  Akun bayar dari endpoint logistik retur yang ada (`GET /sales-returns/{id}/logistics` → `pay_accounts`), memakai retur
 *  pertama di kiriman (PT-nya sama dengan kiriman). */
import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPut } from "../../../utils/moneyRequest";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm } from "../../../services/confirmService";
import { entityFullById } from "../../../utils/entityLabel";
import { formatCurrency } from "../../../utils/formatters";
import RekeningOngkir from "../RekeningOngkir";
import { rp } from "./qc2Labels";
import { teksBaku } from "../../../utils/decimalInput";

export const namaPt = (entities, id) => String(entityFullById(entities, id)).replace(/^PT\s+/i, "");

export default function ReturnManifestCost({ manifest, onSaved }) {
  const cost = manifest.cost || {};
  const [amount, setAmount] = useState(cost.amount ? teksBaku(cost.amount) : "");
  const [vat, setVat] = useState(cost.vat_amount ? teksBaku(cost.vat_amount) : "");
  const [pay, setPay] = useState(cost.pay_account_code || "");
  const [rek, setRek] = useState(cost.pay_kas?.account_id || "");   // PP-15 — rekening yang membayar
  const [ctx, setCtx] = useState({});
  const accounts = ctx.pay_accounts || [];
  const [entities, setEntities] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const lock = useRef(false);
  const intent = useIntentKey("krt-biaya");
  const firstReturn = (manifest.rolls || [])[0]?.return_id || "";

  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setEntities(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => setEntities([]));
    if (!firstReturn) return;
    axios.get(`${API}/sales-returns/${firstReturn}/logistics`).then((r) => setCtx(r.data || {})).catch(() => setCtx({}));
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
      const body = { amount: nominal, vat_amount: Number(vat) || 0, pay_account_code: pay, pay_account_id: rek };
      const res = await intent.send(body, (k) => moneyPut(`${API}/sales-returns-manifests/${manifest.id}/cost`, body, k));
      onSaved?.(res.data);
    } catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(false); }
  }

  const f = "block text-fs-12 font-semibold text-kn-text-2";
  return (
    <div className="border-t border-kn-divider pt-3" data-testid="krt-cost-box">
      <p className="mb-2 text-fs-13 font-semibold">Biaya kiriman{cost.amount ? `, tercatat ${formatCurrency(cost.amount)}` : ""}</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className={f}>Biaya (Rp)<MoneyInput testId="krt-cost-amount" showPreview={false} className="field mt-1 text-right tabular-nums" value={amount} onChange={(v) => setAmount(v)} /></label>
        <label className={f}>PPN (Rp)<MoneyInput testId="krt-cost-vat" showPreview={false} className="field mt-1 text-right tabular-nums" value={vat} onChange={(v) => setVat(v)} /></label>
        <label className={f}>Akun pembayaran
          <KNSelect searchable data-testid="krt-cost-pay" className="field mt-1 text-fs-12" value={pay} onValueChange={(v) => { setPay(v || ""); setRek(""); }}
            options={[{ value: "", label: "Bawaan (Pemetaan Akun)" }, ...accounts.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} /></label>
        <RekeningOngkir ctx={ctx} kode={pay} entityId={manifest.entity_id} value={rek} onChange={setRek} testId="krt-cost-rekening" />
      </div>
      {!accounts.length && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="krt-cost-pay-hint">Belum ada daftar akun bayar. Biaya memakai akun bawaan di Pemetaan Akun.</p>}
      <div className="mt-3 space-y-2">
        <ErrorNotice message={err} testId="krt-cost-error" />
        <Button sibuk={busy} testId="krt-cost-save" onClick={simpan}>{cost.amount ? "Ubah biaya" : "Catat biaya"}</Button>
      </div>
    </div>
  );
}
