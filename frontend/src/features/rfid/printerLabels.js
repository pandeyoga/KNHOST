// PREP-F — label & aturan tampilan antrean printer label RFID (CP30EN). Murni (tanpa React) supaya mudah diuji.
// Tiga dimensi yang SENGAJA dipisah di layar: status perangkat (printer/connector) · status job/label · verifikasi C72.

// FIX-8 (KN_37 §8) — label status job/label cetak dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah
// "print_job" / "print_item", istilah sama persis). Bentuk lama [warna, label] dipertahankan untuk pemakai & CSV.
import { DOMAIN_LABELS } from "../../utils/statusVocab";
const COLOR_OF = { queued: "blue", printing: "purple", printed: "orange", partial: "orange", failed: "red",
  needs_review: "red", verified: "green", verified_with_issues: "red", cancelled: "gray" };
const ITEM_COLOR_OF = { pending: "gray", started: "purple", confirmed: "green", failed: "red", unknown: "orange",
  cancelled: "gray" };
export const JOB_STATUS = Object.fromEntries(Object.entries(DOMAIN_LABELS.print_job).map(([k, l]) => [k, [COLOR_OF[k] || "gray", l]]));

export const ITEM_STATUS = Object.fromEntries(Object.entries(DOMAIN_LABELS.print_item).map(([k, l]) => [k, [ITEM_COLOR_OF[k] || "gray", l]]));

export const RESULT_TEXT = {
  confirmed: "terkonfirmasi", failed: "gagal", unknown: "tidak pasti", not_applicable: "tanpa chip",
};

export const PRINTER_STATE = {
  ready: ["green", "Siap"], printing: ["blue", "Mencetak"], paused: ["orange", "Jeda"],
  paper_out: ["red", "Kertas habis"], ribbon_out: ["red", "Ribbon habis"], head_open: ["red", "Kepala printer terbuka"],
  rfid_error: ["red", "Galat RFID"], error: ["red", "Galat printer"], offline: ["red", "Printer tidak terjangkau"],
  unknown: ["gray", "Status tidak diketahui"],
};

export const EVIDENCE_SOURCE = {
  printer_readback: "Baca balik EPC oleh printer", printer_status: "Status printer", connector: "Connector",
  connector_recovery: "Pemulihan connector (sesudah mati/crash)", operator_manual: "Ditandai tercetak manual",
  legacy_job_ack: "Konfirmasi job (kontrak lama)",
};

export const KIND_LABEL = { rfid_tag: "Tag RFID", qr_label: "Label QR", text_reprint: "Cetak ulang teks" };

// PRN-ERP B1 — jenis label yang boleh diklaim printer (bawaan server: hanya tag RFID 70 × 22).
export const PRINTER_CAPABILITIES = [
  { value: "rfid", label: "Tag RFID 70 × 22 mm (tulis chip)", hint: "Gulungan label berinlay RFID 70 × 22." },
  { value: "qr", label: "Label QR 58 × 40 mm (tanpa chip)",
    hint: "Butuh gulungan 58 × 40 TANPA inlay. Jangan dicentang bila printer memakai gulungan RFID 70 × 22 — label QR akan meluber ke beberapa label dan kalibrasi kacau." },
];

export function capabilityText(caps) {
  const c = caps && caps.length ? caps : ["rfid"];
  return PRINTER_CAPABILITIES.filter((x) => c.includes(x.value)).map((x) => x.label.split(" (")[0]).join(" + ");
}

/** Label `pending` (belum dimulai printer) — yang boleh dibatalkan (PRN-ERP K-A). M7 — job lama tanpa status item:
 *  label dianggap menunggu selama job masih antre/dicetak (server melengkapi item saat membatalkan). */
export function cancellableItems(job) {
  const open = ["queued", "printing"].includes(job?.status);
  return (job?.items || []).filter((i) => i.status === "pending" || (!i.status && open));
}

export { queuedLabelText } from "../../utils/labelQueue";   // PRN-ERP M14

/** Bukti baca PERANGKAT untuk label tindak lanjut (PRN-ERP P7/K-E) → kalimat untuk layar Tinjau. */
export function deviceReadText(row) {
  const r = row?.device_read;
  if (r) return `EPC sudah terbaca perangkat (${r.source === "rfid_read" ? r.device || "reader" : "sesi C5"}) — bukti tersedia.`;
  return "EPC belum terbaca perangkat. Pindai labelnya dulu lewat C5 \"Verifikasi cetak\" (label ini ikut sebagai \"periksa\"); EPC yang diketik/ditempel tidak dihitung.";
}

export const FOLLOW_UP_REASON = {
  unknown: "Hasil tidak pasti", conflict: "Hasil bertentangan", failed: "Gagal — perlu tindak lanjut",
  stale_started: "Klaim printer habis saat mencetak",
};

export const RESOLVE_ACTIONS = {
  confirm_success: "Tercetak & chip terbaca (sukses)",
  confirm_failed: "Gagal — label dimusnahkan",
  reprint: "Cetak ulang dengan EPC baru",
  close: "Tutup tanpa cetak ulang",
};

export const EVIDENCE_TYPES = [
  { value: "c72_scan", label: "Pindai C72 / reader (EPC terbaca)" },
  { value: "visual_check", label: "Cek visual label" },
  { value: "printer_log", label: "Log / layar printer" },
  { value: "other", label: "Lainnya" },
];

export const REPLACE_REASONS = [
  { value: "damaged", label: "Tag rusak / tidak terbaca" },
  { value: "lost", label: "Label/tag hilang" },
  { value: "wrong_roll", label: "Tertempel di roll yang salah" },
  { value: "print_issue", label: "Masalah hasil cetak" },
  // KODE Task 8 (R-T8a) — label RFID tertempel mencetak kode produk lama: ganti tag (EPC baru), label lama dicabut
  { value: "kode_berubah", label: "Kode produk diganti (format baru) — label lama dicabut" },
  { value: "other", label: "Lainnya" },
];

export const REPRINT_REASONS = [
  { value: "text_damaged", label: "Teks label rusak / pudar" },
  { value: "text_lost", label: "Label teks hilang (chip masih di roll)" },
  { value: "qty_changed", label: "Isi label berubah (qty/lot)" },
  { value: "other", label: "Lainnya" },
];

/** Tindakan yang sah untuk satu butir tindak lanjut (sama dengan aturan server `resolve_item`). */
export function actionsFor(row) {
  if (!row) return [];
  if (row.reason === "failed") return ["reprint", "close"];
  return ["confirm_success", "confirm_failed", "reprint"];
}

/** Konfirmasi sukses label RFID wajib bukti baca EPC (server menolak bukti lain). */
export function evidenceRequired(kind, action) {
  return action === "confirm_success" && kind === "rfid_tag" ? "c72_scan" : null;
}

export function jobProgress(job) {
  const c = job?.counts;
  if (!c) return `${job?.item_count ?? 0} label`;
  const parts = [`${c.confirmed || 0} tercetak`];
  if (c.failed) parts.push(`${c.failed} gagal`);
  if (c.unknown) parts.push(`${c.unknown} tidak pasti`);
  if (c.started) parts.push(`${c.started} sedang dicetak`);
  if (c.pending) parts.push(`${c.pending} menunggu`);
  if (c.cancelled) parts.push(`${c.cancelled} dibatalkan`);
  return parts.join(" · ");
}

/** Paket A (20 Des) — progres job untuk panel progres: tercetak x/N, gagal, perlu tindak lanjut, persen selesai.
 *  Label dibatalkan tidak dihitung ke N. */
export function progressOf(job) {
  const c = job?.counts || {};
  const all = job?.item_count ?? (job?.items || []).length;
  const total = Math.max(0, all - (c.cancelled || 0));
  const done = c.confirmed || 0;
  const failed = c.failed || 0;
  const unknown = c.unknown || 0;
  const follow = c.follow_up ?? job?.review_open ?? 0;
  const pct = total ? Math.min(100, Math.round(((done + failed + unknown) / total) * 100)) : 0;
  return { total, done, failed, unknown, follow, pct,
    text: `${done} / ${total} tercetak · ${failed} gagal · ${follow} perlu tindak lanjut` };
}

/** Kesiapan printer gudang (server `printer_readiness.state`) → [warna, label]. */
export const PRINTER_READINESS = {
  ready: ["green", "Printer siap"], not_ready: ["orange", "Printer belum siap"],
  offline: ["red", "Connector tidak aktif"], no_printer: ["red", "Tidak ada printer"],
};

/** Posisi antrean job yang masih antre (server `ahead_jobs` / `ahead_labels`). */
export function queueText(job) {
  if (job?.ahead_jobs === undefined) return "";
  return job.ahead_jobs > 0 ? `${job.ahead_jobs} job di depan · ${job.ahead_labels} label lagi sebelum job ini`
    : "Job berikutnya yang diambil printer";
}

/** Langkah sesudah cetak: tempel urut, lalu cek di C5 (judul tugas C5 = nomor job + asal dokumen). */
export function c5StepText(job) {
  const v = job?.verify_open;
  const name = `${job?.job_number || ""}${job?.source_label ? ` · ${job.source_label}` : ""}`;
  return `Tempel label sesuai urutan (#1, #2, …), lalu C5 › Cek label cetak › "${name}".`
    + (v ? ` Progres C5: ${v.read} / ${v.expected} terbaca.` : "");
}

// KODE Task 8 (R-T8a) — `retag`: label RFID berkode lama → ganti tag (EPC baru ditulis ke chip, tag lama dipensiunkan),
// bukan label teks di stok berchip (chip label baru tak tertulis = bacaan nyasar).
export const PRINT_ACTION = { new_epc: "EPC baru", write_epc: "EPC yang ada ditulis",
  retag: "Ganti tag (EPC baru)" };

export function ageText(iso, now = Date.now()) {
  if (!iso) return "belum pernah";
  const m = Math.round((now - new Date(iso).getTime()) / 60000);
  if (m < 1) return "baru saja";
  if (m < 60) return `${m} mnt lalu`;
  if (m < 1440) return `${Math.round(m / 60)} jam lalu`;
  return `${Math.round(m / 1440)} hari lalu`;
}

/** Kesehatan printer: connector hidup (heartbeat ≤ 5 mnt) BUKAN berarti printer siap. */
export function printerHealth(p) {
  const conn = p?.online ? ["green", "Connector aktif"] : ["red", "Connector tidak aktif"];
  const st = PRINTER_STATE[p?.printer_state] || PRINTER_STATE.unknown;
  return { connector: conn, printer: p?.printer_state ? st : ["gray", "Belum ada laporan printer"] };
}

export function epcTail(epc) {
  return epc ? `…${String(epc).slice(-8)}` : "—";
}

export const JOB_CSV_COLUMNS = [
  { key: "job_number", header: "No. Job" },
  { header: "Jenis", get: (j) => KIND_LABEL[j.kind] || j.kind || "" },
  { key: "warehouse_name", header: "Gudang" },
  { header: "Status", get: (j) => (JOB_STATUS[j.status] || [null, j.status])[1] },
  { key: "item_count", header: "Jumlah label", type: "int" },
  { header: "Tercetak", get: (j) => j.counts?.confirmed ?? "", type: "int" },
  { header: "Gagal", get: (j) => j.counts?.failed ?? "", type: "int" },
  { header: "Tidak pasti", get: (j) => j.counts?.unknown ?? "", type: "int" },
  { header: "Dibatalkan", get: (j) => j.counts?.cancelled ?? "", type: "int" },
  { header: "Printer", get: (j) => j.lease?.device_name || j.printed_by_device || "" },
  { key: "print_attempts", header: "Klaim printer", type: "int" },
  { key: "created_by", header: "Dibuat oleh" },
  { key: "created_at", header: "Dibuat", type: "datetime" },
];

export const FOLLOW_UP_CSV_COLUMNS = [
  { key: "job_number", header: "No. Job" },
  { key: "roll_no", header: "Roll" },
  { key: "sku", header: "SKU" },
  { key: "epc", header: "EPC" },
  { header: "Alasan", get: (r) => FOLLOW_UP_REASON[r.reason] || r.reason },
  { header: "Cetak", get: (r) => RESULT_TEXT[r.print_status] || "" },
  { header: "Chip", get: (r) => RESULT_TEXT[r.encode_status] || "" },
  { key: "warehouse_name", header: "Gudang" },
  { key: "started_at", header: "Mulai dicetak", type: "datetime" },
];

/** PRN-LABEL3 — jangkar teks pratinjau = ZPL: elemen rata kanan (`align: "right"`, `block_w`) dirender printer dengan
 *  `^FB<block_w>,1,0,R` → di SVG jangkar `end` pada tepi kanan blok; selain itu `start` di `x`. */
export function previewAnchor(e) {
  return e?.align === "right" && e?.block_w ? { x: e.x + e.block_w, anchor: "end" } : { x: e?.x, anchor: "start" };
}
