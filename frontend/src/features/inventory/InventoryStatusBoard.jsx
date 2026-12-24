import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import {
  Boxes, Search, ChevronDown, ChevronRight, ArrowLeftRight,
  RefreshCw, PackageCheck, Truck, Clock3,
} from "lucide-react";
import { formatQty } from "../../utils/formatters";
// FASE E-7 (E7d) — isyarat "tersedia di badan usaha lain" tidak boleh berakhir buntu:
// dari baris inilah permintaan internal diajukan (dulu: WhatsApp ke rekan PT lain).
import InternalRequestCreateModal from "../internal_requests/InternalRequestCreateModal";
import { SearchBox } from "../../components/ListControls";
import { MetricRow } from "../../components/ListPageParts";
import usePagedRows from "@/hooks/usePagedRows";
import StockFigures, { figureState } from "../../components/StockFigures";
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
const localState = (r) => figureState(r, "local", r.total_available);
const globalState = (r) => figureState(r, "global", grp(r, "available"));
const STOCK_TABS = [
  { key: "", label: "Semua" },
  // FIX-2 (B1 UI-40) — "Habis" dihitung dari angka LOKAL/GLOBAL server yang sama dengan HP & menyebut cakupannya
  // (dulu desktop 292 = PT, HP 128 = grup, dua-duanya berlabel "Stok Habis").
  { key: "empty", label: "Habis di cakupan saya", test: (r) => localState(r) === "habis" },
  { key: "empty_global", label: "Habis di grup", test: (r) => globalState(r) === "habis" },
  { key: "short", label: "ATP Kurang", test: (r) => (pv(r, "atp") || 0) < 0 || (r.total_pending_demand || 0) > 0 },
  { key: "incoming", label: "Ada Barang Masuk", test: (r) => (pv(r, "incoming") || 0) > 0 },
  { key: "interco", label: "Peluang Antar-PT", test: (r) => !!r.has_intercompany_opportunity },
];

export default function InventoryStatusBoard({ currentUser, selectedEntity = "all", entities = [] }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [stockTab, setStockTab] = useState("");
  const [expanded, setExpanded] = useState({});
  // E7d — permintaan internal dari baris papan stok (produk sudah jelas).
  const [requestFor, setRequestFor] = useState(null);   // { product_id, qty }
  const [pinToast, setPinToast] = useState("");
  // FASE E-8 (E8.8) — "Minta dari PT lain" dinyalakan izin `internal_request.create`
  // (sales mengajukan · Admin Sales menindak), bukan daftar peran yang harus disunting
  // setiap kali ada peran baru.
  const canRequest = can(currentUser?.permissions || {}, "internal_request", "create")
    && selectedEntity && selectedEntity !== "all";

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {};
      const res = await axios.get(`${API}/inventory/status-board`, { params });
      setRows(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat Inventory Status Board.");
      setRows([]);
    } finally {
      setLoading(false);
    }
  };

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [selectedEntity]);

  const filtered = useMemo(
    () => rows.filter((r) => `${r.product_name} ${r.sku}`.toLowerCase().includes(search.toLowerCase())
      && (STOCK_TABS.find((t) => t.key === stockTab)?.test || (() => true))(r)),
    [rows, search, stockTab]
  );
  const pgInv = usePagedRows(filtered, { pageSize: 25, testId: "inventory-board-pager" });
  const tabCounts = useMemo(() => Object.fromEntries(STOCK_TABS.map((t) => [t.key, t.test ? rows.filter(t.test).length : rows.length])), [rows]);

  // UAT 24 Okt (audit UI 057) — total PER SATUAN (kg & yard tidak dijumlahkan jadi satu angka tanpa satuan).
  const totals = useMemo(() => {
    const byUnit = (k, f = pv) => rows.reduce((m, r) => {
      const u = r.unit || "meter";
      m[u] = (m[u] || 0) + (f(r, k) || 0);
      return m;
    }, {});
    const anyOwn = rows.some((r) => r.detail_scope === "own_entity");
    return {
      products: rows.length,
      interco: rows.filter((r) => r.has_intercompany_opportunity).length,
      atp: byUnit("atp"),
      incoming: byUnit("incoming"),
      atpGroup: anyOwn ? byUnit("atp", grp) : null,
    };
  }, [rows]);

  const toggle = (id) => setExpanded((e) => ({ ...e, [id]: !e[id] }));
  const { lingkupGudang } = useEntityScope() || {};   // G3-A — orang gudang melihat stok semua PT di gudangnya
  const entityName = selectedEntity !== "all"
    ? (entities.find((e) => e.id === selectedEntity)?.short_name || "")
    : lingkupGudang ? "Gudang Anda" : "Semua PT";

  return (
    <div data-testid="inventory-status-board-view" className="grid gap-4">
      {/* Header */}
      <section className="section-card">
        <div className="section-head">
          <div className="flex items-center gap-2 min-w-0">
            <Boxes size={15} className="text-[#0058CC]" />
            <span className="kicker">Persediaan</span>
            <h2 data-testid="status-board-title">Papan Status Persediaan · ATP</h2>
          </div>
          <div className="flex items-center gap-2">
            <SearchBox value={search} onChange={setSearch} testId="status-board-search" placeholder="Cari SKU / produk..." />
            <button data-testid="status-board-refresh" className="icon-button" onClick={load} aria-label="Muat ulang">
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            </button>
          </div>
        </div>
        <p className="px-4 py-2 text-[12px] text-[#6B6B73]">
          {/* UAT 24 Okt (audit UI tahap 2) — rumus ATP dulu ditulis dua kali dengan kata berbeda; kini satu (di atas tabel). */}
          Konteks: <span className="font-semibold">{entityName}</span>. ATP = jumlah yang siap dijanjikan ke pelanggan (rumus di atas tabel).
          Angka per baris memakai satuan dasar produk (kg / yard).
          Indikator <ArrowLeftRight size={11} className="inline -mt-0.5 text-[#0058CC]" /> = peluang pemenuhan dari badan usaha lain (antar-PT).
        </p>
      </section>

      {/* Summary metrics */}
      {/* Fase 4 · R3 (L-08) — KPI = MetricRow baku (nilai 0 netral, ikon tanpa latar warna-warni/ungu). */}
      <MetricRow testId="status-board-metrics" items={[
        { icon: Boxes, label: "Produk", value: totals.products, testId: "sb-metric-products" },
        { icon: Truck, label: "Total Barang Masuk (Incoming)", value: formatUnitTotals(totals.incoming), testId: "sb-metric-incoming" },
        { icon: PackageCheck, label: `Total ATP · ${entityName}`, value: formatUnitTotals(totals.atp), testId: "sb-metric-atp",
          hint: totals.atpGroup ? `Total grup (semua PT): ${formatUnitTotals(totals.atpGroup)}` : undefined },
        { icon: ArrowLeftRight, label: "Peluang Antar-PT", value: totals.interco, testId: "sb-metric-interco" },
      ]} />

      <div className="tab-bar" data-testid="status-board-tabs">
        {STOCK_TABS.map((t) => (
          <button key={t.key || "all"} data-testid={`status-board-tab-${t.key || "all"}`}
            className={`tab-button ${stockTab === t.key ? "active" : ""}`} onClick={() => setStockTab(t.key)}>
            {t.label}<span className="tab-badge">{tabCounts[t.key] || 0}</span>
          </button>
        ))}
      </div>

      {/* Table */}
      <section className="section-card">
        <div className="section-body overflow-x-auto">
          {loading && (
            <div data-testid="status-board-loading" className="animate-pulse py-10 text-center text-[13px] text-[#6B6B73]">
              Memuat status stok…
            </div>
          )}
          {!loading && error && (
            <div data-testid="status-board-error" className="rounded-md border border-[#F3C7C2] bg-[#FDF1F0] p-3 text-[12px] text-[#A8221A]">
              {error}
            </div>
          )}
          {!loading && !error && filtered.length === 0 && (
            <div data-testid="status-board-empty" className="py-10 text-center text-[13px] text-[#6B6B73]">
              Tidak ada produk yang cocok.
            </div>
          )}
          {!loading && !error && filtered.length > 0 && (
            <>
            <p data-testid="status-board-formula" className="mb-2 text-[11px] text-[#6B6B73]">
              Rumus: <b>ATP = Tersedia + Barang Masuk (PO terbuka, roll menuju gudang, antar-PT dikonfirmasi — dalam horizon)
              − permintaan tertunda (backorder)</b> · Stok Fisik = Tersedia + Cadangan makloon + Dipesan + Dialokasikan +
              tertahan (karantina/QC/blokir/proses). Kolom Tersedia: angka 1 = cakupan Anda, angka 2 = semua PT — klik untuk rincian.
            </p>
            <table data-testid="status-board-table" className="w-full border-collapse text-[12.5px]">
              <thead>
                <tr className="border-b border-[#EFF0F2] text-left text-[12px] font-bold uppercase tracking-wide text-[#6B6B73]">
                  <th className="py-2 pl-1 pr-2">Produk</th>
                  <th className="px-2 text-right">Stok Fisik</th>
                  <th className="px-2 text-right">Tersedia</th>
                  <th className="px-2 text-right">Dipesan</th>
                  <th className="px-2 text-right">Barang Masuk</th>
                  <th className="px-2 text-right">ATP</th>
                  <th className="px-2">Entitas</th>
                </tr>
              </thead>
              <caption className="caption-bottom px-3 py-2">{filtered.length > 25 && pgInv.pager}</caption>
              <tbody>
                {pgInv.pageRows.map((r) => (
                  <RowGroup key={r.product_id} row={r} open={!!expanded[r.product_id]}
                            onToggle={() => toggle(r.product_id)}
                            canRequest={canRequest}
                            onRequest={() => setRequestFor({
                              product_id: r.product_id,
                              qty: r.other_entities_available || "",
                            })} />
                ))}
              </tbody>
            </table>
            </>
          )}
        </div>
      </section>

      {/* E7d — satu klik dari isyarat "tersedia di badan usaha lain" ke permintaan resmi */}
      <InternalRequestCreateModal
        open={!!requestFor}
        prefillProductId={requestFor?.product_id || ""}
        prefillQty={requestFor?.qty || ""}
        onClose={() => setRequestFor(null)}
        onCreated={(doc) => {
          setRequestFor(null);
          setPinToast(`${doc.number} diajukan — menunggu ditindak admin/manajer `
            + `(Penjualan → Pesanan & Retur → Permintaan Internal).`);
          setTimeout(() => setPinToast(""), 6000);
        }}
      />
      {pinToast && (
        <div className="notice-bar success" data-testid="status-board-pin-toast">
          <span>{pinToast}</span><button onClick={() => setPinToast("")}>×</button>
        </div>
      )}
    </div>
  );
}

// UAT 24 Okt (audit UI tahap 2) — ATP negatif dulu hitam (tak menonjol) & 0 berwarna; kini < 0 merah, 0 abu.
const atpTone = (v) => (Number(v) < 0 ? "text-[#C0392B]" : Number(v) === 0 ? "text-[#AEAEB2]" : "");
const zeroTone = (v, tone) => (Number(v) === 0 ? "text-[#AEAEB2]" : tone);

function RowGroup({ row, open, onToggle, canRequest = false, onRequest }) {
  return (
    <>
      <tr
        data-testid={`status-board-row-${row.product_id}`}
        className="cursor-pointer border-b border-[#F4F5F7] hover:bg-[#FAFBFC]"
        onClick={onToggle}
      >
        <td className="py-2.5 pl-1 pr-2">
          <div className="flex items-center gap-1.5">
            {open ? <ChevronDown size={14} className="text-[#8E8E93]" /> : <ChevronRight size={14} className="text-[#8E8E93]" />}
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-wide text-[#0058CC]">{row.sku}</p>
              <p className="truncate font-semibold">{row.product_name}
                <span data-testid={`isb-unit-${row.product_id}`} className="ml-1 text-[10px] font-normal text-[#8E8E93]">· {row.unit || "meter"}</span></p>
            </div>
          </div>
        </td>
        <td className="px-2 text-right tabular-nums">
          {formatQty(pv(row, "on_hand"))}
          {row.detail_scope !== "own_entity" && row.total_hold > 0 && (
            <span data-testid={`isb-hold-${row.product_id}`} className="block text-[9.5px] font-normal text-[#8E8E93]"
              title="Tertahan = karantina/QC/blokir/hold/rusak/dalam proses (dialokasikan & cadangan makloon tidak termasuk)">tertahan {formatQty(row.total_hold)}</span>
          )}
        </td>
        <td className="min-w-[220px] px-2 text-right" data-testid={`isb-available-${row.product_id}`}>
          {/* FIX-2 (B1 UI-06, K-B1-03) — dua angka: LOKAL (cakupan Anda) lalu GLOBAL (semua PT); klik → rincian. */}
          <StockFigures testId={`isb-figures-${row.product_id}`} unit={row.stock_figures?.unit || row.unit}
            local={row.stock_figures?.local} global={row.stock_figures?.global}
            localLabel={row.stock_scope_label || "Cakupan saya"} globalLabel="Total grup (semua PT)" productIds={[row.product_id]} />
        </td>
        <td className={`px-2 text-right tabular-nums ${zeroTone(pv(row, "reserved"), "text-[#0058CC]")}`}>{formatQty(pv(row, "reserved"))}</td>
        <td className={`px-2 text-right tabular-nums ${zeroTone(pv(row, "incoming"), "text-[#8C4A00]")}`}>{formatQty(pv(row, "incoming"))}</td>
        <td className={`px-2 text-right font-bold tabular-nums ${atpTone(pv(row, "atp"))}`} title="ATP = tersedia + barang masuk (dalam horizon) − permintaan tertunda (backorder)">
          {formatQty(pv(row, "atp"))}
          {row.detail_scope !== "own_entity" && row.total_pending_demand > 0 && (
            <span data-testid={`isb-pending-${row.product_id}`} className="block text-[9.5px] font-normal text-[#C0392B]">− tertunda {formatQty(row.total_pending_demand)}</span>
          )}
        </td>
        <td className="px-2">
          <div className="flex flex-wrap items-center gap-1">
            {row.by_entity.map((e) => (
              <span key={e.entity_id} className="status-pill fmode-from_stock">{e.entity_name}</span>
            ))}
            {/* FASE E-0/E-5 (E5.1) — isyarat "tersedia di badan usaha lain" TANPA
                membocorkan rincian gudang PT lain (keputusan pemilik #1). */}
            {row.has_intercompany_opportunity && (
              <span
                data-testid={`status-board-interco-${row.product_id}`}
                className="status-pill fmode-inter_company"
                title={row.detail_scope === "own_entity"
                  ? `Tersedia ${formatQty(row.other_entities_available)} di badan usaha lain — minta lewat Admin Sales`
                  : "Peluang pemenuhan antar badan usaha"}
              >
                <ArrowLeftRight size={11} /> Antar-PT
                {row.detail_scope === "own_entity" && row.other_entities_available > 0 && (
                  <span className="ml-1 tabular-nums">{formatQty(row.other_entities_available)}</span>
                )}
              </span>
            )}
          </div>
        </td>
      </tr>
      {open && (
        <tr data-testid={`status-board-detail-${row.product_id}`} className="border-b border-[#EFF0F2] bg-[#FAFBFC]">
          <td colSpan={7} className="px-3 py-3">
            <div className="grid gap-2">
              {row.by_entity.length === 0 && (
                <p className="text-[12px] text-[#6B6B73]">Belum ada stok / incoming untuk produk ini.</p>
              )}
              {row.detail_scope === "own_entity" && (
                <div
                  data-testid={`status-board-scope-note-${row.product_id}`}
                  className="rounded-md border border-[#C9DBF7] bg-[#F2F7FF] px-2.5 py-2 text-[11px] text-[#1C1C1E]"
                >
                  Rincian gudang yang tampil hanya milik <b>badan usaha Anda</b>.
                  {row.other_entities_available > 0 ? (
                    <> Total di badan usaha lain: <b className="tabular-nums">{formatQty(row.other_entities_available)}</b>{" "}
                      (angka gabungan, tanpa rincian gudang).</>
                  ) : (
                    <> Tidak ada stok tambahan di badan usaha lain.</>
                  )}
                  {/* FASE E-7 (E7d) — isyarat ini DULU berakhir buntu ("minta lewat Admin
                      Sales" tanpa tombol). Sekarang satu klik membuat permintaan resmi
                      yang masuk antrean & tercatat. */}
                  {row.other_entities_available > 0 && canRequest && (
                    <button
                      data-testid={`status-board-request-${row.product_id}`}
                      className="btn-primary btn-xs ml-2 mt-1 inline-flex items-center gap-1"
                      onClick={(e) => { e.stopPropagation(); onRequest?.(); }}
                    >
                      <ArrowLeftRight size={11} /> Minta dari badan usaha lain
                    </button>
                  )}
                  {row.other_entities_available > 0 && !canRequest && (
                    <span className="ml-1 text-[10.5px] text-[#6B6B73]">
                      {" "}Butuh barangnya? Pilih badan usaha Anda dulu (mode gabungan hanya
                      untuk melihat), lalu tekan <b>Minta dari badan usaha lain</b>.
                    </span>
                  )}
                </div>
              )}
              {row.by_entity.map((e) => (
                <div key={e.entity_id} className="rounded-md border border-[#EFF0F2] bg-white p-2.5">
                  <div className="flex items-center justify-between">
                    <p className="text-[11px] font-bold uppercase tracking-wide text-[#1C1C1E]">{e.entity_name}</p>
                    <p className="text-[11px] text-[#6B6B73] tabular-nums">
                      ATP <span className="font-bold text-[#1C1C1E]">{formatQty(e.atp)}</span>
                    </p>
                  </div>
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full text-[11.5px]">
                      <thead>
                        <tr className="text-left text-[9.5px] font-bold uppercase tracking-wide text-[#8E8E93]">
                          <th className="py-1 pr-2">Gudang</th>
                          <th className="px-2 text-right">Stok Fisik</th>
                          <th className="px-2 text-right">Tersedia</th>
                          <th className="px-2 text-right">Dipesan</th>
                          <th className="px-2 text-right">Barang Masuk</th>
                          <th className="px-2 text-right">ATP</th>
                        </tr>
                      </thead>
                      <tbody>
                        {e.by_warehouse.map((w) => (
                          <tr key={w.warehouse_id} className="border-t border-[#F4F5F7]">
                            <td className="py-1 pr-2">{w.warehouse_name}<span className="ml-1 text-[#8E8E93]">{w.warehouse_city}</span></td>
                            <td className="px-2 text-right tabular-nums">{formatQty(w.on_hand)}</td>
                            <td className="px-2 text-right tabular-nums text-[#126E2C]">{formatQty(w.available)}</td>
                            <td className={`px-2 text-right tabular-nums ${zeroTone(w.reserved, "text-[#0058CC]")}`}>{formatQty(w.reserved)}</td>
                            <td className={`px-2 text-right tabular-nums ${zeroTone(w.incoming, "text-[#8C4A00]")}`}>{formatQty(w.incoming)}</td>
                            <td className={`px-2 text-right font-semibold tabular-nums ${atpTone(w.atp)}`}>{formatQty(w.atp)}</td>
                          </tr>
                        ))}
                        {/* UAT 24 Okt (audit UI tahap 2) — panel per gudang (36 + 1.004 = 1.040) dulu tak menjelaskan total ATP
                            badan usaha 1.034: selisihnya permintaan tertunda yang dihitung per badan usaha, bukan per gudang. */}
                        {(() => {
                          const sumWh = (e.by_warehouse || []).reduce((t, w) => t + (Number(w.atp) || 0), 0);
                          const pend = e.pending_demand != null ? Number(e.pending_demand) : sumWh - (Number(e.atp) || 0);
                          if (!(pend > 0.005)) return null;
                          return (
                            <tr className="border-t border-[#F4F5F7]" data-testid={`isb-wh-pending-${row.product_id}-${e.entity_id}`}>
                              <td className="py-1 pr-2 text-[#C0392B]" colSpan={5}>− permintaan tertunda (backorder) badan usaha ini</td>
                              <td className="px-2 text-right font-semibold tabular-nums text-[#C0392B]">−{formatQty(pend)}</td>
                            </tr>
                          );
                        })()}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
