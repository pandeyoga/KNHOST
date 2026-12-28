/** Teks dan angka Meja Peran. Jumlah, nilai, dan umur dibaca apa adanya dari server; di sini hanya ditulis. */
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { formatUnitTotals } from "../../../utils/qtyByUnit";

const kosong = (v) => v === null || v === undefined || v === "";

/** Satu pekerjaan = satu kunci, juga bila satu dokumen punya beberapa pekerjaan (langkah makloon, beberapa pesanan satu pelanggan). */
export const kunciBaris = (r) => r?.row_key || [r?.ref_type, r?.ref_id, r?.seq].filter((x) => !kosong(x)).join(":");

/** Nama barisnya di kepala daftar, menurut dokumennya. */
const NAMA = {
  sales_order: "Pesanan", sales_return: "Retur", purchase_return: "Retur", internal_request: "Permintaan", customer: "Pelanggan", special_order: "Pesanan khusus",
  customer_dormancy_case: "Toko", customer_claim_request: "Toko", customer_verification: "Toko", design_request: "Permintaan", md_sample: "Sample",
  purchase_requisition: "Permintaan", makloon_order: "Order makloon", repair_order: "Perbaikan", purchase_order: "PO", inspection: "SPK", shipment: "Surat jalan",
  wms_task: "Tugas", cycle_count: "Opname", warehouse_transfer: "Pindah gudang", logistics_delivery: "Pengiriman", sample_order: "Pesanan sample",
};
export function namaPekerjaan(q) {
  const jenis = new Set((q?.rows || []).map((r) => NAMA[r.ref_type] || "Dokumen"));
  return jenis.size === 1 ? [...jenis][0] : "Dokumen";
}

const satuan = (q) => q?.per_satuan || {};
/** Antrean berjumlah barang (yard, kg). Yang "qty"-nya hanya menghitung orang atau toko (tanpa satuan) dianggap antrean jumlah. */
export const berjumlahBarang = (q) => q?.value_kind === "qty" && Object.keys(satuan(q)).some(Boolean);
export const berjumlahUang = (q) => (!q?.value_kind || q.value_kind === "money") && !kosong(q?.total_value);

/** Nilai seluruh antrean: rupiah, atau jumlah per satuan; "" bila tidak ada yang bisa dijumlahkan. */
export function nilaiAntrean(q) {
  if (berjumlahBarang(q)) return formatUnitTotals(satuan(q), q.total_value);
  if (berjumlahUang(q)) return formatCurrency(isMasked(q.total_value) ? q.total_value : Number(q.total_value) || 0);
  return "";
}
/** Baris kedua di daftar antrean: nilainya, atau "3 pelanggan". */
export const ringkasAntrean = (q) => nilaiAntrean(q) || `${Number(q?.count) || 0} ${namaPekerjaan(q).toLowerCase().replace(/^(po|spk)$/, (x) => x.toUpperCase())}`;

export function nilaiBaris(r, q) {
  if (r?.value_text) return r.value_text;
  if (kosong(r?.value) || q?.value_kind === "count" || (q?.value_kind === "qty" && !berjumlahBarang(q))) return "";
  if (q?.value_kind === "qty") return `${formatQty(r.value)} ${r.unit || ""}`.trim();
  return formatCurrency(isMasked(r.value) ? r.value : Number(r.value) || 0);
}
export const kepalaNilai = (q) => (berjumlahBarang(q) ? (q.value_label === "Kurang" ? "Kurang" : "Jumlah") : berjumlahUang(q) ? "Nilai" : "Umur");

export const umurAntrean = (q) => { const d = Number(q?.oldest_age_days) || 0; return d >= 1 ? `${d} hari` : "< 1 hari"; };

/** "Bisa dikerjakan oleh Admin Sales atau Manajer." `izin` = pasangan izin yang semuanya wajib; `pemegang` = peran per izin dari server;
 *  `kerja` = nama pekerjaannya bila bukan tombol yang tampil ("Persetujuan retur ini"). */
export function siapaBerhak(izin, pemegang, kerja = "") {
  const daftar = (izin || []).map(([m, a]) => pemegang?.[`${m}.${a}`] || []);
  if (!daftar.length) return "";
  const sama = daftar[0].filter((p) => daftar.every((d) => d.includes(p)));
  if (!sama.length) return "Belum ada peran yang diberi izin untuk pekerjaan ini. Minta Admin menambahkannya.";
  return `${kerja ? `${kerja} dikerjakan` : "Bisa dikerjakan"} oleh ${sama.length > 1 ? `${sama.slice(0, -1).join(", ")} atau ${sama[sama.length - 1]}` : sama[0]}.`;
}
