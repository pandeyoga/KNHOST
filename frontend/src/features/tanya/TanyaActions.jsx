import { useCallback, useEffect, useState } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import EmptyState from "../../components/EmptyState";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import { kpiValueParts } from "../finance/financeShared";
import { CARD_STATUS_LABEL, StatusPill, TanyaActionCard, statusKartu } from "./TanyaActionCard";
import { fetchActions } from "./tanyaApi";

/** Saringan tab "Tindakan" (AG-T3). "Menunggu orang lain" (AG-T5) = kartu yang menunggu persetujuan orang kedua di PT
 *  aktif: yang boleh Anda putus sebagai orang kedua, dan kartu Anda sendiri yang sedang menunggu. */
export const ACTION_BOXES = [["mine", "Menunggu saya"], ["others", "Menunggu orang lain"], ["done", "Selesai"],
  ["failed", "Gagal"]];
const PAGE_SIZE = 20;
const COLS = [
  { key: "title", header: "Tindakan", mobile: "title", lebar: 360,
    render: (it) => <span className="font-semibold" data-testid={`tanya-actions-open-${it.id}`}>{it.title || "Kartu tindakan"}</span> },
  { key: "entity_name", header: "PT", mobile: "subtitle" },
  { key: "amount", header: "Nominal", align: "right", mobile: "amount",
    render: (it) => { const n = Number(it.plan?.amount) || 0; return n > 0 ? <span className="tabular-nums">{kpiValueParts(formatCurrency(n))}</span> : null; } },
  { key: "created_at", header: "Dibuat", render: (it) => formatDateTime(it.created_at) },
  { key: "expires_at", header: "Berlaku sampai", render: (it) => (["pending", "awaiting_second"].includes(it.status) ? formatDateTime(it.expires_at) : null) },
  { key: "status", header: "Status", mobile: "badge",
    render: (it) => <StatusPill status={statusKartu(it)} labels={CARD_STATUS_LABEL} testId={`tanya-actions-pill-${it.id}`} /> },
];

const CSV = [{ key: "title", header: "Tindakan" }, { key: "entity_name", header: "PT" }, { header: "Nominal", get: (it) => Number(it.plan?.amount) || 0, type: "num" },
  { header: "Dibuat", get: (it) => formatDateTime(it.created_at) }, { header: "Status", get: (it) => CARD_STATUS_LABEL[statusKartu(it)] || statusKartu(it) }];

/**
 * Tanya KN › Tindakan — daftar kartu tindakan milik pengguna, per saringan, berhalaman dengan jumlah total. Baris
 * dipilih → kartunya tampil di pop-up (`DetailModal`, INV-UI-08; setujui/abaikan dari sini sama dengan di percakapan).
 */
export function TanyaActions({ refreshKey, initialBox = "mine" }) {
  const [box, setBox] = useState(ACTION_BOXES.some(([k]) => k === initialBox) ? initialBox : "mine");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [sel, setSel] = useState(null);
  const load = useCallback(() => {
    setError(false);
    return fetchActions(box, page, PAGE_SIZE).then(setData).catch(() => { setData(null); setError(true); });
  }, [box, page]);
  useEffect(() => { setData(null); load(); }, [load, refreshKey]);
  const pick = (b) => { setBox(b); setPage(1); setSel(null); };
  const pages = data ? Math.max(1, Math.ceil((data.total || 0) / (data.page_size || PAGE_SIZE))) : 1;
  return (
    <div className="tanya-actions" data-testid="tanya-actions">
      <ListToolbar className={data?.items.length ? "" : "!mb-3"} count={data ? <span data-testid="tanya-actions-count">{data.total} kartu</span> : ""}>
        <FilterSelect testId="tanya-actions-box" ariaLabel="Saringan kartu tindakan" value={box} onChange={pick}
          options={ACTION_BOXES.map(([key, label]) => ({ key, label }))} />
      </ListToolbar>
      {!data && !error && (
        <div className="tanya-actions-state" data-testid="tanya-actions-loading"><Loader2 className="h-4 w-4 animate-spin inline" /> Memuat kartu…</div>
      )}
      {error && (
        <div className="tanya-actions-state" data-testid="tanya-actions-error" role="alert">
          Kartu tindakan tidak bisa dimuat. Coba lagi.{" "}
          <Button kecil icon={RefreshCw} onClick={load} testId="tanya-actions-retry">Coba lagi</Button>
        </div>
      )}
      {data && data.items.length === 0 && (
        <EmptyState testId="tanya-actions-empty" title="Belum ada kartu tindakan." />
      )}
      {data && data.items.length > 0 && (<>
        <ResponsiveTable testId="tanya-actions-table" columns={COLS} rows={data.items} what="kartu" activeKey={sel}
          rowTestId={(it) => `tanya-actions-row-${it.id}`} onRowClick={(it) => setSel(it.id)}
          footer={pages > 1 && (
            <PaginationBar page={page} pageSize={data.page_size || PAGE_SIZE} total={data.total} hasMore={page < pages} label="kartu"
              testId="tanya-actions-pager" onPrev={() => setPage((p) => p - 1)} onNext={() => setPage((p) => p + 1)}
              exportConfig={{ columns: CSV, rows: data.items, fetchAll: async () => (await Promise.all(Array.from({ length: pages }, (_, i) => fetchActions(box, i + 1, PAGE_SIZE)))).flatMap((x) => x.items || []), filename: "kartu-tindakan" }} />)} />
      </>)}
      {sel && (
        <DetailModal onClose={() => setSel(null)} size="md" framed label="Kartu tindakan" testId="tanya-actions-card-modal">
          <TanyaActionCard key={sel} proposalId={sel} onChanged={() => load()} />
        </DetailModal>
      )}
    </div>
  );
}
