import { useEffect, useMemo, useRef, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import useIsMobile from "../../hooks/useIsMobile";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { wibDate } from "../../utils/formatters";
import { listDeliveriesPage, logisticsSummary, STATUS_LABEL } from "./logisticsApi";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import DeliveryCreateModal from "./DeliveryCreateModal";
import DeliveryDetailModal from "./DeliveryDetailModal";
import DriverTodayPanel from "./DriverTodayPanel";
import DeliveryTable, { URUTAN } from "./DeliveryTable";
import DispatchDashboard from "./DispatchDashboard";
import HistoryPanel from "./HistoryPanel";
import FleetPanel from "./FleetPanel";
import { can, categoryOf } from "../../config/roles";
import RencanaKirimPanel from "./rencana/RencanaKirimPanel";   // G4-A
import PerjalananPanel from "./rencana/PerjalananPanel";
import EkspedisiPanel from "./rencana/EkspedisiPanel";
import OngkirPanel from "./rencana/OngkirPanel";
import OngkirRinci from "./rencana/OngkirRinci";
import PerjalananRinci from "./rencana/PerjalananRinci";
import PerjalananSopir from "../mobile/sopir/PerjalananSopir";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)

// Tab: Antrean (yang masih harus dikerjakan), Rencana kirim, Perjalanan, Daftar pengiriman, Armada, Ongkir, Ekspedisi.
// Daftar bawaannya hanya yang belum selesai; yang sudah selesai memakai mesin riwayat server (angka ringkas, unduhan, halaman).
const HISTORY = "history";                          // semua yang sudah selesai
const SEMUA = "all";
const BERJALAN = ["prepared", "loaded", "in_transit"];
const TERMINAL = ["delivered", "completed", "failed"];
const FILTERS = ["", ...BERJALAN, HISTORY, ...TERMINAL, SEMUA];
const TABS = [
  { id: "dashboard", label: "Antrean" },
  { id: "rencana", label: "Rencana kirim", kantor: true },
  { id: "perjalanan", label: "Perjalanan", kantor: true },
  { id: "list", label: "Daftar pengiriman" },
  { id: "fleet", label: "Armada", kantor: true },
  { id: "ongkir", label: "Ongkir", kantor: true },
  { id: "ekspedisi", label: "Ekspedisi", kantor: true },
];
/** Saringan status → parameter server: bawaan "belum selesai" memakai `active_only`. */
const saringStatus = (st) => (st === "" ? { active_only: true } : st === SEMUA || st === HISTORY ? {} : { status: st });

export default function LogisticsView({ currentUser, selectedEntity, focusDelivery, onFocusConsumed }) {
  const role = currentUser?.role;
  const hp = useIsMobile();
  const canManage = can(currentUser?.permissions || {}, "logistics", "manage");   // Sisir lanjutan gerbang peran (2026-10-21)
  // Meja gelombang 3 · perbaikan akhir (I3) — ubah status/foto/posisi/serah-terima = izin `logistics.update` (pemeriksaan
  // server `routers/logistics.py`), bukan kategori peran. Kategori "sopir" hanya menata tampilan (tab & panel hari ini).
  const canUpdate = can(currentUser?.permissions || {}, "logistics", "update");
  const isDriver = categoryOf(role) === "sopir";   // PR-T4 — kategori kerja "sopir" (pengemudi yang bisa ditugaskan)
  const readOnly = !canManage && !canUpdate;   // sales / admin sales: hanya-lihat
  const canOpenOrder = can(currentUser?.permissions || {}, "order", "view");
  const [tab, setTab] = useState(isDriver ? "list" : "dashboard");
  const [rows, setRows] = useState([]);
  const [listMeta, setListMeta] = useState(null);   // FIX-7 — jumlah sungguhan (header server)
  const [moreBusy, setMoreBusy] = useState(false);
  const [sum, setSum] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [urut, setUrut] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [preselectShipment, setPreselectShipment] = useState("");
  const [openId, setOpenId] = useState(null);
  const [jalanId, setJalanId] = useState("");      // perjalanan / ongkir yang dibuka dari tautan (tugas, obrolan)
  const [ongkirId, setOngkirId] = useState("");
  const [tick, setTick] = useState(0);
  const historyMode = status === HISTORY || TERMINAL.includes(status);

  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);

  async function load() {
    setLoading(true);
    try {
      const [r, s] = await Promise.all([
        listDeliveriesPage({ ...params, ...saringStatus(status), ...(q ? { q } : {}) }),
        logisticsSummary(params),
      ]);
      setRows(r.rows); setSum(s); setError(""); setTick((t) => t + 1);
      setListMeta(Number.isFinite(r.total) ? { total: r.total, truncated: r.truncated, shown: r.rows.length, skip: 0 } : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pengiriman.")); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, [selectedEntity, status]); // eslint-disable-line
  // FIX-7 (B3b LST-01) — dulu 1.000 pengiriman terbaru tanpa tanda; kini "Muat berikutnya" dari server.
  async function loadMore() {
    setMoreBusy(true);
    try {
      const r = await listDeliveriesPage({ ...params, ...saringStatus(status), ...(q ? { q } : {}), skip: rows.length });
      const seen = new Set(rows.map((x) => x.id));
      const next = [...rows, ...r.rows.filter((x) => !seen.has(x.id))];
      setRows(next);
      setListMeta(Number.isFinite(r.total) ? { total: r.total, truncated: r.truncated && next.length < r.total, shown: next.length, skip: 0 } : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pengiriman berikutnya.")); }
    finally { setMoreBusy(false); }
  }
  // L-5 — cari sambil mengetik (debounce 300 ms); tanpa tombol Cari.
  const qMounted = useRef(false);
  useEffect(() => {
    if (!qMounted.current) { qMounted.current = true; return undefined; }
    const t = setTimeout(load, 300);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line

  // Deep-link dari Perjalanan Pesanan ("Buka di Logistik") → langsung buka detailnya.
  useEffect(() => {
    if (focusDelivery?.deliveryId) { setStatus(""); setOpenId(focusDelivery.deliveryId); onFocusConsumed?.(); }
    else if (focusDelivery?.perjalananId) { setJalanId(focusDelivery.perjalananId); if (!isDriver) setTab("perjalanan"); onFocusConsumed?.(); }
    else if (focusDelivery?.ongkirId) { setOngkirId(focusDelivery.ongkirId); if (!isDriver) setTab("ongkir"); onFocusConsumed?.(); }
    // Sesi #087 — dari Meja Admin Gudang: langsung buka "Buat Pengiriman" dengan SJ terpilih.
    else if (focusDelivery?.createFromShipmentId) { setPreselectShipment(focusDelivery.createFromShipmentId); setShowCreate(true); onFocusConsumed?.(); }
    // Meja Admin Gudang / meja lain: saring daftar ke nomor SJ / pesanan yang diklik.
    else if (focusDelivery?.search) { setTab("list"); setStatus(SEMUA); setQ(focusDelivery.search); onFocusConsumed?.(); }
  }, [focusDelivery?.nonce]); // eslint-disable-line
  // Preset navigasi: `{ tab: "history" }` (tab Riwayat lama) → Daftar dengan saringan Riwayat.
  useViewPreset("logistics", (p) => {
    if (p.tab === HISTORY) { setTab("list"); setStatus(HISTORY); }
    else if (p.tab) setTab(p.tab === "trip" ? "rencana" : p.tab);
    if (p.status !== undefined) setStatus(p.status);
  });

  const openCreate = (shipmentId = "") => { setPreselectShipment(shipmentId); setShowCreate(true); };
  const gotoList = (st = "") => { setStatus(st); setTab("list"); };
  // Rentang tanggal untuk daftar berjalan = tanggal dibuat (WIB), disaring di peramban; riwayat disaring server.
  const shownRows = useMemo(() => rows.filter((r) => {
    const d = wibDate(r.created_at);
    if (dateFrom && (!d || d < dateFrom)) return false;
    if (dateTo && (!d || d > dateTo)) return false;
    return true;
  }), [rows, dateFrom, dateTo]);
  const countOf = (f) => {
    if (!sum) return undefined;
    if (f === SEMUA) return sum.total;
    if (f === "") return BERJALAN.reduce((a, k) => a + (sum.counts?.[k] || 0), 0);
    if (f === HISTORY) return TERMINAL.reduce((a, k) => a + (sum.counts?.[k] || 0), 0);
    return sum.counts?.[f] ?? 0;
  };
  const filterLabel = (f) => (f === "" ? "Belum selesai" : f === HISTORY ? "Sudah selesai" : f === SEMUA ? "Semua pengiriman" : STATUS_LABEL[f]);

  // Sopir mengerjakan perjalanannya di layar yang sama dengan aplikasi HP-nya: muatan, berangkat, serah terima per tujuan.
  if (jalanId && isDriver) return <PerjalananSopir id={jalanId} user={currentUser} onTutup={() => setJalanId("")} onBerubah={load} />;
  return (
    <div className="space-y-4" data-testid="logistics-view">
      <PageHeader title="Pengiriman" testId="logistics-header"
        help="Surat jalan yang sudah keluar gudang dibuatkan pengiriman: lewat ekspedisi, armada sendiri, atau diambil pelanggan." />

      {/* Di HP sopir sudah punya tab "Hari ini"; tab "Semua" cukup daftarnya. */}
      {isDriver && !hp && <DriverTodayPanel onOpen={setOpenId} refreshKey={tick} />}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <PageTabs testId="logistics-tabs" className="!mb-0 min-w-0" value={tab} onChange={setTab} ariaLabel="Tab pengiriman"
          tabs={TABS.filter((t) => !isDriver || !t.kantor)
            .map((t) => ({ key: t.id, label: t.label, testId: `logistics-tab-${t.id}` }))} />
        {canManage && <Button jenis="utama" icon={Plus} testId="logistics-create-button" onClick={() => openCreate("")}>Buat pengiriman</Button>}
      </div>

      {readOnly && (
        <p className="text-fs-13 text-kn-text-2" data-testid="logistics-readonly">Anda hanya melihat. Perubahan dikerjakan gudang dan sopir.</p>
      )}

      {tab === "dashboard" && (
        <DispatchDashboard params={params} refreshKey={tick} canManage={canManage} canUpdate={canUpdate}
          onOpen={setOpenId} onCreate={openCreate} onGotoList={gotoList} onGotoFleet={() => setTab("fleet")} />
      )}
      {tab === "fleet" && <FleetPanel params={params} canManage={canManage} onOpen={setOpenId} refreshKey={tick} />}
      {tab === "rencana" && <RencanaKirimPanel params={params} canManage={canManage} canUpdate={canUpdate} />}
      {tab === "perjalanan" && <PerjalananPanel currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} />}
      {tab === "ongkir" && <OngkirPanel currentUser={currentUser} params={params} />}
      {tab === "ekspedisi" && <EkspedisiPanel canManage={canManage} />}

      {tab === "list" && (
        <div className="space-y-3">
          <ListToolbar testId="logistics-toolbar" count={historyMode || (loading && !rows.length) ? "" : `${shownRows.length} pengiriman${sum?.late > 0 ? `, ${sum.late} terlambat` : ""}`} actions={!historyMode && (
            <ExportMenu dataset="logistics_deliveries" label="pengiriman" scope="work" testId="logistics-export" search={q}
              filters={[status === "" ? ["status", "in", BERJALAN] : status !== SEMUA && ["status", "eq", status]]} sort={[{ key: "created_at", dir: "desc" }]}
              dateRange={{ field: "created_at", from: dateFrom, to: dateTo }} />
          )}>
            <SearchInput value={q} onChange={setQ} placeholder="Cari nomor, pelanggan, resi, plat, atau sopir" testId="logistics-search" />
            <FilterSelect testId="logistics-status-filter" ariaLabel="Keadaan" value={status} onChange={(v) => setStatus(v || "")}
              options={FILTERS.map((f) => ({ key: f, label: filterLabel(f), count: countOf(f) }))} />
            <DateRangeFilter testId="logistics-tanggal" startTestId="logistics-from" endTestId="logistics-to" start={dateFrom} end={dateTo}
              onChange={({ start, end }) => { setDateFrom(start); setDateTo(end); }} />
            {!historyMode && <FilterSelect testId="logistics-urut" ariaLabel="Urutan" value={urut} onChange={(v) => setUrut(v || "")} options={URUTAN} />}
          </ListToolbar>
          {error && rows.length > 0 && !historyMode && <ErrorNotice message={error} onRetry={load} testId="logistics-error" />}
          {historyMode ? (
            <HistoryPanel params={params} onOpen={setOpenId} refreshKey={tick} status={status === HISTORY ? "" : status} dateFrom={dateFrom} dateTo={dateTo} q={q} />
          ) : (<>
            <DeliveryTable rows={shownRows} urut={urut} onOpen={setOpenId} canOpenOrder={canOpenOrder} loading={loading && !rows.length} error={rows.length ? null : error} onRetry={load}
              filtered={!!(q || dateFrom || dateTo || status)} onReset={() => { setQ(""); setDateFrom(""); setDateTo(""); setStatus(""); }} empty="Tidak ada pengiriman yang berjalan." />
            {q && status === "" && !loading && <Button jenis="teks" kecil testId="logistics-cari-semua" onClick={() => setStatus(SEMUA)}>Cari juga di pengiriman yang sudah selesai</Button>}
            <ListLimitNote meta={listMeta} noun="pengiriman" onMore={loadMore} loading={moreBusy}
              hint="saringan tanggal hanya atas pengiriman yang sudah dimuat (unduhan mengikuti semua hasil)." testId="logistics-limit" />
          </>)}
        </div>
      )}

      {showCreate && <DeliveryCreateModal params={params} preselectShipmentId={preselectShipment} onClose={() => { setShowCreate(false); setPreselectShipment(""); }} onCreated={async (id) => { setShowCreate(false); setPreselectShipment(""); await load(); setOpenId(id); }} />}
      {jalanId && <PerjalananRinci id={jalanId} currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} onClose={() => setJalanId("")} onChanged={load} />}
      {ongkirId && <OngkirRinci id={ongkirId} currentUser={currentUser} onClose={() => setOngkirId("")} onChanged={load} />}
      {openId && <DeliveryDetailModal id={openId} canManage={canManage} canUpdate={canUpdate} canOpenOrder={canOpenOrder} currentUser={currentUser} onClose={() => setOpenId(null)} onChanged={load} />}
    </div>
  );
}
