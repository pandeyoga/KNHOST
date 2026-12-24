/**
 * isianBerubah — apakah pengguna sudah mengubah isian di dalam satu jendela? (dipakai `FormModal`)
 *
 * Dibaca dari isian yang TAMPIL (kotak teks, pilihan, tanggal, centang), jadi berlaku untuk semua form tanpa perubahan di
 * layarnya. Yang TIDAK dihitung: kotak cari/saring, isian tersembunyi, dan apa pun di dalam `[data-bukan-isian]`.
 * Isian baru yang masih kosong (baris tambahan, tab lain) juga tidak dihitung.
 */
const ISIAN = "input, textarea, select, [role=combobox], [role=checkbox], [role=switch], [role=radio], [aria-pressed], [data-isian]";
const LEWATI = ".search-box, .search-wrap, [data-bukan-isian]";
const BUKAN_JENIS = new Set(["hidden", "button", "submit", "reset", "image", "search"]);

function nilai(el) {
  const tag = el.tagName;
  if (tag === "INPUT") {
    if (el.type === "checkbox" || el.type === "radio") return el.checked ? "ya" : "";
    return el.value || "";
  }
  if (tag === "TEXTAREA" || tag === "SELECT") return el.value || "";
  if (el.dataset.knEmpty === "true" || el.dataset.isian === "") return "";
  const tekan = el.getAttribute("aria-checked") ?? el.getAttribute("aria-pressed");
  if (tekan !== null) return tekan === "true" ? "ya" : "";
  return (el.dataset.isian || el.textContent || "").trim();
}

/** Potret isian: Map kunci → nilai (kunci kembar diberi nomor urut). */
export function rekamIsian(kartu) {
  const hasil = new Map();
  if (!kartu) return hasil;
  const kali = {};
  kartu.querySelectorAll(ISIAN).forEach((el) => {
    if ((el.tagName === "INPUT" && BUKAN_JENIS.has(el.type)) || el.closest(LEWATI)) return;
    const dasar = [el.dataset.testid, el.name, el.id, el.tagName].find(Boolean);
    kali[dasar] = (kali[dasar] || 0) + 1;
    hasil.set(`${dasar}#${kali[dasar]}`, nilai(el));
  });
  return hasil;
}

/** true bila ada isian yang nilainya berbeda (isian kosong yang baru muncul/hilang tidak dihitung). */
export function isianBeda(awal, kini) {
  for (const [k, v] of kini) if ((awal.get(k) || "") !== v) return true;
  for (const [k, v] of awal) if (v && !kini.has(k)) return true;
  return false;
}
