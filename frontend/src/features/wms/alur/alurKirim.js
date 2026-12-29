/**
 * alurKirim — jalan barang pesanan keluar gudang, sama di komputer dan HP: picking list satu gudang → dibawa ke Transit → siap dimuat → pengiriman.
 * Gudang yang mengirim langsung (Soreang, Jakarta) melewati langkah Transit; server yang menentukannya (`jalur`).
 */
import axios, { API } from "../../../services/apiClient";
import { formatQty } from "../../../utils/formatters";

export const TOPIK_PL = ["outbound", "wms", "transfers", "ar-receipts", "payment-reports", "bank-reconciliation", "credit-overrides"];
export const TOPIK_BAWAAN = ["transfers", "outbound"];
export const TOPIK_SIAP = ["logistics", "transfers", "outbound", "rfid", "ar-receipts", "payment-reports", "credit-overrides"];
export const TOPIK_JALAN = ["logistics", "outbound", "transfers", "rfid"];

const isi = (p) => p.then((r) => r.data);
/** Alamat satu picking list = satu gudang untuk satu kiriman pesanan. */
export const alamatPl = (p) => `/picking-list/${p.warehouse_id}/${p.order_id}/${p.rencana_id || "-"}`;
export const kunciPl = (p) => (p ? [p.warehouse_id, p.order_id, p.rencana_id || ""].join("|") : "");
/** Mengambil satu roll: alamat yang sama dengan semua layar ambil. `kode` = nomor roll, EPC, atau id-nya. */
export const jalurAmbil = (taskId) => `/outbound/tasks/${taskId}/scan-pick`;
/** Tugas gudang lain dikerjakan pengawas (`wms.approve`), alasannya tercatat di riwayat tugasnya. */
export const ambilAlih = (taskIds, reason) => Promise.all(taskIds.map((t) => axios.post(`${API}/wms/tasks/${t}/takeover`, { reason })));
export const batalPindai = (taskId, rollId, alasan) => isi(axios.post(`${API}/outbound/tasks/${taskId}/scan-pick/batal`, { roll_id: rollId, alasan }));
export const laporKendala = (taskId, reason) => isi(axios.post(`${API}/outbound/tasks/${taskId}/escalate`, null, { params: { reason } }));
export const siapkanSekarang = (taskId) => isi(axios.post(`${API}/outbound/tasks/${taskId}/release`));

export const tibaBawaan = (id, data) => isi(axios.post(`${API}/bawaan/${id}/tiba`, data));
export const batalBawaan = (id, alasan) => isi(axios.post(`${API}/bawaan/${id}/batal`, { alasan }));
export const bawaanKembali = (id, data) => isi(axios.post(`${API}/bawaan/${id}/kembali`, data));
export const mintaIzinKirim = (k, gudang) => isi(axios.post(`${API}/logistics/siap-dimuat/minta-izin`, { order_id: k.order_id, rencana_id: k.rencana_id || "", warehouse_id: gudang }));

/** Jawaban `/picking-list` + `items` (semua barisnya, ber-`id`), supaya picking list yang baru datang disorot seperti daftar lain. */
export const barisPl = (d) => ({ ...d, items: (d?.gudang || []).flatMap((g) => g.picking_list.map((p) => ({ ...p, id: kunciPl(p) }))) });

export const kodeGalat = (e) => e?.response?.data?.detail?.code || "";

const NADA_PL = { belum_diambil: "neutral", sebagian: "info", diambil: "success", dibawa: "info", selesai: "success" };
export const nadaPl = (p) => (p.terhenti ? "warning" : p.tahan ? "danger" : NADA_PL[p.status] || "neutral");
/** Yang sudah lepas dari rak: diambil, sedang dibawa, atau sudah tiba (hitungan server terpisah). */
export const sudahRoll = (r = {}) => (r.diambil || 0) + (r.dibawa || 0) + (r.tiba || 0);
/** `[{ qty, unit }]` → "270,5 meter + 12 kg". */
export const ukuran = (rows) => (rows || []).filter((x) => Number(x.qty)).map((x) => `${formatQty(x.qty)} ${x.unit || ""}`.trim()).join(" + ");
export const ukuranRoll = (rolls) => {
  const per = {};
  (rolls || []).forEach((r) => { per[r.satuan || ""] = (per[r.satuan || ""] || 0) + Number(r.panjang || 0); });
  return ukuran(Object.entries(per).map(([unit, qty]) => ({ unit, qty: Math.round(qty * 100) / 100 })));
};
export const sebutRoll = (rolls, n = 6) => `${rolls.slice(0, n).map((r) => r.roll_no).join(", ")}${rolls.length > n ? `, dan ${rolls.length - n} lagi` : ""}`;
/** Roll yang tidak boleh ikut sampai diganti atau diizinkan. */
export const ditolakRoll = (r) => Boolean(r.ditolak && !r.ditolak.izin);
/** Roll dikelompokkan per barang, untuk `DaftarRollMuat`. `ikut` = Set id yang tercentang. */
export function perBarang(rolls, ikut) {
  const per = new Map();
  (rolls || []).forEach((r) => { const k = r.product_id || r.product_name || ""; per.set(k, [...(per.get(k) || []), { id: r.roll_id, roll_no: r.roll_no, lot: r.lot, panjang: r.panjang, satuan: r.satuan, ditolak: r.ditolak, nama: r.product_name, naik: ikut.has(r.roll_id) }]); });
  return [...per].map(([pid, isian]) => {
    const naik = isian.filter((r) => r.naik);
    return { pid, nama: isian[0].nama || "Barang", satuan: isian[0].satuan || "", rolls: isian.sort((a, b) => String(a.roll_no).localeCompare(String(b.roll_no), "id", { numeric: true })),
      jumlah: naik.length, panjang: Math.round(naik.reduce((n, r) => n + Number(r.panjang || 0), 0) * 100) / 100 };
  }).sort((a, b) => a.nama.localeCompare(b.nama, "id"));
}
