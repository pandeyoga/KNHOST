/** CampaignCostsModal — COMM-04: realisasi biaya kampanye (jurnal Beban Pemasaran) + anggaran vs realisasi. */
import { useEffect, useState } from "react";
import { Wallet, Ban } from "lucide-react";
import FormModal from "../../components/FormModal";
import { Field } from "../rnd/RndField";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import KNSelect from "../../components/KNSelect";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import KNDatePicker from "../../components/KNDatePicker";
import { mktApi, fmtN } from "./marketingShared";
import useIntentKey from "../../hooks/useIntentKey";
import CampaignBillsSection, { BillForm, RejectModal } from "./CampaignBillsSection";
import { formatDate, todayWib } from "../../utils/formatters";
import MoneyInput from "../../components/MoneyInput";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../components/CashAccountField";   // PK-20

const errText = (e, fb) => { const d = e.response?.data?.detail; return (typeof d === "string" ? d : d?.message) || fb; };
const today = () => todayWib();

export default function CampaignCostsModal({ campaign, canPost, canVoid = canPost, canCreateBill, canApproveBill, currentUserId, onClose, onChanged }) {
  const [data, setData] = useState(null);
  const [f, setF] = useState({ date: today(), description: "", amount: "", cash_type: "kas_besar", vendor_name: "",
    account_id: "" });
  const [accState, setAccState] = useState("memuat");   // PK-20 — rekening sumber biaya wajib
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [voiding, setVoiding] = useState(null);
  const [addingBill, setAddingBill] = useState(false);
  const [rejecting, setRejecting] = useState(null);
  const refresh = () => { load(); onChanged(); };
  const intent = useIntentKey("mcc");
  const load = () => mktApi.costs(campaign.id).then(setData).catch((e) => setErr(errText(e, "Gagal memuat biaya.")));
  useEffect(() => { load(); }, [campaign.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const submit = async () => {
    setBusy(true); setErr("");
    try { const body = { ...f, amount: Number(f.amount || 0) }; if (!body.account_id) delete body.account_id; await intent.send(body, (k) => mktApi.recordCost(campaign.id, body, k)); setF((s) => ({ ...s, description: "", amount: "", vendor_name: "" })); await load(); onChanged(); }
    catch (e) { setErr(errText(e, "Gagal mencatat biaya.")); } finally { setBusy(false); }
  };
  return (
    <>
    <FormModal open title={`Biaya ${campaign.name}`} size="lg" subtitle="Biaya masuk pembukuan saat uang keluar dari kas atau bank. Anggaran hanya rencana." icon={Wallet}
      onClose={onClose} onSubmit={canPost ? submit : undefined} busy={busy} error={err} submitLabel="Catat biaya" testId="mkt-costs-modal" submitTestId="mkt-cost-submit" cancelTestId="mkt-costs-close"
      submitDisabled={canPost && cashAccountBlocked(accState, f.account_id)}>
      <div className="grid gap-3">
        <BudgetSummary data={data} />
        {canPost && <CostForm f={f} set={set} entityId={campaign.entity_id} accState={accState} onAccState={setAccState} />}
        <CostList rows={data?.costs || []} memuat={!data} canVoid={canVoid} onVoid={setVoiding} />
        <CampaignBillsSection campaign={campaign} bills={data?.bills || []} canCreate={canCreateBill} canApprove={canApproveBill} currentUserId={currentUserId} onChanged={refresh} onAdd={() => setAddingBill(true)} onReject={setRejecting} />
      </div>
    </FormModal>
    {addingBill && <BillForm campaign={campaign} onClose={() => setAddingBill(false)} onDone={() => { setAddingBill(false); refresh(); }} />}
    {rejecting && <RejectModal campaign={campaign} bill={rejecting} onClose={() => setRejecting(null)} onDone={() => { setRejecting(null); refresh(); }} />}
    {voiding && <VoidCostModal campaignId={campaign.id} cost={voiding} onClose={() => setVoiding(null)} onDone={() => { setVoiding(null); load(); onChanged(); }} />}
    </>
  );
}

function BudgetSummary({ data }) {
  if (!data) return <EmptyState kind="loading" what="biaya kampanye" compact />;
  return (
    <div className="grid gap-1">
      <MetricRow testId="mkt-cost-summary" items={[
        { label: "Anggaran", value: `Rp ${fmtN(data.budget)}`, testId: "mkt-cost-budget" },
        { label: "Realisasi", value: `Rp ${fmtN(data.realized)}`, testId: "mkt-cost-realized" },
        { label: "Sisa anggaran", value: `Rp ${fmtN(data.remaining)}`, testId: "mkt-cost-remaining", tone: data.over_budget ? "var(--kn-danger-text)" : undefined },
      ]} />
      <p className="m-0 text-fs-12 text-kn-text-2" data-testid="mkt-cost-breakdown">Dari kas Rp {fmtN(data.realized_direct)}, dari tagihan yang disetujui Rp {fmtN(data.realized_bills)}{data.pending_bills ? `, menunggu persetujuan Rp ${fmtN(data.pending_bills)} (belum dihitung)` : ""}.</p>
    </div>
  );
}

function CostForm({ f, set, entityId, accState, onAccState }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="mkt-cost-form">
      <Field label="Tanggal keluar *"><KNDatePicker value={f.date} onChange={(v) => set("date", v)} clearable={false} data-testid="mkt-cost-date" /></Field>
      {/* UAT 24 Okt (audit UI tahap 2) — G5-67: input uang standar (dulu number bawaan dengan panah putar). */}
      <Field label="Nominal (Rp) *"><MoneyInput className="field w-full" value={f.amount} onChange={(v) => set("amount", v)} testId="mkt-cost-amount" placeholder="mis. 1.500.000" /></Field>
      <Field label="Uraian *"><input className="field w-full" value={f.description} onChange={(e) => set("description", e.target.value)} placeholder="mis. Iklan Instagram minggu 1" data-testid="mkt-cost-description" /></Field>
      <Field label="Vendor / penerima"><input className="field w-full" value={f.vendor_name} onChange={(e) => set("vendor_name", e.target.value)} data-testid="mkt-cost-vendor" /></Field>
      <Field label="Dibayar dari"><KNSelect className="field w-full" value={f.cash_type} onValueChange={(v) => set("cash_type", v)} data-testid="mkt-cost-cash-type" options={[{ value: "kas_besar", label: "Kas Besar / Bank" }, { value: "kas_kecil", label: "Kas Kecil" }]} /></Field>
      <CashAccountField entityId={entityId} cashType={f.cash_type} value={f.account_id} onChange={(v) => set("account_id", v)}
        onState={onAccState} testId="mkt-cost-account" />
      {cashAccountBlocked(accState, f.account_id) && accState !== "kosong" && (
        <p className="text-fs-12 text-kn-text-2 sm:col-span-2" data-testid="mkt-cost-account-reason">
          {cashAccountBlockReason(accState)}
        </p>
      )}
    </div>
  );
}

function CostList({ rows, memuat, canVoid, onVoid }) {
  return (
    <section>
      <h4 className="m-0 mb-2 text-fs-14 font-bold">Biaya yang sudah dicatat</h4>
      <ResponsiveTable testId="mkt-costs-list" rows={rows} loading={memuat} rowTestId={(c) => `mkt-cost-row-${c.id}`} what="biaya" empty="Belum ada biaya yang dicatat."
        rowClassName={(c) => (c.status === "void" ? "text-kn-text-2" : "")} cardFields={2}
        actions={(c) => (canVoid && c.status === "posted" ? <Button kecil onClick={() => onVoid(c)} testId={`mkt-cost-void-${c.id}`}>Batalkan</Button> : null)}
        columns={[
          { key: "description", header: "Uraian", mobile: "title", lebar: 230, wrap: true, render: (c) => <><b>{c.description}</b>{c.status === "void" && <span className="block text-fs-12">Dibatalkan: {c.void_reason} (pembalik {c.void_journal_entry_number || "belum ada"})</span>}</> },
          { key: "number", header: "Nomor", mobile: "subtitle" },
          { key: "date", header: "Tanggal", priority: 1, render: (c) => formatDate(c.date) },
          { key: "vendor_name", header: "Penerima", priority: 3 },
          { key: "cash_type", header: "Dibayar dari", priority: 2, render: (c) => (c.cash_type === "kas_kecil" ? "Kas kecil" : "Kas besar/bank") },
          { key: "journal_entry_number", header: "Jurnal", priority: 4 },
          { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (c) => <span className={c.status === "void" ? "line-through" : "font-bold"} data-testid={`mkt-cost-amount-${c.id}`}>Rp {fmtN(c.amount)}</span> },
        ]} />
    </section>
  );
}

function VoidCostModal({ campaignId, cost, onClose, onDone }) {
  const [reason, setReason] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  // PK-12 — batal biaya (jurnal pembalik + kas): satu niat = satu Idempotency-Key.
  const intent = useIntentKey("mccvoid");
  const submit = async () => {
    setBusy(true); setErr("");
    const body = { reason };
    try { await intent.send({ id: cost.id, aksi: "void", ...body }, (k) => mktApi.voidCost(campaignId, cost.id, body, k)); onDone(); }
    catch (e) { setErr(errText(e, "Gagal membatalkan biaya.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open title={`Batalkan ${cost.number}`} subtitle="Jurnal pembalik dibuat di periode berjalan; kas keluar ikut dibatalkan." icon={Ban}
      onClose={onClose} onSubmit={submit} busy={busy} error={err} submitLabel="Batalkan biaya" testId="mkt-cost-void-modal" submitTestId="mkt-cost-void-submit" cancelTestId="mkt-cost-void-cancel">
      <Field label="Alasan pembatalan *"><input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="mkt-cost-void-reason" /></Field>
    </FormModal>
  );
}
