import KNSelect from "../../components/KNSelect";
import { daftarKota } from "../../components/KotaSelect";
import { useSites } from "../../components/SiteSelect";

/**
 * G1-D (keputusan pemilik Sales 8) — sales memilih kota; ambil sendiri tetap butuh SATU lokasi. Kota yang hanya punya
 * satu lokasi terisi sendiri. `city` kosong (data lama) = semua lokasi ditawarkan.
 */
export function useTempatAmbil(city, pilih) {
  const kota = daftarKota(useSites());
  const lokasi = city ? kota.find((k) => k.key === city)?.sites || [] : kota.flatMap((k) => k.sites);
  const site = lokasi.find((s) => s.id === pilih) || (lokasi.length === 1 ? lokasi[0] : null);
  const cityName = kota.find((k) => k.key === city || k.sites.some((x) => x.id === site?.id))?.name || "";
  return { lokasi, siteId: site?.id || "", siteName: site?.name || "", cityName };
}

export default function TempatAmbil({ lokasi, siteId, onChange, testId = "pickup-site" }) {
  return (
    <label className="block" data-testid={`${testId}-wrap`}>
      <span className="field-label">Tempat ambil *</span>
      <KNSelect data-testid={testId} className="field" value={siteId} placeholder="Pilih tempat ambil" onValueChange={onChange}
        disabled={lokasi.length === 1} options={lokasi.map((s) => ({ value: s.id, label: s.name }))} />
    </label>
  );
}
