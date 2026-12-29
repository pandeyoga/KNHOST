/**
 * ResponsiveTable — tabel dari DEFINISI KOLOM: `.data-table` di layar lebar, KARTU di HP (fase 3 · P1, L-04/L-07).
 *
 * KENAPA ADA: crawl HP 390 px (audit UI tahap 2) — tabel `min-w-[…]` memaksa seluruh halaman bergulir ke
 * samping, kolom aksi hilang di luar layar, dan pesan kosong/pager ikut bergulir. Layar kelas B (bisa dibuka
 * dari aplikasi HP) wajib layak 390 px. Satu definisi kolom → dua rupa, supaya tiap layar tidak membangun
 * kartu HP sendiri-sendiri.
 *
 *   <ResponsiveTable testId="rfq-table" rows={rows} rowKey="id" onRowClick={openDetail}
 *     columns={[
 *       { key: "number", header: "Nomor", mobile: "title", render: (r) => <b>{r.number}</b> },
 *       { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge s={r.status} /> },
 *       { key: "supplier", header: "Pemasok", mobile: "subtitle" },
 *       { key: "total", header: "Total", align: "right", priority: 1, render: (r) => formatCurrency(r.total) },
 *       { key: "created_at", header: "Dibuat", priority: 2, render: (r) => formatDate(r.created_at) },
 *       { key: "note", header: "Catatan", mobile: "hidden" },
 *     ]}
 *     actions={(r) => <button className="secondary-button" onClick={() => edit(r)}>Ubah</button>}
 *     empty="Belum ada RFQ." footer={<KNPager … />} />
 *
 * Kolom: `{ key, header, render?(row, i), value?(row), align?: "left"|"right"|"center", className?,
 *   headerClassName?, wrap?, lebar?, mobile?: "title"|"subtitle"|"amount"|"badge"|"field"|"hidden", mobileLabel?, mobileWrap?, priority? }`.
 *   `align: "right"` untuk SEMUA kolom angka (angka sejajar). Isi sel satu baris teks; terlalu panjang = "…" (teks utuh saat
 *   disorot); `wrap: true` hanya untuk kolom keterangan yang memang harus turun baris; `lebar: 200` = lebar paling
 *   besar (px) kolom itu (bawaan 260).
 *   `mobileWrap: true` = di kartu HP selebar baris dan turun baris (alasan, pesan galat).
 *   Bawaan `mobile`: kolom pertama "title", sisanya "field". Baris HP = dua baris teks: judul + nominal (`amount`),
 *   lalu sub-judul + lencana. Kartu menampilkan `cardFields` isian (bawaan 4)
 *   dengan `priority` terkecil lebih dulu; sisanya di balik tombol "+N lainnya" — tidak ada kolom yang hilang.
 * `kolomPemilik={false}` = di menu gudang kolom Pemilik tidak ditambahkan (daftar sempit yang barisnya sudah menyebut PT-nya).
 *
 * Props lain: `rows` · `rowKey` (nama field atau fungsi; bawaan "id") · `onRowClick(row)` · `actions(row)`
 *   (kolom terakhir di desktop, kaki kartu di HP; `actionsHeader` bawaan "Aksi"; kolom aksi selalu menempel kanan saat tabel
 *   bergulir, `stickyActions` = menempel walau muat) · `loading` · `empty` · `footer` (pager — di LUAR wadah gulir, P-05)
 *   · `empty` = kalimatnya ("Belum ada RFQ. Buat dari …"), atau { title, text, actionLabel, onAction, icon }, atau <EmptyState …>. Rupanya
 *     selalu satu bentuk; tombol buat di bilah layar itu ikut tampil di bawah kalimatnya (`hooks/useAksiKosong.js`; `aksiKosong={false}` = jangan)
 *   · FIX-8: `error` (+ `onRetry`; 403 → "tanpa akses") · `filtered` (+ `onReset`) · `what` (kata benda keadaan)
 *   · HALAMAN OTOMATIS (`hooks/useHalamanOtomatis.jsx`): lebih dari 25 baris dibagi halaman sendiri kecuali `footer` sudah berisi pager.
 *     `halaman={false}` = jangan (pager-nya di luar tabel, atau dibaca utuh seperti laporan dan susunan bertingkat); `terpilih(row)` =
 *     baris ini dicentang, supaya jumlah yang dipilih di halaman lain tertulis
 *   · URUT DARI JUDUL KOLOM: `urut={{ kunci, naik, ubah(kunci) }}` + kolom `bisaUrut: true` → judulnya tombol dengan panah (kolom lain tetap
 *     tulisan). Yang mengurutkan layarnya, karena daftarnya bisa dibagi halaman oleh server
 *   · `below(row)` (isi selebar tabel di bawah barisnya, mis. barang sebuah tagihan; di HP di kaki kartunya; kosong = tanpa baris)
 *   · `activeKey` (baris yang rinciannya sedang terbuka disorot) · `testId` (baris: `${testId}-row-${key}`) · `rowTestId(row)` · `rowClassName(row)` · `breakpoint` (bawaan
 *   640) · `mode` ("auto" | "table" | "cards") · `cardFields`.
 *
 * P1-E — TABEL LEBIH LEBAR DARI TEMPATNYA (`hooks/useKolomMuat.js`): kolom kurang penting dilipat otomatis (menurut `priority`
 * dan `mobile`), namanya disebut di atas tabel dan bisa dibuka; kolom uang utama (`mobile: "amount"`), status, dan Aksi tetap.
 * `tetap: true` = kolom ini jangan pernah dilipat.
 *
 * Des 2026 — KEPALA TABEL SELALU ADA: memuat / kosong / galat tampil sebagai satu baris di dalam tabel, jadi kolomnya tetap
 * terbaca dan halaman tidak melompat saat data datang. Di HP keadaan itu tampil tanpa tabel.
 */
import { Fragment, isValidElement, useRef, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import useAksiKosong from "../hooks/useAksiKosong";
import useHalamanOtomatis, { adaPager } from "../hooks/useHalamanOtomatis";
import useIsMobile from "../hooks/useIsMobile";
import useKolomMuat, { namaKolom } from "../hooks/useKolomMuat";
import useKolomMenuGudang from "../hooks/useKolomMenuGudang";
import EmptyState, { listStateKind } from "./EmptyState";

const EMPTY_CELL = "—";
const alignCls = (a) => (a === "right" ? "text-right rt-num" : a === "center" ? "text-center" : "");

function cellOf(col, row, i) {
  const v = col.render ? col.render(row, i) : (col.value ? col.value(row) : row?.[col.key]);
  return v === null || v === undefined || v === "" ? EMPTY_CELL : v;
}

/** Teks utuh sel yang terpotong "…" — hanya untuk isi berupa teks/angka. */
const tipOf = (v) => (typeof v === "string" && v.length > 24 ? v : undefined);

function keyOf(rowKey, row, i) {
  if (typeof rowKey === "function") return rowKey(row, i);
  const k = row?.[rowKey];
  return k === undefined || k === null || k === "" ? `row-${i}` : k;
}

const teksDari = (n) => (n == null || typeof n === "boolean" ? "" : Array.isArray(n) ? (n.every((x) => x == null || typeof x !== "object") ? n.map(teksDari).join("") : n) : typeof n === "object" ? n : String(n));

/** Pesan kosong dari layar → isi `EmptyState`. Bungkus buatan layar (<p>, <span>) diambil kalimat dan nama ujinya saja. */
function isiKosong(empty) {
  if (empty == null || typeof empty !== "object" || Array.isArray(empty)) return { title: empty };
  if (!isValidElement(empty)) return empty;
  if (empty.type === EmptyState) return empty.props;
  if (typeof empty.type === "string") return { testId: empty.props["data-testid"], title: teksDari(empty.props.children) };
  return { title: empty };
}

/** Kolom penanda "baris ini bisa ditekan": nomor atau nama, yaitu kolom judul/sub-judul berjudul yang paling kiri. */
function kolomBuka(cols) {
  const berjudul = cols.filter((c) => typeof c.header === "string" && c.header.trim());
  return (berjudul.find((c, i) => c.mobile === "title" || c.mobile === "subtitle" || (!c.mobile && i === 0)) || berjudul[0] || cols[0])?.key;
}

/** Judul kolom yang bisa ditekan untuk mengurutkan. */
function JudulUrut({ kolom, urut, testId }) {
  const aktif = urut.kunci === kolom.key, Panah = urut.naik ? ArrowUp : ArrowDown;
  return (
    <button type="button" className="rt-urut" data-testid={testId} title="Urutkan" onClick={() => urut.ubah(kolom.key)}>
      {kolom.header}{aktif && <Panah size={13} aria-hidden="true" />}
    </button>
  );
}

/** Peran tiap kolom di kartu HP. */
function mobileRoles(columns) {
  return columns.map((c, i) => c.mobile || (i === 0 ? "title" : "field"));
}

function Card({ row, i, columns, roles, actions, onRowClick, tid, cls, cardFields, below }) {
  const [more, setMore] = useState(false);
  const pick = (role) => columns.filter((_, k) => roles[k] === role);
  const title = pick("title");
  const subtitle = pick("subtitle");
  const badges = pick("badge");
  const amounts = pick("amount");
  const fields = columns
    .map((c, k) => ({ c, k }))
    .filter(({ k }) => roles[k] === "field")
    .sort((a, b) => (a.c.priority ?? 99) - (b.c.priority ?? 99) || a.k - b.k)
    .map(({ c }) => c);
  const shown = more ? fields : fields.filter((c, n) => n < cardFields || c.diKartu);   // `diKartu` = selalu tampil walau urutannya paling akhir (PT pemilik di menu gudang)
  const rest = fields.length - shown.length;
  const clickable = typeof onRowClick === "function";
  const open = () => clickable && onRowClick(row);
  const lencana = badges.length > 0
    ? <div className="rt-card-badges">{badges.map((c) => <span key={c.key}>{cellOf(c, row, i)}</span>)}</div> : null;
  return (
    <div className={`rt-card ${cls || ""}`.trim()} data-testid={tid}
      role={clickable ? "button" : undefined} tabIndex={clickable ? 0 : undefined} onClick={open}
      onKeyDown={(e) => { if (clickable && (e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); open(); } }}>
      <div className="rt-card-head">
        <div className="rt-card-title">{title.map((c) => <span key={c.key}>{cellOf(c, row, i)}</span>)}</div>
        {amounts.length > 0
          ? <div className="rt-card-amount">{amounts.map((c) => <span key={c.key}>{cellOf(c, row, i)}</span>)}</div>
          : lencana}
      </div>
      {(subtitle.length > 0 || (amounts.length > 0 && lencana)) && (
        <div className="rt-card-line">
          <div className="rt-card-sub">{subtitle.map((c) => <span key={c.key} className={/\brt-utuh\b/.test(c.className || "") ? "rt-utuh" : undefined}>{cellOf(c, row, i)}</span>)}</div>
          {amounts.length > 0 ? lencana : null}
        </div>
      )}
      {shown.length > 0 && (
        <dl className="rt-card-fields">
          {shown.map((c) => (
            <div key={c.key} className={`rt-card-field ${c.mobileWrap ? "rt-card-field-lebar" : ""}`.trim()}>
              <dt>{c.mobileLabel || c.header}</dt>
              <dd className={alignCls(c.align)}>{cellOf(c, row, i)}</dd>
            </div>
          ))}
        </dl>
      )}
      {(rest > 0 || more) && fields.length > cardFields && (
        <button type="button" className="rt-card-more" data-testid={tid ? `${tid}-more` : undefined}
          onClick={(e) => { e.stopPropagation(); setMore((m) => !m); }}>
          {more ? "Ringkas" : `+${rest} lainnya`}
        </button>
      )}
      {actions && (
        // Klik tombol aksi tidak ikut membuka rincian baris.
        <div className="rt-card-actions" onClick={(e) => e.stopPropagation()}>{actions(row)}</div>
      )}
      {below && <div className="pt-1" onClick={(e) => e.stopPropagation()}>{below}</div>}
    </div>
  );
}

export default function ResponsiveTable({
  columns = [], rows = [], rowKey = "id", onRowClick, actions, actionsHeader = "Aksi", stickyActions = false,
  loading = false, empty, footer = null, testId, rowTestId, rowClassName,
  breakpoint = 640, mode = "auto", cardFields = 4, className = "",
  error = null, onRetry, filtered = false, onReset, what = "data", activeKey, below, aksiKosong = true,
  halaman = true, terpilih, urut, kolomPemilik = true,
}) {
  const narrow = useIsMobile(breakpoint);
  const cards = mode === "cards" || (mode === "auto" && narrow);
  const cols = useKolomMenuGudang(columns, rows, kolomPemilik);   // T-41 — di menu gudang: kolom PT, gudang, dan SKU mengikuti gudang yang dilihat
  const list = Array.isArray(rows) ? rows : [];
  const tidOf = (row, i) => (rowTestId ? rowTestId(row, i) : (testId ? `${testId}-row-${keyOf(rowKey, row, i)}` : undefined));
  const clickable = typeof onRowClick === "function";
  const bingkai = useRef(null);
  // Baris tujuan: yang disorot karena dibuka lewat tautan dokumen (`row-focus`), atau yang rinciannya sedang terbuka.
  // `mode="cards"` = layar HP asli; di sana daftarnya bertambah lewat "Muat lagi" milik layarnya.
  const perluHalaman = halaman && mode !== "cards" && !adaPager(footer);
  const iFokus = perluHalaman && rowClassName ? list.findIndex((r, i) => /\brow-focus\b/.test(rowClassName(r, i) || "")) : -1;
  const hal = useHalamanOtomatis({ list, kunci: (r, i) => keyOf(rowKey, r, i), aktif: perluHalaman, terpilih, wadah: bingkai, testId,
    sasaran: iFokus >= 0 ? keyOf(rowKey, list[iFokus], iFokus) : activeKey, label: what === "data" ? "baris" : what });
  const tampilBaris = hal.baris, awal = hal.awal;

  // FIX-8 (B4 §3.10 · KN_37 §6a) — keadaan daftar = `EmptyState` baku: memuat · kosong · hasil saringan kosong ·
  // galat (+ Coba lagi) · tanpa izin (403 ≠ "kosong", B1b UI-49). `empty` (teks/node) tetap judul keadaan kosong.
  const kind = listStateKind({ loading, error, count: list.length, filtered });
  const aksi = useAksiKosong(bingkai, aksiKosong && kind === "empty");
  let state = null;
  if (kind) {
    const tid = kind === "loading" ? "loading" : kind === "empty" || kind === "filtered" ? "empty" : "error";
    const pesan = kind === "empty" || kind === "filtered" ? isiKosong(empty) : {};
    // Hasil saringan kosong bukan "belum ada …": kalimat keadaan kosong milik layar diganti kalimat saringan + tombol reset.
    // Kalimat tentang seluruh daftar ("Belum ada …", "Semua … sudah …") salah saat sedang mencari, jadi tidak dipakai di sana.
    const tentangSemua = (isValidElement(empty) && empty.type === EmptyState) || /^(Belum|Semua)\b/.test(typeof pesan.title === "string" ? pesan.title : "");
    const { compact: _rapat, ...isi } = kind === "filtered" && tentangSemua ? { testId: pesan.testId } : pesan;
    state = (
      <div className="rt-state" data-testid={testId ? `${testId}-${tid}` : undefined}>
        <EmptyState kind={kind} what={what} error={error} onRetry={onRetry} onReset={onReset} testId={testId ? `${testId}-state` : undefined}
          {...(kind === "empty" && !isi.onAction && aksi ? { actionLabel: aksi.label, onAction: aksi.tekan } : null)} {...isi} />
      </div>
    );
  }
  const clsOf = (row, i) => [clickable ? "rt-clickable" : "", activeKey != null && keyOf(rowKey, row, i) === activeKey ? "rt-active" : "",
    rowClassName?.(row, i) || ""].filter(Boolean).join(" ");
  const colCls = (c, extra) => [alignCls(c.align), c.wrap ? "rt-wrap" : "", extra || ""].filter(Boolean).join(" ") || undefined;
  const muat = useKolomMuat({ cols, aktif: !cards, kunciIsi: `${cols.map((c) => c.key).join()}|${tampilBaris.length}|${tampilBaris.length ? `${keyOf(rowKey, tampilBaris[0], awal)}|${keyOf(rowKey, tampilBaris[tampilBaris.length - 1], awal + tampilBaris.length - 1)}` : kind}` });
  const tampil = muat.lipat.length ? cols.filter((c) => !muat.lipat.includes(c.key)) : cols;
  const aksiCls = `rt-actions${stickyActions || muat.geser ? " rt-sticky" : ""}`;
  const buka = clickable ? kolomBuka(tampil) : null;
  const lebarBaris = tampil.length + (actions ? 1 : 0);

  let body;
  if (cards) {
    const roles = mobileRoles(cols);
    body = state || (
      <div className="rt-cards">
        {tampilBaris.map((row, n) => {
          const i = awal + n;
          return <Card key={keyOf(rowKey, row, i)} row={row} i={i} columns={cols} roles={roles} actions={actions}
            onRowClick={onRowClick} tid={tidOf(row, i)} cls={clsOf(row, i)} cardFields={cardFields} below={below?.(row, i)} />;
        })}
      </div>
    );
  } else {
    body = (
      <>
      {(muat.lipat.length > 0 || muat.semua) && (
        <div className="rt-lipat" data-testid={testId ? `${testId}-lipat` : undefined}>
          <span>{muat.semua ? (muat.geser ? "Geser tabel ke samping untuk melihat kolom lainnya." : "Semua kolom tampil.")
            : `Kolom dilipat: ${cols.filter((c) => muat.lipat.includes(c.key)).map(namaKolom).join(", ")}`}</span>
          <button type="button" className="link-button" onClick={() => muat.setSemua((x) => !x)}>{muat.semua ? "Ringkas lagi" : "Tampilkan semua"}</button>
        </div>
      )}
      <div className="rt-wadah" data-geser={muat.geser ? "" : undefined}>
      <div className="table-container" ref={muat.wadah}>
        <table className={`data-table${muat.rapat ? " rt-rapat" : ""}${muat.susun ? " rt-susun" : ""}`}>
          <thead>
            <tr>
              {tampil.map((c) => (
                <th key={c.key} scope="col" className={colCls(c, c.headerClassName)}
                  aria-sort={urut && c.bisaUrut ? (urut.kunci === c.key ? (urut.naik ? "ascending" : "descending") : "none") : undefined}>
                  {urut && c.bisaUrut ? <JudulUrut kolom={c} urut={urut} testId={testId ? `${testId}-urut-${c.key}` : undefined} /> : c.header}
                </th>
              ))}
              {actions && <th scope="col" className={aksiCls}>{actionsHeader}</th>}
            </tr>
          </thead>
          <tbody>
            {state ? (
              <tr className="rt-state-row"><td colSpan={lebarBaris}>{state}</td></tr>
            ) : tampilBaris.map((row, n) => {
              const i = awal + n;   // nomor barisnya di seluruh daftar, bukan di halaman ini
              const bawah = below?.(row, i);
              const baris = (
              <tr key={keyOf(rowKey, row, i)} data-testid={tidOf(row, i)} className={clsOf(row, i) || undefined}
                tabIndex={clickable ? 0 : undefined}
                onClick={clickable ? () => onRowClick(row) : undefined}
                onKeyDown={clickable ? (e) => { if (e.key === "Enter" && e.target === e.currentTarget) onRowClick(row); } : undefined}>
                {tampil.map((c) => {
                  const isi = cellOf(c, row, i);
                  return <td key={c.key} title={tipOf(isi)} className={colCls(c, `${c.className || ""}${c.key === buka ? " rt-buka" : ""}`.trim())} style={c.lebar ? { maxWidth: c.lebar } : undefined}>{isi}</td>;
                })}
                {actions && <td className={aksiCls} onClick={(e) => e.stopPropagation()}>{actions(row)}</td>}
              </tr>
              );
              // `below` dipakai → bungkusnya tetap, supaya baris (dan fokus tombolnya) tidak dipasang ulang saat dibuka/ditutup.
              return below
                ? <Fragment key={keyOf(rowKey, row, i)}>{baris}{bawah && <tr className="rt-below"><td colSpan={lebarBaris}>{bawah}</td></tr>}</Fragment>
                : baris;
            })}
          </tbody>
        </table>
      </div>
      </div>
      </>
    );
  }

  return (
    <div ref={bingkai} className={`rt ${cards ? "rt-mode-cards" : "rt-mode-table"} ${className}`.trim()} data-testid={testId}>
      {body}
      {footer}
      {!state && hal.pager}
    </div>
  );
}
