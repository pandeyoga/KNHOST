/**
 * StockFigures (FIX-2, audit 9 Nov 2026 — B1 UI-06/07/40, B3a §10, B4 ADS-1…7) — SATU komponen "dua angka" stok.
 *
 * Keinginan pemilik: "user bisa melihat jelas stok dari semua bahkan multi entitas sampai barang yang akan datang,
 * tetapi banyaknya angka membuat pusing — angka lain muncul ketika lihat detail." Maka setiap layar stok hanya
 * menampilkan DUA angka "Tersedia":
 *   · LOKAL  — cakupan kerja pengguna (PT aktif × site kerja / lokasi jualan POS),
 *   · GLOBAL — benar-benar total semua PT & semua gudang aktif,
 * masing-masing ROLL dulu lalu panjang + satuan (`QtyDual`). Klik/ketuk → rincian (`DetailModal` baku): per lokasi
 * (site → gedung), per PT, per status, akan datang, dan ATP — angka dari SATU layanan server
 * (`GET /api/stock/figures/{product_id}`, `backend/services/stock_figures.py`). FE TIDAK menjumlah ulang stok;
 * satu-satunya penjumlahan adalah varian satu keluarga (satuan sama) untuk kartu katalog (`sumFigures`).
 *
 * Istilah mengikuti KN_32 (Tersedia · Dipesan · Dialokasikan · Karantina · Dalam Perjalanan · Stok Fisik).
 * Ukuran: huruf ≥ 12 px di desktop; `size="lg"` (HP) ≥ 14 px dan target sentuh ≥ 48 px (B4).
 */
import { useEffect, useMemo, useState } from "react";
import { ChevronRight, Info, MapPin, Globe2 } from "lucide-react";
import axios, { API } from "../services/apiClient";
import DetailModal from "./DetailModal";
import { KEADAAN_STOK } from "./LencanaStok";
import ErrorNotice from "./ErrorNotice";
import ResponsiveTable from "./ResponsiveTable";
import PilihRoll, { gabungPilihRoll } from "./PilihRoll";
import QtyDual from "./QtyDual";
import StokSales from "./StokSales";
import { formatQty } from "../utils/formatters";
import { anggotaVarian, semuaVersi } from "../utils/variants";

const STATE_TEXT = Object.fromEntries(Object.entries(KEADAAN_STOK).map(([k, v]) => [k, v.label]));
/* Angka 0 tidak merah (T-14): kosong di PT atau lokasi ini bukan kesalahan, dan barangnya sering ada di PT lain (angka grup di bawahnya).
   Kata "Habis" baru merah bila seluruh grup memang kosong. */
const STATE_CLS = { habis: "text-kn-text-2", pilih_roll: "text-kn-text-2", rendah: "text-kn-warning-text", ada: "text-kn-success-text" };
export const FIGURE_HINTS = {
  local: "Tersedia di cakupan kerja Anda: PT aktif × lokasi kerja (POS: lokasi jualan; gudang: lokasi tugas).",
  global: "Tersedia benar-benar total: semua PT dan semua gudang aktif.",
  available: "Tersedia = roll siap jual dikurangi panjang dipesan potong, reservasi, tahan QC/karantina, dan cadangan makloon. Bisa dipesan tanpa memilih roll; yang mutunya di bawah grade kodenya disebut terpisah.",
};

/** Satu aturan status angka (dipakai bila server tidak mengirim `state`, mis. hasil penjumlahan varian).
 *  Ambang = `low_stock_qty` kiriman server (`stock_availability.LOW_STOCK_QTY`); 100 hanya cadangan bila tak ada. */
export function stateOf(qty, lowQty = 100) {
  const q = Number(qty || 0);
  if (q <= 0.001) return "habis";
  return q < Number(lowQty || 100) ? "rendah" : "ada";
}

/** `stateOf` bila yang tersisa hanya kain yang dipesan dengan memilih rollnya (PP-17): bukan "Habis". */
const keadaan = (qty, low, lain) => { const s = stateOf(qty, low); return s === "habis" && lain?.qty > 0 ? "pilih_roll" : s; };

/** Status angka LOKAL/GLOBAL satu baris papan stok (`/inventory/status-board` → `stock_figures`) — satu aturan untuk
 *  chip "Habis di cakupan saya" / "Habis di grup" di desktop & HP (B1 UI-40). `fallbackQty` hanya bila server lama. */
export function figureState(row, kind, fallbackQty = 0) {
  return row?.stock_figures?.[kind]?.state || stateOf(fallbackQty, row?.stock_figures?.low_stock_qty);
}

/** Jumlahkan dua angka beberapa varian SATU keluarga (satuan sama). `variants[].stock_figures` dari server;
 *  varian kembar yang digabung (`merged_members`) ikut dijumlah. Mengembalikan null bila tidak ada data. */
export function sumFigures(variants = []) {
  const members = variants.flatMap(anggotaVarian);
  const withFig = members.filter((m) => m && m.stock_figures);
  if (!withFig.length) return null;
  const low = withFig[0].stock_figures.low_stock_qty;
  const acc = { unit: withFig[0].stock_figures.unit || "", low_stock_qty: low,
    local: { qty: 0, rolls: 0 }, global: { qty: 0, rolls: 0 } };
  for (const m of withFig) {
    for (const k of ["local", "global"]) {
      acc[k].qty += Number(m.stock_figures[k]?.qty || 0);
      acc[k].rolls += Number(m.stock_figures[k]?.rolls || 0);
    }
  }
  for (const k of ["local", "global"]) {
    acc[k].qty = Math.round(acc[k].qty * 100) / 100;
    const lain = gabungPilihRoll(withFig.map((m) => m.stock_figures[k]?.pilih_roll));
    if (lain) acc[k].pilih_roll = lain;
    acc[k].state = keadaan(acc[k].qty, low, lain);
  }
  return acc;
}

/** Dua angka untuk satu KELUARGA produk (kartu katalog POS/HP). LOKAL = stok di kota jualan pilihan (`siteStock`
 *  dari `/pos/site-stock`, definisi tunggal yang sama) bila ada, selain itu `stock_figures.local`; GLOBAL =
 *  `stock_figures.global`. Mengembalikan {local, global, unit, localLabel, badge}. */
export function figuresForGroup(group, { siteStock = null, siteName = "", entityName = "" } = {}) {
  const variants = semuaVersi(group?.variants);
  const sum = sumFigures(variants);
  const unit = sum?.unit || group?.base?.base_unit || "meter";
  const low = sum?.low_stock_qty;
  let local = sum?.local || null;
  if (!local && group?.totalOwn !== null && group?.totalOwn !== undefined) {   // server lama tanpa `stock_figures`
    local = { qty: Number(group.totalOwn || 0), rolls: Number(group.totalOwnRolls || 0), state: stateOf(group.totalOwn, low) };
  }
  let localLabel = entityName || "PT saya";
  if (siteStock) {
    const qty = Math.round(variants.reduce((t, v) => t + Number(siteStock[v.id]?.own_qty || 0), 0) * 100) / 100;
    const rolls = variants.reduce((t, v) => t + Number(siteStock[v.id]?.rolls || 0), 0);
    const lain = gabungPilihRoll(variants.map((v) => siteStock[v.id]?.pilih_roll));
    local = { qty, rolls, state: keadaan(qty, low, lain), ...(lain ? { pilih_roll: lain } : {}) };
    localLabel = [siteName || "Lokasi ini", entityName].filter(Boolean).join(" · ");
  }
  const global = sum?.global || { qty: Number(group?.totalAvailable || 0), rolls: Number(group?.totalRolls || 0),
    state: stateOf(group?.totalAvailable, low) };
  // Lencana kartu: tombol jual hanya mati bila GLOBAL habis (stok PT/lokasi lain tetap bisa dipenuhi Admin Sales).
  let badge = { key: "ada", text: "Tersedia", tone: "success" };
  if (global.state === "habis") badge = { key: "habis", text: "Habis", tone: "danger" };
  else if ((local || global).state === "pilih_roll") badge = { key: "pilih_roll", text: "Pilih rollnya", tone: "warning" };
  else if (local && local.state === "habis") badge = { key: "lokal_habis", text: "Habis di lokasi ini", tone: "warning" };
  else if (local && local.state === "rendah") badge = { key: "rendah", text: "Stok rendah", tone: "warning" };
  return { local, global, unit, localLabel, badge };
}

function FigureLine({ kind, fig, unit, label, big, testId }) {
  const Icon = kind === "local" ? MapPin : Globe2;
  const state = fig?.state || stateOf(fig?.qty);
  return (
    // Kartu HP sempit: bila label dan angka tidak muat sebaris, angkanya turun ke baris sendiri. `grid-cols-1` di wadahnya
    // menahan lebar baris selebar kartu, jadi tidak pernah terpotong.
    <div className="flex flex-wrap items-baseline justify-between gap-x-2" data-testid={testId}>
      <span className={`inline-flex min-w-0 max-w-full items-center gap-1 ${big ? "text-fs-14" : "text-fs-12"} text-kn-text-2`}
        title={FIGURE_HINTS[kind]}>
        <Icon size={big ? 14 : 12} className="shrink-0" aria-hidden="true" />
        <span className="truncate">{label}</span>
      </span>
      <span className={`ml-auto min-w-0 max-w-full text-right [&>span>span:last-child]:whitespace-nowrap ${big ? "text-fs-16" : "text-fs-13"} ${kind === "local" ? STATE_CLS[state] : "text-kn-text"}`}>
        {fig ? <QtyDual rolls={fig.rolls ?? null} measure={fig.qty ?? 0} unit={unit} testId={testId ? `${testId}-qty` : ""} />
          : <span className="text-kn-text-2">—</span>}
      </span>
    </div>
  );
}

export default function StockFigures({
  local = null, global = null, unit = "", localLabel = "", globalLabel = "Total grup (semua PT)", productIds = [],
  productLabels = {}, city = "", size = "md", title = "Tersedia", showState = false, testId = "stock-figures",
  className = "",
}) {
  const [open, setOpen] = useState(false);
  const big = size === "lg";
  const ids = (productIds || []).filter(Boolean);
  const state = local?.state || stateOf(local?.qty);
  const body = (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className={`inline-flex items-center gap-1 font-semibold ${big ? "text-fs-14" : "text-fs-12"} text-kn-text`}
          title={FIGURE_HINTS.available}>
          {title} <Info size={big ? 14 : 12} className="text-kn-text-2" aria-hidden="true" />
          {showState && (
            <span data-testid={`${testId}-state`} className={`ml-1 font-semibold ${state === "habis" && global && stateOf(global.qty) === "habis" ? "text-kn-danger-text" : STATE_CLS[state]}`}>· {STATE_TEXT[state]}</span>
          )}
        </span>
        {ids.length > 0 && <ChevronRight size={big ? 18 : 14} className="text-kn-text-2" aria-hidden="true" />}
      </div>
      <FigureLine kind="local" fig={local} unit={unit} label={localLabel || "Cakupan saya"} big={big} testId={`${testId}-local`} />
      <FigureLine kind="global" fig={global} unit={unit} label={globalLabel} big={big} testId={`${testId}-global`} />
      {local?.pilih_roll ? <PilihRoll data={local.pilih_roll} satuan={unit} className={big ? "text-fs-14" : "text-fs-12"} testId={`${testId}-pilih-roll`} />
        : <PilihRoll data={global?.pilih_roll} satuan={unit} awalan="Di grup: " className={big ? "text-fs-14" : "text-fs-12"} testId={`${testId}-pilih-roll`} />}
    </>
  );
  return (
    <>
      {ids.length > 0 ? (
        <button type="button" data-testid={testId}
          className={`grid w-full grid-cols-1 gap-0.5 rounded-lg border border-kn-divider bg-white px-2.5 py-1.5 text-left hover:border-kn-action ${big ? "min-h-[48px]" : ""} ${className}`}
          aria-label={`${title}: lihat rincian stok`} onClick={(e) => { e.stopPropagation(); setOpen(true); }}>
          {body}
        </button>
      ) : (
        <div data-testid={testId} className={`grid grid-cols-1 gap-0.5 rounded-lg border border-kn-divider bg-white px-2.5 py-1.5 ${className}`}>{body}</div>
      )}
      {open && (
        // Klik di dalam pop-up tidak boleh merambat ke baris/kartu induk (mis. baris papan stok yang bisa dibuka-tutup).
        <span onClick={(e) => e.stopPropagation()} role="presentation">
          <StockFiguresDetail productIds={ids} productLabels={productLabels} city={city} big={big}
            onClose={() => setOpen(false)} testId={`${testId}-detail`} />
        </span>
      )}
    </>
  );
}

const SOURCE_TEXT = { po: "PO terbuka", transfer: "Transfer dalam perjalanan", interco: "Antar-PT", makloon: "Makloon berjalan",
  return: "Retur belum diterima" };

function Section({ title, hint, children, testId }) {
  return (
    <section className="mt-3" data-testid={testId}>
      <h3 className="mb-1 flex items-center gap-1 text-fs-13 font-bold text-kn-text">{title}
        {hint && <span title={hint} aria-label={hint} className="inline-flex"><Info size={12} className="text-kn-text-2" /></span>}</h3>
      {children}
    </section>
  );
}

function Qty({ rolls, qty, unit }) {
  return <QtyDual rolls={rolls ?? null} measure={qty ?? 0} unit={unit} />;
}

/** Panel rincian (pop-up baku DetailModal). Dipisah agar bisa dipakai layar yang membuka rincian sendiri. */
export function StockFiguresDetail({ productIds = [], productLabels = {}, city = "", onClose, big = false,
  testId = "stock-figures-detail" }) {
  const [pid, setPid] = useState(productIds[0] || "");
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!pid) return undefined;
    let alive = true;
    setData(null); setErr("");
    axios.get(`${API}/stock/figures/${pid}`, { params: city ? { city } : {} })
      .then((r) => { if (alive) setData(r.data); })
      .catch((e) => { if (alive) setErr(e?.response?.data?.detail || "Rincian stok tidak bisa dimuat. Coba lagi."); });
    return () => { alive = false; };
  }, [pid, city]);
  const unit = data?.unit || "";
  const txt = big ? "text-fs-14" : "text-fs-12";
  const statusRows = useMemo(() => {
    if (!data) return [];
    const g = Object.fromEntries((data.global_status || []).map((r) => [r.key, r]));
    return (data.local_status || []).map((r) => ({ ...r, g: g[r.key] || {} }))
      .filter((r) => r.qty > 0.004 || (r.g.qty || 0) > 0.004 || r.key === "available");
  }, [data]);
  return (
    <DetailModal open onClose={onClose} size="lg" label="Rincian stok" testId={testId} framed
      judul={`Rincian stok${data ? ` ${data.product_name}` : ""}`} ket={data?.sku ? `${data.sku}${unit ? `, satuan ${unit}` : ""}` : null}>
      <div className={txt}>
        {productIds.length > 1 && (
          <div className="mt-2 flex flex-wrap gap-1.5" data-testid={`${testId}-variants`}>
            {productIds.map((id) => (
              <button key={id} type="button" onClick={() => setPid(id)}
                className={`rounded-full border px-2.5 py-1 text-fs-12 ${big ? "min-h-[48px]" : ""} ${id === pid ? "border-kn-action bg-kn-action-soft font-semibold text-kn-action" : "border-kn-divider"}`}>
                {productLabels[id] || id}
              </button>
            ))}
          </div>
        )}
        <ErrorNotice message={err} />
        {!data && !err && <p className="mt-3 text-kn-text-2">Memuat rincian…</p>}
        {data && (
          <>
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2" data-testid={`${testId}-pair`}>
              <div className="rounded-lg bg-kn-action-soft p-3" title={data.definitions?.local}>
                <p className="flex items-center gap-1 font-semibold text-kn-action"><MapPin size={13} /> LOKAL · {data.scope?.label}</p>
                <p className="mt-1 text-fs-16 font-bold"><Qty rolls={data.local.rolls} qty={data.local.qty} unit={unit} /></p>
                <PilihRoll data={data.local.pilih_roll} satuan={unit} testId={`${testId}-pilih-roll`} />
                <p className="text-fs-12 text-kn-text-2">Stok Fisik <Qty rolls={data.on_hand?.local?.rolls} qty={data.on_hand?.local?.qty} unit={unit} /></p>
              </div>
              <div className="rounded-lg bg-kn-neutral-soft p-3" title={data.definitions?.global}>
                <p className="flex items-center gap-1 font-semibold"><Globe2 size={13} /> GLOBAL · semua PT & gudang aktif</p>
                <p className="mt-1 text-fs-16 font-bold"><Qty rolls={data.global.rolls} qty={data.global.qty} unit={unit} /></p>
                <PilihRoll data={data.global.pilih_roll} satuan={unit} testId={`${testId}-pilih-roll-global`} />
                <p className="text-fs-12 text-kn-text-2">Stok Fisik <Qty rolls={data.on_hand?.global?.rolls} qty={data.on_hand?.global?.qty} unit={unit} /></p>
              </div>
            </div>

            {/* G5-B (S11) — jawaban singkat untuk yang berjualan; rincian gudang di bawahnya tetap ada. */}
            {data.sales && (
              <Section title={`Untuk dijual ${(data.sales.pt || []).join(", ")}`.trim()} testId={`${testId}-sales`}>
                <StokSales stok={{ sales: data.sales, unit }} rincian testId={`${testId}-stok`} />
              </Section>
            )}

            <Section title="Per status" hint={data.definitions?.on_hand} testId={`${testId}-status`}>
              <ResponsiveTable testId={`${testId}-status-tabel`} mode="table" rows={statusRows} rowKey="key" columns={[
                { key: "label", header: "Status", render: (r) => <span title={r.hint}>{r.label}</span> },
                { key: "lokal", header: "Lokal", align: "right", render: (r) => <Qty rolls={r.rolls} qty={r.qty} unit={unit} /> },
                { key: "global", header: "Global", align: "right", render: (r) => <Qty rolls={r.g.rolls} qty={r.g.qty} unit={unit} /> },
              ]} />
            </Section>

            <Section title="Per lokasi (site → gedung)" testId={`${testId}-sites`}>
              {(data.by_site || []).length === 0 && <p className="text-kn-text-2">Belum ada stok di gudang aktif.</p>}
              {(data.by_site || []).map((s) => (
                <div key={s.site_id || "none"} className="mt-1 rounded-md border border-kn-divider p-2">
                  <p className="flex justify-between gap-2 font-semibold">
                    <span>{s.site_name}{s.local ? " · lokasi Anda" : ""}</span>
                    <Qty rolls={s.available_rolls} qty={s.available_qty} unit={unit} />
                  </p>
                  {(s.warehouses || []).map((w) => (
                    <div key={w.warehouse_id} className="mt-0.5 flex flex-wrap justify-between gap-x-3 text-fs-12 text-kn-text">
                      <span>{w.name}</span>
                      <span>
                        Tersedia <Qty rolls={w.available_rolls} qty={w.available_qty} unit={unit} />
                        {w.reserved_qty + w.committed_qty > 0.004 && <> · Dipesan {formatQty(w.reserved_qty + w.committed_qty)}</>}
                        {w.hold_qty > 0.004 && <> · Ditahan/QC {formatQty(w.hold_qty)}</>}
                        {w.wip_qty > 0.004 && <> · Proses {formatQty(w.wip_qty)}</>}
                        {w.pilih_roll_qty > 0.004 && <> · Di bawah grade kodenya {formatQty(w.pilih_roll_qty)}</>}
                        {w.makloon_reserved_qty > 0.004 && <> · Cadangan makloon {formatQty(w.makloon_reserved_qty)}</>}
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </Section>

            <Section title="Per PT pemilik" testId={`${testId}-entities`}>
              <ResponsiveTable testId={`${testId}-entities-tabel`} mode="table" rows={data.by_entity || []} rowKey="entity_id" columns={[
                { key: "entity_name", header: "PT", wrap: true, render: (e) => `${e.entity_name}${e.own ? " · PT aktif" : ""}${!e.visible ? " · angka saja" : ""}` },
                { key: "qty", header: "Tersedia", align: "right", render: (e) => <Qty rolls={e.available_rolls} qty={e.available_qty} unit={unit} /> },
              ]} />
            </Section>

            <Section title="Akan datang" hint={data.definitions?.incoming} testId={`${testId}-incoming`}>
              {(data.incoming || []).length === 0 && <p className="text-kn-text-2">Tidak ada barang yang sedang datang.</p>}
              {(data.incoming || []).map((r, i) => (
                <div key={`${r.source}-${r.doc_id}-${i}`} className="flex flex-wrap justify-between gap-x-3 border-t border-kn-divider py-1">
                  <span>
                    <b>{SOURCE_TEXT[r.source] || r.label}</b>{r.tentative ? " (draf)" : ""} {r.number || ""}
                    <span className="text-kn-text-2"> · {r.owner_entity_name}{r.warehouse_name ? ` → ${r.warehouse_name}` : ""}
                      {r.warehouse_id && !r.warehouse_active ? " (gudang non-aktif)" : ""}{r.eta ? ` · ETA ${r.eta}` : ""}</span>
                  </span>
                  <span>{r.rolls ? `${formatQty(r.rolls)} roll · ` : ""}{formatQty(r.qty)} {unit}
                    <span className="ml-1 text-fs-12 text-kn-text-2">{r.in_atp ? "· masuk ATP" : "· info"}</span></span>
                </div>
              ))}
            </Section>

            <Section title={`ATP (horizon ${data.atp?.horizon_days ?? "—"} hari)`} hint={data.definitions?.atp} testId={`${testId}-atp`}>
              {["local", "global"].map((k) => {
                const a = data.atp?.[k] || {};
                return (
                  <p key={k} className="flex flex-wrap justify-between gap-x-3 border-t border-kn-divider py-1">
                    <span className="font-semibold">{k === "local" ? "Lokal" : "Global"}</span>
                    <span>{formatQty(a.available)} + datang {formatQty(a.incoming_in_horizon)} − menunggu {formatQty(a.pending_demand)} = <b>{formatQty(a.atp)} {unit}</b></span>
                  </p>
                );
              })}
            </Section>
            <p className="mt-3 text-fs-12 text-kn-text-2">{data.definitions?.available}</p>
          </>
        )}
      </div>
    </DetailModal>
  );
}
