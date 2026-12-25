/**
 * SupplierStatementTab (G5-A T7, keputusan pemilik E5) — bagian **Rekening koran** kartu pemasok: hutang + uang muka ke
 * pemasok + posisi bersih di SATU PT, dari baris jurnal (buku besar) — `GET /api/suppliers/{id}/statement`
 * (`vendor_bill.view`). Posisi bersih sama sebelum & sesudah PT memindah saldo uang muka pemasoknya (Kas & Bank 4).
 *
 *  · Dropdown "Rentang" (sama dengan rekening koran pelanggan, `statementRange.js`; bawaan 12 bulan) + "Dari"/"Sampai" +
 *    "Tampilkan"; "Cetak PDF" (`document.print`, `statement.pdf`, berkop PT).
 *  · Tabel `PartyStatementTable`: Tanggal · Dokumen · Keterangan · Hutang · Uang muka · Posisi bersih.
 *  · Mode "Semua PT": PT pemilik data pemasok (server menolak gabungan), PT ditulis di atas tabel.
 *  · G5 perbaikan akhir (C-1) — bagian **Jaminan** (vendor biaya: diserahkan · kembali/hangus · saldo) di bawah tabel,
 *    tidak ikut posisi bersih; tampil bila ada gerak atau saldo jaminan.
 */
import { useCallback, useEffect, useState } from "react";
import { FileDown, Search } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { formatDate, todayWib } from "../../utils/formatters";
import { can } from "../../config/roles";
import { renderErrorText } from "../documents/docTypesAccess";
import PartyStatementTable from "../finance/cards/partyStatement";
import { namaBerkas, StatementTable } from "../crm/CustomerStatementTab";
import { OPSI_TANGGAL_PILIHAN, RENTANG_BAWAAN, RENTANG_OPSI, RENTANG_PILIHAN, rentangRekening } from "../crm/statementRange";

export default function SupplierStatementTab({ supplier, currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const entityId = selectedEntity && selectedEntity !== "all" ? selectedEntity : (supplier?.entity_id || "");
  const [awal] = useState(() => rentangRekening(RENTANG_BAWAAN, todayWib()));
  const [rentang, setRentang] = useState(RENTANG_BAWAAN);
  const [from, setFrom] = useState(awal.from);
  const [to, setTo] = useState(awal.to);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const params = { entity_id: entityId || undefined, from, to };

  const load = useCallback(async (rng) => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/suppliers/${supplier.id}/statement`, {
        params: rng ? { ...params, from: rng.from, to: rng.to } : params });
      setData(r.data); setError("");
    } catch (e) {
      setError(apiErrorText(e, "Rekening koran pemasok belum bisa dimuat."));
    } finally { setLoading(false); }
  }, [supplier?.id, entityId, from, to]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [supplier?.id, entityId]);   // eslint-disable-line react-hooks/exhaustive-deps

  function pilihRentang(k) {
    if (!k || k === RENTANG_PILIHAN) return;
    const rng = rentangRekening(k, todayWib());
    setRentang(k); setFrom(rng.from); setTo(rng.to);
    load(rng);
  }
  const ubahTanggal = (set) => (v) => { set(v); setRentang(RENTANG_PILIHAN); };
  const opsiRentang = rentang === RENTANG_PILIHAN ? [...RENTANG_OPSI, OPSI_TANGGAL_PILIHAN] : RENTANG_OPSI;

  async function cetak() {
    setBusy(true); setNotice("");
    try {
      const r = await axios.get(`${API}/suppliers/${supplier.id}/statement.pdf`, { params, responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `rekening-koran-pemasok-${namaBerkas(supplier.code || supplier.name)}-${from}-${to}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice("PDF rekening koran pemasok sudah diunduh.");
    } catch (e) {
      setError(await renderErrorText(e, "PDF rekening koran pemasok belum bisa dibuat."));
    } finally { setBusy(false); }
  }

  const jm = data?.jaminan;
  return (
    <div data-testid="supplier-statement-tab">
      <div className="mb-2 flex flex-wrap items-end gap-2" data-testid="supplier-statement-bar">
        <div>
          <label className="field-label">Rentang</label>
          <KNSelect value={rentang} onValueChange={pilihRentang} options={opsiRentang} className="field w-36"
            data-testid="supplier-statement-range" />
        </div>
        <div>
          <label className="field-label">Dari</label>
          <KNDatePicker value={from} onChange={ubahTanggal(setFrom)} max={to} clearable={false} data-testid="supplier-statement-from" />
        </div>
        <div>
          <label className="field-label">Sampai</label>
          <KNDatePicker value={to} onChange={ubahTanggal(setTo)} min={from} clearable={false} data-testid="supplier-statement-to" />
        </div>
        <button type="button" className="primary-button btn-sm" onClick={() => load()} disabled={loading}
          data-testid="supplier-statement-show"><Search size={13} aria-hidden="true" />Tampilkan</button>
        {can(perms, "document", "print") && (
          <button type="button" className="secondary-button btn-sm" onClick={cetak} disabled={busy || !data}
            data-testid="supplier-statement-pdf"><FileDown size={13} aria-hidden="true" />Cetak PDF</button>
        )}
      </div>
      {notice && <p className="mb-2 text-fs-12 text-kn-success-text" role="status" data-testid="supplier-statement-notice">{notice}</p>}
      {data?.entity && (
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="supplier-statement-pt">
          Rekening koran di <b>{data.entity.legal_name || data.entity.short_name}</b> · {formatDate(data.from)} – {formatDate(data.to)}
        </p>
      )}
      {error ? <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="supplier-statement-error" />
        : loading && !data ? <p className="py-6 text-center text-fs-13 text-kn-text-2" data-testid="supplier-statement-loading">Memuat rekening koran…</p>
          : data && (
            <>
              <PartyStatementTable data={data} a="hutang" b="uang_muka" labelA="Hutang" labelB="Uang muka"
                testId="supplier-statement-table" perms={perms} entityId={entityId} />
              {!loading && !error && (data.rows || []).length === 0 && (
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="supplier-statement-empty">Tidak ada mutasi hutang atau uang muka pada periode ini.</p>
              )}
              <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="supplier-statement-note">{data.note}</p>
              {jm && (jm.rows.length > 0 || jm.opening_balance || jm.closing_balance) ? (
                <>
                  <h4 className="mb-1 mt-3 text-fs-13 font-bold text-kn-text">Jaminan</h4>
                  <StatementTable part={jm} from={data.from} to={data.to} testId="supplier-statement-jaminan" perms={perms}
                    entityId={entityId} labelDebit="Diserahkan" labelCredit="Kembali / hangus" />
                  <p className="mt-1 text-fs-12 text-kn-text-2">Jaminan ditulis terpisah dan tidak ikut posisi bersih.</p>
                </>
              ) : null}
            </>
          )}
    </div>
  );
}
