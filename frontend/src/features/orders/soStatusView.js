/**
 * UAT 24 Okt (audit UI tahap 2) — bantu tampilan status SO untuk layar Penjualan (desktop & HP).
 *  - visibleSubs : sub-status yang labelnya sama dengan tahap tidak diulang ("Dibatalkan · Dibatalkan").
 *  - isClosedSo  : SO batal/kedaluwarsa — alokasi, status bayar & progres tidak relevan lagi.
 *  - lotModeLabel / lotSelectionLabel : kode kebijakan lot ("prefer_single", "fefo") → kata Indonesia.
 *  - allocationExplain : penjelasan alokasi dari server diawali qty bertitik ("1.09 dari Lot …") → "1,09 meter dari Lot …".
 */
import { getStage, getSubStatus, stageMeta, subStatusLabel, tanpaBarang } from "../../utils/soStatus";
import { formatQty } from "../../utils/formatters";
import { kalimatBatasMutu } from "../../utils/batasMutu";

export function visibleSubs(order) {
  const stage = String(stageMeta(getStage(order)).label || "").toLowerCase();
  return (getSubStatus(order) || []).filter((k) => String(subStatusLabel(k)).toLowerCase() !== stage);
}

export const isClosedSo = (order) => ["cancelled", "expired"].includes(order?.status);

/**
 * Fase 4 · R5 (keputusan pemilik #2, 26 Okt) — "Backorder" di layar Pesanan = SO berstatus Menunggu stok SAJA (tab,
 * kartu, `backorder_count` server). `has_backorder` tetap penanda BARIS pendingan untuk pemenuhan; pada SO hidup di
 * tahap lain ia disebut "sebagian menunggu stok" (bukan Backorder). SO tutup — batal/kedaluwarsa/selesai/terkirim —
 * mengabaikan penanda basi itu (sama dengan `alert_ops_service.SO_CLOSED_STATUSES`).
 */
const SO_STOCK_CLOSED = ["cancelled", "expired", "rejected", "void", "done", "delivered", "completed", "closed", "shipped", "dispatched"];
export const isBackorderSo = (order) => order?.status === "waiting_stock";
export const hasPartialBackorder = (order) => Boolean(order?.has_backorder) && !isBackorderSo(order)
  && !SO_STOCK_CLOSED.includes(order?.status);

/** Nama kekurangannya: "Sebagian Pending", atau Pending bila tidak ada satu roll pun yang ditahan (disetujui lalu rollnya dilepas semua, PP-28). */
export const namaKekurangan = (order) => subStatusLabel(isBackorderSo(order) || tanpaBarang(order) ? "menunggu_stok" : "sebagian_menunggu_stok");

const satuanBaris = (order, pid) => { const i = (order?.items || []).find((x) => x.product_id === pid) || {}; return i.base_unit || i.unit || ""; };

/** G1-D — kekurangan yang barangnya sudah ditahan (lot lain) menunggu persetujuan toko, bukan menunggu barang masuk. */
export function kalimatKekurangan(order) {
  const kurang = (order?.backorders || []).filter((b) => Number(b.backorder_qty) > 0);
  const ditahan = kurang.filter((b) => b.lot_hold).length;
  if (ditahan && ditahan === kurang.length) return "Sisanya ada di lot lain, menunggu persetujuan toko.";
  const mutu = kurang.filter((b) => b.mutu_tahan);   // LN-012 — kainnya ada, mutunya di bawah batas toko
  if (mutu.length) {
    const sebut = mutu.map((b) => `${b.product_name}: ${kalimatBatasMutu(b.mutu_tahan.qty, satuanBaris(order, b.product_id), b.mutu_tahan.belum_diisi)}`).join(" ");
    return `${sebut} Sisanya menunggu barang yang memenuhi.`;
  }
  if (kurang.length && kurang.every((b) => b.stok_sejak)) return "Barangnya dilepas. Tidak ditahan lagi sebelum dipesan ulang atau ada kedatangan baru.";
  const masuk = "Sebagian item menunggu barang masuk, dan dicadangkan otomatis saat barangnya diterima.";
  return ditahan ? `${masuk} Sebagian lagi ada di lot lain, menunggu persetujuan toko.` : masuk;
}

const LOT_MODE = { single: "Satu lot", mixed: "Campur lot", prefer_single: "Utamakan satu lot", strict_single: "Wajib satu lot", any: "Bebas" };
const LOT_SELECTION = { fifo: "FIFO (masuk pertama)", fefo: "FEFO (kedaluwarsa pertama)", lifo: "LIFO", manual: "Manual" };
export const lotModeLabel = (v) => LOT_MODE[String(v || "").toLowerCase()] || String(v || "").replaceAll("_", " ");
export const lotSelectionLabel = (v) => LOT_SELECTION[String(v || "").toLowerCase()] || String(v || "").toUpperCase();

export function allocationExplain(text, unit = "") {
  if (!text) return text;
  return String(text).replace(/^(\d+(?:\.\d+)?)(?=\s+dari\s)/, (m) => `${formatQty(Number(m))}${unit ? ` ${unit}` : ""}`);
}

/** Barang pesanan ini sudah ada yang dikirim → boleh diajukan retur (G6-C; satu aturan untuk jendela pesanan & kartu HP). */
const SUDAH_DIKIRIM = ["shipped", "partially_shipped", "dispatched", "delivered", "done"];
export const bisaDiretur = (o) => SUDAH_DIKIRIM.includes(o?.status);
