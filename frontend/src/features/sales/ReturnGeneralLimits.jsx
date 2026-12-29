/**
 * ReturnGeneralLimits (KF-T2) — bagian "Batas retur umum" di Penjualan › Retur › Kebijakan Retur.
 *
 * Dulu panel "Asumsi retur" menulis `PUT /api/settings` langsung ke dokumen pengaturan (tanpa riwayat, alasan, jadwal,
 * dan tanpa lapisan per PT). Kini kartu Pusat Pengaturan yang DIKUNCI ke lima kunci `returns.*` — mesin yang sama dengan
 * Pengaturan (`useSettingsBrowser` + `SettingsBrowser`, pola Komisi & Insentif), bukan form kedua. Pelaku yang tidak
 * boleh membaca kunci itu melihat satu baris hanya-baca dari `GET /api/settings/effective` (kunci `returns.*` dibuka untuk
 * semua pengguna, `sensitif_baca=False`); Pusat Pengaturan tidak diminta sama sekali bila izinnya tidak ada (G2-B).
 */
import { useEffect, useState } from "react";
import { Info } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { HelpTip } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import { canCurrent } from "../../config/roles";
import { SettingsBrowser, SettingsNotice, useSettingsBrowser } from "../settings/config/SettingsHub";

export const RETURN_LIMIT_GROUPS = ["retur"];
export const RETURN_LIMIT_KEYS = [
  "returns.customer_window_days", "returns.supplier_window_days", "returns.supplier_reminder_days",
  "returns.bill_first", "returns.grade_price_factors",
];

const PENJELASAN = "Batas pelanggan dihitung dari tanggal surat jalan, batas pemasok dari tanggal roll diterima gudang; keduanya "
  + "terpisah. Yang dinilai tanggal pengajuan (pelanggan) dan tanggal klaim dikirim (pemasok). Hangtag hilang atau kain "
  + "dipotong hanya dicatat sebagai peringatan; Finance memutus saat penyelesaian. Kebijakan di daftar atas boleh menimpa "
  + "batas pelanggan ini.";

/** Baris hanya-baca bagi yang tidak membuka Pusat Pengaturan. */
function ReadOnlyLimits() {
  const [r, setR] = useState(null);
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/settings/effective`)
      .then((res) => { if (alive) setR(res.data?.returns || {}); })
      .catch(() => { if (alive) setR({}); });
    return () => { alive = false; };
  }, []);
  if (!r || r.customer_window_days == null || r.supplier_window_days == null) return null;
  return (
    <p className="flex items-start gap-2 text-fs-13 text-kn-neutral" data-testid="return-limits-readonly">
      <Info size={14} className="mt-0.5 shrink-0 text-kn-action" />
      <span>
        Batas retur umum: pelanggan {r.customer_window_days} hari sejak diterima toko · pemasok {r.supplier_window_days} hari
        sejak barang diterima.
      </span>
    </p>
  );
}

/** Pemegang izin baca pengaturan, atau yang boleh mengubah kunci retur ini (sama dengan pemeriksaan server). */
const bolehBaca = () => canCurrent("settings", "view") || canCurrent("sales_return", "policy");

function KartuBatas({ selectedEntity, entities }) {
  const s = useSettingsBrowser({ selectedEntity, groupIds: RETURN_LIMIT_GROUPS, includeKeys: RETURN_LIMIT_KEYS });
  if (s.denied || (!s.loading && !s.error && s.groups.length === 0)) return <ReadOnlyLimits />;
  return (
    <>
      <SettingsNotice s={s} />
      <SettingsBrowser s={s} entities={entities} groupNav="chips" tanpaCari />
    </>
  );
}

export default function ReturnGeneralLimits({ selectedEntity, entities = [] }) {
  return (
    <section className="cfg-hub cfg-group-view mt-4" data-testid="return-general-limits">
      <ListToolbar judul="Batas retur umum"><HelpTip text={PENJELASAN} testId="return-limits-help" label="Tentang batas retur umum" /></ListToolbar>
      {bolehBaca() ? <KartuBatas selectedEntity={selectedEntity} entities={entities} /> : <ReadOnlyLimits />}
    </section>
  );
}
