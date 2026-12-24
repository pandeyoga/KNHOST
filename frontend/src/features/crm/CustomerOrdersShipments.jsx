/**
 * CustomerOrdersShipments (G4-A, Kartu Bagian 1 — E2/E3) — bagian kartu pelanggan **"Pesanan & Surat Jalan"**: dua blok
 * bertumpuk, masing-masing dengan bilah daftar (cari nomor/barang · Tampilkan Semua | Terbuka · jumlah) dan halaman
 * 10 baris di server. Barang tampil LANGSUNG di bawah baris dokumen (pemilik 29 Nov: "dari pop up awal list SO dan SJ
 * langsung muncul"), tidak perlu diklik.
 *
 *  · Pesanan — `GET /api/customers/{id}/card/orders` (`order.view`; cakupan "pesanan saya" + penanggung jawab tagih di
 *    server). Kolom: Nomor (pratinjau + Jejak, tanggal) · Sales (tim pesanan) · Status (dan pembayarannya) · Total · Sisa.
 *    Barang: Barang · Jumlah · Harga · Diskon · Subtotal · Terkirim; > 20 barang → "+n barang lagi" (pratinjau).
 *    Rekap Pengiriman per pesanan (cetak `delivery_note`) bila sudah ada kiriman.
 *  · Surat Jalan — `GET /api/customers/{id}/card/shipments` (`order.view` ATAU `wms.view`): satu baris = satu MUATAN
 *    (G1-E: satu SO × gudang × kendaraan) dengan "Pengiriman ke-n", tahap muatan, roll, nilai tagihan SJ. Barang:
 *    Barang · Jumlah · Roll · Harga pesanan. Cetak per muatan (jenis `shipment`, sumber = kepala nomor SJ). Nomor SJ
 *    belum punya jenis pratinjau → teks + Jejak (`04_POLA_UI` §4).
 * Nominal: kolom uang SELALU tampil; nilai yang disembunyikan server tiba sebagai "••••" → "Rp ••••" (12-NM-07).
 * Cetak/kirim lewat `DocumentActionsBar` (izin `document.print` + izin lihat modul jenis dokumen, `/pdf/doc-types`).
 * HP (G5-C, S15): dokumen yang sama tampil sebagai kartu (`KartuPesanan`, `KartuSj`), barangnya tetap langsung di bawahnya.
 * Lebar: pesanan 5 kolom dan surat jalan 6 kolom, barang di `<td colSpan>` — muat di pop-up (±1.370 px) dan halaman CRM
 * (±690 px). Dulu 7 kolom: Sisa dan Terkirim terpotong di layar 1366 (G5-C).
 */
import { Route } from "lucide-react";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { can } from "../../config/roles";
import useIsMobile from "../../hooks/useIsMobile";
import Button from "../../components/Button";
import { entityShortById } from "../../utils/entityLabel";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { DocPill } from "../finance/cards/partyCards";
import { CardItemLines, CardListBar, CardListBody, CardListFoot, ItemRow, useCardList } from "../finance/cards/cardListParts";
import { payStatusLabel } from "./crmUtils";

const PERAN_TAGIH = { penanggung_jawab: "Penanggung jawab tagih", co_sales: "Co-sales (melihat)" };

function TraceBtn({ docType, docId, number, testId }) {
  if (!docId) return null;
  return (
    <button type="button" className="icon-button ml-1 align-middle" title="Jejak Dokumen" aria-label={`Jejak dokumen ${number || ""}`}
      data-testid={testId} onClick={() => openTrace({ docType, docId, number })}>
      <Route size={13} aria-hidden="true" />
    </button>
  );
}

function Tim({ team, fallback }) {
  if (!team?.length) return <span>{fallback || "—"}</span>;
  return (
    <span className="block">
      {team.map((m, i) => (
        <span key={`${m.name}-${i}`} className="block whitespace-nowrap">
          {m.name || "Tanpa nama"}
          <span className="text-fs-12 text-kn-text-2">{m.role === "pic" ? " · PIC" : ""}{team.length > 1 ? ` · ${formatQty(m.split_pct)}%` : ""}</span>
        </span>
      ))}
    </span>
  );
}

const KOLOM_BARANG_PESANAN = [
  { key: "product", label: "Barang", render: (it) => (
    <span><span className="font-semibold">{it.product_name || "Tanpa nama"}</span>
      {it.sku && <span className="block text-kn-text-2">{it.sku}</span>}</span>) },
  { key: "quantity", label: "Jumlah", align: "right", render: (it) => `${formatQty(it.quantity)} ${it.unit || ""}`.trim() },
  { key: "price", label: "Harga", align: "right", render: (it) => formatCurrency(it.price) },
  { key: "discount", label: "Diskon", align: "right", render: (it) => (Number(it.discount_percent) > 0 ? `${formatQty(it.discount_percent)}%`
    : it.discount_amount ? formatCurrency(it.discount_amount) : "—") },
  { key: "subtotal", label: "Subtotal", align: "right", render: (it) => formatCurrency(it.subtotal) },
  { key: "shipped", label: "Terkirim", align: "right", render: (it) => `${formatQty(it.shipped_qty)} ${it.shipped_unit || it.unit || ""}`.trim() },
];

const KOLOM_BARANG_SJ = [
  { key: "product", label: "Barang", render: (it) => (
    <span><span className="font-semibold">{it.product_name || "Tanpa nama"}</span>
      {it.sku && <span className="block text-kn-text-2">{it.sku}</span>}</span>) },
  { key: "qty", label: "Jumlah", align: "right", render: (it) => `${formatQty(it.qty)} ${it.unit || ""}`.trim() },
  { key: "rolls", label: "Roll", align: "right", render: (it) => (it.rolls === null || it.rolls === undefined ? "—" : formatQty(it.rolls)) },
  { key: "price", label: "Harga pesanan", align: "right", render: (it) => (it.price === null || it.price === undefined
    ? (it.price_note || "—") : formatCurrency(it.price)) },
];

function OrdersBlock({ customer, currentUser, params, allPt }) {
  const perms = currentUser?.permissions;
  const nav = useAppNav();
  const { entities } = useEntityScope();
  const hp = useIsMobile(640);
  const list = useCardList(`/customers/${customer.id}/card/orders`, { tampilKey: "pesanan", params });
  const lihatPesanan = (o) => {
    if (canPreview(perms, "sales_order")) nav.openDocPreview({ docType: "sales_order", docId: o.id, number: o.number, entityId: o.entity_id });
    else openTrace({ docType: "sales_order", docId: o.id, number: o.number });
  };
  return (
    <section data-testid="customer-card-orders" aria-labelledby="customer-card-orders-title">
      <h4 id="customer-card-orders-title" className="mb-1 text-fs-13 font-bold text-kn-text">Pesanan</h4>
      <CardListBar testId="customer-card-orders" label="pesanan" total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={list.setTampil} />
      <CardListBody list={list} testId="customer-card-orders" empty="Belum ada pesanan." emptyOpen="Tidak ada pesanan terbuka.">
        {hp ? (
          <div className="rt-cards" data-testid="customer-card-orders-kartu">
            {list.items.map((o) => <KartuPesanan key={o.id} o={o} perms={perms} currentUser={currentUser} allPt={allPt} entities={entities} onMore={() => lihatPesanan(o)} />)}
          </div>
        ) : <div className="table-wrap">
          <table className="data-table head-wrap" data-testid="customer-card-orders-table">
            <thead><tr><th>Nomor</th><th>Sales</th><th>Status</th>
              <th className="text-right">Total</th><th className="text-right">Sisa</th></tr></thead>
            <tbody>
              {list.items.map((o) => (
                <OrderRows key={o.id} o={o} perms={perms} currentUser={currentUser} allPt={allPt} entities={entities}
                  onMore={() => lihatPesanan(o)} />
              ))}
            </tbody>
          </table>
        </div>}
      </CardListBody>
      <CardListFoot list={list} testId="customer-card-orders" label="pesanan" />
    </section>
  );
}

/** Baris barang di kartu HP: nama, lalu jumlah × harga dan nilainya. */
function BarangKartu({ rows, more, onMore, testId, sj = false }) {
  return (
    <div className="mt-1 border-l-2 border-kn-divider pl-2" data-testid={testId}>
      {!rows?.length && <p className="text-fs-12 text-kn-text-2">Tanpa baris barang.</p>}
      {(rows || []).map((it, i) => (
        <div key={`${it.product_id}-${i}`} className="py-1 text-fs-13">
          <p className="truncate font-semibold text-kn-text">{it.product_name || "Tanpa nama"}</p>
          <p className="flex justify-between gap-2 text-fs-12 text-kn-text-2">
            <span className="min-w-0 truncate tabular-nums">{formatQty(sj ? it.qty : it.quantity)} {it.unit}
              {sj ? (it.rolls ? ` · ${formatQty(it.rolls)} roll` : "") : Number(it.shipped_qty) > 0 ? ` · terkirim ${formatQty(it.shipped_qty)}` : ""}</span>
            <span className="shrink-0 tabular-nums">{it.price === null || it.price === undefined ? it.price_note || "" : `${formatCurrency(it.price)}/${it.unit || "satuan"}`}</span>
          </p>
        </div>
      ))}
      {more > 0 && (onMore ? <Button jenis="teks" kecil testId={`${testId}-more`} onClick={onMore}>+{more} barang lagi</Button>
        : <p className="py-1 text-fs-12 text-kn-text-2">+{more} barang lagi</p>)}
    </div>
  );
}

function KartuPesanan({ o, perms, currentUser, allPt, entities, onMore }) {
  const terkirim = (o.items || []).some((it) => Number(it.shipped_qty) > 0);
  const mati = ["cancelled", "draft", "expired", "rejected"].includes(o.status);
  return (
    <div className="rt-card" data-testid={`customer-card-order-${o.id}`}>
      <div className="rt-card-head">
        <span className="rt-card-title"><DocLink docType="sales_order" docId={o.id} number={o.number} entityId={o.entity_id} perms={perms}
          testId={`customer-card-order-doc-${o.id}`} /></span>
        <span className="rt-card-amount">{formatCurrency(o.grand_total)}</span>
      </div>
      <div className="rt-card-line">
        <span className="rt-card-sub">{formatDate(o.created_at)}{allPt && o.entity_id ? ` · PT ${entityShortById(entities, o.entity_id, "")}` : ""}</span>
        <span className="rt-card-badges"><span><DocPill status={o.status} /></span></span>
      </div>
      {!mati && <p className="text-fs-13 text-kn-text-2">{payStatusLabel(o.payment_status)} · sisa <b className="tabular-nums text-kn-text">{formatCurrency(o.outstanding)}</b></p>}
      <BarangKartu rows={o.items} more={o.items_more} onMore={onMore} testId={`customer-card-order-items-${o.id}`} />
      {terkirim && (
        <div className="rt-card-actions items-center text-fs-12 text-kn-text-2">
          Rekap Pengiriman
          <DocumentActionsBar docType="delivery_note" sourceId={o.id} entityId={o.entity_id} number={o.number} label="Rekap Pengiriman"
            esignable={false} currentUser={currentUser} compact autoCheckSignature={false} status={o.status} />
        </div>
      )}
    </div>
  );
}

function KartuSj({ s, perms, currentUser, allPt, entities }) {
  const nav = useAppNav();
  const id = s.head_id;
  return (
    <div className="rt-card" data-testid={`customer-card-shipment-${id}`}>
      <div className="rt-card-head">
        <span className="rt-card-title">{s.shipment_no || "SJ tanpa nomor"}</span>
        <span className="rt-card-amount">{formatCurrency(s.billed_amount)}</span>
      </div>
      <div className="rt-card-line">
        <span className="rt-card-sub">{formatDate(s.date)}{s.seq ? ` · kiriman ke-${s.seq}` : ""}{allPt && s.entity_id ? ` · PT ${entityShortById(entities, s.entity_id, "")}` : ""}</span>
        <span className="rt-card-badges"><span><DocPill status={s.status === "cancelled" ? "cancelled" : s.stage || "open"}
          label={s.status === "cancelled" ? docStatusLabel("cancelled") : s.stage_label} /></span></span>
      </div>
      <p className="text-fs-13 text-kn-text-2">Pesanan <DocLink docType="sales_order" docId={s.order_id} number={s.order_number} entityId={s.entity_id} perms={perms}
        testId={`customer-card-shipment-order-${id}`} />{s.warehouse_name ? ` · ${s.warehouse_name}` : ""}</p>
      <BarangKartu sj rows={s.items} more={s.items_more} testId={`customer-card-shipment-items-${id}`}
        onMore={nav.previewsEnabled && canPreview(perms, "sales_order")
          ? () => nav.openDocPreview({ docType: "sales_order", docId: s.order_id, number: s.order_number, entityId: s.entity_id }) : undefined} />
      <div className="rt-card-actions">
        <DocumentActionsBar docType="shipment" sourceId={id} entityId={s.entity_id} number={s.shipment_no} label="Surat Jalan" esignable
          currentUser={currentUser} compact autoCheckSignature={false} status={s.status} />
      </div>
    </div>
  );
}

function OrderRows({ o, perms, currentUser, allPt, entities, onMore }) {
  const terkirim = (o.items || []).some((it) => Number(it.shipped_qty) > 0);
  const mati = ["cancelled", "draft", "expired", "rejected"].includes(o.status);
  return (
    <>
      <tr data-testid={`customer-card-order-${o.id}`}>
        <td className="whitespace-nowrap">
          <DocLink docType="sales_order" docId={o.id} number={o.number} entityId={o.entity_id} perms={perms}
            className="font-semibold" testId={`customer-card-order-doc-${o.id}`} />
          <TraceBtn docType="sales_order" docId={o.id} number={o.number} testId={`customer-card-order-trace-${o.id}`} />
          <span className="block text-fs-12 text-kn-text-2">{formatDate(o.created_at)}{allPt && o.entity_id ? ` · PT ${entityShortById(entities, o.entity_id, "")}` : ""}</span>
          {o.peran_tagih && <span className="block text-fs-12 text-kn-text-2" data-testid={`customer-card-order-peran-${o.id}`}>{PERAN_TAGIH[o.peran_tagih] || ""}</span>}
        </td>
        <td><Tim team={o.team} fallback={o.sales_name} /></td>
        <td><DocPill status={o.status} />
          {!mati && <span className="mt-0.5 block whitespace-nowrap text-fs-12 text-kn-text-2">{payStatusLabel(o.payment_status)}</span>}</td>
        <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(o.grand_total)}</td>
        <td className="whitespace-nowrap text-right font-semibold tabular-nums" data-testid={`customer-card-order-sisa-${o.id}`}>
          {mati ? "—" : formatCurrency(o.outstanding)}</td>
      </tr>
      <ItemRow colSpan={5} testId={`customer-card-order-items-${o.id}`}>
        <CardItemLines testId={`customer-card-order-items-${o.id}-lines`} columns={KOLOM_BARANG_PESANAN} rows={o.items || []}
          more={o.items_more} onMore={onMore} />
        {terkirim && (
          <div className="mt-1 flex flex-wrap items-center justify-end gap-2 text-fs-12 text-kn-text-2">
            Rekap Pengiriman
            <DocumentActionsBar docType="delivery_note" sourceId={o.id} entityId={o.entity_id} number={o.number}
              label="Rekap Pengiriman" esignable={false} currentUser={currentUser} compact autoCheckSignature={false}
              status={o.status} />
          </div>
        )}
      </ItemRow>
    </>
  );
}

function ShipmentsBlock({ customer, currentUser, params, allPt }) {
  const perms = currentUser?.permissions;
  const { entities } = useEntityScope();
  const hp = useIsMobile(640);
  const list = useCardList(`/customers/${customer.id}/card/shipments`, { tampilKey: "sj", params });
  return (
    <section data-testid="customer-card-shipments" aria-labelledby="customer-card-shipments-title">
      <h4 id="customer-card-shipments-title" className="mb-1 text-fs-13 font-bold text-kn-text">Surat Jalan</h4>
      <CardListBar testId="customer-card-shipments" label="surat jalan" total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={list.setTampil} placeholder="Cari nomor SJ, pesanan, atau barang" />
      <CardListBody list={list} testId="customer-card-shipments" empty="Belum ada surat jalan."
        emptyOpen="Tidak ada surat jalan untuk pesanan terbuka.">
        {hp ? (
          <div className="rt-cards" data-testid="customer-card-shipments-kartu">
            {list.items.map((s) => <KartuSj key={s.key} s={s} perms={perms} currentUser={currentUser} allPt={allPt} entities={entities} />)}
          </div>
        ) : <div className="table-wrap">
          <table className="data-table head-wrap" data-testid="customer-card-shipments-table">
            <thead><tr><th>Nomor SJ</th><th>Pesanan</th><th>Gudang</th><th>Status</th>
              <th className="text-right">Roll</th><th className="text-right">Nilai tagihan</th></tr></thead>
            <tbody>
              {list.items.map((s) => (
                <ShipmentRows key={s.key} s={s} perms={perms} currentUser={currentUser} allPt={allPt} entities={entities} />
              ))}
            </tbody>
          </table>
        </div>}
      </CardListBody>
      <CardListFoot list={list} testId="customer-card-shipments" label="surat jalan" />
    </section>
  );
}

function ShipmentRows({ s, perms, currentUser, allPt, entities }) {
  const id = s.head_id;
  return (
    <>
      <tr data-testid={`customer-card-shipment-${id}`}>
        <td className="whitespace-nowrap">
          <span className="font-semibold">{s.shipment_no || "SJ tanpa nomor"}</span>
          <TraceBtn docType="shipment" docId={id} number={s.shipment_no} testId={`customer-card-shipment-trace-${id}`} />
          {s.seq ? <span className="block text-fs-12 text-kn-text-2" data-testid={`customer-card-shipment-seq-${id}`}>Pengiriman ke-{s.seq}</span> : null}
          <span className="block text-fs-12 text-kn-text-2">{formatDate(s.date)}{allPt && s.entity_id ? ` · PT ${entityShortById(entities, s.entity_id, "")}` : ""}</span>
        </td>
        <td className="whitespace-nowrap">
          <DocLink docType="sales_order" docId={s.order_id} number={s.order_number} entityId={s.entity_id} perms={perms}
            className="font-semibold" testId={`customer-card-shipment-order-${id}`} />
        </td>
        <td>{s.warehouse_name || "—"}</td>
        <td><DocPill status={s.status === "cancelled" ? "cancelled" : s.stage || "open"}
          label={s.status === "cancelled" ? docStatusLabel("cancelled") : s.stage_label} /></td>
        <td className="whitespace-nowrap text-right tabular-nums">{s.qty_rolls === null || s.qty_rolls === undefined ? "—" : formatQty(s.qty_rolls)}</td>
        <td className="whitespace-nowrap text-right tabular-nums" data-testid={`customer-card-shipment-billed-${id}`}>{formatCurrency(s.billed_amount)}</td>
      </tr>
      <ItemRow colSpan={6} testId={`customer-card-shipment-items-${id}`}>
        <CardItemLines testId={`customer-card-shipment-items-${id}-lines`} columns={KOLOM_BARANG_SJ} rows={s.items || []}
          more={s.items_more} onMore={() => openTrace({ docType: "shipment", docId: id, number: s.shipment_no })} />
        <div className="mt-1 flex justify-end">
          <DocumentActionsBar docType="shipment" sourceId={id} entityId={s.entity_id} number={s.shipment_no}
            label="Surat Jalan" esignable currentUser={currentUser} compact autoCheckSignature={false} status={s.status} />
        </div>
      </ItemRow>
    </>
  );
}

export default function CustomerOrdersShipments({ customer, currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const canOrders = can(perms, "order", "view");                     // = GET /customers/{id}/card/orders
  const canShip = canOrders || can(perms, "wms", "view");            // = GET /customers/{id}/card/shipments
  const allPt = !selectedEntity || selectedEntity === "all";
  const params = allPt ? {} : { entity_id: selectedEntity };
  return (
    <div className="grid gap-4" data-testid="customer-card-orders-shipments">
      {canOrders && <OrdersBlock customer={customer} currentUser={currentUser} params={params} allPt={allPt} />}
      {canShip && <ShipmentsBlock customer={customer} currentUser={currentUser} params={params} allPt={allPt} />}
    </div>
  );
}
