/**
 * PerjalananPanel — pengiriman yang disusun dan yang sedang di jalan: satu baris = satu truk atau satu serahan ekspedisi. Klik baris = surat jalan
 * yang dibawa dan langkah berikutnya. Pengiriman baru dibuat di Siap dimuat; di sini hanya truk yang khusus menjemput barang retur.
 */
import { useEffect, useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import DateRangeFilter from "../../../components/DateRangeFilter";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import SaringanPt from "../../../components/SaringanPt";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { useLive } from "../../../hooks/useLiveList";
import { usePagedList } from "../../../hooks/usePagedList";
import { TOPIK_JALAN } from "../../wms/alur/alurKirim";
import { suratDaftar, tanggal } from "./rencanaApi";
import PerjalananForm from "./PerjalananForm";

const KOLOM = [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (p) => <b className="text-kn-action">{p.number}</b> },
  { key: "armada", header: "Kendaraan atau ekspedisi", mobile: "title", render: (p) => p.armada || p.mode_label },
  { key: "gudang_asal", header: "Dimuat di", priority: 4, lebar: 140 },
  { key: "tanggal", header: "Berangkat", priority: 1, render: (p) => tanggal(p.tanggal) },
  { key: "kota", header: "Tujuan", priority: 2, value: (p) => (p.kota || []).join(", ") },
  { key: "jumlah_kiriman", header: "Surat jalan", align: "right", priority: 3, render: (p) => { const { baru, ulang } = suratDaftar(p); return [baru || (ulang ? "" : 0), ulang ? `${ulang} kirim ulang` : "", p.jumlah_jemput ? `${p.jumlah_jemput} jemput` : ""].filter((x) => x !== "").join(" + "); } },
  { key: "jumlah_roll", header: "Roll", align: "right", mobile: "amount", render: (p) => (p.jumlah_roll ? `${p.jumlah_roll} roll${suratDaftar(p).ulang ? " baru" : ""}` : null) },
  { key: "status", header: "Keadaan", mobile: "badge", render: (p) => (p.terhenti ? <StatusBadge tone="warning" icon="alert" label="Belum selesai diproses" /> : <StatusBadge domain="perjalanan" status={p.status} label={p.status_label} />) },
];
const UNDUH = [{ key: "number", header: "Nomor" }, { key: "tanggal", header: "Tanggal", type: "date" }, { key: "gudang_asal", header: "Gudang asal" }, { key: "armada", header: "Kendaraan / ekspedisi" },
  { header: "Tujuan", get: (p) => (p.kota || []).join(", ") }, { header: "Pesanan", get: (p) => (p.muatan || []).map((m) => m.order_number).join(", ") },
  { header: "Surat jalan", type: "int", get: (p) => { const { baru, ulang } = suratDaftar(p); return baru + ulang; } }, { key: "status_label", header: "Status" }];
const BERJALAN = "disusun,berangkat";
const STATUS = [["", "Yang berjalan"], ["disusun", "Belum berangkat"], ["berangkat", "Di jalan"], ["selesai", "Selesai"], ["batal", "Dibatalkan"]];

export default function PerjalananPanel({ cari, onCari, canManage = false, onBuka, segarKunci = 0, onJumlah }) {
  const [status, setStatus] = useState("");
  const [rentang, setRentang] = useState({ start: "", end: "" });
  const [jemput, setJemput] = useState(false);
  const params = useMemo(() => Object.fromEntries(Object.entries({ status: status || BERJALAN, dari: rentang.start, sampai: rentang.end }).filter(([, v]) => v)), [status, rentang]);
  const h = usePagedList("/logistics/perjalanan", { params, search: cari, pageSize: 25 });
  const c = h.raw?.counts || {};
  const jumlah = (k) => (k ? c[k] || 0 : (c.disusun || 0) + (c.berangkat || 0));
  useLive(TOPIK_JALAN, () => h.refresh(), { anyEntity: true });
  useEffect(() => { if (segarKunci) h.refresh(); }, [segarKunci]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (h.raw && !cari && !rentang.start && !rentang.end) onJumlah?.(jumlah("")); }, [h.raw]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="grid gap-3" data-testid="perjalanan">
      <ListToolbar testId="perjalanan-bilah" count={`${h.total} pengiriman`} actions={canManage ? <Button icon={RotateCcw} onClick={() => setJemput(true)} testId="perjalanan-jemput-baru">Jemput retur</Button> : null}>
        <SearchInput value={cari} onChange={onCari} placeholder="Cari nomor, kendaraan, sopir, resi, pesanan, atau toko" testId="perjalanan-cari" />
        <SaringanPt />
        <FilterSelect value={status} onChange={(v) => setStatus(v || "")} ariaLabel="Keadaan pengiriman" testId="perjalanan-status" options={STATUS.map(([key, label]) => ({ key, label, count: jumlah(key) }))} />
        <DateRangeFilter start={rentang.start} end={rentang.end} onChange={setRentang} testId="perjalanan-rentang" />
      </ListToolbar>
      <ResponsiveTable testId="perjalanan-tabel" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="pengiriman"
        filtered={Boolean(cari || status || rentang.start || rentang.end)} onReset={() => { onCari(""); setStatus(""); setRentang({ start: "", end: "" }); }}
        empty="Tidak ada pengiriman yang berjalan. Buat dari tab Siap dimuat." onRowClick={(p) => onBuka(p.id)}
        footer={<PaginationBar {...propHalaman(h)} label="pengiriman" testId="perjalanan-halaman" exportConfig={{ columns: UNDUH, rows: h.items, fetchAll: h.fetchAll, filename: "pengiriman" }} />} />
      {jemput && <PerjalananForm onClose={() => setJemput(false)} onSaved={(p) => { setJemput(false); h.refresh(); onBuka(p.id); }} />}
    </div>
  );
}
