// Tombol cepat "/" = langsung ke kotak cari daftar yang sedang dilihat (jendela teratas bila ada, kalau tidak halamannya).
// Dipasang oleh `SearchInput`; pendengarnya satu untuk seluruh aplikasi, berapa pun kotak cari yang tampil.
import { useEffect } from "react";

let pemakai = 0;
const sedangMengetik = (el) => !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

export function keKotakCari(e) {
  if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || sedangMengetik(e.target)) return;
  const jendela = [...document.querySelectorAll('[role="dialog"]')].pop();
  const kotak = [...(jendela || document).querySelectorAll(".kn-toolbar .search-box input")].find((i) => i.getClientRects().length > 0);
  if (!kotak) return;
  e.preventDefault();   // tanpa ini tanda "/" ikut terketik
  kotak.focus();
  kotak.select();
}

export default function useTombolCari() {
  useEffect(() => {
    pemakai += 1;
    if (pemakai === 1) document.addEventListener("keydown", keKotakCari);
    return () => {
      pemakai -= 1;
      if (pemakai === 0) document.removeEventListener("keydown", keKotakCari);
    };
  }, []);
}
