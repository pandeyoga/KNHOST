/**
 * HasilCari (G7-L6) — hasil kotak cari di atas halaman Pengaturan: aturan dari semua kelompok, diubah di tempat, plus
 * tautan ke halaman yang namanya cocok. Mesin dan tampilannya sama dengan halaman aturan (`SettingsBrowser`).
 */
import { useEffect } from "react";
import { COMMISSION_EXCLUDE, COMMISSION_LINK, SettingsBrowser, SettingsNotice, useSettingsBrowser } from "../config/SettingsHub";
import HalamanCocok from "./HalamanCocok";

export default function HasilCari({ q, onQ, selectedEntity, entities }) {
  const s = useSettingsBrowser({ selectedEntity, excludeKeys: COMMISSION_EXCLUDE, cariSemua: true, hanyaCari: true, cariAwal: q });
  // Kotaknya satu: teks di kotak halaman diteruskan ke mesin, "Hapus pencarian" di hasil mengosongkan kotak halaman.
  useEffect(() => { if (s.q !== q) s.setQ(q); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  const luar = { ...s, setQ: onQ };
  return (
    <div className="cfg-hub cfg-group-view" data-testid="pengaturan-cari-hasil">
      <SettingsNotice s={s} />
      <SettingsBrowser s={luar} entities={entities} groupNav="chips" excludeLink={COMMISSION_LINK} tanpaCari
        hasilTambahan={<HalamanCocok term={s.term} />} />
    </div>
  );
}
