/**
 * SeeAllModal + SeeAllFooter — standar "kartu = cuplikan, pop-up = semuanya".
 *
 * MASALAH YANG DISELESAIKAN (keluhan pemilik, 2026-06): kartu antrean di beranda,
 * Pusat Persetujuan, Meja Admin Sales & Meja Finance merender SEMUA barisnya ke
 * bawah. Dengan 60 baris satu kartu bisa setinggi tiga layar dan kartu di bawahnya
 * tak pernah terlihat. Pola di sini: kartu menampilkan 5-6 baris teratas (urutan
 * server = paling mendesak dulu), lalu `SeeAllFooter` menyebut jujur "Menampilkan X
 * dari Y" dan membuka pop-up berisi SELURUH baris + pencarian + paginasi.
 *
 * Pop-up = `FormModal` baku (Esc, latar, kepala dan kaki menempel) + `SearchInput`.
 */
import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { IconButton } from "./Button";
import EmptyState from "./EmptyState";
import FormModal from "./FormModal";
import SearchInput from "./SearchInput";

export function SeeAllFooter({
  shown, total, onClick, testId, label = "baris",
}) {
  if ((total || 0) <= (shown || 0)) return null;
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={onClick}
      className="link-button w-full justify-center py-2 text-fs-12 max-sm:min-h-touch"
    >
      Lihat semua {total} {label}
    </button>
  );
}

export default function SeeAllModal({
  open, onClose, title, subtitle = "", icon = null,
  rows = [], renderRow, rowText, pageSize = 10, testId = "see-all",
  emptyText = "Tidak ada baris yang cocok dengan pencarian.",
  searchPlaceholder = "Cari nomor, nama, atau keterangan…",
  listClassName = "divide-y divide-kn-divider",
  footerNote = null,
}) {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => { if (open) { setQ(""); setPage(1); } }, [open]);
  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s) return rows;
    return rows.filter((r) =>
      String(rowText ? rowText(r) : JSON.stringify(r)).toLowerCase().includes(s));
  }, [rows, q, rowText]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const cur = Math.min(page, totalPages);
  const slice = filtered.slice((cur - 1) * pageSize, cur * pageSize);
  const from = filtered.length === 0 ? 0 : (cur - 1) * pageSize + 1;
  const to = Math.min(cur * pageSize, filtered.length);

  if (!open) return null;

  return (
    <FormModal open onClose={onClose} testId={testId} size="lg" icon={icon} title={`${title} (${rows.length})`} subtitle={subtitle} dirty={false}
      footer={(
        <div>
          {footerNote}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-fs-12 tabular-nums text-kn-text-2" data-testid={`${testId}-info`}>
              {filtered.length === 0 ? "0 baris" : `Baris ${from} sampai ${to} dari ${filtered.length}${q ? ` yang cocok (${rows.length} semuanya)` : ""}`}
            </span>
            {totalPages > 1 && (
              <div className="flex items-center gap-1">
                <IconButton icon={ChevronLeft} label="Halaman sebelumnya" testId={`${testId}-prev`} disabled={cur <= 1} onClick={() => setPage(Math.max(1, cur - 1))} />
                <span data-testid={`${testId}-page`} className="whitespace-nowrap px-1.5 text-fs-12 tabular-nums text-kn-text-2">Halaman {cur} dari {totalPages}</span>
                <IconButton icon={ChevronRight} label="Halaman berikutnya" testId={`${testId}-next`} disabled={cur >= totalPages} onClick={() => setPage(Math.min(totalPages, cur + 1))} />
              </div>
            )}
          </div>
        </div>
      )}>
      <SearchInput testId={`${testId}-search`} value={q} onChange={(v) => { setQ(v); setPage(1); }} placeholder={searchPlaceholder} className="mb-2 !max-w-none" />
      {slice.length === 0
        ? <EmptyState kind={q ? "filtered" : "empty"} title={emptyText} compact testId={`${testId}-empty`} />
        : <div className={listClassName}>{slice.map((r, i) => renderRow(r, i))}</div>}
    </FormModal>
  );
}
