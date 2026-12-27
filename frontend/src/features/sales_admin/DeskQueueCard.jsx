/**
 * DeskQueueCard — satu ANTREAN meja kerja (Meja Admin Sales · Meja Keuangan · Meja Gudang · Meja Sample · Meja MD ·
 * Meja Saya).
 *
 * Rancang ulang meja gelombang 1 (spek 2026-11-25 §5.2, §5.5; pemilik 25 Nov):
 *  1. Ukuran TETAP di desktop (≥ 640 px): `DESK_CARD_CLASS` sama untuk kartu berisi, < 5 baris, kosong ("bersih" di
 *     tengah), memuat (kerangka) — kartu berdampingan tidak lagi naik-turun. Di HP tinggi mengikuti isi.
 *  2. Kepala dua baris supaya judul utuh: ikon · judul · jumlah · ? (penjelasan antrean), lalu "Tertua n hari" · nilai (bukan
 *     untuk antrean jumlah dokumen). Bilah cari/saring/urut hanya bila ada baris. Kaki satu baris: pager · catatan baris
 *     terpotong · "Memuat ulang…". Antrean kosong tidak memakai kartu ini, tetapi satu baris di `DeskQueueGrid`.
 *  3. Baris RINGKAS (nomor · pihak | status · PT · umur | nilai · aksi) — keterangan & waktu masuk pindah ke pop-up
 *     `DeskRowDetail`. Seluruh baris bisa diklik/Enter → pop-up; tombol aksi: aksi di tempat (`inPlace`) langsung
 *     dijalankan, aksi pindah layar membuka pop-up dulu (aksinya di sana, bertanda ikon pindah layar).
 *  4. Cari / saring status / urutan / halaman per kartu tersimpan di sessionStorage (`stateKey`, lihat deskSession).
 * `defaultOpen` diterima demi pemanggil lama, tetapi tidak berpengaruh (kartu selalu terbuka, pemilik 16 Nov).
 */
import { useEffect, useRef, useState } from "react";
import { Inbox } from "lucide-react";
import { formatCurrency, formatDate, formatQty, isMasked } from "../../utils/formatters";
import { formatUnitTotals } from "../../utils/qtyByUnit";
import Button from "../../components/Button";
import { Kotak } from "../../components/Kotak";
import { HelpTip } from "../../components/ListPageParts";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import usePagedRows from "@/hooks/usePagedRows";
import TableFilterBar, { useTableFilter } from "../../components/TableFilter";
import DeskBadge from "../desks/DeskBadge";
import DeskRowDetail from "../desks/DeskRowDetail";
import { cardStateKey, readDeskState, writeDeskState } from "../desks/deskSession";
import { ageText, ageTone, badgeLabel, queueMeta } from "./workDeskApi";

export { DeskBadge };

/** Baris per halaman kartu (ukuran tampilan, bukan aturan bisnis). */
export const PAGE_ROWS = 5;

/** Tinggi satu baris antrean di desktop (56 px). */
export const DESK_ROW_CLASS = "sm:h-14";

/**
 * Tinggi tetap kartu di desktop — dihitung dari tinggi NYATA bagian-bagiannya (R10), satu-satunya tempat angka ini:
 *   bingkai `Kotak` (garis atas + bawah)                              1 + 1 =   2
 *   kepala `h-16` (judul + baris umur & nilai)                                64
 *   garis + bilah saring `TableFilterBar` (`py-2` 16 + kontrol 36)        1 + 52 =  53
 *   garis + 5 baris × `sm:h-14` 56 (garis pemisah di dalam tinggi baris)  1 + 280 = 281
 *   kaki `h-11` (garisnya di dalam tinggi kaki)                               44
 *                                                                     jumlah = 444 px
 * Tailwind memerlukan nama kelas utuh di sumber, jadi angkanya tertulis langsung — ubah bersama bila satu bagian berubah.
 */
export const DESK_CARD_CLASS = "flex flex-col sm:h-[444px]";
/** Isi `Kotak` pembungkusnya: memenuhi tinggi kartu, bagian-bagiannya bersusun ke bawah. */
export const DESK_CARD_BODY = "flex min-h-0 flex-1 flex-col";

/** `inPlace` dari daftar jenis aksi yang dikerjakan di meja tanpa pindah layar. */
export const inPlaceOf = (kinds) => (row) => kinds.includes(row?.action_kind);

// Trial 22 Okt (E7) — urutan antrean: bawaan server (paling mendesak/tertua dulu), terbaru, nilai terbesar.
const SORT_SERVER = { label: "Tertua dulu" };
const SORT_NEWEST = { label: "Terbaru dulu", cmp: (a, b) => Number(a.age_days || 0) - Number(b.age_days || 0) };
const SORT_VALUE = { label: "Nilai terbesar", cmp: (a, b) => Number(b.value || 0) - Number(a.value || 0) };
const SORTS_MONEY = { server: SORT_SERVER, newest: SORT_NEWEST, value: SORT_VALUE };
const SORTS_COUNT = { server: SORT_SERVER, newest: SORT_NEWEST };   // jumlah dokumen: "nilai" tidak bermakna
// G3-C (07 §3.2-4) — antrean bernilai tersamar (`value_masked` dari server): urut "Nilai terbesar" tidak ditawarkan,
// karena urutannya sendiri membuka peringkat nilai yang disembunyikan.
const SORTS_MASKED = SORTS_COUNT;

// Pager baku (`KNPager` → `PaginationBar`) diringkas di kaki kartu: tanpa bingkai/padding, tanpa teks rentang
// ("Menampilkan 1–5 dari 12" — halaman sudah terbaca di "Hal x / y"), tidak membungkus.
// Di HP tombol halaman pertama/terakhir disembunyikan supaya pager muat selebar layar.
const FOOT_PAGER = "[&_.kn-pager-wrap]:shrink-0 [&_.kn-pager]:flex-nowrap [&_.kn-pager]:gap-1 [&_.kn-pager]:border-0 "
  + "[&_.kn-pager]:bg-transparent [&_.kn-pager]:p-0 [&_.kn-pager>span:first-child]:hidden "
  + "max-sm:[&_[data-testid$=-first]]:hidden max-sm:[&_[data-testid$=-last]]:hidden";

/** 12-CC-03 — nilai yang tidak ada (null/undefined/"") bukan nol: tidak ditulis "Rp 0". */
const kosong = (v) => v === null || v === undefined || v === "";

export function rowValueText(row, kind) {
  if (row.value_text) return row.value_text;   // G6-C — antrean tanpa nilai uang boleh memberi keterangan singkat (mis. "Dijemput, 26 Des 2026")
  if (kind === "count" || kosong(row.value)) return "";
  if (kind === "qty") return `${formatQty(row.value)} ${row.unit || ""}`.trim();
  return formatCurrency(isMasked(row.value) ? row.value : Number(row.value) || 0);   // G3-C — "Rp ••••", bukan "Rp 0"
}

/** G2-D (12-CC-05) — batas bawaan `desk.umur_jingga_hari` / `desk.umur_merah_hari` (registry); dipakai HANYA untuk
 * baris yang tidak dicap server (meja Potong & Admin Sample menyusun barisnya sendiri). */
const UMUR_BAWAAN = { jingga: 3, merah: 7 };
const KELAS_NADA = { danger: "text-kn-danger-text", warning: "text-kn-warning-text" };

/** Warna teks umur: cap server `age_tone` (batas dari Pusat Pengaturan); tanpa cap → lewat jatuh tempo / ≥ 7 hari
 * merah, ≥ 3 hari jingga, selain itu abu. */
export function ageClass(row) {
  if (row && typeof row.age_tone === "string") return KELAS_NADA[row.age_tone] || "text-kn-text-2";
  const d = Number(row?.age_days || 0);
  if (row?.age_kind === "overdue" || d >= UMUR_BAWAAN.merah) return "text-kn-danger-text";
  if (d >= UMUR_BAWAAN.jingga) return "text-kn-warning-text";
  return "text-kn-text-2";
}

/** Kolom baris ≥ 640 px: dokumen · status/PT/umur · nilai+aksi (dipasang di daftar; baris = subgrid). */
const ROW_COLS = "sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto] sm:gap-x-3";

const hasAge = (row) => (row.age_days !== undefined && row.age_days !== null && row.age_days !== "") || row.age_kind === "overdue";

/** Lima bilah kerangka setinggi baris. */
function SkeletonRows({ testId }) {
  return (
    <div data-testid={testId} aria-busy="true" className="divide-y divide-kn-divider">
      {Array.from({ length: PAGE_ROWS }, (_, i) => (
        <div key={i} className={`${DESK_ROW_CLASS} flex h-14 items-center px-3`}>
          <div className="h-4 w-full animate-pulse rounded bg-kn-neutral-soft" />
        </div>
      ))}
      <span className="sr-only">Memuat antrean…</span>
    </div>
  );
}

/** Kartu kerangka (memuat awal meja) — ukuran sama dengan kartu antrean. */
export function DeskQueueCardSkeleton({ testPrefix = "desk", index = 0 }) {
  return (
    <Kotak tepi testId={`${testPrefix}-skeleton-${index}`} aria-busy="true" className={DESK_CARD_CLASS} kelasIsi={DESK_CARD_BODY}>
      <div className="kn-kepala-kartu flex h-16 shrink-0 items-center gap-2 px-3">
        <div className="h-7 w-7 shrink-0 animate-pulse rounded-lg bg-kn-neutral-soft" />
        <div className="h-4 w-2/5 animate-pulse rounded bg-kn-neutral-soft" />
      </div>
      <div className="min-h-0 flex-1 overflow-hidden border-t border-kn-divider"><SkeletonRows /></div>
      <div className="h-11 shrink-0 border-t border-kn-divider" />
    </Kotak>
  );
}

export default function DeskQueueCard({
  queue, onAction, busyRef = "", testPrefix = "desk", rowTestPrefix, loading = false,
  stateKey = "", inPlace = () => false, onOpenFull, canOpenFull, onRowChanged, currentUser,
}) {
  const p = testPrefix;
  const rp = rowTestPrefix || testPrefix;
  const id = queue?.id;
  const meta = queueMeta(id);
  const Icon = meta.icon;
  const kind = queue?.value_kind;
  const isCount = kind === "count";
  const rows = Array.isArray(queue?.rows) ? queue.rows : [];
  const count = Number(queue?.count ?? rows.length) || 0;
  const { selectedEntity, entities } = useEntityScope();
  const allPt = selectedEntity === "all";

  // Status tersimpan kartu ini (cari/saring/urut dipakai sebagai nilai awal; halaman dipulihkan saat baris cukup).
  const key = stateKey ? cardStateKey(stateKey) : "";
  const [saved] = useState(() => (key ? readDeskState(key) : {}));
  const f = useTableFilter(rows, {
    text: (r) => `${r.number || ""} ${r.title || ""} ${r.subtitle || ""} ${badgeLabel(r.badge || "")}`,
    status: (r) => r.badge || "", statusLabel: badgeLabel,
    sorts: isCount ? SORTS_COUNT : queue?.value_masked ? SORTS_MASKED : SORTS_MONEY, initial: saved,
  });
  const shownRows = f.shown;
  const pg = usePagedRows(shownRows, { pageSize: PAGE_ROWS, testId: `${p}-pager-${id}` });
  const [detail, setDetail] = useState(null);

  const waitingRows = loading && rows.length === 0;     // memuat dan belum ada baris → kerangka
  const refreshing = loading && rows.length > 0;
  // Saringan status tersimpan yang tidak ada lagi di baris → dilepas (dropdown tersembunyi bila status tinggal satu).
  const staleSt = Boolean(f.st) && rows.length > 0 && !f.statuses.some((s) => s.key === f.st);
  const noMatch = rows.length > 0 && shownRows.length === 0;
  const savedPage = Math.floor(Number(saved.page) || 0);
  const pendingPage = useRef(savedPage > 1 ? savedPage : 0);   // halaman yang menunggu baris cukup untuk dipulihkan

  // Urutan efek penting: penulisan halaman diperiksa SEBELUM pemulihan agar halaman 1 sementara tidak menimpa simpanan.
  useEffect(() => {
    if (key) writeDeskState(key, { q: f.q, st: f.st, sort: f.sort });
  }, [key, f.q, f.st, f.sort]);
  useEffect(() => {
    if (!key || pendingPage.current || waitingRows) return;   // ditahan sampai halaman tersimpan dipulihkan
    writeDeskState(key, { page: pg.page });
  }, [key, pg.page, waitingRows]);
  useEffect(() => {
    if (staleSt) f.setSt("");
  }, [staleSt]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (waitingRows) {
      // Daftar dikosongkan selama memuat: `usePagedRows` kembali ke halaman 1 — ingat halaman ini untuk dipulihkan.
      if (pg.page > 1 && !pendingPage.current) pendingPage.current = pg.page;
      return;
    }
    const want = pendingPage.current;
    if (!want || staleSt) return;
    if (shownRows.length > (want - 1) * PAGE_ROWS) {
      pendingPage.current = 0;
      pg.setPage(want);
    } else if (!loading && rows.length > 0) {
      pendingPage.current = 0;                               // baris sudah tiba tetapi tidak sampai halaman itu
      if (key) writeDeskState(key, { page: pg.page });
    }
  }, [waitingRows, staleSt, shownRows.length, rows.length, loading]); // eslint-disable-line react-hooks/exhaustive-deps

  const onFilterChange = () => { pendingPage.current = 0; pg.setPage(1); };
  const runAction = (row) => {
    if (inPlace(row)) onAction?.(row, queue);
    else setDetail(row);                                     // aksi pindah layar dijalankan dari dalam pop-up
  };

  // Ringkasan: qty → angka PER SATUAN (yard dan kg tidak dijumlahkan — kelas F-04); selain itu rupiah. Antrean jumlah
  // dokumen tidak menulis nilai (jumlahnya sudah di lencana).
  const unitTotals = kind === "qty"
    ? rows.reduce((m, r) => { const u = r.unit || ""; m[u] = (m[u] || 0) + (Number(r.value) || 0); return m; }, {})
    : null;
  // 12-CC-02 — `total_value: null` = antrean yang isinya tidak sebanding (harga satuan lintas produk, retur jual + beli):
  // kepala kartu tidak menulis total.
  const noTotal = !isCount && kosong(queue?.total_value);
  const totalText = kind === "qty"
    ? (rows.length ? formatUnitTotals(unitTotals, queue?.total_value) : `${formatQty(queue?.total_value)}`)
    : formatCurrency(isMasked(queue?.total_value) ? queue.total_value : Number(queue?.total_value) || 0);
  const oldest = ageTone(queue?.oldest_age_days);
  const truncated = count > rows.length;

  return (
    <Kotak tepi testId={`${p}-queue-${id}`} className={`${DESK_CARD_CLASS} !overflow-visible`} kelasIsi={DESK_CARD_BODY}>
      <header className="kn-kepala-kartu flex min-h-16 shrink-0 flex-col justify-center gap-0.5 px-3 py-1.5 sm:h-16">
        <div className="flex min-w-0 items-center gap-2">
          <Icon size={16} className="shrink-0" style={{ color: meta.tone }} aria-hidden="true" />
          <h3 className="min-w-0 text-fs-14 font-semibold text-kn-text sm:truncate" title={queue?.label}>{queue?.label}</h3>
          <span data-testid={`${p}-count-${id}`} className="shrink-0 rounded-full px-2 py-0.5 text-fs-12 font-medium tabular-nums"
            style={{ background: meta.bg, color: meta.tone }}>
            {count}
          </span>
          {queue?.hint && (
            <span className="shrink-0"><HelpTip text={queue.hint} testId={`${p}-hint-${id}`} label={`Tentang antrean ${queue?.label || ""}`} /></span>
          )}
        </div>
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 text-fs-12 text-kn-text-2 sm:flex-nowrap">
          <span data-testid={`${p}-oldest-${id}`} title="Umur baris tertua di antrean ini" className="shrink-0 whitespace-nowrap">
            {count > 0 ? `Tertua ${oldest.label}` : ""}
          </span>
          {!isCount && !noTotal && (
            <span data-testid={`${p}-total-${id}`} title={queue?.value_label || "Nilai"}
              className="min-w-0 text-right text-fs-13 font-semibold tabular-nums text-kn-text sm:truncate">
              {totalText}
            </span>
          )}
        </div>
      </header>

      {rows.length > 0 && (
        <div className="shrink-0 border-t border-kn-divider">
          <TableFilterBar compact f={f} testId={`${p}-q-${id}`} searchTestId={`${p}-search-${id}`}
            onChange={onFilterChange} placeholder="Cari nomor atau nama" />
        </div>
      )}

      <div data-testid={`${p}-list-${id}`} className="min-h-0 flex-1 overflow-hidden border-t border-kn-divider">
        {waitingRows ? (
          <SkeletonRows testId={`${p}-loading-${id}`} />
        ) : rows.length === 0 ? (
          <div data-testid={`${p}-empty-${id}`}
            className="flex h-full flex-col items-center justify-center gap-1.5 px-3 py-7 text-center text-fs-12 text-kn-text-2">
            <Inbox size={20} className="text-kn-neutral" aria-hidden="true" />
            Antrean ini bersih, tidak ada yang perlu dikerjakan.
          </div>
        ) : noMatch ? (
          <p data-testid={`${p}-search-empty-${id}`}
            className="flex h-full items-center justify-center px-3 py-7 text-center text-fs-12 text-kn-text-2">
            Tidak ada baris yang cocok.
          </p>
        ) : (
          // Kolom baris sejajar antar-baris: daftar = grid 3 kolom, tiap baris memakai subgrid (lebar kolom aksi = terlebar).
          <div className={`divide-y divide-kn-divider sm:grid ${ROW_COLS}`}>
            {pg.pageRows.map((row, i) => (
              <QueueRow key={`${row.ref_type}-${row.ref_id}-${row.number || i}`} row={row} kind={kind} testPrefix={rp}
                busy={Boolean(busyRef) && busyRef === row.ref_id} label={row.action || queue?.action_label || ""}
                pt={allPt && row.entity_id ? entityShortById(entities, row.entity_id, "") : ""}
                onOpen={() => setDetail(row)} onAction={() => runAction(row)} />
            ))}
          </div>
        )}
      </div>

      <footer data-testid={`${p}-foot-${id}`}
        className={`flex min-h-11 shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-t border-kn-divider px-3 py-1 sm:h-11 sm:flex-nowrap sm:py-0 ${FOOT_PAGER}`}>
        {pg.pager}
        {/* Cek UI UAT v3 — antrean sangat panjang: server mengirim baris tertua dulu (maks. 200). */}
        {truncated && (
          <span data-testid={`${p}-truncated-${id}`} className="min-w-0 flex-1 text-fs-12 text-kn-warning-text max-sm:whitespace-normal sm:truncate"
            title={`Kartu ini memuat ${rows.length} baris tertua dari ${count}. Selesaikan yang tertua dulu, atau buka layar daftarnya untuk mencari dokumen tertentu.`}>
            {`${rows.length} tertua dari ${count} ditampilkan`}
          </span>
        )}
        {/* Saat dimuat ulang angka lama masih terpampang — penanda ini mencegah menindak baris yang sudah berpindah. */}
        {refreshing && (
          <span data-testid={`${p}-refreshing-${id}`} role="status"
            className="ml-auto min-w-0 truncate whitespace-nowrap text-fs-12 text-kn-text-2">
            Memuat ulang…
          </span>
        )}
      </footer>

      {detail && (
        <DeskRowDetail row={detail} queue={queue} testPrefix={p} inPlace={inPlace} currentUser={currentUser} onAction={onAction}
          onOpenFull={onOpenFull} canOpenFull={canOpenFull} onRowChanged={onRowChanged} onClose={() => setDetail(null)} />
      )}
    </Kotak>
  );
}

/** Tanggal "2026-12-19" di dalam kalimat dari server ditulis "19 Des 2026". */
const tanggalBiasa = (t) => (typeof t === "string" ? t.replace(/\b\d{4}-\d{2}-\d{2}\b(?!T)/g, (d) => formatDate(d)) : t);

/**
 * Satu baris ringkas: nomor · pihak | status · PT · umur | nilai · aksi (kolom di ≥ 640 px; bertumpuk di HP).
 * Klik TETIKUS di mana saja pada baris membuka rincian (klik pada tombol/tautan/isian di dalamnya diabaikan). Baris
 * sendiri BUKAN kontrol (tanpa role/tabIndex — kontrol bersarang di dalam role=button melanggar ARIA, R18): jalur papan
 * ketik = tombol nomor dokumen (fokus → Enter) yang membuka rincian yang sama.
 */
function QueueRow({ row, kind, busy, label, pt, testPrefix, onOpen, onAction }) {
  const rk = row.row_key || row.ref_id;   // satu pelanggan bisa punya beberapa baris (per SO) — testid tetap unik
  const tp = testPrefix;
  const nama = row.number || (typeof row.title === "string" ? row.title : "") || "Rincian";   // tugas & opname tanpa nomor: judulnya jadi tombol
  const kedua = tanggalBiasa(row.number ? (row._titleNode || row.title) : row.subtitle);
  const onClick = (e) => {
    // Tombol nomor & aksi, tautan judul (`_titleNode`), dan isian lain di dalam baris menangani kliknya sendiri.
    const hit = e.target.closest?.("button, a, input, select, textarea");
    if (hit && hit !== e.currentTarget && e.currentTarget.contains(hit)) return;
    onOpen();
  };
  return (
    <div data-testid={`${tp}-row-${rk}`} onClick={onClick}
      className={`${DESK_ROW_CLASS} grid cursor-pointer grid-cols-1 items-center gap-x-3 gap-y-1 px-3 py-2 hover:bg-kn-neutral-soft sm:col-span-3 sm:grid-cols-subgrid`}>
      <div className="min-w-0">
        {/* `.link-button` (padding 2/4 px, 12/700) dimuat SESUDAH utilitas: huruf 13/600 warna aksi dipasang di isi
            tombol, padding diimbangi margin negatif supaya nomor sejajar dengan nama pihak dan tinggi baris tetap. */}
        <div className="flex min-w-0">
          <button type="button" data-testid={`${tp}-number-${rk}`} className="link-button -mx-1 -my-0.5 min-w-0 max-w-full"
            title={nama} aria-haspopup="dialog" onClick={onOpen}>
            <span className="min-w-0 truncate text-left text-fs-13 font-semibold text-kn-action">{nama}</span>
          </button>
        </div>
        {/* MN-T3 — `_titleNode` (opsional): judul sebagai tautan (mis. nama pelanggan → kartu pelanggan). */}
        <span data-testid={`${tp}-title-${rk}`} className="block truncate text-fs-13 text-kn-text"
          title={typeof kedua === "string" ? (row._judulUtuh || kedua) : undefined}>
          {kedua}
        </span>
      </div>
      <div className="min-w-0">
        {row.badge && (
          <div className="flex min-w-0">
            <DeskBadge badge={row.badge} testId={`${tp}-badge-${rk}`} />
          </div>
        )}
        <div className="flex min-w-0 items-center gap-1.5">
          {pt && <span data-testid={`${tp}-entity-${rk}`} className="shrink-0 text-fs-12 text-kn-text-2" title="PT">{pt}</span>}
          {hasAge(row) && (
            <span data-testid={`${tp}-age-${rk}`} className={`truncate whitespace-nowrap text-fs-12 font-medium ${ageClass(row)}`}>
              {ageText(row)}
            </span>
          )}
        </div>
      </div>
      <div className="flex min-w-0 items-center justify-between gap-2 sm:justify-end">
        <span data-testid={`${tp}-value-${rk}`} className="whitespace-nowrap text-fs-13 font-semibold tabular-nums text-kn-text">
          {rowValueText(row, kind)}
        </span>
        {label && (
          <Button kecil sibuk={busy} testId={`${tp}-action-${rk}`} className="shrink-0"
            onClick={(e) => { e.stopPropagation(); onAction(); }}>
            {busy ? "Memproses…" : label}
          </Button>
        )}
      </div>
    </div>
  );
}
