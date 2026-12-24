/**
 * InventoryStockView — WMS Stock Tab (Roll-as-SSOT, Fase 0.5 + Pegging Sub-fase 1.7)
 * - Balances (proyeksi) per product × warehouse × OWNER
 * - Rolls tab: daftar roll fisik (SSOT) + Pegging/Earmark (soft hold ke customer, KN_15)
 * - Owner filter mengikuti Entity Switcher global (selectedEntity)
 * - Mutasi = Laporan Mutasi (ADAPTASI P2: `MovementReport`) · baris saldo = jendela Kartu Stok (`StockCardPanel`)
 * - initial-stock (roll) form
 *
 * Sub-components live in ./inventory/ (kept under file-size limits per KN_02).
 */
import Button, { IconButton } from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import PageTabs from "../../components/PageTabs";
import SearchInput from "../../components/SearchInput";
import { useState, useMemo } from "react";
import useFocusDoc from "../../hooks/useFocusDoc";
import RollJourneyPopup from "./RollJourneyPopup";
import { Plus, RefreshCw, PackagePlus } from "lucide-react";
import { parseDecimal } from "../../utils/decimalInput";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import FormModal from "../../components/FormModal";
import LineFilter from "../../components/LineFilter";   // FASE L
import { formatQty } from "./inventory/inventoryConstants";
import InventorySummaryCards from "./inventory/InventorySummaryCards";
import InitialStockForm from "./inventory/InitialStockForm";
import OpeningCostAlert from "./inventory/OpeningCostAlert";
import BalancesTable from "./inventory/BalancesTable";
import RollsTable, { ROLL_OPTIONAL_COLUMNS } from "./inventory/RollsTable";
import RollGroupView from "./inventory/RollGroupView";   // FIX-5 — roll dikelompokkan Produk › Lot › Lokasi
// ADAPTASI P2 — tab Mutasi = Laporan Mutasi; panel baris saldo = Kartu Stok (menggantikan LedgerTable & ProductHistoryPanel).
import MovementReport from "./inventory/MovementReport";
import StockCardPanel from "./inventory/StockCardPanel";
import WarehouseStructure from "./inventory/WarehouseStructure";
import { PeggingModal } from "../../components/PeggingModal";
import KNSelect from "../../components/KNSelect";
import { ROLL_CHECK_FILTERS } from "../../components/RollCheckChips";
import ErrorNotice from "../../components/ErrorNotice";
import PaginationBar from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import SavedViewsMenu from "../../components/SavedViewsMenu";   // FIX-8 (K-B4-12) — tampilan tersimpan
import useSavedViews from "../../hooks/useSavedViews";
import { ROLE_OPTIONS } from "../../config/roles";
import { entityOptions } from "../../utils/entityLabel";
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";   // DS-T9 — data seketika
import SaringanRoll, { useSaringanRoll } from "./inventory/SaringanRoll";
import useStockBalances from "./inventory/useStockBalances";   // ulasan akhir B3 — saldo/peg + muat ulang per tab
import { useEntityScope } from "../../context/EntityScopeContext";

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

export default function InventoryStockView({ warehouses = [], products = [], entities = [], customers = [], selectedEntity = "all", user,
  focusDoc = null, onClearFocus }) {
  const { lingkupGudang } = useEntityScope() || {};
  // ADAPTASI (tinjauan akhir I2) — tautan Koreksi Data Roll (`focus_type` "inventory_roll", id = roll) → Jejak Barang
  // roll itu (tempat Ubah data & riwayat koreksinya).
  const [rollFokus, setRollFokus] = useState("");
  useFocusDoc(focusDoc, "inventory_roll", (id) => { setRollFokus(id); }, onClearFocus);
  const [warehouseFilter, setWarehouseFilter] = useState("all");
  const [lineFilter, setLineFilter] = useState("");   // FASE L — penyaring lini roll
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedRow, setSelectedRow] = useState(null);
  const [showStockForm, setShowStockForm] = useState(false);
  // FASE P5 — galat form stok awal tampil DI DALAM pop-upnya (bukan `alert`).
  const [stockFormError, setStockFormError] = useState("");
  const [stockForm, setStockForm]     = useState({ ...emptyForm });
  const [submitting, setSubmitting]   = useState(false);
  const [tab, setTab]                 = useState("balances"); // balances | rolls | ledger (Laporan Mutasi)
  const [reportKey, setReportKey]     = useState(0);          // tombol muat ulang → Laporan Mutasi ikut dimuat ulang
  // Pegging (Sub-fase 1.7)
  const [pegRoll, setPegRoll]         = useState(null);   // roll yang sedang dibuka di modal
  const [pegBusyId, setPegBusyId]     = useState(null);   // roll yang sedang di-unpeg
  const [pegOnly, setPegOnly]         = useState(false);  // filter: hanya tampil roll yang di-peg
  const [checkFilter, setCheckFilter] = useState("");     // UAT 24 Okt (P11.4) — status cek MDQ / 4-point
  const saring = useSaringanRoll({ warehouseId: warehouseFilter === "all" ? "" : warehouseFilter, aktif: tab === "rolls" });   // G3-A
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
      peg_only: pegOnly, ...saring.nilai },
    sort: null, columns: hiddenCols, mode: rollView,
  };
  const rollSv = useSavedViews("wms.inventory_rolls", {
    state: rollViewState, base: BASE_ROLL_VIEW,
    apply: (st) => {
      const wh = st.filters.warehouse_id;
      // Gudang di luar daftar gudang pengguna (tampilan bersama dari PT/lokasi lain) diabaikan — tidak memperluas cakupan.
      setWarehouseFilter(wh && warehouses.some((w) => w.id === wh) ? wh : "all");
      setLineFilter(st.filters.line || ""); setCheckFilter(st.filters.check || ""); setPegOnly(Boolean(st.filters.peg_only));
      saring.ubah(Object.fromEntries(Object.keys(saring.nilai).map((k) => [k, st.filters[k] || ""])));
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
    return { ...p, ...saring.param };                 // G3-A — warna, grade, status, rak
  }, [selectedEntity, warehouseFilter, lineFilter, checkFilter, saring.param]);

  const { balances, balancesTotal, lowSummary, peggedRolls, loading, error, setError, fetchBalances } =
    useStockBalances({ ownerParams, selectedEntity, tab });
  const rollsPaged = usePagedList("/inventory/rolls", {
    pageSize: 20, params: rollParams, search: searchQuery, live: LIVE_TOPICS_WMS.stock, liveAnyEntity: true,
    enabled: tab === "rolls" && !pegOnly && rollView === "list",
  });

  const handleRefresh = () => {
    fetchBalances();
    rollsPaged.refresh();
    setReportKey((k) => k + 1);
  };

  // ADAPTASI P2 — klik baris saldo membuka Kartu Stok segmen itu (produk × gudang × PT pemilik); klik lagi menutup.
  const handleRowClick = (row) => setSelectedRow(selectedRow?.id === row.id ? null : row);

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

  const jumlah = tab === "balances" ? `${filteredBalances.length} baris stok`
    : tab === "rolls" && pegOnly ? `${formatQty(filteredPegged.length)} roll dipatok`
      : tab === "rolls" && rollView === "list" ? <span data-testid="roll-check-total">{rollsPaged.loading && !rollsPaged.total ? "Memuat…" : `${formatQty(rollsPaged.total || 0)} roll`}</span> : "";

  return (
    <div data-testid="inventory-stock-view" className="flex flex-col gap-3">

      <ErrorNotice message={error} onRetry={fetchBalances} onDismiss={() => setError("")} testId="inventory-stock-error" />
      {!lingkupGudang && <OpeningCostAlert refreshKey={balances} />}   {/* G3-A — HPP bukan urusan orang gudang */}

      {balancesTotal.truncated && (
        <div data-testid="inventory-truncated-warning" className="rounded-lg bg-kn-warning-soft px-3 py-1.5 text-fs-12 text-kn-warning-text">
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

      {/* Tiga isi berbeda = tab; saringan = dropdown di satu bilah (rancangan Des 2026). PT aktif sudah tertulis di bilah atas. */}
      <PageTabs testId="inventory-tabs" value={tab} onChange={setTab} ariaLabel="Isi layar stok" tabs={[
        { key: "balances", label: "Saldo", testId: "inventory-tab-balances" },
        { key: "rolls", label: "Roll", testId: "inventory-tab-rolls" },
        { key: "ledger", label: "Mutasi", testId: "inventory-tab-ledger" },
      ]} />

      <ListToolbar testId="inventory-toolbar" count={jumlah}
        actions={(
          <>
            <HelpTip testId="inventory-help" text="Angka stok dihitung dari roll fisik; pemesanan mengunci roll, bukan angka total. Roll yang dipatok untuk satu pelanggan tidak ikut dialokasikan ke pelanggan lain." />
            <IconButton icon={RefreshCw} label="Muat ulang" onClick={handleRefresh} testId="inventory-refresh" />
            {tab === "balances" && (
              <ExportMenu dataset="inventory_balances" label="saldo-stok" locationView testId="balances-export"
                filters={[warehouseFilter !== "all" && ["warehouse_id", "eq", warehouseFilter]]} search={searchQuery} />
            )}
            {tab === "rolls" && !pegOnly && (
              <SavedViewsMenu sv={rollSv} testId="roll-views" columns={rollView === "list" ? ROLL_OPTIONAL_COLUMNS : []}
                hidden={hiddenCols} onColumnsChange={setHiddenCols} shareRoles={ROLE_OPTIONS} shareEntities={shareEntities} />
            )}
            {/* PR-T5 — izin yang memang diperiksa `POST /inventory/initial-stock`. */}
            {can(user?.permissions || {}, "product", "create") && (
              <Button jenis="utama" icon={Plus} onClick={openStockForm} testId="add-stock-button">Tambah stok</Button>
            )}
          </>
        )}>
        <SearchInput testId="inventory-search-input" value={searchQuery} onChange={setSearchQuery}
          placeholder={tab === "ledger" ? "Cari nomor roll, dokumen, atau lot" : "Cari SKU, produk, lot, atau nomor roll"} />
        {/* M25 (pemilik 16 Nov) — gudang dipilih lewat dropdown. */}
        <span data-testid="inventory-warehouse-filters">
          <KNSelect data-testid="inventory-warehouse-select" className="field w-auto" value={warehouseFilter} onValueChange={setWarehouseFilter}
            aria-label="Saring gudang" searchable={warehouses.length > 8}
            options={[{ value: "all", label: "Semua gudang" },
              ...warehouses.map((wh) => ({ value: wh.id, label: wh.name || wh.city || wh.code || "Gudang tanpa nama" }))]} />
        </span>
        {tab === "rolls" && (
          <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="inventory-rolls"
                      allowed={user?.allowed_line_codes} testId="rolls-line-filter" />
        )}
        {tab === "rolls" && !pegOnly && (
          <KNSelect data-testid="roll-check-filter" aria-label="Status cek" className="field w-auto"
            value={checkFilter} onValueChange={setCheckFilter} options={ROLL_CHECK_FILTERS} placeholder="Semua status cek" />
        )}
        {tab === "rolls" && !pegOnly && <SaringanRoll saring={saring} testId="roll-saring" />}
        {tab === "rolls" && (
          <FilterSelect testId="roll-tampilan" ariaLabel="Tampilan roll" value={pegOnly ? "pegged" : rollView}
            onChange={(v) => { setPegOnly(v === "pegged"); if (v !== "pegged") chooseRollView(v); }}
            options={[{ key: "list", label: "Semua roll" }, { key: "group", label: "Dikelompokkan per produk" },
              { key: "pegged", label: "Hanya yang dipatok", count: peggedScoped.length }]} />
        )}
      </ListToolbar>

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

      <div className="grid grid-cols-1 gap-3">
        {tab === "balances" && (
          <div className="min-w-0">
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
          <div className="min-w-0">
            <RollsTable
              loading={rollsLoading}
              rolls={rollsToShow}
              hidden={hiddenCols}
              error={pegOnly ? null : rollsPaged.error || null}
              onRetry={() => rollsPaged.refresh()}
              filtered={!pegOnly && (warehouseFilter !== "all" || Boolean(lineFilter) || Boolean(checkFilter) || saring.aktif || Boolean(searchQuery.trim()))}
              onReset={() => { setWarehouseFilter("all"); setLineFilter(""); setCheckFilter(""); setSearchQuery(""); saring.kosongkan(); }}
              canPeg={canPeg}
              onPeg={setPegRoll}
              onUnpeg={handleUnpeg}
              busyRollId={pegBusyId} freshIds={pegOnly ? null : rollsPaged.freshIds}
              onChanged={() => rollsPaged.refresh()}
              footer={pegOnly ? null : (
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
                    unsupported: checkFilter || saring.aktif ? "Saringan warna, grade, status, rak, dan status cek belum bisa diikuti berkas Excel. Kosongkan saringan itu atau pakai CSV." : "" }}
                />
              )}
            />
          </div>
        )}

        {/* ADAPTASI P2 — Laporan Mutasi: saringan periode/produk/lot/arah/jenis, ringkasan + kartu stok, rincian berhalaman.
            US11 (cari pengambilan bahan sample) = pilih jenis "Ambil Bahan Sample (R&D)" di saringan jenis. */}
        {tab === "ledger" && (
          <MovementReport warehouseId={warehouseFilter === "all" ? "" : warehouseFilter} search={searchQuery}
            products={products} perms={user?.permissions || {}} refreshKey={reportKey} />
        )}

        {selectedRow && tab === "balances" && (
          <DetailModal onClose={() => setSelectedRow(null)} size="md" label="Kartu stok" testId="stock-card">
          <StockCardPanel key={selectedRow.id} balance={selectedRow} productId={selectedRow.product_id}
            sku={selectedRow.sku} productName={selectedRow.product_name} warehouseId={selectedRow.warehouse_id}
            warehouseName={selectedRow.warehouse_name} entityId={selectedRow.owner_entity_id}
            perms={user?.permissions || {}} onClose={() => setSelectedRow(null)} />
          </DetailModal>
        )}
      </div>

      <WarehouseStructure warehouses={warehouses} loading={loading} />

      {rollFokus && <RollJourneyPopup rollId={rollFokus} onClose={() => setRollFokus("")} />}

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
