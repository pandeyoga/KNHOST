/** CampaignBillsSection — tagihan vendor kampanye tanpa PO: dibuat Marketing/Admin, disetujui Finance/Manager. */
import { useEffect, useState } from "react";
import { X, Plus } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import MoneyInput from "../../components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import { Field } from "../rnd/RndField";
import { mktApi, fmtN } from "./marketingShared";
import useIntentKey from "../../hooks/useIntentKey";
import { niatBerkas } from "../purchasing/aksiTagihan";
import { todayWib } from "../../utils/formatters";
import { BudgetCheckNotice } from "../../components/BudgetCheckNotice";

const errText = (e, fb) => { const d = e.response?.data?.detail; return (typeof d === "string" ? d : d?.message) || fb; };
const today = () => todayWib();

export default function CampaignBillsSection({ campaign, bills, canCreate, canApprove, currentUserId, onChanged, onAdd, onReject }) {
  const [err, setErr] = useState("");
  // PK-12 — setujui (memposting hutang): satu niat = satu Idempotency-Key; tombol baris mati selama menunggu.
  const [approving, setApproving] = useState("");
  const [budgetCheck, setBudgetCheck] = useState(null);   // PK-39 — peringatan anggaran saat menyetujui
  const approveIntent = useIntentKey("mvbapv");
  const approve = async (b) => {
    if (approving) return;
    setErr(""); setBudgetCheck(null); setApproving(b.id);
    try {
      const out = await approveIntent.send({ id: b.id, aksi: "approve" }, (k) => mktApi.approveBill(campaign.id, b.id, k));
      setBudgetCheck(out?.budget_check || out?.data?.budget_check || null);
      onChanged();
    } catch (e) { setErr(errText(e, "Gagal menyetujui tagihan.")); } finally { setApproving(""); }
  };
  return (
    <section className="grid gap-2" data-testid="mkt-bills-section">
      <div className="flex items-center justify-between gap-2">
        <h4 className="m-0 text-fs-14 font-bold">Tagihan vendor tanpa PO</h4>
        {canCreate && <Button kecil icon={Plus} onClick={onAdd} testId="mkt-bill-add">Tagihan vendor</Button>}
      </div>
      <ErrorNotice message={err} testId="mkt-bill-error" />
      <BudgetCheckNotice check={budgetCheck} testId="mkt-bill-budget-check" />
      <ResponsiveTable testId="mkt-bills" rows={bills} rowTestId={(b) => `mkt-bill-row-${b.id}`} what="tagihan vendor" empty="Belum ada tagihan vendor." cardFields={2}
        actions={(b) => (canApprove && b.status === "pending_approval" && !(b.created_by_id && b.created_by_id === currentUserId) ? (<>
          <Button kecil onClick={() => approve(b)} sibuk={approving === b.id} disabled={!!approving} testId={`mkt-bill-approve-${b.id}`}>Setujui</Button>
          <Button kecil onClick={() => onReject(b)} disabled={approving === b.id} testId={`mkt-bill-reject-${b.id}`}>Tolak</Button>
        </>) : null)}
        columns={[
          { key: "supplier_name", header: "Vendor", mobile: "title", render: (b) => <b>{b.supplier_name}</b> },
          { key: "bill_number", header: "Nomor", mobile: "subtitle" },
          { key: "supplier_invoice_no", header: "Invoice vendor", priority: 2 },
          { key: "notes", header: "Uraian", wrap: true, mobileWrap: true, priority: 1, render: (b) => [b.notes, b.rejection_reason && `Ditolak: ${b.rejection_reason}`].filter(Boolean).join(". ") },
          { key: "grand_total", header: "Nilai", align: "right", mobile: "amount", render: (b) => <b data-testid={`mkt-bill-amount-${b.id}`}>Rp {fmtN(b.grand_total)}</b> },
          { key: "status", header: "Status", mobile: "badge", render: (b) => <StatusBadge domain="biaya_kampanye" status={b.status} label={b.status === "posted" ? "Belum dibayar" : undefined} testId={`mkt-bill-status-${b.id}`} title={b.status === "posted" ? "Dibayar dari menu Hutang Supplier" : undefined} /> },
        ]} />
    </section>
  );
}

export function BillForm({ campaign, onClose, onDone }) {
  const [vendors, setVendors] = useState([]);
  const [f, setF] = useState({ supplier_id: "", supplier_invoice_no: "", bill_date: today(), due_date: "", description: "", amount: "", ppn_amount: "" });
  const [bukti, setBukti] = useState([]);   // PP-12 — bukti tagihan (wajib bila PT-nya mengatur begitu)
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [tersimpan, setTersimpan] = useState(null);
  const intent = useIntentKey("mvb");
  const intentBukti = useIntentKey("vb-bukti");
  useEffect(() => { mktApi.vendorOptions().then(setVendors).catch(() => setVendors([])); }, []);
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const submit = async () => {
    setBusy(true); setErr("");
    const body = { ...f, amount: Number(f.amount || 0), ppn_amount: Number(f.ppn_amount || 0) };
    try {
      const b = tersimpan || await intent.send(body, (k) => mktApi.createBill(campaign.id, body, k));
      if (bukti.length) setTersimpan(b);   // buktinya gagal terunggah: tekan lagi mengunggah sisanya, tidak membuat tagihan kedua
      for (const file of bukti) {
        await intentBukti.send(niatBerkas(b.id, file), (k) => mktApi.uploadBukti(b.id, file, k));
        setBukti((l) => l.filter((x) => x !== file));
      }
      onDone();
    } catch (e) { setErr(errText(e, "Gagal membuat tagihan.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open title="Tagihan vendor kampanye" subtitle="Baru masuk pembukuan sebagai hutang sesudah disetujui." icon={Plus}
      onClose={tersimpan ? onDone : onClose} onSubmit={submit} busy={busy} error={err} submitLabel={tersimpan ? "Unggah buktinya lagi" : "Ajukan tagihan"} testId="mkt-bill-modal" submitTestId="mkt-bill-submit" cancelTestId="mkt-bill-cancel">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <Field label="Vendor *"><KNSelect className="field w-full" value={f.supplier_id} onValueChange={(v) => set("supplier_id", v)} placeholder="Pilih vendor" data-testid="mkt-bill-vendor" options={vendors.map((v) => ({ value: v.id, label: v.name }))} /></Field>
        <Field label="Nomor invoice vendor"><input className="field w-full" value={f.supplier_invoice_no} onChange={(e) => set("supplier_invoice_no", e.target.value)} data-testid="mkt-bill-invoice" /></Field>
        <Field label="Uraian *"><input className="field w-full" value={f.description} onChange={(e) => set("description", e.target.value)} placeholder="mis. Iklan Meta Oktober" data-testid="mkt-bill-description" /></Field>
        <Field label="Nominal sebelum PPN (Rp) *"><MoneyInput className="field w-full" value={f.amount} onChange={(v) => set("amount", v)} testId="mkt-bill-amount" /></Field>
        <Field label="PPN Masukan (Rp)"><MoneyInput className="field w-full" value={f.ppn_amount} onChange={(v) => set("ppn_amount", v)} testId="mkt-bill-ppn" /></Field>
        <Field label="Tanggal tagihan"><KNDatePicker value={f.bill_date} onChange={(v) => set("bill_date", v)} clearable={false} data-testid="mkt-bill-date" /></Field>
        <Field label="Bukti (faktur, nota, foto)"><input type="file" multiple accept="image/*,.pdf" className="field w-full" onChange={(e) => setBukti(Array.from(e.target.files || []))} data-testid="mkt-bill-bukti" /></Field>
        <Field label="Jatuh tempo (kosong = termin vendor)"><KNDatePicker value={f.due_date} onChange={(v) => set("due_date", v)} data-testid="mkt-bill-due" /></Field>
      </div>
    </FormModal>
  );
}

export function RejectModal({ campaign, bill, onClose, onDone }) {
  const [reason, setReason] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const intent = useIntentKey("mvbrej");
  const submit = async () => {
    setBusy(true); setErr("");
    const body = { reason };
    try { await intent.send({ id: bill.id, aksi: "reject", ...body }, (k) => mktApi.rejectBill(campaign.id, bill.id, body, k)); onDone(); }
    catch (e) { setErr(errText(e, "Gagal menolak tagihan.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open title={`Tolak ${bill.bill_number}`} icon={X} onClose={onClose} onSubmit={submit} busy={busy} error={err} submitLabel="Tolak tagihan" testId="mkt-bill-reject-modal" submitTestId="mkt-bill-reject-submit" cancelTestId="mkt-bill-reject-cancel">
      <Field label="Alasan penolakan * (paling sedikit 5 huruf)"><input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="mkt-bill-reject-reason" /></Field>
      {reason.trim().length > 0 && reason.trim().length < 5 && <p className="m-0 mt-1 text-fs-12 text-kn-warning-text" data-testid="mkt-bill-reject-hint">Alasan paling sedikit 5 huruf.</p>}
    </FormModal>
  );
}
