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
import { RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { canCurrent } from "../../config/roles";
import Button from "../../components/Button";
import { Bagian } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import EmptyState from "../../components/EmptyState";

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
  return out.join("; ") || "—";
}

function PerPihak({ eid, b }) {
  if (!(b.per_pihak || []).length) return null;
  return (
    <details data-testid={`slc-pihak-${eid}-${b.buku}`}>
      <summary className="cursor-pointer text-fs-13 text-kn-text-2">Rincian per pihak ({b.per_pihak.length} pihak berbeda)</summary>
      <ResponsiveTable testId={`slc-pihak-tabel-${eid}-${b.buku}`} rows={b.per_pihak} rowKey="party_id" what="pihak" columns={[
        { key: "nama", header: "Pihak", mobile: "title", render: (p) => p.nama || "Pihak tanpa nama" },
        { key: "buku_besar", header: "Buku besar", align: "right", render: (p) => formatCurrency(p.buku_besar) },
        { key: "pembantu", header: "Buku pembantu", align: "right", render: (p) => formatCurrency(p.pembantu) },
        { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (p) => formatCurrency(p.selisih) },
      ]} />
    </details>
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
    <Bagian garis testId="slc-panel" judul="Cek buku pembantu" kanan={canRun && (
      <Button kecil icon={RefreshCw} sibuk={running} testId="slc-run" onClick={run}>{running ? "Memeriksa…" : "Periksa sekarang"}</Button>)}>
      <div className="space-y-3">
        <p className="text-fs-13 text-kn-text-2">
          Saldo akun piutang, hutang, uang muka, dan titipan dibanding jumlah rinciannya per pelanggan atau pemasok.</p>
        {msg && <ErrorNotice testId="slc-msg" message={msg} onDismiss={() => setMsg("")} />}
        {state === "loading" && <p data-testid="slc-loading" className="text-fs-12 text-kn-text-2" role="status">
          Memuat hasil cek…</p>}
        {state === "error" && <ErrorNotice testId="slc-error" message={`${TEKS_GALAT} ${err}`.trim()} onRetry={load} />}
        {state === "ready" && items.length === 0 && (
          <EmptyState compact testId="slc-empty" title={TEKS_KOSONG} />)}
        {state === "ready" && items.map((it) => {
          const buruk = (it.buku || []).filter((b) => b.status === "kuning" || b.status === "merah");
          return (
            <div key={it.entity_id} data-testid={`slc-pt-${it.entity_id}`} className="space-y-1">
              <div className="flex flex-wrap items-center gap-2 text-fs-12">
                <span className="font-semibold">{it.entity_label}</span>
                <Pil status={it.status} testId={`slc-status-${it.entity_id}`} />
                <span className="text-kn-text-2">diperiksa {formatDate(it.tanggal)}</span>
              </div>
              {buruk.length === 0 ? (
                <p className="text-fs-12 text-kn-text-2">Semua buku pembantu cocok dengan buku besar.</p>
              ) : (
                <ResponsiveTable testId={`slc-tabel-${it.entity_id}`} rows={buruk} rowKey="buku" rowTestId={(b) => `slc-row-${it.entity_id}-${b.buku}`} what="buku" columns={[
                  { key: "label", header: "Buku", mobile: "title", render: (b) => <b>{b.label}</b> },
                  { key: "status", header: "Status", mobile: "badge", render: (b) => <Pil status={b.status} testId={`slc-status-${it.entity_id}-${b.buku}`} /> },
                  { key: "saldo_akun", header: "Saldo akun", align: "right", render: (b) => formatCurrency(b.saldo_akun) },
                  { key: "saldo_pembantu", header: "Buku pembantu", align: "right", render: (b) => formatCurrency(b.saldo_pembantu) },
                  { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (b) => formatCurrency(b.selisih) },
                  { key: "ket", header: "Keterangan", wrap: true, mobileWrap: true, lebar: 360, render: sebab },
                ]} below={(b) => ((b.per_pihak || []).length > 0 ? <PerPihak eid={it.entity_id} b={b} /> : null)} />
              )}
            </div>
          );
        })}
      </div>
    </Bagian>
  );
}
