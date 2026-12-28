/**
 * VersiWarna (VP-3) — satu warna yang datang dari beberapa pemasok, bagi yang berjualan: warnanya satu, versinya disebut nomor, dan nama pemasok
 * tidak pernah tampil. Jumlah tiap versi dan versi yang disarankan (yang terakhir dikirim ke toko ini, lalu yang cukup sendirian dengan stok
 * tertua) dihitung server (`services/versi_warna.py`); layar hanya menampilkan dan boleh memilih yang lain. Komputer dan HP memakai komponen ini.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";
import { apiErrorText } from "../utils/apiError";
import { formatCurrency, formatQty } from "../utils/formatters";
import { labelVersi } from "../utils/variants";
import ErrorNotice from "./ErrorNotice";
import FilterChips from "./FilterChips";

/** Warna ini punya versi lain? (`versi` dari kartu katalog, `versi_warna` dari server). */
export const punyaVersi = (p) => (p?.versi?.length || 0) > 1 || (p?.versi_warna?.jumlah || 0) > 1;

/** Tanya server: `items` = [{ product_id, quantity, unit, purchase_mode? }]. → { lines, problems, options, note }. */
export const tanyaVersi = async (items, { customerId = "", entityId = "", city = "", cara = "", lokasi = "" } = {}) =>
  (await axios.post(`${API}/sales-orders/preview-versi`, {
    items, customer_id: customerId, entity_id: entityId === "all" ? "" : entityId, fulfillment_city: city, fulfillment_method: cara, fulfillment_site_id: lokasi })).data;

/** Versi satu warna yang sedang dibuka. `null` selama warnanya hanya satu versi: tidak ada permintaan ke server. */
export function useVersiWarna(varian, qty, { customerId = "", entityId = "", city = "" } = {}) {
  const aktif = punyaVersi(varian);
  const id = aktif ? varian.id : "";
  const jumlah = Number(qty) > 0 ? Number(qty) : 0;
  const [k, setK] = useState({ id: "", baris: null, masalah: null, galat: "" });
  const [ulang, setUlang] = useState(0);
  useEffect(() => {
    if (!id) return undefined;
    let hidup = true;
    const t = setTimeout(() => {
      tanyaVersi([{ product_id: id, quantity: jumlah, unit: varian.base_unit }], { customerId, entityId, city })
        .then((d) => { if (hidup) setK({ id, baris: d?.lines?.[0] || null, masalah: d?.problems?.[0] || null, galat: "" }); })
        .catch((e) => { if (hidup) setK((x) => ({ id, baris: x.id === id ? x.baris : null, masalah: null, galat: apiErrorText(e, "Versi warna tidak bisa dimuat.") })); });
    }, 250);
    return () => { hidup = false; clearTimeout(t); };
  }, [id, jumlah, customerId, entityId, city, ulang]); // eslint-disable-line react-hooks/exhaustive-deps
  return aktif ? { ...(k.id === id ? k : { id, baris: null, masalah: null, galat: "" }), muatUlang: () => setUlang((n) => n + 1) } : null;
}

/** Barang yang benar-benar dipakai: pilihan orangnya, atau saran server; sebelum terjawab = versi yang tampil di kartu. */
export function versiTerpilih(varian, jawaban, pilihan = 0) {
  if (!punyaVersi(varian) || !varian.versi) return varian;
  const n = pilihan || jawaban?.baris?.chosen?.versi;
  return varian.versi.find((v) => v.versi_pemasok === n) || varian.versi.find((v) => v.id === varian.id) || varian;
}

/** Versi yang sedang dipakai tidak cukup sendirian, sedangkan versi lain ada: cara memenuhinya ditanya di checkout. */
export const versiKurang = (jawaban, nomor, qty) => {
  const v = jawaban?.masalah && jawaban.baris?.versions?.find((x) => x.versi === nomor);
  return Boolean(v) && Number(qty) > Number(v.siap) + 0.004;
};

/** Baris "2 versi warna: 800 yard dan 450 yard …" + pilihannya. `nomor` = versi yang sedang dipakai. */
export default function PilihVersi({ jawaban, nomor, onPilih, qty = 0, testId = "versi-warna" }) {
  if (!jawaban) return null;
  const { baris, galat, muatUlang } = jawaban;
  if (galat && !baris) return <ErrorNotice testId={`${testId}-galat`} message={galat} onRetry={muatUlang} />;
  if (!baris || baris.versions.length < 2) return null;
  const satuan = baris.unit;
  const dipakai = baris.versions.find((v) => v.versi === nomor);
  const kurang = versiKurang(jawaban, nomor, qty);
  return (
    <section data-testid={testId} aria-label="Versi warna">
      <p data-testid={`${testId}-teks`} className="text-fs-13 text-kn-text">{baris.text}</p>
      <FilterChips className="chips-isian mt-1.5" ariaLabel="Versi warna" value={String(nomor || "")} onChange={(k) => onPilih(Number(k))}
        options={baris.versions.map((v) => ({ key: String(v.versi), testId: `${testId}-${v.versi}`,
          label: `${v.label}, ${Number(v.siap) > 0 ? `${formatQty(v.siap)} ${satuan}` : `datang ${formatQty(v.datang)} ${satuan}`}${baris.price_differs ? `, ${formatCurrency(v.price)}` : ""}` }))} />
      {baris.chosen.reason && nomor === baris.chosen.versi && <p data-testid={`${testId}-sebab`} className="mt-1 text-fs-12 text-kn-text-2">{baris.chosen.reason}</p>}
      {kurang && <p data-testid={`${testId}-kurang`} className="mt-1 text-fs-12 text-kn-warning-text">{dipakai.label} hanya {formatQty(dipakai.siap)} {satuan}. Cara memenuhi sisanya dipilih saat checkout.</p>}
    </section>
  );
}

/** "Versi 2" di keranjang dan daftar barang; kosong bila warnanya hanya satu versi. */
export function TandaVersi({ barang, nomor, testId, className = "text-kn-text-2" }) {
  const teks = nomor ? `Versi ${nomor}` : labelVersi(barang);
  return teks ? <span data-testid={testId} className={className}>{teks}</span> : null;
}
