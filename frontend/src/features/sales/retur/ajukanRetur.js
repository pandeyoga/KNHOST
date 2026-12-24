/**
 * Isi form "Ajukan retur" (G6-C): keadaan awal, apa yang masih kurang, dan bentuk kirim ke `POST /sales-returns-form`.
 * Yang tidak ditanyakan (jenis retur, tanda dipotong, penanggung ongkir) diturunkan server; kondisi & nasib barang diputuskan QC.
 */
import { alamatSiapKirim } from "../../../utils/alamatPelanggan";
import { parseDecimal, toDecimalText } from "../../../utils/decimalInput";
import { shrinkImage } from "../../wms/grn/grnApi";

export const ISIAN_KOSONG = { pilih: {}, alasanSama: true, alasan: "", alasanProduk: {}, foto: [], wish: "", cara: "", address_id: "", date: "", notes: "" };

/** Pilihan satu roll: jumlah terisi seluruh sisanya; dikurangi bila sebagian sudah dipotong toko. */
export const pilihanRoll = (r, cara = "pilih") => ({ qty: toDecimalText(r.remaining), cara, hilang: false });

export function perProduk(rolls = []) {
  const out = new Map();
  rolls.forEach((r) => { if (!out.has(r.product_id)) out.set(r.product_id, { ...r, rolls: [] }); out.get(r.product_id).rolls.push(r); });
  return [...out.values()];
}
export const produkDipilih = (f, form) => perProduk(form?.rolls).filter((p) => p.rolls.some((r) => f.pilih[r.roll_id]));

const jumlah = (f, r) => parseDecimal(f.pilih[r.roll_id]?.qty);
export const jumlahSalah = (f, r) => !(jumlah(f, r) > 0 && jumlah(f, r) <= Number(r.remaining) + 1e-6);
export const terpotong = (f, r) => !jumlahSalah(f, r) && jumlah(f, r) < Number(r.shipped_qty) - 1e-6;

export const alasanUntuk = (f, form, produk) =>
  (f.alasanSama || produkDipilih(f, form).length < 2 ? f.alasan : (f.alasanProduk[produk] || ""));

/** Alasan penampung ("Lain-lain") baru berarti bila ditulis di catatan. */
export const butuhCatatan = (f, form) => produkDipilih(f, form).some((p) =>
  form.reasons.find((a) => a.value === alasanUntuk(f, form, p.product_id))?.butuh_catatan);

/** Yang masih harus diisi, dalam kata pengguna; kosong = siap dikirim. */
export function kekurangan(f, form, toko) {
  if (!form) return ["pesanan"];
  const roll = form.rolls.filter((r) => f.pilih[r.roll_id]);
  const cara = f.cara === "dijemput" && !alamatSiapKirim(toko, f.address_id) ? "alamat penjemputan" : "";
  const min = Number(form.photo_min || 0);
  return [
    !roll.length && "barang",
    ...roll.filter((r) => jumlahSalah(f, r)).map((r) => `jumlah roll ${r.roll_no}`),
    (!roll.length ? !f.alasan : produkDipilih(f, form).some((p) => !alasanUntuk(f, form, p.product_id))) && "alasan",
    f.foto.length < min && (min > 1 ? `foto (minimal ${min})` : "foto"),
    !f.wish && "permintaan toko",
    !f.cara ? "cara barang kembali" : cara,
    f.cara && !f.date && "tanggal",
    butuhCatatan(f, form) && !f.notes.trim() && "catatan",
  ].filter(Boolean);
}

/** Bentuk kirim + nama tiap baris untuk antrean HP. */
export function susunIsi(f, form) {
  const roll = form.rolls.filter((r) => f.pilih[r.roll_id]);
  return {
    isi: {
      order_id: form.order.id,
      items: roll.map((r) => ({ roll_id: r.roll_id, quantity: jumlah(f, r), unit: r.unit, reason: alasanUntuk(f, form, r.product_id),
        scan_method: f.pilih[r.roll_id].cara, label_missing: f.pilih[r.roll_id].hilang })),
      wish: f.wish,
      return_plan: { cara: f.cara, address_id: f.cara === "dijemput" ? f.address_id : "", date: f.date },
      photos: f.foto.map(({ name, type, data }) => ({ name, type, data })),
      notes: f.notes.trim(),
    },
    baris: roll.map((r) => `${r.product_name}, roll ${r.roll_no}`),
  };
}

/** Kode pindai/ketik → roll di pesanan ini ("Roll R-1", "R-1", atau id). */
export function cocokRoll(rolls, kode) {
  const k = String(kode || "").trim().replace(/^roll[\s:]+/i, "").toLowerCase();
  return k ? rolls.find((r) => [r.roll_no, r.roll_id].some((x) => String(x || "").toLowerCase() === k)) || null : null;
}

const bacaBase64 = (file) => new Promise((ok, gagal) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(",").pop());
  r.onerror = () => gagal(new Error("Foto tidak terbaca. Ambil ulang fotonya."));
  r.readAsDataURL(file);
});
const HP_MAKS = 1_500_000;

/** Foto dikecilkan sebelum dikirim. Di HP lebih kecil lagi: saat sinyal putus foto ikut disimpan di memori HP. */
export async function siapkanFoto(file, hp = false) {
  const { file: kecil } = await shrinkImage(file, hp ? 1280 : 2048, hp ? 0.7 : 0.85);
  if (hp && kecil.size > HP_MAKS) throw new Error("Foto terlalu besar untuk dikirim dari HP. Ambil ulang lewat tombol Ambil foto.");
  return { id: `${Date.now()}-${Math.random().toString(16).slice(2)}`, name: kecil.name || "foto.jpg", type: kecil.type || "image/jpeg", data: await bacaBase64(kecil) };
}
