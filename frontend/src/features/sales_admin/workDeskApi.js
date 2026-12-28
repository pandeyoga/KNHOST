/**
 * workDeskApi.js — FASE E-8 (E8.7/E8.13/E8.15/E8.20) · **MEJA KERJA** (Admin Sales & Finance).
 *
 * SATU tempat untuk panggilan API kedua meja + kamus tampilannya. Alasannya bukan
 * kerapian: dua meja membicarakan ANTREAN yang sama-sama berisi "pesanan", "retur",
 * "jatuh tempo". Kalau tiap layar menyalin label & warnanya sendiri, satu keadaan
 * (`pending_approval`) berakhir dengan dua kata berbeda di dua layar — dan pengguna
 * menyimpulkan ada dua hal berbeda.
 *
 * Pembagian meja mengikuti keputusan pemilik E8.10b#2: faktur pajak & uang masuk
 * ada di **Meja Finance**, alur pesanan & pemenuhan di **Meja Admin Sales**.
 */
import axios, { API } from "../../services/apiClient";
import { moneyPost } from "../../utils/moneyRequest";
import { docStatusLabel } from "../../utils/docStatus";
import { formatDate } from "../../utils/formatters";
import { sebabKredit } from "../../utils/soStatus";
import {
  AlertTriangle, ArrowLeftRight, BadgeCheck, Banknote, CalendarClock, CheckCircle2, ClipboardCheck, Factory, FileSignature, FlaskConical, GitBranch, Lock,
  PackageCheck, PackageOpen, PackageSearch, Palette, Printer, RotateCcw, Scale, Scissors, ShieldCheck, ShieldQuestion, ShoppingCart, Store, Truck, Undo2,
  UserCheck, Users, Wallet,
} from "lucide-react";

// ─── PANGGILAN API ──────────────────────────────────────────────────────────
export const salesAdminDesk = (params = {}) =>
  axios.get(`${API}/sales-admin/desk`, { params }).then((r) => r.data);

export const financeDesk = (params = {}) =>
  axios.get(`${API}/finance/desk`, { params }).then((r) => r.data);

/** U-2 (2026-09) — antrean pribadi per peran (bagian Kotak Kerja). */
export const myDesk = (params = {}) =>
  axios.get(`${API}/desks/me`, { params }).then((r) => r.data);

/** Daftar periksa kelengkapan (read-only) — dibaca sebelum Periksa & lepas. */
export const verificationPreview = (orderId) =>
  axios.get(`${API}/sales-orders/${orderId}/verification`).then((r) => r.data);

/** Trial 22 Okt (E8) — SATU langkah Admin Sales: periksa → ajukan → lepas ke gudang (menunggu ACC → otomatis
 *  dilepas sesudah ACC; `hold` = tahan dulu). Respons: { order, released, release_state }; pesanan wajib bayar dulu yang
 *  belum dibayar → `released: false`, `release_state.waiting: "bayar"` (bukan galat). */
export const reviewRelease = (orderId, note = "", hold = false) =>
  axios.post(`${API}/sales-orders/${orderId}/review-release`, { note, hold }).then((r) => r.data);

/** Lepas ke gudang pesanan yang sebelumnya ditahan Admin Sales. */
export const releaseOrder = (orderId) =>
  axios.post(`${API}/sales-orders/${orderId}/release`).then((r) => r.data);

/** Trial 22 Okt (E10) — harga khusus DITOLAK → sales lanjut dengan harga normal. */
export const continueNormalPrice = (orderId, approvalId) =>
  axios.post(`${API}/sales-orders/${orderId}/approvals/${approvalId}/continue-normal-price`).then((r) => r.data);

/** Pesan satu kalimat sesudah Periksa & lepas / Lepas — apa yang terjadi dan langkah berikutnya. */
export function releaseMessage(res, fallbackNumber = "") {
  const o = res?.order || {};
  const n = o.number || fallbackNumber;
  const st = res?.release_state || {};
  if (res?.released || ["confirmed", "partially_picked", "picked"].includes(o.status)) return `${n} diperiksa & dilepas ke gudang. Tugas ambil sudah lahir.`;
  if (st.hold) return `${n} diperiksa & DITAHAN. Tekan [Lepas ke gudang] di antrean "Ditahan" bila sudah boleh.`;
  // G2-A (keputusan pemilik M4) — sedang diajukan batal/tutup sisa: lepas ditunda sampai permintaannya diputus
  // (sesudah "Tahan dulu": pesan tahan di atas yang berlaku — lepas otomatis tidak menyentuh pesanan yang ditahan).
  if (st.waiting === "batal") return `${n} diperiksa, sedang diajukan batal/tutup sisa; dilepas ke gudang otomatis bila permintaannya ditolak atau ditarik.`;
  if (st.waiting === "acc") return `${n} diperiksa, menunggu ACC Manajer; dilepas ke gudang otomatis sesudah ACC.`;
  if (st.waiting === "ditolak") return `${n} diperiksa, harga khusus DITOLAK, menunggu sales (ajukan harga lain · lanjut harga normal · batalkan).`;
  if (st.waiting === "stok") return `${n} diperiksa, kurang stok: lanjut [Putuskan pemenuhan]; dilepas otomatis saat stok tersedia.`;
  // Lapor Bayar (LB-T2) — wajib bayar dulu: berhenti di "Bayar dicek Finance", dilepas otomatis sesudah bayar diterima.
  if (st.waiting === "kredit") return `${n} diperiksa, ${sebabKredit(o)}; dilepas ke gudang otomatis sesudah dibayar atau diizinkan Finance.`;
  if (st.waiting === "bayar") return `${n} diperiksa, menunggu pembayaran dicek Finance; dilepas ke gudang otomatis sesudah bayar diterima.`;
  return `${n} diperiksa.`;
}

/** Ajukan SO terverifikasi ke gerbang persetujuan (tanpa gerbang → otomatis Disetujui). */
export const submitOrderForApproval = (orderId) =>
  axios.post(`${API}/sales-orders/${orderId}/submit-for-approval`).then((r) => r.data);

export const fulfillmentOptions = (orderId) =>
  axios.get(`${API}/sales-admin/orders/${orderId}/fulfillment`).then((r) => r.data);

export const fulfillmentPlan = (orderId) =>
  axios.get(`${API}/sales-admin/orders/${orderId}/fulfillment-plan`).then((r) => r.data);

/** `payload.dilihat` = kekurangan yang tampil saat rencananya disusun; `key` = Idempotency-Key dari `useIntentKey`. Keputusan yang sama
 *  terkirim dua kali = satu transaksi. */
export const fulfillmentPlanDecide = (orderId, payload, key) =>
  moneyPost(`${API}/sales-admin/orders/${orderId}/fulfillment-plan`, payload, key).then((r) => r.data);

/** US12 — perjalanan pesanan (read-only, tanpa akses layar gudang). */
export const orderJourney = (orderId) =>
  axios.get(`${API}/sales-orders/${orderId}/journey`).then((r) => r.data);

export const issueTaxInvoice = (orderId, body = {}) =>
  axios.post(`${API}/sales-orders/${orderId}/tax-invoice`, body).then((r) => r.data);

// ─── KAMUS TAMPILAN ANTREAN ─────────────────────────────────────────────────
// `tone` dipakai untuk ikon & angka; `bg` untuk latar lencana ikon — keduanya token `var(--kn-*)` (ungu lama → `special`).
export const QUEUE_META = {
  perlu_verifikasi:    { icon: ClipboardCheck, tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  siap_dikonfirmasi:   { icon: CheckCircle2,   tone: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  menunggu_manajer:    { icon: ShieldQuestion, tone: "var(--kn-special-text)", bg: "var(--kn-special-soft)" },
  harga_ditolak:       { icon: AlertTriangle,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  siap_cetak_dokumen:  { icon: Printer,        tone: "var(--kn-action)",       bg: "var(--kn-action-soft)" },
  perlu_dipenuhi:      { icon: PackageSearch,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  jatuh_tempo:         { icon: CalendarClock,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  retur:               { icon: RotateCcw,      tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  permintaan_internal: { icon: ArrowLeftRight, tone: "var(--kn-action)",       bg: "var(--kn-action-soft)" },
  siap_faktur_pajak:   { icon: FileSignature,  tone: "var(--kn-special-text)", bg: "var(--kn-special-soft)" },
  uang_masuk:          { icon: Wallet,         tone: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  selisih_bayar:       { icon: Scale,          tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  denda_draft:         { icon: AlertTriangle,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  // M5 / M30 (pemilik 16 Nov) — kartu baru Meja MD & keputusan eskalasi gudang.
  makloon_jalan:       { icon: ArrowLeftRight, tone: "var(--kn-action)",       bg: "var(--kn-action-soft)" },
  // G3-A (N10-04) — langkah makloon yang kainnya di mitra dan tenggatnya lewat / tinggal beberapa hari.
  makloon_tenggat:     { icon: CalendarClock,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  makloon_faktur:      { icon: FileSignature,  tone: "var(--kn-warning-text)", bg: "var(--kn-warning-soft)" },
  makloon_tanpa_po:    { icon: AlertTriangle,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },   // T-26
  po_bahan:            { icon: PackageSearch,  tone: "var(--kn-success-text)", bg: "var(--kn-success-soft)" },
  eskalasi_keputusan:  { icon: AlertTriangle,  tone: "var(--kn-danger-text)",  bg: "var(--kn-danger-soft)" },
  // T-08 — antrean Meja Peran yang dulu semuanya bergambar sama.
  ...Object.fromEntries(Object.entries({
    od_kunci_harga: Lock, od_siap_kirim: PackageCheck, retur_belum_kembali: Truck, pelanggan_tanpa_sales: Users, toko_tanpa_belanja: Store,
    permintaan_pegang: UserCheck, verifikasi_toko: ShieldCheck,
    pr: ShoppingCart, od_pemenuhan: GitBranch, acuan: ClipboardCheck, desain: Palette, sample: FlaskConical, makloon_jalan: Factory,
    outbound: PackageOpen, sj_belum_diangkut: Truck, qc_pesanan: ShieldQuestion, spk: ClipboardCheck, inbound: PackageSearch, persetujuan_gudang: ShieldCheck,
    logistik: Truck, retur_terima_qc: RotateCcw, retur_qc2_menunggu_kiriman: Truck, retur_qc2_kembalikan: Undo2,
    bayar_sampel: Banknote, siap_gudang: Scissors,
  }).map(([id, icon]) => [id, { icon, tone: "var(--kn-action)", bg: "var(--kn-action-soft)" }])),
};

export const DEFAULT_QUEUE_META = {
  icon: BadgeCheck, tone: "var(--kn-action)", bg: "var(--kn-action-soft)",
};

export const queueMeta = (id) => QUEUE_META[id] || DEFAULT_QUEUE_META;

// ─── LENCANA BARIS ──────────────────────────────────────────────────────────
// Kunci = status/penanda MENTAH dari server (huruf kecil). Nilai = kata yang
// dibaca pengguna. Tanpa kamus ini layar menuliskan `partially_shipped` mentah.
const BADGE_LABEL = {
  draft: "Draf",
  reserved: "Dipesan",
  waiting_approval: "Menunggu persetujuan",
  waiting_stock: "Pending (menunggu barang)",
  approved: "Disetujui",
  confirmed: "Terkonfirmasi",
  partially_picked: "Sebagian diambil",
  picked: "Sudah diambil",
  partially_shipped: "Sebagian dikirim",
  shipped: "Dikirim",
  dispatched: "Dikirim",
  done: "Selesai",
  cancelled: "Dibatalkan",
  menunggu: "Menunggu manajer",
  // Lapor Bayar (R21) — antrean `lapor_bayar` Meja Keuangan: laporan menunggu Finance, bukan manajer.
  "menunggu dicek": "Menunggu dicek", "sedang diproses": "Sedang diproses", "macet, ulangi": "Macet, ulangi",
  "menunggu acc": "Menunggu ACC", ditahan: "Ditahan", ditolak: "Harga ditolak",
  // F1 (kwitansi otomatis dari mutasi) — kode alasan kartu antrean `mutasi_berkode` Meja Keuangan (`f1.alasan_kode`).
  nominal_beda: "Nominal beda", kode_ganda: "Dua kode", rekening_beda: "Rekening beda",
  rekening_tolak_cara: "Rekening tak menerima cara bayar", pesanan_mati: "Pesanan batal", sudah_lunas: "Sudah lunas",
  laporan_beda: "Laporan bayar beda", laporan_diproses: "Laporan sedang diproses",
  laporan_dan_kwitansi: "Kwitansi & laporan menunggu", periode_tutup: "Periode ditutup", pt_tidak_jelas: "PT tak jelas",
  selisih_perlu_putusan: "Perlu putusan selisih", otomatis_mati: "Otomatis mati", galat: "Gagal otomatis",
  kemungkinan_ganda: "Mungkin impor ganda",   // R11 — mutasi serupa (tanggal, nominal, kode) sudah dicatat
  diajukan_batal: "Sedang diajukan batal",    // G2-A (M4) — uang ditahan sampai permintaan batal/tutup sisa diputus
  covered: "Barang masuk menutup",
  partial: "Tertutup sebagian",
  uncovered: "Belum ada penutup",
  lewat: "Lewat tempo",
  terlambat: "Terlambat",
  segera: "Segera jatuh tempo",
  pending_approval: "Menunggu persetujuan",
  pending_process: "Menunggu diproses",
  quarantine: "Karantina",
  submitted: "Diajukan",
  open: "Terbuka",
  pending: "Menunggu",
  // WMS / logistik / inspeksi
  picking: "Pengambilan", packing: "Pengepakan", packed: "Terkemas", loading: "Pemuatan",
  scheduled: "Terjadwal", prepared: "Disiapkan", loaded: "Dimuat", in_transit: "Dalam perjalanan",
  delivered: "Terkirim", failed: "Gagal", terkirim: "Terkirim", gagal: "Gagal", opname: "Opname",
  transfer: "Transfer", receiving: "Penerimaan", assigned: "Ditugaskan", in_progress: "Berjalan",
  kewajiban: "Kewajiban", "diakui (historis)": "Diakui (historis)",
  // Cek UI UAT v3 — status tugas gudang yang dulu tampil mentah ("created") di Meja Saya Gudang
  created: "Siap diambil", staging: "Siap muat", escalated: "Dieskalasi", qc_pending: "Menunggu QC",
  completed: "Selesai", qc_check: "Pemeriksaan QC", put_away: "Penyimpanan",
  // UAT 24 Okt (audit UI tahap 2) — G2-13: tingkat keparahan baris Meja Saya dulu tampil mentah ("warning · 84").
  warning: "Perlu perhatian", info: "Info", critical: "Mendesak", high: "Tinggi", medium: "Sedang", low: "Rendah",
  // Masukan 16 Nov — kode yang masih tampil mentah ("Revision") di meja desain/sample.
  revision: "Revisi", sent: "Terkirim ke pelanggan", assessed: "Perlu diputuskan", decided: "Diputuskan",
  in_process: "Di mitra", partially_received: "Diterima sebagian", "menunggu faktur": "Menunggu faktur",
  // G3-A (N10-04) — kartu tenggat makloon (`status_tenggat` server).
  "lewat tenggat": "Lewat tenggat", "mendekati tenggat": "Mendekati tenggat",
  "disetujui · belum direalisasi": "Disetujui · belum direalisasi",
};

// Nada lencana = token warna `kn-*` (satu sumber dengan tokens.css) — dulu hex lepas per kelompok.
const BADGE_TONE = {
  danger: "border-kn-danger-soft bg-kn-danger-soft text-kn-danger-text",
  warn: "border-kn-warning-soft bg-kn-warning-soft text-kn-warning-text",
  ok: "border-kn-success-soft bg-kn-success-soft text-kn-success-text",
  info: "border-kn-action-soft bg-kn-action-soft text-kn-action",
  mute: "border-kn-neutral-soft bg-kn-neutral-soft text-kn-text-2",
};

const BADGE_GROUP = {
  danger: ["lewat", "terlambat", "uncovered", "cancelled", "quarantine", "failed", "gagal", "diakui (historis)", "ditolak", "critical", "high",
           "macet, ulangi", "galat", "lewat tenggat"],
  warn: ["segera", "partial", "menunggu", "menunggu acc", "menunggu dicek", "ditahan", "waiting_approval", "waiting_stock",
         "pending_approval", "pending_process", "pending", "draft", "warning", "medium",
         // F1 — kartu mutasi berkode: perlu dicek Finance
         "nominal_beda", "kode_ganda", "rekening_beda", "rekening_tolak_cara", "pesanan_mati", "sudah_lunas", "laporan_beda",
         "laporan_diproses", "laporan_dan_kwitansi", "periode_tutup", "pt_tidak_jelas", "selisih_perlu_putusan",
         "otomatis_mati", "kemungkinan_ganda", "diajukan_batal", "mendekati tenggat",
         "prioritas tinggi", "belum dijawab", "belum diambil", "perlu diperiksa"],   // G8-B — tugas
  ok: ["approved", "confirmed", "picked", "shipped", "dispatched", "done", "covered", "delivered", "terkirim", "packed", "loaded"],
  info: ["reserved", "submitted", "open", "partially_picked", "partially_shipped", "picking", "packing", "loading",
         "scheduled", "prepared", "in_transit", "receiving", "assigned", "in_progress", "kewajiban", "info", "low",
         "sedang diproses"],
};

/** Kata Indonesia untuk penanda baris; tak dikenal → label status bersama (docStatusLabel), tidak dibuang. */
export function badgeLabel(badge) {
  if (!badge) return "";
  const key = String(badge).toLowerCase();
  return BADGE_LABEL[key] || docStatusLabel(badge);
}

/** Kelompok nada lencana: danger | warn | ok | info | mute. */
export function badgeGroup(badge) {
  const key = String(badge || "").toLowerCase();
  return Object.keys(BADGE_GROUP).find((g) => BADGE_GROUP[g].includes(key)) || "mute";
}

/** Kelas nada lencana (garis + latar + teks, token `kn-*`) menurut kelompoknya. */
export function badgeClass(badge) {
  return BADGE_TONE[badgeGroup(badge)];
}

// ─── ISYARAT UMUR (SLA) ─────────────────────────────────────────────────────
// US15 menuntut "umur tertua" terbaca. Angka telanjang tidak menjelaskan apa pun —
// yang menolong adalah WARNA yang memberi tahu kapan sebuah baris mulai basi.
export function ageTone(days) {
  const d = Number(days || 0);
  if (d >= 7) return { cls: BADGE_TONE.danger, label: `${d} hari` };
  if (d >= 3) return { cls: BADGE_TONE.warn, label: `${d} hari` };
  if (d >= 1) return { cls: BADGE_TONE.info, label: `${d} hari` };
  // 23 Okt — umur = selisih 24 jam, bukan tanggal kalender: dokumen kemarin 13.45 berumur 0 → "hari ini" menyesatkan.
  return { cls: BADGE_TONE.mute, label: "< 1 hari" };
}

/** Teks umur baris: lewat tempo → "lewat n hari" / "jatuh tempo hari ini"; selain itu label umur biasa. */
export function ageText(row) {
  const d = Number((row && row.age_days) || 0);
  if (row && row.age_kind === "overdue") return d <= 0 ? "jatuh tempo hari ini" : `lewat ${d} hari`;
  return ageTone(d).label;
}

/** Tanggal + jam WIB ringkas, mis. "06 Okt 14.05". */
export function fmtWhen(iso) {
  if (!iso) return "-";
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return formatDate(iso);   // tanggal saja (jatuh tempo): tanpa jam karangan
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" });
}

/** Tujuan tombol aksi Pelacak SO: tahap gudang → Barang Keluar, selain itu → detail SO. */
export function soTrackerLink(r) {
  // SOS (pesanan sample) dikerjakan di layar Pesanan Sample, bukan di daftar pesanan penjualan.
  if (r.order_type === "sample") {
    return { view: "sample-orders", nav_id: "sample-orders", focus_type: "sample_order", focus_id: r.id, number: r.number };
  }
  // F-06 — tahap "Bukti terima (POD)" dikerjakan di Logistik: buka daftar pengiriman tersaring nomor SO.
  if ((r.owner_roles || []).includes("logistics")) {
    return { view: "logistics", nav_id: "logistics", focus_type: "sales_order", focus_id: "", number: r.number,
             logistics: { search: r.number } };
  }
  if ((r.owner_roles || []).some((x) => x === "warehouse_admin" || x === "warehouse")) {
    return { view: "wms-outbound", nav_id: "wms-operations", focus_type: "sales_order", focus_id: r.id, number: r.number };
  }
  return { ...ROW_TARGET.sales_order, focus_id: r.id, number: r.number };
}

// ─── TUJUAN NAVIGASI SATU BARIS ─────────────────────────────────────────────
// Meja kerja bukan tempat mengerjakan SEGALA hal; ia tempat MENEMUKAN pekerjaan
// lalu melompat ke layar yang memang menanganinya. Peta ini membuat lompatan itu
// satu klik (memakai `openDocument` yang sudah ada: navigasi + auto-buka dokumen).
export const ROW_TARGET = {
  sales_order:      { view: "orders",            nav_id: "sales-orders",  focus_type: "sales_order" },
  purchase_order:   { view: "purchasing",        nav_id: "purchase-orders", focus_type: "purchase_order" },
  sales_return:     { view: "returns",           nav_id: "sales-orders",  focus_type: "sales_return" },
  internal_request: { view: "internal-requests", nav_id: "sales-orders",  focus_type: "internal_request" },
  customer:         { view: "customers-crm",     nav_id: "customers-crm", focus_type: "customer" },
  special_order:    { view: "special-orders",    nav_id: "special-orders", focus_type: "special_order" },
  // Kas & Bank 4 (Tugas 4a) — pengajuan dana (PD): antrean Meja Keuangan "LPJ uang muka lewat tenggat" dan pemberitahuan
  // tenggat LPJ (`docLinkTarget`) membuka rincian PD di Kas Kecil (`PettyCashView` fokus `cash_advance`).
  cash_advance:     { view: "petty-cash",        nav_id: "cash-bank",     focus_type: "cash_advance" },
  // G1-A (09-CC-05) — tagihan pemasok (antrean "Hutang supplier jatuh tempo" kini memuat tagihan, termasuk tanpa PO).
  vendor_bill:      { view: "vendor-bills",      nav_id: "accounts-payable", focus_type: "vendor_bill" },
};

/** Antrean Finance menunjuk layar yang berbeda walau jenis dokumennya sama. */
export const FINANCE_QUEUE_TARGET = {
  siap_faktur_pajak: { view: "orders", nav_id: "sales-orders", focus_type: "sales_order" },
  lapor_bayar:       { view: "orders", nav_id: "sales-orders", focus_type: "sales_order", number_key: "order_number" },   // LB-T8 — laporan bayar → pesanannya
  uang_masuk:        { view: "customers-crm", nav_id: "customers-crm", focus_type: "customer" },
  selisih_bayar:     { view: "payment-plans", nav_id: "payment-plans", focus_type: "ar_receipt", tab: "selisih" },
  denda_draft:       { view: "payment-plans", nav_id: "payment-plans", focus_type: "penalty", tab: "denda" },
  // jatuh tempo → aging PER PELANGGAN: fokus ke pelanggannya (row.customer_id), bukan pesanannya
  jatuh_tempo:       { view: "ar-aging", nav_id: "ar-aging", focus_type: "customer", focus_key: "customer_id", number_key: "title" },
  hutang_jatuh_tempo: { view: "purchasing", nav_id: "purchase-orders", focus_type: "purchase_order" },
  // G4-C T9 — tagihan biaya menunggu ACC → Hutang › Tagihan tersorot (rincian: Setujui / Tolak).
  tagihan_biaya:     { view: "vendor-bills", nav_id: "accounts-payable", focus_type: "vendor_bill" },
  uang_muka_belum_kirim: { view: "orders", nav_id: "sales-orders", focus_type: "sales_order" },
  // keputusan owner 2026-10-21 — nota kredit batal item OD: tinjau di jejak amandemen detail SO.
  // Saringan tabel memakai nomor SO (row.order_number), bukan nomor nota — nomor CN tidak ada di daftar pesanan.
  nota_batal_item: { view: "orders", nav_id: "sales-orders", focus_type: "sales_order", number_key: "order_number" },
  // Cek UI UAT v3 (S14) — retur selesai QC: buka detail retur (panel Kompensasi) di menu Retur.
  retur_putus_nilai: { view: "returns", nav_id: "returns-hub", focus_type: "sales_return" },
  retur_harga: { view: "purchase-returns", nav_id: "purchase-returns", focus_type: "purchase_return" },
  // RQC-T12 — antrean Finance retur qc2: membuka retur (klaim membuka retur asalnya; tab Klaim = pekerjaan Task 13).
  retur_qc2_proses_uang: { view: "returns", nav_id: "returns-hub", focus_type: "sales_return" },
  retur_ongkir_tagih:    { view: "returns", nav_id: "returns-hub", focus_type: "sales_return" },
  retur_klaim_periksa:   { view: "returns", nav_id: "returns-hub", focus_type: "sales_return", focus_key: "return_id", number_key: "return_number" },
  // Cek UI UAT v3 (S12) — sample berbayar menunggu ACC bayar → detail di Pesanan Sample ([Setujui Pembayaran]).
  sample_acc_bayar: { view: "sample-orders", nav_id: "sample-orders", focus_type: "sample_order" },
  // Kas & Bank 3 (Tugas 4b) — rekening tunai jatuh tempo opname: "Buka layar penuh" → Opname Kas tersaring ke rekening
  // itu (riwayat opnamenya). Aksi baris "Opname" sendiri membuka form Hitung di tempat (FinanceDesk).
  opname_kas_jatuh_tempo: { view: "cash-counts", nav_id: "cash-bank", focus_type: "bank_account", focus_key: "account_id" },
};

/** G3-A — antrean Meja Saya yang dibangun pembangun Meja Keuangan (dirakit dari izin): tujuan per antrean. */
const ME_QUEUE_TARGET = {
  // G4-E (N5-1), G8-B — baris tugas membuka jendela tugasnya di Kotak Kerja.
  tugas_saya: { view: "my-desk", nav_id: "my-desk", focus_type: "todo_task" },
  opname_kas_jatuh_tempo: FINANCE_QUEUE_TARGET.opname_kas_jatuh_tempo,
};

/** Sesi #087 — tujuan baris Meja MD & Meja Admin Gudang (per ref_type). */
export const ROLE_DESK_TARGET = {
  design_request:     { view: "design-requests",       nav_id: "designer-hub",   focus_type: "design_request" },
  sample_request:     { view: "orders",                nav_id: "sales-orders",   focus_type: "sales_order" },
  // FE-06 — layar yang dirender = `price-approvals` (tab hub Persetujuan); `approvals` tidak punya renderer.
  price_approval:     { view: "price-approvals",       nav_id: "approval-inbox", focus_type: "price_approval" },
  purchase_return:    { view: "purchase-returns",      nav_id: "purchase-returns", focus_type: "purchase_return" },
  // Keputusan owner 2026-10-21 — antrean retur terima/QC di meja Gudang: menu "Retur" (returns-hub) yang juga
  // dimiliki Gudang/QC sejak F-11-layar (menu Penjualan `sales-orders` tidak dimiliki mereka).
  sales_return:       { view: "returns",               nav_id: "returns-hub",    focus_type: "sales_return" },
  md_sample:          { view: "rnd-samples",           nav_id: "rnd-hub",        focus_type: "md_sample" },
  purchase_requisition: { view: "purchase-requisitions", nav_id: "sourcing",     focus_type: "purchase_requisition" },
  inspection:         { view: "inspections",           nav_id: "quality-hub",    focus_type: "inspection" },
  shipment:           { view: "logistics",             nav_id: "logistics",      focus_type: "shipment" },
  wms_task:           { view: "wms-outbound",          nav_id: "wms-operations", focus_type: "wms_task" },
  // M5 — kartu SPK makloon di Meja MD membuka daftar Order Makloon tersorot.
  makloon_order:      { view: "makloon-orders",        nav_id: "purchase-orders", focus_type: "makloon_order" },
  repair_order:       { view: "repair-orders",         nav_id: "wms-operations", focus_type: "repair_order" },   // P1-A — antrean yang sama
  // M30 — kartu "Perlu keputusan" membuka layar keputusan eskalasi (menu terpisahnya dihapus).
  wms_escalation:     { view: "escalations",           nav_id: "wms-operations", focus_type: "wms_task" },
  cycle_count:        { view: "operations",            nav_id: "wms-operations", focus_type: "cycle_count", tab: "cycle" },
  warehouse_transfer: { view: "operations",            nav_id: "wms-operations", focus_type: "warehouse_transfer", tab: "transfer" },
  logistics_delivery: { view: "logistics",             nav_id: "logistics",      focus_type: "logistics_delivery" },
};
export const mdDesk = (params) => axios.get(`${API}/md/desk`, { params }).then((r) => r.data);
export const warehouseAdminDesk = (params) => axios.get(`${API}/warehouse-admin/desk`, { params }).then((r) => r.data);

/** Meja Admin Gudang: PO dibuka langsung di Barang Masuk (tugas penerimaan terpilih), bukan di layar PO. */
const WH_DESK_TARGET = {
  purchase_order: { view: "goods-receipts", nav_id: "wms-operations", focus_type: "purchase_order", tab: "inbound" },
};

/** Tautan untuk ALAMAT DOKUMEN (?doc=NOMOR) — mencakup semua jenis di resolver backend. */
const DOC_TARGET = {
  perjalanan_kirim: { view: "logistics", nav_id: "logistics" },
  biaya_kirim: { view: "logistics", nav_id: "logistics" },
  ar_receipt:  { view: "payment-plans", nav_id: "payment-plans", focus_type: "ar_receipt", tab: "selisih" },
  tax_invoice: { view: "tax-invoices",  nav_id: "tax-hub",       focus_type: "tax_invoice" },
  // Cek UI F-15 — pesanan sample (SOS-) dibuka di Pesanan Sample (daftar Pesanan Penjualan tidak memuat sample)
  sample_order: { view: "sample-orders", nav_id: "sample-orders", focus_type: "sample_order" },
  // Kas & Bank 2 (Tugas 4) — pengajuan kas keluar (notifikasi diajukan/diputus): Transaksi Kas membuka pratinjaunya.
  cash_out_request: { view: "cash-management", nav_id: "cash-bank", focus_type: "cash_out_request" },
  // Kas & Bank 3 (Tugas 4b) — opname kas (notifikasi menunggu/diputus, Jejak): Opname Kas membuka pratinjaunya.
  cash_count: { view: "cash-counts", nav_id: "cash-bank", focus_type: "cash_count" },
};
/** Dokumen di layar Pengiriman → yang dibuka di sana (`openLogistics`). */
const LOGISTICS_FOCUS = { shipment: "search", logistics_delivery: "deliveryId", perjalanan_kirim: "perjalananId", biaya_kirim: "ongkirId" };

export function docLinkTarget(doc) {
  const t = DOC_TARGET[doc?.ref_type] || ROLE_DESK_TARGET[doc?.ref_type] || ROW_TARGET[doc?.ref_type];
  if (!t) return null;   // jenis belum punya layar — pemanggil menampilkan pesan, bukan melompat sembarangan
  const link = { view: t.view, nav_id: t.nav_id, focus_type: t.focus_type || doc.ref_type, focus_id: doc.ref_id, number: doc.number || "", tab: t.tab };
  const fokus = LOGISTICS_FOCUS[doc.ref_type];
  if (fokus) link.logistics = { [fokus]: fokus === "search" ? doc.number : doc.ref_id };
  return link;
}

export function rowLink(row, queueId = "", desk = "sales_admin") {
  // Cek UI UAT v3 (S6) — "Pesanan minta QC — SPK belum dibuat": buka QC & Inspeksi (tempat [Buat SPK Inspeksi]).
  if (row?.inspection_id) return { view: "inspections", nav_id: "quality-hub", focus_type: "inspection", focus_id: row.inspection_id, number: row.inspection_number || "", tab: undefined };   // GQ-1
  if (row?.link_view === "inspections") return { view: "inspections", nav_id: "wms-operations", focus_type: "", focus_id: "", number: "", tab: undefined };
  if (desk === "md" || desk === "warehouse_admin" || desk === "me") {
    // G3-A (M43 a) — antrean kasir di Meja Saya: tujuan sama dengan baris Meja Keuangan (Opname Kas tersaring rekening).
    const q = desk === "me" && ME_QUEUE_TARGET[queueId];
    if (q) {
      return { view: q.view, nav_id: q.nav_id, focus_type: q.focus_type, focus_id: (q.focus_key ? row?.[q.focus_key] : row?.ref_id) || "",
        number: row?.number || "", tab: q.tab };
    }
    if (row?.ref_type === "wms_task" && row?.flow_type === "inbound") {   // LN-102-T02 — tugas terima → Barang Masuk
      const w = WH_DESK_TARGET.purchase_order;
      return { view: w.view, nav_id: w.nav_id, focus_type: row.po_id ? w.focus_type : "wms_task", focus_id: row.po_id || row.ref_id, number: row?.number, tab: w.tab };
    }
    const t = ((desk === "warehouse_admin" || (desk === "me" && queueId === "po_terima")) && WH_DESK_TARGET[row?.ref_type])
      || ROLE_DESK_TARGET[row?.ref_type] || ROW_TARGET[row?.ref_type] || ROW_TARGET.sales_order;
    return { view: t.view, nav_id: t.nav_id, focus_type: t.focus_type, focus_id: row?.ref_id, number: row?.number, tab: t.tab };
  }
  // PP-22 — tagihan yang dipegang kontrabon dibuka di kontrabonnya; biaya masuk di vouchernya.
  if (desk === "finance" && queueId === "hutang_jatuh_tempo" && (row?.contra_bon_id || row?.ref_type === "landed_cost")) {
    return { view: row.contra_bon_id ? "contra-bons" : "landed-cost", nav_id: "accounts-payable", focus_type: row.contra_bon_id ? "contra_bon" : "landed_cost",
      focus_id: row.contra_bon_id || row.ref_id || "", number: row.contra_bon_id ? "" : row.number || "", tab: undefined };
  }
  // G1-A (09-CC-05) — antrean hutang jatuh tempo mencampur PO dan tagihan: baris tagihan membuka Tagihan Pemasok.
  const byQueue = desk === "finance"
    ? ((queueId === "hutang_jatuh_tempo" && row?.ref_type === "vendor_bill" && ROW_TARGET.vendor_bill)
      || FINANCE_QUEUE_TARGET[queueId])
    : null;
  const base = byQueue || ROW_TARGET[row?.ref_type] || ROW_TARGET.sales_order;
  // `number` ikut dikirim supaya layar tujuan bisa MENYARING tabelnya ke baris ini —
  // pengguna tidak perlu mencari lagi setelah melompat dari meja.
  return {
    view: base.view,
    nav_id: base.nav_id,
    focus_type: base.focus_type || row?.ref_type || "",
    focus_id: (base.focus_key ? row?.[base.focus_key] : (row?.order_id || row?.ref_id)) || "",
    number: (base.number_key ? row?.[base.number_key] : row?.number) || "",
    tab: base.tab,
  };
}
