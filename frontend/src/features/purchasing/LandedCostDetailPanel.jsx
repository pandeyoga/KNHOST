/**
 * LandedCostDetailPanel — jendela rincian satu biaya masuk: biayanya, pembagiannya ke tiap roll, persetujuan, dan pembayaran.
 * PK-26 (IV-01, K-05) — kolom Perlakuan (golongan roll dari server `treatment`), ringkasan pembukuan dari `capitalization`
 * sesudah disetujui, dan kalimat peringatan sebelum disetujui bila ada roll yang sudah keluar.
 */
import { useState } from "react";
import { Factory, Truck, Warehouse } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { usePaymentMethods } from "../../config/paymentMethods";   // PM-T1 — daftar induk cara bayar
import { askConfirm, askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatDateTime, formatQty } from "../../utils/formatters";
import BatalkanUang from "../../components/BatalkanUang";   // PP-41
import Button from "../../components/Button";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../components/CashAccountField";   // PK-20
import { Timeline } from "../../components/DetailParts";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import { JournalStatusBar } from "../../components/JournalStatusBadge";   // PK-18 — status jurnal
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import RekeningTujuan from "../finance/payments/RekeningTujuan";
import { Bagian, DaftarNilai, Isian } from "./daftarBagian";
import { KATEGORI_BIAYA } from "./LandedCostCreateModal";

/** PK-26 — golongan roll saat dokumen disetujui (`allocations[].treatment`; pratinjau: `allocation_preview[].treatment`). */
export const PERLAKUAN = {
  persediaan: { label: "Persediaan", Icon: Warehouse },
  wip: { label: "Di makloon", Icon: Factory },
  keluar: { label: "Sudah keluar", Icon: Truck },
};
export const KALIMAT_KELUAR =
  "Roll yang sudah terkirim ke pelanggan tidak menambah nilai persediaan; bagiannya langsung menjadi beban.";

/** PK-26 — baris ringkas pembukuan dokumen yang sudah disetujui; baris bernilai 0 disembunyikan. */
export function capitalizationRows(cap) {
  if (!cap) return [];
  const beban = cap.expensed_to === "varians" ? "Dicatat sebagai biaya masuk pembelian" : "Dibebankan ke HPP";
  return [
    { key: "inventory", label: "Menambah nilai persediaan", value: Number(cap.inventory_amount || 0) },
    { key: "wip", label: "Menambah nilai barang di makloon", value: Number(cap.wip_amount || 0) },
    { key: "expensed", label: beban, value: Number(cap.expensed_amount || 0) },
  ].filter((r) => Math.abs(r.value) >= 0.005);
}

/** Setujui selalu lewat konfirmasi: nilai roll langsung berubah dan jurnalnya dibuat. */
export const tanyaSetujui = (v) => askConfirm({ title: `Setujui ${v.voucher_number}?`,
  message: `Biaya ${formatCurrency(v.total_cost)} dibagi ke ${v.target_roll_count || (v.allocation_preview || []).length || 0} roll dan nilai rollnya langsung bertambah.`,
  confirmLabel: "Setujui" });

const BASIS = { value: "Nilai barang", quantity: "Panjang roll" };
const KOLOM_BIAYA = [
  { key: "category", header: "Jenis biaya", mobile: "title", render: (c) => KATEGORI_BIAYA[c.category] || c.category },
  { key: "description", header: "Keterangan", mobile: "subtitle", lebar: 360 },
  { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (c) => formatCurrency(c.amount) },
];
const KOLOM_BAYAR = [
  { key: "paid_at", header: "Tanggal", mobile: "title", render: (p) => formatDate(p.paid_at) },
  { key: "cash_txn_number", header: "Kas", mobile: "subtitle", render: (p) => p.cash_txn_number || "–" },
  { key: "paid_by", header: "Dicatat", render: (p) => p.paid_by || "–" },
  { key: "keadaan", header: "Keadaan", mobile: "badge", render: (p) => (p.voided ? <StatusBadge status="cancelled" label="Dibatalkan" /> : <StatusBadge status="paid" label="Dibayar" />) },
  { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (p) => formatCurrency(p.amount) },
];
function Perlakuan({ jenis }) {
  const t = PERLAKUAN[jenis];
  if (!t) return "—";
  return <span className="inline-flex items-center gap-1" data-treatment={jenis}><t.Icon size={14} aria-hidden="true" className="shrink-0 text-kn-text-2" />{t.label}</span>;
}
const KOLOM_ROLL = [
  { key: "roll_no", header: "Roll", mobile: "title" },
  { key: "produk", header: "Barang", mobile: "subtitle", lebar: 220, render: (a) => a.product_name || a.sku },
  { key: "perlakuan", header: "Perlakuan", priority: 1, render: (a, i) => <span data-testid={`lc-detail-alloc-${i}-treatment`}><Perlakuan jenis={a.treatment} /></span> },
  { key: "length", header: "Panjang", align: "right", priority: 2, render: (a) => `${formatQty(a.length)}${a.unit ? ` ${a.unit}` : ""}` },
  { key: "alloc_amount", header: "Biaya", align: "right", mobile: "amount", render: (a) => formatCurrency(a.alloc_amount) },
  { key: "per_unit", header: "Tambahan per satuan", align: "right", priority: 3, render: (a) => `+${formatCurrency(a.per_unit)}` },
  { key: "new_unit_cost", header: "Harga pokok baru", align: "right", priority: 4, render: (a) => <b>{formatCurrency(a.new_unit_cost)}</b> },
];

export default function LandedCostDetailPanel({ voucher, canApprove, decideHint = "", onClose, onAction }) {
  const [bayar, setBayar] = useState(!!voucher?.bukaBayar);
  const [nominal, setNominal] = useState("");
  const [cashType, setCashType] = useState("kas_besar");
  const [method, setMethod] = useState("transfer");
  const payMethods = usePaymentMethods("keluar", voucher?.entity_id);
  // PK-20 — rekening sumber pembayaran (rekening aktif PT dokumennya) wajib; tunggal → terisi otomatis.
  const [accountId, setAccountId] = useState("");
  const [accState, setAccState] = useState("memuat");
  const [busy, setBusy] = useState(false);
  const [galat, setGalat] = useState("");

  if (!voucher) return null;
  const { status } = voucher;
  const fin = voucher.financials || { total_cost: voucher.total_cost, outstanding: 0, amount_paid: voucher.amount_paid };
  const roll = voucher.allocations?.length ? voucher.allocations : (voucher.allocation_preview || []);
  const diterapkan = status === "applied" || status === "paid";
  const pembukuan = diterapkan ? capitalizationRows(voucher.capitalization) : [];
  const adaKeluar = !diterapkan && status !== "cancelled" && roll.some((a) => a.treatment === "keluar");
  const terkunci = cashAccountBlocked(accState, accountId);

  async function kirim(aksi, body = {}) {
    setBusy(true); setGalat("");
    try {
      const r = await axios.post(`${API}/landed-costs/${voucher.id}/${aksi}`, body);
      onAction?.(aksi, r.data);
      if (r.data?.payment_gl_status === "failed") {   // PK-20 — pembayaran tercatat, jurnal kasnya menunggu diulang
        setGalat(`Pembayaran tercatat, tetapi jurnal kasnya gagal: ${r.data.payment_gl_error || "galat"}. Ulangi dari Keuangan › Posting Gagal.`);
      }
      return true;
    } catch (e) { setGalat(apiErrorText(e, "Dokumen tidak bisa diproses.")); return false; }
    finally { setBusy(false); }
  }
  async function setujui() { if (await tanyaSetujui(voucher)) kirim("approve"); }
  async function tolak() {
    const notes = await askReason({ title: `Tolak ${voucher.voucher_number}?`, message: "Nilai roll tidak berubah.", reasonLabel: "Alasan ditolak", confirmLabel: "Tolak", danger: true });
    if (notes !== null) kirim("reject", { notes });
  }
  async function batalkan() {
    if (await askConfirm({ title: `Batalkan ${voucher.voucher_number}?`, message: "Draf ini tidak bisa dipakai lagi.", confirmLabel: "Batalkan dokumen", danger: true })) kirim("cancel", { notes: "" });
  }
  /** PP-41 — sesudah uangnya atau biaya masuknya dibatalkan: rincian dibaca ulang (sisa hutang dan harga pokok rollnya). */
  async function dibatalkan(kabar) {
    try { onAction?.(kabar, (await axios.get(`${API}/landed-costs/${voucher.id}`)).data); }
    catch (e) { setGalat(apiErrorText(e, "Sudah dibatalkan, tetapi rinciannya belum bisa dimuat ulang.")); }
  }
  async function catatBayar() {
    const amount = Number(nominal || 0);
    if (amount <= 0) { setGalat("Isi nominal pembayaran lebih dari 0."); return; }
    if (await kirim("pay", { amount, cash_type: cashType, method, ...(accountId ? { account_id: accountId } : {}) })) { setBayar(false); setNominal(""); }
  }

  const kaki = {
    draft: <><Button testId="lc-action-cancel" disabled={busy} onClick={batalkan}>Batalkan</Button>
      <Button jenis="utama" testId="lc-action-submit" sibuk={busy} onClick={() => kirim("submit")}>Kirim untuk disetujui</Button></>,
    pending_approval: canApprove && <><Button testId="lc-action-reject" disabled={busy} onClick={tolak}>Tolak</Button>
      <Button jenis="utama" testId="lc-action-approve" sibuk={busy} onClick={setujui}>Setujui</Button></>,
    applied: bayar
      ? <><Button testId="lc-pay-cancel" onClick={() => setBayar(false)}>Tutup isian bayar</Button>
        <Button jenis="utama" testId="lc-pay-confirm" sibuk={busy} disabled={terkunci} onClick={catatBayar}>Catat pembayaran</Button></>
      : <Button jenis="utama" testId="lc-action-pay" onClick={() => setBayar(true)}>Bayar</Button>,
  }[status];

  return (
    <DetailPopup open onClose={onClose} testId="landed-cost-detail-panel" maxWidth="max-w-4xl" title={<span data-testid="lc-detail-number">{voucher.voucher_number}</span>}
      subtitle={voucher.provider_name} badges={<StatusBadge domain="landed_cost" status={status} testId="lc-detail-status" />}
      footer={diterapkan && !bayar ? <><BatalkanUang jenis="biaya_masuk" docId={voucher.id} label="Batalkan biaya masuk" kecil={false} onDone={() => dibatalkan("batal")} />{kaki}</> : kaki || null}>
      <div className="space-y-4">
        <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="lc-detail-error" />
        <JournalStatusBar doc={voucher} testId="lc-journal-status" />
        {adaKeluar && <p className="notice-bar" data-testid="lc-keluar-note"><span>{KALIMAT_KELUAR}</span></p>}
        {status === "pending_approval" && !canApprove && <p className="notice-bar" data-testid="lc-decide-hint"><span>{decideHint || "Menunggu persetujuan."}</span></p>}
        {bayar && status === "applied" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" data-testid="lc-pay-panel">
            <Isian label="Nominal bayar"><MoneyInput testId="lc-pay-amount" className="field" value={nominal} onChange={setNominal} /></Isian>
            <Isian label="Sumber uang"><KNSelect data-testid="lc-pay-cashtype" value={cashType} onValueChange={setCashType} className="field"
              options={[{ value: "kas_besar", label: "Bank (transfer)" }, { value: "kas_kecil", label: "Kas Kecil (tunai)" }]} /></Isian>
            <Isian label="Cara bayar"><KNSelect data-testid="lc-pay-method" value={method} onValueChange={setMethod} className="field" options={payMethods.options} /></Isian>
            {voucher.supplier_id && <div className="sm:col-span-2"><RekeningTujuan supplierId={voucher.supplier_id} testId="lc-pay-tujuan" /></div>}
            <CashAccountField entityId={voucher.entity_id} cashType={cashType} value={accountId} onChange={setAccountId} onState={setAccState} testId="lc-pay-account" className="sm:col-span-2" />
            {terkunci && accState !== "kosong" && <p className="self-end text-fs-14 text-kn-text-2" data-testid="lc-pay-account-reason">{cashAccountBlockReason(accState)}</p>}
          </div>
        )}
        <DaftarNilai testId="lc-ringkas" isi={[
          ["Total biaya", formatCurrency(fin.total_cost), "lc-fin-total"], Number(fin.ppn_amount) > 0 && ["PPN di faktur", formatCurrency(fin.ppn_amount), "lc-fin-ppn"], ["Sudah dibayar", formatCurrency(fin.amount_paid), "lc-fin-paid"],
          ["Belum dibayar", formatCurrency(fin.outstanding), "lc-fin-outstanding"],
          ["Dibagi ke", `${voucher.target_roll_count || roll.length || 0} roll`, "lc-fin-rolls"],
          ["Dibagi menurut", BASIS[voucher.effective_basis || voucher.basis]], ["PO", (voucher.po_numbers || []).join(", ")],
          ["No. faktur penyedia", voucher.supplier_invoice_no], voucher.due_date && ["Jatuh tempo", formatDate(voucher.due_date)],
          voucher.notes && ["Catatan", voucher.notes], voucher.batal && ["Alasan dibatalkan", voucher.cancel_reason],
        ]} />
        {(voucher.payments || []).length > 0 && (
          <Bagian judul="Pembayaran">
            <ResponsiveTable testId="lc-payments" rows={voucher.payments} rowKey={(p) => p.id} rowTestId={(p) => `lc-payment-${p.id}`} columns={KOLOM_BAYAR}
              actions={(p) => (p.voided ? null : <BatalkanUang jenis="bayar_biaya_masuk" docId={voucher.id} butir={p.id} label="Batalkan pembayaran" onDone={() => dibatalkan("batal_bayar")} />)} />
          </Bagian>
        )}
        <Bagian judul="Biaya">
          <ResponsiveTable testId="lc-costs" rows={voucher.cost_lines || []} rowKey={(_, i) => `c${i}`} columns={KOLOM_BIAYA} rowTestId={(_, i) => `lc-cost-line-${i}`} />
        </Bagian>
        <Bagian judul={diterapkan ? "Pembagian ke roll" : voucher.batal ? "Pembagian ke roll, sudah dibatalkan" : "Perkiraan pembagian ke roll"}>
          <ResponsiveTable testId="lc-allocations" rows={roll} rowKey={(a, i) => a.roll_id || `r${i}`} columns={KOLOM_ROLL} rowTestId={(_, i) => `lc-detail-alloc-${i}`}
            empty="Belum ada roll yang menerima biaya ini." />
          {pembukuan.length > 0 && (
            <dl className="mt-2 text-fs-14" data-testid="lc-capitalization">
              {pembukuan.map((r) => (
                <div key={r.key} className="flex justify-between gap-3 border-b border-kn-row py-2" data-testid={`lc-cap-${r.key}`}>
                  <dt className="text-kn-text-2">{r.label}</dt><dd className="font-semibold tabular-nums">{formatCurrency(r.value)}</dd>
                </div>
              ))}
            </dl>
          )}
        </Bagian>
        {(voucher.timeline || []).length > 0 && (
          <Bagian judul="Riwayat">
            <Timeline testId="lc-timeline" items={voucher.timeline.slice().reverse().map((t) => ({ title: `${t.label}${t.note ? `: ${t.note}` : ""}`, meta: [t.actor, formatDateTime(t.at || t.timestamp)].filter((x) => x && x !== "—").join(", ") }))} />
          </Bagian>
        )}
      </div>
    </DetailPopup>
  );
}
