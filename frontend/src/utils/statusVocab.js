/**
 * statusVocab — FIX-8 (Standar UI Gudang v1 tahap 2 · B4 §3.9 · KN_37 §8): **SATU sumber kosakata status** untuk
 * lencana `StatusBadge` di layar WMS-RFID.
 *
 * Isi:
 *  1. `DOMAIN_LABELS` — label Indonesia per ranah (roll, transfer, tugas masuk/keluar, Putaway Order, GRN, SPK
 *     inspeksi, pendaftaran awal, opname, lot, job cetak, pengiriman). Label DIPINDAH apa adanya dari peta lama di
 *     berkas fitur (yang kini mengimpor dari sini) — istilah layar TIDAK diubah (K-13, `KN_32`). Ranah
 *     dokumen berasal dari kamus server (`kamusStatus.json`, G2-B). Kode di luar ranah jatuh ke peta umum
 *     `DOC_STATUS_LABEL` (utils/docStatus) — tidak pernah kode mentah.
 *  2. `STATUS_TONE` — nada tiap kode (6 nada B4 §3.9): netral · info · berhasil · perhatian · bahaya · khusus.
 *     `DOMAIN_TONE` menimpa bila arti kode berbeda per ranah.
 *  3. Ikon — status selalu ikon + teks + warna (WCAG 1.4.1, prinsip KN_37 §1.3): ikon bawaan per nada, ditimpa per kode.
 *
 * Aturan nada: berhasil = selesai/baik; info = sedang berjalan/terbuka; perhatian = menunggu orang/ditahan/sebagian;
 * bahaya = gagal/ditolak/rusak (perlu tindakan); netral = draf/arsip/dibatalkan/final pasif; khusus = kategori
 * (dipesan, makloon, sampel) — bukan hijau/kuning/merah.
 */
import { docStatusLabel } from "./docStatus";
import kamusStatus from "./kamusStatus.json";

export const TONES = ["neutral", "info", "success", "warning", "danger", "special"];

// ── 1. Label per ranah (dipindah 1:1 dari peta lama; istilah tidak diubah) ─────────────────────────────────────
export const DOMAIN_LABELS = {
  /** G8-A — e-katalog untuk pelanggan (status dihitung server) */
  // G7-L1 — konten dan kampanye marketing (kampanye "selesai" = lewat tanggal selesainya, dihitung layar)
  konten: { idea: "Ide", draft: "Draf", review: "Ditinjau", approved: "Disetujui", scheduled: "Terjadwal", published: "Tayang", cancelled: "Batal" },
  kampanye: { active: "Berjalan", upcoming: "Belum mulai", finished: "Selesai", archived: "Arsip" },
  biaya_kampanye: { posted: "Tercatat", void: "Dibatalkan", pending_approval: "Menunggu persetujuan", paid: "Lunas", cancelled: "Ditolak" },
  pelanggan: { active: "Aktif", inactive: "Nonaktif", merged: "Digabung" },
  kredit_pelanggan: { active: "Sehat", warning: "Perhatian", blocked: "Terblokir" },
  hasil_tagih: { paid: "Lunas", promised: "Dijanjikan", contacted: "Dihubungi", no_response: "Tidak merespons", escalated: "Dinaikkan" },
  akun_sosmed: { active: "Aktif", inactive: "Nonaktif" },
  etalase: { tampil: "Tampil", terjadwal: "Terjadwal", selesai: "Selesai", mati: "Dimatikan" },   // G5-B
  ekatalog: { aktif: "Aktif", kedaluwarsa: "Lewat masa berlaku", dicabut: "Dicabut" },
  /** dulu `features/wms/inventory/inventoryConstants.jsx` ROLL_STATUS_META */
  roll: {
    available: "Tersedia", reserved: "Dipesan", committed: "Dialokasikan", picked: "Sudah Diambil",
    packed: "Sudah Dikemas", quarantine: "Karantina", receiving: "Sedang Diterima", blocked: "Diblokir",
    damaged: "Rusak", sold: "Terjual", in_transit_inbound: "Dalam Perjalanan (Masuk)",
    in_transit_transfer: "Dalam Perjalanan (Transfer)", in_transit_intercompany: "Dalam Perjalanan (Antar-PT)",
    in_transit_sales: "Dalam Perjalanan (Penjualan)", consumed: "Habis Terpakai", delivered: "Terkirim",
    returned_supplier: "Diretur ke Supplier", subcon: "Di Makloon", hold: "Ditahan",
    /** FIX-10 — status roll `wip` (perbaikan / proses) dulu tanpa label ranah; istilah layar yang sudah ada (Stok WIP) */
    wip: "WIP (Proses)",
    /** FIX-9 — panjang roll dikunci cadangan bahan makloon (bukan status roll; lencana tambahan, KN_32 "Cadangan makloon") */
    makloon_reserved: "Dicadangkan makloon",
  },
  /** dulu `features/wms/transfer/transferConstants.jsx` STATUS_MAP */
  transfer: {
    draft: "Draf", waiting_approval: "Menunggu Persetujuan", approved: "Disetujui", picking: "Pengambilan",
    staging: "Disiapkan", dispatched: "Dalam Perjalanan", partially_received: "Diterima Sebagian", completed: "Selesai",
    returned: "Dikembalikan", returning: "Batal — kembali ke asal", rejected: "Ditolak", cancelled: "Dibatalkan",
  },
  /** dulu `features/mobile/MobileWarehouseApp.jsx` STATUS_ID (kartu tugas HP gudang) */
  task_hp: {
    pending: "Menunggu", created: "Baru", waiting_goods: "Menunggu barang", receiving: "Menerima", qc_check: "Cek QC",
    qc_pending: "Menunggu QC", qc_rejected: "Ditolak QC", put_away: "Simpan", picking: "Ambil", picked: "Sudah diambil",
    packing: "Kemas", packed: "Sudah dikemas", escalated: "Eskalasi", completed: "Selesai", shipped: "Terkirim",
    dispatched: "Diberangkatkan", cancelled: "Dibatalkan",
  },
  /** dulu `features/wms/putawayUtils.js` PA_STATUS */
  putaway: {
    draft: "Draf — cek & terbitkan", open: "Terbuka", in_transit: "Dalam Perjalanan", partially_received: "Tiba Sebagian",
    completed: "Selesai", completed_with_exception: "Selesai + Exception", exception: "Exception",
    returned: "Dikembalikan ke Transit", cancelled: "Draf Dibatalkan",
  },
  /** dulu `features/inventory/registration/registrationApi.js` STATUS_LABEL */
  registration: {
    draft: "Draf", running: "Berjalan", pending_approval: "Menunggu persetujuan", approved: "Disetujui",
    approved_with_exceptions: "Disetujui — ada pengecualian", rejected: "Ditolak",
  },
  /** dulu `features/rfid/printerLabels.js` JOB_STATUS / ITEM_STATUS */
  print_job: {
    queued: "Antre Cetak", printing: "Sedang Dicetak", printed: "Tercetak", partial: "Tercetak Sebagian",
    failed: "Gagal Cetak", needs_review: "Perlu Ditinjau", verified: "Terverifikasi",
    verified_with_issues: "Verif. Bermasalah", cancelled: "Dibatalkan",
  },
  print_item: {
    pending: "Menunggu", started: "Sedang dicetak", confirmed: "Tercetak", failed: "Gagal", unknown: "Tidak pasti",
    cancelled: "Dibatalkan",
  },
  /** Pembayaran sebuah pesanan/faktur (`components/PaymentBadge.jsx`). */
  payment: { unpaid: "Belum bayar", partial: "Bayar Sebagian", partially_paid: "Bayar Sebagian", paid: "Lunas",
    overdue: "Lewat jatuh tempo", void: "Dianulir" },
  // ── Pembelian (G7-L2); PR, PO, dan order makloon ada di kamus server ──
  rfq: { draft: "Draf", open: "Berjalan", siap: "Siap diputuskan", awarded: "Pemenang dipilih", cancelled: "Dibatalkan" },
  /** Kontrak pembelian bertahap (dulu "Blanket PO"); status dihitung server dari masa berlaku dan sisanya. */
  kontrak_po: { active: "Aktif", exhausted: "Habis", expired: "Lewat masa berlaku", closed: "Ditutup" },
  kontrak_harga: { draft: "Draf", active: "Aktif", expired: "Lewat masa berlaku", terminated: "Dihentikan" },
  landed_cost: { draft: "Draf", pending_approval: "Menunggu persetujuan", applied: "Diterapkan", paid: "Lunas", cancelled: "Dibatalkan" },
  /** Master mitra/pemasok/resep. */
  mitra: { active: "Aktif", inactive: "Nonaktif" },
  // G7-L5 — akuntansi, pajak, SDM
  journal: { posted: "Terposting", void: "Dianulir" },
  recurring: { aktif: "Aktif", jeda: "Dijeda", selesai: "Selesai" },
  /** G4-A — keadaan satu kiriman (dihitung server dari tugas gudang, surat jalan, dan pengirimannya) */
  kiriman: { rencana: "Rencana sales", final: "Ditetapkan logistik", disiapkan: "Disiapkan gudang", siap: "Siap dimuat",
    sj: "Surat jalan terbit", jalan: "Dalam perjalanan", gagal: "Gagal kirim", selesai: "Diterima", batal: "Dibatalkan" },
  /** G4-A — titik jemput barang retur di perjalanan sopir */
  jemput_retur: { rencana: "Belum dijemput", dibawa: "Sudah dibawa", gagal: "Tidak terambil" },
};

// G2-B — jenis dokumen yang punya kamus di server (pesanan, PO, penerimaan, tugas gudang, retur, opname, faktur, dan lainnya)
// memakai labelnya dari sana; berkasnya dibangkitkan `scripts/buat_kamus_status.py` dan dijaga INV-STATUS-01.
Object.assign(DOMAIN_LABELS, kamusStatus.ranah);

/** Ranah label sebuah jenis dokumen (`doc_type` server); tidak dikenal → undefined (peta umum). */
export const ranahDokumen = (docType) => kamusStatus.jenis[docType]?.ranah;

// ── 2. Nada ────────────────────────────────────────────────────────────────────────────────────────────────────
const T = (tone, codes) => Object.fromEntries(codes.map((c) => [c, tone]));
export const STATUS_TONE = {
  ...T("neutral", ["draft", "cancelled", "closed", "archived", "inactive", "void", "voided", "expired", "sold",
    "consumed", "returned_supplier", "legacy_completed", "created", "new", "pending", "returned", "released",
    "offline", "retired", "deactivated", "not_applicable"]),
  ...T("info", ["open", "approved", "assigned", "in_progress", "processing", "picking", "packing", "staging",
    "receiving", "reading", "counting", "closing", "running", "scheduled", "queued", "printing", "started",
    "loaded", "in_transit", "in_transit_inbound", "in_transit_transfer", "in_transit_intercompany",
    "in_transit_sales", "dispatched", "put_away", "putaway", "submitted", "picked", "packed", "shipped",
    "online", "connected", "waiting_dispatch"]),
  ...T("success", ["available", "completed", "done", "delivered", "received", "verified", "posted", "paid",
    "active", "passed", "confirmed", "settled", "green", "ok", "ready", "printed"]),
  ...T("warning", ["waiting_approval", "pending_approval", "waiting_goods", "waiting_stock", "waiting", "qc_pending",
    "qc_check", "review", "reconcile", "partially_received", "partially_shipped", "partial", "partially_picked",
    "partially_paid", "quarantine", "karantina", "hold", "on_hold", "blocked", "hold_shade", "escalated",
    "returning", "needs_review", "approved_with_exceptions", "completed_with_exception", "unknown",
    "received_hold", "low", "stale", "yellow", "warning", "awaiting_invoice"]),
  ...T("danger", ["rejected", "failed", "damaged", "qc_rejected", "exception", "verified_with_issues", "lost",
    "missing", "error", "overdue", "received_damaged", "red", "rework", "empty", "alarm"]),
  ...T("special", ["reserved", "committed", "subcon", "sample", "in_process", "earmarked", "makloon_reserved"]),
};

/** Kode yang artinya berbeda di ranah tertentu. */
export const DOMAIN_TONE = {
  roll: { picked: "info", packed: "info", delivered: "neutral", hold: "warning", wip: "special" },
  task_out: { dispatched: "success", created: "neutral" },
  task_hp: { dispatched: "success", shipped: "success" },
  putaway: { returned: "warning", cancelled: "neutral", draft: "special" },
  print_job: { printed: "warning", partial: "warning" },
  print_item: { confirmed: "success" },
  transfer: { approved: "info", dispatched: "info", returned: "neutral" },
  lot: { released: "success", in_process: "info" },
  grn: { closed: "success" },
  cycle_count: { submitted: "warning" },
  // Rancangan Des 2026: abu = belum mulai · biru = berjalan · hijau = beres · oranye = perlu perhatian · merah = batal/ditolak.
  sales_order: { reserved: "neutral", confirmed: "info", picked: "info", shipped: "info", cancelled: "danger" },
  sales_return: { inspecting: "info", inspected: "warning", refund_settled: "success", credit_settled: "success", nego_settled: "success" },
  payment: { unpaid: "neutral" },
  konten: { idea: "neutral", draft: "neutral", review: "warning", approved: "info", scheduled: "info", published: "success", cancelled: "danger" },
  kampanye: { active: "info", upcoming: "neutral", finished: "success", archived: "neutral" },
  pelanggan: { merged: "warning" },
  kredit_pelanggan: { blocked: "danger" },
  hasil_tagih: { promised: "info", contacted: "neutral", no_response: "warning", escalated: "danger" },
  biaya_kampanye: { posted: "info", void: "neutral", pending_approval: "warning", paid: "success", cancelled: "danger" },
  etalase: { tampil: "success", terjadwal: "info", selesai: "neutral", mati: "neutral" },
  kiriman: { rencana: "neutral", final: "info", disiapkan: "info", siap: "info", sj: "info", jalan: "info", gagal: "danger", selesai: "success", batal: "neutral" },
  perjalanan: { disusun: "neutral", berangkat: "info", selesai: "success", batal: "neutral" },
  jemput_retur: { rencana: "neutral", dibawa: "success", gagal: "danger" },
  ekatalog: { aktif: "success", kedaluwarsa: "warning", dicabut: "danger" },
  // G7-L2 — dokumen batal di Pembelian = abu (tidak perlu tindakan), hanya yang ditolak merah.
  purchase_requisition: { approved: "info", converted: "success" },
  purchase_order: { pending: "neutral", receiving: "info", partial: "info", closed_short: "neutral" },
  rfq: { siap: "warning", awarded: "success" },
  kontrak_po: { exhausted: "warning", expired: "warning", closed: "neutral" },
  kontrak_harga: { expired: "warning", terminated: "neutral" },
  landed_cost: { applied: "info", paid: "success" },
  makloon_order: { in_process: "info", partially_received: "info" },
  // G2-B — status dokumen dari kamus server
  special_order: { confirmed: "info", in_production: "info", ready: "warning", cancelled: "neutral" },
  design_request: { submitted: "warning", delivered: "warning", revision: "danger", approved: "success" },
  md_sample: { sent: "info", assessed: "success", pending_pic: "warning", decided: "success" },
  doc_amendment: { applied: "success", auto_applied: "success" },
  credit_note: { pending_finance: "warning", issued: "info" },
  visit_plan: { rencana: "info", selesai: "success", batal: "neutral" },
  visit: { ongoing: "info" },
  lead: { new: "neutral", qualified: "info", proposal: "info", won: "success", lost: "danger" },
  // G7-L5 — akuntansi, pajak, SDM
  tax_invoice: { draf: "neutral", normal: "success", pengganti: "success", diganti: "neutral", batal: "danger" },
  input_tax: { recorded: "success", cancelled: "danger" },
  journal: { posted: "success", void: "danger" },
  recurring: { aktif: "success", jeda: "warning", selesai: "neutral" },
};

// ── 3. Ikon (nama ikon lucide; dipetakan ke komponen di `components/StatusBadge.jsx`) ─────────────────────────────
export const TONE_ICON = {
  neutral: "circle", info: "dot", success: "check", warning: "alert", danger: "x", special: "tag",
};
export const STATUS_ICON = {
  draft: "draft", cancelled: "ban", void: "ban", voided: "ban", rejected: "x", failed: "x",
  waiting_approval: "clock", pending_approval: "clock", waiting_goods: "clock", waiting_stock: "clock",
  waiting: "clock", pending: "clock", queued: "clock", scheduled: "clock", qc_pending: "shield", qc_check: "shield",
  quarantine: "shield", karantina: "shield", hold: "pause", on_hold: "pause", blocked: "pause", hold_shade: "pause",
  in_transit: "truck", in_transit_inbound: "truck", in_transit_transfer: "truck", in_transit_intercompany: "truck",
  in_transit_sales: "truck", dispatched: "truck", loaded: "truck", returning: "truck", shipped: "truck",
  escalated: "alert", closed: "archive", archived: "archive", makloon_reserved: "lock",
};

const _own = (m, k) => (m && Object.prototype.hasOwnProperty.call(m, k) ? m[k] : undefined);
const _key = (s) => String(s || "").trim().toLowerCase().replace(/[\s-]+/g, "_");

/** Label Indonesia sebuah status (ranah dulu, lalu peta umum). Kosong → "—". Tidak pernah kode mentah. */
export function statusLabel(status, domain) {
  if (status === null || status === undefined || status === "") return "—";
  const s = String(status);
  const dm = domain ? DOMAIN_LABELS[domain] : null;
  return _own(dm, s) || _own(dm, _key(s)) || docStatusLabel(s) || "—";
}

/** Nada sebuah status (ranah dulu, lalu umum, bawaan netral). */
export function statusTone(status, domain) {
  const k = _key(status);
  return _own(DOMAIN_TONE[domain], k) || _own(STATUS_TONE, k) || "neutral";
}

/** Nama ikon sebuah status: penimpaan per kode, lalu bawaan nada. */
export function statusIcon(status, tone) {
  return _own(STATUS_ICON, _key(status)) || TONE_ICON[tone] || TONE_ICON.neutral;
}

/** { label, tone, icon } untuk satu status. `label`/`tone` eksplisit (dari layar) menang. */
export function statusMeta(status, { domain, label, tone } = {}) {
  const t = TONES.includes(tone) ? tone : statusTone(status, domain);
  return { label: label || statusLabel(status, domain), tone: t, icon: statusIcon(status, t) };
}

/** Pil lama (`pill-*` / warna `Pill`) → nada baku. Dipakai pembungkus lama selama peralihan. */
export const LEGACY_TONE = {
  "pill-success": "success", "pill-info": "info", "pill-warning": "warning", "pill-danger": "danger",
  "pill-muted": "neutral", "pill-purple": "special",
  green: "success", blue: "info", info: "info", orange: "warning", red: "danger", purple: "special", gray: "neutral",
};

/** Label per ranah sebagai peta {kode: label} — untuk opsi saringan & kolom CSV layar. */
export const domainLabels = (domain) => ({ ...(DOMAIN_LABELS[domain] || {}) });
