/** LencanaStok — keadaan stok satu barang dari server (`stock_figures.keadaan_stok`), satu kata untuk semua layar stok gudang.
 *  "Habis" hanya bila raknya kosong; barang yang ada tetapi tidak bisa diambil = Tertahan atau Untuk pesanan. "Pilih rollnya" = yang tersisa
 *  mutunya di bawah grade kodenya (PP-17). */
import StatusBadge from "./StatusBadge";

export const KEADAAN_STOK = {
  ada: { label: "Tersedia", tone: "success", icon: "check" },
  rendah: { label: "Stok rendah", tone: "warning", icon: "alert" },
  dipesan: { label: "Untuk pesanan", tone: "info", icon: "dot" },
  tertahan: { label: "Tertahan", tone: "warning", icon: "pause" },
  pilih_roll: { label: "Pilih rollnya", tone: "warning", icon: "dot" },
  habis: { label: "Habis", tone: "danger", icon: "x" },
};

export default function LencanaStok({ keadaan, testId = "stock-status" }) {
  const k = KEADAAN_STOK[keadaan];
  return k ? <StatusBadge status={keadaan} tone={k.tone} icon={k.icon} label={k.label} testId={`${testId}-${keadaan}`} /> : null;
}
