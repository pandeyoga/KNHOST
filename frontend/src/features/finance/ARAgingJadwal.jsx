/**
 * ARAgingJadwal — baris tagihan di rincian piutang satu pelanggan (`ARAgingDetail`): baris per surat jalan sebuah pesanan
 * (`BarisSuratJalan`, PK-41) dan Jadwal Tagihan seluruh pesanan pelanggan (`BillingSchedule`, CR-T2). Hanya tampilan.
 */
import { useState } from "react";
import { Receipt, Route } from "lucide-react";
import { IconButton } from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate } from "../../utils/formatters";
import DocLink from "../documents/preview/DocLink";
import { openTrace } from "../documents/trace/traceDeepLink";
import { Angka } from "./tabelUang";

const SUMBER_LABEL = { surat_jalan: "", pesanan: "Pesanan (jurnal lama)", belum_dikirim: "Belum dikirim", uang_muka: "Uang muka" };
/** Judul baris: nomor surat jalan; tagihan tambahan nota debit (PK-32) "Nota debit {nomor}"; CR-T2 — "Uang muka" dan
 *  baris rencana cicilan (labelnya sendiri, mis. "Cicilan 1"). */
const lineTitle = (ln) => {
  if (ln.sumber === "nota_debit") return `Nota debit ${ln.ref_number}`;
  if (ln.sumber === "rencana") return ln.label || "Cicilan";
  if (ln.sumber === "uang_muka") return ln.label || "Uang muka";
  return SUMBER_LABEL[ln.sumber] || ln.ref_number;
};
/** CR-T2 — label kolom "Tagihan" bagian Jadwal Tagihan. */
const tagihanLabel = (ln) => (ln.sumber === "surat_jalan" ? `Surat jalan ${ln.ref_number}` : lineTitle(ln));

function hariLewat(ln) {
  if (ln.sumber === "belum_dikirim") return "–";
  if (ln.hari_lewat > 0) return `${ln.hari_lewat} hari`;
  if (ln.hari_lewat === 0) return "0 hari";
  return `${-ln.hari_lewat} hari lagi`;
}

/** Baris per surat jalan satu pesanan dan baris "Belum dikirim". */
export function BarisSuratJalan({ it }) {
  const lines = it.lines || [];
  const belum = lines.find((ln) => ln.sumber === "belum_dikirim" && ln.uang_muka > 0);
  return (
    <>
      <ResponsiveTable testId={`ar-detail-lines-table-${it.order_id}`} rows={lines} rowKey={(ln) => `${ln.sumber}:${ln.ref_id}:${ln.jurnal_id || ""}`}
        rowTestId={(ln) => `ar-line-${it.order_id}-${ln.sumber}`} what="tagihan" columns={[
          { key: "tagihan", header: "Tagihan", mobile: "title", render: (ln) => <span className="font-medium">{lineTitle(ln)}</span> },
          { key: "tanggal", header: "Tanggal", mobile: "subtitle", render: (ln) => (ln.tanggal ? formatDate(ln.tanggal) : "–") },
          { key: "jatuh_tempo", header: "Jatuh tempo", render: (ln) => (ln.jatuh_tempo ? formatDate(ln.jatuh_tempo) : "–") },
          { key: "nilai", header: "Nilai (Rp)", align: "right", render: (ln) => <Angka v={ln.nilai} /> },
          { key: "terbayar", header: "Terbayar (Rp)", align: "right", render: (ln) => <Angka v={ln.terbayar} /> },
          { key: "sisa", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (ln) => <Angka v={ln.sisa} tebal /> },
          { key: "lewat", header: "Hari lewat", align: "right", render: (ln) => (
            <span className={ln.hari_lewat > 0 ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}>{hariLewat(ln)}</span>) },
        ]} />
      {belum && (
        <p className="mt-1 text-fs-13 text-kn-text-2">
          Uang muka <b className="whitespace-nowrap tabular-nums">{formatCurrency(belum.uang_muka)}</b> sudah dikurangkan dari nilai yang belum dikirim.
        </p>
      )}
    </>
  );
}

/** CR-T2 — status telat satu baris jadwal: ikon + teks + warna (bukan warna saja). */
function LateCell({ ln }) {
  if (ln.hari_lewat > 0) {
    return <StatusBadge tone="danger" icon="alert" label={String(ln.hari_lewat)} />;
  }
  return <span className="text-kn-text-2 whitespace-nowrap">{ln.hari_lewat === 0 ? "0" : `${-ln.hari_lewat} lagi`}</span>;
}

/** Banyak baris jadwal sebelum kotak cari & saringan "hanya lewat jatuh tempo" ditampilkan. */
const SCHEDULE_FILTER_FROM = 8;

/** CR-T2 — Jadwal Tagihan pelanggan: baris jadwal tersimpan (tanpa bagian belum dikirim), jatuh tempo tertua dulu. */
export function BillingSchedule({ items, perms }) {
  const [cari, setCari] = useState("");
  const [hanyaTelat, setHanyaTelat] = useState(false);
  const semua = items
    .flatMap((it) => (it.lines || []).filter((ln) => ln.sumber !== "belum_dikirim")
      .map((ln) => ({ ...ln, order_id: it.order_id, order_number: it.order_number, entity_id: it.entity_id })))
    .sort((a, b) => String(a.jatuh_tempo || "9999").localeCompare(String(b.jatuh_tempo || "9999")));
  const kata = cari.trim().toLowerCase();
  const rows = semua.filter((ln) => (!hanyaTelat || ln.hari_lewat > 0)
    && (!kata || `${ln.order_number} ${tagihanLabel(ln)}`.toLowerCase().includes(kata)));
  return (
    <div data-testid="ar-billing-schedule">
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <Receipt size={14} className="text-kn-text-2" aria-hidden="true" />
        <h3 className="text-fs-12 font-bold text-kn-text">Jadwal Tagihan</h3>
        {semua.length > 0 && <span className="text-fs-12 text-kn-text-2">{semua.length} tagihan terbuka</span>}
      </div>
      {semua.length > SCHEDULE_FILTER_FROM && (
        <div className="mb-1.5 flex flex-wrap items-center gap-2" data-testid="ar-billing-schedule-filters">
          <input className="field" type="search" placeholder="Cari pesanan / tagihan…" value={cari}
            aria-label="Cari jadwal tagihan" data-testid="ar-billing-schedule-search" onChange={(e) => setCari(e.target.value)} />
          <button type="button" className="filter-chip" aria-pressed={hanyaTelat} data-testid="ar-billing-schedule-overdue"
            onClick={() => setHanyaTelat((v) => !v)}>
            Hanya lewat jatuh tempo
          </button>
        </div>
      )}
      {semua.length === 0 ? (
        <div className="py-4 text-center text-fs-12 text-kn-text-2" data-testid="ar-billing-schedule-empty">Tidak ada tagihan terbuka.</div>
      ) : rows.length === 0 ? (
        <div className="py-4 text-center text-fs-12 text-kn-text-2" data-testid="ar-billing-schedule-nomatch">Tidak ada tagihan yang cocok dengan saringan.</div>
      ) : (
        <ResponsiveTable testId="ar-billing-schedule-table" rows={rows} rowKey={(ln) => `${ln.order_id}:${ln.line_id || ln.ref_id}:${ln.jurnal_id || ""}`}
          rowTestId={(ln) => `ar-schedule-${ln.order_id}-${ln.sumber}`} what="tagihan" columns={[
            { key: "pesanan", header: "Pesanan", mobile: "subtitle", render: (ln) => (
              <DocLink docType="sales_order" docId={ln.order_id} number={ln.order_number} entityId={ln.entity_id}
                perms={perms} className="font-semibold" testId={`ar-schedule-doc-${ln.order_id}-${ln.sumber}`} />) },
            { key: "tagihan", header: "Tagihan", mobile: "title", lebar: 230, render: (ln) => <span className="font-medium">{tagihanLabel(ln)}</span> },
            { key: "jurnal", header: "Jurnal", render: (ln) => (ln.jurnal_id
              ? <button type="button" className="kn-tautan" data-testid={`ar-schedule-journal-${ln.jurnal_id}`}
                onClick={() => openTrace({ docType: "journal_entry", docId: ln.jurnal_id, number: ln.jurnal_number })}>{ln.jurnal_number}</button> : "–") },
            { key: "jatuh_tempo", header: "Jatuh tempo", priority: 1, render: (ln) => (ln.jatuh_tempo ? formatDate(ln.jatuh_tempo) : "–") },
            { key: "nilai", header: "Nilai (Rp)", align: "right", render: (ln) => <Angka v={ln.nilai} /> },
            { key: "terbayar", header: "Dibayar (Rp)", align: "right", render: (ln) => <Angka v={ln.terbayar} /> },
            { key: "sisa", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (ln) => <Angka v={ln.sisa} tebal /> },
            { key: "telat", header: "Telat (hari)", align: "right", priority: 2, render: (ln) => <LateCell ln={ln} /> },
          ]}
          actions={(ln) => <IconButton icon={Route} kecil label={`Jejak dokumen ${ln.order_number}`} testId={`ar-schedule-trace-${ln.order_id}-${ln.sumber}`}
            onClick={() => openTrace({ docType: "sales_order", docId: ln.order_id, number: ln.order_number })} />} />
      )}
      <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="ar-billing-schedule-note">
        Umur dihitung per tagihan: surat jalan, uang muka, atau baris rencana.
      </p>
    </div>
  );
}
