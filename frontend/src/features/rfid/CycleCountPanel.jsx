/**
 * CycleCountPanel — opname lewat sapuan RFID alat genggam: hanya laporan, tidak mengubah stok. Yang seharusnya
 * terbaca = semua label aktif di gudang.
 */
import { useEffect, useState } from "react";
import { PlayCircle } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import axios, { API } from "../../services/apiClient";
import { fmtTime } from "./rfidShared";
import { formatQty, formatDecimal } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { liveLimit, useLoadTurn } from "../../hooks/useLiveList";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17 — data seketika

export default function CycleCountPanel({ whId, selectedEntity, warehouses = [], onWarehouseChange }) {
  const [session, setSession] = useState(null);
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [histMeta, setHistMeta] = useState(null);   // FIX-7 — jumlah sungguhan (dulu 30 terbaru tanpa tanda)
  const [moreBusy, setMoreBusy] = useState(false);
  const [epcInput, setEpcInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const hilang = usePagedRows(result?.missing_items || [], { testId: "cc-missing-pager" });
  const asing = usePagedRows(result?.extra_items || [], { testId: "cc-extra-pager" });

  // FIX-8 (B1b UI-49) — dulu `catch { /* noop */ }`: galat/403 tampil sebagai "Belum ada cycle count.".
  const [histSt, setHistSt] = useState({ loading: true, error: null });
  const metaOf = (d, shown) => (d && d.total !== undefined ? { total: d.total, truncated: shown < d.total, shown, skip: 0 } : null);
  // DS-T17 — `{quiet}` (sinyal `rfid`/`cycle-count`): riwayat dimuat ulang diam (sepanjang yang sudah dimuat, maks. 200);
  // sesi sapu yang sedang berjalan tidak disentuh; galat muat ulang diam tidak menimpa riwayat.
  const loadTurn = useLoadTurn();
  const loadHistory = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setHistSt((x) => ({ ...x, loading: true }));
    try {
      const r = await axios.get(`${API}/rfid/cycle-counts`, { params: { warehouse_id: whId || undefined,
        ...(turn.quiet ? liveLimit(history.length, 30, 200) : {}) } });
      if (!turn.current()) return;
      setHistory(r.data.counts || []);
      setHistMeta(metaOf(r.data, (r.data.counts || []).length));   // FIX-7 — jumlah sungguhan
      setHistSt({ loading: false, error: null });
    } catch (e) {
      if (!turn.current() || turn.quiet) return;
      // FIX-7 LST-06: galat tidak ditelan (bilah galat panel) + FIX-8: daftar menampilkan keadaan galat/403,
      setError(apiErrorText(e, "Riwayat sapu RFID gagal dimuat."));   // bukan "Belum ada cycle count."
      setHistSt({ loading: false, error: e });
    } finally { turn.end(); }
  };
  const loadMore = async () => {
    setMoreBusy(true);
    try {
      const r = await axios.get(`${API}/rfid/cycle-counts`, { params: { warehouse_id: whId || undefined, skip: history.length } });
      const seen = new Set(history.map((c) => c.id));
      const next = [...history, ...(r.data.counts || []).filter((c) => !seen.has(c.id))];
      setHistory(next); setHistMeta(metaOf(r.data, next.length));
    } catch (e) { setError(apiErrorText(e, "Gagal memuat riwayat berikutnya.")); } finally { setMoreBusy(false); }
  };
  useEffect(() => { loadHistory(); setSession(null); setResult(null); }, [whId, selectedEntity]); // eslint-disable-line
  useRfidLive(RFID_TOPICS.cycleCount, loadHistory);

  const run = async (fn) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(apiErrorText(e, "Belum berhasil. Coba lagi.")); } finally { setBusy(false); }
  };
  const start = () => run(async () => {
    const r = await axios.post(`${API}/rfid/cycle-count/start`, { warehouse_id: whId });
    setSession(r.data); setResult(null);
  });
  const scan = (epcs, source = "manual") => run(async () => {
    const r = await axios.post(`${API}/rfid/verify-sessions/${session.id}/scan`, { epcs, source });
    setSession(r.data); setEpcInput("");
  });
  const complete = () => run(async () => {
    const r = await axios.post(`${API}/rfid/cycle-count/${session.id}/complete`);
    setResult(r.data); setSession(null); await loadHistory();
  });

  const whOpts = [{ value: "", label: "Pilih gudang" }, ...(warehouses || []).map((w) => ({ value: w.id, label: [w.name, w.city].filter(Boolean).join(", ") }))];
  const terbaca = session ? session.matched_count ?? (session.scanned_epcs || []).length : 0;
  const seharusnya = session ? session.expected_count ?? session.expected?.length : 0;

  return (
    <div data-testid="cycle-count-panel">
      <ListToolbar testId="cc-rfid-bilah" actions={(
        <>
          <HelpTip testId="cc-rfid-bantuan" text="Sapu RFID hanya melaporkan label yang terbaca dan yang tidak. Stok tidak berubah; selisihnya dihitung ulang lewat Hitung fisik." />
          <ExportMenu dataset="rfid_cycle_counts" label="opname-rfid" testId="cc-rfid-export"
            filters={[whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "created_at", dir: "desc" }]} />
          {!session && <Button jenis="utama" icon={PlayCircle} testId="cc-start" disabled={!whId} title={!whId ? "Pilih gudangnya dulu" : undefined} sibuk={busy} onClick={start}>Mulai sapu</Button>}
        </>
      )}>
        {onWarehouseChange && <KNSelect data-testid="wms-opname-rfid-wh" className="field" aria-label="Gudang" value={whId} onValueChange={(v) => onWarehouseChange(v)} options={whOpts} placeholder="Pilih gudang" />}
      </ListToolbar>
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="cc-error" />

      {session && (
        <section className="mb-4 grid gap-2" data-testid="cc-session">
          <p className="font-semibold" data-testid="cc-progress">Terbaca {formatQty(terbaca)} dari {formatQty(seharusnya)} label</p>
          <textarea data-testid="cc-input" className="field h-20 w-full" aria-label="Kode label hasil sapuan"
            placeholder="Tempel kode label hasil sapuan alat genggam" value={epcInput} onChange={(e) => setEpcInput(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2">
            <Button testId="cc-scan" disabled={busy || !epcInput.trim()} onClick={() => scan(epcInput.split(/[\s,;]+/).filter(Boolean))}>Kirim hasil sapuan</Button>
            <Button jenis="teks" testId="cc-simulate" disabled={busy} title="Hanya untuk latihan; laporannya ditandai simulasi" onClick={() => scan((session.expected || []).map((e) => e.epc), "simulated")}>Simulasi</Button>
            <Button jenis="utama" testId="cc-complete" disabled={busy} onClick={complete}>Selesai dan buat laporan</Button>
          </div>
        </section>
      )}
      {result && (
        <section className="mb-4 grid gap-3" data-testid="cc-result">
          <h3 className="flex flex-wrap items-center gap-2 font-bold">Laporan {result.cc_number}
            {result.simulated && <StatusBadge tone="warning" testId="cc-simulated">Simulasi</StatusBadge>}</h3>
          <MetricRow testId="cc-metrics" items={[
            { label: "Ketepatan", value: `${formatDecimal(result.accuracy_pct)}%`, hint: `${formatQty(result.found_count)} dari ${formatQty(result.expected_count)} label ditemukan` },
            { label: "Tidak terbaca", value: formatQty(result.missing_count), tone: result.missing_count ? "var(--kn-danger-text)" : undefined },
            { label: "Bukan dari gudang ini", value: formatQty(result.extra_count), hint: result.extra_rate_pct != null ? `${formatDecimal(result.extra_rate_pct)}% dari yang terbaca` : "" },
            result.eligible_count != null && { label: "Roll berlabel", value: `${formatDecimal(result.tag_coverage_pct)}%`, hint: `${formatQty(result.untagged_count)} dari ${formatQty(result.eligible_count)} roll belum berlabel` },
            result.eligible_count != null && { label: "Perlu ditindaklanjuti", value: formatQty(result.unresolved_count), tone: result.unresolved_count ? "var(--kn-danger-text)" : "var(--kn-success-text)", hint: `${formatDecimal(result.read_recall_pct)}% label terbaca` },
          ].filter(Boolean)} />
          {result.missing_items?.length > 0 && (
            <div data-testid="cc-missing"><h4 className="mb-1 font-bold">Tidak terbaca, periksa barangnya</h4>
              <ResponsiveTable testId="cc-missing-tabel" rows={hilang.pageRows} rowKey="epc" footer={hilang.pager} columns={[
                { key: "roll_no", header: "Roll", mobile: "title", render: (m) => <b>{m.roll_no}</b> },
                { key: "product_name", header: "Barang", mobile: "subtitle" },
                { key: "epc", header: "Kode label", priority: 6 }]} /></div>
          )}
          {result.extra_items?.length > 0 && (
            <div data-testid="cc-extra"><h4 className="mb-1 font-bold">Terbaca, tetapi bukan milik gudang ini</h4>
              <ResponsiveTable testId="cc-extra-tabel" rows={asing.pageRows} rowKey="epc" footer={asing.pager} columns={[
                { key: "roll_no", header: "Roll atau kode label", mobile: "title", render: (m) => <b>{m.roll_no || m.epc}</b> },
                { key: "note", header: "Keterangan", wrap: true, mobileWrap: true }]} /></div>
          )}
        </section>
      )}

      <ResponsiveTable testId="cc-history" rows={history} rowKey="id" loading={histSt.loading && !history.length} error={histSt.error} onRetry={loadHistory}
        what="riwayat sapu RFID" empty={whId ? "Belum pernah disapu di gudang ini." : "Belum ada sapu RFID."}
        columns={[
          { key: "cc_number", header: "Nomor", mobile: "title", render: (c) => <b>{c.cc_number}</b> },
          { key: "warehouse_name", header: "Gudang", mobile: "subtitle" },
          { key: "created_at", header: "Waktu", render: (c) => fmtTime(c.created_at) },
          { key: "created_by", header: "Oleh" },
          { key: "missing_count", header: "Tidak terbaca", align: "right", render: (c) => formatQty(c.missing_count) },
          { key: "extra_count", header: "Bukan dari sini", align: "right", render: (c) => formatQty(c.extra_count) },
          { key: "untagged_count", header: "Tanpa label", align: "right", render: (c) => formatQty(c.untagged_count || 0) },
          { key: "accuracy_pct", header: "Ketepatan", align: "right", mobile: "amount", render: (c) => <b className={c.accuracy_pct >= 100 ? "text-kn-success-text" : c.accuracy_pct >= 95 ? "text-kn-warning-text" : "text-kn-danger-text"}>{formatDecimal(c.accuracy_pct)}%</b> },
        ]} />
      <ListLimitNote meta={histMeta} noun="riwayat sapu" onMore={loadMore} loading={moreBusy} testId="cc-rfid-limit" />
    </div>
  );
}
