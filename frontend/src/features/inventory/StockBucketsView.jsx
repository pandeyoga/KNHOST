/**
 * StockBucketsView (F2) — Multi-bucket Stock: WIP, In-transit, Hold (Pending SO).
 * Papan ringkasan bucket per produk + operasi Tahan(Hold)/Lepas & WIP Mulai/Selesai.
 * Akses: admin/manager/warehouse (permission inventory). Sumber: /api/stock/*.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Hammer, Hand, Layers, PackageSearch, PauseCircle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { useEntityScope } from "../../context/EntityScopeContext";
import DecimalInput from "../../components/DecimalInput";
import usePagedRows from "../../hooks/usePagedRows";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import PendingSoTab from "./PendingSoTab";
import AtpDetailPanel from "./AtpDetailPanel";
import { can } from "../../config/roles";
import { parseDecimal } from "../../utils/decimalInput";

const HOLD_TYPES = [
  { value: "general", label: "Umum" },
  { value: "delivery", label: "Pengiriman (permintaan pelanggan / kredit)" },
  { value: "reservation", label: "Reservasi" },
];

// Kantong stok satu barang. `kolom` = tampil di daftar; semuanya tampil di jendela rincian.
const KANTONG = [
  { key: "available_qty", label: "Tersedia", kolom: true },
  { key: "reserved_qty", label: "Dipesan", kolom: true },
  { key: "committed_qty", label: "Dialokasikan", kolom: true },
  { key: "hold_qty", label: "Ditahan", kolom: true },
  { key: "wip_qty", label: "Diproses", kolom: true },
  { key: "subcon_qty", label: "Di makloon", kolom: true },
  { key: "in_transit_qty", label: "Di jalan", kolom: true },
  { key: "quarantine_qty", label: "Karantina", kolom: true },
  { key: "blocked_qty", label: "Diblokir" },
  { key: "damaged_qty", label: "Rusak" },
];
const RUMUS = "Siap dijanjikan = tersedia + barang akan datang (sampai 14 hari) dikurangi pesanan yang menunggu stok, dihitung per barang dan "
  + "per PT, sama dengan layar Stok dan ketersediaan. Ditahan = disisihkan untuk alasan tertentu. Diproses = sedang dikerjakan di gudang.";
const Angka = ({ v, tebal = false }) => <span className={`${Number(v || 0) === 0 ? "text-kn-text-2" : ""} ${tebal ? "font-bold" : ""}`.trim()}>{formatQty(v || 0)}</span>;
const jumlahPerSatuan = (byUnit) => Object.entries(byUnit || {}).filter(([, q]) => Math.abs(Number(q) || 0) > 0.0001)
  .sort(([a], [b]) => a.localeCompare(b)).map(([u, q]) => `${formatQty(q)} ${u}`).join(" · ") || "0";

export default function StockBucketsView({ entities = [], currentUser }) {
  const canManage = can(currentUser?.permissions, "inventory", "update");   // Sisir gerbang peran (2026-10-20) — /stock/hold & /stock/wip
  const [tab, setTab] = useState("board");
  const [q, setQ] = useState("");
  const [whFilter, setWhFilter] = useState("");
  const { saringPt } = useEntityScope() || {};   // T-41 — PT pemilik disaring server, satu saringan untuk seluruh menu gudang
  const [board, setBoard] = useState([]);
  const [holds, setHolds] = useState([]);
  const [wips, setWips] = useState([]);
  const [pendingSo, setPendingSo] = useState([]);
  const [terbuka, setTerbuka] = useState("");   // barang yang rinciannya sedang dibuka
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [opModal, setOpModal] = useState(null); // {type:'hold'|'wip', row, product}

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [b, h, w, ps] = await Promise.all([
        axios.get(`${API}/stock/buckets`),
        axios.get(`${API}/stock/holds`),
        axios.get(`${API}/stock/wip`),
        axios.get(`${API}/stock/pending-so`),
      ]);
      setBoard(b.data || []); setHolds(h.data || []); setWips(w.data || []); setPendingSo(ps.data || []);
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat data stok.");
    } finally {
      setLoading(false);
    }
  }, [saringPt]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  // Pencarian + filter gudang/pemilik berlaku di SEMUA tab (Ringkasan, Tahanan, WIP, SO Menunggu).
  const view = useMemo(() => {
    const term = q.trim().toLowerCase();
    const hit = (r) => !term || [r.product_name, r.name, r.sku, r.warehouse_name, r.so_number, r.order_number, r.number, r.customer_name, r.ref_doc_id]
      .some((v) => String(v || "").toLowerCase().includes(term));
    const seg = (r) => !whFilter || r.warehouse_id === whFilter;
    const narrowed = !!whFilter;
    const sumSeg = (ws) => ws.reduce((t, w) => { Object.entries(w).forEach(([k, v]) => { if (k.endsWith("_qty") && typeof v === "number") t[k] = (t[k] || 0) + v; }); return t; }, {});
    return {
      board: board.map((p) => {
        const ws = (p.warehouses || []).filter(seg);
        return narrowed ? { ...p, warehouses: ws, totals: sumSeg(ws) } : p;
      }).filter((p) => (!narrowed || p.warehouses.length) && hit(p)),
      holds: holds.filter((r) => hit(r) && seg(r)),
      wips: wips.filter((r) => hit(r) && seg(r)),
      pending: pendingSo.filter((r) => hit(r) && (!whFilter || !r.warehouse_id || r.warehouse_id === whFilter)),
    };
  }, [board, holds, wips, pendingSo, q, whFilter]);
  const whOptions = useMemo(() => {
    const m = new Map();
    board.forEach((p) => (p.warehouses || []).forEach((w) => m.set(w.warehouse_id, w.warehouse_name || "Gudang tanpa nama")));
    return [...m].map(([value, label]) => ({ value, label }));
  }, [board]);

  // UAT 24 Okt (audit UI 058) — total PER SATUAN: { kg: …, yard: … }. Dulu kg + yard dijumlah jadi satu angka.
  const totals = useMemo(() => {
    const t = { available_qty: {}, hold_qty: {}, wip_qty: {}, atp_qty: {}, pending_qty: {} };
    const add = (k, unit, q) => { const u = unit || "meter"; t[k][u] = (t[k][u] || 0) + (q || 0); };
    view.board.forEach((p) => { ["available_qty", "hold_qty", "wip_qty", "atp_qty"].forEach((k) => add(k, p.base_unit, p.totals?.[k])); });
    view.pending.forEach((r) => add("pending_qty", r.unit, r.backorder_qty));
    return t;
  }, [view]);

  const releaseHold = async (id) => {
    try { await axios.post(`${API}/stock/hold/${id}/release`); notifySuccess("Tahanan dilepas", "Stoknya kembali tersedia."); load(); }
    catch (e) { setError(e.response?.data?.detail || "Gagal melepas tahanan."); }
  };
  const completeWip = async (id) => {
    try { await axios.post(`${API}/stock/wip/${id}/complete`); notifySuccess("Proses selesai", "Stoknya kembali tersedia."); load(); }
    catch (e) { setError(e.response?.data?.detail || "Gagal menyelesaikan proses."); }
  };

  const saring = Boolean(q.trim() || whFilter);
  const kosongkan = () => { setQ(""); setWhFilter(""); };
  const n = { board: view.board.length, holds: view.holds.length, wip: view.wips.length, pending: view.pending.length };
  const kata = { board: "barang", holds: "tahanan", wip: "barang diproses", pending: "pesanan menunggu" }[tab];
  const umum = { loading, error: null, filtered: saring, onReset: kosongkan };
  const barang = terbuka ? view.board.find((p) => p.product_id === terbuka) || board.find((p) => p.product_id === terbuka) : null;

  return (
    <div data-testid="stock-buckets-view" className="space-y-3">
      <MetricRow testId="sb-angka" items={[
        { label: "Siap dijanjikan", value: jumlahPerSatuan(totals.atp_qty), hint: `Tersedia ${jumlahPerSatuan(totals.available_qty)}`, icon: Layers,
          testId: "sb-kpi-atp", onClick: () => setTab("board"), active: tab === "board" },
        { label: "Ditahan", value: jumlahPerSatuan(totals.hold_qty), hint: `${n.holds} tahanan`, icon: PauseCircle,
          testId: "sb-kpi-hold", onClick: () => setTab("holds"), active: tab === "holds" },
        { label: "Diproses", value: jumlahPerSatuan(totals.wip_qty), hint: `${n.wip} barang`, icon: Hammer,
          testId: "sb-kpi-wip", onClick: () => setTab("wip"), active: tab === "wip" },
        { label: "Pesanan menunggu stok", value: jumlahPerSatuan(totals.pending_qty), hint: `${n.pending} baris pesanan`, icon: PackageSearch,
          testId: "sb-kpi-pending", onClick: () => setTab("pending"), active: tab === "pending" },
      ]} />
      <PageTabs testId="sb-tab" value={tab} onChange={setTab} ariaLabel="Isi stok terinci" tabs={[
        { key: "board", label: "Per barang", count: n.board }, { key: "holds", label: "Ditahan", count: n.holds },
        { key: "wip", label: "Diproses", count: n.wip }, { key: "pending", label: "Pesanan menunggu", count: n.pending },
      ]} />
      <ListToolbar testId="sb-toolbar" count={loading ? "Memuat…" : `${formatQty(n[tab])} ${kata}`}
        actions={<HelpTip testId="sb-bantuan" text={RUMUS} />}>
        <SearchInput value={q} onChange={setQ} testId="sb-search" placeholder="Cari SKU, barang, gudang, atau pesanan" />
        <SaringanGudang testId="sb-filter-warehouse" value={whFilter} onChange={setWhFilter} options={whOptions} />
        <SaringanPt />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="sb-error" />

      {tab === "board" && <DaftarBarang {...umum} rows={view.board} onBuka={(p) => setTerbuka(p.product_id)} aktif={terbuka} />}
      {tab === "holds" && <DaftarSisihan {...umum} rows={view.holds} entities={entities} canManage={canManage} aksi={releaseHold} namaAksi="Lepas"
        kosong="Tidak ada stok yang ditahan." awalan="sb-hold" keterangan="reason" />}
      {tab === "wip" && <DaftarSisihan {...umum} rows={view.wips} entities={entities} canManage={canManage} aksi={completeWip} namaAksi="Selesai"
        kosong="Tidak ada barang yang sedang diproses." awalan="sb-wip" keterangan="note" />}
      {tab === "pending" && <PendingSoTab {...umum} rows={view.pending} entities={entities} />}

      {barang && (
        <DetailPopup open onClose={() => setTerbuka("")} title={barang.product_name} subtitle={`${barang.sku} · ${barang.base_unit || "meter"}`}
          testId="sb-rinci" maxWidth="max-w-5xl">
          <RincianBarang p={barang} entities={entities} canManage={canManage} onOp={setOpModal} />
        </DetailPopup>
      )}
      {opModal && (
        <OpModal data={opModal} entities={entities} onClose={() => setOpModal(null)}
          onDone={(msg) => { setOpModal(null); notifySuccess(msg); load(); }} />
      )}
    </div>
  );
}

function DaftarBarang({ rows, onBuka, aktif, ...umum }) {
  const berisi = useMemo(() => new Set(KANTONG.filter((k) => rows.some((p) => Math.abs(Number(p.totals?.[k.key]) || 0) > 0.001)).map((k) => k.key)), [rows]);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "sb-board-pager" });
  return (
    <ResponsiveTable testId="sb-board" rows={pageRows} rowKey="product_id" what="barang" empty="Belum ada stok." {...umum}
      onRowClick={onBuka} activeKey={aktif} rowTestId={(p) => `sb-product-${p.product_id}`} footer={pager} cardFields={3}
      columns={[
        { key: "product_name", header: "Barang", mobile: "title", lebar: 185, render: (p) => <span title={p.product_name}><b>{p.product_name}</b></span> },
        { key: "sku", header: "SKU", mobile: "subtitle", lebar: 110, render: (p) => <span className="text-kn-text-2" title={p.sku}>{p.sku}</span> },
        // Kantong yang kosong untuk semua barang tidak memakan tempat; isinya tetap ada di rincian barang.
        ...KANTONG.filter((k) => k.kolom && (k.key === "available_qty" || berisi.has(k.key))).map((k) => ({ key: k.key, header: k.label, align: "right",
          mobile: ["available_qty", "hold_qty", "wip_qty"].includes(k.key) ? "field" : "hidden", render: (p) => <Angka v={p.totals?.[k.key]} /> })),
        { key: "atp_qty", header: "Siap dijanjikan", align: "right", mobile: "amount",
          render: (p) => <span data-testid={`sb-atp-${p.product_id}`}><Angka v={p.totals?.atp_qty} tebal /><span className="ml-1 font-normal text-kn-text-2 sm:hidden">{p.base_unit}</span></span> },
        { key: "base_unit", header: "Satuan", mobile: "hidden" },
      ]} />
  );
}

/** Isi jendela rincian: semua kantong yang berisi, stok per gudang dan PT (dengan Tahan / Proses), lalu asal angka siap dijanjikan. */
/** Janji stok dihitung per PT: barang milik beberapa PT memilih PT-nya di sini. */
function AtpPerPt({ p, entities }) {
  const pts = [...new Set((p.warehouses || []).map((w) => w.owner_entity_id).filter(Boolean))];
  const [pilih, setPilih] = useState("");
  const pt = pts.includes(pilih) ? pilih : pts[0];
  return (
    <>
      {pts.length > 1 && (
        <FilterSelect testId={`sb-atp-pt-${p.product_id}`} ariaLabel="PT pemilik" value={pt} onChange={setPilih} className="self-start"
          options={pts.map((id) => ({ key: id, label: entities.find((e) => e.id === id)?.short_name || "PT lain" }))} />
      )}
      <AtpDetailPanel key={pt} productId={p.product_id} ownerEntityId={pt} />
    </>
  );
}

function RincianBarang({ p, entities, canManage, onOp }) {
  const isi = KANTONG.filter((k) => Number(p.totals?.[k.key] || 0) > 0);
  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-fs-14 sm:grid-cols-4" data-testid={`sb-kantong-${p.product_id}`}>
        {isi.map((k) => (
          <div key={k.key} className="flex items-baseline justify-between gap-2 sm:block">
            <dt className="text-fs-13 text-kn-text-2">{k.label}</dt>
            <dd className="font-semibold tabular-nums">{formatQty(p.totals[k.key])} {p.base_unit}</dd>
          </div>
        ))}
      </dl>
      <ResponsiveTable testId={`sb-seg-${p.product_id}`} rows={p.warehouses || []} rowKey={(w, i) => `${w.warehouse_id}-${w.owner_entity_id || i}`}
        rowTestId={(w) => `sb-seg-${p.product_id}-${w.warehouse_id}`} empty="Belum ada stok di gudang."
        actions={canManage ? (w) => (
          <span className="inline-flex gap-2">
            <Button kecil icon={Hand} disabled={w.available_qty <= 0} title={w.available_qty <= 0 ? "Tidak ada stok tersedia di gudang ini" : undefined}
              testId={`sb-hold-btn-${p.product_id}-${w.warehouse_id}`} onClick={() => onOp({ type: "hold", row: w, product: p })}>Tahan</Button>
            <Button kecil icon={Hammer} disabled={w.available_qty <= 0} title={w.available_qty <= 0 ? "Tidak ada stok tersedia di gudang ini" : undefined}
              testId={`sb-wip-btn-${p.product_id}-${w.warehouse_id}`} onClick={() => onOp({ type: "wip", row: w, product: p })}>Proses</Button>
          </span>) : undefined}
        columns={[
          { key: "warehouse_name", header: "Gudang", mobile: "title" },
          { key: "owner_entity_id", header: "Pemilik", mobile: "badge", render: (w) => <EntityBadge entityId={w.owner_entity_id} entities={entities} /> },
          { key: "available_qty", header: "Tersedia", align: "right", render: (w) => <Angka v={w.available_qty} /> },
          { key: "hold_qty", header: "Ditahan", align: "right", render: (w) => <Angka v={w.hold_qty} /> },
          { key: "wip_qty", header: "Diproses", align: "right", render: (w) => <Angka v={w.wip_qty} /> },
          { key: "on_hand_qty", header: "Stok fisik", align: "right", render: (w) => <Angka v={w.on_hand_qty} /> },
          { key: "atp_qty", header: "Siap dijanjikan", align: "right", render: (w) => <Angka v={w.atp_qty} tebal /> },
        ]} />
      <AtpPerPt p={p} entities={entities} />
    </div>
  );
}

/** Stok yang disisihkan: ditahan atau sedang diproses. */
function DaftarSisihan({ rows, entities, canManage, aksi, namaAksi, kosong, awalan, keterangan, ...umum }) {
  const { pageRows, pager } = usePagedRows(rows, { testId: `${awalan}-pager` });
  const alasan = (it) => [it.hold_type && it.hold_type !== "general" ? HOLD_TYPES.find((h) => h.value === it.hold_type)?.label || "Tahanan lain" : "",
    it[keterangan], it.ref_doc_id ? `menunggu ${it.ref_doc_id}` : ""].filter(Boolean).join(" · ");
  return (
    <ResponsiveTable testId={awalan} rows={pageRows} rowKey="ref_id" what="barang" empty={kosong} {...umum} footer={pager}
      actions={canManage ? (it) => <Button kecil testId={`${awalan}-action-${it.ref_id}`} onClick={() => aksi(it.ref_id)}>{namaAksi}</Button> : undefined}
      columns={[
        { key: "product_name", header: "Barang", mobile: "title", render: (it) => <b title={it.product_name}>{it.product_name}</b> },
        { key: "sku", header: "SKU", mobile: "subtitle", lebar: 150 },
        { key: "warehouse_name", header: "Gudang" },
        { key: "owner_entity_id", header: "Pemilik", mobile: "badge", render: (it) => <EntityBadge entityId={it.owner_entity_id} entities={entities} /> },
        { key: "quantity", header: "Jumlah", align: "right", mobile: "amount", render: (it) => `${formatQty(it.quantity)} ${it.unit || ""}` },
        { key: "alasan", header: "Keterangan", mobileWrap: true, render: alasan },
      ]} />
  );
}

// Fase 4 · R3 (L-03) — pop-up `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis); galat
// validasi/server kini tampil DI pop-up (dulu dikirim ke bilah halaman di belakang lapisan). Testid `sb-op-*` tetap.
function OpModal({ data, entities, onClose, onDone }) {
  const isHold = data.type === "hold";
  const { row, product } = data;
  const [qty, setQty] = useState("");
  const [text, setText] = useState("");
  const [refDoc, setRefDoc] = useState("");
  const [holdType, setHoldType] = useState("general");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  const submit = async () => {
    const q = parseDecimal(qty);
    if (!q || q <= 0) { setErr("Jumlah harus lebih dari 0."); return; }
    if (q > row.available_qty + 0.01) { setErr(`Jumlah melebihi stok tersedia (${formatQty(row.available_qty)}).`); return; }
    setSaving(true); setErr("");
    try {
      if (isHold) {
        await axios.post(`${API}/stock/hold`, {
          product_id: product.product_id, warehouse_id: row.warehouse_id, owner_entity_id: row.owner_entity_id,
          quantity: q, reason: text, hold_type: holdType,
          ref_type: refDoc ? "sales_order" : "", ref_id: refDoc,
        });
        onDone(`${formatQty(q)} ${product.base_unit} ditahan.`);
      } else {
        await axios.post(`${API}/stock/wip/start`, {
          product_id: product.product_id, warehouse_id: row.warehouse_id, owner_entity_id: row.owner_entity_id,
          quantity: q, note: text,
        });
        onDone(`${formatQty(q)} ${product.base_unit} mulai diproses.`);
      }
    } catch (e) {
      setErr(apiErrorText(e, "Operasi gagal."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={isHold ? Hand : Hammer} testId="sb-op-modal"
      title={isHold ? "Tahan stok" : "Mulai proses"} onSubmit={submit} busy={saving} error={err}
      submitTestId="sb-op-submit" submitLabel={isHold ? "Tahan" : "Mulai proses"}>
      <div className="grid gap-3 text-fs-13">
        <div>
          <p className="font-semibold text-kn-text">{product.product_name}</p>
          <p className="text-fs-12 text-kn-text-2">{product.sku} · {row.warehouse_name} · <EntityBadge entityId={row.owner_entity_id} entities={entities} /></p>
          <p className="text-fs-12 text-kn-success-text mt-1">Tersedia: <b>{formatQty(row.available_qty)} {product.base_unit}</b></p>
        </div>
        <div>
          <label className="mb-1 block text-fs-13 font-semibold">Jumlah ({product.base_unit})</label>
          <DecimalInput data-testid="sb-op-qty" className="field" value={qty} onChange={(v) => setQty(v)} max={row.available_qty} />
        </div>
        <div>
          <label className="mb-1 block text-fs-13 font-semibold">{isHold ? "Alasan" : "Catatan proses"} <span className="text-kn-text-2 font-normal">(opsional)</span></label>
          <input data-testid="sb-op-text" className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder={isHold ? "Mis. tahan untuk pelanggan X" : "Mis. potong & jahit"} />
        </div>
        {isHold && (
          <div>
            <label className="mb-1 block text-fs-13 font-semibold">Jenis tahanan</label>
            <KNSelect data-testid="sb-op-hold-type" className="field" value={holdType} onValueChange={setHoldType}
              options={HOLD_TYPES.map((h) => ({ value: h.value, label: h.label }))} />
          </div>
        )}
        {isHold && (
          <div>
            <label className="mb-1 block text-fs-13 font-semibold">Nomor pesanan yang menunggu <span className="text-kn-text-2 font-normal">(opsional)</span></label>
            <input data-testid="sb-op-ref" className="field" value={refDoc} onChange={(e) => setRefDoc(e.target.value)} placeholder="Mis. KSC/SO-00099" />
          </div>
        )}
      </div>
    </FormModal>
  );
}
