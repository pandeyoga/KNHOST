/**
 * tabelUang (G7-L4) — bagian kecil yang sama untuk semua daftar uang (piutang, hutang, kas & bank).
 *
 *  · `angka(v)`        rupiah tanpa "Rp" (satuannya sudah di kepala kolom), nol = "–", nominal tersamar tetap "••••".
 *  · `<Angka v nada />` angka itu di sel tabel; `nada` = "bahaya" | "perhatian" | "beres" | "redup".
 *  · `useHalaman(rows)` pembagian halaman untuk daftar yang datanya sudah termuat utuh → prop `PaginationBar`.
 *  · `<KakiTotal label butir />` jumlah baris yang tampil, satu baris di bawah tabel (di HP turun baris).
 */
import { useEffect, useMemo, useState } from "react";
import { formatCurrency, isMasked } from "../../utils/formatters";

export const angka = (v) => {
  if (isMasked(v)) return "••••";
  if (Math.abs(Number(v || 0)) < 0.005) return "–";
  return formatCurrency(v).replace(/Rp[\s\u00a0]*/, "");
};

const NADA = { bahaya: "text-kn-danger-text", perhatian: "text-kn-warning-text", beres: "text-kn-success-text", redup: "text-kn-text-2" };

export function Angka({ v, nada = "", tebal = false, testId, title }) {
  const nol = !isMasked(v) && Math.abs(Number(v || 0)) < 0.005;
  return (
    <span data-testid={testId} title={title}
      className={`whitespace-nowrap tabular-nums ${nol ? "text-kn-text-2" : NADA[nada] || ""} ${tebal ? "font-semibold" : ""}`.trim()}>
      {angka(v)}
    </span>
  );
}

/** Halaman di layar untuk daftar yang datang utuh dari server. `h.bar` langsung dipakai: `<PaginationBar {...h.bar} … />`. */
export function useHalaman(rows, { pageSize: awal = 20 } = {}) {
  const list = useMemo(() => (Array.isArray(rows) ? rows : []), [rows]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(awal);
  const pages = Math.max(1, Math.ceil(list.length / pageSize));
  useEffect(() => { if (page > pages) setPage(1); }, [page, pages]);
  const pageRows = useMemo(() => list.slice((page - 1) * pageSize, page * pageSize), [list, page, pageSize]);
  return {
    pageRows, page, setPage,
    bar: {
      page, pageSize, total: list.length, hasMore: page < pages,
      onPrev: () => setPage((p) => Math.max(1, p - 1)), onNext: () => setPage((p) => Math.min(pages, p + 1)),
      onPageSize: (n) => { setPageSize(n); setPage(1); },
    },
    /** untuk Unduh: baris halaman ini + semua baris hasil saringan */
    unduh: { rows: pageRows, fetchAll: async () => list },
  };
}

/** Jumlah baris yang tampil: `butir` = [{ label, nilai, nada?, testId?, wadahTestId? }] (nilai angka = rupiah; teks tampil apa adanya). */
export function KakiTotal({ label, butir = [], testId, labelTestId }) {
  const list = butir.filter(Boolean);
  if (!list.length) return null;
  return (
    <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1 border-t border-kn-divider px-3 py-2 text-fs-13" data-testid={testId}>
      {label && <span className="font-semibold" data-testid={labelTestId}>{label}</span>}
      {list.map((b) => (
        <span key={b.label} className="text-kn-text-2" data-testid={b.wadahTestId}>
          {b.label}{" "}
          <b className={`whitespace-nowrap tabular-nums ${NADA[b.nada] || "text-kn-text"}`} data-testid={b.testId}>
            {typeof b.nilai === "string" && !isMasked(b.nilai) ? b.nilai : formatCurrency(b.nilai || 0)}
          </b>
        </span>
      ))}
    </div>
  );
}
