import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, AlertTriangle, CheckCircle2, Wand2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, todayWib } from "../../utils/formatters";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import usePagedRows from "../../hooks/usePagedRows";
import { buildCsv, csvFilename, downloadCsv } from "../../utils/csvExport";
import FilterSelect from "../../components/FilterSelect";
import KNMonthPicker from "../../components/KNMonthPicker";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { MetricRow, PageHeader } from "../../components/ListPageParts";
import { useEntityScope } from "../../context/EntityScopeContext";
import { useAppNav } from "../../context/AppNavContext";
import { ROW_TARGET } from "../sales_admin/workDeskApi";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";

/**
 * TX-T2 (TX-05) — Pencocokan PPN keluaran per PT per masa: PPN di faktur, di dokumen retur, di buku besar (akun PPN
 * keluaran pemetaan PT), selisih, lalu daftar penyebabnya. Sumber: `GET /api/tax/output-reconciliation` (rumus satu
 * tempat dengan penjaga INV-TAX-OUT-01). "Semua PT" hanya baca → panel meminta satu PT (02 §3.4 N3).
 * Baris sumber bisa dibuka (L8): pesanan → detail pesanan, surat jalan → Logistik.
 * G7-L5 — tab sendiri di hub Pajak (dulu di bawah daftar Faktur Keluaran). Tiga tabel sebab jadi satu tabel dengan kolom
 * dan saringan "Sebab"; jurnal yang belum terjelaskan ikut sebagai baris (klik = buka jurnalnya).
 */
const BELUM = "belum_terjelaskan";
const SEBAB = [
  { key: "surat_jalan_tanpa_faktur", label: "Surat jalan tanpa faktur",
    hint: "PPN sudah dijurnal saat barang keluar, faktur terbit untuk sumber ini di masa ini belum ada atau kurang." },
  { key: "faktur_tanpa_jurnal", label: "Faktur tanpa jurnal",
    hint: "Faktur (atau dokumen retur) masa ini lebih besar dari jurnal PPN sumbernya di masa ini." },
  { key: "retur_tanpa_dokumen", label: "Retur tanpa dokumen pajak",
    hint: "PPN dibalik nota kredit, dokumen pajak returnya belum terbit." },
  { key: BELUM, label: "Belum terjelaskan", hint: "Jurnal PPN tanpa dokumen sumber di masa ini (mis. jurnal manual)." },
];
const LABEL_SEBAB = Object.fromEntries(SEBAB.map((s) => [s.key, s.label]));
const KOLOM_CSV = [
  { header: "Sebab", get: (r) => LABEL_SEBAB[r.sebab] }, { key: "sumber", header: "Sumber" },
  { key: "gl_ppn", header: "PPN di jurnal", type: "num" }, { key: "doc_ppn", header: "PPN di dokumen", type: "num" },
  { key: "amount", header: "Selisih", type: "num" },
];
const JENIS = { pesanan: "Pesanan", surat_jalan: "Surat jalan", retur: "Nota kredit", antar_pt: "Antar-PT",
  retur_antar_pt: "Retur antar-PT", ongkir: "Ongkos kirim" };

function sumberTeks(r) {
  if (r.jenis === "retur") return `${r.credit_note_number || "Nota kredit"}${r.order_number ? ` · ${r.order_number}` : ""}`;
  if (r.jenis === "ongkir") return ["Ongkos kirim", r.credit_note_number, r.order_number].filter(Boolean).join(" · ");
  if (r.jenis === "surat_jalan") return `${r.order_number || "Pesanan"} · ${r.shipment_no || ""}`;
  if (r.jenis === "pesanan") return r.order_number || "Pesanan";
  return r.label || JENIS[r.jenis] || "—";
}

export default function TaxOutputRecon({ currentUser, canRebuild = can(currentUser?.permissions, "tax_invoice", "create") }) {
  const { selectedEntity } = useEntityScope();
  const nav = useAppNav();
  const satuPt = !!selectedEntity && selectedEntity !== "all";
  const [period, setPeriod] = useState(() => todayWib().slice(0, 7));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [cari, setCari] = useState("");   // saring baris sebab menurut nomor pesanan / surat jalan / nota
  const [sebab, setSebab] = useState("");
  const rebuildIntent = useIntentKey("fktb");

  const load = useCallback(async () => {
    if (!satuPt || !period) { setData(null); return; }
    setLoading(true);
    setError("");
    try {
      const r = await axios.get(`${API}/tax/output-reconciliation`, { params: { period, entity_id: selectedEntity } });
      setData(r.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pencocokan PPN keluaran."));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [period, selectedEntity, satuPt]);
  useEffect(() => { load(); }, [load]);

  const rebuild = async () => {
    if (busy) return;
    setNote("");
    setBusy(true);
    try {
      const body = { period };
      const r = await rebuildIntent.send({ aksi: "rebuild", ...body },
        (k) => moneyPost(`${API}/tax-invoices/drafts/rebuild`, body, k));
      const j = r?.data || r || {};
      setNote(j.created ? `${j.created} draf baru dibuat.` : "Tidak ada draf baru: semua sumber sudah punya dokumen.");
      await load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal membangun ulang draf."));
    } finally {
      setBusy(false);
    }
  };

  // L8 — sumber dibuka di detail pesanan (surat jalan & nota kreditnya tampil di sana); jurnal di Buku Besar.
  const buka = (r) => {
    if (r.order_id && nav?.openDocument) nav.openDocument({ ...ROW_TARGET.sales_order, focus_id: r.order_id,
      number: r.order_number });
  };
  const bukaJurnal = (j) => nav?.openDocument && nav.openDocument({ view: "general-ledger",
    focus_type: "journal_entry", focus_id: j.id, number: j.number });

  const belum = Number(data?.unexplained || 0);
  const semua = useMemo(() => [
    ...SEBAB.flatMap((s) => (data?.causes?.[s.key] || []).map((r, i) => ({ ...r, kunci: `${s.key}-${i}`, sebab: s.key, sumber: sumberTeks(r) }))),
    ...(data?.unexplained_journals || []).map((j) => ({ kunci: j.id, sebab: BELUM, sumber: [j.number, j.description].filter(Boolean).join(" · "),
      jurnal: j, gl_ppn: j.amount, doc_ppn: 0, amount: j.amount })),
  ], [data]);
  const kata = cari.trim().toLowerCase();
  const rows = semua.filter((r) => (!sebab || r.sebab === sebab) && (!kata || r.sumber.toLowerCase().includes(kata)));
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 20, testId: "fkt-recon-pager" });
  const bukaBaris = (r) => (r.jurnal ? bukaJurnal(r.jurnal) : buka(r));

  return (
    <div data-testid="fkt-recon">
      <PageHeader title="Pencocokan PPN Keluaran" testId="fkt-recon-header"
        help="PPN di faktur dan dokumen retur dibandingkan dengan PPN di buku besar untuk satu PT dan satu masa. Selisih dirinci per sebab; klik baris untuk membuka dokumennya. Draf yang dibuang tidak dibuat ulang." />
      <ListToolbar testId="fkt-recon-bilah" count={data ? `${rows.length} baris perlu dicek` : ""}
        actions={(
          <>
            {data && semua.length > 0 && (
              <Button icon={Download} testId="fkt-recon-unduh"
                onClick={() => downloadCsv(csvFilename(`pencocokan-ppn-keluaran-${period}`, "all"), buildCsv(rows, KOLOM_CSV))}>Unduh CSV</Button>
            )}
            {canRebuild && satuPt && (
              <Button icon={Wand2} sibuk={busy} onClick={rebuild} testId="fkt-recon-rebuild">Bangun ulang draf masa ini</Button>
            )}
          </>
        )}>
        <KNMonthPicker data-testid="fkt-recon-period" value={period} onChange={(v) => setPeriod(v || "")} placeholder="Pilih masa" className="!w-[170px]" />
        <SearchInput className="sm:!max-w-[260px]" testId="fkt-recon-search" value={cari} onChange={setCari} placeholder="Cari pesanan, surat jalan, atau nota" />
        <FilterSelect testId="fkt-recon-sebab" ariaLabel="Sebab selisih" value={sebab} onChange={setSebab}
          options={[{ key: "", label: "Semua sebab" }, ...SEBAB.map((s) => ({ key: s.key, label: s.label,
            count: data ? semua.filter((r) => r.sebab === s.key).length : undefined }))]} />
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="fkt-recon-error" />
      <OkNotice message={note} onDismiss={() => setNote("")} testId="fkt-recon-note" />
      {!satuPt ? (
        <EmptyState title="Pilih satu PT dulu." text="Pencocokan dihitung per PT. Pilih satu PT di bilah atas untuk melihatnya." testId="fkt-recon-pilih-pt" />
      ) : (
        <>
          {data && (
            <div className="mb-3">
              <MetricRow testId="fkt-recon-angka" items={[
                { label: "PPN di faktur", value: formatCurrency(data.faktur_ppn) },
                { label: "PPN di dokumen retur", value: formatCurrency(data.retur_ppn) },
                { label: "PPN di buku besar", value: formatCurrency(data.gl_ppn), hint: `Akun ${(data.accounts || []).join(", ")}` },
                { label: "Selisih", value: formatCurrency(data.difference), hint: "Buku besar dikurangi faktur dan retur" },
              ]} />
              <p data-testid="fkt-recon-belum" className={`mt-2 flex items-center gap-1.5 text-fs-13 ${belum !== 0 ? "text-kn-warning-text" : "text-kn-text-2"}`}>
                {belum !== 0 ? <AlertTriangle size={14} aria-hidden="true" /> : <CheckCircle2 size={14} aria-hidden="true" />}
                <span>{belum !== 0 ? "Belum terjelaskan: " : "Semua selisih sudah terjelaskan: "}<b className="tabular-nums">{formatCurrency(belum)}</b></span>
              </p>
            </div>
          )}
          <ResponsiveTable testId="fkt-recon-table" rows={pageRows} rowKey="kunci" loading={loading} what="baris selisih"
            filtered={Boolean(kata || sebab)} onReset={() => { setCari(""); setSebab(""); }} onRowClick={bukaBaris}
            empty={kata || sebab ? "Tidak ada sumber yang cocok." : (
              <EmptyState title="Faktur, dokumen retur, dan buku besar cocok." text="Tidak ada yang perlu dicek untuk masa ini." testId="fkt-recon-cocok" />
            )}
            columns={[
              { key: "sumber", header: "Sumber", mobile: "title", lebar: 380,
                render: (r) => (r.order_id || r.jurnal ? <span className="font-bold text-kn-action">{r.sumber}</span> : r.sumber) },
              { key: "sebab", header: "Sebab", mobile: "subtitle",
                render: (r) => <span title={SEBAB.find((s) => s.key === r.sebab)?.hint}>{LABEL_SEBAB[r.sebab]}</span> },
              { key: "gl_ppn", header: "PPN di jurnal", align: "right", render: (r) => formatCurrency(r.gl_ppn) },
              { key: "doc_ppn", header: "PPN di dokumen", align: "right", render: (r) => formatCurrency(r.doc_ppn) },
              { key: "amount", header: "Selisih", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.amount)}</b> },
            ]}
            footer={pager} />
        </>
      )}
    </div>
  );
}
