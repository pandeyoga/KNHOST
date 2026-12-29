import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { BellRing, Loader2, PhoneCall, RefreshCw } from "lucide-react";
import { formatCurrency, isMasked, sumMoney } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { useAppNav } from "../../context/AppNavContext";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import { Angka, useHalaman } from "../finance/tabelUang";
import { apiErrorText } from "../../utils/apiError";
import { can } from "../../config/roles";
import { fmtDate } from "./crmUtils";
import ReceivePaymentModal from "../finance/payments/ReceivePaymentModal";   // MN-T3 — satu form terima pembayaran
import PintuUangMasukHp from "../finance/PintuUangMasukHp";
import { CustomerCardLink } from "../finance/cards/partyCards";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — nomor pesanan membuka rincian barang
import ARReceiptsHistory from "./ARReceiptsHistory";
import FocusNotice from "../../components/FocusNotice";
import useFocusDoc from "../../hooks/useFocusDoc";
import { markReminded, TEKS_CO_SALES } from "./collectionMark";   // satu jalur tandai-diingatkan (juga Meja Keuangan & HP)
import { PromiseFields, promiseError } from "./promiseUi";   // CR-T5 — janji bayar wajib bertanggal & bernominal

/** Pesanan tunai yang masih dalam jedanya (`ar.jeda_ingat_tunai_hari`) belum waktunya diingatkan. */
const perluDiingatkan = (r) => (r.overdue || r.due_soon) && !r.reminded && !r.dalam_jeda;

/** Collection worklist + reminder (KN_17 §7 / owner 4b). */
export default function CollectionWorklist({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  // FASE E-8 (E8.2) — mencatat UANG MASUK adalah wewenang peran `finance`. Dulu
  // tombolnya muncul untuk siapa pun yang bisa membuka worklist (termasuk sales),
  // lalu server menolak 403 di dalam modal — penolakan yang tak pernah dilihat
  // pengguna sebagai "bukan tugas saya", melainkan sebagai "sistemnya rusak".
  const canTakeMoney = can(currentUser?.permissions || {}, "ar_receipt", "create");
  // Pelatihan 18 Nov (V9) — "Tandai sudah diingatkan" & "Catat tindak lanjut" (termasuk janji bayar) disimpan server
  // dengan izin `order.update` (routers/crm.py). Dulu kedua ikon tampil untuk Finance lalu ditolak 403 saat disimpan.
  const canFollowUp = can(currentUser?.permissions || {}, "order", "update");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mode, setMode] = useState("semua");   // semua (lewat tempo + jatuh tempo ≤ 60 hari) | lewat | ingatkan
  const [q, setQ] = useState("");
  const [sales, setSales] = useState("");
  const nav = useAppNav();
  const [fu, setFu] = useState(null);
  const [marking, setMarking] = useState("");
  const [payRow, setPayRow] = useState(null);
  const [receiptRefresh, setReceiptRefresh] = useState(0);
  // PK-44 (IA-04) — tautan kwitansi (Jejak / Dokumen Terkait): riwayat kwitansi mencari nomornya + menyorot barisnya.
  const [receiptFocus, setReceiptFocus] = useState(null);
  const fokus = useFocusDoc(focusDoc, "ar_receipt", async (id, fd) => {
    const r = await axios.get(`${API}/ar-receipts/${id}`);
    setReceiptFocus({ id, number: r.data?.number || fd.number || "", nonce: fd.nonce || Date.now() });
  }, onClearFocus);

  useEffect(() => { load(); }, [selectedEntity]); // eslint-disable-line

  async function load() {
    setLoading(true);
    try {
      const params = { days_ahead: 60 };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const r = await axios.get(`${API}/collection-reminders`, { params });
      setRows(Array.isArray(r.data) ? r.data : []);
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat reminder penagihan.");
    } finally { setLoading(false); }
  }

  async function mark(row) {
    setMarking(row.order_id);
    try {
      await markReminded(row);
      setNotice(`${row.customer_name} ditandai sudah diingatkan.`);
      load();
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal menandai reminder.");
    } finally { setMarking(""); }
  }

  const salesOpts = useMemo(() => [...new Set(rows.map((r) => r.sales_name).filter(Boolean))].sort()
    .map((n) => ({ key: n, label: n })), [rows]);
  const view = useMemo(() => {
    const kata = q.trim().toLowerCase();
    return rows.filter((r) => (mode !== "lewat" || r.overdue) && (mode !== "ingatkan" || perluDiingatkan(r))
      && (!sales || r.sales_name === sales) && (!kata || `${r.customer_name} ${r.order_number}`.toLowerCase().includes(kata)));
  }, [rows, mode, q, sales]);
  const h = useHalaman(view);
  const filtered = mode !== "semua" || !!q.trim() || !!sales;
  const totals = useMemo(() => ({
    // Putaran susulan tinjauan G3 (M36 d) — sisa per pesanan tersamar ("••••") → total "Rp ••••", bukan "Rp 0" dari NaN.
    outstanding: sumMoney(rows.map((r) => r.outstanding)),
    overdue: sumMoney(rows.filter((r) => r.overdue).map((r) => r.overdue_amount)),
    needReminder: rows.filter(perluDiingatkan).length,
  }), [rows]);

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="collection-worklist">
      {notice && <div className="notice-bar success" data-testid="collection-notice"><span>{notice}</span><button onClick={() => setNotice("")}>×</button></div>}
      {rows.length > 0 && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="collection-error" />}
      <FocusNotice {...fokus} testId="collection-focus-notice" />

      <PintuUangMasukHp perms={currentUser?.permissions || {}} selectedEntity={selectedEntity} />

      <MetricRow testId="collection-kpi" items={[
        { label: "Perlu ditagih", value: formatCurrency(totals.outstanding), hint: `${rows.length} tagihan, sampai jatuh tempo 60 hari ke depan`,
          testId: "collection-total", onClick: () => setMode("semua"), active: mode === "semua" },
        { label: "Lewat jatuh tempo", value: formatCurrency(totals.overdue), hint: `${rows.filter((r) => r.overdue).length} tagihan`,
          tone: "var(--kn-danger-text)", testId: "collection-overdue", onClick: () => setMode("lewat"), active: mode === "lewat" },
        { label: "Belum diingatkan", value: String(totals.needReminder), hint: "lewat atau dekat jatuh tempo",
          testId: "collection-need-reminder", onClick: () => setMode("ingatkan"), active: mode === "ingatkan" },
      ]} />

      <ListToolbar testId="collection-toolbar" count={`${view.length} tagihan`} actions={
        <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="collection-refresh" onClick={load} />}>
        <SearchInput testId="collection-search" placeholder="Cari pelanggan atau nomor pesanan" value={q} onChange={setQ} />
        <FilterSelect testId="collection-mode" ariaLabel="Saring tagihan" value={mode} onChange={setMode} options={[
          { key: "semua", label: "Semua tagihan" }, { key: "lewat", label: "Lewat jatuh tempo" }, { key: "ingatkan", label: "Belum diingatkan" }]} />
        {salesOpts.length > 1 && <FilterSelect testId="collection-sales" ariaLabel="Sales" value={sales} onChange={setSales}
          options={[{ key: "", label: "Semua sales" }, ...salesOpts]} />}
      </ListToolbar>

      <ResponsiveTable testId="collection-table" rows={h.pageRows} rowKey="order_id" rowTestId={(r) => `collection-row-${r.order_id}`}
        loading={loading && rows.length === 0} error={!rows.length ? error : null} onRetry={load} what="tagihan"
        filtered={filtered} onReset={() => { setMode("semua"); setQ(""); setSales(""); }} cardFields={2} stickyActions
        empty={filtered ? "Tidak ada tagihan yang cocok dengan saringan ini." : "Tidak ada tagihan yang perlu ditagih."}
        onRowClick={nav.previewsEnabled && canPreview(currentUser?.permissions, "sales_order")
          ? (r) => nav.openDocPreview({ docType: "sales_order", docId: r.order_id, number: r.order_number, entityId: r.entity_id }) : undefined}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 215, render: (r) => (
            <CustomerCardLink id={r.customer_id} name={r.customer_name} perms={currentUser?.permissions}
              testId={`collection-card-${r.order_id}`} />) },
          { key: "order_number", header: "Pesanan", mobile: "subtitle", render: (r) => (<>
            <DocLink docType="sales_order" docId={r.order_id} number={r.order_number} entityId={r.entity_id}
              perms={currentUser?.permissions} testId={`collection-order-${r.order_id}`} />
            {r.tunai && <span className="ml-1 text-fs-12 text-kn-text-2" data-testid={`collection-tunai-${r.order_id}`}>(tunai)</span>}</>) },
          { key: "sales_name", header: "Sales", priority: 2, lebar: 125 },
          { key: "due_date", header: "Jatuh tempo", priority: 1, render: (r) => fmtDate(r.due_date) },
          { key: "telat", header: "Umur", mobile: "badge", render: (r) => (r.overdue
            ? <StatusBadge status="overdue" label={`Telat ${r.days_late} hari`} />
            : <StatusBadge status="scheduled" tone="neutral" label={r.days_late ? `${Math.abs(r.days_late)} hari lagi` : "Hari ini"} />) },
          { key: "outstanding", header: "Belum lunas (Rp)", mobileLabel: "Belum lunas", align: "right", mobile: "amount",
            render: (r) => <Angka v={r.outstanding} tebal /> },
          { key: "ingat", header: "Pengingat", priority: 3, render: (r) => (r.peran_tagih === "co_sales"
            ? <span className="text-kn-text-2" title={TEKS_CO_SALES} data-testid={`collection-cosales-${r.order_id}`}>{TEKS_CO_SALES}</span>
            : r.reminded ? <span data-testid={`collection-reminded-${r.order_id}`}>Sudah</span>
              : r.dalam_jeda ? <span className="text-kn-text-2" title="Pesanan tunai yang baru dikirim: uangnya mungkin sudah diterima di kasir, tinggal dicatat"
                data-testid={`collection-jeda-${r.order_id}`}>Belum waktunya</span> : "Belum") },
        ]}
        actions={canTakeMoney || canFollowUp ? (r) => (
          <div className="flex flex-wrap justify-end gap-2 sm:flex-nowrap">
            {canFollowUp && r.peran_tagih !== "co_sales" && !r.reminded && (
              <IconButton kecil icon={marking === r.order_id ? Loader2 : BellRing} label="Tandai sudah diingatkan"
                disabled={marking === r.order_id} testId={`collection-mark-${r.order_id}`} onClick={() => mark(r)} />
            )}
            {canFollowUp && r.peran_tagih !== "co_sales" && (
              <IconButton kecil icon={PhoneCall} label="Catat tindak lanjut" testId={`collection-followup-${r.order_id}`} onClick={() => setFu(r)} />
            )}
            {canTakeMoney && (
              <Button kecil testId={`collection-pay-${r.order_id}`} title="Terima pembayaran"
                aria-label={`Terima pembayaran ${r.customer_name || ""}`.trim()} onClick={() => setPayRow(r)}>Terima</Button>
            )}
          </div>
        ) : undefined}
        footer={view.length > 0 ? <PaginationBar {...h.bar} testId="collection-pager" label="tagihan" exportConfig={{ columns: [
          { key: "customer_name", header: "Pelanggan" }, { key: "order_number", header: "Pesanan" }, { header: "Termin", get: (r) => (r.tunai ? "Tunai" : "Tempo") },
          { key: "sales_name", header: "Sales" },
          { key: "due_date", header: "Jatuh tempo", type: "date" }, { header: "Telat (hari)", get: (r) => (r.overdue ? r.days_late : 0), type: "num" },
          { key: "outstanding", header: "Belum lunas", type: "num" }, { header: "Sudah diingatkan", get: (r) => (r.reminded ? "Ya" : "Belum") }],
        ...h.unduh, filename: "penagihan" }} /> : null} />

      <ARReceiptsHistory refreshKey={receiptRefresh} selectedEntity={selectedEntity} currentUser={currentUser} focus={receiptFocus}
        onChanged={(m) => { setNotice(m); setReceiptRefresh((k) => k + 1); load(); }} />

      {payRow && <ReceivePaymentModal customerId={payRow.customer_id} customerName={payRow.customer_name}
        preselectOrderId={payRow.order_id} onClose={() => setPayRow(null)}
        onDone={(m) => { setPayRow(null); setNotice(m); setReceiptRefresh((k) => k + 1); load(); }} />}

      {fu && <WorklistFollowup row={fu} onClose={() => setFu(null)}
        onDone={(m) => { setFu(null); setNotice(m); load(); }} />}
    </div>
  );
}

// PK-42 (UX-09) — pop-up baku `FormModal` (dulu `modal-overlay` buatan sendiri): galat (catatan kosong, server menolak)
// tampil DI DALAM pop-up yang sedang dibuka, bukan di halaman di belakangnya; Esc/klik latar seragam.
const FOLLOWUP_OUTCOMES = [{ value: "contacted", label: "Dihubungi" }, { value: "promised", label: "Dijanjikan bayar" },
  { value: "paid", label: "Sudah bayar" }, { value: "no_response", label: "Tak respon" }, { value: "escalated", label: "Eskalasi" }];

export function WorklistFollowup({ row, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState("contacted");
  const [promiseDate, setPromiseDate] = useState("");
  // Tinjauan G3 (susulan 2) — sisa tersamar ("••••") tidak diisikan ke nominal janji (dulu "Nominal … lebih dari nol")
  const [promiseAmount, setPromiseAmount] = useState(row.outstanding && !isMasked(row.outstanding) ? String(row.outstanding) : "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function save() {
    if (busy) return;
    if (!note.trim()) { setErr("Catatan wajib diisi."); return; }
    const janji = outcome === "promised" ? promiseError(promiseDate, promiseAmount) : "";
    if (janji) { setErr(janji); return; }
    setBusy(true);
    setErr("");
    try {
      await axios.post(`${API}/customers/${row.customer_id}/followups`, {
        customer_id: row.customer_id, order_id: row.order_id, note, outcome,
        ...(outcome === "promised" ? { promise_date: promiseDate, promise_amount: Number(promiseAmount) } : {}) });
      onDone?.(`Tindak lanjut untuk ${row.customer_name} dicatat.`);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal menyimpan tindak lanjut."));
    } finally { setBusy(false); }
  }
  return (
    <FormModal open onClose={onClose} title={`Tindak lanjut penagihan, ${row.customer_name}`} icon={PhoneCall} size="sm"
      subtitle={`Pesanan ${row.order_number} · ${formatCurrency(row.outstanding)}${row.overdue ? ` · telat ${row.days_late} hari` : ""}`}
      testId="worklist-followup-modal" submitTestId="worklist-followup-submit" cancelTestId="worklist-followup-cancel"
      onSubmit={save} submitLabel="Simpan" busy={busy} error={err}>
      <div className="space-y-3">
        <div>
          <label className="field-label" htmlFor="worklist-followup-note">Catatan <span className="req">*</span></label>
          <textarea id="worklist-followup-note" data-testid="worklist-followup-note" value={note}
            onChange={(e) => { setNote(e.target.value); if (err) setErr(""); }} className="field" rows="3"
            placeholder="Hasil kontak penagihan..." />
        </div>
        <div>
          <label className="field-label">Hasil</label>
          <KNSelect value={outcome} onValueChange={setOutcome} className="field" data-testid="worklist-followup-outcome"
            options={FOLLOWUP_OUTCOMES} />
        </div>
        {outcome === "promised" && (
          <PromiseFields date={promiseDate} amount={promiseAmount} onDate={setPromiseDate} onAmount={setPromiseAmount}
            testIdPrefix="worklist-followup-promise" />
        )}
      </div>
    </FormModal>
  );
}
