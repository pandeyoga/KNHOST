/**
 * ExportMenu — FIX-4 (audit WMS-RFID 9 Nov · K-B4-07 · K-B3b-04 · EXP-01/02/03) — SATU tombol baku "Unduh ▾"
 * untuk setiap daftar: **Excel (.xlsx) bawaan + CSV**, lewat mesin Pusat Export (bukan CSV buatan tiap layar).
 *
 * Aturan yang dijamin (Standar UI Gudang v1 — `docs/KN_37_STANDAR_UI_GUDANG.md` §6):
 *  1. Isi berkas = saringan & cari yang sedang aktif + cakupan pengguna (PT, lokasi kerja / bilah "Lokasi: … ▾"
 *     lewat header `X-Location-Scope` yang sudah dipasang apiClient). Izin isi tetap dari modul sumber (server).
 *  2. ≤ 50.000 baris → berkas langsung terunduh; lebih → job latar Pusat Export + notifikasi (tidak dipotong diam-diam).
 *  3. Berkas XLSX punya lembar "Ringkasan": dataset, saringan, lokasi, PT, pengguna, waktu, jumlah baris.
 *  4. Gagal = bilah `ErrorNotice` yang menempel (keputusan pemilik P5), bukan toast.
 *  5. Daftar lama yang sudah punya CSV kolom-layar (`legacyCsv`, INV-UI-07) memakai itu untuk butir CSV — satu menu,
 *     dua format, tanpa varian tombol kedua.
 *
 * Props: dataset · label (kata benda, mis. "kedatangan") · scope ("work"|"active"|"all") · filters · search
 * (teks) · sort · dateRange · entityId · locationView · columns · screenFilter (saringan layar milik server) · legacyCsv (fungsi) · disabled · testId ·
 * legacyXlsx (G5-D; Excel berkolom layar untuk daftar yang barisnya dihitung server dan tidak punya dataset) ·
 * unsupported (teks alasan: saringan layar yang belum bisa diikuti berkas server → butir Excel/CSV server dinonaktifkan
 * dengan alasan tertulis, bukan diam-diam mengunduh data yang lebih luas dari layar) ·
 * sumber (G5-A) = { url: (format) => alamat GET, formats: [{ key, label, hint }] } untuk layar yang berkasnya disusun
 * endpoint-nya sendiri (mis. Dasbor Penjualan: Excel dan PDF). Izin unduh dijaga pemanggil dan server.
 */
import { useRef, useState } from "react";
import { ChevronDown, Download, FileSpreadsheet, FileText, Loader2 } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { canCurrent } from "../config/roles";
import { useEscapeClose } from "../utils/escapeLayers";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import ErrorNotice from "./ErrorNotice";
import OkNotice from "./OkNotice";
import { notifySuccess } from "../utils/feedback";
import { apiErrorText } from "../utils/apiError";
import { EXPORT_FORMATS, buildExportSpec, exportFileName, fileNameFromDisposition } from "../utils/exportSpec";

/** Isi Blob sebagai teks (Blob.text bila ada; FileReader untuk peramban/jsdom lama). */
function blobText(b) {
  if (typeof b?.text === "function") return b.text();
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result || ""));
    r.onerror = reject;
    r.readAsText(b);
  });
}

/** Galat `responseType: blob` → teks: badan JSON server dibaca dulu supaya pesannya tidak hilang. */
export async function blobErrorText(e, bawaan = "Gagal menyiapkan berkas unduhan.") {
  const data = e?.response?.data;
  if (data && typeof Blob !== "undefined" && data instanceof Blob) {
    try {
      const parsed = JSON.parse(await blobText(data));
      return apiErrorText({ ...e, response: { ...e.response, data: parsed } }, bawaan);
    } catch { /* bukan JSON */ }
  }
  return apiErrorText(e, bawaan);
}

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** G5-D — tabel yang sudah ada di layar (`tabelExcel`) → berkas Excel dari server; untuk daftar tanpa dataset Pusat Export. */
export async function unduhTabel(label, tabel) {
  const res = await axios.post(`${API}/export-center/tabel`, { label, ...tabel }, { responseType: "blob" });
  saveBlob(res.data, fileNameFromDisposition(res.headers?.["content-disposition"]) || exportFileName(label, "xlsx"));
}

export default function ExportMenu({
  dataset, label = "data", scope = "active", filters, search, sort, dateRange, entityId, locationView = false,
  columns, legacyCsv = null, legacyXlsx = null, menyiapkan = "", disabled = false, testId = "export", className = "", unsupported = "", requires = null, screenFilter = "", sumber = null,
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const lastRef = useRef(null);
  // `requires` = [modul, aksi] izin LIHAT dataset sumber bila berbeda dari izin layar (mis. retur antar-PT →
  // interco_finance.view) — tombol tidak ditawarkan kepada yang pasti ditolak server.
  const server = !!sumber || (!!dataset && canCurrent("data_export", "export") && (!requires || canCurrent(requires[0], requires[1])));

  const excelLayar = !server && !!legacyXlsx && canCurrent("data_export", "export");   // G5-D — Excel dari baris layar

  // Esc dan tombol Kembali di HP menutup lapisan TERATAS saja (INV-UI-10) — menu ini di dalam pop-up tidak ikut menutup pop-up-nya.
  useEscapeClose(open, () => setOpen(false));

  if (!server && !legacyCsv) return null;

  const options = sumber ? sumber.formats : EXPORT_FORMATS.filter((f) => (f.key === "xlsx" ? (server || excelLayar) : (server || legacyCsv)));

  async function run(format) {
    setOpen(false);
    setError("");
    setNotice("");
    lastRef.current = format;
    if (format === "csv" && legacyCsv) { await legacyCsv(); return; }
    if (format === "xlsx" && excelLayar) { await legacyXlsx(); return; }
    setBusy(format);
    try {
      const body = buildExportSpec({ dataset, format, label, scope, filters, search, sort, dateRange, entityId, locationView, columns, screenFilter });
      const res = sumber ? await axios.get(sumber.url(format), { responseType: "blob" })
        : await axios.post(`${API}/export-center/quick`, body, { responseType: "blob" });
      if (res.status === 202) {
        const info = JSON.parse(await blobText(res.data));
        setNotice(info.message || "Ekspor besar diproses di latar — unduh di Pusat Export, tab Riwayat unduhan.");
        return;
      }
      const name = fileNameFromDisposition(res.headers?.["content-disposition"]) || exportFileName(label, format);
      saveBlob(res.data, name);
      const rows = res.headers?.["x-export-rows"];
      notifySuccess(`${rows ? `${Number(rows).toLocaleString("id-ID")} baris` : "Berkas"} diunduh`,
        format === "pdf" ? "PDF berkop PT." : format === "xlsx" ? "Excel — lembar Ringkasan memuat saringan & cakupan." : "CSV titik-koma untuk Excel Indonesia.");
    } catch (e) {
      setError(await blobErrorText(e));
    } finally {
      setBusy("");
    }
  }

  const single = options.length === 1;
  const kolomLayar = (key) => (key === "csv" ? !!legacyCsv : excelLayar);
  const blocked = (key) => !!unsupported && !kolomLayar(key);
  const tombol = (
    <button
      type="button"
      className="secondary-button btn-sm"
      data-testid={`${testId}-button`}
      disabled={disabled || !!busy || (single && blocked(options[0].key))}
      aria-haspopup={single ? undefined : "menu"}
      aria-expanded={single ? undefined : open}
      title={single && blocked(options[0].key) ? unsupported : `Unduh ${label} — mengikuti saringan, pencarian & cakupan lokasi/PT yang aktif`}
      onClick={single ? () => run(options[0].key) : undefined}
    >
      {busy || menyiapkan ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}
      {busy || menyiapkan ? menyiapkan || "Menyiapkan…" : single ? `Unduh ${options[0].key === "csv" ? "CSV" : "Excel"}` : "Unduh"}
      {!single && !busy && !menyiapkan && <ChevronDown size={14} />}
    </button>
  );
  return (
    <div className={`kn-export ${className}`} data-testid={testId}>
      {/* Menunya digambar di atas halaman (portal), bukan di dalam kartu tabel: kartu memotong apa pun yang keluar dari tepinya. */}
      {single ? tombol : (
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>{tombol}</PopoverTrigger>
          <PopoverContent align="end" collisionPadding={12} className="kn-export-menu w-[320px] max-w-[calc(100vw-24px)] p-1" role="menu" aria-label={`Unduh ${label}`}
            data-testid={`${testId}-menu`}>
            {options.map((f) => (
              <button key={f.key} type="button" role="menuitem" className="kn-export-item"
                data-testid={`${testId}-${f.key}`} onClick={() => run(f.key)} disabled={blocked(f.key)}
                aria-disabled={blocked(f.key) || undefined}>
                {f.key === "xlsx" ? <FileSpreadsheet size={16} className="shrink-0" /> : <FileText size={16} className="shrink-0" />}
                <span><b>{f.label}</b><small>{blocked(f.key) ? unsupported
                  : kolomLayar(f.key) ? "Kolom persis seperti tabel (pilih halaman ini / semua)." : f.hint}</small></span>
              </button>
            ))}
          </PopoverContent>
        </Popover>
      )}
      {notice && <div className="kn-export-notice"><OkNotice message={notice} onDismiss={() => setNotice("")} testId={`${testId}-job`} /></div>}
      {error && (
        <div className="kn-export-notice">
          <ErrorNotice message={error} onRetry={() => run(lastRef.current || "xlsx")} onDismiss={() => setError("")} testId={`${testId}-error`} />
        </div>
      )}
    </div>
  );
}
