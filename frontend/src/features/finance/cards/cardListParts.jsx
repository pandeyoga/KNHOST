/**
 * cardListParts (G4-A, Kartu Bagian 1 — E1/E3) — bagian bersama DAFTAR kartu pelanggan & pemasok.
 *
 *  · `useTampilKartu(kunci)` — saringan "Tampilkan: Semua | Terbuka" (bawaan Semua: pemilik minta riwayat lama ikut),
 *    tersimpan per sesi di `sessionStorage` `kn_kartu_tampil:<kunci>`; baca/tulis dalam try/catch (jendela privat,
 *    situs diblokir → tetap Semua, tanpa galat).
 *  · `useCardList(endpoint, …)` — daftar berhalaman di SERVER (`hooks/usePagedList`, 10 per halaman, cari terdebounce);
 *    `params[stateParam] = tampil` hanya bila daftar punya saringan; ganti Tampilkan / cari / params → halaman 1.
 *    `hasMore` = `has_more` server bila ada, selain itu dari `total` (jadwal tagihan tidak mengirim `has_more`).
 *  · `CardListBar` — kotak cari + dropdown Tampilkan + "N <label>" (bilah daftar, `04_POLA_UI` §2.A; dropdown, bukan chip).
 *  · `CardListBody` — memuat / galat (coba lagi) / kosong ("Belum ada …" atau "Tidak ada … terbuka.") dibedakan.
 *  · `CardListFoot` — `KNPager` (pembungkus `PaginationBar` baku).
 *  · `ItemRow` + `CardItemLines` — baris barang SEBARIS di bawah baris dokumen (`<td colSpan>` menjorok, `PreviewLines
 *    dense` huruf 12), sehingga tabel dokumen tetap ≤ 7 kolom dan muat di pop-up (±1.370 px) maupun halaman CRM
 *    (±686 px) tanpa gulir mendatar. Lebih dari 20 barang → "+n barang lagi" membuka pratinjau dokumen.
 * Nilai uang tampil lewat `formatCurrency` di pemanggil: penanda redaktor server ("••••") → "Rp ••••"; kolom tidak
 * pernah disembunyikan (12-NM-07).
 */
import { useCallback, useMemo, useState } from "react";
import KNSelect from "../../../components/KNSelect";
import KNPager from "../../../components/KNPager";
import ErrorNotice from "../../../components/ErrorNotice";
import { SearchBox } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { PreviewLines } from "../../documents/preview/previewParts";

export const KARTU_PER_HALAMAN = 10;
export const TAMPIL_OPSI = [{ value: "all", label: "Semua" }, { value: "open", label: "Terbuka" }];
const kunciSesi = (k) => `kn_kartu_tampil:${k}`;

function bacaTampil(kunci) {
  if (!kunci) return "all";
  try {
    const v = window.sessionStorage.getItem(kunciSesi(kunci));
    return v === "open" ? "open" : "all";
  } catch (_) {
    return "all";
  }
}

function tulisTampil(kunci, v) {
  if (!kunci) return;
  try { window.sessionStorage.setItem(kunciSesi(kunci), v); } catch (_) { /* penyimpanan sesi tidak tersedia */ }
}

/** [tampil, setTampil] — "all" | "open", tersimpan per sesi per kunci daftar. */
export function useTampilKartu(kunci) {
  const [tampil, setState] = useState(() => bacaTampil(kunci));
  const set = useCallback((v) => {
    const val = v === "open" ? "open" : "all";
    setState(val);
    tulisTampil(kunci, val);
  }, [kunci]);
  return [tampil, set];
}

export function TampilSelect({ value, onChange, testId }) {
  return (
    <span className="flex items-center gap-1 text-fs-12 text-kn-text-2">
      Tampilkan
      <KNSelect value={value} onValueChange={onChange} options={TAMPIL_OPSI} className="field w-28" data-testid={testId} />
    </span>
  );
}

/** Daftar kartu berhalaman di server. Mengembalikan isi `usePagedList` + `raw` (badan jawaban), `tampil`, `q`. */
export function useCardList(endpoint, { tampilKey = null, stateParam = "state", params = {}, enabled = true } = {}) {
  const [tampil, setTampil] = useTampilKartu(tampilKey);
  const [q, setQ] = useState("");
  const paramsKey = JSON.stringify(params || {});
  const allParams = useMemo(() => ({ ...JSON.parse(paramsKey), ...(tampilKey ? { [stateParam]: tampil } : {}) }),
    [paramsKey, tampilKey, stateParam, tampil]);
  const list = usePagedList(endpoint, { pageSize: KARTU_PER_HALAMAN, params: allParams, search: q, enabled });
  const raw = list.raw;
  const hasMore = raw && typeof raw.has_more === "boolean" ? raw.has_more : list.page * list.pageSize < list.total;
  const { setPage } = list;
  const next = useCallback(() => setPage((p) => (hasMore ? p + 1 : p)), [setPage, hasMore]);
  return { ...list, hasMore, next, tampil, setTampil, q, setQ };
}

export function CardListBar({ testId, label, total = 0, q = "", onQ, tampil, onTampil, placeholder = "Cari nomor atau barang", children }) {
  return (
    <div className="mb-1 flex flex-wrap items-center gap-2" data-testid={`${testId}-bar`}>
      {onQ ? (
        <SearchBox value={q} onChange={onQ} placeholder={placeholder} testId={`${testId}-search`}>
          {onTampil && <TampilSelect value={tampil} onChange={onTampil} testId={`${testId}-tampil`} />}
        </SearchBox>
      ) : (
        onTampil && <div className="filter-bar"><TampilSelect value={tampil} onChange={onTampil} testId={`${testId}-tampil`} /></div>
      )}
      <span className="whitespace-nowrap text-fs-12 text-kn-text-2" data-testid={`${testId}-count`}>{total} {label}</span>
      {children}
    </div>
  );
}

export function CardListBody({ list, testId, empty, emptyOpen, children }) {
  if (list.error) return <ErrorNotice message={list.error} onRetry={list.refresh} testId={`${testId}-error`} />;
  if (list.loading && !list.items.length) {
    return <p className="py-4 text-center text-fs-12 text-kn-text-2" role="status" data-testid={`${testId}-loading`}>Memuat…</p>;
  }
  if (!list.items.length) {
    return (
      <p className="py-3 text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>
        {list.tampil === "open" && emptyOpen ? emptyOpen : empty}
      </p>
    );
  }
  return children;
}

/** Kaki halaman = `KNPager` (pembungkus `PaginationBar` baku; tidak tampil bila satu halaman). Tanpa tombol Unduh:
 *  kartu adalah ringkasan per pihak — unduhan daftar lewat layar sumbernya (Pusat Export). */
export function CardListFoot({ list, testId, label }) {
  return (
    <KNPager page={list.page} pageSize={list.pageSize} total={list.total} onChange={list.setPage}
      loading={list.loading} testId={`${testId}-pager`} label={label} />
  );
}

/** Baris barang menjorok di bawah baris dokumen. */
export function ItemRow({ colSpan, testId, children }) {
  return (
    <tr data-testid={testId} className="bg-kn-neutral-soft">
      <td colSpan={colSpan} className="pb-2 pl-6 pt-0">{children}</td>
    </tr>
  );
}

export function CardItemLines({ columns, rows, more = 0, onMore, testId, empty = "Tanpa baris barang." }) {
  return (
    <div data-testid={testId}>
      <PreviewLines dense columns={columns} rows={rows} testId={`${testId}-lines`} empty={empty} />
      {more > 0 && (
        <button type="button" className="link-button text-fs-12" data-testid={`${testId}-more`} onClick={onMore}>
          +{more} barang lagi
        </button>
      )}
    </div>
  );
}
