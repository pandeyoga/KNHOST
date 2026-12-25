import { ReturnStatusPill } from "../ReturnShared";
import AjukanRetur from "../retur/AjukanRetur";
import InfoPengajuan from "../retur/InfoPengajuan";
import CreateSpecialOrderForm from "../CreateSpecialOrderForm";
import { useEffect, useMemo, useState } from "react";
import { Search, ChevronRight, ArrowLeft, Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import MobileTokoPicker from "./MobileTokoPicker";
import { MobileReturnActions, MobileSpecialOrderDetail } from "./MobileSalesFlows";
import DaftarPesananKhusus from "../DaftarPesananKhusus";
import { useSubpageBack } from "./subpageBack";
import LoadingLine from "../../../components/LoadingLine";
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
  return parts.length ? `klaim ${parts.join(" · ")}` : "—";
};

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
      {!headerBack && <button className="m-subpage-back" onClick={() => setSel(null)} data-testid="m-return-back"><ArrowLeft size={17} /> Retur</button>}
      <div className="m-card p-4 space-y-1 text-[12.5px]">
        <p className="text-[15px] font-bold">{sel.number}</p>
        <p className="m-muted">{sel.customer_name} · {fmtDate(sel.created_at)} · <ReturnStatusPill status={sel.status} flow={sel.flow} goodsStage={sel.goods_stage} /></p>
        {!sel.customer_wish && <p className="m-muted">Alasan: {sel.complaint_label || sel.reason || sel.complaint_reason || sel.complaint_note || sel.notes || "-"}</p>}
        {sel.order_number && <p className="m-muted">Atas pesanan {sel.order_number}</p>}
        {(sel.items || []).map((it, i) => <div key={i} className="flex justify-between gap-3 border-t border-[#EFF0F2] pt-1"><span>{it.product_name}</span><span className="text-right tabular-nums">{formatQty(it.quantity_returned ?? it.quantity)} {it.unit}{it.reason ? ` · ${it.reason}` : ""}</span></div>)}
        <div className="flex justify-between border-t border-[#EFF0F2] pt-1 font-bold"><span>Total</span><span className="tabular-nums">{returnValueText(sel)}</span></div>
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
      {loadErr && <ErrorNotice message={loadErr} onRetry={() => { setLoadErr(""); load(); }} testId="m-returns-load-error" />}
      {can(user?.permissions, "sales_return", "create") && <button className="primary-button w-full py-3 flex items-center justify-center gap-2" onClick={() => setForm({ order: null })} data-testid="m-return-new"><Plus size={16} /> Ajukan retur</button>}
      {form && <AjukanRetur hp orderAwal={form.order} onClose={() => setForm(null)} onSaved={terkirim} />}
      <FilterSelect testId="m-return-position-filter" ariaLabel="Posisi barang" className="kn-input-touch !w-full text-left" value={posisi} onChange={setPosisi} options={PILIHAN_POSISI.jual} />
      {rows === null && <LoadingLine text="Memuat retur…" />}
      {rows && rows.length === 0 && <p className="text-xs m-muted" data-testid="m-returns-empty">{posisi ? "Tidak ada retur di posisi ini." : "Belum ada retur."}</p>}
      {(rows || []).map((r) => (
        <button key={r.id} className="m-card m-press w-full p-3 text-left" onClick={() => setSel(r)} data-testid={`m-return-${r.id}`}>
          <div className="flex items-center gap-2"><div className="min-w-0 flex-1"><p className="text-[13px] font-bold">{r.number} <span className="ml-1 inline-block max-w-full align-middle [&>span]:flex-wrap"><ReturnStatusPill status={r.status} flow={r.flow} goodsStage={r.goods_stage} /></span></p><p className="truncate text-[11px] m-muted">{r.customer_name} · {fmtDate(r.created_at)} · {returnValueText(r)}</p>{r.posisi && <span className="block text-fs-13"><PosisiSel posisi={r.posisi} testId={`m-return-posisi-${r.id}`} /></span>}</div><ChevronRight size={16} className="text-[#C7C7CC]" /></div>
        </button>
      ))}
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
const asalHarga = (r) => (r.special_price != null ? ["Harga khusus", "#B25E00", "#FFF4E5"] : r.customer_price != null ? ["Harga pelanggan", "#0058CC", "#EAF2FF"] : r.entity_price != null ? ["Harga PT", "#1B7F4B", "#E6F6EC"] : ["Harga umum", "#6B6B73", "#F2F3F5"]);

/** Harga satu toko. G5-D — dicari di server, 30 kartu sekali muat (dulu hanya 1.000 barang pertama yang bisa dicari). */
function HargaToko({ customerId, entityId }) {
  const [q, setQ] = useState("");
  const { items, total, hasMore, loading, error, muatLagi } = useDaftarLanjut({ jalur: "/customer-prices", pageSize: 30,
    params: { customer_id: customerId, entity_id: entityId, search: q.trim() } });
  return (
    <>
      <div className="m-card flex items-center gap-2 px-3 py-2"><Search size={15} className="m-muted" /><input className="w-full bg-transparent text-sm outline-none" placeholder="Cari produk / SKU" value={q} onChange={(e) => setQ(e.target.value)} data-testid="m-pricelist-search" /></div>
      {error && <div className="notice-bar danger text-xs">{String(error)}</div>}
      {loading && items.length === 0 && <p className="text-xs m-muted">Memuat harga…</p>}
      {items.map((r) => { const [l, fg, bg] = asalHarga(r); return (
        <div key={r.product_id} className="m-card p-3" data-testid={`m-price-${r.product_id}`}>
          <div className="flex items-start gap-2"><div className="min-w-0 flex-1"><p className="truncate text-[13px] font-bold">{r.product_name}</p><p className="text-[10.5px] m-muted">{r.sku} · {r.category || ""} · per {r.base_unit}</p></div>
            <div className="text-right"><p className="text-[14px] font-bold tabular-nums" data-testid={`m-price-eff-${r.product_id}`}>{formatCurrency(hargaPakai(r))}</p>{hargaPakai(r) !== r.global_price && <p className="text-[10px] m-muted line-through tabular-nums">{formatCurrency(r.global_price)}</p>}</div></div>
          <span className="mt-1 inline-block rounded px-1.5 text-[9.5px] font-bold" style={{ color: fg, background: bg }} data-testid={`m-price-src-${r.product_id}`}>{l}</span>
        </div>); })}
      {hasMore && <button type="button" className="secondary-button min-h-[44px] w-full justify-center" disabled={loading} onClick={muatLagi}
        data-testid="m-pricelist-lagi">{loading ? "Memuat…" : `Tampilkan lagi (${items.length} dari ${total})`}</button>}
      {!loading && !error && items.length === 0 && <p className="text-xs m-muted" data-testid="m-pricelist-empty">Tidak ada produk.</p>}
    </>
  );
}

/** Daftar harga versi HP: harga efektif per pelanggan (umum → PT → pelanggan → khusus) dalam kartu. */
export function MobilePricelist({ selectedEntity }) {
  const [cust, setCust] = useState(null);   // PLB-T4 — baris pemilih toko (server)
  const pt = selectedEntity && selectedEntity !== "all" ? selectedEntity : cust?.entity_id || "";
  return (
    <div className="space-y-2 p-3" data-testid="m-pricelist">
      <MobileTokoPicker entityId={selectedEntity} value={cust} onPick={setCust} onClear={() => setCust(null)} testId="m-pricelist-customer" />
      {cust?.id ? <HargaToko key={`${cust.id}|${pt}`} customerId={cust.id} entityId={pt} />
        : <p className="text-xs m-muted p-2" data-testid="m-pricelist-hint">Pilih pelanggan: harga yang tampil adalah harga yang akan dipakai di keranjang (umum → PT → pelanggan → khusus disetujui).</p>}
    </div>
  );
}
