/** L03 LN-033 — Pemenuhan produksi per item: jalur supplier (PR→PO) atau makloon (PR→MKO), status & dokumen. */
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Factory } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import { Kotak } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { docStatus } from "./SpecialOrderShared";
import { formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import { IsiHppPerkiraan } from "../catalog/HargaPokok";

const STATUS = {
  ready: ["Siap direalisasi", "info"], blocked: ["Belum bisa", "warning"], realized: ["Terealisasi", "success"], partial: ["Sebagian dibeli", "warning"],
  replacement: ["Butuh pengganti", "warning"], waiting_material: ["Menunggu bahan", "warning"], needs_data: ["Data master kurang", "warning"], error: ["Gagal, bisa diulang", "danger"],
};
const BISA_DIBELI = ["ready", "error", "needs_data", "partial", "replacement"];   // `partial` = PO-nya dikurangi atau ditutup kurang (G6-A)
const SUSULAN = ["partial", "replacement"];   // sudah punya PO; yang dibeli hanya kekurangannya
const labelRealisasi = (n, skuBaru) => (n.status === "replacement" ? `Beli pengganti ${formatQty(n.pengganti)} ${n.unit}`
  : n.status === "partial" ? `Beli sisa ${formatQty(n.sisa_beli)} ${n.unit}`
    : n.status !== "ready" ? "Ulangi realisasi" : skuBaru ? "Rilis SKU dan realisasi pengadaan" : "Realisasi pengadaan");
const MODE = { supplier: "Supplier", makloon: "Makloon", both: "Supplier atau makloon", unmapped: "Belum diatur" };

function Pill({ status, testId }) {
  const [label, tone] = STATUS[status] || [status, "neutral"];
  return <StatusBadge status={status} label={label} tone={tone} testId={testId} />;
}

function DocRow({ d, satuanDasar }) {
  const rincian = [d.partner_name, docStatus(d.status), `rencana ${formatQty(d.quantity)} ${d.unit}`,
    d.type === "mko" && d.expected_output_qty && `perkiraan hasil ${formatQty(d.expected_output_qty)} ${satuanDasar || ""}`,
    `diterima ${formatQty(d.received_qty || 0)}`,
    d.type === "mko" && d.material_required && `bahan dicadangkan ${formatQty(d.material_reserved)} dari ${formatQty(d.material_required)}`].filter(Boolean);
  return (
    <p data-testid={`od-ful-doc-${d.id}`}>
      <b>{d.type === "po" ? "PO" : "MKO"} {d.number}</b> <span className="text-kn-text-2">{rincian.join(", ")}</span>
      {d.material_shortage > 0 && <span className="text-kn-warning-text">, kurang bahan {formatQty(d.material_shortage)}</span>}
    </p>
  );
}

function RouteEditor({ n, can, busy, onSave }) {
  const [route, setRoute] = useState(n.route || n.effective_route || "");
  const [reason, setReason] = useState("");
  const deviation = n.default_route && route && route !== n.default_route;
  const locked = n.active_docs.length > 0;
  if (!can.choose_route) return null;
  const perluAlasan = (deviation || ["both", "unmapped"].includes(n.source_mode) || (route && route !== n.route)) && !locked;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="block w-56"><span className="field-label">Jalur</span>
        <KNSelect className="field w-full" value={route} onValueChange={setRoute} disabled={locked || busy} placeholder="Pilih jalur"
          data-testid={`od-ful-route-select-${n.key}`} options={[{ value: "purchase", label: "Supplier (PR lalu PO)" }, { value: "makloon", label: "Makloon (PR lalu MKO)" }]} /></label>
      {perluAlasan && (
        <label className="block min-w-[220px] flex-1"><span className="field-label">{deviation ? (n.route_from === "pemenang" ? "Alasan tidak memakai pemenang sample (wajib)" : "Alasan berbeda dari jalur bawaan (wajib)") : "Alasan memilih jalur"}</span>
          <input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`od-ful-route-reason-${n.key}`} /></label>
      )}
      {!locked && (
        <Button disabled={busy || !route || route === n.route || (deviation && !reason.trim())}
          onClick={() => onSave(n.key, route, reason)} testId={`od-ful-route-save-${n.key}`}>Simpan jalur</Button>
      )}
      {locked && <span className="text-fs-12 text-kn-text-2" data-testid={`od-ful-route-locked-${n.key}`}>Untuk ganti jalur, batalkan dulu dokumen aktifnya atau ubah lewat amandemen PO atau order makloon.</span>}
    </div>
  );
}

function CancelDocs({ n, can, busy, onCancel }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!can.cancel || n.active_docs.length === 0) return null;
  const submit = () => tutupBilaBerhasil(() => onCancel(n.key, reason.trim()), () => { setOpen(false); setReason(""); });
  if (!open) return <Button kecil onClick={() => setOpen(true)} testId={`od-ful-cancel-open-${n.key}`}>Batalkan dokumen aktif</Button>;
  return (
    <div className="w-full space-y-2 rounded-md bg-kn-neutral-soft p-3">
      <label className="block"><span className="field-label">Alasan pembatalan (paling sedikit 5 huruf)</span>
        <input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`od-ful-cancel-reason-${n.key}`} /></label>
      <p className="text-fs-12 text-kn-text-2" data-testid={`od-ful-cancel-info-${n.key}`}>Permintaan barang ini di dokumen itu ikut dibatalkan. Barang lain di PO atau PR yang sama tetap berjalan.</p>
      <span className="flex flex-wrap gap-2">
        <Button onClick={() => setOpen(false)} testId={`od-ful-cancel-close-${n.key}`}>Tutup</Button>
        <Button jenis="bahaya" sibuk={busy} disabled={reason.trim().length < 5} onClick={submit} testId={`od-ful-cancel-submit-${n.key}`}>Batalkan {n.active_docs.map((d) => d.number || d.id).join(", ")}</Button>
      </span>
    </div>
  );
}

/** Semua PR barang ini, dari mana pun dibuatnya. */
function DaftarPr({ n }) {
  const prs = n.prs?.length ? n.prs : n.pr ? [n.pr] : [];
  if (!prs.length) return null;
  return (
    <div data-testid={`od-ful-pr-${n.key}`}>
      {prs.map((p) => <p key={p.id}><b>{p.number}</b> <span className="text-kn-text-2">{docStatus(p.status)}{p.jumlah ? ` · ${formatQty(p.jumlah)} ${n.unit}` : ""}{p.barang_lain > 0 ? ` · bersama ${p.barang_lain} barang lain` : ""}</span></p>)}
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
    return <p className="text-fs-13 text-kn-text-2" data-testid={`od-ful-route-ask-${n.key}`}>Minta orang yang boleh mengubah rute produk untuk membuatkannya.</p>;
  }
  const buka = async () => {
    setMemuat(true); setErr("");
    try { setAwal((await axios.get(alamat)).data); } catch (e) { setErr(apiErrorText(e, "Isian rute gagal dimuat.")); } finally { setMemuat(false); }
  };
  return (
    <>
      <ErrorNotice message={err} testId={`od-ful-route-error-${n.key}`} />
      <Button jenis="utama" kecil sibuk={memuat} disabled={busy} onClick={buka} testId={`od-ful-make-route-${n.key}`}>Buat rute makloon</Button>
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
  const namaJalur = (r) => (r === "purchase" ? "Supplier" : "Makloon");
  const galatLama = !galat && n.error && n.status !== "realized" && !(mintaAlasan && n.error.includes(n.butuh_alasan_jalur)) && !(newSku && /tidak berwenang merilis/i.test(n.error));
  return (
    <div className="space-y-2 py-3 text-fs-13 first:pt-0 last:pb-0" data-testid={`od-ful-item-${n.key}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p><b>{n.line_no}. {n.description || n.product_name || "-"}</b>{n.product_sku && <span className="text-kn-text-2"> ({n.product_sku})</span>}</p>
        <Pill status={n.status} testId={`od-ful-status-${n.key}`} />
      </div>
      <p className="text-kn-text-2" data-testid={`od-ful-route-info-${n.key}`}>
        {formatQty(n.quantity)} {n.unit}{n.quantity_base && n.base_unit !== n.unit ? ` (= ${formatQty(n.quantity_base)} ${n.base_unit})` : ""}, sumber di master: {MODE[n.source_mode] || n.source_mode},
        {" "}jalur: {n.route ? namaJalur(n.route) : n.default_route ? `${namaJalur(n.default_route)} (${n.route_from === "pemenang" ? "ikut pemenang sample" : "bawaan"})` : "belum dipilih"}
        {n.state?.deviation && <span className="text-kn-warning-text">, berbeda dari {n.route_from === "pemenang" ? "pemenang sample" : "jalur bawaan"}{n.state.reason ? `: ${n.state.reason}` : ""}</span>}
        {n.supplier_name && `, supplier pemenang uji ${n.supplier_name}`}
      </p>
      {n.blockers.length > 0 && n.status !== "realized" && <ul className="list-disc pl-4 text-kn-warning-text" data-testid={`od-ful-blockers-${n.key}`}>{n.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
      {(galat || galatLama) && <p className="text-kn-danger-text" data-testid={`od-ful-error-${n.key}`}>{galat || n.error}</p>}
      <IsiHppPerkiraan bahan={n.bahan_tanpa_hpp} testId={`od-ful-isi-hpp-${n.key}`} />
      {(n.warnings || []).map((w) => <p key={w} className="text-kn-warning-text" data-testid={`od-ful-warning-${n.key}`}>{w}</p>)}
      <DaftarPr n={n} />
      {n.docs.map((d) => <DocRow key={d.id} d={d} satuanDasar={n.base_unit} />)}
      {n.history_docs.length > 0 && <p className="text-fs-12 text-kn-text-2" data-testid={`od-ful-history-${n.key}`}>Riwayat: {n.history_docs.map((d) => `${d.type.toUpperCase()} ${d.number || d.id} (${docStatus(d.status || "cancelled")})`).join(", ")}</p>}
      <RouteEditor n={n} can={can} busy={busy} onSave={onSave} />
      {/* 23 Okt — SKU baru (belum rilis): realisasi sekaligus merilis ke produksi = wewenang tersendiri (`can.release`). */}
      {newSku && BISA_DIBELI.includes(n.status) && !can.release && (
        <p className="text-kn-warning-text" data-testid={`od-ful-wait-release-${n.key}`}>
          SKU baru {n.product_sku} menunggu direalisasi oleh yang berwenang merilis SKU ke produksi.
        </p>
      )}
      {mintaAlasan && (
        <label className="block max-w-md">
          <span className="field-label">Alasan memilih jalur {(n.effective_route || n.route) === "makloon" ? "makloon" : "beli"} (wajib)</span>
          <input className="field w-full" value={alasan} onChange={(e) => setAlasan(e.target.value)} data-testid={`od-ful-route-need-${n.key}`} />
          <span className="mt-1 block text-fs-12 text-kn-text-2">{n.butuh_alasan_jalur}</span>
        </label>
      )}
      <div className="flex flex-wrap items-start gap-2">
        <CancelDocs n={n} can={can} busy={busy} onCancel={onCancel} />
        <BuatRuteMakloon n={n} orderId={orderId} can={can} busy={busy} onDone={onRoute} />
        {/* G1-H — PR dinilai per barang: tampil selama masih ada kebutuhan barang INI yang belum diminta atau dibeli. */}
        {bisaPr && (
          <Button kecil disabled={tahan} onClick={() => onPr(n.key, alasan.trim())} testId={`od-ful-create-pr-${n.key}`}>Buat PR{n.belum_diminta && n.belum_diminta < n.quantity ? ` ${formatQty(n.belum_diminta)} ${n.unit}` : ""}</Button>
        )}
        {bisaRealisasi && (
          <Button jenis="utama" kecil sibuk={busy} disabled={tahan} onClick={() => onRealize(n.key, alasan.trim())} testId={`od-ful-realize-${n.key}`}>{labelRealisasi(n, newSku)}</Button>
        )}
      </div>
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
  if (!data) return err ? <Kotak testId="od-fulfillment" ikon={Factory} judul="Pembelian dan makloon per barang"><ErrorNotice message={err} testId="od-ful-error" onRetry={load} /></Kotak> : null;
  // Jawaban aksi tidak membawa `can`; akses yang sudah dimuat dipertahankan.
  const terima = (f) => setData((d) => ({ ...f, can: f.can || d?.can }));
  const act = async (key, fn) => {
    setBusy(true); setErr(""); setGalat({});
    try { const r = await fn(); terima(r.data.fulfillment); const o = await axios.get(`${API}/special-orders/${order.id}`); onUpdated?.(o.data); return { ok: true }; }
    catch (e) { const error = apiErrorText(e, "Aksi gagal."); setGalat({ [key]: error }); load(); return { ok: false, error }; } finally { setBusy(false); }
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
    <Kotak testId="od-fulfillment" ikon={Factory} judul="Pembelian dan makloon per barang"
      kanan={<Button jenis="teks" kecil onClick={() => { setErr(""); setGalat({}); load(); }} testId="od-ful-refresh">Muat ulang</Button>}>
      <ErrorNotice message={err} testId="od-ful-error" />
      {early && !expanded ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-fs-13 text-kn-text-2" data-testid="od-ful-early">
          <span>Pembelian dimulai sesudah harga dikunci.
            {data.items.some((n) => n.route) ? ` Jalur sudah diatur untuk ${data.items.filter((n) => n.route).length} barang.` : ""}</span>
          {(data.can || {}).choose_route && <Button kecil onClick={() => setExpanded(true)} testId="od-ful-expand">Atur jalur lebih awal</Button>}
        </div>
      ) : (
        <div className="divide-y divide-kn-divider">{data.items.map((n) => <NeedCard key={n.key} n={n} galat={galat[n.key]} can={data.can || {}} busy={busy} orderId={order.id} onSave={onSave} onRealize={onRealize} onCancel={onCancel} onPr={onPr} onRoute={terima} />)}</div>
      )}
    </Kotak>
  );
}
