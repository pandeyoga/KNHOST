/**
 * partyStatement (G5-A, kartu pihak Bagian 2 — keputusan pemilik E5) — SATU tabel rekening koran dua kolom gerak + posisi
 * bersih, dipakai rekening koran gabungan pelanggan (Piutang · Titipan & kredit) dan rekening koran pemasok (Hutang · Uang
 * muka). Data = jawaban `GET /customers/{id}/statement/combined` / `GET /suppliers/{id}/statement`: `{opening, rows[],
 * closing}`; baris `{date, doc_label, doc_number, doc_id, trace_type, description, <a>, <b>, bersih, je_id, je_number}`.
 *
 * Kolom: Tanggal · Dokumen · Keterangan · <A> (±) · <B> (±) · Posisi bersih (menempel kanan). Baris pertama "Saldo awal",
 * terakhir "Saldo akhir". Nomor dokumen membuka pratinjau (jenis di `previewTypes`) atau Jejak Dokumen; "Jurnal …" membuka
 * jurnalnya (L8). Angka tersamar redaktor (`"••••"`) ditulis "Rp ••••" oleh `formatCurrency` — kolom tidak pernah hilang.
 * Lebar ±650 px (Tanggal 84 · Dokumen 130 · Keterangan 132 · dua angka 96/104 · bersih 104): muat di kartu 1.400 px dan
 * kolom kanan halaman 686 px.
 */
import { Route } from "lucide-react";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { openTrace } from "../../documents/trace/traceDeepLink";
import DocLink from "../../documents/preview/DocLink";

const Money = ({ v }) => <span className="whitespace-nowrap tabular-nums">{formatCurrency(v)}</span>;
/** Angka gerak: kosong bila 0 (baris yang hanya menggerakkan satu akun). */
const Gerak = ({ v }) => (v && v !== 0 ? <Money v={v} /> : "");

export default function PartyStatementTable({ data, a, b, labelA, labelB, testId, perms, entityId, previewTypes = [] }) {
  const o = data?.opening || {};
  const c = data?.closing || {};
  return (
    <div className="table-wrap">
      <table className="data-table head-wrap" data-testid={testId}>
        <thead>
          <tr>
            <th>Tanggal</th><th>Dokumen</th><th>Keterangan</th>
            <th className="text-right">{labelA}</th><th className="text-right">{labelB}</th>
            <th className="text-right col-sticky-end">Posisi bersih</th>
          </tr>
        </thead>
        <tbody>
          <tr data-testid={`${testId}-opening`}>
            <td className="whitespace-nowrap">{formatDate(data.from)}</td><td /><td className="font-semibold">Saldo awal</td>
            <td className="text-right"><Money v={o[a]} /></td><td className="text-right"><Money v={o[b]} /></td>
            <td className="text-right font-semibold col-sticky-end"><Money v={o.bersih} /></td>
          </tr>
          {(data.rows || []).map((r) => (
            <tr key={`${r.je_id}:${r.doc_id}`} data-testid={`${testId}-row-${r.je_id}`}>
              <td className="whitespace-nowrap">{formatDate(r.date)}</td>
              <td className="min-w-[120px]">
                <span className="block text-fs-12 text-kn-text-2">{r.doc_label}</span>
                {previewTypes.includes(r.trace_type) ? (
                  <>
                    <DocLink docType={r.trace_type} docId={r.doc_id} number={r.doc_number} entityId={entityId} perms={perms}
                      className="font-semibold" testId={`${testId}-doc-${r.je_id}`} />
                    {r.doc_id && (
                      <button type="button" className="icon-button ml-1 align-middle" title="Jejak Dokumen"
                        aria-label={`Jejak dokumen ${r.doc_number || ""}`} data-testid={`${testId}-trace-${r.je_id}`}
                        onClick={() => openTrace({ docType: r.trace_type, docId: r.doc_id, number: r.doc_number })}>
                        <Route size={13} aria-hidden="true" />
                      </button>
                    )}
                  </>
                ) : (
                  <button type="button" className="link-button font-semibold" data-testid={`${testId}-doc-${r.je_id}`}
                    onClick={() => openTrace({ docType: r.trace_type, docId: r.doc_id, number: r.doc_number })}>
                    {r.doc_number || "—"}
                  </button>
                )}
                {r.je_number && (
                  <button type="button" className="link-button block text-fs-12" data-testid={`${testId}-je-${r.je_id}`}
                    onClick={() => openTrace({ docType: "journal_entry", docId: r.je_id, number: r.je_number })}>
                    Jurnal {r.je_number}
                  </button>
                )}
              </td>
              <td className="min-w-[120px]"><p className="line-clamp-2 break-words">{r.description}</p></td>
              <td className="text-right"><Gerak v={r[a]} /></td>
              <td className="text-right"><Gerak v={r[b]} /></td>
              <td className="text-right col-sticky-end"><Money v={r.bersih} /></td>
            </tr>
          ))}
          <tr data-testid={`${testId}-closing`}>
            <td className="whitespace-nowrap">{formatDate(data.to)}</td><td /><td className="font-semibold">Saldo akhir</td>
            <td className="text-right font-semibold"><Money v={c[a]} /></td>
            <td className="text-right font-semibold"><Money v={c[b]} /></td>
            <td className="text-right font-bold col-sticky-end"><Money v={c.bersih} /></td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
