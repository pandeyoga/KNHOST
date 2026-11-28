// Fase `manajer` — Meja Saya manajer (manager@).
const L = require("./lib_mg3.js");
const { sesi, view, log, tid } = L;
module.exports = async (browser, langkah) => {
  log("\n=== FASE manajer ===");
  const { p } = await sesi(browser, "manager@kainnusantara.id");
  await view(p, "my-desk");
  const A = { akun: "manager@", layar: "Meja Saya", p: "my-desk" };
  await langkah(p, { ...A, nama: "01_manajer_so_pratinjau", q: "so_acc", pola: /SO-00006/, apa: "pop-up pratinjau pesanan SO-00006 (kredit), tombol kaki Putuskan" });
  await langkah(p, { ...A, nama: "02_manajer_so_keputusan_kredit", q: "so_acc", pola: /SO-00006/, tombol: "my-desk-detail-action", apa: "dialog keputusan SO di tempat, chip jenis langkah kredit" });
  await langkah(p, { ...A, nama: "03_manajer_so_keputusan_harga_khusus", q: "so_acc", pola: /SO-00007/, tombol: "my-desk-detail-action", apa: "dialog keputusan SO, chip harga khusus" });
  await langkah(p, { ...A, nama: "04_manajer_po_pratinjau", q: "po_acc", pola: /PO-00002/, apa: "pratinjau PO besar menunggu ACC" });
  await langkah(p, { ...A, nama: "05_manajer_po_keputusan", q: "po_acc", pola: /PO-00002/, tombol: "my-desk-detail-action", apa: "dialog keputusan PO" });
  await langkah(p, { ...A, nama: "06_manajer_harga_khusus_pratinjau", q: "harga_khusus", pola: /SO-00007/, apa: "pratinjau harga khusus" });
  await langkah(p, { ...A, nama: "07_manajer_harga_khusus_keputusan", q: "harga_khusus", pola: /SO-00007/, tombol: "my-desk-detail-action", apa: "dialog keputusan harga khusus" });
  await p.context().close();
};
