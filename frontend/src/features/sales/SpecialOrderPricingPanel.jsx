/**
 * Harga final Pesanan Khusus.
 * UAT 24 Okt (P2, arahan pemilik SO-12):
 *  · Dasar harga per item: item ber-induk → harga Grade A induk; tanpa induk → harga diisi PIC Special Order
 *    (`od_pricing.set_price`); kontrak + margin hanya pembanding laba untuk pemegang `od_pricing.view_cost`.
 *  · Kunci harga oleh Admin Sales/Manajer/Admin (`od_pricing.lock`) → SO langsung lahir, pengadaan menyusul.
 *  · Sales melihat harga final & mengajukan "harga nego" lewat mekanisme harga khusus SO (diputus Manajer);
 *    selama nego belum beres, realisasi pengadaan ditahan.
 */
import { terbitkanPesananKhusus } from "./terbitkanPesananKhusus";
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { askReason } from "@/services/confirmService";
import { fmtNum, fmtDate, fmtDay, docStatus } from "./SpecialOrderShared";
import { can } from "../../config/roles";
import { notifySuccess } from "../../utils/feedback";
import { formatCurrency, formatQty } from "../../utils/formatters";
import SiteSelect from "../../components/SiteSelect";
import MoneyInput from "../../components/MoneyInput";
import DecimalInput from "../../components/DecimalInput";
import { IsiHppPerkiraan, TandaPerkiraan } from "../catalog/HargaPokok";
import { tampilAngka } from "../../utils/decimalInput";

const NEGO_STATUS = { pending: "Menunggu Manajer", approved: "Disetujui", rejected: "Ditolak", superseded: "Diganti pengajuan baru", cancelled: "Lanjut harga normal" };
const numMap = (m) => Object.fromEntries(Object.entries(m).filter(([, v]) => v !== "" && v != null && !Number.isNaN(Number(v))).map(([k, v]) => [k, Number(v)]));

export default function SpecialOrderPricingPanel({ order, currentUser, onUpdated }) {
  const saved = (order.chain || {}).pricing || {};
  const locked = !!saved.locked;
  const accd = order.customer_decision === "acc";
  const perms = currentUser?.permissions;
  const canLock = can(perms, "od_pricing", "lock") && can(perms, "order", "update") && accd && !locked && order.status !== "cancelled";
  const canSetPrice = can(perms, "od_pricing", "set_price");
  const canSeeCost = can(perms, "od_pricing", "view_cost");
  // PR-T7 — tombol dari izin endpoint-nya: realisasi pengadaan `POST /special-orders/{id}/procure` =
  // purchase_requisition.create + od_fulfillment.realize (dulu juga "hanya Manajer/Admin bila ada catatan pengadaan" —
  // aturan nama peran yang tidak ada di server); buka kunci harga `POST …/unlock-price` = order.update + od_pricing.unlock.
  const canProcure = can(perms, "purchase_requisition", "create") && can(perms, "od_fulfillment", "realize");
  const canNego = can(perms, "order", "update");
  const [margin, setMargin] = useState(saved.margin_pct ?? 30);
  const [itemMargins, setItemMargins] = useState({});
  const [itemPrices, setItemPrices] = useState({});   // harga PIC per satuan item (item tanpa induk)
  const [unitPrice, setUnitPrice] = useState("");      // OD satu item tanpa induk
  const [pv, setPv] = useState(saved);
  const multi = pv.mode === "items" && Array.isArray(pv.items);
  // G1-H — sesudah menjadi pesanan penjualan, jumlah & total di sini = yang berlaku (barang batal, sisa ditutup), dihitung server.
  const berlaku = locked && order.nilai?.dari_so ? order.nilai : null;
  const satu = berlaku?.baris?.length === 1 ? berlaku.baris[0] : null;
  const [note, setNote] = useState("");
  const [siteId, setSiteId] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => { setPv(saved); if (saved.margin_pct != null) setMargin(saved.margin_pct); }, [saved.locked, saved.margin_pct, saved.cost_price]); // eslint-disable-line

  const key = JSON.stringify([itemMargins, itemPrices, unitPrice]);
  useEffect(() => {
    if (!accd && !locked) return undefined;
    let stale = false;   // hanya respons untuk input terakhir yang dipakai
    const t = setTimeout(async () => {
      try {
        const params = locked ? {} : { margin_pct: margin, item_margins: JSON.stringify(numMap(itemMargins)), item_prices: JSON.stringify(numMap(itemPrices)) };
        if (!locked && unitPrice !== "" && !Number.isNaN(Number(unitPrice))) params.unit_price = Number(unitPrice);
        const r = await axios.get(`${API}/special-orders/${order.id}/pricing`, { params });
        if (!stale) setPv(r.data);
      } catch { /* biarkan */ }
    }, 250);
    return () => { stale = true; clearTimeout(t); };
  }, [margin, key, order.id, locked, accd, reload]); // eslint-disable-line

  const refresh = async () => {
    const r = await axios.get(`${API}/special-orders/${order.id}`);
    onUpdated?.(r.data);
    setReload((n) => n + 1);
  };
  const lock = async () => {
    setBusy(true); setErr("");
    try {
      const body = { margin_pct: Number(margin), item_margins: numMap(itemMargins), note, site_id: siteId };
      if (canSetPrice) { body.item_prices = numMap(itemPrices); if (unitPrice !== "") body.unit_price = Number(unitPrice); }
      const r = await axios.post(`${API}/special-orders/${order.id}/lock-price`, body);
      onUpdated?.(r.data.special_order);
      const od = r.data.special_order || {};
      // PG-005 — harganya terkunci tetapi pesanannya belum jadi: dikatakan sebagai galat, bukan kabar berhasil
      if (r.data.pesanan_gagal) setErr(`Harga sudah dikunci, tetapi pesanan penjualannya belum terbentuk. ${r.data.pesanan_gagal} Sesudah beres, tekan Buat pesanan penjualan.`);
      else notifySuccess("Harga dikunci", `${order.number}, total ${formatCurrency(r.data.pricing?.total || od.total_amount)}.`
        + (od.linked_sales_order_number ? ` SO ${od.linked_sales_order_number} terbit. Sales bisa mengajukan harga nego sebelum PO.` : ""));
    }
    catch (e) { setErr(apiErrorText(e, "Harga gagal dikunci.")); } finally { setBusy(false); }
  };
  const buatPesanan = async () => {
    setBusy(true); setErr("");
    try { const r = await terbitkanPesananKhusus(order.id); notifySuccess(`Pesanan ${r.sales_order?.number || ""} dibuat.`); await refresh(); }
    catch (e) { setErr(apiErrorText(e, "Pesanan penjualan belum bisa dibuat.")); } finally { setBusy(false); }
  };
  const savePic = async () => {
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/special-orders/${order.id}/pic-prices`, { item_prices: numMap(itemPrices), unit_price: unitPrice === "" ? null : Number(unitPrice) });
      notifySuccess("Harga PIC disimpan", "Pengunci harga memakai harga ini untuk item tanpa induk.");
      setReload((n) => n + 1);
    } catch (e) { setErr(apiErrorText(e, "Harga PIC gagal disimpan.")); } finally { setBusy(false); }
  };
  const unlock = async () => {
    const reason = await askReason({ title: `Buka kunci harga ${order.number}?`, danger: true, testId: "od-price-unlock-confirm" });
    if (!reason) return;
    setBusy(true); setErr("");
    try { const r = await axios.post(`${API}/special-orders/${order.id}/unlock-price`, { reason }); onUpdated?.(r.data); }
    catch (e) { setErr(apiErrorText(e, "Kunci harga gagal dibuka.")); } finally { setBusy(false); }
  };
  const procure = async () => {
    setBusy(true); setErr("");
    try { const r = await axios.post(`${API}/special-orders/${order.id}/procure`, { warehouse_id: order.procurement_warehouse_id || "" }); onUpdated?.(r.data.special_order); setReload((n) => n + 1); }
    catch (e) { setErr(apiErrorText(e, "Pembelian gagal dibuat.")); } finally { setBusy(false); }
  };
  const pos = (order.chain || {}).po || [];
  const po = pos.find((p) => p.status !== "cancelled") || pos[0];
  const nego = pv.nego || {};
  const priceInput = (it) => !locked && canSetPrice && it && ["cost_margin", "pic"].includes(it.basis);

  if (!accd && !locked) {
    return (
      <Kotak testId="od-pricing" judul="Harga final">
        <p className="text-fs-13 text-kn-text-2" data-testid="od-pricing-waiting">
          Menunggu persetujuan pelanggan. Barang dari induk produk memakai harga Grade A induknya; barang tanpa induk diisi PIC Special Order.
        </p>
      </Kotak>
    );
  }
  const poAktif = pos.filter((p) => p.status !== "cancelled");
  return (
    <Kotak testId="od-pricing" judul="Harga final" kelasIsi="space-y-3 text-fs-13"
      kanan={locked ? <StatusBadge testId="od-price-locked" tone="success" icon="lock" label={`Dikunci ${saved.locked_by}, ${fmtDate(saved.locked_at)}`} />
        : <StatusBadge testId="od-price-open" tone="warning" label="Belum dikunci" />}>
      {!locked && canSeeCost && (pv.needs_pic || (!multi && pv.basis === "cost_margin")) && (
        <label className="block"><span className="field-label">Margin usulan untuk barang tanpa induk (%)</span>
          <DecimalInput min="0" max="500" className="field w-28 text-right" value={margin}
            onChange={(v) => setMargin(v)} disabled={!canLock && !canSetPrice} data-testid="od-price-margin" />
          <span className="mt-1 block text-fs-12 text-kn-text-2">Hanya usulan. Harga final barang tanpa induk diputus PIC.</span>
        </label>
      )}
      {multi ? (
        <ItemPricingTable pv={pv} berlaku={berlaku} locked={locked} canSeeCost={canSeeCost} priceInput={priceInput} margin={margin}
          itemMargins={itemMargins} onItemMargin={(id, v) => setItemMargins((m) => ({ ...m, [id]: v }))}
          itemPrices={itemPrices} onItemPrice={(id, v) => setItemPrices((m) => ({ ...m, [id]: v }))} />
      ) : (
        <div className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">
          <Cell label="Dasar harga" testId="od-price-basis"><Basis it={pv} /><Ket>{pv.ref_sku ? `acuan ${pv.ref_sku}. ` : ""}{pv.basis_note}</Ket></Cell>
          {canSeeCost && <Cell label={{ makloon: "Biaya barang (bahan + jasa)", beli: "Harga beli (PO)" }[pv.cost_kind] || "Harga kontrak supplier"} testId="od-price-cost">{pv.cost_price ? <>Rp {fmtNum(pv.cost_price)}/{pv.base_unit || pv.unit}</> : "belum ada"}<RincianBiaya it={pv} />
            <Ket>{[pv.supplier_name, pv.contract_number, !pv.cost_incomplete && `pembanding Rp ${fmtNum(pv.comparator_unit_price)}`, pv.margin_actual_pct != null && `Perkiraan laba ${fmtNum(pv.margin_actual_pct)}%`].filter(Boolean).join(", ") || "—"}</Ket></Cell>}
          <Cell label="Harga final per satuan" testId="od-price-final">
            {priceInput(pv) ? (
              <span className="inline-flex items-center gap-1">Rp <MoneyInput aria-label="Harga final per satuan" className="field w-32 text-right" placeholder={String(Math.round((pv.final_unit_price || 0) * (pv.unit_factor || 1)))}
                value={unitPrice} onChange={(v) => setUnitPrice(v)} testId="od-price-pic-unit" showPreview={false} />/{pv.unit}</span>
            ) : <><b>Rp {fmtNum(pv.price_per_unit || pv.final_unit_price)}</b>/{pv.unit}</>}
            {canSeeCost && pv.loss && <span className="block text-fs-12 text-kn-danger-text" data-testid="od-price-loss">di bawah biaya barang, Manajer diberi peringatan</span>}
          </Cell>
          <Cell label={`Total (${formatQty(satu ? satu.quantity : pv.quantity)} ${pv.unit})`} testId="od-price-total"><b>Rp {fmtNum(satu ? satu.line_total : pv.total)}</b>
            {satu?.keterangan && <Ket>{satu.keterangan}</Ket>}</Cell>
        </div>
      )}
      {canSeeCost && pv.actual_profit && (
        <p data-testid="od-actual-profit">Laba nyata <b className={pv.actual_profit.profit < 0 ? "text-kn-danger-text" : ""}>Rp {fmtNum(pv.actual_profit.profit)} ({fmtNum(pv.actual_profit.pct)}%)</b>
          <Ket>Nilai pesanan sebelum PPN Rp {fmtNum(pv.actual_profit.revenue)} dikurangi HPP barang yang sudah dikirim Rp {fmtNum(pv.actual_profit.cogs)}{pv.actual_profit.ongkir ? ` dan ongkir yang ditanggung KN Rp ${fmtNum(pv.actual_profit.ongkir)}` : ""}{pv.actual_profit.ongkir_belum_ditagih ? ` (Rp ${fmtNum(pv.actual_profit.ongkir_belum_ditagih)} belum ditagih ke pelanggan)` : ""}. Retur belum dihitung.</Ket></p>
      )}
      {!multi && pv.product_sku && <p className="text-kn-text-2">SKU eksklusif {pv.product_sku}. Harga jualnya di master produk mengikuti harga final saat dikunci atau nego disetujui.</p>}
      {!locked && pv.unit_blocker && <p className="notice-bar warning" data-testid="od-price-unit-blocker">{pv.unit_blocker}</p>}
      <ErrorNotice message={err} testId="od-price-error" />
      {canLock && (
        <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-2">
          <SiteSelect testId="od-price-site" value={siteId} onChange={setSiteId} required={false}
            entityId={order.entity_id || ""} label="Lokasi kirim pengadaan (kosong = lokasi bawaan PT)" />
          <label className="block"><span className="field-label">Catatan (opsional)</span>
            <input className="field w-full" value={note} onChange={(e) => setNote(e.target.value)} data-testid="od-price-note" /></label>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {!locked && canSetPrice && (multi ? pv.items?.some(priceInput) : priceInput(pv)) && (
          <Button disabled={busy} onClick={savePic} testId="od-price-pic-save">Simpan harga PIC</Button>
        )}
        {canLock && (
          <Button jenis="utama" sibuk={busy} disabled={multi ? !pv.ready : !!pv.unit_blocker || !(pv.cost_price || pv.cost_incomplete) || !(pv.final_unit_price > 0)} onClick={lock} testId="od-price-lock-button">Kunci harga &amp; buat SO</Button>
        )}
        {!locked && accd && !canLock && <span className="text-kn-text-2" data-testid="od-price-lock-hint">Harga dikunci Admin Sales atau Manajer.</span>}
        {locked && can(perms, "order", "update") && can(perms, "od_pricing", "unlock") && !order.linked_pr_id && !order.linked_sales_order_id && !order.linked_po_id && !order.linked_mko_id && (
          <Button disabled={busy} onClick={unlock} testId="od-price-unlock-button">Buka kunci harga</Button>
        )}
        {locked && !order.linked_sales_order_id && can(perms, "order", "update") && <Button jenis="utama" sibuk={busy} onClick={buatPesanan} testId="od-price-buat-pesanan">Buat pesanan penjualan</Button>}
        {saved.unlocked_at && !locked && <span className="text-kn-warning-text">Dibuka {saved.unlocked_by}: {saved.unlock_reason}</span>}
      </div>
      {locked && <NegoBox orderId={order.id} nego={nego} canNego={canNego} onChanged={refresh} />}
      {locked && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-kn-divider pt-3" data-testid="od-procurement">
          {po && <span data-testid="od-po-chip">{poAktif.length > 1 ? `${poAktif.length} PO` : [`PO ${po.po_number}`, po.supplier_name, docStatus(po.status), po.expected_delivery_date && `tiba ${fmtDay(po.expected_delivery_date)}`].filter(Boolean).join(", ")}</span>}
          {order.linked_mko_id && <span data-testid="od-mko-chip">Order makloon {order.linked_mko_number}</span>}
          {!po && !order.linked_mko_id && <span className="text-kn-warning-text" data-testid="od-po-missing">{nego.block || `Pengadaan belum direalisasi${order.procurement_note ? `: ${order.procurement_note}` : order.procurement_error ? `: ${order.procurement_error}` : ""}`}</span>}
          {!po && !order.linked_mko_id && canProcure && (
            <Button sibuk={busy} disabled={!!nego.block} title={nego.block || ""} onClick={procure} testId="od-procure-button">Realisasi pengadaan</Button>
          )}
        </div>
      )}
    </Kotak>
  );
}

const Ket = ({ children }) => <span className="block whitespace-normal text-fs-12 font-normal text-kn-text-2">{children}</span>;

/** G1-H (X1-04) — jalur makloon: biaya barang = bahan + jasa; bagian yang belum diketahui disebutkan, laba tidak ditampilkan.
    `cost_at_lock` = jalurnya diganti sesudah harga dikunci, biayanya sudah dihitung ulang. */
function RincianBiaya({ it }) {
  const bagian = (v) => (v == null ? "belum ada" : `Rp ${fmtNum(v)}`);
  const beli = it?.cost_kind === "beli";
  const lama = it?.cost_at_lock && it.cost_at_lock.cost_kind !== it.cost_kind ? it.cost_at_lock : null;
  if (it?.cost_kind !== "makloon" && !it?.cost_incomplete && !lama) return null;
  return (
    <span className="block whitespace-normal text-fs-12 font-normal text-kn-text-2" data-testid="od-price-cost-rinci">
      {it.cost_estimated && <span className="mr-1"><TandaPerkiraan testId="od-price-cost-perkiraan" /></span>}
      {it.cost_kind === "makloon" && <>bahan {bagian(it.material_cost_unit)} + jasa {bagian(it.service_cost_unit)}</>}
      {it.cost_incomplete && <span className="block text-kn-warning-text" data-testid="od-price-cost-kurang">{it.cost_note}. Laba belum bisa dihitung.</span>}
      {it.cost_missing_product_id && <IsiHppPerkiraan bahan={{ product_id: it.cost_missing_product_id }} testId="od-price-isi-hpp" />}
      {lama && <span className="block text-kn-warning-text" data-testid="od-price-cost-ganti">{beli ? "Mengikuti harga beli di PO" : "Dihitung ulang karena jalurnya diganti sesudah harga dikunci"} (saat dikunci {lama.cost_price ? `Rp ${fmtNum(lama.cost_price)}` : "belum ada"}).</span>}
    </span>
  );
}

const Basis = ({ it }) => (it?.basis ? <span data-testid="od-price-basis-chip">{it.basis_label}</span> : <span className="text-kn-text-2">—</span>);

/** Rincian harga per item OD: dasar harga (Grade A induk / PIC / usulan), harga final, total; biaya hanya untuk view_cost. */
function ItemPricingTable({ pv, berlaku, locked, canSeeCost, priceInput, margin, itemMargins, onItemMargin, itemPrices, onItemPrice }) {
  const kini = (it) => berlaku?.baris?.find((b) => b.item_id && b.item_id === it.item_id) || it;
  const KOLOM = [
    { key: "barang", header: "Barang", mobile: "title", wrap: true, render: (it) => <span>{it.line_no}. {it.description}
      <Ket>{[it.product_sku || "SKU belum ada", canSeeCost && it.supplier_name, it.sample_number].filter(Boolean).join(", ")}</Ket></span> },
    { key: "qty", header: "Jumlah", align: "right", render: (it) => <span data-testid={`od-price-item-qty-${it.line_no}`}>{formatQty(kini(it).quantity)} {it.unit}{kini(it).keterangan && <Ket>{kini(it).keterangan}</Ket>}</span> },
    { key: "dasar", header: "Dasar harga", render: (it) => <span><Basis it={it} /><Ket>{it.ref_sku ? `acuan ${it.ref_sku}` : it.basis_note}</Ket></span> },
    canSeeCost && { key: "biaya", header: pv.items.some((it) => ["makloon", "beli"].includes(it.cost_kind)) ? "Biaya" : "Harga kontrak", align: "right", render: (it) => (it.cost_price || it.cost_incomplete ? (
      <span>{it.cost_price ? `Rp ${fmtNum(it.cost_price)}/${it.base_unit || it.unit}` : "belum ada"}<RincianBiaya it={it} />
        {!it.cost_incomplete && <Ket>pembanding Rp {fmtNum(it.comparator_unit_price)}{it.margin_actual_pct != null ? `. Perkiraan laba ${fmtNum(it.margin_actual_pct)}%` : ""}</Ket>}</span>
    ) : "—") },
    canSeeCost && !locked && { key: "margin", header: "Margin usulan (%)", align: "right", render: (it) => (it.basis === "cost_margin" ? (
      <DecimalInput min="0" max="500" className="field w-20 text-right" placeholder={tampilAngka(margin)} aria-label={`Margin usulan ${it.description} (%)`}
        value={itemMargins[it.item_id] ?? ""} onChange={(v) => onItemMargin(it.item_id, v)} data-testid={`od-price-item-margin-${it.line_no}`} />
    ) : "—") },
    { key: "harga", header: "Harga final", align: "right", render: (it) => (
      <span data-testid={`od-price-item-unit-${it.line_no}`}>
        {priceInput(it) ? (
          <MoneyInput className="field w-28 text-right" placeholder={String(Math.round(it.price_per_unit || 0))} aria-label={`Harga final ${it.description}`}
            value={itemPrices[it.item_id] ?? ""} onChange={(v) => onItemPrice(it.item_id, v)} testId={`od-price-item-pic-${it.line_no}`} showPreview={false} />
        ) : it.price_per_unit ? `Rp ${fmtNum(it.price_per_unit)}` : "—"}/{it.unit}
        {canSeeCost && it.loss && <span className="block text-fs-12 text-kn-danger-text">{{ makloon: "di bawah biaya", beli: "di bawah harga beli" }[it.cost_kind] || "di bawah kontrak"}</span>}
        {it.negotiated && <Ket>nego dari Rp {fmtNum(it.negotiated.previous_price_per_unit)}</Ket>}
      </span>
    ) },
    { key: "total", header: "Total", align: "right", mobile: "amount", render: (it) => <b data-testid={`od-price-item-total-${it.line_no}`}>Rp {fmtNum(berlaku ? kini(it).line_total ?? it.total : it.total)}</b> },
    { key: "status", header: "Status", wrap: true, mobileWrap: true, render: (it) => (locked ? "Terkunci" : it.ready ? "Siap"
      : <span className="text-kn-danger-text" data-testid={`od-price-item-blocker-${it.line_no}`}>{(it.blockers || []).join(", ")}</span>) },
  ].filter(Boolean);
  return (
    <div className="space-y-2" data-testid="od-price-items">
      <ResponsiveTable testId="od-price-table" columns={KOLOM} rows={pv.items} rowKey={(it) => it.item_id || it.key} rowTestId={(it) => `od-price-item-row-${it.line_no}`} what="barang" cardFields={8} />
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="text-kn-text-2">{pv.items.length} barang{pv.target_total ? `, target pelanggan Rp ${fmtNum(pv.target_total)}` : ""}</span>
        <span className="text-right" data-testid="od-price-items-total">Total <b className="text-fs-16 tabular-nums">Rp {fmtNum(berlaku ? berlaku.subtotal : pv.total)}</b>
          {berlaku?.keterangan && <Ket>Nilai pesanan Rp {fmtNum(berlaku.grand_total)}. {berlaku.keterangan}</Ket>}</span>
      </div>
      {!locked && !pv.ready && (
        <p className="notice-bar warning" data-testid="od-price-items-not-ready">
          Harga belum bisa dikunci: semua barang harus punya SKU hasil dan harga kontrak.
        </p>
      )}
    </div>
  );
}

/** P2.2 — nego harga per baris SO tertaut (mekanisme harga khusus SO, diputus Manajer; lantai = harga kontrak). */
function NegoBox({ orderId, nego, canNego, onChanged }) {
  const [open, setOpen] = useState("");
  const [price, setPrice] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!nego?.so_id) return null;
  const entriesOf = (ln) => (nego.entries || []).filter((e) => (ln.special_order_item_id ? e.special_order_item_id === ln.special_order_item_id : e.product_id === ln.product_id));
  const soOpen = ["reserved", "waiting_approval", "waiting_stock", "draft"].includes(nego.so_status);
  const submit = async (ln) => {
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/sales-orders/${nego.so_id}/request-special-price`, {
        special_order_item_id: ln.special_order_item_id || "", product_id: ln.product_id, requested_price: Number(price), reason });
      notifySuccess("Harga nego diajukan", "Menunggu keputusan Manajer di Pusat Persetujuan.");
      setOpen(""); setPrice(""); setReason("");
      onChanged?.();
    } catch (e) { setErr(apiErrorText(e, "Harga nego gagal diajukan.")); } finally { setBusy(false); }
  };
  const continueNormal = async (entry) => {
    setBusy(true); setErr("");
    try { await axios.post(`${API}/sales-orders/${nego.so_id}/approvals/${entry.id}/continue-normal-price`, {}); onChanged?.(); }
    catch (e) { setErr(apiErrorText(e, "Gagal kembali ke harga normal.")); } finally { setBusy(false); }
  };
  return (
    <div className="border-t border-kn-divider pt-3" data-testid="od-nego">
      <h4 className="mb-1 font-semibold">Harga nego pesanan {nego.so_number}</h4>
      <div className="divide-y divide-kn-divider">
        {(nego.lines || []).map((ln) => {
          const rows = entriesOf(ln);
          const pending = rows.find((e) => e.status === "pending");
          const rejected = rows.find((e) => e.status === "rejected");
          const k = `${ln.index}`;
          return (
            <div key={k} className="space-y-1.5 py-2" data-testid={`od-nego-line-${ln.index}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>{ln.product_name}, {formatQty(ln.quantity)} {ln.unit}, Rp {fmtNum(ln.price)}/{ln.unit}{ln.price_source === "special_approval" ? " (harga nego)" : ""}</span>
                {canNego && soOpen && !pending && open !== k && (
                  <Button kecil onClick={() => { setOpen(k); setErr(""); }} testId={`od-nego-open-${ln.index}`}>Ajukan harga nego</Button>
                )}
              </div>
              {rows.filter((e) => ["pending", "rejected", "approved"].includes(e.status)).slice(-2).map((e) => (
                <p key={e.id} className={`text-fs-12 ${e.status === "rejected" ? "text-kn-danger-text" : e.status === "pending" ? "text-kn-warning-text" : "text-kn-success-text"}`}>
                  {NEGO_STATUS[e.status] || e.status}: Rp {fmtNum(e.requested_price)}, diajukan {e.requested_by}{e.decided_by ? `, diputus ${e.decided_by}` : ""}{e.decision_notes ? ` (${e.decision_notes})` : ""}
                </p>
              ))}
              {rejected && canNego && !pending && (
                <Button kecil disabled={busy} onClick={() => continueNormal(rejected)} testId={`od-nego-normal-${ln.index}`}>Lanjut harga normal</Button>
              )}
              {open === k && (
                <div className="flex flex-wrap items-end gap-2">
                  <label className="block"><span className="field-label">Harga nego (Rp/{ln.unit})</span>
                    <MoneyInput className="field w-36 text-right" value={price} onChange={(v) => setPrice(v)} placeholder={tampilAngka(ln.price)} testId={`od-nego-price-${ln.index}`} showPreview={false} /></label>
                  <label className="block min-w-[200px] flex-1"><span className="field-label">Alasan (wajib)</span>
                    <input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`od-nego-reason-${ln.index}`} /></label>
                  <Button onClick={() => setOpen("")}>Batal</Button>
                  <Button jenis="utama" sibuk={busy} disabled={!Number(price) || !reason.trim()} onClick={() => submit(ln)} testId={`od-nego-submit-${ln.index}`}>Ajukan</Button>
                </div>
              )}
            </div>
          );
        })}
      </div>
      {!soOpen && <p className="text-kn-text-2">Pesanan sudah melewati tahap awal, harga nego tidak bisa diajukan lagi.</p>}
      <ErrorNotice message={err} testId="od-nego-error" />
    </div>
  );
}

function Cell({ label, children, testId }) {
  return <div data-testid={testId}><p className="text-fs-12 text-kn-text-2">{label}</p><div className="tabular-nums">{children}</div></div>;
}
