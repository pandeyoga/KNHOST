/**
 * creditDeskParts (CR-T5) — enam antrean daftar kerja "Kredit & Plafon" (`CreditDeskView.jsx`).
 *
 * G7-L4 — tiap antrean = definisi kolom untuk `ResponsiveTable` (satu baris teks, di HP jadi dua baris): `QueueTable`
 * merender daftarnya dengan tombol netral, `RincianAntrean` isi jendelanya (data kredit pelanggan tampil SEBELUM memutus).
 * Tombol mati selalu disertai alasan tertulis.
 */
import { Copy, FileWarning, HandCoins, RefreshCw } from "lucide-react";
import Button from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate, isMasked } from "../../utils/formatters";
import CustomerExposureBox from "../crm/CustomerExposureBox";
import { PromiseStatusPill } from "../crm/promiseUi";
import { Angka } from "./tabelUang";

export const QUEUES = [
  { key: "menunggu_keputusan", label: "Menunggu keputusan" },
  { key: "ditahan", label: "Ditahan" },
  { key: "jatuh_tempo", label: "Jatuh tempo" },
  { key: "janji_bayar", label: "Janji bayar" },
  { key: "kaji_ulang", label: "Kaji ulang" },
  { key: "denda", label: "Denda" },
];

const KIND = {
  izin_kredit: { label: "Izin kredit", tone: "info" }, ubah_profil: { label: "Ubah profil", tone: "special" },
  pesanan_ditahan: { label: "Ditahan", tone: "warning" }, pesanan_ditolak: { label: "Ditolak", tone: "danger" },
  plafon: { label: "Plafon", tone: "info" }, bebas_denda: { label: "Bebas denda", tone: "neutral" },
};
const STATE = { lewat: { label: "Lewat", tone: "danger" }, mendekati: { label: "Mendekati", tone: "warning" } };
const PETUNJUK_PT = "Pilih satu PT di kepala aplikasi dulu.";

const Jenis = ({ meta, testId }) => (meta ? <StatusBadge status="waiting" icon="tag" label={meta.label} tone={meta.tone} testId={testId} /> : null);
/** Telat (positif) atau "N hari lagi" (negatif) — ikon + teks + warna. */
const Telat = ({ days }) => (days > 0 ? <StatusBadge status="overdue" label={`Telat ${days} hari`} />
  : <StatusBadge status="waiting" label={days === 0 ? "Jatuh tempo hari ini" : `${-days} hari lagi`} />);
const nominal = (v) => (isMasked(v) || v > 0 ? <Angka v={v} tebal /> : "–");

const kolomPelanggan = (ctx) => ({ key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 240, render: (r) => (
  <button type="button" className="link-button !inline !px-0 !text-[length:inherit] text-left font-semibold" title="Buka kartu pelanggan" data-testid={`credit-desk-open-${r.id}`}
    onClick={(e) => { e.stopPropagation(); ctx.openCustomer(r); }}>
    {r.customer_name || "—"}{ctx.combined ? ` · ${ctx.ptName(r.entity_id)}` : ""}</button>) });

/** G2-fix (izin Minor 4) — judul kolom penolakan dari jendela riwayat PT (`riwayat_hari`, pengaturan
 *  `ar.meja_kredit_riwayat_hari`), bukan "90 hari" tertulis mati. PT berbeda jendela → judul umum. */
export function judulPenolakan(rows = []) {
  const hari = [...new Set(rows.map((r) => r.riwayat_hari).filter((h) => Number(h) > 0))];
  return hari.length === 1 ? `Penolakan ${hari[0]} hari` : "Penolakan (jendela riwayat PT)";
}

/** Kolom tabel per antrean. */
const KOLOM = {
  menunggu_keputusan: (ctx) => [kolomPelanggan(ctx),
    { key: "kind", header: "Jenis", mobile: "badge", render: (r) => <Jenis meta={KIND[r.kind]} testId={`credit-desk-kind-${r.id}`} /> },
    { key: "summary", header: "Isi pengajuan", mobile: "subtitle", lebar: 300 },
    { key: "requested_by", header: "Pengaju", priority: 1, lebar: 140 },
    { key: "age_days", header: "Umur", priority: 2, render: (r) => (r.age_days ? `${r.age_days} hari` : "Hari ini") },
    { key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (r) => nominal(r.amount) }],
  ditahan: (ctx) => [kolomPelanggan(ctx),
    { key: "kind", header: "Jenis", mobile: "badge", render: (r) => <Jenis meta={KIND[r.kind]} /> },
    { key: "order_number", header: "Pesanan", mobile: "subtitle" },
    { key: "message", header: "Alasan", lebar: 300, priority: 1,
      render: (r) => <span title={r.message} data-testid={`credit-desk-reason-${r.id}`}>{r.message}</span> },
    { key: "since", header: "Sejak", priority: 2, render: (r) => (r.since ? formatDate(r.since) : "") },
    { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (r) => nominal(r.amount) }],
  jatuh_tempo: (ctx) => [kolomPelanggan(ctx),
    { key: "line_count", header: "Tagihan", mobile: "subtitle", render: (r) => <span data-testid={`credit-desk-lines-${r.id}`}>{r.line_count} tagihan</span> },
    { key: "next_due_date", header: "Jatuh tempo terdekat", priority: 1, render: (r) => (r.next_due_date ? formatDate(r.next_due_date) : "") },
    { key: "max_days_late", header: "Telat terlama", mobile: "badge", render: (r) => <Telat days={r.max_days_late} /> },
    { key: "total_outstanding", header: "Total sisa (Rp)", align: "right", mobile: "amount", render: (r) => nominal(r.total_outstanding) }],
  janji_bayar: (ctx) => [kolomPelanggan(ctx),
    { key: "promise_date", header: "Tanggal janji", mobile: "subtitle", render: (r) => formatDate(r.promise_date) },
    { key: "promise_amount", header: "Nominal janji (Rp)", align: "right", mobile: "amount", render: (r) => nominal(r.promise_amount) },
    { key: "paid_amount", header: "Sudah dibayar (Rp)", align: "right", priority: 1, render: (r) => <Angka v={r.paid_amount} /> },
    { key: "status", header: "Status", mobile: "badge",
      render: (r) => <PromiseStatusPill status={r.status} testId={`credit-desk-promise-status-${r.id}`} /> },
    { key: "created_by", header: "Pencatat", priority: 2 },
    { key: "created_at", header: "Dicatat", priority: 3, render: (r) => formatDate(r.created_at) }],
  kaji_ulang: (ctx, rows) => [kolomPelanggan(ctx),
    { key: "kind", header: "Jenis", mobile: "subtitle", render: (r) => <Jenis meta={KIND[r.kind]} /> },
    { key: "credit_limit", header: "Plafon (Rp)", align: "right", mobile: "amount",
      render: (r) => (r.kind === "plafon" ? nominal(r.credit_limit) : "–") },
    { key: "valid_until", header: "Berakhir", priority: 1, render: (r) => formatDate(r.valid_until) },
    { key: "state", header: "Keadaan", mobile: "badge", render: (r) => (STATE[r.state]
      ? <StatusBadge status="waiting" label={STATE[r.state].label} tone={STATE[r.state].tone} testId={`credit-desk-state-${r.id}`} /> : null) },
    { key: "rejections_90d", header: judulPenolakan(rows), align: "right", priority: 2 }],
  denda: (ctx) => [
    { key: "number", header: "Nota", mobile: "subtitle", render: (r) => <b className="font-semibold">{r.number}</b> },
    kolomPelanggan(ctx),
    { key: "doc_number", header: "Pesanan", priority: 1 },
    { key: "line_label", header: "Catatan", lebar: 260, priority: 3, render: (r) => (r.plan_void ? (
      <span className="text-kn-warning-text" data-testid={`credit-desk-planvoid-${r.id}`} title={TEKS_JADWAL_DIGANTI}>
        <FileWarning size={14} aria-hidden="true" className="mr-1 inline" />Jadwalnya sudah diganti, periksa dulu</span>) : r.line_label) },
    { key: "days_late", header: "Telat (hari)", align: "right", priority: 2, render: (r) => r.days_late || "–" },
    { key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (r) => nominal(r.amount) }],
};
const TEKS_JADWAL_DIGANTI = "Jadwal tagihannya sudah diganti rencana baru. Periksa agar hari telat tidak tertagih dua kali.";

/** Tombol per baris: netral, paling banyak dua. Memutus izin/pengajuan hanya dari jendela "Tinjau". */
function aksiBaris(queue, ctx) {
  const sibuk = (r) => ctx.busy === r.id;
  const pt = ctx.combined ? PETUNJUK_PT : undefined;
  if (queue === "menunggu_keputusan") {
    if (!ctx.canApproveOverride && !ctx.canApproveProfile) return undefined;
    return (r) => <Button kecil testId={`credit-desk-review-${r.id}`} onClick={() => ctx.onReview(r)}>Tinjau</Button>;
  }
  if (queue === "ditahan") {
    return (r) => (r.kind === "pesanan_ditahan" ? (
      <Button kecil icon={RefreshCw} testId={`credit-desk-recheck-${r.id}`} sibuk={sibuk(r)} disabled={ctx.combined || !r.recheck_available}
        title={pt || (r.recheck_available ? undefined : "Pesanan dilepas lewat keputusan izin kredit.")}
        onClick={() => ctx.onRecheck(r)}>Periksa ulang</Button>) : null);
  }
  if (queue === "jatuh_tempo") {
    return (r) => (<>
      <Button kecil icon={Copy} testId={`credit-desk-copy-${r.id}`} sibuk={sibuk(r)} title="Salin naskah pengingat untuk dikirim ke pelanggan"
        onClick={() => ctx.onCopyReminder(r)}>Pengingat</Button>
      {ctx.canPromise && <Button kecil icon={HandCoins} testId={`credit-desk-promise-${r.id}`} disabled={ctx.combined} title={pt}
        onClick={() => ctx.onPromise(r)}>Janji bayar</Button>}
    </>);
  }
  if (queue === "denda" && (ctx.canIssue || ctx.canWaive)) {
    return (r) => (<>
      {ctx.canIssue && <Button kecil testId={`credit-desk-issue-${r.id}`} disabled={ctx.combined || sibuk(r)} title={pt} onClick={() => ctx.onIssue(r)}>Terbitkan</Button>}
      {ctx.canWaive && <Button kecil testId={`credit-desk-waive-${r.id}`} disabled={ctx.combined || sibuk(r)} title={pt} onClick={() => ctx.onWaive(r)}>Bebaskan</Button>}
    </>);
  }
  return undefined;
}

export function QueueTable({ queue, rows, ctx, ...rest }) {
  if (!KOLOM[queue]) return null;
  return (
    <ResponsiveTable testId={`credit-desk-table-${queue}`} rows={rows} rowTestId={(r) => `credit-desk-row-${r.id}`} cardFields={2}
      columns={KOLOM[queue](ctx, rows)} actions={aksiBaris(queue, ctx)} onRowClick={ctx.onReview} {...rest} />
  );
}

const Butir = ({ label, children }) => (
  <div><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14 text-kn-text">{children}</div></div>
);

/** Isi jendela rincian satu baris antrean: isi pengajuan/tagihan di atas, keadaan kredit pelanggannya di bawah. */
export function RincianAntrean({ queue, row, ctx }) {
  const r = row;
  return (
    <div className="grid gap-4" data-testid={`credit-desk-detail-${r.id}`}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {KIND[r.kind] && <Butir label="Jenis"><Jenis meta={KIND[r.kind]} /></Butir>}
        <Butir label="PT">{ctx.ptName(r.entity_id)}</Butir>
        {r.order_number && <Butir label="Pesanan">{r.order_number}</Butir>}
        {(isMasked(r.amount) || r.amount > 0) && <Butir label="Nominal"><b className="tabular-nums">{formatCurrency(r.amount)}</b></Butir>}
        {r.requested_by && <Butir label="Pengaju">{r.requested_by} · {r.age_days ? `${r.age_days} hari` : "hari ini"}</Butir>}
        {r.total_outstanding !== undefined && <Butir label="Total sisa"><b className="tabular-nums">{formatCurrency(r.total_outstanding)}</b></Butir>}
        {r.valid_until && <Butir label="Berakhir">{formatDate(r.valid_until)}</Butir>}
        {r.promise_date && <Butir label="Janji bayar">{formatDate(r.promise_date)} · {formatCurrency(r.promise_amount)}</Butir>}
        {r.doc_number && <Butir label="Pesanan">{r.doc_number}</Butir>}
      </div>
      {(r.summary || r.message) && <Butir label={queue === "menunggu_keputusan" ? "Isi pengajuan" : "Alasan"}>{r.summary || r.message}</Butir>}
      {queue === "ditahan" && r.kind !== "pesanan_ditahan" && (
        <p className="text-fs-13 text-kn-text-2">Ajukan izin kredit dari kartu pelanggan bila pesanan ini tetap akan dikirim.</p>)}
      {r.plan_void && <p className="notice-bar warning text-fs-13">{TEKS_JADWAL_DIGANTI}</p>}
      {queue === "jatuh_tempo" && (r.lines || []).length > 0 && (
        <ResponsiveTable testId={`credit-desk-lines-table-${r.id}`} rows={r.lines} rowKey={(ln) => `${ln.order_id}:${ln.line_id}`} columns={[
          { key: "order_number", header: "Pesanan", mobile: "title" },
          { key: "label", header: "Tagihan", mobile: "subtitle", render: (ln) => ln.label || "Tagihan" },
          { key: "due_date", header: "Jatuh tempo", render: (ln) => formatDate(ln.due_date) },
          { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (ln) => <Angka v={ln.outstanding} tebal /> },
          { key: "days_late", header: "Umur", mobile: "badge", render: (ln) => <Telat days={ln.days_late} /> },
        ]} />
      )}
      {r.customer_id && <CustomerExposureBox customerId={r.customer_id} selectedEntity={r.entity_id} />}
      {r.blocked_reason && <p className="notice-bar warning text-fs-13" data-testid={`credit-desk-blocked-${r.id}`}>{r.blocked_reason}</p>}
    </div>
  );
}

const C = (key, header, type, get) => ({ key, header, ...(type ? { type } : {}), ...(get ? { get } : {}) });
const KIND_TEXT = (r) => KIND[r.kind]?.label || "";
/** Kolom CSV per antrean (= kolom tabel; antrean hasil hitung, bukan satu koleksi — Excel Pusat Export tidak tersedia). */
export const CSV_COLUMNS = {
  menunggu_keputusan: [C("kind", "Jenis", "", KIND_TEXT), C("customer_name", "Pelanggan"), C("amount", "Nominal", "num"),
    C("requested_by", "Pengaju"), C("age_days", "Umur (hari)", "int"), C("summary", "Ringkasan")],
  ditahan: [C("kind", "Jenis", "", KIND_TEXT), C("customer_name", "Pelanggan"), C("order_number", "Pesanan"),
    C("amount", "Nilai", "num"), C("message", "Alasan"), C("since", "Sejak", "date")],
  jatuh_tempo: [C("customer_name", "Pelanggan"), C("line_count", "Jumlah tagihan", "int"),
    C("total_outstanding", "Total sisa", "num"), C("max_days_late", "Telat terlama (hari)", "int"),
    C("next_due_date", "Jatuh tempo terdekat", "date")],
  janji_bayar: [C("customer_name", "Pelanggan"), C("promise_date", "Tanggal janji", "date"),
    C("promise_amount", "Nominal janji", "num"), C("paid_amount", "Sudah dibayar", "num"),
    C("status", "Status", "", (r) => ({ menunggu: "Menunggu", ditepati: "Ditepati", ingkar: "Ingkar" }[r.status] || "")),
    C("created_by", "Pencatat")],
  kaji_ulang: [C("customer_name", "Pelanggan"), C("kind", "Jenis", "", KIND_TEXT), C("valid_until", "Berakhir", "date"),
    C("state", "Keadaan", "", (r) => STATE[r.state]?.label || ""), C("rejections_90d", "Penolakan (jendela riwayat PT)", "int")],
  denda: [C("number", "Nota"), C("customer_name", "Pelanggan"), C("doc_number", "Pesanan"), C("amount", "Nominal", "num"),
    C("days_late", "Telat (hari)", "int")],
};

/** Salin teks ke papan klip (cadangan `execCommand` untuk peramban lama). */
export async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); return true; }
  } catch { /* cara lama di bawah */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}
