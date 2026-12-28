/** PerjalananPanel (G4-A) — daftar perjalanan (satu truk atau satu serahan ekspedisi). Klik baris = rincian dan langkah berikutnya. */
import { useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import DateRangeFilter from "../../../components/DateRangeFilter";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import SaringanPt from "../../../components/SaringanPt";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { usePagedList } from "../../../hooks/usePagedList";
import { tanggal } from "./rencanaApi";
import PerjalananForm from "./PerjalananForm";
import PerjalananRinci from "./PerjalananRinci";

const KOLOM = [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (p) => <b className="text-kn-action">{p.number}</b> },
  { key: "armada", header: "Kendaraan / ekspedisi", mobile: "title" },
  { key: "tanggal", header: "Berangkat", priority: 1, render: (p) => tanggal(p.tanggal) },
  { key: "kota", header: "Tujuan", priority: 2, value: (p) => (p.kota || []).join(", ") },
  { key: "jumlah_kiriman", header: "Kiriman", align: "right", priority: 3, render: (p) => [p.jumlah_kiriman, p.jumlah_jemput ? `${p.jumlah_jemput} jemput` : ""].filter((x) => x !== "").join(" + ") },
  { key: "status", header: "Status", mobile: "badge", render: (p) => <StatusBadge domain="perjalanan" status={p.status} /> },
];
const UNDUH = [{ key: "number", header: "Nomor" }, { key: "tanggal", header: "Tanggal", type: "date" }, { key: "gudang_asal", header: "Gudang asal" }, { key: "armada", header: "Kendaraan / ekspedisi" },
  { header: "Tujuan", get: (p) => (p.kota || []).join(", ") }, { header: "Pesanan", get: (p) => (p.muatan || []).map((m) => m.order_number).join(", ") },
  { key: "jumlah_kiriman", header: "Kiriman", type: "int" }, { key: "status_label", header: "Status" }];
const STATUS = [["", "Semua status"], ["disusun", "Disusun"], ["berangkat", "Berangkat"], ["selesai", "Selesai"], ["batal", "Dibatalkan"]];

export default function PerjalananPanel({ currentUser, canManage = false, canUpdate = false }) {
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [rentang, setRentang] = useState({ start: "", end: "" });
  const [buka, setBuka] = useState(null);
  const [jemput, setJemput] = useState(false);
  const params = useMemo(() => Object.fromEntries(Object.entries({ status, dari: rentang.start, sampai: rentang.end }).filter(([, v]) => v)), [status, rentang]);
  const h = usePagedList("/logistics/perjalanan", { params, search: cari, pageSize: 25 });
  const jumlah = h.raw?.counts || {};
  return (
    <div className="grid gap-3" data-testid="perjalanan">
      <ListToolbar testId="perjalanan-bilah" count={`${h.total} perjalanan`}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor, kendaraan, sopir, resi, atau toko" testId="perjalanan-cari" />
        <SaringanPt />
        <FilterSelect value={status} onChange={(v) => setStatus(v || "")} ariaLabel="Status perjalanan" testId="perjalanan-status"
          options={STATUS.map(([key, label]) => ({ key, label, ...(key ? { count: jumlah[key] || 0 } : {}) }))} />
        <DateRangeFilter start={rentang.start} end={rentang.end} onChange={setRentang} testId="perjalanan-rentang" />
        {canManage && <Button icon={RotateCcw} onClick={() => setJemput(true)} testId="perjalanan-jemput-baru">Jemput retur</Button>}
      </ListToolbar>
      <ResponsiveTable testId="perjalanan-tabel" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="perjalanan"
        filtered={Boolean(cari || status || rentang.start || rentang.end)} onReset={() => { setCari(""); setStatus(""); setRentang({ start: "", end: "" }); }}
        empty="Belum ada perjalanan. Susun dari tab Rencana kirim." onRowClick={(p) => setBuka(p.id)} activeKey={buka}
        footer={<PaginationBar {...propHalaman(h)} label="perjalanan" testId="perjalanan-halaman"
          exportConfig={{ columns: UNDUH, rows: h.items, fetchAll: h.fetchAll, filename: "perjalanan-kirim" }} />} />
      {jemput && <PerjalananForm onClose={() => setJemput(false)} onSaved={(p) => { setJemput(false); h.refresh(); setBuka(p.id); }} />}
      {buka && <PerjalananRinci id={buka} currentUser={currentUser} canManage={canManage} canUpdate={canUpdate} onClose={() => setBuka(null)} onChanged={h.refresh} />}
    </div>
  );
}
