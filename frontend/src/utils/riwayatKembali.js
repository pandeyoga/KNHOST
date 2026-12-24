/**
 * riwayatKembali — tombol **Kembali** di HP = lapisan/layar SEBELUMNYA, bukan keluar aplikasi.
 *
 * MASALAH: aplikasi ini satu halaman tanpa riwayat peramban (`replaceState`), jadi satu tekan Kembali di HP menutup
 * seluruh aplikasi — termasuk saat form yang sudah diisi atau lembar rincian sedang terbuka.
 *
 * CARA KERJA: tiap hal yang bisa "dimundurkan" (jendela, lembar, pindah layar, pindah tab) mendaftarkan satu langkah.
 * Tekan Kembali menjalankan langkah TERAKHIR saja. Langkah yang selesai dengan cara lain (tombol tutup, simpan) dicabut;
 * catatan peramban yang tersisa dipakai ulang oleh langkah berikutnya, jadi riwayat tidak menumpuk.
 *
 *   const cabut = daftarKembali(() => tutup());   // `return false` = belum jadi mundur (mis. masih bertanya)
 *
 * Jendela tidak perlu memanggil ini sendiri: `useEscapeClose` sudah mendaftarkannya (Esc di komputer = Kembali di HP).
 * Hanya aktif di layar ≤ 900 px atau aplikasi terpasang; di komputer tombol Kembali peramban tidak diubah.
 */
const langkah = [];
let dalam = 0;
let terpasang = false;

export function kembaliAktif() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return Boolean(window.matchMedia("(max-width: 900px)").matches || window.matchMedia("(display-mode: standalone)").matches);
}

const catat = () => {
  dalam += 1;
  window.history.pushState({ ...(window.history.state || {}), knLangkah: dalam }, "");
};

function saatKembali(e) {
  const kini = Number(e.state?.knLangkah) || 0;
  if (kini > dalam) { dalam = kini; return; }        // tombol Maju: tidak mengulang apa pun
  dalam = kini;
  const teratas = langkah[langkah.length - 1];
  if (!teratas) {
    if (dalam > 0) { const sisa = dalam; dalam = 0; window.history.go(-sisa); }
    return;
  }
  if (teratas.jalan() === false) { catat(); return; }
  const i = langkah.indexOf(teratas);
  if (i >= 0) langkah.splice(i, 1);
  window.dispatchEvent(new Event("kn-alamat-segarkan"));   // alamat ditulis ulang sesuai layar yang tampil
}

/** Daftarkan satu langkah mundur. Kembalikan pencabutnya (aman dipanggil berkali-kali). */
export function daftarKembali(jalan) {
  if (!kembaliAktif()) return () => {};
  if (!terpasang) {
    terpasang = true;
    dalam = Number(window.history.state?.knLangkah) || 0;
    window.addEventListener("popstate", saatKembali);
  }
  const butir = { jalan };
  langkah.push(butir);
  if (dalam < langkah.length) catat();
  return () => { const i = langkah.indexOf(butir); if (i >= 0) langkah.splice(i, 1); };
}

/** Untuk uji: jumlah langkah yang sedang terdaftar. */
export const jumlahLangkah = () => langkah.length;
