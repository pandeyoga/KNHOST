/**
 * StockBucketsView (F2) — stok terinci per kantong: tersedia, ditahan, diproses, di jalan, dan pesanan yang menunggu. Hanya dibaca.
 * Menahan dan melepas dilakukan per roll dari kartu rollnya; kain yang dikerjakan lewat Perbaikan atau perintah kerja (PP-06).
 * Akses: admin/manager/warehouse (permission inventory). Sumber: /api/stock/*.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Hammer, Layers, PackageSearch, PauseCircle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import DetailPopup from "../../components/DetailPopup";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { useEntityScope } from "../../context/EntityScopeContext";
import usePagedRows from "../../hooks/usePagedRows";
import { formatQty } from "../../utils/formatters";
import PendingSoTab from "./PendingSoTab";
import AtpDetailPanel from "./AtpDetailPanel";

const HOLD_TYPES = [
  { value: "general", label: "Umum" },
  { value: "delivery", label: "Pengiriman (permintaan pelanggan / kredit)" },
  { value: "reservation", label: "Reservasi" },
];

// Kantong stok satu barang. `kolom` = tampil di daftar; semuanya tampil di jendela rincian.
const KANTONG = [
  { key: "available_qty", label: "Tersedia", kolom: true },
  { key: "pilih_roll_qty", label: "Di bawah grade", kolom: true },   // PP-17 — dipesan dengan memilih rollnya
  { key: "reserved_qty", label: "Dipesan", kolom: true },
  { key: "committed_qty", label: "Dialokasikan", kolom: true },
  { key: "ditahan_qty", label: "Ditahan", kolom: true },
  { key: "wip_qty", label: "Diproses", kolom: true },
  { key: "subcon_qty", label: "Di makloon", kolom: true },
  { key: "in_transit_qty", label: "Di jalan", kolom: true },
  { key: "quarantine_qty", label: "Karantina", kolom: true },
  { key: "damaged_qty", label: "Rusak" },
];
const RUMUS = "Tersedia = bisa dipesan tanpa memilih roll. Di bawah grade = mutunya di bawah grade kode barangnya, dipesan dengan memilih rollnya. Siap dijanjikan = tersedia + barang akan datang (sampai 14 hari) dikurangi pesanan yang menunggu stok, dihitung per barang dan "
  + "per PT, sama dengan layar Stok dan ketersediaan. Ditahan = tidak boleh dijual sampai tahanannya dilepas dari kartu rollnya. Diproses = sedang diperbaiki atau dikerjakan.";
// PP-06 — satu kata "Ditahan" untuk semua roll yang ditahan: dari kartu roll, QC, atau MD Quality, dan yang ditahan dokumen.
const denganDitahan = (r) => ({ ...r, ditahan_qty: (Number(r?.hold_qty) || 0) + (Number(r?.blocked_qty) || 0) });
const Angka = ({ v, tebal = false }) => <span className={`${Number(v || 0) === 0 ? "text-kn-text-2" : ""} ${tebal ? "font-bold" : ""}`.trim()}>{formatQty(v || 0)}</span>;
const jumlahPerSatuan = (byUnit) => Object.entries(byUnit || {}).filter(([, q]) => Math.abs(Number(q) || 0) > 0.0001)
  .sort(([a], [b]) => a.localeCompare(b)).map(([u, q]) => `${formatQty(q)} ${u}`).join(" · ") || "0";

export default function StockBucketsView({ entities = [] }) {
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

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [b, h, w, ps] = await Promise.all([
        axios.get(`${API}/stock/buckets`),
        axios.get(`${API}/stock/holds`),
        axios.get(`${API}/stock/wip`),
        axios.get(`${API}/stock/pending-so`),
      ]);
      setBoard((b.data || []).map((p) => ({ ...p, totals: denganDitahan(p.totals), warehouses: (p.warehouses || []).map(denganDitahan) }))); setHolds(h.data || []); setWips(w.data || []); setPendingSo(ps.data || []);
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
    const t = { available_qty: {}, ditahan_qty: {}, wip_qty: {}, atp_qty: {}, pending_qty: {} };
    const add = (k, unit, q) => { const u = unit || "meter"; t[k][u] = (t[k][u] || 0) + (q || 0); };
    view.board.forEach((p) => { ["available_qty", "wip_qty", "atp_qty"].forEach((k) => add(k, p.base_unit, p.totals?.[k])); });
    view.holds.forEach((r) => add("ditahan_qty", r.unit, r.quantity));      // dijumlah dari daftarnya sendiri, jadi judul dan isinya sama
    view.pending.forEach((r) => add("pending_qty", r.unit, r.backorder_qty));
    return t;
  }, [view]);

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
        { label: "Ditahan", value: jumlahPerSatuan(totals.ditahan_qty), hint: `${n.holds} tahanan`, icon: PauseCircle,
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
      {tab === "holds" && <DaftarSisihan {...umum} rows={view.holds} entities={entities}
        kosong="Tidak ada stok yang ditahan." awalan="sb-hold" keterangan="reason" />}
      {tab === "wip" && <DaftarSisihan {...umum} rows={view.wips} entities={entities}
        kosong="Tidak ada barang yang sedang diproses." awalan="sb-wip" keterangan="note" />}
      {tab === "pending" && <PendingSoTab {...umum} rows={view.pending} entities={entities} />}

      {barang && (
        <DetailPopup open onClose={() => setTerbuka("")} title={barang.product_name} subtitle={`${barang.sku} · ${barang.base_unit || "meter"}`}
          testId="sb-rinci" maxWidth="max-w-5xl">
          <RincianBarang p={barang} entities={entities} />
        </DetailPopup>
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
          mobile: ["available_qty", "ditahan_qty", "wip_qty"].includes(k.key) ? "field" : "hidden", render: (p) => <Angka v={p.totals?.[k.key]} /> })),
        { key: "atp_qty", header: "Siap dijanjikan", align: "right", mobile: "amount",
          render: (p) => <span data-testid={`sb-atp-${p.product_id}`}><Angka v={p.totals?.atp_qty} tebal /><span className="ml-1 font-normal text-kn-text-2 sm:hidden">{p.base_unit}</span></span> },
        { key: "base_unit", header: "Satuan", mobile: "hidden" },
      ]} />
  );
}

/** Isi jendela rincian: semua kantong yang berisi, stok per gudang dan PT lalu asal angka siap dijanjikan. */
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

function RincianBarang({ p, entities }) {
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
        columns={[
          { key: "warehouse_name", header: "Gudang", mobile: "title" },
          { key: "owner_entity_id", header: "Pemilik", mobile: "badge", render: (w) => <EntityBadge entityId={w.owner_entity_id} entities={entities} /> },
          { key: "available_qty", header: "Tersedia", align: "right", render: (w) => <Angka v={w.available_qty} /> },
          ...(Number(p.totals?.pilih_roll_qty) > 0 ? [{ key: "pilih_roll_qty", header: "Di bawah grade", align: "right", render: (w) => <Angka v={w.pilih_roll_qty} /> }] : []),
          { key: "ditahan_qty", header: "Ditahan", align: "right", render: (w) => <Angka v={w.ditahan_qty} /> },
          { key: "wip_qty", header: "Diproses", align: "right", render: (w) => <Angka v={w.wip_qty} /> },
          { key: "on_hand_qty", header: "Stok fisik", align: "right", render: (w) => <Angka v={w.on_hand_qty} /> },
          { key: "atp_qty", header: "Siap dijanjikan", align: "right", render: (w) => <Angka v={w.atp_qty} tebal /> },
        ]} />
      <AtpPerPt p={p} entities={entities} />
    </div>
  );
}

/** Stok yang disisihkan: ditahan atau sedang diproses. Hanya dibaca: menahan dan melepas dilakukan per roll dari kartu rollnya (PP-06). */
function DaftarSisihan({ rows, entities, kosong, awalan, keterangan, ...umum }) {
  const { pageRows, pager } = usePagedRows(rows, { testId: `${awalan}-pager` });
  const alasan = (it) => [it.hold_type && it.hold_type !== "general" ? HOLD_TYPES.find((h) => h.value === it.hold_type)?.label || "Tahanan lain" : "",
    it[keterangan], it.ref_doc_id ? `menunggu ${it.ref_doc_id}` : ""].filter(Boolean).join(" · ");
  return (
    <ResponsiveTable testId={awalan} rows={pageRows} rowKey="ref_id" what="barang" empty={kosong} {...umum} footer={pager}
      columns={[
        { key: "product_name", header: "Barang", mobile: "title", render: (it) => <b title={it.product_name}>{it.product_name}</b> },
        { key: "sku", header: "SKU", mobile: "subtitle", lebar: 150 },
        { key: "warehouse_name", header: "Gudang" },
        { key: "owner_entity_id", header: "Pemilik", mobile: "badge", render: (it) => <EntityBadge entityId={it.owner_entity_id} entities={entities} /> },
        { key: "roll_nos", header: "Roll", wrap: true, mobileWrap: true, render: (it) => (it.roll_nos || []).join(", ") || `${it.roll_count} roll` },
        { key: "quantity", header: "Jumlah", align: "right", mobile: "amount", render: (it) => `${formatQty(it.quantity)} ${it.unit || ""}` },
        { key: "alasan", header: "Keterangan", wrap: true, mobileWrap: true, render: alasan },
      ]} />
  );
}
