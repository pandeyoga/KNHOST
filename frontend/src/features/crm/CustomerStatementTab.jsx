/**
 * CustomerStatementTab (CR-T5, RP-05) — tab **Rekening Koran** kartu pelanggan: saldo dari baris jurnal akun piutang
 * pelanggan di SATU PT, per tanggal berapa pun sama dengan buku besar (`GET /api/customers/{id}/statement`).
 *
 *  · G4-A (E3) — dropdown "Rentang" (Bulan ini · 3 bulan · 12 bulan · Tahun ini · Sejak awal; bawaan **12 bulan**,
 *    `statementRange.js`): pilih → langsung dimuat. Isian "Dari" / "Sampai" (`KNDatePicker`) diubah manual → rentang
 *    "Tanggal pilihan" dan dimuat lewat tombol "Tampilkan",
 *    "Cetak PDF" (`document.print`, `statement.pdf`, berkop PT), "Salin pengingat" (`order.view`).
 *  · Kolom: Tanggal · Dokumen · Keterangan · Tagihan · Pembayaran / Kredit · Saldo; baris pertama "Saldo awal", terakhir
 *    "Saldo akhir". Nomor dokumen membuka dokumennya, "Jurnal …" membuka jurnalnya (Jejak Dokumen, L8). Bagian kedua
 *    "Denda" (akun piutang denda, tidak menambah saldo utama).
 *  · Lebar tabel ±650 px (Tanggal 84 · Dokumen 130 · Keterangan 132 · Tagihan 96 · Pembayaran 104 · Saldo 104) — muat di
 *    kolom kanan kartu 1280 px; di 1024 px kartu ditumpuk (lebar penuh ±728). Kolom Saldo menempel kanan.
 *  · Mode "Semua PT": rekening koran memakai PT pemilik data pelanggan (server menolak gabungan).
 *  · G5-A T7 (keputusan pemilik E5) — dropdown "Tampilan": **Gabungan** (piutang + titipan & saldo pelanggan + posisi bersih,
 *    `GET …/statement/combined`, tabel `PartyStatementTable`) | **Piutang saja** (tabel lama). Prop `bawaan` (kartu
 *    pelanggan = "gabungan"; rincian piutang = "piutang"). Cetak PDF mengikuti tampilan (`…/statement/combined.pdf`).
 */
import { useCallback, useEffect, useState } from "react";
import { Route } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { can } from "../../config/roles";
import { openTrace } from "../documents/trace/traceDeepLink";
import { renderErrorText } from "../documents/docTypesAccess";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — nomor pesanan / kwitansi membuka rincian
import { copyText } from "../finance/creditDeskParts";
import { OPSI_TANGGAL_PILIHAN, RENTANG_BAWAAN, RENTANG_OPSI, RENTANG_PILIHAN, rentangRekening } from "./statementRange";
import PartyStatementTable, { KartuRekening } from "../finance/cards/partyStatement";   // G5-A T7 — rekening koran gabungan
import useIsMobile from "../../hooks/useIsMobile";

/** G5-A T7 — pilihan tampilan rekening koran pelanggan. */
export const TAMPILAN_RK = [{ value: "gabungan", label: "Gabungan" }, { value: "piutang", label: "Piutang saja" }];

/** S5 (pelatihan 18 Nov) — nama berkas PDF hanya huruf/angka/tanda hubung. Dulu nama pelanggan dipakai apa adanya
 *  ("rekening-koran-latihan-91-·-toko-…pdf"): peramban menolak nama ber-"·" dan menyimpan berkas sebagai "download" tanpa
 *  ".pdf" (terjadi saat kartu/rincian piutang tidak membawa kode pelanggan). */
export const namaBerkas = (s) => String(s || "").normalize("NFKD").replace(/[^\w-]+/g, "-").replace(/-+/g, "-")
  .replace(/^-|-$/g, "").toLowerCase() || "pelanggan";
const Money = ({ v }) => <span className="whitespace-nowrap tabular-nums">{formatCurrency(v)}</span>;

/** Jenis baris yang punya pratinjau (selain itu tetap tombol Jejak). */
const PREVIEW_TYPES = ["sales_order", "ar_receipt"];

/** Tabel debit/kredit/saldo (rekening koran piutang, denda; G5 perbaikan akhir C-1: juga bagian Jaminan rekening koran
 * pemasok, label kolom lewat `labelDebit`/`labelCredit`). */
export function StatementTable({ part, from, to, testId, perms, entityId, labelDebit = "Tagihan",
  labelCredit = "Pembayaran / Kredit" }) {
  const hp = useIsMobile(640);
  if (hp) {
    return (
      <KartuRekening testId={testId} rows={part.rows} dari={from} sampai={to} awal={part.opening_balance} akhir={part.closing_balance}
        gerak={(r) => [[labelDebit, r.debit], [labelCredit, r.credit]]} saldo={(r) => r.balance} labelSaldo="Saldo" perms={perms} entityId={entityId}
        previewTypes={PREVIEW_TYPES} />
    );
  }
  // Saldo awal dan akhir = baris pertama dan terakhir tabel yang sama, supaya kolom Saldo terbaca lurus dari atas ke bawah.
  const jejak = (r) => openTrace({ docType: r.trace_type, docId: r.doc_id, number: r.doc_number });
  return (
    <ResponsiveTable testId={testId} mode="table" what="gerak rekening"
      rows={[{ ujung: "opening", nama: "Saldo awal", date: from, balance: part.opening_balance }, ...part.rows,
        { ujung: "closing", nama: "Saldo akhir", date: to, balance: part.closing_balance }]}
      rowKey={(r) => r.ujung || `${r.je_id}:${r.doc_id}`} rowTestId={(r) => `${testId}-${r.ujung || `row-${r.je_id}`}`} columns={[
        { key: "date", header: "Tanggal", render: (r) => formatDate(r.date) },
        { key: "dokumen", header: "Dokumen", lebar: 200, render: (r) => (r.ujung ? " " : (
          <>
            <span className="block text-fs-12 text-kn-text-2">{r.doc_label}</span>
            {PREVIEW_TYPES.includes(r.trace_type) ? (
              <>
                <DocLink docType={r.trace_type} docId={r.doc_id} number={r.doc_number} entityId={entityId} perms={perms}
                  className="font-semibold" testId={`${testId}-doc-${r.je_id}`} />
                {r.doc_id && <IconButton kecil className="ml-1 align-middle" icon={Route} label={`Jejak dokumen ${r.doc_number || ""}`} testId={`${testId}-trace-${r.je_id}`} onClick={() => jejak(r)} />}
              </>
            ) : <button type="button" className="kn-tautan font-semibold" data-testid={`${testId}-doc-${r.je_id}`} onClick={() => jejak(r)}>{r.doc_number || "—"}</button>}
            {r.je_number && (
              <button type="button" className="kn-tautan block text-fs-12" data-testid={`${testId}-je-${r.je_id}`}
                onClick={() => openTrace({ docType: "journal_entry", docId: r.je_id, number: r.je_number })}>Jurnal {r.je_number}</button>
            )}
          </>)) },
        { key: "description", header: "Keterangan", wrap: true, render: (r) => (r.ujung ? <b>{r.nama}</b> : r.description) },
        { key: "debit", header: labelDebit, align: "right", render: (r) => (r.debit ? <Money v={r.debit} /> : " ") },
        { key: "credit", header: labelCredit, align: "right", render: (r) => (r.credit ? <Money v={r.credit} /> : " ") },
        { key: "balance", header: "Saldo", align: "right", render: (r) => (r.ujung ? <b><Money v={r.balance} /></b> : <Money v={r.balance} />) },
      ]} />
  );
}

export default function CustomerStatementTab({ customer, currentUser, selectedEntity, bawaan = "piutang" }) {
  const perms = currentUser?.permissions;
  const entityId = selectedEntity && selectedEntity !== "all" ? selectedEntity : (customer?.entity_id || "");
  const [awal] = useState(() => rentangRekening(RENTANG_BAWAAN, todayWib()));
  const [rentang, setRentang] = useState(RENTANG_BAWAAN);
  const [from, setFrom] = useState(awal.from);
  const [to, setTo] = useState(awal.to);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [tampilan, setTampilan] = useState(bawaan === "gabungan" ? "gabungan" : "piutang");
  const gabungan = tampilan === "gabungan";
  const params = { entity_id: entityId || undefined, from, to };
  const jalur = gabungan ? "statement/combined" : "statement";

  const load = useCallback(async (rng, jalurIni) => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/customers/${customer.id}/${jalurIni || jalur}`, {
        params: rng ? { ...params, from: rng.from, to: rng.to } : params });
      setData(r.data); setError("");
    } catch (e) {
      setError(apiErrorText(e, "Rekening koran belum bisa dimuat."));
    } finally { setLoading(false); }
  }, [customer?.id, entityId, from, to, jalur]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Memuat sendiri saat dibuka / pelanggan atau PT berganti; tanggal baru dimuat lewat "Tampilkan".
  useEffect(() => { load(); }, [customer?.id, entityId]);   // eslint-disable-line react-hooks/exhaustive-deps

  function pilihTampilan(v) {
    if (!v || v === tampilan) return;
    setTampilan(v); setData(null);
    load(null, v === "gabungan" ? "statement/combined" : "statement");
  }

  function pilihRentang(k) {
    if (!k || k === RENTANG_PILIHAN) return;
    const rng = rentangRekening(k, todayWib());
    setRentang(k); setFrom(rng.from); setTo(rng.to);
    load(rng);
  }
  const ubahTanggal = (set) => (v) => { set(v); setRentang(RENTANG_PILIHAN); };
  const opsiRentang = rentang === RENTANG_PILIHAN ? [...RENTANG_OPSI, OPSI_TANGGAL_PILIHAN] : RENTANG_OPSI;

  async function cetak() {
    setBusy("pdf"); setNotice("");
    try {
      const r = await axios.get(`${API}/customers/${customer.id}/${jalur}.pdf`, { params, responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `rekening-koran-${gabungan ? "gabungan-" : ""}${namaBerkas(customer.code || customer.name)}-${from}-${to}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice("PDF rekening koran sudah diunduh.");
    } catch (e) {
      setError(await renderErrorText(e, "PDF rekening koran belum bisa dibuat."));
    } finally { setBusy(""); }
  }

  async function salin() {
    setBusy("copy"); setNotice("");
    try {
      const r = await axios.get(`${API}/customers/${customer.id}/reminder-text`, { params: { entity_id: entityId || undefined } });
      if (!r.data?.text) { setNotice(r.data?.note || "Tidak ada tagihan untuk diingatkan."); return; }
      setNotice((await copyText(r.data.text)) ? "Naskah pengingat sudah disalin. Tempel di pesan ke pelanggan."
        : "Naskah belum bisa disalin otomatis. Salin dari kotak di bawah.");
      setData((d) => ({ ...(d || {}), reminder: r.data.text }));
    } catch (e) {
      setError(apiErrorText(e, "Naskah pengingat belum bisa disusun."));
    } finally { setBusy(""); }
  }

  const pen = data?.penalties;
  return (
    <div data-testid="customer-statement-tab">
      <div className="mb-2 flex flex-wrap items-end gap-2" data-testid="customer-statement-bar">
        <div>
          <label className="field-label">Tampilan</label>
          <KNSelect value={tampilan} onValueChange={pilihTampilan} options={TAMPILAN_RK} className="field w-36"
            data-testid="customer-statement-view" />
        </div>
        <div>
          <label className="field-label">Rentang</label>
          <KNSelect value={rentang} onValueChange={pilihRentang} options={opsiRentang} className="field w-36"
            data-testid="customer-statement-range" />
        </div>
        <div>
          <label className="field-label">Dari</label>
          <KNDatePicker value={from} onChange={ubahTanggal(setFrom)} max={to} clearable={false} data-testid="customer-statement-from" />
        </div>
        <div>
          <label className="field-label">Sampai</label>
          <KNDatePicker value={to} onChange={ubahTanggal(setTo)} min={from} clearable={false} data-testid="customer-statement-to" />
        </div>
        <Button jenis="utama" onClick={() => load()} disabled={loading} testId="customer-statement-show">Tampilkan</Button>
        {can(perms, "document", "print") && <Button onClick={cetak} disabled={busy === "pdf" || !data} testId="customer-statement-pdf">Cetak PDF</Button>}
        {can(perms, "order", "view") && <Button onClick={salin} disabled={busy === "copy"} testId="customer-statement-copy">Salin pengingat</Button>}
      </div>
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="customer-statement-notice" />
      {data?.entity && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="customer-statement-pt">
          {data.entity.legal_name || data.entity.short_name}, {formatDate(data.from)} sampai {formatDate(data.to)}
        </p>
      )}
      {error ? <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="customer-statement-error" />
        : loading && !data ? <EmptyState kind="loading" what="rekening koran" compact testId="customer-statement-loading" />
          : data && (
            <>
              {gabungan && data.opening
                ? <PartyStatementTable data={data} a="piutang" b="titipan" labelA="Piutang" labelB="Titipan dan saldo"
                  testId="customer-statement-combined" perms={perms} entityId={entityId} previewTypes={PREVIEW_TYPES} />
                : !gabungan && <StatementTable part={data} from={data.from} to={data.to} testId="customer-statement-table" perms={perms} entityId={entityId} />}
              {data.rows.length === 0 && (
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="customer-statement-empty">
                  {gabungan ? "Tidak ada mutasi piutang atau titipan pada periode ini." : "Tidak ada mutasi piutang pada periode ini."}
                </p>
              )}
              <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="customer-statement-note">{data.note}</p>
              <h4 className="mb-1 mt-4 text-fs-14 font-semibold text-kn-text">Denda</h4>
              {pen && (pen.rows.length > 0 || pen.opening_balance || pen.closing_balance)
                ? <StatementTable part={pen} from={data.from} to={data.to} testId="customer-statement-penalty" perms={perms} entityId={entityId} />
                : <p className="text-fs-13 text-kn-text-2" data-testid="customer-statement-penalty-empty">Tidak ada denda pada periode ini.</p>}
              {data.reminder && (
                <pre className="mt-3 whitespace-pre-wrap rounded-md bg-kn-neutral-soft p-3 text-fs-13"
                  data-testid="customer-statement-reminder">{data.reminder}</pre>
              )}
            </>
          )}
    </div>
  );
}
