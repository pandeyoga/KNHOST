/** RollKelompok (GUDANG-1) — roll di balik satu baris Harga Pokok Stok: di gudang mana, sisa berapa, dan dari mana asalnya. */
import { useMemo } from "react";
import DetailPopup from "../../../components/DetailPopup";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatDate, formatQty } from "../../../utils/formatters";
import { uang } from "./kelompok";

export default function RollKelompok({ kelompok, onClose }) {
  const params = useMemo(() => ({ product_ids: (kelompok?.product_ids || []).join(","), satuan: kelompok?.satuan || "", mutu: kelompok?.mutu || "" }), [kelompok]);
  const paged = usePagedList("/finance/harga-pokok/roll", { pageSize: 25, params, enabled: Boolean(kelompok) });
  return (
    <DetailPopup open={Boolean(kelompok)} onClose={onClose} testId="stock-cost-roll" title={kelompok ? [kelompok.nama, kelompok.warna].filter(Boolean).join(" ") : ""}
      subtitle={kelompok ? `${formatQty(kelompok.roll)} roll, sisa ${formatQty(kelompok.panjang)} ${kelompok.satuan}` : ""}>
      <ResponsiveTable testId="stock-cost-roll-table" rows={paged.items} loading={paged.loading && !paged.items.length} error={paged.error}
        onRetry={paged.refresh} what="roll" empty="Tidak ada lagi roll yang belum punya harga pokok."
        columns={[
          { key: "roll_no", header: "Roll", mobile: "title" },
          ...((kelompok?.varian || []).length > 1 ? [{ key: "nama", header: "Barang", mobile: "subtitle", lebar: 220 }] : []),
          { key: "gudang", header: "Gudang", render: (r) => r.gudang || "—" },
          { key: "lot", header: "Lot", priority: 3, render: (r) => r.lot || "—" },
          { key: "sisa", header: "Sisa", align: "right", mobile: "amount", render: (r) => `${formatQty(r.sisa)} ${r.satuan}` },
          { key: "awal", header: "Panjang awal", align: "right", priority: 4, render: (r) => `${formatQty(r.awal)} ${r.satuan}` },
          ...(kelompok?.ongkos > 0 ? [{ key: "ongkos", header: "Ongkos perbaikan", align: "right", priority: 1, render: (r) => (r.ongkos > 0 ? `${uang(r.ongkos)} per ${r.satuan}` : "—") }] : []),
          { key: "asal", header: "Asal", priority: 2 },
          { key: "masuk", header: "Masuk", priority: 5, render: (r) => formatDate(r.masuk) },
        ]}
        footer={<PaginationBar {...propHalaman(paged)} pageSizeOptions={[25, 50, 100]} testId="stock-cost-roll-pager" label="roll"
          exportConfig={{ rows: paged.items, fetchAll: paged.fetchAll, filename: "roll-belum-berharga", columns: [
            { key: "roll_no", header: "Roll" }, { key: "nama", header: "Barang" }, { key: "gudang", header: "Gudang" }, { key: "lot", header: "Lot" },
            { key: "sisa", header: "Sisa", type: "num" }, { key: "awal", header: "Panjang awal", type: "num" }, { key: "satuan", header: "Satuan" },
            { key: "asal", header: "Asal" }, { key: "masuk", header: "Masuk", type: "date" }] }} exportSpec={{ tabel: true }} />} />
    </DetailPopup>
  );
}
