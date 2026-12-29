/**
 * RollsTable — daftar roll fisik (Roll-as-SSOT, Fase 0.5) + patokan (Sub-fase 1.7), di atas `ResponsiveTable` baku:
 * satu baris teks per roll, angka rata kanan, klik baris = Jejak Barang roll itu (dulu tombol "Jejak" di tiap baris).
 */
import { useState } from "react";
import { formatQty, RollStatusBadge, rollStatusLabel, MakloonLockBadge } from "./inventoryConstants";
import RollJourneyPopup from "../RollJourneyPopup";
import RollHoldControl from "./RollHoldControl";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RollCheckChips from "../../../components/RollCheckChips";
import LencanaKeadaan from "../../stok/LencanaKeadaan";
import { freshClass } from "../../../hooks/useLiveList";   // DS-T9 — sorot roll baru

/** Tersembunyi di tampilan standar supaya tabel muat satu layar; dinyalakan lewat "Tampilan", dan ada di Jejak Barang. */
export const ROLL_KOLOM_TERSEMBUNYI = ["dye_lot", "weight", "owner"];

/** Kolom yang boleh disembunyikan lewat "Tampilan" (FIX-8, K-B4-12) — kunci = `saved_view_service.LISTS`. */
export const ROLL_OPTIONAL_COLUMNS = [
  { key: "owner", label: "Pemilik" }, { key: "warehouse", label: "Gudang" }, { key: "rak", label: "Rak" }, { key: "lot", label: "Lot" },
  { key: "dye_lot", label: "Dye lot" }, { key: "grade", label: "Grade" }, { key: "weight", label: "Berat" }, { key: "untuk", label: "Untuk" },
];

const Abu = ({ children, ...sisa }) => <span className="ml-1.5 text-kn-text-2" {...sisa}>{children}</span>;

/** FASE U — ukuran KEDUA roll: `secondary_measures` (satuan → nilai), kg cadangan dari `weight_kg`; satuan lain ikut tampil. */
function beratRoll(r) {
  const sec = r.secondary_measures && typeof r.secondary_measures === "object" ? r.secondary_measures : {};
  const kg = Number(sec.kg ?? r.weight_kg) || 0;
  return [kg > 0 && `${formatQty(kg)} kg`, ...Object.entries(sec).filter(([u, v]) => u !== "kg" && Number(v) > 0).map(([u, v]) => `${formatQty(v)} ${u}`)]
    .filter(Boolean).join(" + ");
}

// Kolom Status sempit: sebutan lengkapnya di keterangan kursor.
const STATUS_PENDEK = { in_transit_transfer: "Dalam perjalanan", in_transit_intercompany: "Jalan antar-PT" };

const KOLOM = [
  { key: "roll_no", header: "Nomor roll", mobile: "title", lebar: 130, render: (r) => {
    // FASE SL — alias pemasok (telusur balik komplain warna → dye lot pabrik)
    const alias = [r.supplier_roll_no, r.supplier_sku].filter(Boolean).join(" · ");
    return <span title={alias ? `Kode pemasok: ${alias}` : undefined}><b className="text-kn-action">{r.roll_no}</b>
      {alias && <Abu data-testid={`roll-supplier-alias-${r.id}`}>{r.supplier_roll_no ? `sup: ${alias}` : alias}</Abu>}</span>;
  } },
  { key: "product", header: "Produk", mobile: "subtitle", wrap: true, lebar: 150, render: (r) => (
    <span title={[r.product_name, r.sku].filter(Boolean).join(" · ")}>{r.product_name}{r.sku && <span className="lg:hidden"><Abu>{r.sku}</Abu></span>}</span>) },
  { key: "length", header: "Panjang", align: "right", mobile: "amount", render: (r) => <span title={r.sebagian || undefined}><b>{formatQty(r.length_remaining)} {r.unit}</b>{r.sebagian && <Abu data-testid={`roll-sebagian-${r.id}`}>sebagian dipesan</Abu>}</span> },
  { key: "weight", header: "Berat", align: "right", priority: 4, render: (r) => <span data-testid={`roll-weight-${r.id}`}>{beratRoll(r) || "—"}</span> },
  // STOK-1 — keadaannya sama dengan kartu di layar Stok; roll yang sudah keluar tidak punya kartu, jadi statusnya yang ditulis.
  { key: "status", header: "Keadaan", mobile: "badge", render: (r) => (
    <span className="inline-flex items-center gap-1.5">
      {r.keadaan ? <LencanaKeadaan roll={r} testId={`roll-keadaan-${r.id}`} />
        : <RollStatusBadge status={r.status} label={STATUS_PENDEK[r.status]} title={STATUS_PENDEK[r.status] && rollStatusLabel(r.status)} />}
      <MakloonLockBadge roll={r} />{/* FIX-9 — panjang dikunci cadangan makloon (MKO/PR pemiliknya) */}
    </span>) },
  { key: "untuk", header: "Untuk", priority: 1, wrap: true, lebar: 190, render: (r) => <span title={r.earmarked_for?.note ? `Catatan: ${r.earmarked_for.note}` : undefined} data-testid={`roll-untuk-${r.id}`}>{r.untuk || ""}</span> },
  { key: "check", header: "Pemeriksaan", mobileLabel: "Pemeriksaan", priority: 3, wrap: true, lebar: 100, render: (r) => <RollCheckChips roll={r} testId={`roll-check-${r.id}`} /> },
  { key: "warehouse", header: "Gudang", priority: 1, lebar: 115, render: (r) => <span title={r.warehouse_name}>{r.warehouse_name || "—"}</span> },
  { key: "rak", header: "Rak", priority: 2, render: (r) => r.bin_code || "" },
  { key: "lot", header: "Lot", priority: 2, lebar: 130, render: (r) => (
    <span data-testid={`roll-lot-${r.id}`}>{r.lot}
      {/* Fase C — roll belum bertaut lot kelas satu (mode peringatan) */}
      {!r.lot_id && <span className="ml-1.5 text-kn-warning-text" title="Roll belum bertaut lot. Buka Lot & Asal Barang untuk menautkannya.">tanpa lot</span>}
    </span>) },
  { key: "dye_lot", header: "Dye lot", priority: 5, render: (r) => (
    <span data-testid={`roll-dyelot-${r.id}`}>{r.dye_lot || "—"}{r.supplier_lot && r.supplier_lot !== r.dye_lot && <Abu>sup {r.supplier_lot}</Abu>}</span>) },
  { key: "grade", header: "Grade", priority: 6, render: (r) => (
    <span>{r.grade || "—"}
      {Array.isArray(r.defects) && r.defects.length > 0 && (
        <span className="ml-1.5 text-kn-danger-text" title={r.defects.join(", ")} data-testid={`roll-defects-${r.id}`}>{r.defects.length} cacat</span>
      )}
    </span>) },
  { key: "owner", header: "Pemilik", priority: 7, render: (r) => r.owner_entity_name },
];

export default function RollsTable({
  loading, rolls = [], canPeg = false, onPeg, onUnpeg, busyRollId = null, onChanged,
  hidden = [], error = null, onRetry, filtered = false, onReset, freshIds = null,   // DS-T9 — roll baru → kn-live-fresh
  footer = null,
}) {
  const [jejak, setJejak] = useState(null);
  return (
    <>
      <ResponsiveTable testId="rolls-table" rows={rolls} loading={loading} error={error} onRetry={onRetry} filtered={filtered} onReset={onReset}
        what="roll" empty="Tidak ada roll." columns={KOLOM.filter((c) => !hidden.includes(c.key))}
        rowTestId={(r) => `roll-row-${r.id}`} rowClassName={(r) => freshClass(freshIds, r.id)} onRowClick={(r) => setJejak(r.id)} activeKey={jejak}
        stickyActions footer={footer}
        actions={(r) => {
          const sibuk = busyRollId === r.id;
          return (
            <span className="inline-flex items-center gap-1.5">
              <RollHoldControl roll={r} onChanged={onChanged} />
              {canPeg && r.earmarked_for && <Button kecil sibuk={sibuk} onClick={() => onUnpeg?.(r)} testId={`roll-unpeg-btn-${r.id}`}>Lepas patokan</Button>}
              {canPeg && !r.earmarked_for && r.status === "available" && (
                <Button kecil disabled={sibuk} onClick={() => onPeg?.(r)} testId={`roll-peg-btn-${r.id}`}>Patok</Button>
              )}
            </span>
          );
        }} />
      {jejak && <RollJourneyPopup rollId={jejak} onClose={() => setJejak(null)} />}
    </>
  );
}
