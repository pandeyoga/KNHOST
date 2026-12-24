/**
 * CapaianSourcesPanel — KM-T2 · panel "telusur" di layar Capaian (pop-up rincian): dokumen di balik SATU angka (Omzet, Retur,
 * atau Uang masuk) satu baris, dengan jumlah total yang sama dengan angka sel yang dibuka (`02_STANDAR.md` §5 D4).
 *
 * Sumber: GET /api/incentive/achievement/sources (parameter periode & saringan sama dengan tabel + `metric`, `sales_id`
 * atau `key`, `page`, `page_size`). Nomor dokumen membuka surat jalan (lewat pesanannya), nota kredit, kwitansi, atau
 * pesanan (L8) memakai tautan tunggal server (`doc_refs_service.link_of`).
 *
 * Pop-up rincian baku `DetailPopup` (Esc dan klik latar diurus di sana). Kotak centang per baris + bilah "{n} dokumen dipilih · jumlah Rp … · rata-rata
 * Rp …" (dihitung di layar).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import KNPager from "../../components/KNPager";
import ResponsiveTable from "../../components/ResponsiveTable";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import { NOMINAL_MASK_RP, formatCurrency, formatDate, formatDecimal, isMasked, sumMoney } from "../../utils/formatters";

export const UKURAN_HALAMAN = 50;

/** Judul panel: "{kolom} — {sales} — {periode}". */
export const judulPanel = ({ metricLabel, name, periodLabel }) => `${metricLabel} — ${name} — ${periodLabel}`;

/** Ringkasan pilihan dokumen: "{n} dokumen dipilih · jumlah Rp … · rata-rata Rp …" ("" bila tidak ada pilihan). */
export function teksPilihanDokumen(items, selected) {
  const pilih = (items || []).filter((it) => selected.has(kunciDokumen(it)));
  if (!pilih.length) return "";
  // Tinjauan G3 (putaran terakhir) — nilai dokumen tersamar → "Rp ••••" (dulu "jumlah Rp 0 · rata-rata Rp 0").
  const jumlah = sumMoney(pilih.map((it) => it.amount));
  const rata = isMasked(jumlah) ? NOMINAL_MASK_RP : formatCurrency(Math.round(jumlah / pilih.length));
  return `${pilih.length} dokumen dipilih · jumlah ${formatCurrency(jumlah)} · rata-rata ${rata}`;
}

export const kunciDokumen = (it) => `${it.doc_type}:${it.doc_id}:${it.so_id}:${it.source_kind}`;

export default function CapaianSourcesPanel({ request, onClose }) {
  const nav = useAppNav();
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [selected, setSelected] = useState(() => new Set());

  const load = useCallback(async () => {
    if (!request) return;
    setState("loading");
    try {
      const r = await axios.get(`${API}/incentive/achievement/sources`, {
        params: { ...request.params, metric: request.metric, page, page_size: UKURAN_HALAMAN } });
      setData(r.data); setErr(""); setState("ready");
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [request, page]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setPage(1); setSelected(new Set()); }, [request]);

  const items = useMemo(() => data?.items || [], [data]);
  const pilihan = teksPilihanDokumen(items, selected);
  const togel = (k) => setSelected((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const semua = items.length > 0 && items.every((it) => selected.has(kunciDokumen(it)));
  const togelSemua = () => setSelected((s) => {
    const n = new Set(s);
    items.forEach((it) => (semua ? n.delete(kunciDokumen(it)) : n.add(kunciDokumen(it))));
    return n;
  });
  const buka = (it) => {
    if (!it.link?.view) return;
    onClose?.();
    nav.openDocument({ ...it.link, number: it.doc_number });
  };
  if (!request) return null;
  const judul = judulPanel(request);

  return (
    <DetailPopup open onClose={onClose} testId="cap-src-modal" maxWidth="max-w-4xl" title={judul}
      footer={state === "ready" && data ? (
        <div className="w-full">
          <p className="text-fs-14 font-semibold text-kn-text" data-testid="cap-src-sum">Jumlah {formatCurrency(data.sum)} dari {data.total} dokumen</p>
          {pilihan && <p className="text-fs-14 text-kn-text-2" data-testid="cap-src-selection">{pilihan}</p>}
        </div>) : null}>
      <div data-testid="cap-src-panel">
        <ResponsiveTable testId="cap-src-table" rows={state === "ready" ? items : []} rowKey={kunciDokumen} rowTestId={(it) => `cap-src-row-${it.doc_id}`} what="dokumen"
          loading={state === "loading"} error={state === "error" ? `Dokumen gagal dimuat. ${err}`.trim() : null} onRetry={load}
          empty={<EmptyState compact testId="cap-src-empty" title="Tidak ada dokumen di balik angka ini." />}
          columns={[
            { key: "pilih", header: <input type="checkbox" aria-label="Pilih semua dokumen di halaman ini" checked={semua} onChange={togelSemua} data-testid="cap-src-all" />, mobileLabel: "Pilih", priority: 3, render: (it) => (
              <input type="checkbox" aria-label={`Pilih ${it.doc_number || "dokumen"}`} checked={selected.has(kunciDokumen(it))} onChange={() => togel(kunciDokumen(it))} data-testid={`cap-src-check-${it.doc_id}`} />) },
            { key: "date_wib", header: "Tanggal", mobile: "subtitle", render: (it) => formatDate(it.date_wib) },
            { key: "doc_number", header: "Dokumen", mobile: "title", render: (it) => (it.link?.view
              ? <button type="button" className="link-button" data-testid={`cap-src-open-${it.doc_id}`} onClick={() => buka(it)}>{it.doc_number || "Buka dokumen"}</button>
              : it.doc_number) },
            { key: "customer_name", header: "Pelanggan", lebar: 200, priority: 0 },
            { key: "so_number", header: "Pesanan", priority: 1 },
            { key: "source_label", header: "Jenis", priority: 2, render: (it) => `${it.source_label || "—"}${Number(it.split) < 0.999 ? `, porsi ${formatDecimal(Number(it.split) * 100, 1)} %` : ""}` },
            { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (it) => <b>{formatCurrency(it.amount)}</b> },
          ]}
          footer={state === "ready" && data ? <KNPager page={page} pageSize={UKURAN_HALAMAN} total={data.total} onChange={setPage} testId="cap-src-pager" /> : null} />
      </div>
    </DetailPopup>
  );
}
