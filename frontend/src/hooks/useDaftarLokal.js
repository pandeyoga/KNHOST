/**
 * useDaftarLokal — cari + halaman untuk daftar yang isinya sudah dimuat penuh (daftar besar tetap `usePagedList` ke server).
 *
 *   const d = useDaftarLokal(rows, ["number", "title"]);           // atau fungsi baris → teks / daftar teks
 *   <SearchInput value={d.q} onChange={d.setQ} … />
 *   <ResponsiveTable rows={d.pageRows} … footer={<PaginationBar {...d.pager} label="dokumen" testId="…" />} />
 *
 * `reset` (opsional) — nilai saringan layar; berganti = kembali ke halaman 1.
 */
import { useEffect, useMemo, useState } from "react";

const teks = (row, fields) => (!fields
  ? Object.values(row || {}).filter((v) => typeof v === "string" || typeof v === "number")
  : typeof fields === "function" ? [fields(row)] : fields.map((f) => row?.[f]))
  .flat().map((v) => String(v ?? "")).join(" ").toLowerCase();

export default function useDaftarLokal(rows, fields = null, { pageSize: awal = 20, reset = "" } = {}) {
  const [q, setCari] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setUkuran] = useState(awal);
  const list = Array.isArray(rows) ? rows : [];
  const kata = q.trim().toLowerCase();
  const shown = useMemo(() => (kata ? list.filter((r) => teks(r, fields).includes(kata)) : list),
    [list, kata]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setPage(1); }, [reset]);
  const pages = Math.max(1, Math.ceil(shown.length / pageSize));
  const kini = Math.min(page, pages);
  return {
    q, setQ: (v) => { setCari(v); setPage(1); }, shown, page: kini, setPage,
    pageRows: shown.slice((kini - 1) * pageSize, kini * pageSize),
    pager: { page: kini, pageSize, total: shown.length, hasMore: kini < pages,
      onPrev: () => setPage(Math.max(1, kini - 1)), onNext: () => setPage(Math.min(pages, kini + 1)),
      onPageSize: (n) => { setUkuran(Number(n)); setPage(1); } },
  };
}
