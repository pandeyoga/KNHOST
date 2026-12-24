/** Riwayat kunjungan: rentang tanggal, sales, hasil, cari, halaman, dan unduh. Klik baris = rincian. */
import { useMemo, useState } from "react";
import FilterSelect from "../../components/FilterSelect";
import KNDatePicker from "../../components/KNDatePicker";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useDomainEnums from "../../hooks/useDomainEnums";
import { usePagedList } from "../../hooks/usePagedList";
import { formatDate, formatPct } from "../../utils/formatters";
import { VisitOutcomePill } from "../hr/VisitResultFields";
import { geserHari, hariIni, jam, lama, teksJarak } from "./kunjunganApi";

const jamKunjungan = (v) => [jam(v.check_in?.ts), jam(v.check_out?.ts)].filter(Boolean).join("–");

export default function RiwayatKunjungan({ sumber = "/sales-visits", salesId, pilihSales, tampilSales, entityId, awalan, onBuka }) {
  const [dari, setDari] = useState(geserHari(hariIni(), -29));
  const [sampai, setSampai] = useState(hariIni());
  const [hasil, setHasil] = useState("");
  const [cari, setCari] = useState("");
  const { items, labelOf } = useDomainEnums();
  const params = useMemo(() => ({ ...(dari ? { date_from: dari } : {}), ...(sampai ? { date_to: sampai } : {}), ...(hasil ? { outcome: hasil } : {}),
    ...(salesId ? { sales_id: salesId } : {}), ...(entityId ? { entity_id: entityId } : {}) }), [dari, sampai, hasil, salesId, entityId]);
  const h = usePagedList(sumber, { params, search: cari, pageSize: 20 });
  const s = h.raw?.summary;
  const lengkap = sumber === "/sales-visits";      // daftar izin SDM hanya punya saringan tanggal
  const unduhan = { label: "kunjungan sales", entityId, dateRange: { field: "date", from: dari, to: sampai }, sort: [{ key: "date", dir: "desc" }] };
  const kolom = [
    { key: "date", header: "Tanggal", render: (v) => formatDate(v.date), mobile: "subtitle" },
    ...(tampilSales ? [{ key: "employee_name", header: "Sales", priority: 0 }] : []),
    { key: "customer_name", header: "Toko", mobile: "title", wrap: true },
    { key: "jam", header: "Jam", render: jamKunjungan, priority: 1 },
    { key: "duration_min", header: "Lama", align: "right", render: (v) => (v.status === "done" ? lama(v.duration_min) : "—"), priority: 2 },
    { key: "jarak", header: "Jarak", render: (v) => (v.check_in?.far ? <StatusBadge tone="warning" label={teksJarak(v.check_in)} /> : teksJarak(v.check_in) || "—"), priority: 3 },
    { key: "outcome", header: "Hasil", render: (v) => (v.status === "done" ? <VisitOutcomePill visit={v} /> : <StatusBadge tone="info" label="Sedang berjalan" />), mobile: "badge" },
    { key: "follow_up_date", header: "Tindak lanjut", render: (v) => (v.follow_up_date ? formatDate(v.follow_up_date) : "—"), priority: 4 },
  ];
  const csv = [
    { key: "date", header: "Tanggal", type: "date" }, { key: "employee_name", header: "Sales" }, { key: "customer_name", header: "Toko" },
    { key: "masuk", header: "Masuk", get: (v) => jam(v.check_in?.ts) }, { key: "keluar", header: "Keluar", get: (v) => jam(v.check_out?.ts) },
    { key: "duration_min", header: "Lama (menit)", type: "int" }, { key: "jarak", header: "Jarak ke toko (m)", type: "int", get: (v) => v.check_in?.distance_m },
    { key: "purpose", header: "Tujuan", get: (v) => (v.purpose ? labelOf("visit_purpose", v.purpose) : "") },
    { key: "outcome", header: "Hasil", get: (v) => (v.outcome ? labelOf("visit_outcome", v.outcome) : "") },
    { key: "links", header: "Dokumen", get: (v) => (v.links || []).map((d) => d.number).join(", ") || v.linked_so_number || "" },
    { key: "notes", header: "Catatan" }, { key: "follow_up_date", header: "Tindak lanjut", type: "date" }, { key: "follow_up_note", header: "Isi tindak lanjut" },
  ];
  return (
    <div className="space-y-3">
      <ListToolbar testId={`${awalan}-riwayat-bilah`} count={`${h.total} kunjungan`}>
        {lengkap && <SearchInput value={cari} onChange={setCari} placeholder="Cari toko atau catatan" testId={`${awalan}-riwayat-cari`} />}
        {pilihSales}
        {lengkap && <FilterSelect value={hasil} onChange={setHasil} ariaLabel="Hasil kunjungan" testId={`${awalan}-riwayat-hasil`}
          options={[{ key: "", label: "Semua hasil" }, ...items("visit_outcome").map((o) => ({ key: o.value, label: o.label }))]} />}
        <KNDatePicker value={dari} max={sampai || undefined} onChange={setDari} placeholder="Dari tanggal" className="min-w-[170px]" data-testid={`${awalan}-riwayat-dari`} />
        <KNDatePicker value={sampai} min={dari || undefined} onChange={setSampai} placeholder="Sampai tanggal" className="min-w-[170px]" data-testid={`${awalan}-riwayat-sampai`} />
      </ListToolbar>
      {s && (
        <MetricRow testId={`${awalan}-riwayat-angka`} items={[
          { label: "Kunjungan selesai", value: s.done, hint: s.done ? `Rata-rata ${lama(s.minutes / s.done)}` : "" },
          { label: "Berbuah pesanan", value: s.with_order, hint: s.done ? `${formatPct((100 * s.with_order) / s.done, 0)} dari yang selesai` : "" },
          { label: "Jauh dari toko", value: s.far },
        ]} />
      )}
      <ResponsiveTable testId={`${awalan}-riwayat`} columns={kolom} rows={h.items} rowKey="id" what="kunjungan" loading={h.loading} error={h.error} onRetry={h.refresh}
        filtered={Boolean(cari || hasil)} onReset={() => { setCari(""); setHasil(""); }} onRowClick={lengkap ? (v) => onBuka(v.id) : undefined}
        empty="Belum ada kunjungan pada rentang tanggal ini."
        footer={<PaginationBar {...propHalaman(h)} label="kunjungan" testId={`${awalan}-riwayat-halaman`}
          exportConfig={{ columns: csv, rows: h.items, fetchAll: h.fetchAll, filename: "kunjungan-sales" }}
          exportSpec={lengkap
            ? { dataset: "sales_visits", search: cari, filters: [["outcome", "eq", hasil]], screenFilter: salesId ? `kunjungan_sales:${salesId}` : "", ...unduhan }
            : { dataset: "hr_visits", ...unduhan }} />} />
    </div>
  );
}
