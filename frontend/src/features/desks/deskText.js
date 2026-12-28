/**
 * deskText — teks baris antrean Meja Peran (RoleDesk) tanpa kode mentah.
 *
 * Fase 4 · R6 (sisa audit UI tahap 2, G5-10): notifikasi giliran LAMA di "Giliran saya" masih berteks
 * "tahap: cancelled"; baris antrean lain menulis kode apa adanya di subjudul ("waiting_approval · Budi",
 * "outbound · 12 yard", "motif") dan nomor jatuh ke id teknis ("wms_bef96c0e9725") bila dokumennya tak bernomor.
 * Notifikasi baru sudah berlabel dari server; data lama & subjudul dirapikan di sini (satu tempat, teruji).
 */
import { docStatusLabel, hasDocStatusLabel } from "../../utils/docStatus";
import { formatDate } from "../../utils/formatters";

export const FLOW_LABEL = { inbound: "Terima barang", outbound: "Kirim barang", sample_cut: "Potong sample" };
// Sama dengan `DSR_TARGET_LABEL` (features/design/designRequestsApi.js) — jenis target permintaan desain.
const TARGET_LABEL = { motif: "Motif", pattern: "Pattern / Pola", artwork: "Artwork Printing" };
const CODE = /^[a-z][a-z_]*$/;
const TECH_ID = /^[a-z][a-z0-9]*_[0-9a-f]{6,}$/;

/** "tahap: refund_settled" → "tahap: selesai · refund" (huruf kecil, sama dengan pola lama RoleDesk). */
export const humanizeStage = (text) => (typeof text !== "string" ? text
  : text.replace(/\b(tahap|status):\s*([a-z][a-z_]+)/g, (m, k, code) => `${k}: ${docStatusLabel(code).toLowerCase()}`));

/** Satu potongan subjudul yang berupa kode mentah → label; potongan lain apa adanya. */
const segLabel = (seg) => {
  if (!CODE.test(seg)) return seg;
  if (FLOW_LABEL[seg]) return FLOW_LABEL[seg];
  if (TARGET_LABEL[seg]) return TARGET_LABEL[seg];
  return hasDocStatusLabel(seg) ? docStatusLabel(seg) : seg;
};

/** Subjudul antrean: "waiting_approval · Budi" → "Menunggu persetujuan · Budi". */
export const humanizeSubtitle = (text) => (typeof text !== "string" || !text ? text
  : humanizeStage(text).split(" · ").map((s) => segLabel(s.trim())).join(" · "));

/** Nomor baris yang jatuh ke id teknis → nomor turunan tugas gudang (GRN-/PICK-, sama dengan dokumen cetak) atau "". */
export const deskNumber = (row) => {
  const n = String(row?.number || "");
  if (!TECH_ID.test(n)) return n;
  if (row?.ref_type === "wms_task") return `${row.flow_type === "inbound" ? "GRN" : "PICK"}-${n.slice(-6).toUpperCase()}`;
  return "";
};

/** "Giliran Anda — Setujui pesanan: SO-1" → kerja "Setujui pesanan"; kosong bila judulnya bukan kalimat giliran. */
const kerjaGiliran = (title) => /^Giliran Anda\s*[—–-]\s*([^:]+?)\s*(?::.*)?$/.exec(title || "")?.[1] || "";
/** "Jakarta · Gudang Sukacita → Rancamalang · Gudang Woven" → "Gudang Sukacita → Gudang Woven" (muat sebaris; utuhnya di rincian). */
const ruteGudang = (title) => {
  const sisi = String(title || "").split(" → ");
  if (sisi.length !== 2) return title;
  const pendek = sisi.map((x) => x.split(" · ").pop());
  return pendek[0] === pendek[1] ? title : pendek.join(" → ");
};

/** Satu baris: nomor, judul, keterangan, dan nama tombol yang terbaca tanpa membuka dokumennya. */
function rapikanBaris(r, queueId) {
  const title = humanizeStage(r.title);
  const subtitle = humanizeSubtitle(r.subtitle);
  const base = { ...r, number: deskNumber(r), title, subtitle, _raw: r };
  if (queueId === "giliran_saya") {
    const kerja = kerjaGiliran(title);
    if (!kerja) return base;
    // Judul = pihaknya, tombol = pekerjaannya; keterangan (nilai, tahap) tetap utuh di jendela rincian.
    const pihak = String(subtitle || "").split(" · ")[0];
    const adaPihak = pihak && !/^(tahap|status):/.test(pihak);
    return { ...base, title: adaPihak ? pihak : kerja, _kerja: kerja, _judulUtuh: adaPihak ? `${pihak} · ${kerja}` : kerja,
      action: !r.action || r.action === "Buka" ? kerja : r.action };
  }
  if (r.ref_type === "warehouse_transfer") return { ...base, title: ruteGudang(title), _judulUtuh: title };
  return base;
}

/** Rapikan seluruh baris antrean (judul, subjudul, nomor). Baris asli tetap di `_raw` — aksi (buka dokumen,
 *  saring layar tujuan) memakai nomor/id apa adanya dari server, bukan teks tampilan. */
export const humanizeQueueRows = (queues = []) => queues.map((q) => ({
  ...q, rows: (q.rows || []).map((r) => rapikanBaris(r, q.id)),
}));

/** Tanggal "2026-12-19" di dalam kalimat dari server ditulis "19 Des 2026". */
export const tanggalBiasa = (t) => (typeof t === "string" ? t.replace(/\b\d{4}-\d{2}-\d{2}\b(?!T)/g, (d) => formatDate(d)) : t);
