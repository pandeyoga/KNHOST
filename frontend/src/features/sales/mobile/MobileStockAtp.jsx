import { useState } from "react";
import { ArrowLeftRight, RefreshCw } from "lucide-react";
import { can } from "../../../config/roles";
import { formatQty } from "../../../utils/formatters";
import InternalRequestCreateModal from "../../internal_requests/InternalRequestCreateModal";
import { displaySku, maskedSkuTitle } from "../../pos/skuDisplay";
import StockFigures from "../../../components/StockFigures";
import { useDaftarLanjut } from "../../../hooks/useKatalog";
import { useRingkas } from "../../../hooks/useRingkas";

// Tab dan hitungannya dari server, sama dengan papan di komputer (`services/papan_stok.py`). FIX-2 (B1b UI-45, UI-40): angka = PT
// saya, grup hanya angka kedua; "Habis" menyebut cakupannya.
const TABS = [
  { key: "", label: "Semua" },
  { key: "empty", label: "Habis di cakupan saya" },
  { key: "empty_global", label: "Habis di grup" },
  { key: "short", label: "ATP Kurang" },
  { key: "incoming", label: "Akan Datang" },
  { key: "interco", label: "Antar-PT" },
];
const PAGE = 30;

/** Stok & ATP versi HP — kartu ringkas dari /inventory/status-board (siap janji, akan datang, peluang antar-PT). */
export default function MobileStockAtp({ user, selectedEntity = "all" }) {
  const [q, setQ] = useState("");
  const [tab, setTab] = useState("");
  const [requestFor, setRequestFor] = useState(null);
  const [toast, setToast] = useState("");
  const canRequest = can(user?.permissions || {}, "internal_request", "create") && selectedEntity && selectedEntity !== "all";
  const pt = selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {};
  const daftar = useDaftarLanjut({ jalur: "/inventory/status-board", pageSize: PAGE, params: { q, tab, ...pt } });
  const semua = useRingkas("/inventory/status-board", pt);
  const rows = daftar.items;
  const memuat = daftar.loading && !rows.length;
  const hitungan = (k) => (semua.ringkas ? semua.ringkas.tab?.[k] || 0 : "…");

  return (
    <div className="space-y-2 p-3" data-testid="m-stock">
      <div className="flex gap-2">
        <input className="min-w-0 flex-1 rounded-lg border border-[#E5E5EA] p-2.5 text-sm" placeholder="Cari produk / SKU" value={q} onChange={(e) => setQ(e.target.value)} data-testid="m-stock-search" />
        <button className="rounded-lg border border-[#E5E5EA] px-3" onClick={() => { semua.muat(true); daftar.muatUlang(); }} aria-label="Muat ulang" data-testid="m-stock-refresh"><RefreshCw size={15} /></button>
      </div>
      <div className="no-scrollbar -mx-3 flex gap-1.5 overflow-x-auto px-3" data-testid="m-stock-tabs">
        {TABS.map((t) => (
          <button key={t.key || "all"} onClick={() => setTab(t.key)} data-testid={`m-stock-tab-${t.key || "all"}`}
            className={`min-h-[48px] shrink-0 rounded-full border px-3 py-1.5 text-[14px] font-semibold ${tab === t.key ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#E5E5EA] bg-white text-[#3C3C43]"}`}>
            {t.label} <span className="opacity-70">{hitungan(t.key)}</span>
          </button>
        ))}
      </div>
      {/* FIX-2 (B1 UI-06, K-B1-03) — angka utama kartu = Tersedia LOKAL (PT saya × lokasi kerja), kedua = GLOBAL (semua
          PT); ATP/akan datang/per gudang di rincian (ketuk angka). Dulu angka utama = total grup 16 px, "PT saya" 11 px. */}
      {rows.length > 0 && (
        <p className="text-[14px] m-muted" data-testid="m-stock-scope-note">Angka pertama = cakupan Anda ({rows[0]?.stock_scope_label || "PT saya"}), kedua = semua PT. Ketuk angka untuk rincian per lokasi, PT, status, barang datang, dan ATP.</p>
      )}
      {toast && <div className="notice-bar success text-xs" data-testid="m-stock-toast">{toast}</div>}
      {daftar.error && <div className="notice-bar danger text-xs" data-testid="m-stock-error">{daftar.error}</div>}
      {memuat && <p className="p-6 text-center text-sm m-muted">Memuat…</p>}
      {!memuat && !daftar.error && !rows.length && <p className="p-6 text-center text-sm m-muted" data-testid="m-stock-empty">Tidak ada stok yang cocok.</p>}
      {rows.map((r) => <StockCard key={r.product_id} r={r} canRequest={canRequest}
        onRequest={() => setRequestFor({ product_id: r.product_id, qty: "" })} />)}
      {daftar.hasMore && <button className="secondary-button min-h-[48px] w-full justify-center py-2.5" disabled={daftar.loading} onClick={daftar.muatLagi} data-testid="m-stock-more">Muat lagi ({daftar.total - rows.length})</button>}
      <InternalRequestCreateModal open={!!requestFor} prefillProductId={requestFor?.product_id || ""} prefillQty={requestFor?.qty || ""}
        onClose={() => setRequestFor(null)} onCreated={(doc) => { setRequestFor(null); setToast(`Permintaan ${doc?.number || ""} terkirim ke PT lain.`); }} />
    </div>
  );
}

function StockCard({ r, canRequest, onRequest }) {
  const f = r.stock_figures || {};
  return (
    <div className="m-card p-3" data-testid={`m-stock-card-${r.product_id}`}>
      <div className="min-w-0">
        <p className="truncate text-[15px] font-bold">{r.product_name}</p>
        <p className="truncate font-mono text-[14px] m-muted" title={maskedSkuTitle(r.sku)}>{displaySku(r.sku)} · {r.unit}</p>
      </div>
      <StockFigures size="lg" className="mt-2" testId={`m-stock-figures-${r.product_id}`} unit={f.unit || r.unit}
        local={f.local} global={f.global} localLabel={r.stock_scope_label || "PT saya"} globalLabel="Total grup (semua PT)"
        productIds={[r.product_id]} showState />
      {(r.total_pending_demand || 0) > 0 && <p className="mt-1 text-[14px] text-[#A05000]">Permintaan tertunda {formatQty(r.total_pending_demand)} {r.unit}</p>}
      {r.has_intercompany_opportunity && (
        <div className="mt-2 flex items-center justify-between gap-2 rounded-lg bg-[#F6EEFC] px-2.5 py-1.5" data-testid={`m-stock-interco-${r.product_id}`}>
          <span className="flex items-center gap-1 text-[14px] font-semibold text-[#7A3FA0]"><ArrowLeftRight size={14} /> PT lain punya {formatQty(r.other_entities_available || 0)} {r.unit}</span>
          {canRequest && <button className="min-h-[48px] rounded-md bg-[#7A3FA0] px-3 py-1 text-[14px] font-semibold text-white" onClick={onRequest} data-testid={`m-stock-request-${r.product_id}`}>Minta</button>}
        </div>
      )}
    </div>
  );
}
