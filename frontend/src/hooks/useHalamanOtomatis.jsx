/**
 * useHalamanOtomatis — daftar yang datanya SUDAH dimuat semua di layar dan lebih dari 25 baris dibagi halaman sendiri (T-11, T-18;
 * INV-UI-19). Dipanggil `ResponsiveTable`; layar tidak memasang apa-apa.
 *
 * Yang dijaga:
 *  · daftar yang halamannya dari server atau dari layar tidak dibagi dua kali (`footer` berisi pager, atau `halaman={false}`);
 *  · unduhan, jumlah, kaki "Total", dan pilihan banyak baris tetap memakai semua baris: yang dibagi hanya yang digambar. `terpilih(baris)`
 *    membuat jumlah yang dipilih, termasuk di halaman lain, tertulis di sebelah pager;
 *  · halaman tetap saat daftar disegarkan, sebuah baris masuk, atau sebuah baris dihapus; kembali ke halaman 1 saat pencarian, saringan,
 *    atau urutan berganti;
 *  · baris yang dibuka lewat tautan (`row-focus`) atau yang rinciannya sedang terbuka (`activeKey`) membawa halamannya ikut ke sana;
 *  · dicetak = semua baris;
 *  · tabel isian (sebagian besar barisnya berisi kotak isian) tidak dibagi, supaya tidak ada isian yang tersembunyi atau hilang.
 */
import { isValidElement, useEffect, useLayoutEffect, useState } from "react";
import { flushSync } from "react-dom";
import KNPager from "../components/KNPager";
import PaginationBar from "../components/PaginationBar";

export const BARIS_PER_HALAMAN = 25;
const ISIAN = 'input:not([type="checkbox"]):not([type="radio"]):not([type="hidden"]), textarea, select, [role="combobox"]';

/** Ada pager di dalam kaki tabel dari layar? Elemen ditelusuri; komponen pager buatan layar tetap wajib `halaman={false}`. `KNPager` yang
 *  isinya satu halaman tidak menggambar apa-apa, jadi dianggap tidak ada (daftar 36 baris di layar yang memakai 50 per halaman). */
export function adaPager(node) {
  if (Array.isArray(node)) return node.some(adaPager);
  if (!isValidElement(node)) return false;
  return node.type === PaginationBar || (node.type === KNPager ? (node.props.total || 0) > node.props.pageSize : adaPager(node.props.children));
}

/** Halaman sesudah isi daftar berubah. `lama`/`baru` = kunci baris berurutan. Baris yang sedang dilihat (dan satu halaman di atasnya) masih
 *  di sekitar tempatnya → tetap; bila sebagian besar pindah atau hilang, daftarnya memang lain → halaman 1. */
export function halamanSesudah(lama, baru, halaman, per = BARIS_PER_HALAMAN) {
  // "Muat berikutnya" ditekan di halaman terakhir: lanjut ke halaman yang memuat baris barunya.
  if (lama.length > 0 && baru.length > lama.length && halaman === Math.ceil(lama.length / per) && lama.every((k, i) => k === baru[i])) return Math.floor(lama.length / per) + 1;
  if (halaman <= 1) return 1;
  const awal = Math.max(0, (halaman - 2) * per), tempat = new Map(baru.map((k, i) => [k, i]));
  const dilihat = lama.slice(awal, halaman * per);
  const tetap = dilihat.filter((k, i) => tempat.has(k) && Math.abs(tempat.get(k) - (awal + i)) < per).length;
  return tetap * 2 >= dilihat.length ? Math.min(halaman, Math.max(1, Math.ceil(baru.length / per))) : 1;
}

const samaUrut = (a, b) => a === b || (a.length === b.length && a.every((k, i) => k === b[i]));

export default function useHalamanOtomatis({ list, kunci, aktif, sasaran, terpilih, wadah, testId, label }) {
  const per = BARIS_PER_HALAMAN, banyak = aktif && list.length > per;
  const [st, setSt] = useState({ halaman: 1, kunci: [], sasaran: "" });
  const [isian, setIsian] = useState(false);
  const [cetak, setCetak] = useState(false);

  // Disesuaikan saat menggambar (bukan sesudahnya), jadi halaman yang salah tidak pernah sempat terlihat. Daftar yang sementara kosong
  // karena sedang dimuat ulang tidak menghapus ingatan halamannya.
  let { halaman } = st;
  if (banyak) {
    const semua = list.map(kunci), tuju = sasaran && semua.includes(sasaran) ? sasaran : "";
    if (!samaUrut(st.kunci, semua) || tuju !== st.sasaran) {
      if (!samaUrut(st.kunci, semua)) halaman = halamanSesudah(st.kunci, semua, halaman, per);
      if (tuju && tuju !== st.sasaran) halaman = Math.floor(semua.indexOf(tuju) / per) + 1;
      setSt({ halaman, kunci: semua, sasaran: tuju });
    }
  } else if (aktif && list.length > 0 && st.kunci.length > 0) setSt({ halaman: 1, kunci: [], sasaran: "" });   // disaring menjadi sedikit: mulai lagi dari awal

  // Tabel isian: dinilai dari baris yang tergambar. Berhenti menjadi tabel isian hanya bila tidak ada isian sama sekali.
  useLayoutEffect(() => {
    if (!banyak || !wadah.current) return;
    const baris = [...wadah.current.querySelectorAll(".table-container > table > tbody > tr:not(.rt-below), .rt-cards > .rt-card")];
    const berisi = baris.filter((r) => r.querySelector(ISIAN)).length;
    if (!isian && baris.length > 0 && berisi * 2 >= baris.length) setIsian(true);
    else if (isian && berisi === 0) setIsian(false);
  });

  useEffect(() => {
    if (!banyak) return undefined;
    const buka = () => flushSync(() => setCetak(true)), tutup = () => setCetak(false);
    window.addEventListener("beforeprint", buka); window.addEventListener("afterprint", tutup);
    return () => { window.removeEventListener("beforeprint", buka); window.removeEventListener("afterprint", tutup); };
  }, [banyak]);

  if (!banyak || isian) return { baris: list, awal: 0, pager: null };
  const awal = (halaman - 1) * per, tampil = cetak ? list : list.slice(awal, awal + per);
  const dipilih = terpilih ? list.filter(terpilih).length : 0, diSini = dipilih ? tampil.filter(terpilih).length : 0;
  const pager = (
    <KNPager page={halaman} pageSize={per} total={list.length} onChange={(n) => setSt((x) => ({ ...x, halaman: n }))}
      testId={testId ? `${testId}-halaman` : "rt-halaman"} label={label}
      catatan={dipilih > 0 ? `${dipilih} dipilih${dipilih > diSini ? `, ${dipilih - diSini} di halaman lain` : ""}` : ""} />
  );
  return { baris: tampil, awal: cetak ? 0 : awal, pager };
}
