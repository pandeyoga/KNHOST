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
import { useAppNav } from "../../context/AppNavContext";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import { DocPill } from "../finance/cards/partyCards";
import { CardItemLines, CardListBar, CardListBody, CardListFoot, ItemRow, useCardList } from "../finance/cards/cardListParts";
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

function Pt({ show, label }) {
  return show && label ? <span className="block text-fs-12 text-kn-text-2">PT {label}</span> : null;
}

/** "+n barang lagi" → pratinjau dokumen bila jenisnya punya pratinjau, selain itu Jejak. */
function useLihat(perms) {
  const nav = useAppNav();
  return (docType, doc, number) => {
    if (canPreview(perms, docType)) nav.openDocPreview({ docType, docId: doc.id, number, entityId: doc.entity_id });
    else openTrace({ docType, docId: doc.id, number });
  };
}

function Daftar({ list, testId, label, empty, emptyOpen, saring = true, placeholder, children }) {
  return (
    <div data-testid={testId}>
      <CardListBar testId={testId} label={label} total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={saring ? list.setTampil : null} placeholder={placeholder} />
      <CardListBody list={list} testId={testId} empty={empty} emptyOpen={emptyOpen}>{children}</CardListBody>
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
      emptyOpen="Tidak ada tagihan terbuka." placeholder="Cari nomor tagihan, faktur, atau barang">
      {payNote}
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-bills-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th>Jatuh tempo</th><th className="text-right">Total</th>
            <th className="text-right">Sisa</th><th>Status</th><th className="col-sticky-end text-right">Aksi</th></tr></thead>
          <tbody>
            {list.items.map((b) => (
              <BillRows key={b.id} b={b} perms={perms} allPt={allPt} ptOf={ptOf} PayBtn={PayBtn}
                onMore={() => lihat("vendor_bill", b, b.bill_number)} />
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

function BillRows({ b, perms, allPt, ptOf, PayBtn, onMore }) {
  return (
    <>
      <tr data-testid={`supplier-360-bill-${b.id}`}>
        <td className="whitespace-nowrap">
          <DocLink docType="vendor_bill" docId={b.id} number={b.bill_number} entityId={b.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-bill-doc-${b.id}`} />
          {b.supplier_invoice_no && <span className="block text-fs-12 text-kn-text-2">Faktur {b.supplier_invoice_no}</span>}
          <Pt show={allPt} label={ptOf(b.entity_id)} />
        </td>
        <td className="whitespace-nowrap">{tgl(b.bill_date || b.created_at)}</td>
        <td className="whitespace-nowrap">{tgl(b.due_date)}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(b.financials?.grand_total)}</td>
        <td className="whitespace-nowrap text-right font-semibold tabular-nums">{formatCurrency(b.financials?.outstanding)}</td>
        <td><DocPill status={b.status} /></td>
        <td className="col-sticky-end text-right"><PayBtn type="vendor_bill" row={b} outstanding={b.financials?.outstanding} /></td>
      </tr>
      <ItemRow colSpan={7} testId={`supplier-360-bill-items-${b.id}`}>
        <CardItemLines testId={`supplier-360-bill-items-${b.id}-lines`} columns={KOLOM_BARANG_TAGIHAN} rows={b.items || []}
          more={b.items_more} onMore={onMore} />
      </ItemRow>
    </>
  );
}

export function SupplierContraBons({ supplierId, perms, allPt, ptOf, PayBtn, payNote, refreshKey }) {
  const list = useDaftar(supplierId, "kontrabon", { tampilKey: "pemasok_kontrabon", refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-cbs" label="kontrabon" empty="Belum ada kontrabon."
      emptyOpen="Tidak ada kontrabon terbuka." placeholder="Cari nomor kontrabon atau tagihan">
      {payNote}
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-cbs-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th className="text-right">Faktur</th><th className="text-right">Bersih</th>
            <th className="text-right">Sisa</th><th>Status</th><th className="col-sticky-end text-right">Aksi</th></tr></thead>
          <tbody>
            {list.items.map((c) => (
              <ContraBonRows key={c.id} c={c} perms={perms} allPt={allPt} ptOf={ptOf} PayBtn={PayBtn} />
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

function ContraBonRows({ c, perms, allPt, ptOf, PayBtn }) {
  const faktur = [
    { key: "bill", label: "Faktur", render: (b) => (
      <span><DocLink docType="vendor_bill" docId={b.bill_id} number={b.bill_number} entityId={c.entity_id} perms={perms}
        className="font-semibold" testId={`supplier-360-cb-bill-${c.id}-${b.bill_id}`} />
      {b.supplier_invoice_no && <span className="ml-1 text-kn-text-2">{b.supplier_invoice_no}</span>}</span>) },
    { key: "date", label: "Tanggal", render: (b) => tgl(b.bill_date) },
    { key: "amount", label: "Nilai", align: "right", render: (b) => formatCurrency(b.applied_amount) },
  ];
  return (
    <>
      <tr data-testid={`supplier-360-cb-${c.id}`}>
        <td className="whitespace-nowrap">
          <DocLink docType="contra_bon" docId={c.id} number={c.number} entityId={c.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-cb-doc-${c.id}`} />
          <Pt show={allPt} label={ptOf(c.entity_id)} />
        </td>
        <td className="whitespace-nowrap">{tgl(c.created_at)}</td>
        <td className="text-right tabular-nums">{(c.bills || []).length}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(c.totals?.net_payable)}</td>
        <td className="whitespace-nowrap text-right font-semibold tabular-nums">{formatCurrency(c.totals?.outstanding)}</td>
        <td><DocPill status={c.status} label={c.status_label} /></td>
        <td className="col-sticky-end text-right"><PayBtn type="contra_bon" row={c} outstanding={c.totals?.outstanding} /></td>
      </tr>
      <ItemRow colSpan={7} testId={`supplier-360-cb-bills-${c.id}`}>
        <CardItemLines testId={`supplier-360-cb-bills-${c.id}-lines`} columns={faktur} rows={c.bills || []} empty="Tanpa faktur." />
      </ItemRow>
    </>
  );
}

export function SupplierPayments({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "pembayaran", { refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-payments" label="pembayaran" empty="Belum ada pembayaran." saring={false}
      placeholder="Cari nomor tagihan, kas, atau kontrabon">
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-payments-table">
          <thead><tr><th>Tanggal</th><th>Dokumen</th><th>Cara bayar</th><th>Kas</th><th className="text-right">Nominal</th></tr></thead>
          <tbody>
            {list.items.map((p) => (
              <tr key={`${p.bill_id}:${p.id}`} data-testid={`supplier-360-payment-${p.id}`}>
                <td className="whitespace-nowrap">{tgl(p.paid_at)}</td>
                <td><span className="font-semibold">{p.bill_number}</span>
                  {p.contra_bon_number && <span className="block text-fs-12 text-kn-text-2">lewat {p.contra_bon_number}</span>}
                  <Pt show={allPt} label={ptOf(p.entity_id)} /></td>
                <td>{p.non_cash ? "Potongan (non-kas)" : p.method === "kontrabon" ? "Kontrabon" : (p.method || "—")}</td>
                <td className="whitespace-nowrap">{p.cash_txn_number || "—"}</td>
                <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(p.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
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
      emptyOpen="Tidak ada PO terbuka." placeholder="Cari nomor PO atau barang">
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-po-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th>Status</th><th>Pembayaran</th><th className="text-right">Total</th></tr></thead>
          <tbody>
            {list.items.map((p) => (
              <PoRows key={p.id} p={p} perms={perms} allPt={allPt} ptOf={ptOf} onMore={() => lihat("purchase_order", p, p.po_number)} />
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

function PoRows({ p, perms, allPt, ptOf, onMore }) {
  return (
    <>
      <tr data-testid={`supplier-360-po-${p.id}`}>
        <td className="whitespace-nowrap">
          <DocLink docType="purchase_order" docId={p.id} number={p.po_number} entityId={p.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-po-doc-${p.id}`} />
          <Pt show={allPt} label={ptOf(p.entity_id)} />
        </td>
        <td className="whitespace-nowrap">{tgl(p.created_at)}</td>
        <td><DocPill status={p.status} /></td>
        <td className="whitespace-nowrap">{PO_PAYMENT_LABEL[p.payment_status] || (p.payment_status ? docStatusLabel(p.payment_status) : "—")}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(p.grand_total ?? p.total_amount)}</td>
      </tr>
      <ItemRow colSpan={5} testId={`supplier-360-po-items-${p.id}`}>
        <CardItemLines testId={`supplier-360-po-items-${p.id}-lines`} columns={KOLOM_BARANG_PO} rows={p.items || []}
          more={p.items_more} onMore={onMore} />
      </ItemRow>
    </>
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
      emptyOpen="Tidak ada retur terbuka." placeholder="Cari nomor retur, PO, atau barang">
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-returns-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th>PO sumber</th><th>Status</th><th className="text-right">Total</th></tr></thead>
          <tbody>
            {list.items.map((r) => {
              const nomor = r.debit_note_number || r.number;
              return (
                <ReturnRows key={r.id} r={r} nomor={nomor} perms={perms} allPt={allPt} ptOf={ptOf}
                  onMore={() => lihat("purchase_return", r, nomor)} />
              );
            })}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

function ReturnRows({ r, nomor, perms, allPt, ptOf, onMore }) {
  return (
    <>
      <tr data-testid={`supplier-360-return-${r.id}`}>
        <td className="whitespace-nowrap">
          <DocLink docType="purchase_return" docId={r.id} number={nomor} entityId={r.entity_id} perms={perms}
            className="font-semibold" testId={`supplier-360-return-doc-${r.id}`} />
          <Pt show={allPt} label={ptOf(r.entity_id)} />
        </td>
        <td className="whitespace-nowrap">{tgl(r.created_at)}</td>
        <td className="whitespace-nowrap">{r.po_number || "—"}</td>
        <td><DocPill status={r.status} /></td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(r.total_amount)}</td>
      </tr>
      <ItemRow colSpan={5} testId={`supplier-360-return-items-${r.id}`}>
        <CardItemLines testId={`supplier-360-return-items-${r.id}-lines`} columns={KOLOM_BARANG_RETUR} rows={r.items || []}
          more={r.items_more} onMore={onMore} />
      </ItemRow>
    </>
  );
}

export function SupplierLanded({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "biaya_masuk", { refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-landed" label="biaya masuk" empty="Belum ada biaya masuk barang." saring={false}
      placeholder="Cari nomor voucher">
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-landed-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th>Status</th><th className="text-right">Sisa</th><th className="text-right">Total</th></tr></thead>
          <tbody>
            {list.items.map((v) => (
              <tr key={v.id} data-testid={`supplier-360-landed-${v.id}`}>
                <td className="whitespace-nowrap"><span className="font-semibold">{v.voucher_number || "Voucher tanpa nomor"}</span>
                  <Pt show={allPt} label={ptOf(v.entity_id)} /></td>
                <td className="whitespace-nowrap">{tgl(v.created_at)}</td>
                <td><DocPill status={v.status} /></td>
                <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(v.financials?.outstanding)}</td>
                <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(v.financials?.total_cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

const KOLOM_BARANG_GRN = [
  { key: "product", label: "Barang", render: (l) => (
    <span><span className="font-medium">{l.product_name}</span>{l.sku && <span className="ml-1 text-kn-text-2">{l.sku}</span>}</span>) },
  { key: "qty", label: "Jumlah diterima", align: "right", render: (l) => formatQty(l.qty) },
  { key: "unit", label: "Satuan", render: (l) => l.unit || "—" },
  { key: "rolls", label: "Roll", align: "right", render: (l) => formatQty(l.rolls) },
];

export function SupplierReceipts({ supplierId, allPt, ptOf, refreshKey }) {
  const list = useDaftar(supplierId, "penerimaan", { tampilKey: "pemasok_penerimaan", refreshKey });
  return (
    <Daftar list={list} testId="supplier-360-receipts" label="penerimaan" empty="Belum ada penerimaan barang."
      emptyOpen="Tidak ada penerimaan yang masih berjalan." placeholder="Cari nomor penerimaan, surat jalan, atau PO">
      <div className="table-wrap">
        <table className="data-table head-wrap" data-testid="supplier-360-receipts-table">
          <thead><tr><th>Nomor</th><th>Tanggal</th><th>Surat jalan pemasok</th><th>Gudang</th><th>PO</th><th>Status</th></tr></thead>
          <tbody>
            {list.items.map((g) => (
              <ReceiptRows key={g.id} g={g} allPt={allPt} ptOf={ptOf} />
            ))}
          </tbody>
        </table>
      </div>
    </Daftar>
  );
}

function ReceiptRows({ g, allPt, ptOf }) {
  return (
    <>
      <tr data-testid={`supplier-360-receipt-${g.id}`}>
        <td className="whitespace-nowrap">
          <span className="font-semibold">{g.number}</span>
          <button type="button" className="icon-button ml-1 align-middle" title="Jejak Dokumen" aria-label={`Jejak dokumen ${g.number || ""}`}
            data-testid={`supplier-360-receipt-trace-${g.id}`} onClick={() => openTrace({ docType: "goods_receipt", docId: g.id, number: g.number })}>
            <Route size={13} aria-hidden="true" />
          </button>
          <Pt show={allPt} label={ptOf(g.entity_id)} />
        </td>
        <td className="whitespace-nowrap">{tgl(g.created_at)}</td>
        <td className="whitespace-nowrap">{g.dn_number || "—"}</td>
        <td>{g.warehouse_name || "—"}</td>
        <td>{(g.po_numbers || []).join(", ") || "—"}</td>
        <td><DocPill status={g.status} label={docStatusLabel(g.status)} /></td>
      </tr>
      <ItemRow colSpan={6} testId={`supplier-360-receipt-items-${g.id}`}>
        <CardItemLines testId={`supplier-360-receipt-items-${g.id}-lines`} columns={KOLOM_BARANG_GRN} rows={g.lines || []}
          more={g.lines_more} onMore={() => openTrace({ docType: "goods_receipt", docId: g.id, number: g.number })} />
      </ItemRow>
    </>
  );
}
