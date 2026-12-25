/**
 * inventoryConstants — shared formatters, movement-type tones, and stock-status
 * helpers used across the Inventory (WMS Stock tab) sub-components.
 * Label jenis mutasi: `useMovementTypes()` (katalog server), bukan di berkas ini.
 */
import { ArrowDownLeft, ArrowUpRight } from "lucide-react";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateTime } from "../../../utils/formatters";
import { DOMAIN_LABELS, statusLabel } from "../../../utils/statusVocab";

export const formatQty = (v) => {
  if (v === undefined || v === null) return "0";
  return Number(v).toLocaleString("id-ID", { maximumFractionDigits: 2 });
};

// FIX-8 (B3b INP-15 · G-OUT-01) — tanggal+jam mutasi lewat formatter tunggal WIB (dulu zona perangkat, tanpa "WIB").
export const formatDate = (iso) => formatDateTime(iso);

// ADAPTASI P0 — LABEL jenis mutasi tidak lagi ditulis di sini: katalog server lewat `useMovementTypes()`
// (`backend/services/movement_catalog.py`). Di sini hanya WARNA menurut arah katalog (masuk/keluar/pindah/non_fisik).
const MOV_ARAH_TONE = {
  masuk:     { color: "text-kn-success-text", dot: "bg-kn-success-solid" },
  keluar:    { color: "text-kn-danger-text",   dot: "bg-kn-danger" },
  pindah:    { color: "text-kn-neutral",  dot: "bg-kn-text-2" },
  non_fisik: { color: "text-kn-warning-text", dot: "bg-kn-warning-text" },
};
/** Warna titik & teks jenis mutasi menurut `arah` katalog; arah kosong (koreksi ±, jenis lama) → netral. */
export const movTone = (arah) => MOV_ARAH_TONE[arah] || { color: "text-kn-neutral", dot: "bg-kn-text-2" };
/** Uji pakai T1 — lot yang dikenal staf dulu (label/Excel, `lot_label` dari master lot server), kode lot ERP di
 *  belakangnya: "LOT 9 (KANDA/LOT-2612-0005)". Tanpa teks label → kode ERP saja. Laporan Mutasi & Kartu Stok. */
export const teksLot = (lot, label) => (label && lot && label !== lot ? `${label} (${lot})` : label || lot || "");

/**
 * FASE E-5 · E5.3 — **lencana badan usaha lawan** pada mutasi pindah-kepemilikan.
 *
 * Kenapa ada: mutasi antar badan usaha wajib tetap terlihat (jejak), tetapi dulu
 * layar hanya menulis "Alih Kepemilikan Masuk" tanpa menyebut asalnya — petugas
 * tidak bisa menindaknya, sedangkan responsnya justru membawa id teknis
 * `ent_kanda` yang tak berarti bagi manusia. Sekarang server mengirim
 * `counterparty_entity_name` berisi **nama singkat saja** ("Kanda"); rincian
 * stok/gudang badan usaha lawan memang tidak boleh bocor (Keputusan #1 pemilik).
 */
export const CounterpartyBadge = ({ movement, className = "" }) => {
  const name = movement?.counterparty_entity_name;
  if (!name) return null;
  const isIn = movement.counterparty_direction === "in";
  const Icon = isIn ? ArrowDownLeft : ArrowUpRight;
  return (
    <span
      data-testid={`movement-counterparty-${movement.id}`}
      data-counterparty={name}
      data-counterparty-direction={movement.counterparty_direction}
      title={isIn
        ? `Kepemilikan berpindah dari ${name} ke badan usaha Anda — rincian stok ${name} tidak ditampilkan`
        : `Kepemilikan berpindah dari badan usaha Anda ke ${name}`}
      className={`inline-flex items-center gap-0.5 rounded px-1.5 py-[1px] text-fs-12 font-semibold whitespace-nowrap border ${
        isIn
          ? "bg-kn-action-soft text-kn-action border-kn-divider"
          : "bg-kn-warning-soft text-kn-warning-text border-kn-divider"
      } ${className}`}
    >
      <Icon size={9} />
      {movement.counterparty_label || (isIn ? `dari ${name}` : `ke ${name}`)}
    </span>
  );
};

// Stock status berdasarkan available_qty
export const stockStatus = (b) => {
  if (b.available_qty <= 0) return "empty";
  if (b.available_qty < 100) return "low";
  return "ok";
};

export const ROW_CLASSES = {
  ok:    "hover:bg-kn-neutral-soft",
  low:   "bg-kn-warning-soft hover:bg-kn-warning-soft",
  empty: "bg-kn-danger-soft hover:bg-kn-danger-soft",
};

// FIX-8 — lencana stok per baris saldo = StatusBadge baku (ikon + teks; label lama "OK/Rendah/Habis" dipertahankan).
export const STATUS_BADGE = {
  ok:    <StatusBadge status="ok" tone="success" testId="stock-status-ok">OK</StatusBadge>,
  low:   <StatusBadge status="low" tone="warning" testId="stock-status-low">Rendah</StatusBadge>,
  empty: <StatusBadge status="empty" tone="danger" testId="stock-status-empty">Habis</StatusBadge>,
};

// ── Roll-as-SSOT (Fase 0.5) ────────────────────────────────────────────────
// FIX-8 — label status roll dipindah ke kosakata tunggal `utils/statusVocab.js` (ranah "roll", istilah sama persis).
// `ROLL_STATUS_META` tetap diekspor ({label}) untuk pemakai lama.
export const ROLL_STATUS_META = Object.fromEntries(
  Object.entries(DOMAIN_LABELS.roll).map(([k, label]) => [k, { label }]));

/** Label status roll (Indonesia); kode tak dikenal dirapikan lewat docStatusLabel, bukan tampil mentah. */
export const rollStatusLabel = (status) => statusLabel(status, "roll");

export const RollStatusBadge = ({ status, ...lain }) => (
  <StatusBadge status={status} domain="roll" testId={`roll-status-${status}`} {...lain} />
);

// FIX-9 (B3a SSOT-4) — lencana "Dicadangkan makloon · MKO-…" (satu komponen bersama, dipakai juga pemilih roll).
export { makloonLockOf, MakloonLockBadge } from "../../../components/MakloonLockBadge";
