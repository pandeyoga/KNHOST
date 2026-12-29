/**
 * MobileWarehouseApp — aplikasi HP gudang. Semua pekerjaan gudang selesai di sini tanpa membuka layar komputer.
 *
 *  · Tab bawah dari izin (`mobileTabs`): Masuk · Keluar · Pindai · Stok; Admin Gudang mendapat Meja di depan. Petugas Transit mendapat Pengiriman
 *    di tempat Keluar, petugas gudang yang mengirim langsung mendapatnya di tempat Stok.
 *  · Layar lain (`layarHp.js`: Tugas, Absen, Rak, Transfer, Opname, Retur, …) dibuka dari Lainnya, dari kartu roll, dari meja,
 *    atau dari notifikasi, dan digambar di kerangka yang sama (`bersama/AplikasiKerja`).
 *  · Pindah layar sambil membawa barangnya: `buka(idLayar, muatan)`; layarnya mengambil `muatan` lalu memanggil
 *    `selesaiMuatan()`. Isi `muatan`: `{ roll, rolls, ref: { id }, tindakan, kode, cari, bagian, foto, perjalanan, dari }`.
 *  · Menambah layar = satu berkas di `gudang/` + satu baris di `LAYAR` + satu baris di `layarHp.js`.
 */
import { can } from "../../config/roles";
import AplikasiKerja from "./bersama/AplikasiKerja";
import Absen from "./bersama/Absen";
import Tugas from "./bersama/Tugas";
import { useMuat } from "./bersama/bagian";
import Bs from "./gudang/Bs";
import Keluar from "./gudang/Keluar";
import Kendaraan from "./gudang/Kendaraan";
import KirimanRetur from "./gudang/KirimanRetur";
import Masuk from "./gudang/Masuk";
import MejaGudang from "./gudang/MejaGudang";
import Opname from "./gudang/Opname";
import Pengiriman from "./gudang/Pengiriman";
import Perbaikan from "./gudang/Perbaikan";
import Pindai from "./gudang/Pindai";
import Rak from "./gudang/Rak";
import SuratJalan from "./gudang/SuratJalan";
import TerimaRetur from "./gudang/TerimaRetur";
import Transfer from "./gudang/Transfer";
import StokHp from "../stok/StokHp";

const LAYAR = {
  "meja-gudang": MejaGudang, inbound: Masuk, outbound: Keluar, scan: Pindai, stok: StokHp, tugas: Tugas, absen: Absen, "surat-jalan": SuratJalan, rak: Rak,
  transfer: Transfer, opname: Opname, pengiriman: Pengiriman, kendaraan: Kendaraan, "terima-retur": TerimaRetur, "kiriman-retur": KirimanRetur,
  perbaikan: Perbaikan, bs: Bs,
};
/** Layar yang selalu ada bagi orang gudang walau tidak punya baris menu sendiri. */
const POKOK = ["inbound", "outbound", "scan"];
/** Pintu lama → layar yang menampungnya sekarang. */
const PINDAH = { potong: ["outbound", { bagian: "potong" }], sample: ["outbound", { bagian: "potong" }] };
/** Notifikasi → layar HP dokumennya (jenis dari server, `notification_doc_ref`). `nomor` = daftar disaring nomor dokumennya:
 *  pesanan dan PO adalah dokumen kantor, di gudang keduanya berupa barang yang harus diambil atau diterima. */
const KABAR = {
  sales_order: { layar: "outbound", nomor: true }, purchase_order: { layar: "inbound", nomor: true }, picking_task: { layar: "outbound" }, grn: { layar: "inbound" },
  goods_receipt: { layar: "surat-jalan" }, warehouse_transfer: { layar: "transfer" }, cycle_count: { layar: "opname" }, sales_return: { layar: "terima-retur" },
  repair_order: { layar: "perbaikan" }, logistics_delivery: { layar: "pengiriman" }, perjalanan_kirim: { layar: "pengiriman", kunci: "perjalanan" }, todo_task: { layar: "tugas" },
};
const RANCANGAN = {
  layar: LAYAR, pokok: POKOK, pindah: PINDAH, kabar: KABAR, testId: "mobile-warehouse-app",
  kelompok: [["gudang", "Pekerjaan gudang"], ["mutu", "Retur dan mutu"], ["stok", "Stok"]],
  ringkasan: { url: "/wms/hp/ringkas", izin: [["wms", "view"]],
    topik: ["wms", "inbound", "transfers", "cycle-count", "putaway-orders", "repair-orders", "logistics", "goods-receipts", "todo"] },
  lencana: { inbound: "inbound", outbound: "outbound", pengiriman: "pengiriman" },
  // Petugas yang hanya bekerja di gedung Transit tidak punya picking list; barang keluarnya di Pengiriman.
  tukarTab: (ringkas) => (ringkas?.di_transit ? { dari: "outbound", ke: "pengiriman" } : null),
};

/** Gudang yang mengirim langsung (Soreang, Jakarta): petugas yang mengambil barangnya juga yang memuatnya. Keluar tetap di bilah bawah, dan Pengiriman
 *  menempati tempat Stok; Stok pindah ke Lainnya. */
const RANCANGAN_LANGSUNG = { ...RANCANGAN, tukarTab: (ringkas) => RANCANGAN.tukarTab(ringkas) || { dari: "stok", ke: "pengiriman" } };

/** Akun yang SEMUA gudang tugasnya mengirim langsung. Jalurnya dari server (`jalur_kirim_efektif`); akun tanpa batas gudang tidak termasuk. */
function useKirimLangsung(user) {
  const boleh = can(user?.permissions, "logistics", "view") && can(user?.permissions, "warehouse", "view");
  const tugas = useMuat(boleh ? "/location-scope" : "").data?.warehouse_ids;
  const punya = Array.isArray(tugas) && tugas.length > 0;
  const gudang = useMuat(punya ? "/warehouses" : "");
  if (!punya) return false;
  const jalur = new Map(gudang.baris.map((w) => [w.id, w.jalur_kirim_efektif?.cara]));
  return tugas.every((id) => jalur.get(id) === "langsung");
}

export default function MobileWarehouseApp(props) {
  const langsung = useKirimLangsung(props.user);
  return <AplikasiKerja {...props} rancangan={langsung ? RANCANGAN_LANGSUNG : RANCANGAN} />;
}
