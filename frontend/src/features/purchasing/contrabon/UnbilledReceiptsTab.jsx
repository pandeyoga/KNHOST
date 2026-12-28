/**
 * FASE G-7 · US3 — **BARANG DITERIMA BELUM DITAGIH**: barang sudah masuk gudang tetapi faktur pemasok belum datang.
 * Tanpa layar ini tidak ada satu pun tempat di sistem yang menjawab "penerimaan mana yang belum ditagih?" — sehingga
 * hutang bisa lupa dicatat dan pemasok menagih belakangan tanpa pembanding.
 *
 * PP-22 (PG-1121) — nilai dan umurnya sama dengan Hutang › Barang Belum Ditagih (buku besar): sesudah diskon, dikurangi yang sudah ditagih dan
 * diretur, termasuk jasa makloon yang fakturnya belum datang. G7-L4: klik baris = rincian barangnya.
 */
import { useState } from "react";
import DetailPopup from "../../../components/DetailPopup";
import MetricRow from "../../../components/MetricRow";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { docStatusLabel } from "../../../utils/docStatus";
import { Angka, useHalaman } from "../../finance/tabelUang";
import { fmtDate, humanDays } from "./contraBonApi";

/** PK-17 — nilai `null` dari server = disembunyikan (peran tanpa izin lihat tagihan pemasok), bukan Rp 0. */
const kosong = (v) => v === null || v === undefined;
const money = (v) => (kosong(v) ? "—" : formatCurrency(v));
const Nilai = ({ v, tebal }) => (kosong(v) ? "—" : <Angka v={v} tebal={tebal} />);

export default function UnbilledReceiptsTab({ data, loading, canWrite = true }) {
  const [buka, setBuka] = useState(null);
  const [telat, setTelat] = useState(false);
  const semua = data?.rows || [];
  const rows = telat ? semua.filter((r) => r.overdue) : semua;
  const h = useHalaman(rows);
  // G1-24 — GR tanpa tagihan belum bisa dikontrabon (kontrabon butuh tagihan terposting): jalan keluarnya catat tagihannya dulu.
  const catat = (r) => (canWrite && r.po_id && (r.items || []).length ? (
    <a className="secondary-button btn-sm" data-testid={`cb-unbilled-make-${r.po_id}`}
      href={`?view=vendor-bills&po=${encodeURIComponent(r.po_id)}${r.entity_id ? `&entity=${encodeURIComponent(r.entity_id)}` : ""}`}
      title="Kontrabon baru bisa dibuat setelah tagihan pemasok dicatat dan diposting">Catat tagihan</a>
  ) : null);
  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="cb-unbilled-tab">
      <MetricRow testId="cb-unbilled-kpi" items={[
        { label: "Nilai belum ditagih", value: <span data-testid="cb-unbilled-total">{money(data?.total_value)}</span>, hint: "barang diterima, faktur belum datang",
          active: !telat, onClick: () => setTelat(false) },
        { label: "Pesanan pembelian", value: <span data-testid="cb-unbilled-po-count">{data?.po_count || 0}</span>, hint: "masih menyisakan penerimaan",
          active: !telat, onClick: () => setTelat(false) },
        { label: "Sudah tertunggak", value: <span data-testid="cb-unbilled-overdue">{data?.overdue_count || 0}</span>,
          tone: data?.overdue_count ? "var(--kn-danger-text)" : undefined, hint: `lewat ${humanDays(data?.age_threshold_days)} sejak penerimaan terakhir`,
          active: telat, onClick: () => setTelat((v) => !v) },
      ]} />
      <ResponsiveTable testId="cb-unbilled-table" rows={h.pageRows} rowKey="doc_id" rowTestId={(r) => `cb-unbilled-row-${r.doc_id || r.po_id}`} loading={loading}
        what="penerimaan belum ditagih" onRowClick={setBuka} activeKey={buka?.doc_id} filtered={telat} onReset={() => setTelat(false)} cardFields={2}
        empty={telat ? "Tidak ada yang tertunggak." : "Semua penerimaan barang sudah tertagih."}
        columns={[
          { key: "po_number", header: "Pesanan", mobile: "subtitle", render: (r) => <b className="font-semibold">{r.po_number || r.po_id}</b> },
          { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 240 },
          // UAT 24 Okt (audit UI tahap 2) — G1-23: status PO berbahasa Indonesia, bukan "status completed".
          { key: "po_status", header: "Status PO", priority: 3, render: (r) => (r.kind === "makloon" ? "Jasa makloon" : docStatusLabel(r.po_status)) },
          { key: "last_receipt_at", header: "Terakhir diterima", priority: 1, render: (r) => fmtDate(r.last_receipt_at) },
          { key: "grn_number", header: "Dokumen terima", priority: 2, render: (r) => r.grn_number || (r.grn_task_id ? "Lewat tugas gudang" : "") },
          { key: "age_days", header: "Umur", mobile: "badge", render: (r) => (r.overdue
            ? <StatusBadge status="overdue" label={humanDays(r.age_days)} /> : humanDays(r.age_days)) },
          { key: "unbilled_value", header: "Belum ditagih (Rp)", align: "right", mobile: "amount", render: (r) => <Nilai v={r.unbilled_value} tebal /> },
        ]}
        actions={canWrite ? catat : undefined}
        footer={rows.length > 0 ? (
          <PaginationBar {...h.bar} testId="cb-unbilled-pager" label="pesanan pembelian" exportConfig={{ columns: [
            { key: "po_number", header: "Pesanan pembelian" }, { key: "supplier_name", header: "Pemasok" },
            { key: "last_receipt_at", header: "Terakhir diterima", type: "date" }, { key: "age_days", header: "Umur (hari)", type: "int" },
            { key: "unbilled_value", header: "Belum ditagih", type: "num" }], ...h.unduh, filename: "barang-belum-ditagih" }} />
        ) : null} />

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={buka.po_number || "Pesanan pembelian"} testId="cb-unbilled-detail" maxWidth="max-w-4xl"
          subtitle={`${buka.supplier_name || "Pemasok"} · belum ditagih ${money(buka.unbilled_value)}`} footer={catat(buka)}>
          <ResponsiveTable testId="cb-unbilled-items" rows={buka.items || []} rowKey="product_id" empty={buka.kind === "makloon" ? "Jasa makloon: cocokkan fakturnya di rincian order." : "Barangnya sudah ditagih semua; sisanya selisih harga yang dibereskan di Barang Belum Ditagih."} columns={[
            { key: "product_name", header: "Barang", mobile: "title", lebar: 240 },
            { key: "sku", header: "Kode", mobile: "subtitle" },
            { key: "received_qty", header: "Diterima", align: "right", render: (it) => `${formatQty(it.received_qty)} ${it.unit || ""}` },
            { key: "billed_qty", header: "Sudah ditagih", align: "right", render: (it) => `${formatQty(it.billed_qty)} ${it.unit || ""}` },
            (buka.items || []).some((it) => Number(it.returned_qty) > 0) && { key: "returned_qty", header: "Diretur", align: "right", render: (it) => `${formatQty(it.returned_qty)} ${it.unit || ""}` },
            { key: "unbilled_qty", header: "Belum ditagih", align: "right", render: (it) => <b>{formatQty(it.unbilled_qty)} {it.unit}</b> },
            { key: "unbilled_value", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (it) => <Nilai v={it.unbilled_value} tebal /> },
          ]} />
          {!canWrite && <p className="mt-3 text-fs-13 text-kn-text-2">Tagihannya dicatat bagian Keuangan.</p>}
        </DetailPopup>
      )}
    </div>
  );
}
