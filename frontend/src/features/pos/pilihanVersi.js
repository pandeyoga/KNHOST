/**
 * Pilihan versi warna di checkout (VP-3, komputer & HP). Pertanyaannya, pilihannya, dan pembagian tiap versi (`proposals`) datang dari server
 * (`services/versi_warna.py`); layar menampilkan akibatnya sebelum pesanan dibuat: keranjang yang tampil, harganya, dan yang dikirim sama.
 * Keranjang yang semua warnanya satu versi tidak menghubungi server dan tidak berubah.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { askChoice } from "../../services/confirmService";
import { punyaVersi, tanyaVersi } from "../../components/VersiWarna";
import { pilihanLotLengkap, tanyaPenyetuju } from "./PilihanLot";
import { convFactor } from "../../utils/uom";

export const JUDUL_VERSI = "Satu versi warna tidak cukup, atau pesanan ini memuat dua versi. Warnanya bisa sedikit beda.";
const KOSONG = { problems: [], options: [], note: "", lines: [], loading: false };

/** Pilihan layar → isian pesanan. */
export const isianVersi = (v) => (v?.key ? { versi_choice: v.key, versi_approval: v.key === "approved_mix" ? { approved_by: String(v.approved_by || "").trim() } : null } : {});

/** {barang: jumlah} dalam satuan keranjang yang totalnya tepat sama dengan yang dipesan: selisih pembulatan jatuh di versi yang stoknya paling
 *  longgar (aturan yang sama di `services/versi_warna.py`). null = satuannya campur, jumlah tiap versi dibulatkan sendiri. */
function bulatDi(kena, usul, m, satuan) {
  if (kena.some((i) => (i.unit || i.product.base_unit) !== satuan)) return null;
  const f = convFactor(kena[0].product, satuan) || 1, total = kena.reduce((s, i) => s + (Number(i.quantity) || 0), 0);
  const dasar = usul.reduce((s, u) => s + Number(u.quantity), 0);
  if (Math.abs(dasar / f - total) > 0.02 * usul.length) return null;
  const siap = Object.fromEntries((m.versi || []).map((v) => [v.product_id, Number(v.siap) || 0]));
  const akhir = [...usul].sort((a, b) => ((siap[b.product_id] || 0) - b.quantity) - ((siap[a.product_id] || 0) - a.quantity))[0].product_id;
  const out = Object.fromEntries(usul.filter((u) => u.product_id !== akhir).map((u) => [u.product_id, Math.floor((Number(u.quantity) / f) * 100 + 1e-6) / 100]));
  out[akhir] = Math.round((total - Object.values(out).reduce((s, n) => s + n, 0)) * 100) / 100;
  return out;
}

/** Keranjang sesudah pilihan `kunci` diterapkan. Baris versi baru meniru baris asalnya (satuan, permintaan harga: `asal_id`). */
export function terapkanVersi(cart, rencana, kunci) {
  if (!kunci || !rencana.problems.length) return cart;
  const barang = Object.fromEntries(rencana.lines.flatMap((l) => l.versions.map((v) => [v.product_id, v])));
  let hasil = cart;
  for (const m of rencana.problems) {
    const usul = m.proposals?.[kunci];
    const milik = new Set([m, ...rencana.lines.filter((l) => l.key === m.key)].flatMap((x) => x.product_ids || [x.product_id]));
    const kena = hasil.filter((i) => milik.has(i.product.id) && !i.is_sample && i.purchase_mode !== "roll");
    if (!usul?.length || !kena.length) continue;
    const contoh = kena[0], satuan = contoh.unit || contoh.product.base_unit;
    const longgar = bulatDi(kena, usul, m, satuan);
    const baru = usul.map(({ product_id, quantity }) => {
      const ada = kena.find((i) => i.product.id === product_id);
      const produk = ada?.product || { ...contoh.product, ...(barang[product_id]?.product || {}), id: product_id };
      const jumlah = longgar?.[product_id] ?? Math.round((Number(quantity) / (convFactor(produk, satuan) || 1)) * 100) / 100;
      if (ada && kena.length === usul.length && Math.abs(Number(ada.quantity) - jumlah) < 0.005) return ada;
      return { ...(ada || contoh), product: produk, quantity: jumlah, unit: satuan, ...(ada ? {} : { asal_id: contoh.product.id }) };
    });
    const letak = hasil.indexOf(contoh);
    const sisa = hasil.filter((i) => !kena.includes(i));
    hasil = [...sisa.slice(0, letak), ...baru, ...sisa.slice(letak)];
  }
  return hasil;
}

/** → { cart, rencana, pilih, setPilih, wajib, belum } : `cart` = keranjang yang dipakai layar dan dikirim. */
export function usePilihanVersi({ open, cart, customerId = "", entityId = "", city = "", cara = "", lokasi = "" }) {
  const [rencana, setRencana] = useState(KOSONG);
  const [pilih, setPilih] = useState({});
  const barang = useMemo(() => cart.filter((i) => !i.is_sample), [cart]);
  const perlu = open && barang.some((i) => punyaVersi(i.product));
  useEffect(() => { if (open) setPilih({}); }, [open]);
  useEffect(() => {
    if (!perlu) { setRencana((r) => (r === KOSONG ? r : KOSONG)); return undefined; }
    let batal = false;
    setRencana((r) => ({ ...r, loading: true }));
    const t = setTimeout(() => {
      tanyaVersi(barang.map((i) => ({ product_id: i.product.id, quantity: Number(i.quantity) || 0, unit: i.unit || i.product.base_unit, purchase_mode: i.purchase_mode || "qty" })),
        { customerId, entityId, city, cara, lokasi })
        .then((d) => { if (!batal) setRencana({ ...KOSONG, ...d }); })
        .catch(() => { if (!batal) setRencana(KOSONG); });   // pesanannya tetap ditanya server saat dibuat
    }, 350);
    return () => { batal = true; clearTimeout(t); };
  }, [perlu, barang, customerId, entityId, city, cara, lokasi]);
  const wajib = rencana.problems.length > 0;
  const kunci = wajib && rencana.options.some((o) => o.key === pilih.key) ? pilih.key : "";
  const baru = useMemo(() => terapkanVersi(cart, rencana, kunci), [cart, rencana, kunci]);
  // isi yang sama = keranjang yang sama: jawaban server yang diulang tidak menghapus pembagian kiriman yang sedang disusun
  const tetap = useRef(baru);
  const sama = baru.length === tetap.current.length && baru.every((x, n) => { const y = tetap.current[n]; return x === y || (x.asal_id && x.asal_id === y.asal_id && x.product.id === y.product.id && x.quantity === y.quantity); });
  if (!sama) tetap.current = baru;
  return { cart: baru === cart ? cart : tetap.current, rencana, pilih, setPilih, wajib, belum: wajib && !(kunci && pilihanLotLengkap(pilih)) };
}

/** Penolakan versi warna dari server (409 ber-`options`) → isian untuk dikirim ulang, atau null bila batal. */
export async function tanyaPilihanVersi(detail) {
  const key = await askChoice({ title: detail.code === "VERSI_CAMPUR" ? "Dua versi warna di satu pesanan" : "Satu versi warna tidak cukup", message: detail.message,
    testId: "versi-choice", choices: detail.options.map((o) => ({ key: o.key, label: o.label, description: o.help })) });
  if (!key) return null;
  if (key !== "approved_mix") return isianVersi({ key });
  const approved_by = await tanyaPenyetujuVersi();
  return approved_by === null ? null : isianVersi({ key, approved_by });
}

export const tanyaPenyetujuVersi = (message = "") => tanyaPenyetuju(message, { title: "Toko setuju campur versi warna?", testId: "versi-approver" });
