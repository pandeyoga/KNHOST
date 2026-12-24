/**
 * GrnOcrSamplesPanel — tab "Uji ketepatan baca": surat jalan nyata beserta jawaban yang benar, dipakai mengukur ketepatan
 * mesin baca sebelum dipakai harian. G7-L6 — tabel baku; hasil uji terakhir satu baris, rinciannya di jendela.
 */
import { useCallback, useEffect, useState } from "react";
import { FileSearch, Pencil, Play, Trash2 } from "lucide-react";
import { askConfirm } from "../../../services/confirmService";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { formatDate } from "../../../utils/formatters";
import GrnOcrRunReport, { RingkasanUji } from "./GrnOcrRunReport";
import GrnOcrSampleEditor from "./GrnOcrSampleEditor";
import { errText, sampleApi } from "./grnApi";

const TARGET = 20;
const BANTUAN = "Kumpulkan surat jalan nyata beserta jawaban yang benar, lalu jalankan uji untuk mengukur ketepatan baca. Target: nomor "
  + "surat jalan 98%, jumlah dan satuan 95%. Contoh ditambah dari kedatangan yang sudah dicek (tombol “Jadikan sample uji”); koreksi di "
  + "sana sekaligus menjadi petunjuk untuk surat jalan mitra yang sama.";
const jumlahBaris = (s) => ((s.answer || {}).lines || []).filter((l) => !l.is_non_stock).length;

export default function GrnOcrSamplesPanel() {
  const [samples, setSamples] = useState(null);
  const [sel, setSel] = useState([]);
  const [run, setRun] = useState(null);
  const [edit, setEdit] = useState(null);
  const [hasil, setHasil] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => Promise.all([sampleApi.list(), sampleApi.runs()]).then(([s, runs]) => {
    setSamples(s); setErr("");
    if (runs[0]) sampleApi.run(runs[0].id).then(setRun).catch(() => {});
  }).catch((e) => { setSamples((x) => x || []); setErr(errText(e)); }), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (run?.status !== "running") return undefined;
    const t = setInterval(() => sampleApi.run(run.id).then((r) => { setRun(r); if (r.status !== "running") sampleApi.list().then(setSamples); }).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [run?.status, run?.id]);
  const start = async () => { setErr(""); try { setRun(await sampleApi.startRun(sel)); } catch (e) { setErr(errText(e)); } };
  const remove = async (s) => {
    if (!(await askConfirm({ title: "Hapus contoh ini?", message: `“${s.label}” tidak ikut diuji lagi. Foto di kedatangan asalnya tetap ada.`, confirmLabel: "Hapus", danger: true }))) return;
    try { await sampleApi.del(s.id); setSamples((xs) => xs.filter((x) => x.id !== s.id)); setSel((xs) => xs.filter((x) => x !== s.id)); } catch (e) { setErr(errText(e)); }
  };
  const busy = run?.status === "running";
  const srch = useListSearch(samples || [], (s) => `${s.label} ${s.answer?.dn_number || ""} ${s.source_grn_number || ""}`, { testId: "ocr-samples" });
  const pilih = (id) => setSel((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));
  const kolom = [
    { key: "_pilih", header: "Pilih", mobile: "field", render: (s) => (
      <input type="checkbox" data-testid={`ocr-sample-check-${s.id}`} aria-label={`Pilih ${s.label}`} checked={sel.includes(s.id)}
        onClick={(e) => e.stopPropagation()} onChange={() => pilih(s.id)} />) },
    { key: "label", header: "Contoh", mobile: "title", render: (s) => <span className="font-semibold">{s.label}</span> },
    { key: "dn_number", header: "Nomor surat jalan", mobile: "subtitle", render: (s) => s.answer?.dn_number || "Belum diisi" },
    { key: "dn_date", header: "Tanggal", mobile: "field", render: (s) => (s.answer?.dn_date ? formatDate(s.answer.dn_date) : "Tidak dinilai") },
    { key: "lines", header: "Baris barang", align: "right", mobile: "field", render: jumlahBaris },
    { key: "source_grn_number", header: "Dari kedatangan", mobile: "field", render: (s) => s.source_grn_number || "" },
    { key: "last_result", header: "Hasil terakhir", mobile: "badge", render: (s) => (s.last_result
      ? <StatusBadge testId={`ocr-sample-last-${s.id}`} tone={s.last_result.ok === s.last_result.total ? "success" : "warning"} label={`${s.last_result.ok} dari ${s.last_result.total} benar`} />
      : <StatusBadge tone="neutral" label="Belum diuji" />) },
  ];
  return (
    <div data-testid="ocr-samples-panel">
      <ErrorNotice message={err} onRetry={load} onDismiss={() => setErr("")} testId="ocr-samples-error" />
      {run ? (
        <p className="cfg-pita" data-testid="ocr-run-ringkas">
          <RingkasanUji run={run} />
          <Button kecil icon={FileSearch} testId="ocr-run-open" onClick={() => setHasil(true)}>Lihat hasil uji</Button>
        </p>
      ) : null}
      <ListToolbar testId="ocr-samples-bilah" count={samples ? <span data-testid="ocr-samples-count">{samples.length} contoh{samples.length < TARGET ? `, disarankan ${TARGET}` : ""}</span> : ""}
        actions={(
          <Button jenis="utama" icon={Play} testId="ocr-samples-run" disabled={busy || !samples?.length} sibuk={busy} onClick={start}>
            {busy ? "Sedang diuji" : sel.length ? `Uji ${sel.length} contoh terpilih` : "Uji semua contoh"}
          </Button>
        )}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari contoh atau nomor surat jalan" testId="ocr-samples-search" />
        <HelpTip text={BANTUAN} testId="ocr-samples-help" label="Tentang uji ketepatan baca" />
      </ListToolbar>
      <ResponsiveTable testId="ocr-sample" rows={srch.pageRows} columns={kolom} loading={!samples} what="contoh"
        rowTestId={(s) => `ocr-sample-${s.id}`} onRowClick={setEdit} activeKey={edit?.id} filtered={!!srch.q.trim()} onReset={() => srch.setQ("")} footer={srch.pager}
        actions={(s) => (
          <>
            <Button kecil icon={Pencil} testId={`ocr-sample-edit-${s.id}`} onClick={() => setEdit(s)}>Jawaban</Button>
            <Button jenis="teks" kecil icon={Trash2} testId={`ocr-sample-delete-${s.id}`} onClick={() => remove(s)}>Hapus</Button>
          </>
        )}
        empty={srch.q.trim() ? null : <span data-testid="ocr-samples-empty">Belum ada contoh di PT ini. Buka kedatangan yang sudah dicek, lalu pilih “Jadikan sample uji”.</span>} />
      <DetailPopup open={hasil && !!run} onClose={() => setHasil(false)} title="Hasil uji ketepatan baca" testId="ocr-run" maxWidth="max-w-3xl">
        {run ? <GrnOcrRunReport run={run} /> : null}
      </DetailPopup>
      {edit && <GrnOcrSampleEditor sample={edit} onClose={() => setEdit(null)} onSaved={(s) => { setSamples((xs) => xs.map((x) => (x.id === s.id ? s : x))); setEdit(null); }} />}
    </div>
  );
}
