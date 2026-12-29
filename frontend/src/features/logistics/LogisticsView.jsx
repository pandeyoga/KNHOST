/**
 * Pengiriman — satu layar dari barang siap dimuat sampai diterima toko: Siap dimuat (satu-satunya tempat pengiriman dibuat), Pengiriman berjalan,
 * Selesai, Rencana kirim, Ongkir, serta Armada dan ekspedisi. Sopir hanya melihat pengirimannya sendiri.
 */
import { useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import DateRangeFilter from "../../components/DateRangeFilter";
import ExportMenu from "../../components/ExportMenu";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import useIsMobile from "../../hooks/useIsMobile";
import useViewPreset from "../../hooks/useViewPreset";
import { can, categoryOf } from "../../config/roles";
import { useMuat } from "../mobile/bersama/bagian";
import PerjalananSopir from "../mobile/sopir/PerjalananSopir";
import DeliveryDetailModal from "./DeliveryDetailModal";
import DeliveryTable from "./DeliveryTable";
import DriverTodayPanel from "./DriverTodayPanel";
import FleetPanel from "./FleetPanel";
import HistoryPanel from "./HistoryPanel";
import SiapDimuat from "./SiapDimuat";
import { STATUS_LABEL } from "./logisticsApi";
import EkspedisiPanel from "./rencana/EkspedisiPanel";
import EkspedisiMenunggu from "./rencana/KirimanEkspedisi";
import OngkirPanel from "./rencana/OngkirPanel";
import OngkirRinci from "./rencana/OngkirRinci";
import PerjalananPanel from "./rencana/PerjalananPanel";
import PerjalananRinci from "./rencana/PerjalananRinci";
import RencanaKirimPanel from "./rencana/RencanaKirimPanel";

const TABS = [["siap", "Siap dimuat"], ["berjalan", "Pengiriman berjalan"], ["selesai", "Selesai"], ["rencana", "Rencana kirim"], ["ongkir", "Ongkir"], ["armada", "Armada dan ekspedisi"]];
const TAB_SOPIR = ["berjalan", "selesai"];
/** Nama tab lama (tautan, tampilan tersimpan) → tab sekarang. */
const TAB_LAMA = { dashboard: "siap", list: "berjalan", perjalanan: "berjalan", history: "selesai", trip: "rencana", fleet: "armada", ekspedisi: "armada" };
const TERMINAL = ["delivered", "completed", "failed"];

/** Pengiriman yang dibuat sebelum satu truk bisa membawa beberapa surat jalan, dan belum selesai. Hilang sendiri sesudah semuanya sampai. */
function PengirimanLama({ params, cari, segar, onBuka, canOpenOrder }) {
  const m = useMuat("/logistics/deliveries", { params: { ...params, active_only: true, ...(cari ? { q: cari } : {}) }, topik: ["logistics"] });
  const baris = m.baris.filter((d) => !d.perjalanan_id);
  useEffect(() => { if (segar) m.muat({ quiet: true }); }, [segar]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!baris.length) return null;
  return (
    <section className="min-w-0" data-testid="pengiriman-lama">
      <ListToolbar judul="Dibuat sebelum versi ini" count={`${baris.length} pengiriman`} className="!mb-0" actions={<ExportMenu dataset="logistics_deliveries" label="pengiriman-sebelum-versi-ini" scope="work" testId="logistics-export" search={cari} filters={[["status", "in", ["prepared", "loaded", "in_transit"]]]} sort={[{ key: "created_at", dir: "desc" }]} />} />
      <DeliveryTable rows={baris} onOpen={onBuka} canOpenOrder={canOpenOrder} />
    </section>
  );
}

export default function LogisticsView({ currentUser, selectedEntity, focusDelivery, onFocusConsumed }) {
  const perms = currentUser?.permissions || {};
  const hp = useIsMobile();
  const canManage = can(perms, "logistics", "manage");
  const canUpdate = can(perms, "logistics", "update");
  const canOpenOrder = can(perms, "order", "view");
  const isDriver = categoryOf(currentUser?.role) === "sopir";
  const [tab, setTab] = useState(isDriver ? "berjalan" : "siap");
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [rentang, setRentang] = useState({ start: "", end: "" });
  const [openId, setOpenId] = useState(null);
  const [jalanId, setJalanId] = useState("");
  const [ongkirId, setOngkirId] = useState("");
  const [tick, setTick] = useState(0);
  const [jumlah, setJumlah] = useState({});
  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);
  const segar = () => setTick((t) => t + 1);
  const bukaTab = (t) => { const k = TAB_LAMA[t] || t; if (!isDriver || TAB_SOPIR.includes(k)) setTab(k); };

  // Tautan dari layar lain: satu kiriman, satu pengiriman, ongkirnya, barang yang siap dimuat, atau nomor yang dicari.
  useEffect(() => {
    const f = focusDelivery;
    if (!f) return;
    if (f.deliveryId) setOpenId(f.deliveryId);
    else if (f.perjalananId) { setJalanId(f.perjalananId); bukaTab("berjalan"); }
    else if (f.ongkirId) { setOngkirId(f.ongkirId); bukaTab("ongkir"); }
    else if (f.siap !== null && f.siap !== undefined) { bukaTab("siap"); setCari(f.siap); }
    else if (f.search) { bukaTab("berjalan"); setCari(f.search); }
    else return;
    onFocusConsumed?.();
  }, [focusDelivery?.nonce]);   // eslint-disable-line react-hooks/exhaustive-deps
  useViewPreset("logistics", (p) => { if (p.tab) bukaTab(p.tab); if (TERMINAL.includes(p.status)) { bukaTab("selesai"); setStatus(p.status); } });

  // Sopir mengerjakan pengirimannya di layar yang sama dengan aplikasi HP-nya.
  if (jalanId && isDriver) return <PerjalananSopir id={jalanId} user={currentUser} onTutup={() => setJalanId("")} onBerubah={segar} />;
  return (
    <div className="space-y-4" data-testid="logistics-view">
      <PageHeader title="Pengiriman" testId="logistics-header" help="Barang yang sudah di Transit, atau sudah diambil di gudang yang mengirim langsung, dicentang di Siap dimuat lalu dibuatkan pengiriman. Surat jalannya berlaku saat Berangkat ditekan." />
      {isDriver && !hp && <DriverTodayPanel onOpen={setOpenId} refreshKey={tick} />}
      <PageTabs testId="logistics-tabs" value={tab} onChange={setTab} ariaLabel="Tab pengiriman"
        tabs={TABS.filter(([k]) => !isDriver || TAB_SOPIR.includes(k)).map(([key, label]) => ({ key, label, count: jumlah[key], testId: `logistics-tab-${key}` }))} />
      {!canManage && !canUpdate && <p className="text-fs-13 text-kn-text-2" data-testid="logistics-readonly">Anda hanya melihat. Perubahan dikerjakan gudang dan logistik.</p>}

      {tab === "siap" && <SiapDimuat canManage={canManage} cariAwal={cari} onBuka={(id) => { segar(); setJalanId(id); }} onJumlah={(n) => setJumlah((x) => ({ ...x, siap: n }))} />}
      {tab === "berjalan" && (
        <div className="grid gap-4">
          {canManage && <EkspedisiMenunggu onBuka={setJalanId} segarKunci={tick} onBerubah={segar} />}
          <PerjalananPanel cari={cari} onCari={setCari} canManage={canManage} onBuka={setJalanId} segarKunci={tick} onJumlah={(n) => setJumlah((x) => ({ ...x, berjalan: n }))} />
          <PengirimanLama params={params} cari={cari} segar={tick} onBuka={setOpenId} canOpenOrder={canOpenOrder} />
          {cari && <div><Button jenis="teks" kecil testId="logistics-cari-selesai" onClick={() => setTab("selesai")}>Cari juga di pengiriman yang sudah selesai</Button></div>}
        </div>)}
      {tab === "selesai" && (
        <div className="grid gap-3">
          <ListToolbar testId="logistics-toolbar">
            <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor pengiriman, surat jalan, pesanan, pelanggan, resi, plat, atau sopir" testId="logistics-search" />
            <FilterSelect testId="logistics-status-filter" ariaLabel="Keadaan" value={status} onChange={(v) => setStatus(v || "")} options={[{ key: "", label: "Semua yang selesai" }, ...TERMINAL.map((k) => ({ key: k, label: STATUS_LABEL[k] }))]} />
            <DateRangeFilter testId="logistics-tanggal" startTestId="logistics-from" endTestId="logistics-to" start={rentang.start} end={rentang.end} onChange={setRentang} />
          </ListToolbar>
          <HistoryPanel params={params} onOpen={setOpenId} onBukaPengiriman={setJalanId} refreshKey={tick} status={status} dateFrom={rentang.start} dateTo={rentang.end} q={cari} />
        </div>)}
      {tab === "rencana" && <RencanaKirimPanel params={params} canManage={canManage} />}
      {tab === "ongkir" && <OngkirPanel currentUser={currentUser} params={params} />}
      {tab === "armada" && <div className="grid gap-6"><FleetPanel params={params} canManage={canManage} onOpen={setOpenId} refreshKey={tick} /><EkspedisiPanel canManage={canManage} /></div>}

      {jalanId && <PerjalananRinci id={jalanId} currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} onClose={() => setJalanId("")} onChanged={segar} />}
      {ongkirId && <OngkirRinci id={ongkirId} currentUser={currentUser} onClose={() => setOngkirId("")} onChanged={segar} />}
      {openId && <DeliveryDetailModal id={openId} canManage={canManage} canUpdate={canUpdate} canOpenOrder={canOpenOrder} currentUser={currentUser} onClose={() => setOpenId(null)} onChanged={segar} />}
    </div>
  );
}
