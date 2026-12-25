import { useEffect, useMemo, useRef, useState } from "react";
import { Truck, Plus, Search, RefreshCw, AlertTriangle, LayoutDashboard, ListOrdered, Bus, ListChecks, CalendarDays, Route, Building2, Coins } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import PageTabs from "../../components/PageTabs";
import { PageHeader } from "../../components/ListPageParts";
import KNDatePicker from "../../components/KNDatePicker";
import useViewPreset from "../../hooks/useViewPreset";
import { wibDate } from "../../utils/formatters";
import { listDeliveriesPage, logisticsSummary, STATUS_LABEL } from "./logisticsApi";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import DeliveryCreateModal from "./DeliveryCreateModal";
import DeliveryDetailModal from "./DeliveryDetailModal";
import DriverTodayPanel from "./DriverTodayPanel";
import DeliveryTable from "./DeliveryTable";
import DispatchDashboard from "./DispatchDashboard";
import HistoryPanel from "./HistoryPanel";
import FleetPanel from "./FleetPanel";
import { can, categoryOf } from "../../config/roles";
import TripPlannerPanel from "./TripPlannerPanel";
import RencanaKirimPanel from "./rencana/RencanaKirimPanel";   // G4-A
import PerjalananPanel from "./rencana/PerjalananPanel";
import EkspedisiPanel from "./rencana/EkspedisiPanel";
import OngkirPanel from "./rencana/OngkirPanel";
import OngkirRinci from "./rencana/OngkirRinci";
import PerjalananRinci from "./rencana/PerjalananRinci";
import PerjalananSopir from "../mobile/sopir/PerjalananSopir";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)

// FB-02 — Modul Logistik: Dasbor (aksi cepat + visual) · Daftar · Armada · Picking & Trip.
// Fase 3 · P5 — D-19: tab "Riwayat" DILEBUR ke Daftar. Saringan status "Terkirim/Selesai/Gagal" dan kartu
// "Riwayat" memakai mesin riwayat server (rentang tanggal, moda, statistik, CSV, halaman); status berjalan
// memakai daftar aktif. Satu tombol "Buat Pengiriman" di kepala halaman (dulu juga di kartu KPI Dasbor).
const HISTORY = "history";                          // semua status akhir (dulu tab Riwayat)
const TERMINAL = ["delivered", "completed", "failed"];
const FILTERS = ["", "prepared", "loaded", "in_transit", "delivered", "completed", "failed", HISTORY];
const TABS = [
  { id: "dashboard", label: "Dasbor", icon: LayoutDashboard },
  { id: "rencana", label: "Rencana kirim", icon: CalendarDays, kantor: true },
  { id: "perjalanan", label: "Perjalanan", icon: Route, kantor: true },
  { id: "list", label: "Daftar pengiriman", icon: ListOrdered },
  { id: "fleet", label: "Armada", icon: Bus, kantor: true },
  { id: "ongkir", label: "Ongkir", icon: Coins, kantor: true },
  { id: "ekspedisi", label: "Ekspedisi", icon: Building2, kantor: true },
  { id: "trip", label: "Picking & Trip", icon: ListChecks, manageOnly: true },
];

// FIX-4 (B3b EXP-03, B1 UI-30) — CSV buatan sendiri (pemisah koma, tanpa BOM, baris tampil saja) diganti tombol
// baku ExportMenu (Excel + CSV titik-koma lewat Pusat Export, mengikuti saringan & cakupan).

export default function LogisticsView({ currentUser, selectedEntity, focusDelivery, onFocusConsumed }) {
  const role = currentUser?.role;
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
      const listStatus = status === HISTORY ? "" : status;
      const [r, s] = await Promise.all([
        listDeliveriesPage({ ...params, status: listStatus, ...(q ? { q } : {}) }),
        logisticsSummary(params),
      ]);
      setRows(r.rows); setSum(s); setError(""); setTick((t) => t + 1);
      setListMeta(Number.isFinite(r.total) ? { total: r.total, truncated: r.truncated, shown: r.rows.length, skip: 0 } : null);
    } catch (e) { setError(e.response?.data?.detail || "Gagal memuat pengiriman."); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, [selectedEntity, status]); // eslint-disable-line
  // FIX-7 (B3b LST-01) — dulu 1.000 pengiriman terbaru tanpa tanda; kini "Muat berikutnya" dari server.
  async function loadMore() {
    setMoreBusy(true);
    try {
      const listStatus = status === HISTORY ? "" : status;
      const r = await listDeliveriesPage({ ...params, status: listStatus, ...(q ? { q } : {}), skip: rows.length });
      const seen = new Set(rows.map((x) => x.id));
      const next = [...rows, ...r.rows.filter((x) => !seen.has(x.id))];
      setRows(next);
      setListMeta(Number.isFinite(r.total) ? { total: r.total, truncated: r.truncated && next.length < r.total, shown: next.length, skip: 0 } : null);
    } catch (e) { setError(e.response?.data?.detail || "Gagal memuat pengiriman berikutnya."); }
    finally { setMoreBusy(false); }
  }
  // L-5 — cari sambil mengetik (debounce 300 ms); Enter / tombol Cari tetap bisa.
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
    else if (focusDelivery?.search) { setTab("list"); setStatus(""); setQ(focusDelivery.search); onFocusConsumed?.(); }
  }, [focusDelivery?.nonce]); // eslint-disable-line
  // Preset navigasi: `{ tab: "history" }` (tab Riwayat lama) → Daftar dengan saringan Riwayat.
  useViewPreset("logistics", (p) => {
    if (p.tab === HISTORY) { setTab("list"); setStatus(HISTORY); }
    else if (p.tab) setTab(p.tab);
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
    if (!sum) return 0;
    if (f === "") return sum.total;
    if (f === HISTORY) return TERMINAL.reduce((a, k) => a + (sum.counts?.[k] || 0), 0);
    return sum.counts?.[f] ?? 0;
  };
  const filterLabel = (f) => (f === "" ? "Semua" : f === HISTORY ? "Riwayat (akhir)" : STATUS_LABEL[f]);

  // Sopir mengerjakan perjalanannya di layar yang sama dengan aplikasi HP-nya: muatan, berangkat, serah terima per tujuan.
  if (jalanId && isDriver) return <PerjalananSopir id={jalanId} user={currentUser} onTutup={() => setJalanId("")} onBerubah={load} />;
  return (
    <div className="grid gap-3" data-testid="logistics-view">
      <PageHeader icon={Truck} title="Pengiriman" testId="logistics-header"
        subtitle="Surat Jalan yang sudah dispatch gudang → pengiriman (ekspedisi, armada sendiri, atau diambil pelanggan)."
        actions={canManage
          ? <button data-testid="logistics-create-button" className="primary-button" onClick={() => openCreate("")}><Plus size={14} /> Buat Pengiriman</button>
          : null} />

      {isDriver && <DriverTodayPanel onOpen={setOpenId} refreshKey={tick} />}

      {/* L-01 — dulu pil hitam buatan sendiri; kini PageTabs baku (testid lama dipertahankan). */}
      <PageTabs testId="logistics-tabs" value={tab} onChange={setTab} ariaLabel="Tab pengiriman"
        tabs={TABS.filter((t) => (!isDriver || !t.kantor) && (!t.manageOnly || canManage))
          .map((t) => ({ key: t.id, label: t.label, icon: t.icon, testId: `logistics-tab-${t.id}` }))} />

      {readOnly && (
        <div className="notice-bar warning !py-1.5" data-testid="logistics-readonly"><span className="text-[11.5px]">Mode hanya-lihat: Anda dapat memantau pengiriman & posisi, tanpa mengubahnya. Perubahan dikerjakan gudang & sopir.</span></div>
      )}

      {tab === "dashboard" && (
        <DispatchDashboard params={params} refreshKey={tick} canManage={canManage} canUpdate={canUpdate}
          onOpen={setOpenId} onCreate={openCreate} onGotoList={gotoList} onGotoFleet={() => setTab("fleet")} />
      )}
      {tab === "fleet" && <FleetPanel params={params} canManage={canManage} onOpen={setOpenId} refreshKey={tick} />}
      {tab === "rencana" && <RencanaKirimPanel params={params} canManage={canManage} />}
      {tab === "perjalanan" && <PerjalananPanel currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} />}
      {tab === "ongkir" && <OngkirPanel currentUser={currentUser} params={params} />}
      {tab === "ekspedisi" && <EkspedisiPanel canManage={canManage} />}
      {tab === "trip" && canManage && <TripPlannerPanel params={params} />}

      {tab === "list" && (<>
        {sum && (
          <div className="grid grid-cols-4 lg:grid-cols-8 gap-2" data-testid="logistics-summary">
            {FILTERS.map((f) => (
              <button key={f || "all"} type="button" data-testid={`logistics-filter-${f || "all"}`}
                onClick={() => setStatus(f)} aria-pressed={status === f}
                title={f === HISTORY ? "Terkirim, selesai & gagal — dengan rentang tanggal, moda, statistik & CSV" : undefined}
                className={`section-card !p-2.5 text-left transition-colors ${status === f ? "ring-2 ring-[#0058CC]" : "hover:bg-[#F7F9FC]"}`}>
                <p className="text-[10px] font-bold uppercase text-[#8E8E93] truncate">{filterLabel(f)}</p>
                <p className={`text-[18px] font-bold tabular-nums ${countOf(f) ? "" : "text-[#8E8E93]"}`}>{countOf(f)}</p>
              </button>
            ))}
          </div>
        )}
        {sum?.late > 0 && !historyMode && (
          <div className="notice-bar warning !py-1.5" data-testid="logistics-late"><AlertTriangle size={13} />
            <span className="text-[11.5px]"><b>{sum.late}</b> pengiriman melewati ETA dan belum terkirim.</span></div>
        )}
        <section className="section-card !p-3">
          <div className="flex flex-wrap items-end gap-2.5">
            <div className="relative flex-1 min-w-[200px] max-w-[360px]">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
              <input data-testid="logistics-search" className="form-input !pl-8" placeholder="Cari nomor, resi, pelanggan, plat, sopir… (otomatis saat mengetik)"
                value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") load(); }} />
            </div>
            <div className="grid gap-1 w-[150px]"><label className="text-[10.5px] font-bold uppercase text-[#6B6B73]">Dari</label>
              <KNDatePicker data-testid="logistics-from" value={dateFrom} onChange={setDateFrom} placeholder="Tgl awal" /></div>
            <div className="grid gap-1 w-[150px]"><label className="text-[10.5px] font-bold uppercase text-[#6B6B73]">Sampai</label>
              <KNDatePicker data-testid="logistics-to" value={dateTo} onChange={setDateTo} placeholder="Tgl akhir" /></div>
            <button data-testid="logistics-search-button" className="secondary-button" onClick={load}><Search size={13} /> Cari</button>
            <button data-testid="logistics-refresh" className="secondary-button" onClick={load}><RefreshCw size={13} /> Muat ulang</button>
            {!historyMode && (
              <ExportMenu dataset="logistics_deliveries" label="pengiriman" scope="work" testId="logistics-export" search={q}
                filters={[status && ["status", "eq", status]]} sort={[{ key: "created_at", dir: "desc" }]}
                dateRange={{ field: "created_at", from: dateFrom, to: dateTo }} />
            )}
          </div>
        </section>
        {error && <ErrorNotice message={error} onRetry={load} testId="logistics-error" />}

        {historyMode ? (
          <HistoryPanel params={params} onOpen={setOpenId} refreshKey={tick}
            status={status === HISTORY ? "" : status} dateFrom={dateFrom} dateTo={dateTo} q={q} />
        ) : loading ? (
          <div className="section-card !p-10 text-center"><p className="text-[12px] text-[#6B6B73]" data-testid="logistics-loading">Memuat pengiriman…</p></div>
        ) : shownRows.length === 0 ? (
          q || dateFrom || dateTo ? (
            <div className="section-card !p-12 text-center" data-testid="logistics-empty-search">
              <Search size={30} className="mx-auto text-[#C7C9CF] mb-2" />
              <p className="text-[13px] font-semibold text-[#3A3B42]">Tidak ada hasil{q ? ` untuk "${q}"` : ""}{dateFrom || dateTo ? " pada rentang tanggal ini" : ""}{status ? ` pada status "${STATUS_LABEL[status]}"` : ""}</p>
              <p className="text-[12px] text-[#9A9BA3] mt-0.5">Coba kata kunci lain: nomor LG, nomor pesanan, resi, pelanggan, plat, atau nama sopir.</p>
              <div className="flex justify-center gap-2 mt-3">
                {q && <button className="secondary-button" data-testid="logistics-clear-search" onClick={() => setQ("")}>Hapus pencarian</button>}
                {(dateFrom || dateTo) && <button className="secondary-button" data-testid="logistics-clear-dates" onClick={() => { setDateFrom(""); setDateTo(""); }}>Hapus rentang tanggal</button>}
                {status && <button className="secondary-button" data-testid="logistics-clear-filter" onClick={() => setStatus("")}>Tampilkan semua status</button>}
              </div>
            </div>
          ) : (
            <div className="section-card !p-12 text-center" data-testid="logistics-empty">
              <Truck size={30} className="mx-auto text-[#C7C9CF] mb-2" />
              <p className="text-[13px] font-semibold text-[#3A3B42]">Belum ada pengiriman{status ? ` berstatus "${STATUS_LABEL[status]}"` : ""}</p>
              <p className="text-[12px] text-[#9A9BA3] mt-0.5">{canManage ? "Buat pengiriman dari Surat Jalan yang sudah dispatch gudang — lihat aksi cepat di Dasbor." : "Pengiriman yang ditugaskan akan muncul di sini."}</p>
              {status && <button className="secondary-button mt-3" data-testid="logistics-clear-filter" onClick={() => setStatus("")}>Tampilkan semua</button>}
            </div>
          )
        ) : (
          <DeliveryTable rows={shownRows} onOpen={setOpenId} canOpenOrder={canOpenOrder} />
        )}
        {!historyMode && !loading && (
          <ListLimitNote meta={listMeta} noun="pengiriman" onMore={loadMore} loading={moreBusy}
            hint="saringan tanggal di layar hanya atas pengiriman yang sudah dimuat (Unduh mengikuti semua hasil)." testId="logistics-limit" />
        )}
      </>)}

      {showCreate && <DeliveryCreateModal params={params} preselectShipmentId={preselectShipment} onClose={() => { setShowCreate(false); setPreselectShipment(""); }} onCreated={async (id) => { setShowCreate(false); setPreselectShipment(""); await load(); setOpenId(id); }} />}
      {jalanId && <PerjalananRinci id={jalanId} currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} onClose={() => setJalanId("")} onChanged={load} />}
      {ongkirId && <OngkirRinci id={ongkirId} currentUser={currentUser} onClose={() => setOngkirId("")} onChanged={load} />}
      {openId && <DeliveryDetailModal id={openId} canManage={canManage} canUpdate={canUpdate} canOpenOrder={canOpenOrder} currentUser={currentUser} onClose={() => setOpenId(null)} onChanged={load} />}
    </div>
  );
}
