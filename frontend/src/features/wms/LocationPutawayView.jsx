/** Lokasi rak: roll yang belum punya tempat, isi tiap alamat, susunan gudang, dan simpan antar gedung. */
import { useEffect, useMemo, useRef, useState } from "react";
import { useEntityScope } from "../../context/EntityScopeContext";
import { MapPin } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import KNSelect from "../../components/KNSelect";
import { ListToolbar, MetricRow, PageHeader } from "../../components/ListPageParts";
import PageTabs from "../../components/PageTabs";
import { can } from "../../config/roles";
import { useLive } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { useLocationScope, LocationScopeBadge } from "./LocationScopeBadge";
import PendingCutsPanel from "./PendingCutsPanel";
import PutawayOrdersPanel from "./PutawayOrdersPanel";
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import BinOccupancyGrid from "./location/BinOccupancyGrid";
import OrphanPanel from "./location/OrphanPanel";
import PutawayQueue from "./location/PutawayQueue";
import StockTreePanel from "./location/StockTreePanel";
import StructureEditor from "./location/StructureEditor";
import { angkaPt, fmtUnits, normalizeZones, TERMS } from "./location/locUtils";
import SaringanPt from "../../components/SaringanPt";

const isActiveWh = (w) => (w.status || "active") === "active" && w.active !== false;

export default function LocationPutawayView({ currentUser, selectedEntity }) {
  const { gudangTunggal, gudangIds } = useEntityScope() || {};   // T-41 — gudangnya sudah dipilih di bilah atas
  const [tab, setTab] = useState("putaway");
  const locScope = useLocationScope();
  const [warehouses, setWarehouses] = useState([]);
  const [whId, setWhId] = useState("");
  const [loc, setLoc] = useState(null);
  const [ptAngka, setPtAngka] = useState(null);   // angka PT yang dipilih; null = semua PT
  const [zones, setZones] = useState([]);
  const [queue, setQueue] = useState([]);
  // FIX-2 (B1b UI-46) — antrean berhalaman dengan jumlah sungguhan; dulu potong 500 diam-diam.
  const [queueMeta, setQueueMeta] = useState({ total: 0, total_building: 0, skip: 0, limit: 100, truncated: false });
  const [queueSkip, setQueueSkip] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [owners, setOwners] = useState([]);
  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => setOwners((Array.isArray(r.data) ? r.data : r.data?.items || [])
      .map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.name || "PT tanpa nama" })))).catch(() => setOwners([]));
  }, []);
  const isSup = can(currentUser?.permissions, "wms", "approve");   // PR-T7 — = placement_rules.is_supervisor (izin wms.approve sejak PR-T2)

  useEffect(() => {
    if (locScope === null) return;
    axios.get(`${API}/warehouses`).then((r) => {
      const ids = locScope?.restricted ? locScope.warehouse_ids || [] : null;
      const rows = (r.data || []).filter((w) => !ids || ids.includes(w.id));
      setWarehouses(rows);
      // Gudang aktif lebih dulu — dulu gudang pertama (bisa nonaktif & kosong) terpilih,
      // sehingga KPI "0 roll / semua sudah ditempatkan" menyesatkan.
      // FIX-1 (B1 UI-42) — bawaan = gudang di CAKUPAN LOKASI aktif (bilah cakupan), bukan gudang pertama daftar
      // ("Rancamalang · Gudang Knitting" untuk admin Jakarta).
      const inView = locScope?.view?.ids ? rows.filter((w) => locScope.view.ids.includes(w.id)) : [];
      const pool = inView.length ? inView : rows;
      if (pool.length && !whId) setWhId((pool.find(isActiveWh) || pool[0]).id);
      if (!rows.length) setLoading(false);
    }).catch(setError);
  }, [locScope]); // eslint-disable-line

  const pt = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";
  // Pindah halaman antrean hanya memuat ulang antreannya; muat penuh saat ganti gudang/PT, simpan susunan, atau data berubah.
  const giliran = useRef(0);
  const loadAll = async ({ queueOnly = false, quiet = false } = {}) => {
    if (!whId) return;
    giliran.current += 1;
    const saya = giliran.current;   // jawaban gudang/PT sebelumnya yang datang belakangan diabaikan
    if (!quiet) { setLoading(true); setError(null); }
    try {
      const entity_id = pt || "all";
      const [l, qd, tree] = await Promise.all([
        queueOnly ? Promise.resolve(null) : axios.get(`${API}/warehouses/${whId}/locations`, { params: { entity_id } }),
        axios.get(`${API}/inventory/putaway/queue`, { params: { warehouse_id: whId, entity_id, skip: queueSkip, limit: 100 } }),
        // Rute lokasi menghitung isi semua PT (kapasitas rak dipakai bersama). Angka satu PT dibaca dari pohon stoknya.
        queueOnly || !pt ? Promise.resolve(null)
          : axios.get(`${API}/warehouses/${whId}/stock-tree`, { params: { owner: pt } }).catch(() => null),
      ]);
      if (saya !== giliran.current) return;
      if (l) {
        setLoc(l.data);
        if (!quiet) setZones(normalizeZones(l.data.zones));   // sinyal seketika tidak menimpa susunan yang sedang diubah
        setPtAngka(tree?.data?.tree ? angkaPt(tree.data.tree) : null);
      }
      setQueue(qd.data.rolls || []);
      setQueueMeta({ total: qd.data.total ?? (qd.data.rolls || []).length, total_building: qd.data.total_building ?? 0,
        skip: qd.data.skip || 0, limit: qd.data.limit || 100, truncated: !!qd.data.truncated });
    } catch (e) {
      if (!quiet && saya === giliran.current) setError(e);
    } finally { if (saya === giliran.current) setLoading(false); }
  };
  useEffect(() => { setQueueSkip(0); }, [whId, selectedEntity]);
  useEffect(() => { loadAll(); }, [whId, selectedEntity]); // eslint-disable-line
  const firstSkip = useRef(true);
  useEffect(() => {   // halaman antrean berganti → hanya antrean
    if (firstSkip.current) { firstSkip.current = false; return; }
    loadAll({ queueOnly: true });
  }, [queueSkip]); // eslint-disable-line
  useLive(LIVE_TOPICS_WMS.stock, () => loadAll({ quiet: true }), { anyEntity: true });

  const occByBin = useMemo(() => Object.fromEntries((loc?.bins || []).map((b) => [b.bin_id, b])), [loc]);
  const binOptions = useMemo(() => (loc?.bins || []).map((b) => ({ value: b.bin_id, label: `${b.code}, ${b.path}` })), [loc]);

  const saveStructure = async (migrationReason = "") => {
    setSaving(true); setError(null);
    try {
      await axios.put(`${API}/warehouses/${whId}/structure`, { zones, migration_reason: migrationReason });
      notifySuccess("Susunan gudang tersimpan", migrationReason ? "Perpindahan alamat ikut tercatat." : "");
      await loadAll();
    } catch (e) {
      const d = e?.response?.data?.detail;
      if (e?.response?.status === 409 && d?.code === "LOCATION_MIGRATION_REASON" && !migrationReason) {
        setSaving(false);
        const reason = await askReason({ title: "Alasan pindah alamat", message: d.message, confirmLabel: "Simpan dan pindahkan" });
        if (reason) await saveStructure(reason);
        return;
      }
      setError(apiErrorText(e, "Gagal menyimpan susunan gudang"));
    } finally { setSaving(false); }
  };

  const w = loc?.warehouse || {};
  const kpi = (v) => (loading ? "…" : v);
  // Angka mengikuti PT yang dipilih; jumlah semua PT tetap disebut di bawahnya karena raknya dipakai bersama.
  const semua = { binned: { rolls: loc?.binned_rolls ?? 0, by_unit: loc?.binned_by_unit }, unassigned: loc?.unassigned || { rolls: 0 }, orphan: loc?.orphan || { rolls: 0 } };
  const kartu = (key) => {
    const n = (ptAngka || semua)[key];
    const lain = ptAngka && semua[key].rolls !== n.rolls ? `Semua PT ${formatQty(semua[key].rolls)} roll` : "";
    return { value: kpi(`${formatQty(n.rolls ?? 0)} roll`), hint: lain || (n.rolls ? fmtUnits(n.by_unit) : "") };
  };
  const bins = loc?.bins || [];
  const kpis = [
    { label: "Belum ditempatkan", tab: "putaway", testId: "lp-unassigned", ...kartu("unassigned") },
    { label: "Terisi di rak", tab: "stock", testId: "lp-kpi-occupied", ...kartu("binned") },
    { label: "Bin", tab: "bins", testId: "lp-kpi-bins", value: kpi(`${formatQty(loc?.bin_count ?? 0)} bin`),
      hint: [loc?.capacity_rolls_total && `Kapasitas ${formatQty(loc.capacity_rolls_total)} roll`,
        loc?.bins_without_capacity && `${formatQty(loc.bins_without_capacity)} tanpa kapasitas`].filter(Boolean).join(", ") },
    { label: "Alamat tak terdaftar", tab: "orphans", testId: "lp-kpi-orphan", ...kartu("orphan"), tone: semua.orphan.rolls ? "var(--kn-warning-text)" : undefined },
  ];
  return (
    <div data-testid="location-putaway-view" className="view-container">
      <PageHeader icon={MapPin} title="Lokasi Gudang & Penempatan Rak" testId="lp-header"
        help={`Susunan alamat: ${[TERMS.site, TERMS.warehouse, TERMS.zone, TERMS.rack, TERMS.level, TERMS.bin].join(", ")}. `
          + `${w.site ? `Gudang ini ada di ${w.site}. ` : ""}Ketuk kartu angka untuk membuka rinciannya. `
          + "Saran bin hanya berisi bin yang lolos aturan dan kapasitas, dan diperiksa lagi saat disimpan."}
        actions={locScope?.restricted && locScope?.no_assignment ? <LocationScopeBadge scope={locScope} /> : null} />

      {error && tab !== "putaway" && <ErrorNotice message={error} onRetry={() => loadAll()} />}

      <MetricRow testId="lp-kpis" items={kpis.map(({ tab: t, ...k }) => ({ ...k, active: tab === t, onClick: () => setTab(t) }))} />

      <PageTabs value={tab} onChange={setTab} testId="lp-tab" ariaLabel="Lokasi gudang" tabs={[
        { key: "putaway", label: `Belum ditempatkan${queueMeta.total ? ` (${formatQty(queueMeta.total)})` : ""}` },
        { key: "stock", label: "Stok per alamat" },
        { key: "bins", label: "Isi bin" },
        { key: "structure", label: "Susunan gudang" },
        { key: "orphans", label: `Alamat tak terdaftar${semua.orphan.rolls ? ` (${formatQty(semua.orphan.rolls)})` : ""}` },
        { key: "pa", label: "Simpan antar gedung" },
        { key: "cuts", label: "Antrean potong" },
      ]} aksi={!gudangTunggal && (
        <KNSelect data-testid="lp-warehouse" aria-label="Gudang" value={whId} onValueChange={setWhId}
          searchable={warehouses.length > 9} placeholder="Gudang"
          options={warehouses.filter((x) => !gudangIds || gudangIds.includes(x.id) || x.id === whId).map((x) => ({ value: x.id, label: isActiveWh(x) ? x.name : `${x.name} (nonaktif)` }))}
          className="field min-w-[200px]" />)} />

      {tab === "pa" ? <PutawayOrdersPanel whId={whId} selectedEntity={selectedEntity} />
        : tab === "cuts" ? <PendingCutsPanel whId={whId} />
        : tab === "stock" ? <StockTreePanel whId={whId} ownerOptions={owners} owner={pt} />
        : tab === "structure" ? <StructureEditor zones={zones} setZones={setZones} occByBin={occByBin} canEdit={isSup} saving={saving} onSave={() => saveStructure()} />
        : tab === "bins" ? <BinOccupancyGrid bins={bins} loading={loading} />
        : tab === "orphans" ? <OrphanPanel whId={whId} binOptions={binOptions} onChanged={() => loadAll()} />
        : (
          <div data-testid="lp-queue" className="space-y-2">
            <ListToolbar testId="lp-queue-toolbar"
              actions={(
                <ExportMenu dataset="inventory_rolls" label="antrean-penempatan-rak" testId="lp-queue-export"
                  filters={[whId && ["warehouse_id", "eq", whId], ["bin_id", "empty"], ["length_remaining", "gt", 0],
                    ["status", "in", ["available", "reserved", "committed", "picked", "packed", "hold", "wip", "quarantine", "blocked", "damaged"]]]} />
              )}>
              <SaringanPt />
              {!loading && queue.length > 0 && (
                <span data-testid="lp-queue-count" className="text-fs-13 text-kn-text-2">
                  Roll {formatQty(queueMeta.skip + 1)}–{formatQty(queueMeta.skip + queue.length)} dari {formatQty(queueMeta.total)} belum ditempatkan
                  {queueMeta.total_building > queueMeta.total && `. Semua PT di gudang ini ${formatQty(queueMeta.total_building)} roll`}
                </span>
              )}
            </ListToolbar>
            <PutawayQueue rows={queue} meta={queueMeta} loading={loading} error={error} onRetry={() => loadAll()} onPage={setQueueSkip}
              binOptions={binOptions} canOverride={isSup} onDone={() => loadAll()} />
          </div>
        )}
    </div>
  );
}
