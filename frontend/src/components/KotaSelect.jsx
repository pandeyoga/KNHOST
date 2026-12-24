import { useMemo, useState } from "react";
import KNSelect from "./KNSelect";
import { useSites } from "./SiteSelect";

/**
 * G1-D (keputusan pemilik Sales 8) — sales memilih KOTA, bukan lokasi/gudang: kota → lokasi → gudang. Stok dan alokasi
 * memakai semua lokasi di kota itu. Nama kota diseragamkan server (`city_key`/`city_name` di `GET /warehouse-sites`).
 */
export function daftarKota(sites = []) {
  const per = new Map();
  sites.forEach((s) => {
    if (!s.city_key || s.active === false) return;
    if (!per.has(s.city_key)) per.set(s.city_key, { key: s.city_key, name: s.city_name || s.city_key, sites: [] });
    per.get(s.city_key).sites.push({ id: s.id, name: s.name });
  });
  return [...per.values()].sort((a, b) => a.name.localeCompare(b.name, "id"));
}

/** Kota satu lokasi — data lama hanya menyimpan `site_id`. "" bila lokasinya tidak dikenal. */
export const kotaDariLokasi = (sites, siteId) => (siteId && (sites || []).find((s) => s.id === siteId)?.city_key) || "";

/** Kota yang masih bisa dipakai. Daftar belum termuat (HP tanpa sinyal) = percaya kota tersimpan. */
export const kotaDikenal = (kota, key) => (key && (!kota.length || kota.some((k) => k.key === key)) ? key : "");

/** Konteks kota jualan (POS komputer & HP). `awal` = {city, site_id}: kota tersimpan menang, lalu kota lokasi lama. */
export function useKotaJual(awal = {}) {
  const sites = useSites();
  const [pilih, setCity] = useState(awal.city || "");
  const kota = useMemo(() => daftarKota(sites), [sites]);
  const city = kotaDikenal(kota, pilih) || kotaDariLokasi(sites, awal.site_id);
  return { city, setCity, cityName: kota.find((k) => k.key === city)?.name || "" };
}

/** Nama kota ("Lokasi") + lokasi satu pesanan. Pesanan lama hanya menyimpan lokasi: kotanya kota lokasi itu. */
export function useTempatPesanan() {
  const sites = useSites();
  return (o) => {
    const site = sites.find((s) => s.id === o?.fulfillment_site_id);
    const key = o?.fulfillment_city || site?.city_key;
    return { kota: sites.find((s) => key && s.city_key === key)?.city_name || "", lokasi: site?.name || "" };
  };
}

export default function KotaSelect({ value, onChange, label = "Lokasi", testId = "kota-select" }) {
  const kota = daftarKota(useSites());
  return (
    <label className="block" data-testid={`${testId}-wrap`}>
      <span className="field-label">{label} *</span>
      <KNSelect data-testid={testId} className="field" value={value || ""} placeholder="Pilih kota"
        onValueChange={(v) => onChange?.(v)} options={kota.map((k) => ({ value: k.key, label: k.name }))} />
    </label>
  );
}
