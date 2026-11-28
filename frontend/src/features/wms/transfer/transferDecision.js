/**
 * transferDecision — keputusan Setujui/Tolak transfer, SATU sumber untuk layar Transfer (`TransferManagement`) dan
 * Meja Gudang (Meja gelombang 3). Teks konfirmasi/alasan, isi POST, dan kabar sukses sama persis dengan yang dulu
 * tertulis di `TransferManagement.handleApprove/handleReject`.
 *
 * Kontrak kedua fungsi: batal → `null` (tanpa panggilan server) · sukses → pesan sukses (deskripsi toast; judulnya
 * `JUDUL_TRANSFER_DISETUJUI`/`JUDUL_TRANSFER_DITOLAK`) · galat server DILEMPAR (pemanggil menampilkannya).
 * Keduanya butuh objek transfer PENUH (`GET /transfers/{id}`): kode, gudang, barang, jenis.
 */
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import { formatQty } from "../../../utils/formatters";

export const JUDUL_TRANSFER_DISETUJUI = "Transfer disetujui";
export const JUDUL_TRANSFER_DITOLAK = "Transfer ditolak";

/**
 * Transfer antar-PT menunggu persetujuan yang rollnya melanggar aturan gudang pemilik baru: `TransferDetailModal`
 * menampilkan isian "Alasan pengecualian" persis bila `dest_rule_check` (dari `GET /transfers/{id}`) tidak kosong.
 */
export const perluAlasanAturan = (transfer) => transfer?.transfer_kind === "inter_entity"
  && transfer?.status === "waiting_approval" && (transfer?.dest_rule_check || []).length > 0;

/** `POST /transfers/{id}/approve` — `transfer.approve` (backend/routers/transfers.py). */
export async function setujuiTransfer(transfer, user, ruleReason = "") {
  const t = transfer || {};
  const ic = t.transfer_kind === "inter_entity";
  const items = (t.items || []).map((it) => `${it.product_name || it.sku} ${formatQty(it.qty)} ${it.unit || ""}`.trim()).join(", ");
  if (!(await askConfirm({
    title: `Setujui transfer ${t.code || ""}?`.replace("  ", " "),
    message: `${t.source_warehouse_name || "Gudang asal"} → ${t.dest_warehouse_name || "gudang tujuan"}${items ? `: ${items}` : ""}.`
      + (ic ? " Kepemilikan barang pindah ke badan usaha tujuan dan jurnal antar-PT dibuat." : " Gudang asal lalu bisa mulai pengambilan."),
    confirmLabel: ic ? "Setujui & pindahkan kepemilikan" : "Setujui",
  }))) return null;
  await axios.post(`${API}/transfers/${t.id}/approve`, { approved_by: user?.name || "Manager", rule_exception_reason: ruleReason });
  return ic
    ? "Kepemilikan barang pindah ke badan usaha tujuan; jurnal antar-PT dibuat."
    : "Gudang asal bisa mulai pengambilan barang.";
}

/** `POST /transfers/{id}/reject` — `transfer.reject`; alasan wajib (min. 5 huruf). */
export async function tolakTransfer(transfer, user) {
  // FASE P5 — dulu `prompt("Alasan reject:")`: tak bisa divalidasi (spasi pun lolos),
  // tak bisa diberi konteks, dan bisa dibungkam permanen oleh peramban.
  const reason = await askReason({
    title: "Tolak transfer ini?",
    message: "Roll yang sudah ditahan akan dilepas kembali ke gudang asal. "
      + "Alasan dicatat pada dokumen supaya pengaju tahu apa yang harus diperbaiki.",
    reasonLabel: "Alasan penolakan",
    reasonMinLength: 5,
    reasonPlaceholder: "Contoh: stok gudang asal masih dipakai SO-0007",
    confirmLabel: "Tolak Transfer",
    danger: true,
    testId: "transfer-reject-confirm",
  });
  if (reason === null) return null;
  await axios.post(`${API}/transfers/${transfer?.id}/reject`, { rejected_by: user?.name || "Manager", reason });
  return "Roll yang tertahan sudah dilepas ke gudang asal.";
}
