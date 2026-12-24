/**
 * TraceSearch — titik masuk penelusuran: daftar surat LINTAS JENIS selebar layar (pesanan, PO, faktur, kwitansi, retur, …).
 * Tanpa kata cari = dokumen terbaru (M42). Klik baris = buka jejaknya. `aksi` = isi kanan bilah alat (menu Lainnya).
 */
import { useCallback, useEffect, useState } from "react";
import EntityBadge from "../../../components/EntityBadge";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { ranahDokumen } from "../../../utils/statusVocab";
import { formatCurrency } from "../../../utils/formatters";
import { HIDDEN_AMOUNT, HIDDEN_AMOUNT_HINT, errText, hasAmount, isAmountHidden, nomorDok, searchDocs, shortDate } from "./traceApi";

const nilai = (n) => {
  // PK-17 (K-18) — nominal dokumen di luar izin peran disembunyikan server.
  if (isAmountHidden(n)) return <span className="text-kn-text-2" title={HIDDEN_AMOUNT_HINT} data-testid={`trace-result-amount-hidden-${n.doc_id}`}>{HIDDEN_AMOUNT}</span>;
  return hasAmount(n) ? <span className="font-semibold">{formatCurrency(n.amount)}</span> : null;
};

export default function TraceSearch({ entityId, onPick, onError, activeKey, aksi = null }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [gagal, setGagal] = useState("");

  const run = useCallback(async (term) => {
    const t = (term || "").trim();
    if (t.length === 1) return;   // satu huruf: tunggu huruf berikutnya, daftar yang ada tetap tampil
    setLoading(true); setGagal("");
    try {
      setRows(await searchDocs(t, entityId));
      if (onError) onError("");
    } catch (e) {
      setGagal(errText(e, "Gagal mencari dokumen."));
      setRows([]);
    } finally { setLoading(false); }
  }, [entityId, onError]);

  useEffect(() => {
    const t = setTimeout(() => run(q), 350);
    return () => clearTimeout(t);
  }, [q, run]);

  const cari = q.trim().length >= 2;
  return (
    <section data-testid="trace-search-card">
      <ListToolbar testId="trace-toolbar" actions={aksi}
        count={rows.length > 0 ? <span data-testid={cari ? "trace-found-label" : "trace-recent-label"}>{cari ? `${rows.length} dokumen cocok` : "Dokumen terbaru"}</span> : null}>
        <SearchInput value={q} onChange={setQ} testId="trace-search-input" placeholder="Cari nomor surat, pelanggan, atau supplier" />
      </ListToolbar>
      <ResponsiveTable testId="trace-search-results" rows={rows} rowKey="key" what="dokumen" loading={loading && !rows.length} error={gagal} onRetry={() => run(q)}
        rowTestId={(n) => `trace-result-${n.doc_id}`} onRowClick={onPick} activeKey={activeKey}
        filtered={cari} onReset={() => setQ("")}
        empty={cari ? <span data-testid="trace-search-empty">Tidak ada dokumen yang cocok. Coba potongan nomor surat, atau nama pelanggan dan supplier.</span>
          : "Belum ada dokumen untuk PT yang dipilih."}
        columns={[
          { key: "number", header: "Nomor", mobile: "subtitle", render: (n) => <span className="font-semibold">{nomorDok(n)}</span> },
          { key: "label", header: "Jenis dokumen", lebar: 230 },
          { key: "title", header: "Pihak atau keterangan", mobile: "title", lebar: 260 },
          { key: "date", header: "Tanggal", render: (n) => shortDate(n.date) },
          { key: "status", header: "Status", mobile: "badge", render: (n) => (n.status ? <StatusBadge status={n.status} label={n.status_label} domain={ranahDokumen(n.doc_type)} /> : null) },
          { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: nilai },
          { key: "ref_count", header: "Surat terkait", align: "right", render: (n) => n.ref_count || 0 },
          { key: "entity_id", header: "PT", render: (n) => <EntityBadge entityId={n.entity_id} /> },
        ]} />
    </section>
  );
}
