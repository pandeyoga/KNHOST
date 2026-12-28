/**
 * ClientDatasetImportView — L01 LN-011 · Pengaturan › Sistem › Impor Data Awal: artikel, tahap, jenis kain, pemasok dan warnanya.
 *
 * G7-L6 — tiga langkah yang selalu tampak: pilih file → cek → terapkan. Datanya (artikel, SKU, peta warna pemasok) dipakai
 * bersama semua PT, dan itu ditulis di langkah pertama dan di pertanyaan sebelum menerapkan. File selalu dicek dulu tanpa
 * mengubah data; hasil impor bisa dibatalkan dari riwayat (termasuk impor yang gagal di tengah).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, FileUp, RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { Kotak } from "../../../components/Kotak";
import { invalidateDomainEnums } from "../../../hooks/useDomainEnums";
import useListSearch from "../../../hooks/useListSearch";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { stripInternalCodes } from "../../../utils/cleanText";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import Rincian from "../Rincian";
import AddFabricTypeInline from "./AddFabricTypeInline";

const ST = { ok: ["Akan diubah", "info"], same: ["Sudah sama", "neutral"], error: ["Ditolak", "danger"] };
const BST = { dry_run: ["Belum diterapkan", "warning"], committed: ["Diterapkan", "success"], rolled_back: ["Dibatalkan", "neutral"], committing: ["Sedang diterapkan", "info"],
  rolling_back: ["Sedang dibatalkan", "info"], failed: ["Gagal di tengah", "danger"] };
const NAMA_NILAI = { tahap: "Tahap bahan", jenis_kain: "Jenis kain", supplier: "Pemasok" };
export const BERLAKU = "Artikel, SKU, dan peta warna pemasok dipakai bersama semua PT, jadi impor ini berlaku untuk semua PT.";
const Lencana = ({ peta, k }) => <StatusBadge tone={(peta[k] || [])[1] || "neutral"} label={(peta[k] || [])[0] || "Tidak dikenal"} />;
const teks = (t) => stripInternalCodes(String(t || "")).replace(/\s*\(keputusan owner\)/gi, "").replace(/\s+—\s+/g, ", ").replace(/\bsupplier\b/g, "pemasok").replace(/\bdi master\b/g, "di data induk");
const isiBaris = (r) => [r.input?.sku || r.input?.kode_artikel || r.input?.nama_artikel, r.input?.warna_internal].filter(Boolean).join(", ");

function Langkah({ no, judul, aktif, selesai, children }) {
  return (
    <section className="grid grid-cols-[28px_1fr] gap-x-3" data-testid={`cds-langkah-${no}`} aria-current={aktif ? "step" : undefined}>
      <span className={`grid h-7 w-7 place-items-center rounded-full text-fs-13 font-bold ${aktif ? "bg-[var(--kn-action)] text-white" : selesai ? "bg-kn-neutral-soft text-kn-success-text" : "bg-kn-neutral-soft text-kn-text-2"}`}>{no}</span>
      <div className="min-w-0 pb-6">
        <h3 className={`mb-2 mt-0.5 text-fs-14 font-bold ${aktif || selesai ? "" : "text-kn-text-2"}`}>{judul}</h3>
        {children}
      </div>
    </section>
  );
}

export default function ClientDatasetImportView() {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [cur, setCur] = useState(null);
  const [batches, setBatches] = useState([]);
  const [bErr, setBErr] = useState("");
  const [bLoad, setBLoad] = useState(true);
  const [filter, setFilter] = useState("");
  const [buka, setBuka] = useState(null);

  const loadBatches = useCallback(async () => {
    try { const { data } = await axios.get(`${API}/client-dataset/batches`); setBatches(Array.isArray(data) ? data : []); setBErr(""); }
    catch (e) { setBErr(apiErrorText(e, "Riwayat impor tidak bisa dimuat.")); }
    finally { setBLoad(false); }
  }, []);
  useEffect(() => { loadBatches(); }, [loadBatches]);

  const jalankan = async (nama, fn, gagal) => {
    setBusy(nama); setErr(""); setMsg("");
    try { await fn(); } catch (e) { setErr(apiErrorText(e, gagal)); } finally { setBusy(""); }
  };
  const ambil = async (id) => { const { data } = await axios.get(`${API}/client-dataset/batches/${id}`); setCur(data); setFilter(""); };
  const download = () => jalankan("contoh", async () => {
    const { data } = await axios.get(`${API}/client-dataset/template`, { responseType: "blob" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(data); a.download = "contoh_impor_data_awal.csv"; a.click();
  }, "File contoh gagal diunduh.");
  const upload = () => jalankan("cek", async () => {
    const fd = new FormData(); fd.append("file", file);
    const { data } = await axios.post(`${API}/client-dataset/upload`, fd);
    setCur(data); setFilter(""); loadBatches();
  }, "File tidak bisa dibaca.");
  const terapkan = async () => {
    const s = cur.report.summary;
    if (!(await askConfirm({ title: `Terapkan ${formatQty(s.ok)} baris?`, confirmLabel: "Terapkan", testId: "client-dataset-commit-confirm",
      message: `${BERLAKU} ${s.error ? `${formatQty(s.error)} baris yang ditolak tidak ikut. ` : ""}Hasilnya bisa dibatalkan dari riwayat impor.` }))) return;
    jalankan("terapkan", async () => {
      await axios.post(`${API}/client-dataset/batches/${cur.id}/commit`);
      setMsg(`${cur.filename} diterapkan: ${formatQty(s.ok)} baris diubah untuk semua PT.`);
      setCur(null); setFile(null);
    }, "Impor gagal diterapkan.").then(loadBatches);
  };
  const batalkan = async (b) => {
    if (!(await askConfirm({ title: "Batalkan impor ini?", message: `Nilai sebelum impor ${b.filename} dipulihkan untuk semua PT.`, confirmLabel: "Batalkan impor", danger: true, testId: "client-dataset-rollback-confirm" }))) return;
    jalankan(b.id, async () => {
      const { data } = await axios.post(`${API}/client-dataset/batches/${b.id}/rollback`);
      const lewat = data?.identitas_dilewati?.length || 0;
      setBuka(null); setMsg(`Impor ${b.filename} dibatalkan.${lewat ? ` ${lewat} artikel yang kodenya sudah diganti tidak ikut dipulihkan sepenuhnya.` : ""}`);
    }, "Impor gagal dibatalkan.").then(loadBatches);
  };

  const rep = cur?.report;
  const s = rep?.summary;
  const semua = useMemo(() => rep?.rows || [], [rep]);
  const rows = useMemo(() => semua.filter((r) => !filter || r.status === filter), [semua, filter]);
  const srch = useListSearch(rows, (r) => [isiBaris(r), ...(r.errors || []), ...(r.changes || [])], { testId: "cds-rows", pageSize: 25 });
  const asing = Object.entries(rep?.unknown_values || {}).filter(([, v]) => Object.keys(v || {}).length);
  const pilih = (k) => setFilter((f) => (f === k ? "" : k));
  const bisaBatal = (b) => ["committed", "failed"].includes(b.status);
  const aksiRiwayat = (b, di = "") => (b.status === "dry_run"
    ? <Button kecil={!di} testId={`cds-open-${b.id}${di}`} disabled={!!busy} onClick={() => { setBuka(null); jalankan("buka", () => ambil(b.id), "Impor tidak bisa dibuka."); }}>Lanjutkan</Button>
    : bisaBatal(b) ? <Button kecil={!di} jenis={di ? "bahaya" : "teks"} icon={RotateCcw} testId={`cds-rollback-${b.id}${di}`} disabled={!!busy} onClick={() => batalkan(b)}>Batalkan</Button> : null);

  return (
    <div data-testid="client-dataset-import">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="cds-notice" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="cds-error" />

      <Kotak className="mb-3" kelasIsi="pt-4">
      <Langkah no={1} judul="Pilih file" aktif={!rep} selesai={!!rep}>
        <p className="mb-2 text-fs-14" data-testid="cds-berlaku">{BERLAKU}</p>
        <div className="flex flex-wrap items-center gap-2">
          {/* Audit UI 103 — tombol file bawaan peramban berbahasa Inggris disembunyikan; label memicu pemilih yang sama. */}
          <label className="secondary-button cursor-pointer" data-testid="cds-file-label">
            <FileUp size={16} aria-hidden="true" /> {file ? "Ganti file" : "Pilih file CSV atau Excel"}
            <input type="file" accept=".csv,.xlsx" onChange={(e) => { setFile(e.target.files?.[0] || null); setCur(null); setErr(""); }} data-testid="cds-file" className="sr-only" />
          </label>
          {file ? <span className="max-w-[260px] truncate text-fs-14" title={file.name} data-testid="cds-file-name">{file.name}</span> : null}
          <Button jenis={rep ? "biasa" : "utama"} testId="cds-upload" sibuk={busy === "cek"} disabled={!file || !!busy} onClick={upload}>Cek file</Button>
          <Button jenis="teks" icon={Download} testId="cds-template" sibuk={busy === "contoh"} onClick={download}>Unduh file contoh</Button>
        </div>
        <p className="mt-2 text-fs-13 text-kn-text-2">Memperbarui artikel dan SKU yang sudah ada saja. Yang belum terdaftar tidak dibuat, tetapi dilaporkan di langkah berikutnya.</p>
      </Langkah>

      <Langkah no={2} judul={rep ? `Cek hasil ${cur.filename}` : "Cek hasil"} aktif={!!rep && !s.ok} selesai={!!rep && !!s.ok}>
        {!rep ? <p className="text-fs-13 text-kn-text-2">Isi file diperiksa dulu tanpa mengubah data.</p> : (
          <div data-testid="cds-report">
            <MetricRow testId="cds-summary" items={[
              { testId: "cds-filter-ok", label: "Akan diubah", value: formatQty(s.ok), hint: `${formatQty(s.templates)} artikel, ${formatQty(s.products)} SKU, ${formatQty(s.supplier_items)} warna pemasok`, active: filter === "ok", onClick: () => pilih("ok") },
              { testId: "cds-filter-error", label: "Ditolak", value: formatQty(s.error), tone: s.error ? "var(--kn-danger-text)" : undefined, active: filter === "error", onClick: () => pilih("error") },
              { testId: "cds-filter-same", label: "Sudah sama", value: formatQty(s.same), active: filter === "same", onClick: () => pilih("same") },
            ]} />
            {asing.length ? (
              <div className="mb-3 grid gap-2 rounded-lg bg-kn-warning-soft p-3 text-fs-14" data-testid="cds-unknown">
                <p className="font-bold">Isi yang belum terdaftar. Daftarkan dulu, atau perbaiki filenya.</p>
                {asing.map(([k, v]) => (
                  <div key={k} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-semibold">{NAMA_NILAI[k] || k}:</span>
                    {Object.entries(v).map(([n, c]) => (
                      <span key={n} className="inline-flex flex-wrap items-center gap-1">{n} ({formatQty(c)} baris)
                        {k === "jenis_kain" && cur.status === "dry_run" ? <AddFabricTypeInline value={n} onError={setErr} onAdded={async () => { invalidateDomainEnums(); await ambil(cur.id); loadBatches(); }} /> : null}
                      </span>
                    ))}
                  </div>
                ))}
              </div>
            ) : null}
            <ListToolbar testId="cds-rows-bilah" count={`${formatQty(srch.shown.length)} dari ${formatQty(s.rows)} baris`}>
              <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari artikel, SKU, atau alasan" testId="cds-rows-search" />
              <FilterSelect testId="cds-rows-status" ariaLabel="Hasil cek" value={filter} onChange={setFilter} options={[{ key: "", label: "Semua baris" }, ...Object.entries(ST).map(([key, v]) => ({ key, label: v[0], count: s[key] }))]} />
            </ListToolbar>
            <ResponsiveTable testId="cds-rows" rows={srch.pageRows} rowKey="line" footer={srch.pager} what="baris" rowTestId={(r) => `cds-row-${r.line}`}
              filtered={!!(srch.q.trim() || filter)} onReset={() => { srch.setQ(""); setFilter(""); }} columns={[
                { key: "line", header: "Baris", align: "right", mobile: "subtitle", render: (r) => `Baris ${r.line}` },
                { key: "isi", header: "Artikel atau SKU", mobile: "title", wrap: true, render: (r) => <span className="font-semibold">{isiBaris(r) || "Kosong"}</span> },
                { key: "status", header: "Hasil cek", mobile: "badge", render: (r) => <Lencana peta={ST} k={r.status} /> },
                { key: "ket", header: "Perubahan atau alasan", mobile: "field", wrap: true, render: (r) => [...(r.errors || []), ...(r.changes || []), ...(r.warnings || [])].map((t, i) => <span key={i} className="block">{teks(t)}</span>) },
              ]} />
          </div>
        )}
      </Langkah>

      <Langkah no={3} judul="Terapkan" aktif={!!rep && !!s.ok}>
        {rep ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button jenis="utama" testId="cds-commit" sibuk={busy === "terapkan"} disabled={!!busy || !s.ok} onClick={terapkan}>{s.ok ? `Terapkan ${formatQty(s.ok)} baris` : "Terapkan"}</Button>
            <span className="text-fs-13 text-kn-text-2">{!s.ok ? "Tidak ada baris yang bisa diubah." : s.error ? `${formatQty(s.error)} baris yang ditolak tidak ikut.` : "Bisa dibatalkan dari riwayat impor."}</span>
          </div>
        ) : <p className="text-fs-13 text-kn-text-2">Data baru berubah sesudah Anda menekan Terapkan. Hasilnya bisa dibatalkan.</p>}
      </Langkah>
      </Kotak>

      <ListToolbar judul="Riwayat impor" count={bLoad ? "" : `${formatQty(batches.length)} impor`} />
      <ResponsiveTable testId="cds-batches" rows={batches} loading={bLoad} error={bErr} onRetry={loadBatches} what="impor" rowTestId={(b) => `cds-batch-${b.id}`} onRowClick={setBuka} activeKey={buka?.id}
        actions={(b) => aksiRiwayat(b)} empty="Belum ada impor. Mulai dari langkah 1 di atas." columns={[
          { key: "created_at", header: "Waktu", mobile: "subtitle", render: (b) => formatDateTime(b.created_at) },
          { key: "filename", header: "File", mobile: "title", wrap: true, render: (b) => <span className="font-semibold">{b.filename}</span> },
          { key: "created_by", header: "Oleh", mobile: "field" },
          { key: "ok", header: "Diubah", align: "right", mobile: "field", render: (b) => formatQty(b.summary?.ok ?? 0) },
          { key: "error", header: "Ditolak", align: "right", mobile: "field", render: (b) => formatQty(b.summary?.error ?? 0) },
          { key: "status", header: "Keadaan", mobile: "badge", render: (b) => <Lencana peta={BST} k={b.status} /> },
        ]} />
      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.filename || ""} testId="cds-rincian" maxWidth="max-w-lg" badges={buka ? <Lencana peta={BST} k={buka.status} /> : null}
        footer={buka ? aksiRiwayat(buka, "-rincian") : null}>
        {buka ? <Rincian isi={[["Dicek", [formatDateTime(buka.created_at), buka.created_by].filter(Boolean).join(", ")],
          buka.committed_at ? ["Diterapkan", [formatDateTime(buka.committed_at), buka.committed_by].filter(Boolean).join(", ")] : null,
          buka.rolled_back_at ? ["Dibatalkan", [formatDateTime(buka.rolled_back_at), buka.rolled_back_by].filter(Boolean).join(", ")] : null,
          ["Isi", `${formatQty(buka.summary?.rows ?? 0)} baris: ${formatQty(buka.summary?.ok ?? 0)} diubah, ${formatQty(buka.summary?.same ?? 0)} sudah sama, ${formatQty(buka.summary?.error ?? 0)} ditolak`],
          ["Yang diubah", `${formatQty(buka.summary?.templates ?? 0)} artikel, ${formatQty(buka.summary?.products ?? 0)} SKU, ${formatQty(buka.summary?.supplier_items ?? 0)} warna pemasok`]]} /> : null}
      </DetailPopup>
    </div>
  );
}
