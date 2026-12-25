import { ReturnStatusPill } from "../ReturnShared";
import AjukanRetur from "../retur/AjukanRetur";
import InfoPengajuan from "../retur/InfoPengajuan";
import CreateSpecialOrderForm from "../CreateSpecialOrderForm";
import { useEffect, useState } from "react";
import { ArrowLeft, Plus } from "lucide-react";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import MobileTokoPicker from "./MobileTokoPicker";
import { MobileReturnActions, MobileSpecialOrderDetail } from "./MobileSalesFlows";
import DaftarPesananKhusus from "../DaftarPesananKhusus";
import { useSubpageBack } from "./subpageBack";
import ErrorNotice from "../../../components/ErrorNotice";
import { can } from "../../../config/roles";
import { useDaftarLanjut } from "../../../hooks/useKatalog";
import { notifySuccess } from "../../../utils/feedback";
import { results, subscribe } from "../../../utils/offlineQueue";
import KembalikanRetur from "../returns/KembalikanRetur";
import MobileReturnQc2Bar from "./returns/MobileReturnQc2Bar";
import FilterSelect from "../../../components/FilterSelect";
import PosisiRetur, { PILIHAN_POSISI, PosisiSel } from "../../../components/PosisiRetur";   // G4-B — barangnya sekarang di mana
import ReturnTimeline from "../../../components/ReturnTimeline";

const fmtDate = (s) => (s ? new Date(s).toLocaleDateString("id-ID", { day: "2-digit", month: "short" }) : "-");

// Cek UI UAT v3 (2026-10-22) — dokumen retur tidak menyimpan total rupiah (nilai diputus Finance saat kompensasi);
// dulu daftar HP menulis "Rp 0". Kini: nilai bila ada, selain itu qty klaim per satuan.
export const returnValueText = (r) => {
  const amt = Number(r.total_amount || r.grand_total || 0);
  if (amt > 0) return formatCurrency(amt);
  const by = {};
  (r.items || []).forEach((it) => { const u = it.unit || ""; by[u] = (by[u] || 0) + Number(it.quantity_returned || it.quantity || 0); });
  const parts = Object.entries(by).filter(([, q]) => q > 0).map(([u, q]) => `${formatQty(q)} ${u}`.trim());
  return parts.length ? `klaim ${parts.join(", ")}` : "—";
};

const KOLOM_RETUR = [
  { key: "pelanggan", header: "Pelanggan", mobile: "title", render: (r) => r.customer_name },
  { key: "nomor", header: "Nomor", mobile: "subtitle", render: (r) => `${r.number}, ${fmtDate(r.created_at)}` },
  { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => returnValueText(r) },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <ReturnStatusPill status={r.status} flow={r.flow} goodsStage={r.goods_stage} /> },
  { key: "posisi", header: "Posisi barang", mobileWrap: true, render: (r) => r.posisi && <PosisiSel posisi={r.posisi} testId={`m-return-posisi-${r.id}`} /> },
];

/** Retur jual versi HP: daftar kartu, rincian, dan form "Ajukan retur" yang sama dengan komputer (G6-C). `initialOrder` = dari
 *  kartu pesanan: form langsung terbuka untuk pesanan itu. Sesudah diajukan → rincian returnya (tombol Ambil barang di sana). */
export function MobileReturns({ user, initialOrder = null, focusId = null }) {
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState(initialOrder ? { order: initialOrder } : null);   // null = tertutup
  const [sel, setSel] = useState(null);
  const [loadErr, setLoadErr] = useState(null);
  const [posisi, setPosisi] = useState("");
  const load = () => axios.get(`${API}/sales-returns`, { params: posisi ? { posisi } : {} }).then((r) => {
    const list = Array.isArray(r.data) ? r.data : r.data.items || [];
    setRows(list);
    if (focusId) setSel((cur) => cur || list.find((x) => x.id === focusId) || null);
    setSel((cur) => (cur ? list.find((x) => x.id === cur.id) || cur : cur));
  }).catch((e) => { setRows([]); setLoadErr(e); });
  useEffect(() => { load(); }, [posisi]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // retur dari antrean baru saja terkirim → muncul di daftar tanpa membuka ulang layar
    let akhir = results()[0]?.at;
    return subscribe(() => { const at = results()[0]?.at; if (at && at !== akhir) { akhir = at; load(); } });
  }, [posisi]); // eslint-disable-line react-hooks/exhaustive-deps
  const headerBack = useSubpageBack(() => setSel(null), !!sel);   // satu tombol kembali
  const terkirim = ({ queued, doc, order }) => {
    setForm(null);
    if (queued) { notifySuccess("Tersimpan di HP", `Sinyal terputus. Retur pesanan ${order.number} terkirim sendiri saat sinyal kembali.`); return; }
    notifySuccess(`Retur ${doc.number} diajukan`, "Menunggu persetujuan.");
    setSel(doc); load();
  };
  if (sel) return (
    <div className="space-y-2 p-3" data-testid="m-return-detail">
      {!headerBack && <Button jenis="teks" icon={ArrowLeft} testId="m-return-back" onClick={() => setSel(null)}>Retur</Button>}
      <div className="m-card p-4 space-y-1 text-fs-14">
        <p className="text-fs-16 font-bold">{sel.number}</p>
        <p className="m-muted">{sel.customer_name} · {fmtDate(sel.created_at)} · <ReturnStatusPill status={sel.status} flow={sel.flow} goodsStage={sel.goods_stage} /></p>
        {!sel.customer_wish && <p className="m-muted">Alasan: {sel.complaint_label || sel.reason || sel.complaint_reason || sel.complaint_note || sel.notes || "-"}</p>}
        {sel.order_number && <p className="m-muted">Atas pesanan {sel.order_number}</p>}
        {(sel.items || []).map((it, i) => <div key={i} className="flex justify-between gap-3 border-t border-kn-divider pt-1"><span>{it.product_name}</span><span className="text-right tabular-nums">{formatQty(it.quantity_returned ?? it.quantity)} {it.unit}{it.reason ? ` · ${it.reason}` : ""}</span></div>)}
        <div className="flex justify-between border-t border-kn-divider pt-1 font-bold"><span>Total</span><span className="tabular-nums">{returnValueText(sel)}</span></div>
      </div>
      <PosisiRetur posisi={sel.posisi} />
      {sel.flow !== "qc2" && <KembalikanRetur hp ret={sel} user={user} onSelesai={load} testId="m-return-send-back" />}
      <InfoPengajuan ret={sel} />
      {sel.flow === "qc2" && <MobileReturnQc2Bar ret={sel} onChanged={load} />}
      <MobileReturnActions ret={sel} onChanged={load} />
      <ReturnTimeline ret={sel} ringkas posisi={false} />
    </div>);
  return (
    <div className="space-y-2 p-3" data-testid="m-returns">
      {loadErr && <ErrorNotice message={loadErr} onRetry={() => { setLoadErr(null); load(); }} testId="m-returns-load-error" />}
      {can(user?.permissions, "sales_return", "create") && <Button jenis="utama" className="w-full" icon={Plus} testId="m-return-new" onClick={() => setForm({ order: null })}>Ajukan retur</Button>}
      {form && <AjukanRetur hp orderAwal={form.order} onClose={() => setForm(null)} onSaved={terkirim} />}
      <FilterSelect testId="m-return-position-filter" ariaLabel="Posisi barang" value={posisi} onChange={setPosisi} options={PILIHAN_POSISI.jual} />
      <ResponsiveTable mode="cards" testId="m-returns-daftar" what="retur" columns={KOLOM_RETUR} rows={rows || []} loading={rows === null} filtered={!!posisi} onReset={() => setPosisi("")}
        onRowClick={setSel} rowTestId={(r) => `m-return-${r.id}`} empty={<EmptyState title="Belum ada retur" testId="m-returns-empty" />} />
    </div>
  );
}

/** Pesanan khusus di HP: daftar, form, dan rincian memakai komponen yang sama dengan komputer (G6-A). */
export function MobileSpecialOrders({ user, focusId = null }) {
  const [openId, setOpenId] = useState(focusId);
  const [buat, setBuat] = useState(false);
  const [tahap, setTahap] = useState("");
  const [kendala, setKendala] = useState("");
  if (openId) return <MobileSpecialOrderDetail id={openId} user={user} kendala={kendala} onBack={() => { setOpenId(null); setKendala(""); }} />;
  return (
    <div className="p-3" data-testid="m-special-orders">
      <DaftarPesananKhusus hp tahap={tahap} onTahap={setTahap} onBuka={(o) => setOpenId(o.id)}
        onBuat={can(user?.permissions, "order", "create") ? () => setBuat(true) : null} />
      {buat && <CreateSpecialOrderForm onCancel={() => setBuat(false)}
        onCreated={(o, k) => { setBuat(false); setKendala(k || ""); setOpenId(o.id); notifySuccess(`Pesanan khusus ${o.number} tersimpan`); }} />}
    </div>
  );
}

const hargaPakai = (r) => r.special_price ?? r.customer_price ?? r.entity_price ?? r.global_price;
const asalHarga = (r) => (r.special_price != null ? ["Harga khusus", "warning"] : r.customer_price != null ? ["Harga pelanggan", "info"]
  : r.entity_price != null ? ["Harga PT", "success"] : ["Harga umum", "neutral"]);
const KOLOM_HARGA = [
  { key: "barang", header: "Barang", mobile: "title", render: (r) => r.product_name },
  { key: "sku", header: "SKU", mobile: "subtitle", render: (r) => [r.sku, r.category].filter(Boolean).join(", ") },
  { key: "harga", header: "Harga", align: "right", mobile: "amount", render: (r) => <span data-testid={`m-price-eff-${r.product_id}`}>{formatCurrency(hargaPakai(r))} per {r.base_unit}</span> },
  { key: "asal", header: "Asal harga", mobile: "badge", render: (r) => { const [label, tone] = asalHarga(r); return <StatusBadge status="asal" tone={tone} label={label} testId={`m-price-src-${r.product_id}`} />; } },
  { key: "umum", header: "Harga umum", align: "right", render: (r) => (hargaPakai(r) !== r.global_price ? formatCurrency(r.global_price) : null) },
];

/** Harga satu toko. G5-D — dicari di server, 30 kartu sekali muat (dulu hanya 1.000 barang pertama yang bisa dicari). */
function HargaToko({ customerId, entityId }) {
  const [q, setQ] = useState("");
  const { items, total, hasMore, loading, error, muatLagi } = useDaftarLanjut({ jalur: "/customer-prices", pageSize: 30,
    params: { customer_id: customerId, entity_id: entityId, search: q.trim() } });
  return (
    <>
      <ListToolbar testId="m-pricelist-bilah" count={total ? `${total} barang` : ""}>
        <SearchInput testId="m-pricelist-search" value={q} onChange={setQ} placeholder="Cari barang atau SKU" />
      </ListToolbar>
      <ResponsiveTable mode="cards" testId="m-pricelist-daftar" what="barang" columns={KOLOM_HARGA} rows={items} rowKey="product_id" rowTestId={(r) => `m-price-${r.product_id}`}
        loading={loading && items.length === 0} error={error} filtered={!!q} onReset={() => setQ("")} empty={<EmptyState title="Belum ada barang" testId="m-pricelist-empty" />} />
      {hasMore && <Button className="w-full" testId="m-pricelist-lagi" sibuk={loading} onClick={muatLagi}>{`Tampilkan lagi (${items.length} dari ${total})`}</Button>}
    </>
  );
}

/** Daftar harga versi HP: harga efektif per pelanggan (khusus, pelanggan, PT, lalu umum) dalam kartu. */
export function MobilePricelist({ selectedEntity }) {
  const [cust, setCust] = useState(null);   // PLB-T4 — baris pemilih toko (server)
  const pt = selectedEntity && selectedEntity !== "all" ? selectedEntity : cust?.entity_id || "";
  return (
    <div className="space-y-2 p-3" data-testid="m-pricelist">
      <MobileTokoPicker entityId={selectedEntity} value={cust} onPick={setCust} onClear={() => setCust(null)} testId="m-pricelist-customer" />
      {cust?.id ? <HargaToko key={`${cust.id}|${pt}`} customerId={cust.id} entityId={pt} />
        : <p className="p-2 text-fs-14 text-kn-text-2" data-testid="m-pricelist-hint">Pilih pelanggan dulu. Harga yang tampil adalah harga yang akan dipakai di keranjang.</p>}
    </div>
  );
}
