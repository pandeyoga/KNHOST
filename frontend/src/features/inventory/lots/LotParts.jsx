/** LotParts (FASE C) — bagian tampilan layar Lot: ringkasan angka, bilah saringan, tabel, dan roll yang belum punya lot. */
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import MetricRow from "../../../components/MetricRow";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SaringanGudang from "../../../components/SaringanGudang";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { formatUnitTotals } from "../../../utils/qtyByUnit";
import { LEGACY_TONE } from "../../../utils/statusVocab";
import { LOT_STATUS_TONE, SOURCE_TONE, shortDate } from "./lotApi";

export function LotStatCards({ stats }) {
  const s = stats || {};
  return (
    <MetricRow testId="lot-stat" items={[
      { label: "Lot terdaftar", value: formatQty(s.total ?? 0), testId: "lot-stat-total" },
      { label: "Roll di dalam lot", value: formatQty(s.rolls_in_lots ?? 0), testId: "lot-stat-rolls" },
      // Rincian per satuan bila server mengirimnya; tanpa itu angka gabungan diberi label jujur.
      { label: "Sisa di dalam lot", value: s.qty_remaining_by_unit ? formatUnitTotals(s.qty_remaining_by_unit, s.qty_remaining) : formatQty(s.qty_remaining ?? 0),
        hint: s.qty_remaining_by_unit ? "" : "gabungan kg, yard, dan meter", testId: "lot-stat-qty" },
      { label: "Data belum lengkap", value: formatQty(s.incomplete_capture ?? 0), hint: "tanpa lot pemasok atau dye lot", testId: "lot-stat-incomplete" },
    ]} />
  );
}

/** Saringan bilah Lot (cari + sumber + status + tahap + gudang). */
export function LotFilters({ filter, setFilter, sourceOptions, statusOptions, stageOptions, warehouses = [], onSearch }) {
  const pick = (patch) => { const next = { ...filter, ...patch }; setFilter(next); onSearch?.(next); };   // audit UI 059 — pilihan langsung berlaku
  const pilih = (kunci, testId, ariaLabel, semua, opsi) => (
    <FilterSelect testId={testId} ariaLabel={ariaLabel} value={filter[kunci]} onChange={(v) => pick({ [kunci]: v })}
      options={[{ key: "", label: semua }, ...(opsi || []).map((o) => ({ key: o.value, label: o.label }))]} />
  );
  return (
    <>
      <SearchInput testId="lot-search" value={filter.q} onChange={(q) => setFilter({ ...filter, q })} placeholder="Cari nomor lot, lot pemasok, dye lot, atau barang" />
      {pilih("source", "lot-filter-source", "Sumber", "Semua sumber", sourceOptions)}
      {pilih("lot_status", "lot-filter-status", "Status", "Semua status", statusOptions)}
      {pilih("stage", "lot-filter-stage", "Tahap", "Semua tahap", stageOptions)}
      <SaringanGudang testId="lot-filter-warehouse" value={filter.warehouse_id} onChange={(v) => pick({ warehouse_id: v })} warehouses={warehouses} />
    </>
  );
}

// FIX-8 (KN_37 §8) — pil lot = StatusBadge baku (ikon + teks + warna token); nada dari peta lama lot.
export function LotStatusPill({ value, label, testId }) {
  return <StatusBadge status={value} tone={LEGACY_TONE[LOT_STATUS_TONE[value]] || "neutral"} label={label || undefined} testId={testId} />;
}

export function LotSourcePill({ value, label }) {
  return <StatusBadge tone={LEGACY_TONE[SOURCE_TONE[value]] || "neutral"} icon="tag">{label || value || "Tidak diketahui"}</StatusBadge>;
}

export function LotTable({ lots, loading, error, onRetry, filtered, onReset, activeId, onOpen, labelOf }) {
  return (
    <ResponsiveTable halaman={false} testId="lot-table" rows={lots} rowKey="id" rowTestId={(l) => `lot-row-${l.id}`} loading={loading && !lots.length} error={error} onRetry={onRetry}
      what="lot" filtered={filtered} onReset={onReset} onRowClick={onOpen} activeKey={activeId}
      empty="Belum ada lot. Lot terbentuk sendiri saat barang diterima, hasil makloon, atau produksi."
      columns={[
        { key: "lot_number", header: "Nomor lot", mobile: "subtitle", render: (l) => (
          <b className="whitespace-nowrap" title={[(l.legacy_lot_codes || []).length ? `Kode lama ${l.legacy_lot_codes.join(", ")}` : "", (l.parent_lot_ids || []).length ? "punya lot asal" : "",
            (l.child_lot_ids || []).length ? "punya lot turunan" : ""].filter(Boolean).join(", ") || undefined}>{l.lot_number}</b>) },
        { key: "product_name", header: "Barang", mobile: "title", lebar: 170, render: (l) => <span title={l.sku}>{l.product_name || l.sku}</span> },
        { key: "supplier_lot", header: "Lot pemasok, dye lot", lebar: 150, render: (l) => (
          <span className={!l.supplier_lot || !l.dye_lot ? "text-kn-warning-text" : undefined}>
            {l.supplier_lot || l.dye_lot ? `${l.supplier_lot || "belum diisi"}, ${l.dye_lot || "belum diisi"}` : "Belum diisi"}</span>) },
        { key: "stage", header: "Tahap", lebar: 130, render: (l) => labelOf("stage", l.stage) },
        { key: "roll_count", header: "Roll", align: "right", render: (l) => formatQty(l.roll_count ?? 0) },
        { key: "qty_remaining", header: "Sisa", align: "right", mobile: "amount", render: (l) => `${formatQty(l.qty_remaining)} ${l.unit || ""}` },
        { key: "source", header: "Sumber", priority: 6, lebar: 120, render: (l) => labelOf("lot_source", l.source) },
        { key: "created_at", header: "Dibuat", priority: 7, render: (l) => shortDate(l.created_at) },
        { key: "lot_status", header: "Status", mobile: "badge", render: (l) => <LotStatusPill value={l.lot_status} label={labelOf("lot_status", l.lot_status)} testId={`lot-status-${l.id}`} /> },
      ]} />
  );
}

export function UnassignedRollsCard({ data, onFix, busy }) {
  const rows = data?.rolls || [];
  if (!rows.length) return null;
  return (
    <div data-testid="lot-unassigned-card" className="mb-3 flex flex-wrap items-center gap-2 text-fs-13">
      <span className="text-kn-warning-text"><b>{formatQty(data.total)} roll belum punya lot</b>, mis. {rows.slice(0, 4).map((r) => r.roll_no || "tanpa nomor").join(", ")}.</span>
      <Button kecil testId="lot-fix-unassigned" sibuk={busy} onClick={onFix}>Buatkan lotnya</Button>
    </div>
  );
}
