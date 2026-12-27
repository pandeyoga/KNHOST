import { useState } from "react";
import { RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import { can } from "../../../config/roles";
import { formatQty } from "../../../utils/formatters";
import { sebutPtLain } from "../../../utils/ptLain";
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
  { key: "short", label: "Belum bisa dijanjikan" },
  { key: "incoming", label: "Akan datang" },
  { key: "interco", label: "Ada di PT lain" },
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
      <ListToolbar testId="m-stock-bilah" actions={<IconButton icon={RefreshCw} label="Muat ulang" onClick={() => { semua.muat(true); daftar.muatUlang(); }} testId="m-stock-refresh" />}>
        <SearchInput testId="m-stock-search" value={q} onChange={setQ} placeholder="Cari barang atau SKU" />
        <FilterSelect testId="m-stock-tabs" ariaLabel="Keadaan stok" value={tab} onChange={setTab} options={TABS.map((t) => ({ ...t, count: hitungan(t.key) }))} />
      </ListToolbar>
      {/* FIX-2 (B1 UI-06, K-B1-03) — angka utama kartu = Tersedia LOKAL (PT saya × lokasi kerja), kedua = GLOBAL (semua
          PT); ATP/akan datang/per gudang di rincian (ketuk angka). Dulu angka utama = total grup 16 px, "PT saya" 11 px. */}
      {rows.length > 0 && (
        <p className="text-fs-14 m-muted" data-testid="m-stock-scope-note">Angka pertama {rows[0]?.stock_scope_label || "PT saya"}, angka kedua semua PT. Ketuk angka untuk rinciannya.</p>
      )}
      {toast && <div className="notice-bar success" data-testid="m-stock-toast">{toast}</div>}
      <ErrorNotice message={daftar.error} onRetry={daftar.muatUlang} testId="m-stock-error" />
      {memuat && <EmptyState kind="loading" what="stok" />}
      {!memuat && !daftar.error && !rows.length && <EmptyState kind={q || tab ? "filtered" : "empty"} what="stok" onReset={() => { setQ(""); setTab(""); }} testId="m-stock-empty" />}
      {rows.map((r) => <StockCard key={r.product_id} r={r} canRequest={canRequest}
        onRequest={() => setRequestFor({ product_id: r.product_id, qty: "" })} />)}
      {daftar.hasMore && <Button className="w-full" sibuk={daftar.loading} onClick={daftar.muatLagi} testId="m-stock-more">{`Muat lagi (${daftar.total - rows.length})`}</Button>}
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
        <p className="truncate text-fs-16 font-bold">{r.product_name}</p>
        <p className="truncate text-fs-14 m-muted" title={maskedSkuTitle(r.sku)}>{displaySku(r.sku)} · {r.unit}</p>
      </div>
      <StockFigures size="lg" className="mt-2" testId={`m-stock-figures-${r.product_id}`} unit={f.unit || r.unit}
        local={f.local} global={f.global} localLabel={r.stock_scope_label || "PT saya"} globalLabel="Total grup (semua PT)"
        productIds={[r.product_id]} showState />
      {(r.total_pending_demand || 0) > 0 && <p className="mt-1 text-fs-14 text-kn-warning-text">Permintaan tertunda {formatQty(r.total_pending_demand)} {r.unit}</p>}
      {r.has_intercompany_opportunity && (
        <div className="mt-2 flex items-center justify-between gap-2 border-t border-kn-divider pt-2" data-testid={`m-stock-interco-${r.product_id}`}>
          <span className="text-fs-14 text-kn-text">Bisa diminta dari {sebutPtLain(r)}</span>
          {canRequest && <Button onClick={onRequest} testId={`m-stock-request-${r.product_id}`}>Minta</Button>}
        </div>
      )}
    </div>
  );
}
