/**
 * SubledgerCheckPanel — "Cek buku pembantu" di layar Posting Gagal (G6-D T8, kartu pihak Bagian 4, E8).
 *
 * Hasil cek harian per PT (`GET /api/finance/subledger-check`, izin lihat akuntansi): saldo akun piutang, hutang, uang muka,
 * dan titipan dibanding jumlah rinciannya per pelanggan/pemasok. Semua hijau → satu kalimat; buku kuning/merah tampil
 * berbaris (saldo akun, buku pembantu, selisih, sebab, baris tanpa pihak) dengan rincian per pihak dilipat.
 * "Periksa sekarang" (`POST …/run`) hanya untuk pemegang izin kelola akuntansi; server memakai PT aktif (Semua PT → 400).
 * Nominal tersamar server ("••••") tetap tampil "Rp ••••" lewat `formatCurrency`. Memuat / galat / kosong dibedakan.
 */
import { useCallback, useEffect, useState } from "react";
import { ListChecks, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { canCurrent } from "../../config/roles";

export const TEKS_KOSONG = "Belum ada hasil cek buku pembantu. Cek berjalan tiap malam; bisa juga diperiksa sekarang.";
export const TEKS_GALAT = "Hasil cek buku pembantu tidak bisa dimuat.";
const PIL = { hijau: ["success", "check", "Cocok"], lewat: ["neutral", "circle", "Tidak dibandingkan"],
  kuning: ["warning", "alert", "Perlu dicek"], merah: ["danger", "x", "Tidak cocok"] };

function Pil({ status, testId }) {
  const [tone, icon, label] = PIL[status] || PIL.kuning;
  return <StatusBadge tone={tone} icon={icon} label={label} testId={testId} />;
}

function sebab(b) {
  const out = (b.terjelaskan || []).map((x) => `${x.sebab} ${formatCurrency(x.nilai)}`);
  if (b.status === "merah") out.unshift(`belum terjelaskan ${formatCurrency(b.tak_terjelaskan)}`);
  if (b.tanpa_pihak?.jumlah) {
    out.push(`${b.tanpa_pihak.jumlah} baris tanpa pihak (${(b.tanpa_pihak.contoh || []).join(", ")})`);
  }
  if (b.catatan) out.push(b.catatan);
  return out.join(" · ") || "—";
}

function BarisBuku({ eid, b }) {
  return (
    <>
      <tr data-testid={`slc-row-${eid}-${b.buku}`}>
        <td className="font-semibold">{b.label}</td>
        <td><Pil status={b.status} testId={`slc-status-${eid}-${b.buku}`} /></td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(b.saldo_akun)}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(b.saldo_pembantu)}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(b.selisih)}</td>
        <td className="max-w-[360px] break-words text-kn-text-2">{sebab(b)}</td>
      </tr>
      {(b.per_pihak || []).length > 0 && (
        <tr>
          <td colSpan={6} className="bg-kn-neutral-soft">
            <details data-testid={`slc-pihak-${eid}-${b.buku}`}>
              <summary className="cursor-pointer text-[12px] text-kn-text-2">
                Rincian per pihak ({b.per_pihak.length} pihak berbeda)</summary>
              <table className="mt-1 w-full text-[12px]">
                <thead><tr className="text-left text-kn-text-2"><th>Pihak</th><th className="text-right">Buku besar</th>
                  <th className="text-right">Buku pembantu</th><th className="text-right">Selisih</th></tr></thead>
                <tbody>
                  {b.per_pihak.map((p) => (
                    <tr key={p.party_id}>
                      <td>{p.nama || "Pihak tanpa nama"}</td>
                      <td className="text-right tabular-nums">{formatCurrency(p.buku_besar)}</td>
                      <td className="text-right tabular-nums">{formatCurrency(p.pembantu)}</td>
                      <td className="text-right tabular-nums">{formatCurrency(p.selisih)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </td>
        </tr>
      )}
    </>
  );
}

export default function SubledgerCheckPanel() {
  const [items, setItems] = useState([]);
  const [state, setState] = useState("loading");   // loading | error | ready
  const [err, setErr] = useState("");
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState("");
  const canRun = canCurrent("accounting", "manage");

  const load = useCallback(async () => {
    setState("loading");
    try {
      const r = await axios.get(`${API}/finance/subledger-check`);
      setItems(r.data?.items || []);
      setErr("");
      setState("ready");
    } catch (e) {
      setErr(apiErrorText(e) || "");
      setState("error");
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const run = async () => {
    setRunning(true);
    setMsg("");
    try {
      await axios.post(`${API}/finance/subledger-check/run`);
      await load();
    } catch (e) {
      setMsg(apiErrorText(e, "Cek buku pembantu gagal dijalankan."));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="section-card" data-testid="slc-panel">
      <div className="section-head flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <ListChecks size={16} className="text-kn-action" aria-hidden="true" />
          <h2>Cek buku pembantu</h2>
        </div>
        {canRun && (
          <button type="button" data-testid="slc-run" onClick={run} disabled={running}
            className="secondary-button btn-sm ml-auto whitespace-nowrap">
            <RefreshCw size={13} /> {running ? "Memeriksa…" : "Periksa sekarang"}</button>
        )}
      </div>
      <div className="section-body space-y-3">
        <p className="text-[12px] text-kn-text-2">
          Saldo akun piutang, hutang, uang muka, dan titipan dibanding jumlah rinciannya per pelanggan atau pemasok.</p>
        {msg && <ErrorNotice testId="slc-msg" message={msg} onDismiss={() => setMsg("")} />}
        {state === "loading" && <p data-testid="slc-loading" className="text-[12px] text-kn-text-2" role="status">
          Memuat hasil cek…</p>}
        {state === "error" && <ErrorNotice testId="slc-error" message={`${TEKS_GALAT} ${err}`.trim()} onRetry={load} />}
        {state === "ready" && items.length === 0 && (
          <p data-testid="slc-empty" className="text-[12px] text-kn-text-2">{TEKS_KOSONG}</p>)}
        {state === "ready" && items.map((it) => {
          const buruk = (it.buku || []).filter((b) => b.status === "kuning" || b.status === "merah");
          return (
            <div key={it.entity_id} data-testid={`slc-pt-${it.entity_id}`} className="space-y-1">
              <div className="flex flex-wrap items-center gap-2 text-[12px]">
                <span className="font-semibold">{it.entity_label}</span>
                <Pil status={it.status} testId={`slc-status-${it.entity_id}`} />
                <span className="text-kn-text-2">diperiksa {formatDate(it.tanggal)}</span>
              </div>
              {buruk.length === 0 ? (
                <p className="text-[12px] text-kn-text-2">Semua buku pembantu cocok dengan buku besar.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="data-table head-wrap w-full text-[12px]">
                    <thead><tr><th>Buku</th><th>Status</th><th className="text-right">Saldo akun</th>
                      <th className="text-right">Buku pembantu</th><th className="text-right">Selisih</th>
                      <th>Keterangan</th></tr></thead>
                    <tbody>{buruk.map((b) => <BarisBuku key={b.buku} eid={it.entity_id} b={b} />)}</tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
