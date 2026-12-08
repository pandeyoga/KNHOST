/**
 * InventoryStockView — WMS Stock Tab (Roll-as-SSOT, Fase 0.5 + Pegging Sub-fase 1.7)
 * - Balances (proyeksi) per product × warehouse × OWNER
 * - Rolls tab: daftar roll fisik (SSOT) + Pegging/Earmark (soft hold ke customer, KN_15)
 * - Owner filter mengikuti Entity Switcher global (selectedEntity)
 * - Ledger movements + initial-stock (roll) form
 *
 * Sub-components live in ./inventory/ (kept under file-size limits per KN_02).
 */
import FilterChips from "../../components/FilterChips";   // saklar tampilan roll baku
import { useEffect, useState, useMemo } from "react";
import { BarChart2, Plus, History, RefreshCw, Layers, Building2, Anchor, PackagePlus } from "lucide-react";
import { parseDecimal } from "../../utils/decimalInput";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import FormModal from "../../components/FormModal";
import LineFilter from "../../components/LineFilter";   // FASE L
import { formatQty, MOV_TYPE_OPTIONS, movTypeLabel } from "./inventory/inventoryConstants";
import InventorySummaryCards from "./inventory/InventorySummaryCards";
import InitialStockForm from "./inventory/InitialStockForm";
import OpeningCostAlert from "./inventory/OpeningCostAlert";
import BalancesTable from "./inventory/BalancesTable";
import RollsTable, { ROLL_OPTIONAL_COLUMNS } from "./inventory/RollsTable";
import RollGroupView from "./inventory/RollGroupView";   // FIX-5 — roll dikelompokkan Produk › Lot › Lokasi
import LedgerTable from "./inventory/LedgerTable";
import ProductHistoryPanel from "./inventory/ProductHistoryPanel";
import WarehouseStructure from "./inventory/WarehouseStructure";
import { PeggingModal } from "../../components/PeggingModal";
import KNSelect from "../../components/KNSelect";
import { ROLL_CHECK_FILTERS } from "../../components/RollCheckChips";
import ErrorNotice from "../../components/ErrorNotice";
import PaginationBar from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import { qtyDualRootCsvColumns } from "../../utils/qtyDualCsv";   // FASE U — dua satuan di CSV
import { SearchInput } from "../../components/ListPageParts";   // FIX-8 — satu kotak cari baku
import SavedViewsMenu from "../../components/SavedViewsMenu";   // FIX-8 (K-B4-12) — tampilan tersimpan
import useSavedViews from "../../hooks/useSavedViews";
import { ROLE_OPTIONS } from "../../config/roles";
import { entityOptions } from "../../utils/entityLabel";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";

// FIX-8 (K-B4-12) — "Tampilan standar" tab Roll = tanpa saringan, mode Daftar, semua kolom.
const BASE_ROLL_VIEW = { filters: {}, sort: null, columns: [], mode: "list" };

// FASE P6 — kolom Unduh CSV untuk tab Roll (mengikuti kolom RollsTable).
const ROLL_CSV_COLUMNS = [
  { key: "roll_no", header: "Roll No" },
  { key: "sku", header: "SKU" },
  { key: "product_name", header: "Produk" },
  { key: "owner_entity_name", header: "Pemilik" },
  { key: "warehouse_name", header: "Gudang" },
  { key: "warehouse_city", header: "Kota Gudang" },
  { key: "lot", header: "Lot" },
  { key: "dye_lot", header: "Dye Lot" },
  { key: "grade", header: "Grade" },
  { key: "length_remaining", header: "Panjang Tersisa", type: "num" },
  { key: "unit", header: "Satuan" },
  // FASE U — ukuran KEDUA roll dibaca dari `secondary_measures` (peta satuan→nilai)
  // dengan `weight_kg` sebagai sumber kg. Sama seperti yang TERLIHAT di tabel Roll,
  // supaya berkas unduhan tidak pernah menyebut angka lain dari layarnya.
  { header: "Berat (kg)", type: "num",
    get: (r) => Number(r.secondary_measures?.kg ?? r.weight_kg) || null },
  { header: "Ukuran Kedua Lain",
    get: (r) => Object.entries(r.secondary_measures || {})
      .filter(([u, v]) => u !== "kg" && Number(v) > 0)
      .map(([u, v]) => `${String(v).replace(".", ",")} ${u}`).join(" + ") },
  { key: "status", header: "Status" },
  { header: "Di-peg Untuk", get: (r) => r.earmarked_for?.name || "" },
  { header: "Cacat", get: (r) => r.defects || [] },
];

const emptyForm = {
  product_id: "", owner_entity_id: "", warehouse_id: "", quantity: "",
  unit: "", lot: "", grade: "A", batch: "", roll_no: "", bin_id: "",
};

export default function InventoryStockView({ warehouses = [], products = [], entities = [], customers = [], selectedEntity = "all", user }) {
  const [balances, setBalances]       = useState([]);
  const [balancesTotal, setBalancesTotal] = useState({ truncated: false, total: 0 });
  // K-04 (keputusan pemilik 26 Okt) — "Stok rendah" dari definisi tunggal server (per produk per badan usaha).
  const [lowSummary, setLowSummary] = useState(null);
  const [peggedRolls, setPeggedRolls] = useState([]);
  const [loading, setLoading]         = useState(true);   // render pertama = memuat, bukan "kosong" (UI-50)
  const [error, setError]             = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("all");
  const [lineFilter, setLineFilter] = useState("");   // FASE L — penyaring lini roll
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedRow, setSelectedRow] = useState(null);
  const [history, setHistory]         = useState([]);
  const [histLoading, setHistLoading] = useState(false);
  const [showStockForm, setShowStockForm] = useState(false);
  // FASE P5 — galat form stok awal tampil DI DALAM pop-upnya (bukan `alert`).
  const [stockFormError, setStockFormError] = useState("");
  const [stockForm, setStockForm]     = useState({ ...emptyForm });
  const [submitting, setSubmitting]   = useState(false);
  const [tab, setTab]                 = useState("balances"); // balances | rolls | ledger
  // FASE F (US11) — penyaring jenis mutasi pada tab Mutasi (label Indonesia, bukan kode).
  const [movTypeFilter, setMovTypeFilter] = useState("");
  // Pegging (Sub-fase 1.7)
  const [pegRoll, setPegRoll]         = useState(null);   // roll yang sedang dibuka di modal
  const [pegBusyId, setPegBusyId]     = useState(null);   // roll yang sedang di-unpeg
  const [pegOnly, setPegOnly]         = useState(false);  // filter: hanya tampil roll yang di-peg
  const [checkFilter, setCheckFilter] = useState("");     // UAT 24 Okt (P11.4) — status cek MDQ / 4-point
  // FIX-5 (B4 §3.8, pertanyaan pemilik 9 Nov) — tab Roll: "Kelompok" (Produk › Lot › Lokasi, agregat server) atau
  // "Daftar" (tabel berhalaman seperti dulu). Pilihan diingat per peramban.
  const [rollView, setRollView] = useState(() => {
    try { return window.localStorage.getItem("kn.inventory.rollView") || "list"; } catch { return "list"; }
  });
  const chooseRollView = (v) => {
    setRollView(v);
    try { window.localStorage.setItem("kn.inventory.rollView", v); } catch { /* penyimpanan ditolak — abaikan */ }
  };
  // FIX-8 (K-B4-12) — tampilan tersimpan tab Roll di SERVER: saringan (gudang, lini, status cek, hanya di-peg) + mode
  // (Kelompok/Daftar) + kolom. Cakupan PT/lokasi kerja (bilah "Lokasi: … ▾", PT aktif) TIDAK ikut tampilan (FIX-1).
  const [hiddenCols, setHiddenCols] = useState([]);
  const rollViewState = {
    filters: { warehouse_id: warehouseFilter === "all" ? "" : warehouseFilter, line: lineFilter, check: checkFilter,
      peg_only: pegOnly },
    sort: null, columns: hiddenCols, mode: rollView,
  };
  const rollSv = useSavedViews("wms.inventory_rolls", {
    state: rollViewState, base: BASE_ROLL_VIEW,
    apply: (st) => {
      const wh = st.filters.warehouse_id;
      // Gudang di luar daftar gudang pengguna (tampilan bersama dari PT/lokasi lain) diabaikan — tidak memperluas cakupan.
      setWarehouseFilter(wh && warehouses.some((w) => w.id === wh) ? wh : "all");
      setLineFilter(st.filters.line || ""); setCheckFilter(st.filters.check || ""); setPegOnly(Boolean(st.filters.peg_only));
      setHiddenCols(st.columns || []); if (st.mode) chooseRollView(st.mode);
    },
  });
  const shareEntities = (() => {
    try { return entityOptions(JSON.parse(localStorage.getItem("kn_entity_ctx") || "null")?.entities || [], { short: true }); }
    catch { return []; }
  })();

  // FIX-1 (K-B1-01) — layar stok gudang memakai cakupan lokasi kerja (bilah cakupan "Lokasi: … ▾"); server
  // menyaring `location_view=1` (pemilih gudang eksplisit di bawah tetap menang).
  const ownerParams = { ...(selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {}), location_view: 1 };
  // FASE E-8 (E8.2) — pegging = KEPUTUSAN PEMENUHAN: dicabut dari `sales`, diberikan
  // ke Admin Sales. Dulu daftar peran di sini adalah kebenaran KEDUA (router punya
  // daftarnya sendiri) sehingga tombol menyala untuk sales lalu ditolak 403. Sekarang
  // satu izin `inventory.pegging` dipakai layar DAN server.
  const canPeg = can(user?.permissions || {}, "inventory", "pegging");

  // P2 — Paginasi server-side untuk tab Rolls & Ledger (koleksi terpanas).
  const rollParams = useMemo(() => {
    const p = { location_view: 1 };   // FIX-1 — saringan lokasi kerja (bilah cakupan)
    if (selectedEntity && selectedEntity !== "all") p.owner_entity_id = selectedEntity;
    if (warehouseFilter !== "all") p.warehouse_id = warehouseFilter;
    if (lineFilter) p.line = lineFilter;              // FASE L — disaring di server
    if (checkFilter) p.check = checkFilter;           // UAT 24 Okt (P11.4) — belum MDQ / belum 4-point
    return p;
  }, [selectedEntity, warehouseFilter, lineFilter, checkFilter]);

  const rollsPaged = usePagedList("/inventory/rolls", {
    pageSize: 100, params: rollParams, search: searchQuery, live: LIVE_TOPICS_WMS.stock,
    enabled: tab === "rolls" && !pegOnly && rollView === "list",
  });

  const movementParams = useMemo(() => {
    const p = {};
    if (warehouseFilter !== "all") p.warehouse_id = warehouseFilter;
    if (movTypeFilter) p.movement_type = movTypeFilter;
    return p;
  }, [warehouseFilter, movTypeFilter]);

  const movementsPaged = usePagedList("/inventory/movements", {
    pageSize: 20, params: movementParams, search: searchQuery, live: LIVE_TOPICS_WMS.stock,
    enabled: tab === "ledger",
  });

  // FASE P6 — kolom Unduh CSV tab Buku Besar. Didefinisikan DI DALAM komponen karena
  // `LedgerTable` menerjemahkan product_id/warehouse_id menjadi nama lewat `balances`;
  // berkas unduhan harus memakai terjemahan yang SAMA, kalau tidak pengguna menerima
  // deretan id mentah yang tidak ada di layar.
  const movementCsvColumns = useMemo(() => [
    { key: "timestamp", header: "Waktu", type: "datetime" },
    { header: "Tipe", get: (m) => movTypeLabel(m.movement_type) },
    { header: "SKU", get: (m) => balances.find((b) => b.product_id === m.product_id)?.sku
      || m.sku || "" },
    { header: "Produk", get: (m) => balances.find((b) => b.product_id === m.product_id)?.product_name
      || "" },
    { header: "Gudang", get: (m) => balances.find((b) => b.warehouse_id === m.warehouse_id)?.warehouse_name
      || m.warehouse_name || "" },
    { header: "Batch/Lot/Roll",
      get: (m) => [m.batch, m.lot, m.roll_id].filter(Boolean).join(" · ") },
    // FASE U — dua satuan pada kartu mutasi. `qty_rolls` di mutasi adalah ROOT
    // (satu baris mutasi = satu roll bila `roll_id` terisi), jadi versi root helper.
    ...qtyDualRootCsvColumns({ measureHeader: "Jumlah" }),
    { header: "Dokumen", get: (m) => m.source_document_label || m.source_document || "" },
  ], [balances]);

  useEffect(() => { fetchBalances(); /* eslint-disable-next-line */ }, [selectedEntity]);

  // DS-T9 — `{quiet}` (sinyal seketika): tanpa spinner, gagal tidak menghapus; saldo sama → identitas tetap (tanpa render
  // ulang & tanpa muat ulang OpeningCostAlert yang ber-kunci `balances`).
  const loadTurn = useLoadTurn();
  const fetchBalances = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setLoading(true);
    try {
      const [b, pg] = await Promise.all([
        axios.get(`${API}/inventory/balances`, { params: ownerParams }),
        axios.get(`${API}/pegging/rolls`),
      ]);
      if (!turn.current()) return;
      const next = Array.isArray(b.data) ? b.data : [];
      setBalances((cur) => (turn.quiet && JSON.stringify(cur) === JSON.stringify(next) ? cur : next));
      // KN-D25 — server menandai daftar yang terpotong (X-Truncated/X-Total-Count).
      setBalancesTotal({ truncated: String(b.headers?.["x-truncated"] || "0") === "1",
                         total: Number(b.headers?.["x-total-count"] || 0) });
      setPeggedRolls(Array.isArray(pg.data) ? pg.data : []);
      if (!turn.quiet) setError("");   // diam: galat aksi (lepas pegging) yang sedang dibaca tidak dihapus
      axios.get(`${API}/inventory/low-stock-summary`, { params: { ...ownerParams, limit: 0 } })
        .then((r) => { if (turn.current()) setLowSummary(r.data || null); }).catch(() => { if (turn.current() && !turn.quiet) setLowSummary(null); });
    } catch (e) { if (turn.current() && !turn.quiet) setError(e.response?.data?.detail || "Gagal memuat data stok & inventori."); }
    finally { if (turn.end()) setLoading(false); }
  };
  useLive(LIVE_TOPICS_WMS.stock, (o) => fetchBalances(o));

  const handleRefresh = () => {
    fetchBalances();
    rollsPaged.refresh();
    movementsPaged.refresh();
  };

  const fetchHistory = async (productId) => {
    setHistLoading(true);
    try {
      const r = await axios.get(`${API}/history/${productId}`);
      setHistory(r.data);
    } catch { setHistory([]); }
    finally { setHistLoading(false); }
  };

  const handleRowClick = (row) => {
    if (selectedRow?.id === row.id) { setSelectedRow(null); setHistory([]); return; }
    setSelectedRow(row);
    fetchHistory(row.product_id);
  };

  const openStockForm = () => {
    setStockForm({ ...emptyForm, owner_entity_id: selectedEntity !== "all" ? selectedEntity : "" });
    setStockFormError("");
    setShowStockForm(true);
  };

  const handleAddInitialStock = async () => {
    // FIX-3a (B3b INP-10) — panjang diketik dengan koma desimal ("12,5") → dikirim sebagai teks, server mengurai.
    if (!stockForm.product_id || !stockForm.owner_entity_id || !stockForm.warehouse_id
        || !(parseDecimal(stockForm.quantity) > 0) || !stockForm.lot.trim()) {
      setStockFormError("Produk, pemilik (entitas), gudang, panjang, dan lot wajib diisi.");
      return;
    }
    setStockFormError("");
    setSubmitting(true);
    try {
      await axios.post(`${API}/inventory/initial-stock`, stockForm);
      setShowStockForm(false);
      setStockForm({ ...emptyForm });
      fetchBalances();
      rollsPaged.refresh();
      notifySuccess("Stok awal tersimpan", `Lot ${stockForm.lot} masuk sebagai roll baru.`);
    } catch (e) { setStockFormError(apiErrorText(e, "Gagal menambah stok awal.")); }
    finally { setSubmitting(false); }
  };

  // Pegging handlers (KN_15 soft hold). confirmPeg sengaja TIDAK menangkap error
  // agar PeggingModal bisa menampilkan pesan gagal (try/catch internal modal).
  const confirmPeg = async (customerId, note) => {
    if (!pegRoll) return;
    await axios.post(`${API}/inventory/rolls/${pegRoll.id}/earmark`, {
      ref_type: "customer", ref_id: customerId, note,
    });
    setPegRoll(null);
    await fetchBalances();
    rollsPaged.refresh();
  };

  const handleUnpeg = async (roll) => {
    setPegBusyId(roll.id);
    try {
      await axios.delete(`${API}/inventory/rolls/${roll.id}/earmark`);
      await fetchBalances();
      rollsPaged.refresh();
      setError("");
      notifySuccess("Pegging dilepas", `Roll ${roll.roll_no || "ini"} kembali tersedia untuk semua pesanan.`);
    } catch (e) { setError(apiErrorText(e, "Gagal melepas pegging roll.")); }
    finally { setPegBusyId(null); }
  };

  const matchesSearch = (...fields) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return fields.some(f => f?.toLowerCase().includes(q));
  };

  const filteredBalances = balances
    .filter(b => warehouseFilter === "all" || b.warehouse_id === warehouseFilter)
    .filter(b => matchesSearch(b.sku, b.product_name, b.warehouse_name, b.warehouse_city, b.owner_entity_name));

  const peggedScoped = peggedRolls.filter(r => selectedEntity === "all" || r.owner_entity_id === selectedEntity);
  // pegOnly → filter client-side pada daftar roll ter-pegging (kecil, dari /pegging/rolls).
  // else → hasil server-side paginasi (rollsPaged) yang sudah difilter warehouse + q.
  const filteredPegged = peggedScoped
    .filter(r => warehouseFilter === "all" || r.warehouse_id === warehouseFilter)
    .filter(r => matchesSearch(r.sku, r.product_name, r.warehouse_name, r.lot, r.roll_no, r.owner_entity_name));
  const rollsToShow = pegOnly ? filteredPegged : rollsPaged.items;
  const rollsLoading = pegOnly ? loading : rollsPaged.loading;

  // Summary cards
  // UAT 24 Okt (audit UI 051) — total PER SATUAN: kg dan yard tidak pernah dijumlahkan jadi satu angka.
  const sumByUnit = (field) => filteredBalances.reduce((m, b) => {
    const u = b.base_unit || "meter";
    m[u] = (m[u] || 0) + (b[field] || 0);
    return m;
  }, {});
  const onHandByUnit   = sumByUnit("on_hand_qty");
  const availByUnit    = sumByUnit("available_qty");
  const reservedByUnit = sumByUnit("reserved_qty");
  // K-04 — kartu "Stok Rendah" = definisi tunggal server (produk, 0 < tersedia < 100, seluruh badan usaha; tidak ikut
  // saringan gudang/cari). Penanda baris "rendah" di tabel tetap per gudang. Cadangan bila server belum menjawab: "—".
  const lowCount      = lowSummary ? lowSummary.count : "—";

  const entityLabel = selectedEntity === "all"
    ? "Semua Entitas"
    : (entities.find(e => e.id === selectedEntity)?.short_name || "Entitas");

  return (
    <div data-testid="inventory-stock-view" className="flex flex-col gap-3">

      <ErrorNotice message={error} onRetry={fetchBalances} onDismiss={() => setError("")} testId="inventory-stock-error" />
      <OpeningCostAlert refreshKey={balances} />

      {balancesTotal.truncated && (
        <div data-testid="inventory-truncated-warning" className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-[11.5px] text-amber-800">
          Kartu ringkasan hanya menjumlahkan {balances.length.toLocaleString("id-ID")} dari {balancesTotal.total.toLocaleString("id-ID")} segmen stok
          — persempit dengan filter gudang/entitas untuk angka yang lengkap.
        </div>
      )}
      <InventorySummaryCards
        onHandByUnit={onHandByUnit}
        availByUnit={availByUnit}
        reservedByUnit={reservedByUnit}
        lowCount={lowCount}
        lowHint={lowSummary ? `produk · tersedia < ${formatQty(lowSummary.threshold)} · seluruh badan usaha` : ""}
        availHint={lowSummary?.available_label || ""}
      />

      {/* Owner context banner */}
      <div className="flex items-center gap-2 rounded-lg bg-[#EEF2FF] border border-[#E0E7FF] px-3 py-1.5" data-testid="inventory-owner-context">
        <Building2 size={13} className="text-[#4338CA]" />
        <span className="text-[11.5px] text-[#4338CA]">
          Konteks kepemilikan: <strong>{entityLabel}</strong>
          <span className="text-[#6B6B73] ml-1">— angka stok dihitung dari roll fisik. Pemesanan mengunci roll, bukan angka total.</span>
        </span>
      </div>

      {/* Search Bar — FIX-8: kotak cari baku (dulu isian buatan layar dengan tombol hapus tanpa label) */}
      <SearchInput testId="inventory-search-input" value={searchQuery} onChange={setSearchQuery}
        placeholder="Cari SKU, produk, gudang, lot, roll, pemilik..." />

      {/* Warehouse filter + tabs + actions */}
      <div className="flex flex-wrap items-center gap-2">
        {/* M25 (pemilik 16 Nov) — deret chip gudang bergulir mendatar → dropdown (pola UI: "dropdown untuk memilih"). */}
        <div className="w-full sm:w-64" data-testid="inventory-warehouse-filters">
          <KNSelect data-testid="inventory-warehouse-select" value={warehouseFilter} onValueChange={setWarehouseFilter}
            aria-label="Saring gudang" searchable={warehouses.length > 8}
            options={[{ value: "all", label: `Semua gudang (${warehouses.length})` },
              ...warehouses.map((wh) => ({ value: wh.id, label: wh.name || wh.city || wh.code || "Gudang tanpa nama" }))]} />
        </div>
        {/* View tab toggle */}
        <div className="ml-auto flex items-center gap-1 rounded-lg border border-[#E5E5EA] p-0.5 bg-white">
          <button onClick={() => setTab("balances")} data-testid="inventory-tab-balances"
            className={`flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-all ${tab === "balances" ? "bg-[#007AFF] text-white" : "text-[#6B6B73]"}`}>
            <BarChart2 size={11} /> Stok
          </button>
          <button onClick={() => setTab("rolls")} data-testid="inventory-tab-rolls"
            className={`flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-all ${tab === "rolls" ? "bg-[#007AFF] text-white" : "text-[#6B6B73]"}`}>
            <Layers size={11} /> Roll
          </button>
          <button onClick={() => setTab("ledger")} data-testid="inventory-tab-ledger"
            className={`flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition-all ${tab === "ledger" ? "bg-[#007AFF] text-white" : "text-[#6B6B73]"}`}>
            <History size={11} /> Mutasi
          </button>
        </div>
        <button onClick={handleRefresh} data-testid="inventory-refresh" className="p-1.5 rounded-lg border border-[#E5E5EA] text-[#6B6B73] hover:bg-[#FAFBFC]">
          <RefreshCw size={13} />
        </button>
        {/* PR-T5 — izin yang memang diperiksa `POST /inventory/initial-stock` (dulu `inventory.create`, tidak diperiksa server). */}
        {can(user?.permissions || {}, "product", "create") && (
          <button onClick={openStockForm} data-testid="add-stock-button"
            className="primary-button flex items-center gap-1.5 !px-3 !py-1.5 !text-[12px]">
            <Plus size={12} /> Tambah Stok
          </button>
        )}
      </div>

      {/* FASE L — penyaring lini (tab Roll). Ditaruh di atas bilah pegging supaya
          urutan penyaringnya sama dengan cara orang gudang berpikir: lini → peg. */}
      {tab === "rolls" && (
        <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="inventory-rolls"
                    allowed={user?.allowed_line_codes} testId="rolls-line-filter" />
      )}

      {/* Pegging filter bar — hanya saat tab Rolls */}
      {tab === "rolls" && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-[#FBF7FF] border border-[#EFE3FB] px-3 py-1.5" data-testid="rolls-pegging-bar">
          <span className="flex items-center gap-1.5 text-[11.5px] text-[#6B219A]">
            <Anchor size={13} className="text-[#6B219A]" />
            <strong className="tabular-nums" data-testid="pegging-count">{peggedScoped.length}</strong> roll dipatok (ditahan lunak)
            <span className="text-[#9A6BC0]">— roll yang di-peg dikecualikan dari alokasi customer lain.</span>
          </span>
          <button
            data-testid="pegging-only-toggle"
            onClick={() => setPegOnly(v => !v)}
            className={`rounded-full px-3 py-1 text-[11px] font-semibold whitespace-nowrap transition-all ${pegOnly ? "bg-[#6B219A] text-white" : "bg-white border border-[#D6CCF0] text-[#6B219A] hover:bg-[#F6EDFF]"}`}>
            {pegOnly ? "Tampilkan Semua Roll" : "Hanya yang Di-peg"}
          </button>
        </div>
      )}

      {tab === "rolls" && !pegOnly && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-[#FAFBFC] border border-[#EFF0F2] px-3 py-1.5"
          data-testid="roll-check-filter-bar">
          <span className="text-[11px] font-semibold text-[#6B6B73]">Status cek</span>
          <div className="w-[230px]">
            <KNSelect data-testid="roll-check-filter" className="field !h-8 !text-[11.5px]"
              value={checkFilter} onValueChange={setCheckFilter} options={ROLL_CHECK_FILTERS} placeholder="Semua status cek" />
          </div>
          <SavedViewsMenu sv={rollSv} testId="roll-views" columns={rollView === "list" || pegOnly ? ROLL_OPTIONAL_COLUMNS : []}
            hidden={hiddenCols} onColumnsChange={setHiddenCols} shareRoles={ROLE_OPTIONS} shareEntities={shareEntities} />
          {/* Integrasi FIX-5 × FIX-8 — saklar tampilan memakai FilterChips baku (dulu tombol primary/secondary buatan
              sendiri, G-UI page_tabs); jumlah tidak tampil "0 roll" selama memuat (UI-50). */}
          <FilterChips className="ml-auto" ariaLabel="Tampilan roll" testId="roll-view-toggle" chipTestId={(k) => `roll-view-${k}`}
            value={rollView} onChange={chooseRollView} options={[{ key: "group", label: "Kelompok" }, { key: "list", label: "Daftar" }]} />
          {rollView === "list" && <span className="text-[11px] text-[#8E8E93]" data-testid="roll-check-total">{rollsPaged.loading && !rollsPaged.total ? "Memuat…" : `${rollsPaged.total || 0} roll`}</span>}
        </div>
      )}

      {/* Penyaring jenis mutasi — hanya saat tab Mutasi (US11: temukan pengambilan bahan sample) */}
      {tab === "ledger" && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-[#FAFBFC] border border-[#EFF0F2] px-3 py-1.5"
          data-testid="ledger-filter-bar">
          <span className="text-[11px] font-semibold text-[#6B6B73]">Jenis mutasi</span>
          <div className="w-[240px]">
            <KNSelect data-testid="ledger-type-filter" className="field !h-8 !text-[11.5px]"
              value={movTypeFilter} onValueChange={setMovTypeFilter}
              options={MOV_TYPE_OPTIONS} placeholder="Semua jenis mutasi" />
          </div>
          <button type="button" data-testid="ledger-quick-sample"
            onClick={() => setMovTypeFilter(movTypeFilter === "sample_issue" ? "" : "sample_issue")}
            className={`rounded-full px-3 py-1 text-[11px] font-semibold whitespace-nowrap transition-all ${movTypeFilter === "sample_issue" ? "bg-[#8C4A00] text-white" : "bg-white border border-[#EBD9BF] text-[#8C4A00] hover:bg-[#FFF6E5]"}`}>
            Ambil Bahan Sample (R&D)
          </button>
          {movTypeFilter && (
            <button type="button" data-testid="ledger-type-reset" onClick={() => setMovTypeFilter("")}
              className="text-[11px] font-semibold text-[#0058CC] hover:underline">
              Tampilkan semua
            </button>
          )}
          <span className="ml-auto text-[11px] text-[#8E8E93]" data-testid="ledger-total">
            {movementsPaged.total || 0} mutasi
          </span>
        </div>
      )}

      {/* FASE P5 — form stok awal jadi POP-UP: tabel stok di belakang tetap terlihat.
          Dulu kartunya menyelip di tengah halaman & mendorong tabel ke bawah. */}
      <FormModal
        open={showStockForm}
        onClose={() => { setShowStockForm(false); setStockFormError(""); }}
        title="Tambah Stok Awal (Roll)"
        subtitle="Catat roll yang sudah ada di gudang tanpa lewat pesanan pembelian"
        icon={PackagePlus}
        size="lg"
        testId="stock-form"
        onSubmit={handleAddInitialStock}
        submitLabel="Simpan Roll"
        submitTestId="submit-stock-button"
        cancelTestId="close-stock-form"
        busy={submitting}
        error={stockFormError}
      >
        <InitialStockForm
          variant="modal"
          stockForm={stockForm}
          setStockForm={setStockForm}
          products={products}
          warehouses={warehouses}
          entities={entities}
          submitting={submitting}
          onSubmit={handleAddInitialStock}
          onClose={() => { setShowStockForm(false); setStockFormError(""); }}
        />
      </FormModal>

      {/* MAIN CONTENT — 2 panel */}
      <div className={`grid grid-cols-1 gap-3 ${selectedRow && tab === "balances" ? "lg:grid-cols-[1fr_300px]" : ""}`}>
        {tab === "balances" && (
          <div className="flex flex-col gap-2">
            <div className="kn-list-toolbar justify-end">
              <ExportMenu dataset="inventory_balances" label="saldo-stok" locationView testId="balances-export"
                filters={[warehouseFilter !== "all" && ["warehouse_id", "eq", warehouseFilter]]} search={searchQuery} />
            </div>
            <BalancesTable
              loading={loading}
              error={balances.length ? null : error || null}
              onRetry={fetchBalances}
              filtered={warehouseFilter !== "all" || Boolean(searchQuery.trim())}
              onReset={() => { setWarehouseFilter("all"); setSearchQuery(""); }}
              rows={filteredBalances}
              selectedRow={selectedRow}
              onRowClick={handleRowClick}
            />
          </div>
        )}

        {tab === "rolls" && !pegOnly && rollView === "group" && (
          <RollGroupView params={rollParams} search={searchQuery} />
        )}

        {tab === "rolls" && (pegOnly || rollView === "list") && (
          <div className="flex flex-col gap-2">
            <RollsTable
              loading={rollsLoading}
              rolls={rollsToShow}
              hidden={hiddenCols}
              error={pegOnly ? null : rollsPaged.error || null}
              onRetry={() => rollsPaged.refresh()}
              filtered={!pegOnly && (warehouseFilter !== "all" || Boolean(lineFilter) || Boolean(checkFilter) || Boolean(searchQuery.trim()))}
              onReset={() => { setWarehouseFilter("all"); setLineFilter(""); setCheckFilter(""); setSearchQuery(""); }}
              canPeg={canPeg}
              onPeg={setPegRoll}
              onUnpeg={handleUnpeg}
              busyRollId={pegBusyId} freshIds={pegOnly ? null : rollsPaged.freshIds}
              onChanged={() => rollsPaged.refresh()}
            />
            {!pegOnly && (
              <PaginationBar
                testId="rolls-pager"
                label="roll"
                page={rollsPaged.page}
                pageSize={rollsPaged.pageSize}
                total={rollsPaged.total}
                hasMore={rollsPaged.hasMore}
                loading={rollsPaged.loading}
                onPrev={rollsPaged.prev}
                onNext={rollsPaged.next}
                onFirst={() => rollsPaged.setPage(1)}
                onLast={() => rollsPaged.setPage(rollsPaged.totalPages)}
                onPageSize={rollsPaged.setPageSize}
                exportConfig={{ columns: ROLL_CSV_COLUMNS, rows: rollsPaged.items,
                  fetchAll: rollsPaged.fetchAll, filename: "roll-persediaan" }}
                exportSpec={{ dataset: "inventory_rolls", label: "roll-persediaan", locationView: true, search: searchQuery,
                  filters: [warehouseFilter !== "all" && ["warehouse_id", "eq", warehouseFilter],
                    lineFilter && ["line_code", "eq", lineFilter]],
                  unsupported: checkFilter ? "Saringan cek MDQ/4-point belum bisa diikuti berkas Excel — kosongkan saringan itu atau pakai CSV." : "" }}
              />
            )}
          </div>
        )}

        {tab === "ledger" && (
          <div className="flex flex-col gap-2">
            <LedgerTable movements={movementsPaged.items} balances={balances} loading={movementsPaged.loading} freshIds={movementsPaged.freshIds} />
            <PaginationBar
              testId="ledger-pager"
              label="pergerakan"
              page={movementsPaged.page}
              pageSize={movementsPaged.pageSize}
              total={movementsPaged.total}
              hasMore={movementsPaged.hasMore}
              loading={movementsPaged.loading}
              onPrev={movementsPaged.prev}
              onNext={movementsPaged.next}
              onPageSize={movementsPaged.setPageSize}
              exportConfig={{ columns: movementCsvColumns, rows: movementsPaged.items,
                fetchAll: movementsPaged.fetchAll, filename: "mutasi-persediaan" }}
              exportSpec={{ dataset: "inventory_movements", label: "mutasi-persediaan", search: searchQuery,
                filters: [warehouseFilter !== "all" && ["warehouse_id", "eq", warehouseFilter],
                  movTypeFilter && ["movement_type", "eq", movTypeFilter]], sort: [{ key: "timestamp", dir: "desc" }] }}
            />
          </div>
        )}

        {selectedRow && tab === "balances" && (
          <ProductHistoryPanel
            selectedRow={selectedRow}
            history={history}
            histLoading={histLoading}
            onClose={() => { setSelectedRow(null); setHistory([]); }}
          />
        )}
      </div>

      {/* Empty-state hints */}
      {!loading && tab === "balances" && filteredBalances.length === 0 && searchQuery ? (
        <p data-testid="inventory-no-results" className="text-center text-[12px] text-[#6B6B73] py-2">
          Tidak ada hasil untuk "{searchQuery}"
        </p>
      ) : null}

      {!loading && tab === "rolls" && pegOnly && peggedScoped.length === 0 ? (
        <p data-testid="pegging-empty" className="text-center text-[12px] text-[#6B6B73] py-2">
          Belum ada roll yang di-pegging untuk {entityLabel}.
        </p>
      ) : null}

      <WarehouseStructure warehouses={warehouses} loading={loading} />

      {/* Pegging modal */}
      {pegRoll && (
        <PeggingModal
          roll={pegRoll}
          customers={customers}
          onCancel={() => setPegRoll(null)}
          onConfirm={confirmPeg}
        />
      )}
    </div>
  );
}
