/**
 * SupplierCardLists (G4-A, Kartu Bagian 1 — E3/E4) — daftar kartu PEMASOK berhalaman di server
 * (`GET /api/suppliers/{id}/card/{daftar}`, 10 per halaman, "Tampilkan: Semua | Terbuka" bila daftarnya punya keadaan
 * buka/tutup). Barang tampil LANGSUNG di bawah baris dokumen (dulu baru tampil sesudah klik, `RecordDetailModal`).
 *
 *  · Tagihan (`vendor_bill.view`) — Nomor · Tanggal · Jatuh tempo · Total · Sisa · Status · Aksi (Bayar); barang:
 *    Barang · SKU · Ditagih · Harga · Jumlah.
 *  · Kontrabon (`contra_bon.view`) — di bawah baris: faktur yang dipegangnya (nomor · tanggal · nilai); barang lewat
 *    pratinjau tagihan.
 *  · Pembayaran (`vendor_bill.view`) · Biaya masuk (`landed_cost.view`) — riwayat berhalaman tanpa saringan.
 *  · PO (`purchase_order.view`) · Retur beli (`purchase_return.view`) — barang di bawah baris.
 *  · Penerimaan (`goods_receipt.view` ATAU `purchase_order.view`) — Nomor · Tanggal · Surat jalan pemasok · Gudang · PO ·
 *    Status; barang: Barang · Jumlah diterima · Satuan · Roll (ringkasan hitung; angka SJ pemasok tidak pernah dikirim).
 * Nomor dokumen = `DocLink` (pratinjau) bila jenisnya ada di registri pratinjau; GRN = teks + Jejak.
 * Nominal: kolom uang selalu tampil — penanda server "••••" → "Rp ••••" (12-NM-07).
 * `refreshKey` naik → daftar dimuat ulang (mis. sesudah Bayar dari baris).
 */
import { useEffect, useRef } from "react";
import { Route } from "lucide-react";
import { IconButton } from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import { useAppNav } from "../../context/AppNavContext";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import { DocPill } from "../finance/cards/partyCards";
import { CardItemLines, CardListBar, CardListFoot, useCardList } from "../finance/cards/cardListParts";
import { PO_PAYMENT_LABEL } from "../admin/po/poUtils";

const tgl = (s) => (s ? formatDate(s) : "—");

function useDaftar(supplierId, daftar, { tampilKey = null, refreshKey = 0 } = {}) {
  const list = useCardList(`/suppliers/${supplierId}/card/${daftar}`, { tampilKey });
  const awal = useRef(refreshKey);
  const { refresh } = list;
  useEffect(() => {
    if (awal.current === refreshKey) return;
    awal.current = refreshKey;
    refresh();
  }, [refreshKey, refresh]);
  return list;
}

/** Kolom PT hanya saat melihat Semua PT. */
const kolomPt = (allPt, ptOf) => allPt && { key: "pt", header: "PT", render: (r) => ptOf(r.entity_id) || null };

/** "+n barang lagi" → pratinjau dokumen bila jenisnya punya pratinjau, selain itu Jejak. */
function useLihat(perms) {
  const nav = useAppNav();
  return (docType, doc, number) => {
    if (canPreview(perms, docType)) nav.openDocPreview({ docType, docId: doc.id, number, entityId: doc.entity_id });
    else openTrace({ docType, docId: doc.id, number });
  };
}

/** Daftar berhalaman: bilah cari, tabel baku (`below` = barang atau faktur di bawah barisnya), kaki halaman. */
function Daftar({ list, testId, label, empty, emptyOpen, saring = true, placeholder, catatan, baris, rowKey = "id", columns, actions, below }) {
  const kosong = list.tampil === "open" && emptyOpen ? emptyOpen : empty;
  return (
    <div data-testid={testId}>
      <CardListBar testId={testId} label={label} total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={saring ? list.setTampil : null} placeholder={placeholder} />
      {list.items.length > 0 && catatan}
      <ResponsiveTable testId={`${testId}-table`} rows={list.items} rowKey={rowKey} rowTestId={baris} what={label} columns={columns}
        loading={list.loading && !list.items.length} error={list.error} onRetry={list.refresh}
        empty={<span data-testid={`${testId}-empty`}>{kosong}</span>} actions={actions} stickyActions below={below} />
      <CardListFoot list={list} testId={testId} label={label} />
    </div>
  );
}

const KOLOM_BARANG_TAGIHAN = [
  { key: "product", label: "Barang", render: (r) => <span className="font-medium">{r.product_name || r.sku || "Tanpa nama"}</span> },
  { key: "sku", label: "SKU", render: (r) => r.sku || "—" },
  { key: "billed", label: "Ditagih", align: "right", render: (r) => `${formatQty(r.billed_qty ?? r.quantity ?? 0)} ${r.unit || ""}`.trim() },
  { key: "price", label: "Harga", align: "right", render: (r) => formatCurrency(r.price) },
  { key: "total", label: "Jumlah", align: "right", render: (r) => formatCurrency(r.line_total ?? r.subtotal) },
];

export function SupplierBills({ supplierId, perms, allPt, ptOf, PayBtn, payNote, refreshKey }) {
  const list = useDaftar(supplierId, "tagihan", { tampilKey: "pemasok_tagihan", refreshKey });
  const lihat = useLihat(perms);
  return (
    <Daftar list={list} testId="supplier-360-bills" label="tagihan" empty="Belum ada tagihan pemasok."
      emptyOpen="Tidak ada tagihan terbuka." placeholder="Cari nomor tagihan, faktur, atau barang" catatan={payNote}
      baris={(b) => `supplier-360-bill-${b.id}`} columns={[
        { key: "bill_number", header: "Nomor", render: (b) => (
          <DocLink docType="vendor_bill" docId={b.id} number={b.bill_number} entityId={b.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-bill-doc-${b.id}`} />) },
        kolomPt(allPt, ptOf),
        { key: "supplier_invoice_no", header: "Faktur pemasok", lebar: 140 },
        { key: "bill_date", header: "Tanggal", render: (b) => tgl(b.bill_date || b.created_at) },
        { key: "due_date", header: "Jatuh tempo", render: (b) => tgl(b.due_date) },
        { key: "total", header: "Total", align: "right", render: (b) => formatCurrency(b.financials?.grand_total) },
        { key: "sisa", header: "Sisa", align: "right", mobile: "amount", render: (b) => <b>{formatCurrency(b.financials?.outstanding)}</b> },
        { key: "status", header: "Status", mobile: "badge", render: (b) => <DocPill status={b.status} /> },
      ]} actions={(b) => <PayBtn type="vendor_bill" row={b} outstanding={b.financials?.outstanding} />}
      below={(b) => (
        <div data-testid={`supplier-360-bill-items-${b.id}`}>
          <CardItemLines testId={`supplier-360-bill-items-${b.id}-lines`} columns={KOLOM_BARANG_TAGIHAN} rows={b.items || []}
            more={b.items_more} onMore={() => lihat("vendor_bill", b, b.bill_number)} />
        </div>)} />
  );
}

export function SupplierContraBons({ supplierId, perms, allPt, ptOf, PayBtn, payNote, refreshKey }) {
  const list = useDaftar(supplierId, "kontrabon", { tampilKey: "pemasok_kontrabon", refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-cbs" label="kontrabon" empty="Belum ada kontrabon."
      emptyOpen="Tidak ada kontrabon terbuka." placeholder="Cari nomor kontrabon atau tagihan" catatan={payNote}
      baris={(c) => `supplier-360-cb-${c.id}`} columns={[
        { key: "number", header: "Nomor", render: (c) => (
          <DocLink docType="contra_bon" docId={c.id} number={c.number} entityId={c.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-cb-doc-${c.id}`} />) },
        kolomPt(allPt, ptOf),
        { key: "created_at", header: "Tanggal", render: (c) => tgl(c.created_at) },
        { key: "bills", header: "Faktur", align: "right", render: (c) => (c.bills || []).length },
        { key: "net", header: "Bersih", align: "right", render: (c) => formatCurrency(c.totals?.net_payable) },
        { key: "sisa", header: "Sisa", align: "right", mobile: "amount", render: (c) => <b>{formatCurrency(c.totals?.outstanding)}</b> },
        { key: "status", header: "Status", mobile: "badge", render: (c) => <DocPill status={c.status} label={c.status_label} /> },
      ]} actions={(c) => <PayBtn type="contra_bon" row={c} outstanding={c.totals?.outstanding} />}
      below={(c) => (
        <div data-testid={`supplier-360-cb-bills-${c.id}`}>
          <CardItemLines testId={`supplier-360-cb-bills-${c.id}-lines`} rows={c.bills || []} empty="Tanpa faktur." columns={[
            { key: "bill", label: "Faktur", render: (b) => (
              <span><DocLink docType="vendor_bill" docId={b.bill_id} number={b.bill_number} entityId={c.entity_id} perms={perms}
                className="font-semibold" testId={`supplier-360-cb-bill-${c.id}-${b.bill_id}`} />
              {b.supplier_invoice_no && <span className="ml-1 text-kn-text-2">{b.supplier_invoice_no}</span>}</span>) },
            { key: "date", label: "Tanggal", render: (b) => tgl(b.bill_date) },
            { key: "amount", label: "Nilai", align: "right", render: (b) => formatCurrency(b.applied_amount) },
          ]} />
        </div>)} />
  );
}

export function SupplierPayments({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "pembayaran", { refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-payments" label="pembayaran" empty="Belum ada pembayaran." saring={false}
      placeholder="Cari nomor tagihan, kas, atau kontrabon" rowKey={(p) => `${p.bill_id}:${p.id}`}
      baris={(p) => `supplier-360-payment-${p.id}`} columns={[
        { key: "paid_at", header: "Tanggal", mobile: "field", priority: 1, render: (p) => tgl(p.paid_at) },
        { key: "bill_number", header: "Dokumen", mobile: "title", render: (p) => <b>{p.bill_number}</b> },
        { key: "contra_bon_number", header: "Lewat kontrabon" },
        kolomPt(allPt, ptOf),
        { key: "method", header: "Cara bayar", mobile: "subtitle", render: (p) => (p.non_cash ? "Potongan (bukan kas)" : p.method === "kontrabon" ? "Kontrabon" : p.method) },
        { key: "cash_txn_number", header: "Nomor kas" },
        { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (p) => formatCurrency(p.amount) },
      ]} />
  );
}

const KOLOM_BARANG_PO = [
  { key: "product", label: "Produk", render: (r) => <span className="font-medium">{r.product_name || r.sku || "Tanpa nama"}</span> },
  { key: "qty", label: "Jumlah", align: "right", render: (r) => `${formatQty(r.quantity ?? r.qty ?? 0)} ${r.unit || ""}`.trim() },
  { key: "price", label: "Harga", align: "right", render: (r) => formatCurrency(r.price) },
  { key: "subtotal", label: "Subtotal", align: "right", render: (r) => formatCurrency(r.line_total ?? r.subtotal) },
];

export function SupplierPos({ supplierId, perms, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "po", { tampilKey: "pemasok_po", refreshKey });
  const lihat = useLihat(perms);
  return (
    <Daftar list={list} testId="supplier-360-po" label="PO" empty="Belum ada pesanan pembelian."
      emptyOpen="Tidak ada PO terbuka." placeholder="Cari nomor PO atau barang"
      baris={(p) => `supplier-360-po-${p.id}`} columns={[
        { key: "po_number", header: "Nomor", render: (p) => (
          <DocLink docType="purchase_order" docId={p.id} number={p.po_number} entityId={p.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-po-doc-${p.id}`} />) },
        kolomPt(allPt, ptOf),
        { key: "created_at", header: "Tanggal", mobile: "subtitle", render: (p) => tgl(p.created_at) },
        { key: "status", header: "Status", mobile: "badge", render: (p) => <DocPill status={p.status} /> },
        { key: "payment_status", header: "Pembayaran", render: (p) => PO_PAYMENT_LABEL[p.payment_status] || (p.payment_status ? docStatusLabel(p.payment_status) : null) },
        { key: "total", header: "Total", align: "right", mobile: "amount", render: (p) => formatCurrency(p.grand_total ?? p.total_amount) },
      ]} below={(p) => (
        <div data-testid={`supplier-360-po-items-${p.id}`}>
          <CardItemLines testId={`supplier-360-po-items-${p.id}-lines`} columns={KOLOM_BARANG_PO} rows={p.items || []}
            more={p.items_more} onMore={() => lihat("purchase_order", p, p.po_number)} />
        </div>)} />
  );
}

const KOLOM_BARANG_RETUR = [
  { key: "product", label: "Barang", render: (it) => <span className="font-medium">{it.product_name || it.sku || "Tanpa nama"}</span> },
  { key: "sku", label: "SKU", render: (it) => it.sku || "—" },
  { key: "qty", label: "Jumlah", align: "right", render: (it) => `${formatQty(it.quantity ?? 0)} ${it.unit || ""}`.trim() },
  { key: "price", label: "Harga", align: "right", render: (it) => formatCurrency(it.price) },
  { key: "subtotal", label: "Subtotal", align: "right", render: (it) => formatCurrency(it.subtotal) },
];

export function SupplierReturns({ supplierId, perms, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "retur", { tampilKey: "pemasok_retur", refreshKey });
  const lihat = useLihat(perms);
  return (
    <Daftar list={list} testId="supplier-360-returns" label="retur" empty="Belum ada retur pembelian."
      emptyOpen="Tidak ada retur terbuka." placeholder="Cari nomor retur, PO, atau barang"
      baris={(r) => `supplier-360-return-${r.id}`} columns={[
        { key: "number", header: "Nomor", render: (r) => (
          <DocLink docType="purchase_return" docId={r.id} number={r.debit_note_number || r.number} entityId={r.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-return-doc-${r.id}`} />) },
        kolomPt(allPt, ptOf),
        { key: "created_at", header: "Tanggal", mobile: "subtitle", render: (r) => tgl(r.created_at) },
        { key: "po_number", header: "PO asal" },
        { key: "status", header: "Status", mobile: "badge", render: (r) => <DocPill status={r.status} /> },
        { key: "total_amount", header: "Total", align: "right", mobile: "amount", render: (r) => formatCurrency(r.total_amount) },
      ]} below={(r) => (
        <div data-testid={`supplier-360-return-items-${r.id}`}>
          <CardItemLines testId={`supplier-360-return-items-${r.id}-lines`} columns={KOLOM_BARANG_RETUR} rows={r.items || []}
            more={r.items_more} onMore={() => lihat("purchase_return", r, r.debit_note_number || r.number)} />
        </div>)} />
  );
}

export function SupplierLanded({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "biaya_masuk", { refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-landed" label="biaya masuk" empty="Belum ada biaya masuk barang." saring={false}
      placeholder="Cari nomor voucher" baris={(v) => `supplier-360-landed-${v.id}`} columns={[
        { key: "voucher_number", header: "Nomor", render: (v) => <b>{v.voucher_number || "Voucher tanpa nomor"}</b> },
        kolomPt(allPt, ptOf),
        { key: "created_at", header: "Tanggal", mobile: "subtitle", render: (v) => tgl(v.created_at) },
        { key: "status", header: "Status", mobile: "badge", render: (v) => <DocPill status={v.status} /> },
        { key: "sisa", header: "Sisa", align: "right", render: (v) => formatCurrency(v.financials?.outstanding) },
        { key: "total", header: "Total", align: "right", mobile: "amount", render: (v) => formatCurrency(v.financials?.total_cost) },
      ]} />
  );
}

const KOLOM_BARANG_GRN = [
  { key: "product", label: "Barang", render: (l) => (
    <span><span className="font-medium">{l.product_name}</span>{l.sku && <span className="ml-1 text-kn-text-2">{l.sku}</span>}</span>) },
  { key: "qty", label: "Jumlah diterima", align: "right", render: (l) => formatQty(l.qty) },
  { key: "unit", label: "Satuan", render: (l) => l.unit || "—" },
  { key: "rolls", label: "Roll", align: "right", render: (l) => formatQty(l.rolls) },
];

const jejak = (g) => openTrace({ docType: "goods_receipt", docId: g.id, number: g.number });

export function SupplierReceipts({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "penerimaan", { tampilKey: "pemasok_penerimaan", refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-receipts" label="penerimaan" empty="Belum ada penerimaan barang."
      emptyOpen="Tidak ada penerimaan yang masih berjalan." placeholder="Cari nomor penerimaan, surat jalan, atau PO"
      baris={(g) => `supplier-360-receipt-${g.id}`} columns={[
        { key: "number", header: "Nomor", render: (g) => <b>{g.number}</b> },
        kolomPt(allPt, ptOf),
        { key: "created_at", header: "Tanggal", mobile: "subtitle", render: (g) => tgl(g.created_at) },
        { key: "dn_number", header: "Surat jalan pemasok" },
        { key: "warehouse_name", header: "Gudang", lebar: 160 },
        { key: "po_numbers", header: "PO", render: (g) => (g.po_numbers || []).join(", ") },
        { key: "status", header: "Status", mobile: "badge", render: (g) => <DocPill status={g.status} label={docStatusLabel(g.status)} /> },
      ]} actions={(g) => <IconButton kecil icon={Route} label={`Jejak dokumen ${g.number || ""}`} testId={`supplier-360-receipt-trace-${g.id}`} onClick={() => jejak(g)} />}
      below={(g) => (
        <div data-testid={`supplier-360-receipt-items-${g.id}`}>
          <CardItemLines testId={`supplier-360-receipt-items-${g.id}-lines`} columns={KOLOM_BARANG_GRN} rows={g.lines || []}
            more={g.lines_more} onMore={() => jejak(g)} />
        </div>)} />
  );
}
