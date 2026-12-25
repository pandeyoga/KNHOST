/** L03 LN-033 — Pemenuhan produksi per item: jalur supplier (PR→PO) atau makloon (PR→MKO), status & dokumen. */
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Factory, FileText, GitBranch, Loader2, PackageCheck, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { docStatus } from "./SpecialOrderShared";
import { formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { IsiHppPerkiraan } from "../catalog/HargaPokok";

const STATUS = {
  ready: ["Siap direalisasi", "var(--kn-action)", "var(--kn-action-soft)"], blocked: ["Belum bisa", "var(--kn-warning-text)", "var(--kn-warning-soft)"],
  realized: ["Terealisasi", "var(--kn-success-text)", "var(--kn-success-soft)"], partial: ["Sebagian dibeli", "var(--kn-warning-text)", "var(--kn-warning-soft)"], 
  replacement: ["Butuh pengganti", "var(--kn-warning-text)", "var(--kn-warning-soft)"], waiting_material: ["Menunggu bahan", "var(--kn-warning-text)", "var(--kn-warning-soft)"],
  needs_data: ["Data master kurang", "var(--kn-warning-text)", "var(--kn-warning-soft)"], error: ["Gagal — bisa diulang", "var(--kn-danger-text)", "var(--kn-danger-soft)"],
};
const BISA_DIBELI = ["ready", "error", "needs_data", "partial", "replacement"];   // `partial` = PO-nya dikurangi atau ditutup kurang (G6-A)
const SUSULAN = ["partial", "replacement"];   // sudah punya PO; yang dibeli hanya kekurangannya
const labelRealisasi = (n, skuBaru) => (n.status === "replacement" ? `Beli pengganti ${formatQty(n.pengganti)} ${n.unit}`
  : n.status === "partial" ? `Beli sisa ${formatQty(n.sisa_beli)} ${n.unit}`
    : n.status !== "ready" ? "Ulangi realisasi" : skuBaru ? "Rilis SKU & realisasi pengadaan" : "Realisasi pengadaan");
const MODE = { supplier: "Supplier", makloon: "Makloon", both: "Supplier atau makloon", unmapped: "Belum diatur" };

function Pill({ status, testId }) {
  const [label, fg, bg] = STATUS[status] || [status, "var(--kn-text-2)", "var(--kn-neutral-soft)"];
  return <span className="rounded-full px-2 py-0.5 text-fs-12 font-bold" style={{ color: fg, background: bg }} data-testid={testId}>{label}</span>;
}

function DocRow({ d, satuanDasar }) {
  return (
    <p className="text-fs-12" data-testid={`od-ful-doc-${d.id}`}>
      <b className="font-mono">{d.type === "po" ? "PO" : "MKO"} {d.number}</b> · {d.partner_name || "-"} · {docStatus(d.status)}
      {" · "}rencana {formatQty(d.quantity)} {d.unit}
      {d.type === "mko" && d.expected_output_qty ? ` · estimasi hasil ${formatQty(d.expected_output_qty)} ${satuanDasar || ""}` : ""}
      {` · diterima ${formatQty(d.received_qty || 0)}`}
      {d.type === "mko" && d.material_required ? ` · bahan dicadangkan ${formatQty(d.material_reserved)}/${formatQty(d.material_required)}` : ""}
      {d.material_shortage > 0 && <b className="text-kn-warning-text"> · kurang bahan {formatQty(d.material_shortage)}</b>}
    </p>
  );
}

function RouteEditor({ n, can, busy, onSave }) {
  const [route, setRoute] = useState(n.route || n.effective_route || "");
  const [reason, setReason] = useState("");
  const deviation = n.default_route && route && route !== n.default_route;
  const locked = n.active_docs.length > 0;
  if (!can.choose_route) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-2">
      <KNSelect className="field !w-52 !py-1 text-fs-12" value={route} onValueChange={setRoute} disabled={locked || busy} placeholder="Pilih jalur"
        data-testid={`od-ful-route-select-${n.key}`} options={[{ value: "purchase", label: "Supplier (PR → PO)" }, { value: "makloon", label: "Makloon (PR → MKO)" }]} />
      {(deviation || ["both", "unmapped"].includes(n.source_mode) || (route && route !== n.route)) && !locked && (
        <input className="input !w-64 !py-1 text-fs-12" placeholder={deviation ? n.route_from === "pemenang" ? "alasan tidak memakai pemenang sample (wajib)" : "alasan menyimpang dari default (wajib)" : "alasan memilih jalur"}
          value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`od-ful-route-reason-${n.key}`} />
      )}
      {!locked && (
        <button type="button" className="secondary-button !py-1 text-fs-12" disabled={busy || !route || route === n.route || (deviation && !reason.trim())}
          onClick={() => onSave(n.key, route, reason)} data-testid={`od-ful-route-save-${n.key}`}>Simpan jalur</button>
      )}
      {locked && <span className="text-fs-12 text-kn-text-2" data-testid={`od-ful-route-locked-${n.key}`}>Ganti jalur: batalkan dokumen aktif dulu (tombol di bawah) atau amandemen di modul PO/Order Makloon.</span>}
    </div>
  );
}

function CancelDocs({ n, can, busy, onCancel }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!can.cancel || n.active_docs.length === 0) return null;
  const submit = async () => { await onCancel(n.key, reason.trim()); setOpen(false); setReason(""); };
  if (!open) return <button type="button" className="secondary-button mr-2 mt-1.5 !py-1 text-fs-12" onClick={() => setOpen(true)} data-testid={`od-ful-cancel-open-${n.key}`}>Batalkan dokumen aktif</button>;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-2">
      <input className="field w-64 text-fs-12" placeholder="Alasan pembatalan (min. 5 karakter)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`od-ful-cancel-reason-${n.key}`} />
      <button type="button" className="secondary-button !py-1 text-fs-12 text-kn-danger-text" disabled={busy || reason.trim().length < 5}
        onClick={submit} data-testid={`od-ful-cancel-submit-${n.key}`}>Batalkan {n.active_docs.map((d) => d.number || d.id).join(", ")}</button>
      <button type="button" className="text-fs-12 text-kn-text-2" onClick={() => setOpen(false)} data-testid={`od-ful-cancel-close-${n.key}`}>Tutup</button>
      <p className="w-full text-fs-12 text-kn-text-2" data-testid={`od-ful-cancel-info-${n.key}`}>Permintaan barang ini di dokumen itu ikut dibatalkan. Barang lain di PO atau PR yang sama tetap berjalan.</p>
    </div>
  );
}

/** Semua PR barang ini, dari mana pun dibuatnya. */
function DaftarPr({ n }) {
  const prs = n.prs?.length ? n.prs : n.pr ? [n.pr] : [];
  if (!prs.length) return null;
  return (
    <div className="mt-1 text-fs-12" data-testid={`od-ful-pr-${n.key}`}>
      {prs.map((p) => <p key={p.id}><b className="font-mono">{p.number}</b> · {docStatus(p.status)}{p.jumlah ? ` · ${formatQty(p.jumlah)} ${n.unit}` : ""}{p.barang_lain > 0 ? ` · bersama ${p.barang_lain} barang lain` : ""}</p>)}
    </div>
  );
}

const RouteForm = lazy(() => import("../catalog/FamilyRoutesTab").then((m) => ({ default: m.RouteForm })));

/** G1-H — artikel yang belum punya rute makloon dibuatkan di sini, terisi menurut pemenang sample; rute utama tidak berubah. */
function BuatRuteMakloon({ n, orderId, can, busy, onDone }) {
  const [awal, setAwal] = useState(null);
  const [memuat, setMemuat] = useState(false);
  const [err, setErr] = useState("");
  const alamat = `${API}/special-orders/${orderId}/fulfillment/${n.key}/makloon-route`;
  if (!n.tawarkan_rute) return null;
  if (!can.makloon_route) {
    return <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid={`od-ful-route-ask-${n.key}`}>Minta orang yang boleh mengubah rute produk untuk membuatkannya.</p>;
  }
  const buka = async () => {
    setMemuat(true); setErr("");
    try { setAwal((await axios.get(alamat)).data); } catch (e) { setErr(apiErrorText(e, "Isian rute gagal dimuat.")); } finally { setMemuat(false); }
  };
  return (
    <>
      {err && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid={`od-ful-route-error-${n.key}`}>{err}</p>}
      <button type="button" className="primary-button btn-sm mr-2 mt-1.5" disabled={busy || memuat} onClick={buka} data-testid={`od-ful-make-route-${n.key}`}>
        {memuat ? <Loader2 size={12} className="spin" /> : <GitBranch size={12} />} Buat rute makloon
      </button>
      {awal && (
        <Suspense fallback={null}>
          <RouteForm family={awal.family} initial={awal.initial} opts={awal.opts} onClose={() => setAwal(null)}
            onCreate={(body) => axios.post(alamat, body).then((r) => r.data)} onSaved={(r) => { setAwal(null); onDone(r.fulfillment); }} />
        </Suspense>
      )}
    </>
  );
}

function NeedCard({ n, galat, can, busy, orderId, onSave, onRealize, onCancel, onPr, onRoute }) {
  const newSku = !!n.product_id && !["", null, undefined, "produksi"].includes(n.product_lifecycle);
  const [alasan, setAlasan] = useState("");   // G1-H — alasan jalur diisi di samping tombolnya, bukan ditolak sesudah ditekan
  const bisaRealisasi = can.realize && !n.data_kurang && (!newSku || can.release) && BISA_DIBELI.includes(n.status) && !(SUSULAN.includes(n.status) && n.blockers.length > 0);
  const bisaPr = can.create_pr && n.can_create_pr;
  const mintaAlasan = !!n.butuh_alasan_jalur && (bisaRealisasi || bisaPr);
  const tahan = busy || (mintaAlasan && !alasan.trim());
  return (
    <div className="rounded-lg border border-kn-divider p-2.5" data-testid={`od-ful-item-${n.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-fs-12 font-semibold">Item {n.line_no} · {n.description || n.product_name || "-"} {n.product_sku && <span className="font-mono text-fs-12 text-kn-text-2">({n.product_sku})</span>}</p>
        <Pill status={n.status} testId={`od-ful-status-${n.key}`} />
      </div>
      <p className="mt-0.5 text-fs-12 text-kn-text-2" data-testid={`od-ful-route-info-${n.key}`}>
        {formatQty(n.quantity)} {n.unit}{n.quantity_base && n.base_unit !== n.unit ? ` (= ${formatQty(n.quantity_base)} ${n.base_unit})` : ""} · sumber master <b>{MODE[n.source_mode] || n.source_mode}</b>
        {" · "}jalur <b>{n.route ? (n.route === "purchase" ? "Supplier" : "Makloon") : n.default_route ? `${n.default_route === "purchase" ? "Supplier" : "Makloon"} (${n.route_from === "pemenang" ? "ikut pemenang sample" : "default"})` : "belum dipilih"}</b>
        {n.state?.deviation && <span className="text-kn-warning-text"> · menyimpang dari {n.route_from === "pemenang" ? "pemenang sample" : "default"}{n.state.reason ? `: ${n.state.reason}` : ""}</span>}
        {n.supplier_name && ` · supplier pemenang uji ${n.supplier_name}`}
      </p>
      {n.blockers.length > 0 && n.status !== "realized" && <ul className="mt-1 list-disc pl-4 text-fs-12 text-kn-warning-text" data-testid={`od-ful-blockers-${n.key}`}>{n.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
      {galat && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid={`od-ful-error-${n.key}`}>{galat}</p>}
      {!galat && n.error && n.status !== "realized" && !(mintaAlasan && n.error.includes(n.butuh_alasan_jalur)) && !(newSku && /tidak berwenang merilis/i.test(n.error)) && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid={`od-ful-error-${n.key}`}>{n.error}</p>}
      <IsiHppPerkiraan bahan={n.bahan_tanpa_hpp} testId={`od-ful-isi-hpp-${n.key}`} />
      {(n.warnings || []).map((w) => <p key={w} className="mt-1 text-fs-12 text-kn-warning-text" data-testid={`od-ful-warning-${n.key}`}>{w}</p>)}
      <DaftarPr n={n} />
      {n.docs.map((d) => <DocRow key={d.id} d={d} satuanDasar={n.base_unit} />)}
      {n.history_docs.length > 0 && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`od-ful-history-${n.key}`}>Riwayat: {n.history_docs.map((d) => `${d.type.toUpperCase()} ${d.number || d.id} (${docStatus(d.status || "cancelled")})`).join(", ")}</p>}
      <RouteEditor n={n} can={can} busy={busy} onSave={onSave} />
      <CancelDocs n={n} can={can} busy={busy} onCancel={onCancel} />
      {/* 23 Okt — SKU baru (belum rilis): realisasi sekaligus merilis ke produksi = wewenang Manajer. Peran lain dulu
          melihat tombol aktif lalu ditolak dengan pesan peran mentah. */}
      {newSku && BISA_DIBELI.includes(n.status) && !can.release && (
        <p className="mt-1.5 text-fs-12 text-kn-warning-text" data-testid={`od-ful-wait-release-${n.key}`}>
          SKU baru <b className="font-mono">{n.product_sku}</b> — realisasi oleh Manajer (sekaligus merilis SKU ke produksi).
        </p>
      )}
      <BuatRuteMakloon n={n} orderId={orderId} can={can} busy={busy} onDone={onRoute} />
      {mintaAlasan && (
        <label className="mt-2 block max-w-md">
          <span className="field-label">Alasan memilih jalur {(n.effective_route || n.route) === "makloon" ? "makloon" : "beli"} *</span>
          <input className="field w-full" value={alasan} onChange={(e) => setAlasan(e.target.value)} data-testid={`od-ful-route-need-${n.key}`} />
          <span className="mt-1 block text-fs-12 text-kn-text-2">{n.butuh_alasan_jalur}</span>
        </label>
      )}
      {bisaRealisasi && (
        <button type="button" className="primary-button mr-2 mt-1.5 !py-1 text-fs-12" disabled={tahan} onClick={() => onRealize(n.key, alasan.trim())} data-testid={`od-ful-realize-${n.key}`}>
          {busy ? <Loader2 size={12} className="spin" /> : <PackageCheck size={12} />} {labelRealisasi(n, newSku)}
        </button>
      )}
      {/* G1-H — PR dinilai per barang: tampil selama masih ada kebutuhan barang INI yang belum diminta atau dibeli. */}
      {bisaPr && (
        <button type="button" className="secondary-button btn-sm mt-1.5" disabled={tahan} onClick={() => onPr(n.key, alasan.trim())} data-testid={`od-ful-create-pr-${n.key}`}>
          <FileText size={12} /> Buat PR{n.belum_diminta && n.belum_diminta < n.quantity ? ` ${formatQty(n.belum_diminta)} ${n.unit}` : ""}</button>
      )}
    </div>
  );
}

export default function SpecialOrderFulfillmentPanel({ order, onUpdated, onKurang }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [galat, setGalat] = useState({});   // galat tombol tampil di barangnya, sampai dicoba lagi atau dimuat ulang
  const show = !["draft", "pending_approval", "cancelled"].includes(order.status);
  // 23 Okt — sebelum harga final dikunci panel ini ringkas (dulu: kartu per item + dropdown/tombol "Simpan jalur"
  // tampil sejak OD disetujui, menumpuk di tengah tahap desain). MD tetap bisa mengatur jalur lebih awal.
  const early = !(order.pricing || {}).locked && !["in_production", "ready", "shipped", "done"].includes(order.status);
  const [expanded, setExpanded] = useState(false);
  const load = useCallback(() => {
    axios.get(`${API}/special-orders/${order.id}/fulfillment`).then((r) => setData(r.data)).catch((e) => setErr(apiErrorText(e, "Gagal memuat pemenuhan.")));
  }, [order.id]);
  useEffect(() => { if (show) load(); }, [show, load, order.updated_at]);
  const kurang = (data?.items || []).some((n) => n.data_kurang);   // tombol "Buat PR Pengadaan" di kepala pesanan ikut ditahan
  useEffect(() => { onKurang?.(kurang); }, [onKurang, kurang]);
  if (!show) return null;
  if (!data) return err ? <section className="section-card !p-3" data-testid="od-fulfillment"><p className="text-fs-12 text-kn-danger-text" data-testid="od-ful-error">{err}</p></section> : null;
  // Jawaban aksi tidak membawa `can`; akses yang sudah dimuat dipertahankan.
  const terima = (f) => setData((d) => ({ ...f, can: f.can || d?.can }));
  const act = async (key, fn) => {
    setBusy(true); setErr(""); setGalat({});
    try { const r = await fn(); terima(r.data.fulfillment); const o = await axios.get(`${API}/special-orders/${order.id}`); onUpdated?.(o.data); }
    catch (e) { setGalat({ [key]: apiErrorText(e, "Aksi gagal.") }); load(); } finally { setBusy(false); }
  };
  const onSave = (key, route, reason) => act(key, () => axios.post(`${API}/special-orders/${order.id}/fulfillment/${key}/route`, { route, reason }));
  const denganAlasan = (alasan) => (alasan ? { route_reason: alasan } : {});
  const onRealize = (key, alasan) => act(key, () => axios.post(`${API}/special-orders/${order.id}/fulfillment/${key}/realize`, denganAlasan(alasan)));
  const onPr = (key, alasan) => act(key, async () => {
    await axios.post(`${API}/special-orders/${order.id}/create-pr`, { item_key: key, submit_now: true, ...denganAlasan(alasan) });
    const r = await axios.get(`${API}/special-orders/${order.id}/fulfillment`);
    return { data: { fulfillment: r.data } };
  });
  const onCancel = (key, reason) => act(key, () => axios.post(`${API}/special-orders/${order.id}/fulfillment/${key}/cancel`, { reason }));
  return (
    <section className="section-card !p-3" data-testid="od-fulfillment">
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="flex items-center gap-1 text-fs-12 font-bold text-kn-text-2"><Factory size={12} /> Pembelian dan makloon per barang</p>
        <button type="button" className="secondary-button !py-0.5 text-fs-12" onClick={() => { setErr(""); setGalat({}); load(); }} data-testid="od-ful-refresh"><RefreshCw size={11} /> Muat ulang</button>
      </div>
      {err && <p className="mb-2 text-fs-12 text-kn-danger-text" data-testid="od-ful-error">{err}</p>}
      {early && !expanded ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed border-kn-divider px-2.5 py-2 text-fs-12 text-kn-text-2" data-testid="od-ful-early">
          <span>Pembelian dimulai sesudah harga dikunci.
            {data.items.some((n) => n.route) ? ` Jalur sudah diatur: ${data.items.filter((n) => n.route).length} item.` : ""}</span>
          {(data.can || {}).choose_route && (
            <button type="button" className="secondary-button !py-0.5 text-fs-12" onClick={() => setExpanded(true)} data-testid="od-ful-expand">Atur jalur lebih awal</button>
          )}
        </div>
      ) : (
        <>
          <div className="grid gap-2">{data.items.map((n) => <NeedCard key={n.key} n={n} galat={galat[n.key]} can={data.can || {}} busy={busy} orderId={order.id} onSave={onSave} onRealize={onRealize} onCancel={onCancel} onPr={onPr} onRoute={terima} />)}</div>
        </>
      )}
    </section>
  );
}
