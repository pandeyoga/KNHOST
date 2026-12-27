/**
 * ExportCenterView — Pusat Export dalam TIGA langkah: (1) pilih data (+ periode dan saringannya), (2) pilih kolom, (3) unduh
 * (contoh isinya, urutan, ringkasan, Excel atau CSV, simpan sebagai template). Langkah mana pun bisa dibuka lagi tanpa
 * kehilangan pilihan. Tidak ada data yang terpilih dari awal; sesudah dipilih, daftarnya terlipat menjadi satu baris (U-19, 26 Des). Isi berkas mengikuti hak akses, PT, dan lokasi pengguna (dijaga server).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, FileDown, Save } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Bagian } from "../../components/Kotak";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import OkNotice from "../../components/OkNotice";
import PageTabs from "../../components/PageTabs";
import EmptyState from "../../components/EmptyState";
import { can } from "../../config/roles";
import { askText } from "../../services/confirmService";
import ColumnPicker from "./ColumnPicker";
import CoveragePanel from "./CoveragePanel";
import DatasetPicker from "./DatasetPicker";
import FilterGroup, { emptyGroup } from "./FilterBuilder";
import JobsPanel from "./JobsPanel";
import PreviewTable from "./PreviewTable";
import TemplatesPanel from "./TemplatesPanel";
import { errText } from "./exportTeks";

const LANGKAH = ["Pilih data", "Pilih kolom", "Unduh"];
const BARIS_PER_LEMBAR = 1000000;

/** Satu isian berjudul; lebar mengikuti isinya di PC, penuh di HP. */
function Isian({ label, lebar = "sm:w-64", children }) {
  return <div className={`w-full text-fs-12 font-semibold text-kn-text ${lebar}`}>{label}<div className="mt-1 font-normal">{children}</div></div>;
}

function PeriodStep({ ds, spec, set }) {
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Isian label="Periode menurut">
        <KNSelect data-testid="export-date-field" aria-label="Periode menurut" className="field" value={spec.date_field || ""} searchable={false}
          options={[{ value: "", label: "Semua tanggal" }, ...ds.date_fields.map((d) => ({ value: d.key, label: d.label }))]}
          onValueChange={(v) => set({ date_field: v })} />
      </Isian>
      {spec.date_field && <>
        <Isian label="Dari tanggal" lebar="sm:w-44"><KNDatePicker data-testid="export-date-from" value={spec.date_from} onChange={(v) => set({ date_from: v || "" })} placeholder="Dari" /></Isian>
        <Isian label="Sampai tanggal" lebar="sm:w-44"><KNDatePicker data-testid="export-date-to" value={spec.date_to} onChange={(v) => set({ date_to: v || "" })} placeholder="Sampai" /></Isian>
      </>}
    </div>
  );
}

/** Urutan baris, ringkasan per kelompok, dan pembagian lembar berkas Excel. */
function SusunanBerkas({ ds, cols, spec, set, rowsPerSheet, setRowsPerSheet }) {
  const s = spec.sort[0] || { key: "", dir: "asc" };
  const g = spec.group_by?.[0] || "";
  const ringkas = cols.filter((c) => !["number", "money"].includes(c.type));
  const sumLabel = (ds.summary_by || []).map((k) => ds.columns.find((c) => c.key === k)?.label || k).join(", ");
  return (
    <div>
      <div className="flex flex-wrap items-end gap-3">
        <Isian label="Urutkan menurut">
          <KNSelect data-testid="export-sort-key" aria-label="Urutkan menurut" className="field" value={s.key} options={[{ value: "", label: "Urutan bawaan" }, ...cols.map((c) => ({ value: c.key, label: c.label }))]}
            onValueChange={(v) => set({ sort: v ? [{ key: v, dir: s.dir }] : [] })} />
        </Isian>
        {s.key && (
          <Isian label="Arah" lebar="sm:w-52">
            <KNSelect data-testid="export-sort-dir" aria-label="Arah urutan" className="field" value={s.dir} searchable={false}
              options={[{ value: "asc", label: "Naik (A ke Z, kecil ke besar)" }, { value: "desc", label: "Turun (Z ke A, besar ke kecil)" }]}
              onValueChange={(v) => set({ sort: [{ key: s.key, dir: v }] })} />
          </Isian>
        )}
        <Isian label="Jumlahkan per">
          <KNSelect data-testid="export-group-by" aria-label="Jumlahkan per" className="field" value={g}
            options={[{ value: "", label: "Tidak dijumlahkan, satu per satu" }, ...ringkas.map((c) => ({ value: c.key, label: c.label }))]}
            onValueChange={(v) => set({ group_by: v ? [v] : [] })} />
        </Isian>
        <Isian label="Baris per lembar Excel" lebar="sm:w-44">
          <input data-testid="export-rows-per-sheet" aria-label="Baris per lembar Excel" type="number" min={100} max={BARIS_PER_LEMBAR} value={rowsPerSheet}
            onChange={(e) => setRowsPerSheet(e.target.value)} className="field" />
        </Isian>
      </div>
      {sumLabel && !g && (
        <p data-testid="export-report-note" className="mt-2 text-fs-13 text-kn-text-2">Berkas Excel berisi rincian dan satu lembar tambahan "Ringkasan per {sumLabel}".</p>
      )}
    </div>
  );
}

// Syarat tanpa nilai belum lengkap → tidak dikirim (kecuali pembanding kosong/tidak kosong).
function cleanFilter(node) {
  if (!node) return null;
  if (node.items) {
    const items = node.items.map(cleanFilter).filter(Boolean);
    return items.length ? { ...node, items } : null;
  }
  const noValue = ["empty", "not_empty"].includes(node.cmp);
  return noValue || String(node.value ?? "").trim() !== "" ? node : null;
}

// G5-52 — kolom teknis (key `*_id`) tidak terpilih bawaan; tetap bisa dicentang di langkah Pilih kolom.
const isTechCol = (c) => c.key === "id" || /_id$/.test(c.key) || /^ID /.test(c.label || "");
const freshSpec = (ds) => ({
  dataset: ds.id, columns: ds.columns.filter((c) => c.source === "base" && !isTechCol(c)).map((c) => c.key),
  filter: emptyGroup(), date_field: "", date_from: "", date_to: "", sort: [], group_by: [],
});

export default function ExportCenterView({ selectedEntity, currentUser }) {
  // P1-E (S-8) — cakupan data = alat pengawas (menyebut nama penyimpanan); pengunduh biasa tidak membutuhkannya.
  const awasi = can(currentUser?.permissions, "audit", "view");
  const [meta, setMeta] = useState(null);
  const [tab, setTab] = useState("builder");
  const [langkah, setLangkah] = useState(1);
  const [spec, setSpec] = useState(null);
  const [preview, setPreview] = useState(null);
  const [memuat, setMemuat] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState("");
  const [rowsPerSheet, setRowsPerSheet] = useState(BARIS_PER_LEMBAR);
  const [jobsKey, setJobsKey] = useState(0);
  const [tplKey, setTplKey] = useState(0);

  useEffect(() => {
    axios.get(`${API}/export-center/datasets`).then((r) => {
      setMeta(r.data);
      setSpec((s) => (s && r.data.datasets.some((d) => d.id === s.dataset) ? s : null)); setLangkah(1);
    }).catch((e) => setError(errText(e)));
  }, [selectedEntity]);

  const ds = useMemo(() => meta?.datasets.find((d) => d.id === spec?.dataset), [meta, spec]);
  const baseCols = useMemo(() => (ds ? ds.columns.filter((c) => c.filterable) : []), [ds]);
  const set = (patch) => setSpec((s) => ({ ...s, ...patch }));
  const body = useCallback(() => ({ ...spec, filter: cleanFilter(spec.filter), entity_scope: selectedEntity === "all" ? "all" : "active" }), [spec, selectedEntity]);
  const siap = !!spec?.columns.length;
  const syarat = spec?.filter?.items?.length || 0;

  // Contoh isi tampil sendiri begitu langkah Unduh dibuka atau susunannya berubah.
  useEffect(() => {
    if (langkah !== 3 || tab !== "builder" || !siap) return undefined;
    let hidup = true;
    setPreview(null); setMemuat(true);
    const t = setTimeout(async () => {
      try { const r = await axios.post(`${API}/export-center/preview`, body()); if (hidup) { setPreview(r.data); setError(null); } }
      catch (e) { if (hidup) setError(errText(e)); }
      if (hidup) setMemuat(false);
    }, 300);
    return () => { hidup = false; clearTimeout(t); };
  }, [langkah, tab, siap, body]);

  const lembar = () => Number(rowsPerSheet) || BARIS_PER_LEMBAR;
  const runExport = async (format) => {
    setBusy(format); setError(null); setNotice("");
    try {
      const r = await axios.post(`${API}/export-center/jobs`, { ...body(), format, rows_per_sheet: lembar() });
      setNotice(`Berkas ${format === "csv" ? "CSV" : "Excel"} berisi ${r.data.total_rows.toLocaleString("id-ID")} baris sedang disiapkan. Unduh di tab Riwayat unduhan.`);
      setJobsKey((k) => k + 1);
    } catch (e) { setError(errText(e)); }
    setBusy("");
  };
  const saveTemplate = async () => {
    const name = await askText({ title: "Simpan pilihan ini", message: "Pilihan data, periode, saringan, dan kolom ini bisa dipakai lagi dengan satu klik.",
      reasonLabel: "Nama", reasonPlaceholder: "mis. Omzet bulanan per pelanggan", reasonMinLength: 3, confirmLabel: "Simpan pilihan" });
    if (!name) return;
    setBusy("tpl"); setError(null); setNotice("");
    try {
      const r = await axios.post(`${API}/export-center/templates`, { name, spec: body(), format: "xlsx", rows_per_sheet: lembar() });
      setNotice(`"${r.data.name}" tersimpan. Jalankan atau jadwalkan dari tab Unduhan tersimpan.`);
      setTplKey((k) => k + 1);
    } catch (e) { setError(errText(e)); }
    setBusy("");
  };
  const openTemplate = (t) => {
    const d = meta.datasets.find((x) => x.id === t.dataset);
    if (!d) { setError("Data pada template ini tidak tersedia untuk hak akses Anda."); return; }
    setSpec({ ...freshSpec(d), ...t.spec, filter: t.spec.filter?.items ? t.spec.filter : emptyGroup(), sort: t.spec.sort || [] });
    setTab("builder"); setLangkah(t.spec.columns?.length ? 3 : 2);
  };
  const ringkasan = ds && spec ? [ds.label, `${spec.columns.length} kolom`, preview ? `${preview.total.toLocaleString("id-ID")} baris` : ""] : [];

  return (
    <div data-testid="export-center-view" className="view-container">
      <PageTabs testId="export-tabs" ariaLabel="Pusat Export" value={tab} onChange={setTab}
        tabs={[["builder", "Unduh data"], ["templates", "Unduhan tersimpan"], ["jobs", "Riwayat unduhan"], ...(awasi ? [["coverage", "Cakupan data"]] : [])]
          .map(([id, label]) => ({ key: id, label, testId: `export-tab-${id}` }))} />
      <ErrorNotice message={error} onDismiss={() => setError(null)} testId="export-error" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="export-notice" />
      {tab === "jobs" && <JobsPanel refreshKey={jobsKey} />}
      {tab === "coverage" && awasi && <CoveragePanel />}
      {tab === "templates" && <TemplatesPanel refreshKey={tplKey} onUse={openTemplate} siap={!!meta} onRan={() => setJobsKey((k) => k + 1)} />}
      {tab === "builder" && !meta && !error && <div className="h-64 animate-pulse rounded-xl bg-kn-neutral-soft" role="status" aria-label="Memuat pilihan data" />}
      {tab === "builder" && meta && !meta.datasets.length && <EmptyState testId="export-empty" title="Belum ada data yang boleh diunduh dengan hak akses Anda." />}
      {tab === "builder" && meta?.datasets.length > 0 && (
        <section>
          <ol className="section-card grid grid-cols-3" aria-label="Langkah membuat berkas" data-testid="export-steps">
            {LANGKAH.map((nama, i) => {
              const n = i + 1; const aktif = langkah === n;
              return (
                <li key={nama} className="min-w-0">
                  <button type="button" data-testid={`export-step-${n}`} onClick={() => setLangkah(n)} disabled={(n > 1 && !ds) || (n === 3 && !siap)} aria-current={aktif ? "step" : undefined}
                    className={`flex h-full min-h-touch w-full min-w-0 items-center gap-2 border-b-2 px-3 py-2 text-left ${aktif ? "border-kn-action" : "border-transparent enabled:hover:bg-kn-neutral-soft"}`}>
                    <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-fs-12 font-bold ${aktif ? "bg-kn-action text-white" : "bg-kn-neutral-soft text-kn-text-2"}`}>{n}</span>
                    <span className="min-w-0">
                      <span className={`block text-fs-13 font-semibold ${aktif ? "text-kn-action" : "text-kn-text"}`}>{nama}</span>
                      <span className="hidden truncate text-fs-12 text-kn-text-2 sm:block">{ringkasan[i]}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
          <div className="space-y-4 pt-4">
            {langkah === 1 && !ds && <DatasetPicker datasets={meta.datasets} unavailable={meta.unavailable}
              onChange={(id) => setSpec(freshSpec(meta.datasets.find((d) => d.id === id)))} />}
            {langkah === 1 && ds && <>
              <Bagian judul="Data" testId="export-dataset-terpilih" kanan={<Button kecil testId="export-dataset-ganti" onClick={() => setSpec(null)}>Ganti data</Button>}>
                <p data-testid="export-dataset-grain" className="text-fs-13 text-kn-text-2"><b className="text-fs-14 text-kn-text">{ds.label}</b><br />{ds.grain}</p>
              </Bagian>
              <Bagian judul="Periode"><PeriodStep ds={ds} spec={spec} set={set} /></Bagian>
              <details className="kn-bagian" data-testid="export-saringan" open={syarat > 0 || undefined}>
                <summary className="cursor-pointer text-fs-14 font-semibold">Saringan tambahan{syarat ? ` (${syarat} syarat)` : ", bila hanya sebagian baris yang dibutuhkan"}</summary>
                <div className="mt-3"><FilterGroup node={spec.filter} cols={baseCols} labels={meta.comparators} onChange={(filter) => set({ filter })} /></div>
              </details>
            </>}
            {langkah === 2 && ds && <ColumnPicker dataset={ds} selected={spec.columns} onChange={(columns) => set({ columns })} />}
            {langkah === 3 && ds && <SusunanBerkas ds={ds} cols={baseCols} spec={spec} set={set} rowsPerSheet={rowsPerSheet} setRowsPerSheet={setRowsPerSheet} />}
            {/* Di langkah Unduh tombolnya di atas contoh isi, supaya tidak perlu menggulir 50 baris dulu. */}
            {ds && <div className="kn-kaki-langkah">
              {langkah > 1 && <Button icon={ArrowLeft} testId="export-back" className="mr-auto" onClick={() => setLangkah(langkah - 1)}>Kembali</Button>}
              {langkah < 3 ? (
                <Button jenis="utama" icon={ArrowRight} testId="export-next" disabled={langkah === 2 && !siap} onClick={() => setLangkah(langkah + 1)}>Lanjut: {LANGKAH[langkah].toLowerCase()}</Button>
              ) : <>
                <Button icon={Save} testId="export-template-save" sibuk={busy === "tpl"} disabled={!!busy || !siap} onClick={saveTemplate}>Simpan pilihan ini</Button>
                <Button icon={FileDown} testId="export-csv-button" sibuk={busy === "csv"} disabled={!!busy || !siap} onClick={() => runExport("csv")}>Unduh CSV</Button>
                <Button jenis="utama" icon={FileDown} testId="export-xlsx-button" sibuk={busy === "xlsx"} disabled={!!busy || !siap} onClick={() => runExport("xlsx")}>Unduh Excel</Button>
              </>}
            </div>}
            {langkah === 3 && ds && <PreviewTable data={preview} loading={memuat} datasetId={spec.dataset} scopeText={selectedEntity === "all" ? "semua PT" : "PT yang sedang dipilih"} />}
          </div>
        </section>
      )}
    </div>
  );
}
