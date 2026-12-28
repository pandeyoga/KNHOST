/**
 * PaginationBar — SATU-SATUNYA pager aplikasi (FIX-8: `KNPager`, `PagedRows`, `usePagedRows` kini merender komponen
 * ini; dulu tiga gaya pager) — kontrol paginasi reusable (P2) + **Unduh CSV** (P6).
 * Satu baris (rancangan Des 2026): "1–20 dari 95 pesanan" di kiri; di kanan Unduh (bila ada), pilihan
 * "20 per halaman" (KNSelect, `${testId}-sizes`), ‹ "Halaman 1 dari 5" ›.
 *
 * Props:
 *  - page, pageSize, total, hasMore, loading
 *  - onPrev, onNext, onPageSize (opsional)
 *  - testId  (prefix data-testid, default "pager")
 *  - pageSizeOptions (default [20, 50, 100])
 *  - label   (kata benda entitas, mis. "roll", "order")
 *  - catatan (opsional) kalimat pendek di sebelah jumlahnya, mis. "3 dipilih, 2 di halaman lain"
 *  - exportConfig (opsional → memunculkan tombol Unduh CSV):
 *      {
 *        columns:  [{ key, header, type?, get? }]   // lihat utils/csvExport.js
 *        rows:     baris HALAMAN AKTIF (yang sedang dilihat)
 *        fetchAll: async ({onProgress, isCancelled}) => semua baris hasil filter
 *        filename: dasar nama berkas, mis. "retur-jual"
 *      }
 *  - exportSpec (FIX-4, Standar UI Gudang v1 · K-B4-07) → tombol baku "Unduh ▾" (`ExportMenu`): Excel (.xlsx,
 *      bawaan) lewat Pusat Export + CSV. Isinya props ExportMenu: { dataset, label, scope, filters, search, sort, … }.
 *      Bila `exportConfig` juga ada, butir CSV memakai CSV kolom-layar di atas (INV-UI-07) — satu menu, dua format.
 *      G5-D: `exportSpec={{ tabel: true }}` = daftar yang barisnya dihitung server dan tidak punya dataset (papan stok,
 *      margin, daftar harga) — Excel-nya disusun dari kolom dan baris `exportConfig` yang sama dengan CSV-nya.
 *
 * KENAPA UNDUH DIPASANG DI SINI, BUKAN DI 12 LAYAR (FASE P6)
 * =========================================================
 * Komponen ini sudah menjadi satu-satunya kontrol halaman di seluruh aplikasi, jadi ia
 * adalah satu-satunya tempat yang **pasti** ada di setiap daftar berhalaman. Menaruh
 * tombol Unduh di sini berarti: satu perilaku, satu bentuk dialog, satu format berkas —
 * dan daftar berhalaman BERIKUTNYA ikut kebagian tanpa ada yang perlu ingat. Bila tiap
 * layar membuat tombolnya sendiri, dalam beberapa sesi akan ada 12 varian yang berbeda
 * soal cakupan, nama berkas, dan pemisah kolom.
 *
 * TIGA KEPUTUSAN YANG SENGAJA DIAMBIL DI SINI
 * -------------------------------------------
 *  1. **Pengguna yang memilih cakupan** (keputusan pemilik): "Halaman ini" atau "Semua
 *     hasil filter", lewat `askChoice()` — standar dialog yang sama dengan FASE P5.
 *  2. **Dialognya DILEWATI bila kedua pilihan identik.** Saat seluruh hasil filter sudah
 *     tampil di satu halaman, "Halaman ini" == "Semua hasil filter". Menanyakannya tetap
 *     hanya menambah satu klik untuk pertanyaan yang tidak punya dua jawaban.
 *  3. **Gagal = bilah yang MENEMPEL, bukan toast** (`ErrorNotice`, keputusan pemilik P5).
 *     Bilahnya dirender oleh komponen ini sendiri supaya tidak ada layar yang bisa
 *     "lupa" menyediakan tempat galat dan membuat kegagalan unduh jadi senyap.
 */
import { useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Download, Loader2 } from "lucide-react";
import ErrorNotice from "./ErrorNotice";
import KNSelect from "./KNSelect";
import { askChoice } from "../services/confirmService";
import { notifySuccess } from "../utils/feedback";
import { buildCsv, csvFilename, downloadCsv, tabelExcel } from "../utils/csvExport";
import ExportMenu, { blobErrorText, unduhTabel } from "./ExportMenu";

/** Hasil `usePagedList` → prop pager: `<PaginationBar {...propHalaman(h)} label="pesanan" testId="…" />`. */
export const propHalaman = (h) => ({
  page: h.page, pageSize: h.pageSize, total: h.total, hasMore: h.hasMore, loading: h.loading,
  onPrev: h.prev, onNext: h.next, onPageSize: h.setPageSize,
});

export default function PaginationBar({
  page = 1,
  pageSize = 20,
  total = 0,
  hasMore = false,
  loading = false,
  onPrev,
  onNext,
  onPageSize,
  onFirst,
  onLast,
  testId = "pager",
  pageSizeOptions = [20, 50, 100],
  label = "data",
  catatan = "",
  exportConfig = null,
  exportSpec = null,
}) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  // UAT 24 Okt (audit UI tahap 2) — G0-19: ukuran halaman aktif di luar `pageSizeOptions` (mis. 25 di Inspeksi)
  // dulu membuat tak satu pun pilihan "Per halaman" aktif. Ukuran aktif kini selalu ikut di daftar (unik, urut).
  const sizeOptions = [...new Set([...pageSizeOptions, Number(pageSize)].filter((n) => Number.isFinite(n) && n > 0))]
    .sort((x, y) => x - y);
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);

  const [exporting, setExporting] = useState(false);
  const [progress, setProgress] = useState(null);   // {done,total} saat menarik semua
  const [exportError, setExportError] = useState("");
  const cancelRef = useRef(false);
  const formatRef = useRef("csv");   // "Coba lagi" mengulang format yang tadi gagal

  const rowsOnPage = exportConfig?.rows || [];
  // "Semua hasil filter" hanya berbeda bila memang ada baris di luar halaman ini.
  const allDiffersFromPage =
    typeof exportConfig?.fetchAll === "function" && total > rowsOnPage.length;

  async function handleExport(format = "csv") {
    const excel = format === "xlsx";
    if (!exportConfig || exporting) return;
    formatRef.current = format;
    const { columns, fetchAll, filename } = exportConfig;
    setExportError("");

    let scope = "page";
    if (allDiffersFromPage) {
      const pilihan = await askChoice({
        title: `Unduh ${label} sebagai ${excel ? "Excel" : "CSV"}`,
        message: "Pilih seberapa banyak yang ikut diunduh. Filter dan pencarian yang "
          + "sedang aktif tetap dipakai untuk keduanya.",
        choices: [
          {
            key: "page",
            label: `Halaman ini — ${rowsOnPage.length} baris`,
            description: `Hanya yang terlihat sekarang (halaman ${page} dari ${totalPages}).`,
          },
          {
            key: "all",
            label: `Semua hasil filter — ${total} baris`,
            description: "Seluruh baris yang lolos filter & pencarian, dari semua halaman.",
          },
        ],
      });
      if (!pilihan) return;              // null = pengguna menutup dialog
      scope = pilihan;
    }

    setExporting(true);
    cancelRef.current = false;
    try {
      let rows = rowsOnPage;
      if (scope === "all") {
        setProgress({ done: 0, total });
        rows = await fetchAll({
          onProgress: (done, grandTotal) => setProgress({ done, total: grandTotal }),
          isCancelled: () => cancelRef.current,
        });
      }
      if (excel) await unduhTabel(filename || label, tabelExcel(rows, columns));
      else downloadCsv(csvFilename(filename || label, scope), buildCsv(rows, columns));
      notifySuccess(
        `${rows.length} baris diunduh`,
        excel ? "Berkas Excel siap dibuka." : "Berkas CSV siap dibuka di Excel (pemisah titik-koma).",
      );
    } catch (e) {
      setExportError(await blobErrorText(e, `Gagal menyiapkan berkas ${excel ? "Excel" : "CSV"}.`));
    } finally {
      setExporting(false);
      setProgress(null);
    }
  }

  return (
    <>
      {/* FIX-4 (Standar UI Gudang v1 §4) — pager memakai kelas baku `kn-pager*` (huruf ≥ 12 px, warna token, tombol
          ≥ 24 px) — dulu 10,5–11,5 px dengan hex lepas. Testid lama dipertahankan. */}
      <div data-testid={`${testId}-bar`} className="kn-pager">
        {/* FIX-8 (B1b UI-50 · LST-06) — selama memuat pertama (total belum datang) pager menulis "Memuat …", BUKAN
            "Tidak ada …" (dulu Lot & Silsilah "Tidak ada lot" sebelum data tiba). */}
        <span data-testid={`${testId}-info`} className="kn-pager-info" data-loading={loading && total === 0 ? "1" : undefined}>
          {total === 0 && loading ? `Memuat ${label}…` : total === 0 ? `Tidak ada ${label}` : (
            <><span className="sr-only">Menampilkan </span>{from}–{to} dari {total} {label}</>
          )}
        </span>
        {catatan && <span data-testid={`${testId}-catatan`} className="kn-pager-info mr-auto font-semibold text-kn-action" role="status">{catatan}</span>}

        <div className="kn-pager-tools">
          {exportSpec ? (
            <ExportMenu {...exportSpec} label={exportSpec.label || label} testId={`${testId}-export`}
              disabled={loading || exporting || total === 0}
              legacyCsv={exportConfig ? () => handleExport("csv") : null}
              legacyXlsx={exportConfig && exportSpec.tabel ? () => handleExport("xlsx") : null}
              menyiapkan={!exporting ? "" : progress ? `Menyiapkan ${progress.done}/${progress.total}…` : "Menyiapkan…"} />
          ) : exportConfig && (
            <button
              type="button"
              data-testid={`${testId}-export`}
              onClick={() => handleExport("csv")}
              disabled={loading || exporting || total === 0}
              title={`Unduh ${label} sebagai berkas CSV (mengikuti filter & pencarian aktif)`}
              className="secondary-button btn-sm"
            >
              {exporting
                ? <><Loader2 size={14} className="animate-spin" />
                    {progress
                      ? `Menyiapkan ${progress.done}/${progress.total}…`
                      : "Menyiapkan…"}</>
                : <><Download size={14} /> Unduh CSV</>}
            </button>
          )}

          {onPageSize && (
            <KNSelect data-testid={`${testId}-sizes`} aria-label="Jumlah baris per halaman" className="field kn-pager-size"
              value={String(pageSize)} disabled={loading} onValueChange={(v) => onPageSize(Number(v))}
              options={sizeOptions.map((n) => ({ value: String(n), label: `${n} per halaman` }))} />
          )}

          <div className="flex items-center gap-1">
            {onFirst && (
              <button
                type="button"
                data-testid={`${testId}-first`}
                onClick={onFirst}
                disabled={page <= 1 || loading}
                title="Halaman pertama"
                aria-label="Halaman pertama"
                className="kn-pager-btn"
              >
                <ChevronsLeft size={16} />
              </button>
            )}
            <button
              type="button"
              data-testid={`${testId}-prev`}
              onClick={onPrev}
              disabled={page <= 1 || loading}
              title="Halaman sebelumnya"
              aria-label="Halaman sebelumnya"
              className="kn-pager-btn"
            >
              <ChevronLeft size={16} />
            </button>
            <span data-testid={`${testId}-page`} className="kn-pager-info px-1">
              Halaman {page} dari {totalPages}
            </span>
            <button
              type="button"
              data-testid={`${testId}-next`}
              onClick={onNext}
              disabled={!hasMore || loading}
              title="Halaman berikutnya"
              aria-label="Halaman berikutnya"
              className="kn-pager-btn"
            >
              <ChevronRight size={16} />
            </button>
            {onLast && (
              <button
                type="button"
                data-testid={`${testId}-last`}
                onClick={onLast}
                disabled={page >= totalPages || loading}
                title="Halaman terakhir"
                aria-label="Halaman terakhir"
                className="kn-pager-btn"
              >
                <ChevronsRight size={16} />
              </button>
            )}
          </div>
        </div>
      </div>

      {exportError && (
        <div className="mt-2">
          <ErrorNotice
            message={exportError}
            onRetry={() => handleExport(formatRef.current)}
            onDismiss={() => setExportError("")}
            testId={`${testId}-export-error`}
          />
        </div>
      )}
    </>
  );
}
