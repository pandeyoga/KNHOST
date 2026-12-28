/** P03 IMP-27 — penerimaan AKTUAL per roll: pilih/scan roll yang tiba, rusak, staging/bin, pengecualian. */
import { useCallback, useEffect, useState } from "react";
import { can } from "../../../config/roles";
import { ScanLine } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import { ReceiptRollTable, ReceiptResults } from "./ReceiptRollTable";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import ReceiptExceptions from "./ReceiptExceptions";
import { STATE_TXT } from "./transferConstants";


export default function TransferReceiptPanel({ transfer, user, onChanged }) {
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState({});
  const [scan, setScan] = useState("");
  const [binId, setBinId] = useState("");
  const [ruleReason, setRuleReason] = useState("");
  const [results, setResults] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // FE-11 — status MUAT dipisah dari error AKSI: gagal GET pertama tampil sebagai error + Coba lagi,
  // bukan "Memuat…" selamanya dan bukan pula "tidak ada roll".
  const [loadErr, setLoadErr] = useState("");
  const [loadingReceipt, setLoadingReceipt] = useState(true);
  const open = ["dispatched", "partially_received", "returning"].includes(transfer.status);   // FIX-3b — returning = terima kembali di asal
  const isSup = can(user?.permissions, "wms", "approve");   // PR-T7 — = placement_rules.is_supervisor (izin wms.approve sejak PR-T2)

  const niat = useIntentKey("trf-terima");
  const load = useCallback(async () => {
    setLoadingReceipt(true); setLoadErr("");
    try {
      const r = await axios.get(`${API}/transfers/${transfer.id}/receipt`);
      setData(r.data);
    } catch (e) { setLoadErr(apiErrorText(e, "Gagal memuat penerimaan.")); }
    finally { setLoadingReceipt(false); }
  }, [transfer.id]);
  useEffect(() => { load(); }, [load]);

  const submit = async (lines) => {
    if (!lines.length) { setErr("Pilih atau pindai paling sedikit satu roll yang tiba."); return; }
    const bad = lines.find((l) => l.outcome === "damaged" && (l.note || "").trim().length < 5);
    if (bad) { setErr("Roll rusak wajib diberi keterangan kerusakan (min. 5 huruf)."); return; }
    setBusy(true); setErr("");
    try {
      const isi = { lines, bin_id: binId, rule_exception_reason: ruleReason, note: "" };
      const r = await niat.send({ ...isi, transfer: transfer.id }, (k) => moneyPost(`${API}/transfers/${transfer.id}/receive`, isi, k));
      setResults(r.data.results || []);
      setData(r.data.summary);
      setPicked({}); setScan("");
      const ok = (r.data.results || []).filter((x) => ["received", "damaged", "hold"].includes(x.result)).length;
      notifySuccess("Penerimaan dicatat", `${ok} roll masuk gudang tujuan.`);
      onChanged?.(r.data.transfer_status);
    } catch (e) { setErr(apiErrorText(e, "Gagal mencatat penerimaan.")); } finally { setBusy(false); }
  };

  const fromPicked = () => Object.entries(picked).filter(([, v]) => v.on)
    .map(([roll_id, v]) => ({ roll_id, outcome: v.outcome || "received", note: v.note || "" }));

  if (!data && loadErr && !loadingReceipt) {
    return (
      <div data-testid="transfer-receipt-load-failed">
        <p className="mb-1">Penerimaan transfer <b>{transfer.code || transfer.number || "ini"}</b> belum bisa dimuat.</p>
        <ErrorNotice message={loadErr} onRetry={load} testId="transfer-receipt-load-error" />
      </div>
    );
  }
  if (!data) return <LoadingLine text="Memuat penerimaan…" testId="transfer-receipt-loading" />;
  const blocked = results.some((x) => x.result === "blocked_rules");
  const dipilih = fromPicked().length;
  return (
    <section data-testid="transfer-receipt-panel" className="grid gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="font-bold">Penerimaan per roll</h4>
        <span data-testid="transfer-receipt-counts" className="text-kn-text-2">
          {Object.entries(data.counts || {}).map(([k, v]) => `${v} ${(STATE_TXT[k] || k).toLowerCase()}`).join(", ")}
        </span>
      </div>
      {data.legacy_note && <p data-testid="transfer-receipt-legacy" className="text-kn-warning-text">{data.legacy_note}</p>}
      {data.sales_order_number && (
        <p data-testid="transfer-receipt-so">Untuk <b>{data.sales_order_number}</b>. Rollnya tetap disisihkan untuk pesanan itu; pengiriman ke pelanggan dibuat terpisah.</p>
      )}
      {open && <p data-testid="transfer-receipt-hint" className="text-kn-text-2">Transfer selesai sendiri setelah semua roll diterima atau dikembalikan.</p>}
      {open && (
        <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-2">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (scan.trim()) submit([{ code: scan.trim() }]); }}>
            <input data-testid="transfer-receipt-scan" value={scan} onChange={(e) => setScan(e.target.value)} aria-label="Nomor roll yang tiba"
              placeholder="Pindai atau ketik nomor roll" className="field flex-1" />
            <Button type="submit" icon={ScanLine} testId="transfer-receipt-scan-btn" disabled={busy || !scan.trim()}>Terima</Button>
          </form>
          <KNSelect data-testid="transfer-receipt-bin" className="field" aria-label="Rak tujuan" value={binId} onValueChange={setBinId} searchable
            options={[{ value: "", label: "Simpan ke rak nanti" },
              ...(data.dest_bins || []).map((b) => ({ value: b.id, label: `${b.code}, ${b.path}${b.function === "staging" ? " (area siap muat)" : ""}` }))]}
            placeholder="Rak tujuan" />
          {(blocked || ruleReason) && isSup && (
            <input data-testid="transfer-receipt-rule-reason" value={ruleReason} onChange={(e) => setRuleReason(e.target.value)}
              placeholder="Alasan pengecualian aturan gudang; rollnya masuk sebagai ditahan" className="field sm:col-span-2" />
          )}
        </div>
      )}
      <ReceiptRollTable rows={data.rolls} picked={picked} setPicked={setPicked} editable={open} />
      {open && (
        <div><Button jenis="utama" testId="transfer-receipt-submit" sibuk={busy} disabled={!dipilih} onClick={() => submit(fromPicked())}>
          {dipilih ? `Terima ${dipilih} roll` : "Terima roll yang dipilih"}</Button></div>
      )}
      {blocked && !isSup && (
        <p data-testid="transfer-receipt-blocked-note" className="text-kn-danger-text">Ada roll yang ditolak aturan gudang tujuan. Minta Admin Gudang atau manajer memutuskan.</p>
      )}
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="transfer-receipt-error" />
      <ErrorNotice message={loadErr} onRetry={load} onDismiss={() => setLoadErr("")} testId="transfer-receipt-load-error" />
      <ReceiptResults results={results} />
      <ReceiptExceptions transfer={transfer} data={data} open={open} isSup={isSup}
        rolls={data.rolls} onDone={(s) => { setData(s); onChanged?.(); }} />
    </section>
  );
}
