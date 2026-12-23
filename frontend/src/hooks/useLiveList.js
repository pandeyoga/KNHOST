// DS-T9 — pembantu "data seketika" untuk layar yang memuat daftarnya sendiri (bukan `usePagedList`), spec §5.6-3 dan
// anti-tujuan §2 (tanpa spinner/kedip, saringan & "Muat berikutnya" tetap, gagal tidak mengosongkan):
// * `useLoadTurn()` — giliran muat. Tiap panggilan pemuat mengambil giliran; jawaban giliran lama diabaikan. Muat diam
//   yang menyusul muat biasa yang masih berjalan (mis. saringan baru diganti) diperlakukan sebagai muat biasa: daftar di
//   layar mungkin milik saringan lama, jadi galatnya harus tampil. Spinner dipadamkan giliran terakhir apa pun jenisnya.
// * `useFreshIds()` — id baris yang baru muncul di muat ulang diam, disorot `kn-live-fresh` selama `LIVE_FRESH_MS`.
// * `liveLimit(dimuat, bawaan)` — `limit` muat ulang diam supaya baris "Muat berikutnya" yang sudah dimuat tetap tampil.
import { useCallback, useEffect, useRef, useState } from "react";
import { LIVE_FRESH_MS } from "./useLive";

export { useLive } from "./useLive";

/** Batas atas `limit` daftar berbatas server (`pagination.clamp_limit`, 1–500). */
export const LIVE_LIMIT_MAX = 500;

/** `{limit}` untuk muat ulang diam: daftar yang sudah diperpanjang "Muat berikutnya" dimuat ulang sepanjang itu
 *  (maks. 500); daftar sepanjang halaman bawaan → `{}` (permintaan sama persis dengan muat biasa). */
export const liveLimit = (dimuat, bawaan, maks = LIVE_LIMIT_MAX) => (
  Number(dimuat) > Number(bawaan) ? { limit: Math.min(Number(dimuat), maks) } : {});

const idOf = (r) => (r && r.id !== undefined && r.id !== null && r.id !== "" ? String(r.id) : null);

/** Kelas sorot untuk baris ber-`id` yang ada di `freshIds` (id dibandingkan sebagai teks, sama dengan usePagedList). */
export const freshClass = (freshIds, id) => (
  freshIds && id !== undefined && id !== null && freshIds.has(String(id)) ? "kn-live-fresh" : "");

/**
 * Giliran muat. `turn(opts)` → `{quiet, current(), end()}`:
 * * `quiet` — benar hanya bila `opts.quiet === true` DAN tidak ada muat biasa yang sedang berjalan (penangan klik yang
 *   mengirim objek peristiwa = muat biasa);
 * * `current()` — giliran ini masih yang terbaru dan belum dibuang `dropQuiet` (jawaban boleh dipakai);
 * * `end()` — dipanggil di `finally`; benar bila giliran ini yang terakhir (pemanggil boleh memadamkan spinner).
 * `turn.dropQuiet()` — dipanggil sesudah HASIL AKSI SENDIRI digabung lokal (mis. respons ambil roll): muat ulang diam
 * yang masih berjalan mungkin membaca sebelum aksi itu, jadi jawabannya dibuang (sinyal tulisan aksi itu sendiri memuat
 * ulang sesudahnya). Muat biasa yang sedang berjalan tidak disentuh (ia pemilik spinner & saringan baru).
 */
export function useLoadTurn() {
  const ref = useRef(null);
  if (!ref.current) {
    const s = { seq: 0, biasa: 0, potong: 0 };
    const turn = (opts) => {
      const my = ++s.seq;
      const quiet = Boolean(opts && opts.quiet === true) && !s.biasa;
      if (!quiet) s.biasa = my;
      return {
        quiet,
        current: () => my === s.seq && my > s.potong,
        end: () => {
          if (my !== s.seq) return false;
          s.biasa = 0;
          return true;
        },
      };
    };
    turn.dropQuiet = () => { if (!s.biasa) s.potong = s.seq; };
    ref.current = turn;
  }
  return ref.current;
}

const KOSONG = new Set();

/** `{freshIds, markFrom(lama, baru), clear()}` — `markFrom` dipanggil hanya pada muat ulang diam. */
export function useFreshIds() {
  const [freshIds, setFreshIds] = useState(KOSONG);
  const jam = useRef(null);
  useEffect(() => () => { if (jam.current) clearTimeout(jam.current); }, []);
  const clear = useCallback(() => {
    if (jam.current) clearTimeout(jam.current);
    jam.current = null;
    setFreshIds((cur) => (cur.size ? KOSONG : cur));
  }, []);
  const markFrom = useCallback((lama, baru) => {
    const daftar = (v) => (Array.isArray(v) ? v : []);
    const ada = new Set(daftar(lama).map(idOf).filter(Boolean));
    const segar = daftar(baru).map(idOf).filter((id) => id && !ada.has(id));
    if (!segar.length) return;
    setFreshIds((cur) => new Set([...cur, ...segar]));
    if (jam.current) clearTimeout(jam.current);
    jam.current = setTimeout(() => {
      jam.current = null;
      setFreshIds(KOSONG);
    }, LIVE_FRESH_MS);
  }, []);
  return { freshIds, markFrom, clear };
}
