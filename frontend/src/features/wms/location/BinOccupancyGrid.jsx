/** Daftar kotak yang disaring (terisi, kosong, penuh, atau hasil cari kode): isi terhadap batasnya; jumlah kain ditulis per satuan, tidak dijumlah lintas satuan. */
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "../../../hooks/usePagedRows";
import { formatQty } from "../../../utils/formatters";
import { fmtUnits, FUNCTION_LABEL } from "./locUtils";

/** Saringan keadaan kotak → syaratnya. */
export const KEADAAN = {
  terisi: (b) => (b.roll_count || 0) > 0,
  kosong: (b) => !b.roll_count,
  penuh: (b) => b.utilization != null && b.utilization >= 100,
};
const toneOf = (u) => (u > 100 ? "danger" : u >= 90 ? "warning" : "neutral");

export default function BinOccupancyGrid({ bins = [], loading, milikPt, namaPt, onReset }) {
  const { pageRows, pager } = usePagedRows(bins, { pageSize: 25, testId: "lp-bin-pager", label: "kotak" });
  return (
    <ResponsiveTable testId="lp-bin-grid" rows={pageRows} rowKey="bin_id" rowTestId={(b) => `lp-bin-card-${b.bin_id}`} what="kotak"
      loading={loading} filtered onReset={onReset} footer={pager} columns={[
        { key: "code", header: "Kotak", render: (b) => <b className="font-mono">{b.code || "Tanpa kode"}</b> },
        { key: "path", header: "Alamat", mobile: "subtitle", lebar: 320 },
        { key: "rolls", header: "Isi", align: "right", mobile: "amount", render: (b) => (
          <span data-testid={`lp-bin-card-count-${b.bin_id}`}>
            {formatQty(b.roll_count || 0)}{b.capacity_rolls ? ` dari ${formatQty(b.capacity_rolls)}` : ""} roll
          </span>
        ) },
        ...(milikPt ? [{ key: "milik", header: `Milik ${namaPt}`, align: "right", render: (b) => `${formatQty(milikPt[b.bin_id] || 0)} roll` }] : []),
        { key: "util", header: "Terpakai", align: "right", mobile: "badge", render: (b) => (b.utilization == null
          ? <span className="text-kn-text-2">Belum diatur</span> : <StatusBadge tone={toneOf(b.utilization)}>{`${formatQty(b.utilization)}%`}</StatusBadge>) },
        { key: "qty", header: "Jumlah kain", align: "right", wrap: true, mobileWrap: true, render: (b) => fmtUnits(b.occupied_by_unit) },
        { key: "note", header: "Aturan", wrap: true, mobileWrap: true, render: (b) => [
          b.mixed_units && "satuan campur", b.function && b.function !== "storage" && FUNCTION_LABEL[b.function],
          b.single_lot ? "satu lot" : b.single_sku && "satu barang"].filter(Boolean).join(", ") },
      ]} />
  );
}
