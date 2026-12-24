/**
 * MobileQualityApp — aplikasi HP pemeriksa mutu (QC dan MD Quality): Kedatangan, SPK, Pindai, Retur.
 *
 *  · Tab dan menunya dari izin; petugas tanpa hak kedatangan (MD Quality) tidak melihat tab itu.
 *  · Semua pintu berujung di satu rincian SPK (`mutu/SpkRinci`): periksa roll demi roll, lalu putuskan.
 *  · Hasil tiap roll langsung tersimpan; tanpa sinyal tersimpan di HP dan dikirim sekali (`mutu/useIsianRoll`).
 *  · Menambah layar = satu berkas di `mutu/` + satu baris di `layar` + satu baris di `layarHp.js`.
 */
import AplikasiKerja from "./bersama/AplikasiKerja";
import Absen from "./bersama/Absen";
import Tugas from "./bersama/Tugas";
import Kedatangan from "./mutu/Kedatangan";
import PindaiMutu from "./mutu/PindaiMutu";
import ReturQc from "./mutu/ReturQc";
import Spk from "./mutu/Spk";

const RANCANGAN = {
  layar: { kedatangan: Kedatangan, spk: Spk, scan: PindaiMutu, retur: ReturQc, tugas: Tugas, absen: Absen },
  pokok: ["spk", "scan"], pindah: { mutu: ["spk", null] }, testId: "mobile-quality-app",
  kabar: { inspection: { layar: "spk" }, sales_return: { layar: "retur", nomor: true }, purchase_order: { layar: "kedatangan", nomor: true }, grn: { layar: "kedatangan", nomor: true }, todo_task: { layar: "tugas" } },
  kelompok: [["mutu", "Pemeriksaan"]],
  ringkasan: { url: "/inspections/hp/ringkas", izin: [["qc", "view"], ["md_quality", "view"], ["inspection", "view"]], topik: ["inspections", "inbound", "todo"] },
  lencana: { kedatangan: "kedatangan", spk: "saya", retur: "retur" },
};

export default function MobileQualityApp(props) {
  return <AplikasiKerja {...props} rancangan={RANCANGAN} />;
}
