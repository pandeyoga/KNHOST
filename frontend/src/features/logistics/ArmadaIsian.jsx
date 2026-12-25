/**
 * ArmadaIsian (P1-B, G-5) — kendaraan dan sopir satu pengiriman armada sendiri, dipakai saat membuat dan mengubahnya.
 *
 * Yang sedang di jalan tetap bisa dipilih untuk tanggal sesudah ia pulang; tanggalnya bertabrakan → diberi tahu di sini, dan server yang
 * memutus (`services/kendaraan_service.pastikan_kosong`). Mengetik plat atau nama berarti bukan kendaraan terdaftar atau akun sopir.
 */
import KNSelect from "../../components/KNSelect";
import { formatDateId } from "../../components/KNDatePicker";

const tanda = (x) => (x.status === "on_trip" ? ` (di jalan${x.jalan_sampai ? ` sampai ${formatDateId(x.jalan_sampai)}` : ""})` : x.status && x.status !== "available" ? ` (${x.status_label || x.status})` : "");
/** Pilihan kendaraan; hanya yang dirawat atau tidak aktif yang tidak bisa dipilih. */
export const pilihanKendaraan = (daftar) => (daftar || []).map((v) => ({ value: v.id, disabled: v.status === "maintenance",
  label: `${[v.plate, v.name || v.type_label].filter(Boolean).join(", ")}${tanda(v)}` }));
export const pilihanSopir = (daftar) => (daftar || []).map((u) => ({ value: u.id, label: `${u.name}${tanda(u)}` }));

/** Kalimat bila yang dipilih masih di jalan pada `tanggal` ("" = belum diisi); "" bila tidak bertabrakan. */
export function bentrokJalan(x, tanggal) {
  if (x?.status !== "on_trip" || (tanggal && x.jalan_sampai && tanggal > x.jalan_sampai)) return "";
  return `${x.plate || x.name} sedang di jalan${x.jalan_sampai ? ` sampai ${formatDateId(x.jalan_sampai)}` : ""}. Pilih tanggal sesudahnya, atau pilih yang lain.`;
}

const Bentrok = ({ teks, testId }) => (teks ? <p className="text-fs-13 text-kn-warning-text" role="status" data-testid={testId}>{teks}</p> : null);

export default function ArmadaIsian({ nilai, ubah, armada, tanggal = "", namaTes, semula = {} }) {
  const { vehicles = [], drivers = [] } = armada || {};
  const pakai = vehicles.find((v) => v.id === nilai.vehicle_id);
  const sopir = drivers.find((u) => u.id === nilai.driver_user_id);
  const pilihKendaraan = (id) => {
    const v = vehicles.find((x) => x.id === id);
    const tetap = v?.default_driver_user_id && !nilai.driver_user_id && !nilai.driver_name ? drivers.find((x) => x.id === v.default_driver_user_id) : null;
    ubah({ vehicle_id: id, vehicle_plate: v?.plate || "", ...(tetap ? { driver_user_id: tetap.id, driver_name: tetap.name } : {}) });
  };
  return (<>
    <div className="grid content-start gap-1"><label className="field-label">Kendaraan</label>
      {vehicles.length > 0 && <KNSelect data-testid={namaTes.kendaraan} value={nilai.vehicle_id || ""} onValueChange={pilihKendaraan} className="field"
        unknownLabel={() => nilai.vehicle_plate || "Kendaraan lain"} options={[{ value: "", label: "Pilih kendaraan, atau ketik platnya" }, ...pilihanKendaraan(vehicles)]} />}
      {!nilai.vehicle_id && <input data-testid={namaTes.plat} className="field" aria-label="Plat kendaraan" placeholder="Plat, bila kendaraannya belum terdaftar"
        value={nilai.vehicle_plate || ""} onChange={(e) => ubah({ vehicle_plate: e.target.value, vehicle_id: "" })} />}
      {nilai.vehicle_id !== semula.vehicle_id && <Bentrok teks={bentrokJalan(pakai, tanggal)} testId={`${namaTes.kendaraan}-bentrok`} />}</div>
    <div className="grid content-start gap-1"><label className="field-label">Sopir</label>
      {drivers.length > 0 && <KNSelect data-testid={namaTes.sopir} value={nilai.driver_user_id || ""} className="field"
        onValueChange={(id) => ubah({ driver_user_id: id, driver_name: drivers.find((x) => x.id === id)?.name || "" })}
        unknownLabel={() => nilai.driver_name || "Sopir lain"} options={[{ value: "", label: "Pilih akun sopir, atau ketik namanya" }, ...pilihanSopir(drivers)]} />}
      {!nilai.driver_user_id && <input data-testid={namaTes.nama} className="field" aria-label="Nama sopir" placeholder="Nama sopir, bila tidak punya akun"
        value={nilai.driver_name || ""} onChange={(e) => ubah({ driver_name: e.target.value, driver_user_id: "" })} />}
      {!nilai.driver_user_id && nilai.driver_name && drivers.length > 0 && <p className="text-fs-13 text-kn-text-2">Tanpa akun, kiriman ini tidak muncul di HP sopirnya.</p>}
      {nilai.driver_user_id !== semula.driver_user_id && <Bentrok teks={bentrokJalan(sopir, tanggal)} testId={`${namaTes.sopir}-bentrok`} />}</div>
  </>);
}
