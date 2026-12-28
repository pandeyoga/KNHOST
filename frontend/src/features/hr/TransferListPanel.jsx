/**
 * TransferListPanel — PY-T4 (PY-11) · daftar transfer gaji per karyawan (jendela rincian).
 *
 * Sumber: GET /api/hr/payroll/runs/{id}/transfer-list (`payroll.pay`) — daftar diturunkan dari slip proses itu (tidak
 * disimpan), jumlahnya = gaji bersih proses. "Unduh Excel" = GET …/transfer-list/export (berkas
 * `transfer-gaji-<nomor>.xlsx`; server mencatat pengunduhan di jejak audit tanpa nominal).
 *
 * Kolom: No. · Nama penerima · Bank · Nomor rekening · Nominal · Slip. Baris tanpa nomor rekening bertanda "Tanpa rekening — bayar tunai" (ikon + teks + warna). Kaki:
 * "Total Rp … · {n} penerima". Memuat · galat (+ Coba lagi) · kosong dibedakan.
 */
import { useCallback, useEffect, useState } from "react";
import { Download } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { teksBaruDiganti } from "../finance/payments/RekeningTujuan";
import { formatCurrency, formatDate, formatPeriod } from "../../utils/formatters";

export const TEKS_TUNAI = "Tanpa rekening — bayar tunai";

/** "Total Rp … · {n} penerima" (kaki tabel). */
export const kakiTransfer = (data) => `Total ${formatCurrency(data?.total || 0)} · ${data?.count || 0} penerima`;

/** Unduh berkas Excel daftar transfer (blob; nama dari Content-Disposition). */
export async function unduhDaftarTransfer(runId) {
  const r = await axios.get(`${API}/hr/payroll/runs/${runId}/transfer-list/export`, { responseType: "blob" });
  const cd = String(r.headers?.["content-disposition"] || "");
  const m = /filename="([^"]+)"/.exec(cd);
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url; a.download = m ? m[1] : `transfer-gaji-${runId}.xlsx`; a.click();
  URL.revokeObjectURL(url);
}

export default function TransferListPanel({ runId, open = true, onClose }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");   // loading | error | ready
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [dlErr, setDlErr] = useState("");

  const load = useCallback(async () => {
    if (!runId) return;
    setState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/runs/${runId}/transfer-list`);
      setData(r.data || null); setErr(""); setState("ready");
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [runId]);
  useEffect(() => { if (open) load(); }, [open, load]);

  const unduh = async () => {
    setBusy(true); setDlErr("");
    try { await unduhDaftarTransfer(runId); } catch (e) { setDlErr(apiErrorText(e) || "Unduhan gagal."); }
    finally { setBusy(false); }
  };

  const run = data?.run || {};
  const items = data?.items || [];
  const acc = data?.pay_account;
  return (
    <DetailPopup open={open} onClose={onClose} maxWidth="max-w-4xl" testId="transfer-modal"
      title={`Daftar transfer${run.number ? ` ${run.number}` : ""}`} subtitle={run.period ? `Gaji ${formatPeriod(run.period)}` : ""}
      actions={state === "ready" && <Button kecil icon={Download} sibuk={busy} testId="transfer-download" disabled={busy || items.length === 0} onClick={unduh}>Unduh Excel</Button>}>
      <div data-testid="transfer-panel">
        {state === "ready" && (
          <p className="mb-2 text-fs-14 text-kn-text-2" data-testid="transfer-source">
            {acc ? `Dibayar ${data.paid_date ? formatDate(data.paid_date) : ""} dari ${acc.name}${acc.account_number ? ` (${acc.bank_name || ""} ${acc.account_number})` : ""}.`
              : "Belum dibayar. Daftar ini bisa diunduh untuk disiapkan di bank sebelum menekan Bayar."}</p>
        )}
        {dlErr && <ErrorNotice testId="transfer-download-error" message={dlErr} onDismiss={() => setDlErr("")} />}
        <ResponsiveTable testId="transfer-table" rows={state === "ready" ? items : []} loading={state === "loading"} what="daftar transfer"
          error={state === "error" ? `Daftar transfer tidak bisa dimuat. ${err}`.trim() : ""} onRetry={load}
          rowKey={(it) => it.employee_id || it.no} rowTestId={(it) => `transfer-row-${it.no}`} empty="Penggajian ini tidak memuat slip."
          columns={[
            { key: "no", header: "No.", align: "right", mobile: "hidden" },
            { key: "nama", header: "Nama penerima", mobile: "title", render: (it) => (
              <>{it.account_holder || it.employee_name}{it.account_holder && it.account_holder !== it.employee_name && <span className="text-kn-text-2"> ({it.employee_name})</span>}</>) },
            { key: "bank_name", header: "Bank", mobile: "field", render: (it) => (it.cash
              ? <StatusBadge tone="warning" icon="alert" label={TEKS_TUNAI} testId={`transfer-cash-${it.no}`} /> : it.bank_name || "—") },
            { key: "account_number", header: "Nomor rekening", mobile: "field", wrap: true, mobileWrap: true, render: (it) => (it.cash ? "—" : (
              <>{it.account_number}{it.rekening_diganti && <span className="block text-fs-12 text-kn-warning-text" data-testid={`transfer-baru-${it.no}`}>{teksBaruDiganti(it.rekening_diganti, "orangnya")}</span>}</>)) },
            { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (it) => <b>{formatCurrency(it.amount)}</b> },
            { key: "slip_number", header: "Slip", mobile: "subtitle", render: (it) => it.slip_number || "—" },
          ]}
          footer={items.length > 0 && (
            <p className="text-right text-fs-14 font-bold" data-testid="transfer-foot">{kakiTransfer(data)}
              {data.without_account > 0 && <span className="ml-2 font-normal text-kn-text-2">({data.without_account} dibayar tunai)</span>}</p>
          )} />
      </div>
    </DetailPopup>
  );
}
