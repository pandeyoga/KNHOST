/** Isi tiap bin: jumlah roll terhadap kapasitas roll; isi ditulis per satuan (tidak dijumlah lintas satuan). */
import { useMemo, useState } from "react";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "../../../hooks/usePagedRows";
import { formatQty } from "../../../utils/formatters";
import { fmtUnits, FUNCTION_LABEL } from "./locUtils";

const KEADAAN = {
  terisi: (b) => (b.roll_count || 0) > 0,
  kosong: (b) => !b.roll_count,
  penuh: (b) => b.utilization != null && b.utilization >= 100,
};
const toneOf = (u) => (u > 100 ? "danger" : u >= 90 ? "warning" : "neutral");

export default function BinOccupancyGrid({ bins = [], loading }) {
  const [cari, setCari] = useState("");
  const [isi, setIsi] = useState("");
  const rows = useMemo(() => {
    const t = cari.trim().toLowerCase();
    return bins.filter((b) => (!isi || KEADAAN[isi](b)) && (!t || `${b.code} ${b.path}`.toLowerCase().includes(t)));
  }, [bins, cari, isi]);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "lp-bin-pager" });
  const jumlah = (k) => bins.filter(KEADAAN[k]).length;
  return (
    <div className="space-y-2">
      <ListToolbar testId="lp-bin-toolbar" count={`${formatQty(rows.length)} bin`}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari kode atau alamat bin" testId="lp-bin-search" />
        <FilterSelect value={isi} onChange={setIsi} ariaLabel="Isi bin" testId="lp-bin-filter" options={[
          { key: "", label: "Semua bin" },
          { key: "terisi", label: "Terisi", count: jumlah("terisi") },
          { key: "kosong", label: "Kosong", count: jumlah("kosong") },
          { key: "penuh", label: "Penuh", count: jumlah("penuh") },
        ]} />
      </ListToolbar>
      <ResponsiveTable testId="lp-bin-grid" rows={pageRows} rowKey="bin_id" rowTestId={(b) => `lp-bin-card-${b.bin_id}`} what="bin"
        loading={loading} filtered={!!(cari || isi)} onReset={() => { setCari(""); setIsi(""); }} empty="Belum ada bin di gudang ini."
        footer={pager} columns={[
          { key: "code", header: "Bin", render: (b) => <b className="font-mono">{b.code || "Tanpa kode"}</b> },
          { key: "path", header: "Alamat", mobile: "subtitle", lebar: 320 },
          { key: "rolls", header: "Isi", align: "right", mobile: "amount", render: (b) => (
            <span data-testid={`lp-bin-card-count-${b.bin_id}`}>
              {formatQty(b.roll_count || 0)}{b.capacity_rolls ? ` dari ${formatQty(b.capacity_rolls)}` : ""} roll
            </span>
          ) },
          { key: "util", header: "Terpakai", align: "right", mobile: "badge", render: (b) => (b.utilization == null
            ? <span className="text-kn-text-2">Belum diatur</span> : <StatusBadge tone={toneOf(b.utilization)}>{`${formatQty(b.utilization)}%`}</StatusBadge>) },
          { key: "qty", header: "Jumlah kain", align: "right", wrap: true, mobileWrap: true, render: (b) => fmtUnits(b.occupied_by_unit) },
          { key: "note", header: "Aturan", wrap: true, mobileWrap: true, render: (b) => [
            b.mixed_units && "satuan campur", b.function && b.function !== "storage" && FUNCTION_LABEL[b.function],
            b.single_lot ? "satu lot" : b.single_sku && "satu barang"].filter(Boolean).join(", ") },
        ]} />
    </div>
  );
}
