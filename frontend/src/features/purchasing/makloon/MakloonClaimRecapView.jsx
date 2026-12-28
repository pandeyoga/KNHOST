import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw, Scale } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import Button, { IconButton } from "../../../components/Button";
import DateRangeFilter from "../../../components/DateRangeFilter";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import { Bagian } from "../../../components/Kotak";
import { ListToolbar, MetricRow, PageHeader } from "../../../components/ListPageParts";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { useAppNav } from "../../../context/AppNavContext";
import useViewPreset from "../../../hooks/useViewPreset";
import MakloonPartnerScorePanel from "./MakloonPartnerScorePanel";

const SETTLE = { potong_bon: "Potong tagihan jasa", tagih_ganti: "Tagih ganti rugi", terima_catatan: "Diterima (catatan)" };
const STATUS = { posted: "Dibukukan", pending_approval: "Menunggu persetujuan", rejected: "Ditolak", approved: "Disetujui" };
const PAGE = 200;   // AUD-MKL-02 — rincian per halaman; ringkasan & Excel tetap utuh


/** L01 — Rekap susut, klaim & potongan tagihan per mitra makloon (penagihan & evaluasi).
 *  Fase 3 · P5 — D-22: layar ini kini **Kinerja Mitra Makloon** — rekap susut & klaim + bagian "Skor mitra"
 *  (klik mitra → skor proses per mitra). Skor dulu juga tampil di Klaim Selisih Makloon & tab "Skor Mitra"
 *  detail Mitra Makloon. U06 (28 Des) — skor satu mitra ada di rincian mitranya (tab Kinerja, komponen yang sama); layar ini
 *  rekap semua mitra dan dibuka dari daftar mitra. Bagian rekap digerbang izin
 *  endpoint-nya: peran tanpa izin rekap (403) hanya melihat skor mitra. */
export default function MakloonClaimRecapView({ selectedEntity }) {
  const { canOpen, go } = useAppNav();
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [denied, setDenied] = useState(false);
  const [loadedOnce, setLoadedOnce] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [partner, setPartner] = useState("");
  const [offset, setOffset] = useState(0);
  const [focusPartner, setFocusPartner] = useState("");
  useViewPreset("makloon-claim-recap", (p) => { if (p.partner) setFocusPartner(p.partner); });

  const download = async () => {
    setBusy(true); setErr("");
    try {
      const res = await axios.get(`${API}/makloon-claims/recap.xlsx`, { params: { date_from: from, date_to: to, makloon_id: partner }, responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url; a.download = `rekap_klaim_mitra_${from || "awal"}_${to || "sekarang"}.xlsx`; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { setErr("Gagal mengunduh Excel rekap."); }
    finally { setBusy(false); }
  };

  const load = useCallback(async () => {
    setBusy(true); setErr("");
    try {
      const { data: d } = await axios.get(`${API}/makloon-claims/recap`, {
        params: { date_from: from, date_to: to, makloon_id: partner, rows_offset: offset, rows_limit: PAGE } });
      setData(d); setDenied(false);
    } catch (e) {
      if (e.response?.status === 403) setDenied(true);
      else setErr(e.response?.data?.detail || "Gagal memuat rekap.");
    }
    finally { setBusy(false); setLoadedOnce(true); }
  }, [from, to, partner, offset]);
  useEffect(() => { load(); }, [load, selectedEntity]);
  // halaman di luar jangkauan (mis. ganti badan usaha) → kembali ke halaman pertama
  useEffect(() => { if (data && offset > 0 && offset >= (data.rows_total || 0)) setOffset(0); }, [data, offset]);

  const [partnerOpts, setPartnerOpts] = useState([]);
  useEffect(() => { if (data && !partner && !from && !to) setPartnerOpts(data.partners || []); }, [data, partner, from, to]);
  const t = data?.totals || {};
  const rows = (data?.rows || []).filter((r) => !partner || r.makloon_id === partner);
  const total = data?.rows_total ?? rows.length;
  const first = total ? (data?.rows_offset || 0) + 1 : 0;
  const last = (data?.rows_offset || 0) + (data?.rows || []).length;
  return (
    <section className="view-container" data-testid="makloon-claim-recap">
      <PageHeader icon={Scale} title={<span data-testid="recap-title">Kinerja Mitra Makloon</span>}
        help="Skor mitra (hasil dibanding target, klaim, dan hasil proses) lalu rekap susut, piutang klaim, dan potongan tagihan tiap mitra dalam satu periode." />
      {/* Skor mitra dirender sesudah rekap dimuat sekali (urutan muat stabil; 403 rekap tetap menampilkan skor). */}
      {loadedOnce && (
        <MakloonPartnerScorePanel selectedEntity={selectedEntity} focusPartner={focusPartner}
          onFocusConsumed={() => setFocusPartner("")} />
      )}
      {denied ? (
        <p className="text-fs-13 text-kn-text-2" data-testid="recap-denied">
          Rekap susut &amp; klaim (beban, piutang klaim, potongan tagihan) hanya untuk peran berizin keuangan / persetujuan
          susut makloon. Skor mitra di atas tetap bisa dipakai.
        </p>
      ) : (<>
      <ListToolbar testId="recap-saringan" actions={<>
        {canOpen("makloons") && <Button testId="recap-open-makloons" onClick={() => go("makloons")}>Daftar mitra</Button>}
        <IconButton icon={RefreshCw} label="Muat ulang" testId="recap-reload" onClick={load} disabled={busy} />
        <Button icon={Download} testId="recap-download-xlsx" onClick={download} sibuk={busy}>Unduh Excel</Button>
      </>}>
        <DateRangeFilter testId="recap" start={from} end={to} startTestId="recap-from" endTestId="recap-to"
          onChange={({ start, end }) => { setFrom(start); setTo(end); setOffset(0); }} />
        <FilterSelect testId="recap-partner" ariaLabel="Mitra makloon" value={partner} onChange={(v) => { setPartner(v || ""); setOffset(0); }}
          options={[{ key: "", label: "Semua mitra" }, ...partnerOpts.map((p) => ({ key: p.makloon_id, label: p.makloon_name }))]} />
      </ListToolbar>
      <ErrorNotice message={err} onRetry={load} testId="recap-error" />
      <MetricRow items={[
        { label: "Beban susut wajar", value: formatCurrency(t.loss_expense || 0), testId: "recap-kpi-expense" },
        { label: "Piutang klaim mitra", value: formatCurrency(t.receivable_total || 0), testId: "recap-kpi-receivable", tone: Number(t.receivable_total) > 0 ? "var(--kn-danger-text)" : undefined },
        { label: "Dipotong dari tagihan", value: formatCurrency(t.deducted_total || 0), testId: "recap-kpi-deducted", tone: Number(t.deducted_total) > 0 ? "var(--kn-success-text)" : undefined },
        { label: "Menunggu keputusan", value: String((t.loss_pending || 0) + (t.variance_pending || 0)), testId: "recap-kpi-menunggu",
          hint: `${t.loss_pending || 0} susut, ${t.variance_pending || 0} klaim selisih` },
      ]} />
      <ResponsiveTable testId="recap-partner-table" rows={(data?.partners || []).filter((p) => !partner || p.makloon_id === partner)}
        rowKey="makloon_id" rowTestId={(p) => `recap-partner-${p.makloon_id}`} what="rekap mitra" loading={!data && busy}
        empty={<span data-testid="recap-empty">Belum ada susut atau klaim mitra pada periode ini.</span>} columns={[
          { key: "makloon_name", header: "Mitra", mobile: "title", render: (p) => <b>{p.makloon_name}</b> },
          { key: "loss_events", header: "Kejadian susut", align: "right" },
          { key: "loss_qty", header: "Jumlah susut", align: "right", render: (p) => formatQty(p.loss_qty) },
          { key: "loss_expense", header: "Beban wajar", align: "right", render: (p) => formatCurrency(p.loss_expense) },
          { key: "receivable_total", header: "Piutang klaim", align: "right", mobile: "amount",
            render: (p) => <span className={Number(p.receivable_total) > 0 ? "text-kn-danger-text" : ""}>{formatCurrency(p.receivable_total)}</span> },
          { key: "deducted_total", header: "Dipotong tagihan", align: "right",
            render: (p) => <span className={Number(p.deducted_total) > 0 ? "text-kn-success-text" : ""}>{formatCurrency(p.deducted_total)}</span> },
          { key: "variance_claims", header: "Klaim selisih", align: "right", render: (p) => p.variance_claims },
          { key: "variance_claim_amount", header: "Nilai klaim selisih", align: "right", render: (p) => formatCurrency(p.variance_claim_amount) },
          { key: "menunggu", header: "Menunggu", align: "right", render: (p) => p.loss_pending + p.variance_pending },
        ]} />
      <Bagian judul="Rincian kejadian">
      {total > 0 && (
        <div className="mb-2 flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2" data-testid="recap-rows-paging">
          <span className="mr-auto" data-testid="recap-rows-range">
            Rincian {first.toLocaleString("id-ID")}–{last.toLocaleString("id-ID")} dari {total.toLocaleString("id-ID")} kejadian
            {total > PAGE ? ". Excel memuat semua rincian" : ""}
          </span>
          <Button kecil testId="recap-rows-prev" disabled={busy || offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Sebelumnya</Button>
          <Button kecil testId="recap-rows-next" disabled={busy || last >= total} onClick={() => setOffset(offset + PAGE)}>Berikutnya</Button>
        </div>
      )}
      <ResponsiveTable halaman={false} testId="recap-rows-table" rows={rows} rowKey={(r, i) => `${r.mko_id}-${r.step_seq}-${i}`} rowTestId={(_r, i) => `recap-row-${i}`}
        what="kejadian" loading={!data && busy} empty="Belum ada rincian kejadian pada periode ini." columns={[
          { key: "at", header: "Tanggal", mobile: "subtitle", render: (r) => (r.at ? formatDate(r.at) : null) },
          { key: "kind", header: "Jenis", render: (r) => (r.kind === "susut" ? "Susut atau hilang" : "Selisih hasil") },
          { key: "mko_number", header: "Order makloon", mobile: "title", render: (r) => <b>{r.mko_number}</b> },
          { key: "step_seq", header: "Langkah", align: "right" },
          { key: "makloon_name", header: "Mitra", lebar: 160 },
          { key: "qty", header: "Jumlah", align: "right", render: (r) => (r.qty != null ? `${formatQty(r.qty)} ${r.unit}` : null) },
          { key: "expense", header: "Beban", align: "right", render: (r) => formatCurrency(r.expense || 0) },
          { key: "claim", header: "Klaim", align: "right", mobile: "amount", render: (r) => formatCurrency(r.claim || 0) },
          { key: "settle", header: "Penyelesaian", render: (r) => SETTLE[r.settle] },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge status={r.status} label={STATUS[r.status] || r.status} /> },
          { key: "reason", header: "Alasan", lebar: 200, mobileWrap: true },
        ]} />
      </Bagian>
      </>)}
    </section>
  );
}
