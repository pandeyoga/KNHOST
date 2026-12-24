/**
 * PaymentPlansView — FASE G-2 · layar **Rencana Pembayaran & Denda** (Keuangan › Piutang › Rencana & Denda).
 *
 * Finance butuh satu tempat untuk: melihat semua jadwal bayar pelanggan, menemukan baris yang telat, memutus usulan denda,
 * dan memutus selisih bayar — tanpa membuka pesanan satu per satu.
 *
 * G7-L4 — tiga daftar (denda, jadwal bayar, selisih bayar) jadi SATU tabel dengan saringan jenis; yang sudah selesai tidak
 * dicampur (saringan "Selesai"). Klik baris = jendela rincian dengan semua keputusannya: `PenaltyPanel` (terbitkan, ubah,
 * bebaskan, catat bayar), `VarianceDetail` (putuskan, anulir), jadwal bayar (buka pesanan, jejak dokumen).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ExternalLink, Loader2, RefreshCw, Route, Settings2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { formatDate } from "../../../utils/formatters";
import { openConfig } from "../../settings/config/configDeepLink";
import { openTrace } from "../../documents/trace/traceDeepLink";
import { Angka, KakiTotal, useHalaman } from "../tabelUang";
import PenaltyPanel from "./PenaltyPanel";
import VarianceDetail, { PaymentVarianceDecideDialog, barisSelisih, useAnulirSelisih } from "./PaymentVarianceQueue";
import { errText, listPenalties, listPlans, listVariances, money, penaltyMeta } from "./paymentApi";

// Pelatihan 18 Nov — status rencana dulu tampil mentah ("Active").
export const STATUS_RENCANA = { active: "Aktif", closed: "Selesai", void: "Dibatalkan" };

const JENIS = { denda: "Denda", jadwal: "Jadwal bayar", selisih: "Selisih bayar" };
const DENDA_NADA = { draft: "warning", issued: "info", adjusted: "info", waived: "neutral", paid: "success" };
const TAHAP = [{ key: "aktif", label: "Perlu ditindak" }, { key: "selesai", label: "Selesai" }, { key: "", label: "Semua" }];
// Rincian status denda (dulu tab): dipakai bila jenis = Denda.
const STATUS_DENDA = [["draft", "Usulan"], ["issued", "Terbit"], ["adjusted", "Diubah"], ["waived", "Dibebaskan"], ["paid", "Dibayar"]];
const BATAS = 500;   // baris terbanyak per jenis dari server

const barisDenda = (p) => ({
  id: `dn-${p.id}`, jenis: "denda", aktif: ["draft", "issued", "adjusted"].includes(p.status), nomor: p.number, docType: "penalty", docId: p.id,
  entity_id: p.entity_id, pihak: p.customer_name || "", dasar: [p.doc_number, p.line_label].filter(Boolean).join(" · "), tanggal: p.due_date,
  umur: p.days_late || 0, nilai: p.amount, status: { label: penaltyMeta(p.status).label.replace(/ \(.*\)$/, ""), tone: DENDA_NADA[p.status] }, asal: p,
});
const barisJadwal = (p) => ({
  id: `rn-${p.id}`, jenis: "jadwal", aktif: p.status === "active", nomor: p.number, docType: "payment_plan", docId: p.id, entity_id: p.entity_id,
  pihak: p.customer_name || "", dasar: p.doc_number || "", tanggal: p.next_due_date, nilai: p.next_due_date ? p.next_due_amount : p.total_amount,
  status: p.status === "active" && (p.overdue_count || 0) > 0 ? { label: `${p.overdue_count} cicilan telat`, tone: "danger" }
    : { label: STATUS_RENCANA[p.status] || "—", tone: p.status === "active" ? "info" : p.status === "closed" ? "success" : "neutral" }, asal: p,
});

export default function PaymentPlansView({ currentUser, selectedEntity, onOpenDocument, focusDoc, onClearFocus }) {
  const [jenis, setJenis] = useState("");
  const [tahap, setTahap] = useState("aktif");
  const [statusDenda, setStatusDenda] = useState("");
  const [telat, setTelat] = useState(false);   // kartu "Jadwal telat"
  const [q, setQ] = useState("");

  // Deep-link dari Meja Finance: buka jenis yang tepat & saring ke nomor dokumennya.
  useEffect(() => {
    if (!focusDoc?.focus_id) return;
    if (focusDoc.tab) setJenis(JENIS[focusDoc.tab] ? focusDoc.tab : "");
    if (focusDoc.number) setQ(focusDoc.number);
    setTahap(""); setStatusDenda(""); setTelat(false);
    onClearFocus?.();
  }, [focusDoc?.focus_id]); // eslint-disable-line
  const [plans, setPlans] = useState([]);
  // Kartu ringkasan = seluruh PT (sama dengan kartu denda dari server); daftar mengikuti kotak cari. Dulu kartu rencana
  // ikut tersaring pencarian sedangkan kartu denda tidak — pelatihan 18 Nov (F05) menemukan angka yang tidak sejalan.
  const [plansAll, setPlansAll] = useState([]);
  const [pen, setPen] = useState({ items: [], stats: {} });
  const [selisih, setSelisih] = useState({ items: [], pending: [], stats: {} });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [buka, setBuka] = useState("");        // id baris yang rinciannya terbuka
  const [putus, setPutus] = useState(null);    // selisih yang sedang diputus

  const perms = currentUser?.permissions;
  const canOpenConfig = can(perms, "settings", "view");   // Sisir gerbang peran (2026-10-20) — pintasan Pusat Pengaturan (hak ubah per setelan dari server)
  // FE-04 — keputusan & anulir sama-sama payment_variance.decide di server (batas nominal tetap dijaga kebijakan).
  const canDecide = can(perms, "payment_variance", "decide");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const [pl, pn, vr, plAll] = await Promise.all([
        listPlans({ ...params, q: q || undefined, limit: BATAS }),
        listPenalties({ ...params, q: q || undefined, limit: BATAS }),
        listVariances(params).catch(() => ({ items: [], pending: [], stats: {} })),
        q ? listPlans({ ...params, limit: BATAS }) : null,
      ]);
      setPlans(pl.items || []);
      setPlansAll((plAll || pl).items || []);
      setPen(pn || { items: [], stats: {} });
      setSelisih(vr || { items: [], pending: [], stats: {} });
      setError("");
    } catch (e) { setError(errText(e, "Gagal memuat rencana pembayaran & denda.")); }
    finally { setLoading(false); }
  }, [selectedEntity, q]);

  useEffect(() => { const t = setTimeout(load, 300); return () => clearTimeout(t); }, [load]);
  const { anulir, sibuk } = useAnulirSelisih({ onDone: load, onError: setActionError });

  const stats = pen.stats || {};
  const sv = selisih.stats || {};
  const overduePlans = useMemo(() => plansAll.filter((p) => (p.overdue_count || 0) > 0), [plansAll]);
  const aktifPlans = plansAll.filter((p) => p.status === "active").length;
  const semua = useMemo(() => {
    const kata = q.trim().toLowerCase();
    // Selisih belum punya pencarian di server: disaring di sini dengan kata yang sama.
    const sel = barisSelisih(selisih).filter((r) => !kata || `${r.nomor} ${r.pihak} ${r.dasar}`.toLowerCase().includes(kata));
    return [...(pen.items || []).map(barisDenda), ...plans.map(barisJadwal), ...sel];
  }, [pen, plans, selisih, q]);
  const cocok = useMemo(() => semua.filter((r) => (!tahap || (tahap === "aktif") === r.aktif)
    && (!statusDenda || r.jenis !== "denda" || r.asal.status === statusDenda)
    && (!telat || (r.jenis === "jadwal" && (r.asal.overdue_count || 0) > 0))), [semua, tahap, statusDenda, telat]);
  const rows = useMemo(() => cocok.filter((r) => !jenis || r.jenis === jenis), [cocok, jenis]);
  const h = useHalaman(rows);
  const baris = semua.find((r) => r.id === buka) || null;

  const kartu = (j, extra = {}) => () => { setJenis(j); setTahap("aktif"); setStatusDenda(extra.status || ""); setTelat(!!extra.telat); };
  const reset = () => { setJenis(""); setTahap("aktif"); setStatusDenda(""); setTelat(false); setQ(""); };
  const filtered = !!q.trim() || !!jenis || tahap !== "aktif" || !!statusDenda || telat;
  const jumlahStatusDenda = (s) => (pen.items || []).filter((p) => p.status === s).length;

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="payment-plans-view">
      <ErrorNotice message={actionError} onDismiss={() => setActionError("")} testId="pp-action-error" />
      <MetricRow testId="pp-kpis" items={[
        { label: "Usulan denda", value: money(stats.draft_amount), hint: "belum masuk pembukuan", testId: "pp-kpi-draft",
          onClick: kartu("denda", { status: "draft" }), active: jenis === "denda" && statusDenda === "draft" },
        { label: "Denda terbit, belum dibayar", value: money(stats.issued_outstanding), testId: "pp-kpi-issued",
          hint: <span data-testid="pp-kpi-waived">dibebaskan {money(stats.waived_amount)}</span>,
          onClick: kartu("denda"), active: jenis === "denda" && !statusDenda && tahap === "aktif" },
        { label: "Jadwal bayar telat", value: <span data-testid="pp-kpi-overdue">{overduePlans.length}</span>,
          hint: <span data-testid="pp-kpi-plans">dari {aktifPlans} rencana aktif</span>, testId: "pp-kpi-jadwal",
          onClick: kartu("jadwal", { telat: true }), active: telat },
        { label: "Selisih perlu diputus", value: String((selisih.pending || []).length || sv.pending || 0), testId: "pv-kpi-pending",
          hint: "uang masuk tidak sama dengan tagihan", onClick: kartu("selisih"), active: jenis === "selisih" && tahap === "aktif" },
      ]} />

      <ListToolbar testId="pp-toolbar" count={`${rows.length} baris`} actions={<>
        {canOpenConfig && (
          <Button icon={Settings2} testId="pp-open-config" onClick={() => openConfig({ group: "uang-masuk" })}>Aturan bayar &amp; denda</Button>
        )}
        <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="pp-refresh" onClick={load} />
      </>}>
        <SearchInput testId="pp-search" placeholder="Cari nomor, pesanan, atau pelanggan" value={q} onChange={setQ} />
        <FilterSelect testId="pp-jenis" ariaLabel="Jenis" value={jenis}
          onChange={(k) => { setJenis(k); setStatusDenda(""); setTelat(false); }}
          options={[{ key: "", label: "Semua jenis", count: cocok.length },
            ...Object.entries(JENIS).map(([key, label]) => ({ key, label, count: cocok.filter((r) => r.jenis === key).length }))]} />
        <FilterSelect testId="pp-tahap" ariaLabel="Tahap" value={tahap}
          onChange={(k) => { setTahap(k); setStatusDenda(""); setTelat(false); }} options={TAHAP} />
        {jenis === "denda" && (
          <FilterSelect testId="pp-status-filters" ariaLabel="Status denda" value={statusDenda}
            onChange={(k) => { setStatusDenda(k); if (k) setTahap(""); }}
            options={[{ key: "", label: "Semua status denda" },
              ...STATUS_DENDA.map(([key, label]) => ({ key, label, count: jumlahStatusDenda(key) }))]} />
        )}
      </ListToolbar>

      <ResponsiveTable testId="pp-table" rows={h.pageRows} rowTestId={(r) => `pp-row-${r.id}`} activeKey={buka}
        onRowClick={(r) => { setActionError(""); setBuka(r.id); }} loading={loading && semua.length === 0} error={error} onRetry={load}
        what="rencana dan denda" filtered={filtered} onReset={reset}
        empty={filtered ? "Tidak ada yang cocok dengan saringan ini." : "Tidak ada denda, jadwal bayar, atau selisih yang perlu ditindak."}
        columns={[
          { key: "nomor", header: "Nomor", mobile: "title", lebar: 200, render: (r) => <b className="font-semibold">{r.nomor}</b> },
          { key: "jenis", header: "Jenis", mobile: "field", priority: 1, render: (r) => JENIS[r.jenis] },
          { key: "pihak", header: "Pelanggan", mobile: "subtitle", lebar: 210 },
          { key: "dasar", header: "Dasar", mobile: "field", priority: 2, lebar: 230 },
          { key: "tanggal", header: "Jatuh tempo", mobile: "field", priority: 3, render: (r) => (r.tanggal ? formatDate(r.tanggal) : "") },
          { key: "umur", header: "Umur (hari)", align: "right", mobile: "field", priority: 4, render: (r) => (r.umur > 0 ? r.umur : "–") },
          { key: "nilai", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (r) => <Angka v={r.nilai} tebal /> },
          { key: "status", header: "Status", mobile: "badge",
            render: (r) => <StatusBadge status={r.asal.status || r.jenis} label={r.status.label} tone={r.status.tone} testId={`pp-status-${r.id}`} /> },
        ]}
        footer={rows.length > 0 ? (<>
          <KakiTotal testId="pp-totals" label={`Total yang tampil (${rows.length} baris)`} butir={[
            ...Object.entries(JENIS).filter(([k]) => rows.some((r) => r.jenis === k))
              .map(([k, label]) => ({ label, nilai: rows.filter((r) => r.jenis === k).reduce((a, r) => a + Number(r.nilai || 0), 0) })),
            ...(jenis === "selisih" ? [
              { label: "Sisa dihapus", nilai: sv.writeoff_amount || 0, testId: "pv-kpi-writeoff" },
              { label: "Dana dikembalikan", nilai: sv.refund_amount || 0, testId: "pv-kpi-refund" },
              { label: "Dialihkan ke pesanan lain", nilai: sv.allocated_amount || 0, testId: "pv-kpi-allocated" },
              { label: "Selesai otomatis (pembulatan)", nilai: String(sv.auto || 0), testId: "pv-kpi-auto" }] : []),
          ]} />
          <PaginationBar {...h.bar} testId="pp-pager" label="baris" exportConfig={{ columns: [
            { key: "nomor", header: "Nomor" }, { header: "Jenis", get: (r) => JENIS[r.jenis] }, { key: "pihak", header: "Pelanggan" },
            { key: "dasar", header: "Dasar" }, { key: "tanggal", header: "Jatuh tempo", type: "date" },
            { header: "Umur (hari)", get: (r) => r.umur || 0, type: "num" }, { key: "nilai", header: "Nilai", type: "num" },
            { header: "Status", get: (r) => r.status.label }], ...h.unduh, filename: "rencana-dan-denda" }} />
        </>) : null} />

      {baris && (
        <DetailPopup open onClose={() => setBuka("")} testId="pp-detail" title={baris.nomor}
          subtitle={[JENIS[baris.jenis], baris.pihak].filter(Boolean).join(" · ")}
          badges={<><StatusBadge label={baris.status.label} tone={baris.status.tone} /><EntityBadge entityId={baris.entity_id} /></>}>
          {actionError && <div className="notice-bar danger mb-3" role="alert">{actionError}</div>}
          {baris.jenis === "denda" ? (
            <PenaltyPanel rows={[baris.asal]} currentUser={currentUser} entityId={selectedEntity} onChanged={load} />
          ) : baris.jenis === "selisih" ? (
            <VarianceDetail row={baris} perms={perms} canDecide={canDecide} onDecide={setPutus} onReverse={anulir} reversing={sibuk} />
          ) : <RincianJadwal p={baris.asal} onOpenDocument={onOpenDocument} />}
        </DetailPopup>
      )}
      {putus && (
        <PaymentVarianceDecideDialog receiptId={putus.receipt_id} receiptNumber={putus.number} entityId={selectedEntity}
          onClose={() => setPutus(null)} onStale={load} onDone={() => { setPutus(null); setBuka(""); load(); }} />
      )}
    </div>
  );
}

const Butir = ({ label, children }) => (
  <div><p className="text-fs-12 text-kn-text-2">{label}</p><p className="text-fs-14 text-kn-text">{children}</p></div>
);

/** Rincian satu rencana bayar: nilai, cicilan berikutnya, dan jalan ke pesanannya (jadwal disusun di rincian pesanan). */
function RincianJadwal({ p, onOpenDocument }) {
  return (
    <div className="grid gap-4" data-testid={`pp-plan-detail-${p.id}`}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Butir label="Pesanan">{p.doc_number || "—"}</Butir>
        <Butir label="Cara bayar">{p.mode_label || "—"}</Butir>
        <Butir label="Nilai"><b className="tabular-nums">{money(p.total_amount)}</b></Butir>
        <Butir label="Terbayar"><b className="tabular-nums">{money(p.paid_total)}</b></Butir>
        <Butir label="Cicilan berikutnya">{p.next_due_date ? `${formatDate(p.next_due_date)} · ${money(p.next_due_amount)}` : "—"}</Butir>
        <Butir label="Cicilan telat">{p.overdue_count || 0}</Butir>
      </div>
      {(p.lines || []).length > 0 && (
        <ResponsiveTable testId="pp-plan-lines" rows={p.lines} rowKey={(l, i) => l.id || i} columns={[
          { key: "label", header: "Cicilan", mobile: "title" },
          { key: "due_date", header: "Jatuh tempo", mobile: "subtitle", render: (l) => (l.due_date ? formatDate(l.due_date) : "") },
          { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (l) => <Angka v={l.amount} /> },
          { key: "paid_amount", header: "Terbayar (Rp)", align: "right", render: (l) => <Angka v={l.paid_amount} /> },
        ]} />
      )}
      <p className="text-fs-13 text-kn-text-2">Jadwal disusun dan diubah di rincian pesanannya.</p>
      <div className="flex flex-wrap justify-end gap-2">
        <Button icon={Route} testId={`pp-plan-trace-${p.id}`}
          onClick={() => openTrace({ docType: "payment_plan", docId: p.id, number: p.number })}>Jejak dokumen</Button>
        {onOpenDocument && (
          <Button jenis="utama" icon={ExternalLink} testId={`pp-open-so-${p.id}`}
            onClick={() => onOpenDocument({ view: "orders", focus_type: "sales_order", focus_id: p.doc_id })}>Buka pesanan</Button>
        )}
      </div>
    </div>
  );
}
