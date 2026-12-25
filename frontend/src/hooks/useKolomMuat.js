/**
 * useKolomMuat — tabel yang lebih lebar dari tempatnya (tablet, layar 1366) menyesuaikan diri, bukan terpotong (P1-E, T-1).
 *
 * Urutannya: (1) kolom teks dirapatkan; (2) kolom kurang penting DILIPAT satu per satu, namanya disebut di atas tabel dan bisa
 * dibuka lagi; (3) teks boleh turun baris (angka tidak); (4) bila masih lebih, tabel digeser dengan tanda dan Aksi menempel di kanan.
 * Tidak pernah dilipat: kolom pertama, judul/nominal/lencana (`mobile`), kolom status, kolom berisi isian, dan `tetap: true`.
 * Yang dilipat lebih dulu: `mobile: "hidden"`, lalu `priority` terbesar (tanpa priority = paling tidak penting), angka terakhir.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";

const AWAL = { rapat: false, lipat: [], susun: false, geser: false };
const TETAP = new Set(["title", "amount", "badge"]);
const ISIAN = "input, select, textarea, [role=combobox]";

const bobot = (c) => (c.mobile === "hidden" ? 1000 : c.priority ?? (c.align === "right" ? 0 : c.wrap ? 60 : 99));

/** Kolom yang boleh dilipat, yang paling tidak penting lebih dulu. */
export function urutanLipat(cols) {
  return cols.map((c, i) => ({ c, i }))
    .filter(({ c, i }) => i > 0 && !c.tetap && !TETAP.has(c.mobile) && !/status|keadaan/i.test(String(c.key)))
    .sort((a, b) => bobot(b.c) - bobot(a.c) || b.i - a.i).map(({ c }) => c.key);
}

/** Nama kolom untuk keterangan "dilipat". */
export const namaKolom = (c) => c.mobileLabel || (typeof c.header === "string" && c.header) || c.key;

export default function useKolomMuat({ cols, aktif, kunciIsi }) {
  const wadah = useRef(null);
  const terakhir = useRef("");
  const [semua, setSemua] = useState(false);
  const [st, setSt] = useState(AWAL);
  const [, ukurUlang] = useState(0);

  useEffect(() => {
    if (!aktif || !wadah.current || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => ukurUlang((n) => n + 1));
    ro.observe(wadah.current);
    return () => ro.disconnect();
  }, [aktif]);

  // Diukur sebelum layar digambar, jadi kolomnya tidak berkedip. Tiap langkah hanya menambah lipatan, jadi pasti berhenti.
  useLayoutEffect(() => {
    const w = wadah.current;
    const t = aktif && w ? w.querySelector("table") : null;
    if (!t) return;
    const kunci = `${kunciIsi}|${w.clientWidth}|${semua}`;
    if (terakhir.current !== kunci) {
      terakhir.current = kunci;
      if (st !== AWAL) { setSt(AWAL); return; }
    }
    const lebih = w.scrollWidth - w.clientWidth;
    if (lebih <= 1) { if (st.geser) setSt({ ...st, geser: false }); return; }
    if (semua) { if (!st.geser) setSt({ ...AWAL, geser: true }); return; }
    if (!st.rapat) { setSt({ ...st, rapat: true }); return; }
    const kepala = [...t.querySelectorAll("thead tr:last-child th")];
    const tampil = cols.filter((c) => !st.lipat.includes(c.key));
    const berisiIsian = (i) => [...t.querySelectorAll("tbody tr")].some((r) => r.children.length > 1 && r.children[i]?.querySelector?.(ISIAN));
    let sisa = lebih;
    const tambah = [];
    for (const key of urutanLipat(cols)) {
      if (sisa <= 0) break;
      const i = tampil.findIndex((c) => c.key === key);
      if (i < 0 || berisiIsian(i)) continue;
      tambah.push(key);
      sisa -= kepala[i]?.offsetWidth || 0;
    }
    if (tambah.length) setSt({ ...st, lipat: [...st.lipat, ...tambah] });
    else if (!st.susun) setSt({ ...st, susun: true });
    else if (!st.geser) setSt({ ...st, geser: true });
  });

  return { wadah, semua, setSemua, rapat: st.rapat, lipat: st.lipat, susun: st.susun, geser: st.geser };
}
