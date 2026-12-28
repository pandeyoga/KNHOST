/**
 * rndMeta (FASE F) — label & warna status R&D di SATU tempat supaya semua layar
 * memakai kosakata yang sama (tidak ada istilah teknis yang bocor ke pengguna).
 */
import { stripInternalCodes } from "../../utils/cleanText";
import apiErrorText from "../../utils/apiError";

/**
 * UAT 24 Okt (audit UI tahap 2) — G5-16: catatan master jenis sample/kebijakan R&D tanpa kode keputusan internal
 * ("(keputusan pemilik, MD-05)", "AS-01", "(keputusan pemilik #5)"). Dipakai tab rincian sample & galeri per jenis
 * (dulu penyaring lokal hanya di galeri).
 */
export const cleanRndNote = (t) => {
  if (!t) return "";
  const s = String(t)
    .replace(/\s*\(\s*keputusan pemilik(?:\s*#?\d+)?(?:\s*[,;][^)]*)?\)/gi, "")
    .replace(/,?\s*\b(?:MD|KLR|LN|PB|AS)-\d{2,3}\b/g, "")
    .replace(/\(\s*\)/g, "");
  return stripInternalCodes(s);
};

/**
 * Pemasok yang namanya disembunyikan dari pembaca ini: server mengirim urutannya saja (`mitra-a`, "Pemasok A"). Urutan itu
 * berlaku di satu sample atau satu warna, jadi tidak dipakai menyaring atau menghitung pemasok lintas baris.
 */
export const pemasokDisamarkan = (id) => /^mitra-/.test(String(id || ""));

export const SPEC_STATUS_META = {
  draft: { label: "Draf", cls: "pill-muted" },
  review: { label: "Menunggu ACC", cls: "pill-warning" },
  approved: { label: "Disetujui", cls: "pill-success" },
  rejected: { label: "Ditolak", cls: "pill-danger" },
};

export const SAMPLE_STATUS_META = {
  draft: { label: "Draf", cls: "pill-muted" },
  sent: { label: "Terkirim ke pemasok", cls: "pill-info" },
  in_progress: { label: "Dikerjakan", cls: "pill-info" },
  assessed: { label: "Ada yang ACC", cls: "pill-success" },
  pending_pic: { label: "Gagal, menunggu PIC", cls: "pill-danger" },
  decided: { label: "Pemenang dipilih", cls: "pill-success" },
  cancelled: { label: "Dibatalkan", cls: "pill-muted" },
};

/** Kelas pil lama → nada lencana baku (`StatusBadge`). "Dibatalkan" bukan bahaya: tidak perlu tindakan. */
const NADA_PIL = { "pill-muted": "neutral", "pill-info": "info", "pill-warning": "warning", "pill-success": "success", "pill-danger": "danger" };
export const nadaPil = (cls) => NADA_PIL[cls] || "neutral";

/** L03 LN-034 — label status sadar uji ulang: hasil teknis bukan "pemenang dipilih". */
export function sampleStatusMeta(s) {
  const r = s?.decision?.result;
  if (s?.status === "decided" && s?.purpose === "revalidation" && r) {
    if (r === "pass") return { label: "Lulus uji ulang", cls: "pill-success" };
    return { label: s.decision?.override ? "Gagal, diluluskan PIC" : "Gagal, diputus PIC", cls: "pill-danger" };
  }
  return SAMPLE_STATUS_META[s?.status] || SAMPLE_STATUS_META.draft;
}

/** Urutan kolom papan Permintaan Sample — cermin alur `draft → sent → in_progress → assessed → decided`. */
export const SAMPLE_BOARD_ORDER = ["draft", "sent", "in_progress", "assessed", "pending_pic", "decided"];
/** Kolom PAPAN (kanban) hanya yang masih berjalan — sample selesai (pemenang dipilih/batal) tidak memenuhi papan; lihat di tab Daftar. */
export const SAMPLE_BOARD_ACTIVE = ["draft", "sent", "in_progress", "assessed", "pending_pic"];

/** Tahapan stepper rincian sample (dibatalkan = cabang keluar). */
export const SAMPLE_STEPS = [
  { key: "draft", label: "Draf" },
  { key: "sent", label: "Terkirim" },
  { key: "in_progress", label: "Dikerjakan" },
  { key: "assessed", label: "Ada ACC" },
  { key: "decided", label: "Pemenang" },
];

/** Warna lencana per JENIS sampling — satu kosakata untuk kartu papan, tab, dan rincian. */
export const SAMPLE_TYPE_TONE = {
  labdip: { bg: "var(--kn-action-soft)", fg: "var(--kn-action)" },
  handfeel: { bg: "var(--kn-success-soft)", fg: "var(--kn-success-text)" },
  proofing: { bg: "var(--kn-special-soft)", fg: "var(--kn-special-text)" },
};
export const typeTone = (code) => SAMPLE_TYPE_TONE[String(code || "").toLowerCase()]
  || { bg: "var(--kn-neutral-soft)", fg: "var(--kn-text-2)" };


export const LIFECYCLE_META = {
  konsep: { label: "Konsep", tone: "var(--kn-text-2)", nada: "neutral", sellable: false },
  labdip: { label: "Labdip", tone: "var(--kn-action)", nada: "info", sellable: false },
  proofing: { label: "Proofing", tone: "var(--kn-special-text)", nada: "special", sellable: false },
  disetujui: { label: "Disetujui (belum rilis)", tone: "var(--kn-warning-text)", nada: "warning", sellable: false },
  produksi: { label: "Produksi (boleh dijual)", tone: "var(--kn-success-text)", nada: "success", sellable: true },
  dihentikan: { label: "Dihentikan", tone: "var(--kn-danger-text)", nada: "danger", sellable: false },
};

export const ROUND_RESULT_META = {
  "": { label: "Menunggu hasil", tone: "var(--kn-text-2)", nada: "neutral" },
  revisi: { label: "Revisi", tone: "var(--kn-warning-text)", nada: "warning" },
  acc: { label: "ACC", tone: "var(--kn-success-text)", nada: "success" },
  tolak: { label: "Ditolak", tone: "var(--kn-danger-text)", nada: "danger" },
};

// FASE S — label CADANGAN saja. Sumber sebenarnya adalah master `sample_types`
// (dibaca lewat `/api/rnd/meta` → `features/rnd/sampleTypeMeta.js`). Peta ini
// dipertahankan supaya layar tetap terbaca sebelum meta termuat dan untuk dokumen
// lama; jenis yang DITAMBAH pemilik tidak perlu \u2014 dan tidak boleh \u2014 ditulis di sini.
export const SAMPLE_TYPE_LABEL = {
  labdip: "Labdip (kain polos)",
  handfeel: "Handfeel (rasa & konstruksi)",
  proofing: "Proofing (sample printing)",
  bulk_sample: "Bulk sample (dinonaktifkan)",
};

export const DESIGN_TYPE_LABEL = {
  motif: "Motif",
  pattern: "Pattern",
  artwork: "Artwork",
};

export const DESIGN_STATUS_META = {
  draft: { label: "Draf", cls: "pill-muted", tone: "var(--kn-text-2)" },
  pending_approval: { label: "Diajukan", cls: "pill-info", tone: "var(--kn-action)" },
  in_review: { label: "Dalam Review", cls: "pill-warning", tone: "var(--kn-warning-text)" },
  revision: { label: "Perlu Revisi", cls: "pill-danger", tone: "var(--kn-danger-text)" },
  approved: { label: "ACC · Berkas Final", cls: "pill-success", tone: "var(--kn-success-text)" },
  final_submitted: { label: "Final Diserahkan", cls: "pill-info", tone: "var(--kn-action)" },
  active: { label: "Aktif / Produksi", cls: "pill-success", tone: "var(--kn-success-text)" },
  archived: { label: "Diarsipkan", cls: "pill-muted", tone: "var(--kn-text-2)" },
  retired: { label: "Diarsipkan", cls: "pill-muted", tone: "var(--kn-text-2)" },
};

/** Urutan tahapan siklus hidup desain untuk stepper (revisi = cabang balik ke desainer). */
export const DESIGN_LIFECYCLE_STEPS = [
  { key: "draft", label: "Draf" },
  { key: "pending_approval", label: "Diajukan" },
  { key: "in_review", label: "Ditinjau" },
  { key: "approved", label: "Disetujui" },
  { key: "final_submitted", label: "Berkas final" },
  { key: "active", label: "Aktif" },
];

/** Label ronde: v1 = pengajuan awal, vN = revisi ke-(N-1). */
export const roundLabel = (version) => (Number(version || 1) <= 1 ? "Pengajuan awal" : `Revisi ${Number(version) - 1}`);

export const DESIGN_EVENT_LABEL = {
  created: "Desain dibuat", submit: "Diajukan untuk ditinjau", start_review: "Mulai ditinjau",
  request_revision: "Diminta revisi", approve: "Disetujui",
  submit_final: "Berkas final diserahkan", return_final: "Berkas final dikembalikan",
  activate: "Diaktifkan untuk produksi",
  archive: "Diarsipkan", reopen: "Dibuka kembali", new_version: "Versi baru",
  scored: "Diberi nilai", feedback: "Pesan", colorway_added: "Alternatif warna ditambah",
  colorway_updated: "Alternatif warna diubah", colorway_deleted: "Alternatif warna dihapus",
  artwork_uploaded: "Berkas desain diunggah", reference_uploaded: "Foto referensi diunggah",
  mockup_uploaded: "Mockup diunggah", colorway_uploaded: "Varian warna final diunggah", source_uploaded: "File desain asli diunggah",
  file_deleted: "Berkas dihapus", updated: "Data desain diubah",
  hold: "Desain ditahan", release_hold: "Penahanan dilepas",
  paper_check: "Tercatat sudah dicetak di kertas", paper_uncheck: "Catatan cetak kertas dibatalkan",
  proofing_requested: "Masuk proofing R&D", proofing_finished: "Proofing selesai (sample jadi)",
  proofing_decided: "Proofing diputus (pemenang dipilih)",
  sample_requested: "Permintaan sample R&D dibuat", sample_finished: "Sample R&D jadi", sample_decided: "Sample R&D diputus",
  spec_linked: "Ditautkan ke spesifikasi", master_product_created: "Menjadi barang",
  master_product_released: "Barangnya boleh dijual",
};

/** Kelompok riwayat untuk penyaring detail: satu kelompok = beberapa jenis peristiwa. */
export const DESIGN_HISTORY_GROUPS = [
  { key: "", label: "Semua" },
  { key: "lifecycle", label: "Status & keputusan", events: ["created", "submit", "start_review", "request_revision", "approve", "submit_final", "return_final", "activate", "archive", "reopen", "new_version", "scored"] },
  { key: "files", label: "Berkas", events: ["artwork_uploaded", "reference_uploaded", "mockup_uploaded", "colorway_uploaded", "source_uploaded", "file_deleted"] },
  { key: "edits", label: "Perubahan data", events: ["updated", "colorway_added", "colorway_updated", "colorway_deleted"] },
  { key: "hold", label: "Ditahan", events: ["hold", "release_hold"] },
  { key: "paper", label: "Cetak kertas", events: ["paper_check", "paper_uncheck"] },
  { key: "rnd", label: "Proofing dan barang", events: ["proofing_requested", "proofing_finished", "proofing_decided", "sample_requested", "sample_finished", "sample_decided", "spec_linked", "master_product_created", "master_product_released"] },
  { key: "feedback", label: "Percakapan", events: ["feedback"] },
];

export const PROOFING_STATE_META = {
  none: { label: "Belum proofing", bg: "var(--kn-neutral-soft)", fg: "var(--kn-text-2)" },
  in_progress: { label: "Proofing berjalan", bg: "var(--kn-special-soft)", fg: "var(--kn-special-text)" },
  finished: { label: "Proofing selesai", bg: "var(--kn-success-soft)", fg: "var(--kn-success-text)" },
  master: { label: "Sudah jadi barang", bg: "var(--kn-action-soft)", fg: "var(--kn-action)" },
};

export const DESIGN_DATE_FIELDS = [
  { value: "approved_at", label: "Tanggal ACC" },
  { value: "updated_at", label: "Update terakhir" },
];

export const SCORE_STEPS = Array.from({ length: 9 }, (_, i) => i * 0.25);
// 23 Okt — jenis kain tampil berlabel (dulu kode mentah "woven").
export const FABRIC_LABEL = { woven: "Woven (tenun)", knit: "Knit (rajut)" };
export const fabricLabel = (v) => FABRIC_LABEL[v] || v || "";
// Atribut varian produk berlabel Indonesia (dulu kunci mentah "color: Natural, grade: A").
const ATTR_LABEL = { color: "Warna", grade: "Grade", lebar: "Lebar", width: "Lebar", gramasi: "Gramasi", motif: "Motif", size: "Ukuran" };
export const variantText = (attrs) => Object.entries(attrs || {}).map(([k, v]) => `${ATTR_LABEL[k] || k}: ${v}`).join(", ");

export const fmtScore = (v) => (v === null || v === undefined || v === "" ? "—"
  : Number(v).toFixed(2).replace(".", ",").replace(/,?0+$/, "").replace(/,$/, "") || "0");

export const lifecycleMeta = (value) =>
  LIFECYCLE_META[(value || "produksi").toLowerCase()] || LIFECYCLE_META.produksi;

/** Ambil pesan galat backend yang sudah ramah pengguna (Bahasa Indonesia). */
// Audit UI tahap 2 (G0-03/P-07) — galat API lewat `apiErrorText`: "Permission ditolak: x.y" jadi kalimat Indonesia,
// detail validasi (array) dirangkai, bukan ditampilkan mentah.
export const errMsg = (e, fallback) => apiErrorText(e, fallback);

/** Kontrak harga pemenang yang belum ada, menurut `contract_state` server (`rnd_sample_service.keadaan_kontrak`). */
export const ketKontrak = (state, dec = {}) => ({ gagal: `gagal dibuat${dec.contract_error ? `: ${dec.contract_error}` : ""}`, bersama_barang: "dibuat bersama barangnya", belum: "belum dibuat" }[state]
  || "dibuat sendiri, kontrak otomatis dimatikan");
