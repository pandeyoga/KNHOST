import { useState } from "react";
import { can } from "../../config/roles";
import { ArrowLeftRight, Boxes, PackageCheck, Truck } from "lucide-react";
import { formatQty } from "../../utils/formatters";
import { sebutPtLain } from "../../utils/ptLain";
// FASE E-7 (E7d) — isyarat "tersedia di badan usaha lain" tidak boleh berakhir buntu:
// dari baris inilah permintaan internal diajukan (dulu: WhatsApp ke rekan PT lain).
import InternalRequestCreateModal from "../internal_requests/InternalRequestCreateModal";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import LencanaStok from "../../components/LencanaStok";
import SaringanPt from "../../components/SaringanPt";
import { notifySuccess } from "../../utils/feedback";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import { useRingkas } from "../../hooks/useRingkas";
import ErrorNotice from "../../components/ErrorNotice";
import StockFigures from "../../components/StockFigures";
import { useEntityScope } from "../../context/EntityScopeContext";

// Audit UI 057 — { kg: 120, yard: 1500 } → "120 kg · 1.500 yard" (nilai negatif ikut tampil; ATP bisa minus).
const formatUnitTotals = (byUnit) => {
  const parts = Object.entries(byUnit || {})
    .filter(([, q]) => Math.abs(Number(q) || 0) > 0.0001)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([u, q]) => `${formatQty(q)} ${u}`);
  return parts.length ? parts.join(" · ") : "0";
};

// FIX-2 (B1b UI-45, K-B1-03/K-B1-12) — angka kolom & KPI = cakupan yang tertulis di "Konteks" (PT aktif / PT terpilih);
// total GRUP hanya baris kedua berlabel "Total grup (semua PT)". Dulu (W2-REQ-04) peran non-lintas-PT melihat angka
// GRUP sebagai angka utama dengan label "Konteks: <PT>" (387.487,6 kg vs 60.996,16 kg untuk PT yang sama).
const pv = (row, k) => Number(row[`total_${k}`] || 0);
const grp = (row, k) => (row.global_total ? Number(row.global_total[k] || 0) : Number(row[`total_${k}`] || 0));

/**
 * Inventory Status Board (Sub-fase 1.4 — ATP & Fulfillment Modes, KN_16).
 * Ringkasan per produk: on_hand / available / reserved / incoming / ATP,
 * breakdown per entitas pemilik & gudang, plus indikator peluang inter-entitas.
 */
// T-41 — di menu gudang bawaannya barang yang ada di gudang itu (ada fisik, dipesan, atau akan datang); layar lain: semua barang.
const TAB_GUDANG = new Set(["ada", "tertahan", "", "kosong", "short", "incoming"]);
const TAB_LAIN = new Set(["", "empty", "empty_global", "short", "incoming", "interco"]);
// G5-D — aturan tiap tab dan hitungannya ada di server (`services/papan_stok.py`), satu untuk komputer dan HP. FIX-2 (B1 UI-40):
// "Habis" menyebut cakupannya.
const STOCK_TABS = [
  { key: "ada", label: "Ada di gudang" },
  { key: "tertahan", label: "Tertahan" },
  { key: "", label: "Semua barang" },
  { key: "kosong", label: "Kosong di gudang" },
  { key: "empty", label: "Habis di cakupan saya" },
  { key: "empty_global", label: "Habis di semua PT" },
  { key: "short", label: "Kurang untuk dijanjikan" },
  { key: "incoming", label: "Ada barang akan datang" },
  { key: "interco", label: "Ada di PT lain" },
];

const KOLOM_UNDUH = [
  { key: "product_name", header: "Produk" }, { key: "sku", header: "SKU" }, { key: "unit", header: "Satuan" },
  { header: "Stok Fisik", type: "num", get: (r) => pv(r, "on_hand") }, { header: "Tersedia", type: "num", get: (r) => pv(r, "available") },
  { header: "Dipesan", type: "num", get: (r) => pv(r, "reserved") }, { header: "Barang Masuk", type: "num", get: (r) => pv(r, "incoming") },
  { header: "ATP", type: "num", get: (r) => pv(r, "atp") }, { header: "Tersedia (semua PT)", type: "num", get: (r) => grp(r, "available") },
];

/** PT yang punya barangnya, atau yang barangnya akan datang. */
const pemilik = (r) => (r.by_entity || []).filter((e) => e.on_hand > 0 || e.incoming > 0 || e.reserved > 0).map((e) => e.entity_name).join(", ");
const KOLOM_UNDUH_GUDANG = [...KOLOM_UNDUH.slice(0, -1),
  { header: "Pemilik", get: (r) => pemilik(r) }];

const RUMUS = "Siap dijanjikan = tersedia + barang akan datang (PO terbuka, roll menuju gudang, antar-PT yang dikonfirmasi) dikurangi "
  + "pesanan yang masih menunggu stok. Stok fisik = tersedia + cadangan makloon + dipesan + dialokasikan + tertahan (karantina, QC, blokir, proses). "
  + "Angka memakai satuan dasar barangnya.";
// UAT 24 Okt (audit UI tahap 2) — angka negatif merah, nol abu.
const nadaJanji = (v) => (Number(v) < 0 ? "text-kn-danger-text" : Number(v) === 0 ? "text-kn-text-2" : "");
const redup = (v) => (Number(v) === 0 ? "text-kn-text-2" : "");
const Angka = ({ v, className = "" }) => <span className={`${redup(v)} ${className}`.trim()}>{formatQty(v)}</span>;

export default function InventoryStatusBoard({ currentUser, selectedEntity = "all", entities = [] }) {
  const [search, setSearch] = useState("");
  // T-41 — "Semua PT" di menu gudang: isinya sudah barang semua PT, jadi PT pemiliknya yang disebut, bukan "ada di PT lain".
  const { menuGudang, lingkupGudang } = useEntityScope() || {};
  const diGudang = Boolean(menuGudang || lingkupGudang);
  const gabungan = selectedEntity === "all" && diGudang;
  const bawaan = diGudang ? "ada" : "";
  const [stockTab, setStockTab] = useState(bawaan);
  const [terbuka, setTerbuka] = useState(null);
  // E7d — permintaan internal dari baris papan stok (produk sudah jelas).
  const [requestFor, setRequestFor] = useState(null);   // { product_id, qty }
  // FASE E-8 (E8.8) — "Minta dari PT lain" dinyalakan izin `internal_request.create`
  // (sales mengajukan · Admin Sales menindak), bukan daftar peran yang harus disunting
  // setiap kali ada peran baru.
  const bolehMinta = can(currentUser?.permissions || {}, "internal_request", "create");
  const canRequest = bolehMinta && selectedEntity && selectedEntity !== "all";

  const pt = selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {};
  const daftar = usePagedList("/inventory/status-board", { pageSize: 25, search,
    params: { ...pt, ...(stockTab ? { tab: stockTab } : {}) } });
  const { items: rows, loading, error } = daftar;
  const semua = useRingkas("/inventory/status-board", pt, "Jumlah di kartu dan saringan tidak bisa dimuat.");
  const ringkas = semua.ringkas || {};
  const hitungan = (k) => (semua.ringkas ? ringkas.tab?.[k] || 0 : "…");   // "…" = masih dihitung, bukan nol
  const cakupan = selectedEntity !== "all" ? (entities.find((e) => e.id === selectedEntity)?.short_name || "PT ini") : gabungan ? "" : "semua PT";
  // UAT 24 Okt (audit UI 057) — total PER SATUAN (kg & yard tidak dijumlahkan jadi satu angka tanpa satuan).
  const total = (byUnit) => (semua.ringkas ? formatUnitTotals(byUnit) : "…");
  const kartu = (k) => ({ onClick: () => setStockTab(stockTab === k ? bawaan : k), active: k !== bawaan && stockTab === k });

  const kolom = [
    { key: "product_name", header: "Barang", mobile: "title", lebar: 330,
      render: (r) => <span title={r.product_name}><b>{r.product_name}</b></span> },
    { key: "sku", header: "SKU", mobile: "subtitle", lebar: 145, render: (r) => <span className="text-kn-text-2">{r.sku}</span> },
    { key: "available", header: "Tersedia", align: "right", priority: 2, render: (r) => <span data-testid={`isb-available-${r.product_id}`}><Angka v={pv(r, "available")} /></span> },
    ...(gabungan ? [] : [{ key: "available_all", header: "Tersedia semua PT", align: "right", mobileLabel: "Semua PT", priority: 4, render: (r) => <Angka v={grp(r, "available")} /> }]),
    { key: "reserved", header: "Dipesan", align: "right", mobile: "hidden", render: (r) => <Angka v={pv(r, "reserved")} /> },
    { key: "incoming", header: "Akan datang", align: "right", priority: 3, render: (r) => <Angka v={pv(r, "incoming")} /> },
    { key: "on_hand", header: "Stok fisik", align: "right", mobile: "hidden", render: (r) => <Angka v={pv(r, "on_hand")} /> },
    { key: "atp", header: "Siap dijanjikan", align: "right", mobile: "amount",
      render: (r) => <b className={nadaJanji(pv(r, "atp"))}>{formatQty(pv(r, "atp"))}<span className="ml-1 font-normal text-kn-text-2" data-testid={`isb-unit-${r.product_id}`}>{r.unit || "meter"}</span></b> },
    gabungan ? { key: "pemilik", header: "Pemilik", priority: 2, mobileWrap: true,
      render: (r) => pemilik(r) || null } : { key: "interco", header: "PT lain", mobile: "hidden", render: (r) => (r.has_intercompany_opportunity ? (
      // FASE E-0/E-5 (E5.1) — isyarat "tersedia di badan usaha lain" TANPA membocorkan rincian gudang PT lain (keputusan pemilik #1).
      <span data-testid={`status-board-interco-${r.product_id}`} className="inline-flex items-center gap-1 text-kn-action"
        title={`Bisa diminta dari ${sebutPtLain(r)}`}>
        <ArrowLeftRight size={12} aria-hidden="true" />
        {formatQty(r.other_entities_available)}
      </span>) : null) },
    ...(diGudang ? [{ key: "status", header: "Status", mobile: "badge", render: (r) => <LencanaStok keadaan={r.state} testId="isb-status" /> }] : []),
  ];

  return (
    <div data-testid="inventory-status-board-view" className="space-y-3">
      {/* Fase 4 · R3 (L-08) — KPI = MetricRow baku; klik = menyaring daftar di bawahnya. */}
      <MetricRow testId="status-board-metrics" items={[
        { icon: Boxes, label: diGudang ? "Barang di gudang" : "Barang", value: hitungan(bawaan), testId: "sb-metric-products", ...kartu(bawaan) },
        { icon: Truck, label: "Akan datang", value: total(ringkas.incoming), testId: "sb-metric-incoming", ...kartu("incoming"),
          hint: semua.ringkas ? `${hitungan("incoming")} barang` : undefined },
        { icon: PackageCheck, label: cakupan ? `Siap dijanjikan, ${cakupan}` : "Siap dijanjikan", value: total(ringkas.atp), testId: "sb-metric-atp", ...kartu("short"),
          hint: [semua.ringkas ? `${hitungan("short")} barang kurang` : "", ringkas.atp_grup && !gabungan ? `semua PT ${formatUnitTotals(ringkas.atp_grup)}` : ""].filter(Boolean).join(" · ") || undefined },
        ...(gabungan ? [] : [{ icon: ArrowLeftRight, label: "Ada di PT lain", value: hitungan("interco"), testId: "sb-metric-interco", ...kartu("interco") }]),
      ]} />
      <ErrorNotice message={semua.galat} onRetry={() => semua.muat(true)} onDismiss={semua.tutupGalat} testId="status-board-summary-error" />

      <ListToolbar testId="status-board-bilah" count={loading && !daftar.total ? "Memuat…" : `${formatQty(daftar.total || 0)} barang`}
        actions={<HelpTip testId="status-board-formula" text={RUMUS} />}>
        <SearchInput value={search} onChange={setSearch} testId="status-board-search" placeholder="Cari SKU atau nama barang" />
        <SaringanPt />
        <FilterSelect testId="status-board-tabs" ariaLabel="Keadaan stok" value={stockTab} onChange={setStockTab}
          options={STOCK_TABS.filter((t) => (diGudang ? TAB_GUDANG : TAB_LAIN).has(t.key)).map((t) => ({ ...t, count: hitungan(t.key) }))} />
      </ListToolbar>

      <ResponsiveTable testId="status-board-table" columns={kolom} rows={rows} rowKey="product_id" what="barang"
        rowTestId={(r) => `status-board-row-${r.product_id}`} cardFields={3}
        loading={loading} error={error || null} onRetry={daftar.refresh} filtered={Boolean(search.trim() || stockTab !== bawaan)}
        onReset={() => { setSearch(""); setStockTab(bawaan); }} empty={diGudang ? "Belum ada barang di gudang ini." : "Tidak ada barang yang cocok."}
        onRowClick={setTerbuka} activeKey={terbuka?.product_id}
        footer={(
          <PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="barang" testId="inventory-board-pager"
            exportSpec={{ tabel: true }} exportConfig={{ columns: gabungan ? KOLOM_UNDUH_GUDANG : KOLOM_UNDUH, rows, fetchAll: daftar.fetchAll, filename: "papan-stok" }} />
        )} />

      {terbuka && (
        <DetailPopup open onClose={() => setTerbuka(null)} title={terbuka.product_name} subtitle={`${terbuka.sku} · ${terbuka.unit || "meter"}`} badges={diGudang && <LencanaStok keadaan={terbuka.state} />}
          testId={`status-board-detail-${terbuka.product_id}`} maxWidth="max-w-4xl"
          footer={terbuka.other_entities_available > 0 && canRequest ? (
            // FASE E-7 (E7d) — satu klik dari isyarat "tersedia di badan usaha lain" ke permintaan resmi yang masuk antrean.
            <Button jenis="utama" icon={ArrowLeftRight} testId={`status-board-request-${terbuka.product_id}`}
              onClick={() => { setRequestFor({ product_id: terbuka.product_id, qty: terbuka.other_entities_available || "" }); setTerbuka(null); }}>
              Minta dari PT lain
            </Button>) : null}>
          <RincianStok row={terbuka} petunjukPt={bolehMinta && !canRequest} gudang={Boolean(menuGudang || lingkupGudang)} />
        </DetailPopup>
      )}

      <InternalRequestCreateModal
        open={!!requestFor}
        prefillProductId={requestFor?.product_id || ""}
        prefillQty={requestFor?.qty || ""}
        onClose={() => setRequestFor(null)}
        onCreated={(doc) => {
          setRequestFor(null);
          notifySuccess(`${doc.number} diajukan`, "Menunggu ditindak. Lihat di Penjualan, Permintaan Internal.");
        }}
      />
    </div>
  );
}

/** Isi jendela rincian satu barang: dua angka tersedia (klik = rincian lokasi), keterangan cakupan, lalu tabel per PT dan gudang. */
function RincianStok({ row, petunjukPt, gudang }) {
  const milikSendiri = row.detail_scope === "own_entity" && !gudang;
  const adaLain = row.other_entities_available > 0;
  const kosong = !(Number(row.total_on_hand) > 0);
  const adaDiGrup = Number(row.global_total?.available) > 0;   // ada, tetapi BS, diperbaiki, atau disisihkan
  return (
    <div className="grid gap-4">
      <StockFigures testId={`isb-figures-${row.product_id}`} unit={row.stock_figures?.unit || row.unit}
        local={row.stock_figures?.local} global={row.stock_figures?.global}
        localLabel={row.stock_scope_label || "Cakupan saya"} globalLabel="Total semua PT" productIds={[row.product_id]} />
      {!milikSendiri && (row.total_hold > 0 || row.total_pending_demand > 0) && (
        <p className="text-fs-13 text-kn-text-2">
          {row.total_hold > 0 && <span data-testid={`isb-hold-${row.product_id}`}>Tertahan {formatQty(row.total_hold)} (karantina, QC, blokir, rusak, dalam proses). </span>}
          {row.total_pending_demand > 0 && <span className="text-kn-danger-text" data-testid={`isb-pending-${row.product_id}`}>Pesanan yang menunggu stok {formatQty(row.total_pending_demand)}.</span>}
        </p>
      )}
      {/* T-43 — kosong di sini bukan berarti tidak ada: PT lain yang punya disebut, dengan namanya bagi yang berhak. */}
      {(adaLain || (kosong && adaDiGrup)) && (
        <p data-testid={`status-board-pt-lain-${row.product_id}`} className={`notice-bar ${adaLain ? "info" : "warning"}`}>
          <span>
            {kosong && <b>PT ini belum punya stok. </b>}
            {adaLain ? `Bisa diminta dari ${sebutPtLain(row)}.` : "Yang ada di PT lain sedang tidak bisa dipesan (barang BS, diperbaiki, atau disisihkan)."}
            {adaLain && petunjukPt && ` Pilih satu PT di ${gudang ? "saringan PT" : "bilah atas"}, lalu tekan Minta dari PT lain.`}
          </span>
        </p>
      )}
      {milikSendiri && (
        <p data-testid={`status-board-scope-note-${row.product_id}`} className="text-fs-13 text-kn-text-2">
          Rincian gudang yang tampil hanya milik PT Anda.{!adaLain && !(kosong && adaDiGrup) && " Tidak ada stok tambahan di PT lain."}
        </p>
      )}
      {row.by_entity.length === 0 && !adaLain && !adaDiGrup && <p className="text-fs-13 text-kn-text-2">Belum ada stok atau barang akan datang untuk barang ini.</p>}
      {row.by_entity.map((e) => <StokPerPt key={e.entity_id} e={e} productId={row.product_id} />)}
    </div>
  );
}

function StokPerPt({ e, productId }) {
  const gudang = e.by_warehouse || [];
  // UAT 24 Okt (audit UI tahap 2) — jumlah per gudang tidak menjelaskan angka PT-nya: selisihnya pesanan yang menunggu stok,
  // dihitung per PT, bukan per gudang.
  const jumlah = gudang.reduce((t, w) => t + (Number(w.atp) || 0), 0);
  const tunggu = e.pending_demand != null ? Number(e.pending_demand) : jumlah - (Number(e.atp) || 0);
  return (
    <section>
      <p className="mb-1 flex items-baseline justify-between gap-3 text-fs-14">
        <b className="min-w-0 truncate">{e.entity_name}</b>
        <span className="shrink-0 text-fs-13 text-kn-text-2">Siap dijanjikan <b className={`tabular-nums ${nadaJanji(e.atp) || "text-kn-text"}`}>{formatQty(e.atp)}</b></span>
      </p>
      <ResponsiveTable testId={`isb-gudang-${productId}-${e.entity_id}`} rows={gudang} rowKey="warehouse_id" empty="Belum ada stok di gudang."
        columns={[
          { key: "warehouse_name", header: "Gudang", mobile: "title", render: (w) => [w.warehouse_name, w.warehouse_city].filter(Boolean).join(", ") },
          { key: "available", header: "Tersedia", align: "right", render: (w) => <Angka v={w.available} /> },
          { key: "reserved", header: "Dipesan", align: "right", render: (w) => <Angka v={w.reserved} /> },
          { key: "incoming", header: "Akan datang", align: "right", render: (w) => <Angka v={w.incoming} /> },
          { key: "on_hand", header: "Stok fisik", align: "right", render: (w) => <Angka v={w.on_hand} /> },
          { key: "atp", header: "Siap dijanjikan", align: "right", mobile: "amount", render: (w) => <b className={nadaJanji(w.atp)}>{formatQty(w.atp)}</b> },
        ]} />
      {tunggu > 0.005 && (
        <p className="mt-1 flex justify-between text-fs-13 text-kn-danger-text" data-testid={`isb-wh-pending-${productId}-${e.entity_id}`}>
          <span>Dikurangi pesanan yang menunggu stok di PT ini</span><b className="tabular-nums">−{formatQty(tunggu)}</b>
        </p>
      )}
    </section>
  );
}
