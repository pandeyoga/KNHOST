/**
 * deskRowActions — aksi di tempat Meja Admin Sales (Meja gelombang 2, Task 8), satu sumber untuk meja desktop & HP.
 * Server mengirim baris ber-`action_kind: "open"` (pindah layar); di sini aksinya DITUKAR menurut izin pengguna —
 * izin yang sama dengan pemeriksaan server (alamatnya di komentar tiap aksi). Tanpa izin → baris tak diubah (navigasi lama).
 *
 * Aksi lama dari server — `verify` · `fulfill` · `release` · `print` (12-IZ-03, G1-C) — ikut ditukar menurut izin yang
 * dibutuhkan endpoint yang dipanggil dialognya (`SYARAT_AKSI_LAMA`); tanpa izin → `open` berlabel "Buka" (pindah layar),
 * bukan dialog yang berujung 403.
 *
 * Izin yang kurang dicatat di `_butuh` = { izin, nama?, kerja?, mati? }: orangnya tetap melihat pekerjaannya, dan meja menyebut siapa yang
 * berhak (`meja/aksiMeja.js`).
 *
 * Jenis aksi baru: `assign_sales` · `mark_reminded` (form catat di panel) · `decide_internal` (pilih PT sumber di panel) ·
 * `reject_internal` (hanya lewat `_moreActions`, bila cuma izin tolak yang dipegang) · `view` (rincian saja) ·
 * `dormancy_decide` (PLB-T6 — keputusan toko tanpa belanja, dialog di tempat) · `claim_decide` (PLB-T8 — keputusan permintaan
 * pegang toko lepas); server hanya mengirim baris kedua antrean itu bila pengguna memegang `sales_force.assign` ·
 * `verify_decide` (PLB-T10 — keputusan bukti verifikasi toko; server hanya mengirimnya bila pengguna memegang `customer.verify`).
 * Yang SENGAJA tetap pindah layar: `retur`, `retur_tukar` (proses retur bertahap: penerimaan barang, penyelesaian),
 * `od_*` (catat ACC / kunci harga / siapkan memakai formulir pesanan khusus bertahap).
 */
import { can } from "../../config/roles";
import { askReason } from "../../services/confirmService";
import { rejectInternalRequest } from "../internal_requests/internalRequestsApi";
import { inPlaceOf } from "./DeskQueueCard";

export const IN_PLACE_KINDS = ["assign_sales", "mark_reminded", "decide_internal", "reject_internal", "dormancy_decide", "claim_decide", "verify_decide"];
export const inPlaceAdminSales = inPlaceOf(IN_PLACE_KINDS);

const TOLAK = "Tolak";

/**
 * Izin yang dipakai endpoint di balik dialog aksi lama (semuanya wajib):
 *  · verify  — `GET /sales-orders/{id}/verification` `order.view`; `POST /sales-orders/{id}/review-release` `order.confirm`
 *              (routers/so_release.py); tindakan memeriksa = wewenang `order.verify` (routers/work_desks.py `/verify`);
 *  · fulfill — `GET|POST /sales-admin/orders/{id}/fulfillment-plan` `order.confirm` + `internal_request.convert`
 *              (`_assert_may_choose_source`, routers/work_desks.py);
 *  · release — `POST /sales-orders/{id}/release` `order.confirm` (routers/so_release.py);
 *  · print   — `GET /pdf/render/...` `document.print` + izin lihat modul dokumen yang dicetak (07-G3). Pop-up cetak
 *              (`ORDER_PRINT_DOCS`) memuat Faktur Komersial dan Rekap Pengiriman (modul `order`, G1-fix Z-I2) serta Surat
 *              Pengambilan (modul `wms`); pop-up menyaring baris per jenis (`RelatedDocsPanel` + `/pdf/doc-types`),
 *              jadi syarat membukanya = syarat dokumen pesanan: `document.print` + `order.view` (G1-fix Z-M: dulu
 *              `wms.view` juga wajib → peran pesanan tanpa Operasi Gudang kehilangan Faktur Komersial dari meja).
 */
export const SYARAT_AKSI_LAMA = {
  verify: [["order", "view"], ["order", "confirm"], ["order", "verify"]],
  fulfill: [["order", "confirm"], ["internal_request", "convert"]],
  release: [["order", "confirm"]],
  print: [["document", "print"], ["order", "view"]],
};

function barisMeja(row, queueId, perms) {
  // 12-IZ-03 — aksi lama (verifikasi, pemenuhan, lepas, cetak): tanpa izin endpoint-nya → pindah layar, bukan 403.
  const syarat = SYARAT_AKSI_LAMA[row.action_kind];
  if (syarat && !syarat.every(([res, act]) => can(perms, res, act))) {
    return { ...row, action: "Buka", action_kind: "open", _butuh: { izin: syarat, nama: row.action, mati: true } };
  }
  // `POST /customers/{id}/reassign` — `sales_force.assign` (backend/routers/crm.py:87).
  if (queueId === "pelanggan_tanpa_sales") {
    return can(perms, "sales_force", "assign") ? { ...row, action_kind: "assign_sales" } : { ...row, _butuh: { izin: [["sales_force", "assign"]], mati: true } };
  }
  // `POST /collection-reminders/mark` — `order.update`; baris yang sudah diingatkan (masa tenang `ar.followup_cooldown_days`) tidak ditawarkan ulang.
  if (queueId === "jatuh_tempo" && row.customer_id && !row.reminded && can(perms, "order", "update")) {
    return { ...row, action: "Catat sudah diingatkan", action_kind: "mark_reminded" };
  }
  if (queueId === "jatuh_tempo" && row.action === "Follow-up") return { ...row, action: "Tindak lanjuti" };
  // `POST /internal-requests/{id}/convert` — `internal_request.convert`: sumbernya dipilih di panel (`PermintaanInternalKerja`), Tolak ada
  // di sana juga. Hanya izin tolak (`internal_request.reject`, routers/internal_requests.py:165) → "Tolak" sebagai tombol tambahan.
  if (queueId === "permintaan_internal") {
    if (can(perms, "internal_request", "convert")) return { ...row, action: "Pilih sumbernya", action_kind: "decide_internal" };
    // Tanpa izin itu `GET /internal-requests/{id}` hanya membuka permintaan milik sendiri: rincian barisnya saja yang ditampilkan.
    return { ...row, action: "Pilih sumbernya", can_preview: false, _butuh: { izin: [["internal_request", "convert"]], mati: true }, ...(can(perms, "internal_request", "reject")
      ? { _moreActions: [...(row._moreActions || []), { label: TOLAK, row: { ...row, action: TOLAK, action_kind: "reject_internal" } }] } : {}) };
  }
  // Retur diproses bertahap di layarnya. Yang masih menunggu persetujuan (`POST /sales-returns/{id}/approve` — `sales_return.approve`)
  // menyebut siapa pemutusnya.
  if (queueId === "retur") {
    return { ...row, action: "Proses retur", ...(row.badge === "pending_approval" && !can(perms, "sales_return", "approve")
      ? { _butuh: { izin: [["sales_return", "approve"]], kerja: "Persetujuan retur ini" } } : {}) };
  }
  if (queueId === "retur_belum_kembali") return { ...row, action: "Buka retur" };
  // "Lihat": hanya pratinjau (pop-up); mengubah harga = "Buka layar penuh".
  if (queueId === "menunggu_manajer" || queueId === "harga_ditolak") return { ...row, action_kind: "view" };
  return row;
}

/** Antrean server → antrean meja (baris ditukar aksinya menurut izin). */
export function adminSalesQueues(queues, perms) {
  return (Array.isArray(queues) ? queues : []).map((q) => ({
    ...q, rows: (Array.isArray(q.rows) ? q.rows : []).map((r) => barisMeja(r, q.id, perms)),
  }));
}

/**
 * "Tolak" permintaan internal: alasan wajib (min. 5 huruf — aturan server) lewat `askReason`, teks sama dengan layar
 * asal (`InternalRequestsView`). Batal → null (tanpa panggilan); sukses → pesan; galat dilempar.
 */
export async function tolakPermintaanInternal(row) {
  const alasan = await askReason({
    title: `Tolak ${row.number}?`, danger: true, confirmLabel: "Tolak Permintaan", reasonLabel: "Alasan penolakan",
    message: "Alasan penolakan dikirim ke peminta. Tulis langkah berikutnya yang jelas (beli ke pemasok? tunggu? ubah jumlah?).",
    reasonPlaceholder: "mis. stok Kanda dipakai pesanan sendiri, ajukan PR ke pemasok",
  });
  if (alasan === null) return null;
  await rejectInternalRequest(row.ref_id, alasan);
  return `${row.number} ditolak.`;
}
