/**
 * potonganBayar (PP-13) — pembantu murni potongan non-kas di form Bayar pemasok: nota debit retur beli dan uang muka pemasok, untuk tagihan dan
 * kontrabon. Cermin server `ap_payment_service._usulan`: nota debit dipakai lebih dulu, lalu uang muka, dan kas mengisi sisanya. Usulannya
 * dihitung dari sisa hutang, bukan dari sisa sesudah kas: kas yang diisi penuh berarti potongannya dilewati, dan itu butuh alasan.
 */
const bulat = (v) => Math.round((Number(v) || 0) * 100) / 100;

/** Potongan yang masih muat untuk kas `kas`: `{nota, uangMuka}` (rupiah); kas 0 = usulan penuhnya. `um` = jawaban `…/tersedia` atau `…/potongan-tersedia`. */
export function usulanPotongan(um, outstanding, kas = 0) {
  if (!um) return { nota: 0, uangMuka: 0 };
  const ruang = Math.max(0, bulat(outstanding) - bulat(kas));
  const nd = um.nota_debit || {};
  const nota = nd.aktif ? bulat(Math.min(Number(nd.tersedia) || 0, ruang)) : 0;
  return { nota, uangMuka: um.aktif ? bulat(Math.min(Number(um.tersedia) || 0, Math.max(0, ruang - nota))) : 0 };
}

/** Satu potongan pilihan terhadap batas (sisa sesudah kas) dan usulannya (sisa hutang): lebih besar → tombol mati; lebih kecil → alasan wajib. */
export function cekSatuPotongan({ nama, aktif, tersedia, ruang, sisa = ruang, nilai, alasan, rp }) {
  const batas = bulat(Math.min(Number(tersedia) || 0, Math.max(0, ruang)));
  const usulan = aktif ? bulat(Math.min(Number(tersedia) || 0, Math.max(0, sisa))) : 0;
  const p = Number(nilai) || 0;
  if (p > batas + 0.005) return { usulan, batas, perluAlasan: false, blok: `Potongan ${nama} ${rp(p)} melebihi yang bisa dipakai (${rp(batas)}).` };
  const perluAlasan = p < usulan - 0.005;
  return { usulan, batas, perluAlasan, blok: perluAlasan && String(alasan || "").trim().length < 5 ? `Tulis alasan potongan ${nama} diturunkan.` : "" };
}

/** Bagian usulan yang tidak dipotong: `[{jenis, amount, nomor}]`, bentuknya sama dengan `potongan_dilewati` dari server. */
export const potonganDilewati = ({ cekNota, nota, cekUm, uangMuka, um }) => [["nota_debit", bulat((cekNota?.usulan || 0) - (Number(nota) || 0)), nomorSumber(um?.nota_debit?.sumber)],
  ["uang_muka", bulat((cekUm?.usulan || 0) - (Number(uangMuka) || 0)), nomorSumber(um?.sumber)]].filter(([, n]) => n > 0.005).map(([jenis, amount, nomor]) => ({ jenis, amount, nomor }));

/** "Tidak dipotong nota debit Rp 400.000 (DN-1) dan uang muka Rp 1.000.000 (UMP-1). Alasan: …"; "" bila tidak ada yang dilewati. */
export function kalimatDilewati(dilewati, alasan, rp) {
  if (!dilewati?.length) return "";
  const isi = dilewati.map((x) => `${x.jenis === "nota_debit" ? "nota debit" : "uang muka"} ${rp(x.amount)}${x.nomor ? ` (${x.nomor})` : ""}`).join(" dan ");
  return `Tidak dipotong ${isi}.${String(alasan || "").trim() ? ` Alasan: ${String(alasan).trim().replace(/\.$/, "")}.` : ""}`;
}

export const nomorSumber = (daftar) => (daftar || []).map((x) => x.nomor).filter(Boolean).join(", ");

/** "Dipotong nota debit Rp 400.000 (DN-1) dan uang muka Rp 1.000.000 (UMP-2)" untuk konfirmasi; "" bila tidak ada potongan. */
export function kalimatPotongan({ nota, uangMuka, um, rp }) {
  const bagian = [[nota, "nota debit", nomorSumber(um?.nota_debit?.sumber)], [uangMuka, "uang muka", nomorSumber(um?.sumber)]]
    .filter(([n]) => n > 0).map(([n, nama, nomor]) => `${nama} ${rp(n)}${nomor ? ` (${nomor})` : ""}`);
  return bagian.length ? `Dipotong ${bagian.join(" dan ")}` : "";
}
