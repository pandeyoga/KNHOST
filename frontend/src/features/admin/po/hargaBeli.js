/** PP-07 — harga beli satu barang dari satu pemasok, dibaca dari pencari yang sama dengan yang dipakai server saat PO disimpan. Dipakai form
    Buat PO, revisi PO, dan kontrak pembelian: tidak ada layar pembelian yang mengisi harganya sendiri dari data barang. */
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatCurrency, formatDecimal, formatQty, isMasked } from "../../../utils/formatters";

/** `termasukPpn` = dasar PPN yang dipakai formnya (null = dasar sumbernya). Tidak berhak = kalimat dari server, bukan "harganya belum ada". */
export const cariHarga = ({ pemasok, barang, jumlah = 0, satuan = "", pt = "", perkiraan = 0, termasukPpn = null }) => axios.get(`${API}/purchase-orders/resolve-sourcing`, {
  params: { supplier_id: pemasok || "", product_id: barang, qty: Number(jumlah) || 0, unit: satuan || "", ...(perkiraan > 0 ? { perkiraan } : {}), ...(pt && pt !== "all" ? { entity_id: pt } : {}),
    ...(typeof termasukPpn === "boolean" ? { termasuk_ppn: termasukPpn } : {}) },
}).then((r) => r.data || {}).catch((e) => {
  if (e?.response?.status !== 403) throw e;
  return { source: "", price: 0, discount_percent: 0, note: apiErrorText(e, "Anda belum berhak melihat harga beli barang ini. Minta bagian pembelian membuat PO-nya.") };
});

/** PPN PO ke pemasok ini selama belum dipilih orang, sama dengan server: `tax_mode` "non_ppn" untuk pemasok bukan PKP, dan `note` sebabnya. */
export const PAJAK_KOSONG = { tax_mode: "", note: "" };
export const cariPajak = ({ pemasok, pt = "" }) => (!pemasok ? Promise.resolve(PAJAK_KOSONG)
  : axios.get(`${API}/purchase-orders/supplier-tax`, { params: { supplier_id: pemasok, ...(pt && pt !== "all" ? { entity_id: pt } : {}) } })
    .then((r) => ({ tax_mode: r.data?.tax_mode || "", note: r.data?.note || "" })).catch(() => PAJAK_KOSONG));
/** Harga PO ini bila dijadikan tanpa PPN, dari hitungan yang dipakai saat revisinya disimpan: `{product_id: {before, after}}`; tidak terbaca = null. */
export const cariTanpaPpn = (poId) => axios.get(`${API}/purchase-orders/${poId}/price-without-ppn`)
  .then((r) => Object.fromEntries((r.data?.items || []).map((x) => [x.product_id, x]))).catch(() => null);
export const TANPA_PPN = { value: "non_ppn", label: "Tanpa PPN (pemasok bukan PKP)" };

/** Harga yang ditemukan dipasang ke baris bersama diskonnya: selalu satu paket dari satu sumber. Yang diketik orang tidak ditimpa. */
export const pasangHarga = (baris, h) => (h?.source === undefined ? baris : { ...baris, asal: h, expected_grade: baris.expected_grade || h.expected_grade || "",
  ...(baris.diketik ? {} : { price: h.price || "", ...(baris.diskonDiketik ? {} : { discount_percent: h.discount_percent || 0 }) }) });

/** Pemasok atau barangnya diganti: harga dan diskon dari sumber lama dilepas saat itu juga, sebelum harga barunya ditemukan. */
export const lepasHarga = (baris) => ({ ...baris, asal: null, ...(baris.diketik ? {} : { price: "" }), ...(baris.diskonDiketik ? {} : { discount_percent: 0 }) });

/** Harga diketik orang: sumbernya kini orang itu, jadi diskon dari sumber lama dilepas (yang diketik tetap). Diskon di PO yang direvisi milik PO itu. */
export const ketikHarga = (baris, v) => ({ ...baris, price: v, diketik: true,
  ...(baris.diketik || baris.diskonDiketik || !baris.asal ? {} : { discount_percent: 0, diskonLepas: Number(baris.discount_percent) || 0 }) });
/** Kalimat untuk diskon yang dilepas itu, sampai diskonnya diketik. */
export const kalimatDiskonLepas = (b) => (b.diketik && b.diskonLepas > 0 && !b.diskonDiketik ? `Diskon ${formatDecimal(b.diskonLepas)}% dari harga sebelumnya dilepas. Isi lagi bila masih berlaku` : "");

/** Harga sesudah diskonnya, untuk dokumen yang tidak punya kolom diskon (Kontrak Pembelian). */
export const hargaBersih = (h) => (isMasked(h?.price) ? h.price : Math.round(parseDecimal(h?.price) * (100 - (Number(h?.discount_percent) || 0))) / 100 || "");

/** Pilihan "sudah / belum termasuk PPN" di isian: "yes" | "no" | "" (belum disebut). */
export const teksPpn = (v) => (v === true ? "yes" : v === false ? "no" : "");
export const dariTeksPpn = (v) => (v === "" ? null : v === "yes");
export const PILIHAN_PPN = [{ value: "no", label: "Belum termasuk PPN" }, { value: "yes", label: "Sudah termasuk PPN" }];

/** Dasar PPN form: PO tanpa PPN tidak pernah "sudah termasuk PPN" → pilihan orang → yang sudah dipakai harga ketikannya → dasar semua sumber harganya bila sama → pengaturan PT. Sama dengan
    `po_susun.harga_termasuk_ppn` di server. `hasil` = jawaban `cariHarga`. */
export function dasarPpn(form, hasil) {
  if (form.tax_mode === "non_ppn") return false;
  if (form.ppnDipilih && typeof form.price_includes_ppn === "boolean") return form.price_includes_ppn;
  const bawaan = hasil.find((h) => typeof h?.ppn_default === "boolean")?.ppn_default ?? null;
  if ((form.items || []).some((i) => i.diketik)) return typeof form.price_includes_ppn === "boolean" ? form.price_includes_ppn : bawaan;
  const tanda = [...new Set(hasil.filter((h) => adaHarga(h?.price)).map((h) => h.source_includes_ppn).filter((x) => typeof x === "boolean"))];
  return tanda.length === 1 ? tanda[0] : tanda.length ? bawaan : form.price_includes_ppn ?? null;
}

/** Harga baris sudah ada: angkanya, atau penanda "tidak tampil untuk akun Anda" (server yang mengisinya saat PO disimpan). */
export const adaHarga = (v) => isMasked(v) || parseDecimal(v) > 0;

/** Satu langkah jejak harga dari server: `{teks, harga, per, ke_harga, ke_per}`; PO lama menyimpannya sebagai kalimat utuh. */
export function kalimatLangkah(x) {
  if (!x || typeof x === "string") return x || "";
  const nilai = (h, per) => (h === undefined ? "" : `${formatCurrency(h)}${per ? ` per ${per}` : ""}`);
  return [x.teks, [nilai(x.harga, x.per), nilai(x.ke_harga, x.ke_per)].filter(Boolean).join(" menjadi ")].filter(Boolean).join(": ");
}

/** Kalimat asal harga; satuan aslinya disebut bila berbeda dari satuan pesanannya. */
export function kalimatHarga(h) {
  if (!h || !h.source) return h?.note || "";
  if (!adaHarga(h.price)) return h.note || "";
  const asal = { contract: `Harga kontrak ${h.contract_number}`, blanket: `Harga Kontrak Pembelian ${h.blanket_number}`, last_po: `Harga terakhir di ${h.source_ref}`,
    price_list: "Harga dari daftar harga pemasok", supplier_item: "Harga dari catatan lama di Barang Pemasok", pr_estimate: "Perkiraan di permintaannya, belum dari pemasok" }[h.source] || "Harga pemasok";
  const ppnBeda = typeof h.source_includes_ppn === "boolean" && h.source_includes_ppn !== h.price_includes_ppn;
  const asli = (h.source_unit && h.source_unit !== h.unit) || ppnBeda
    ? `, dihitung dari ${formatCurrency(h.source_price)} per ${h.source_unit || h.unit}${ppnBeda ? ` ${h.source_includes_ppn ? "sudah" : "belum"} termasuk PPN` : ""}` : "";
  const ppn = h.tax_mode === "non_ppn" ? ", tanpa PPN" : typeof h.price_includes_ppn === "boolean" ? `, ${h.price_includes_ppn ? "sudah" : "belum"} termasuk PPN` : "";
  const diskon = Number(h.discount_percent) > 0 ? `, diskon ${formatDecimal(h.discount_percent)}%` : "";
  const sisa = h.source === "blanket" ? `. Sisa kontrak ${formatQty(h.blanket_remaining)} ${h.blanket_unit}` : "";
  return `${asal}: ${formatCurrency(h.price)} per ${h.unit}${ppn}${diskon}${asli}${sisa}.`;
}
