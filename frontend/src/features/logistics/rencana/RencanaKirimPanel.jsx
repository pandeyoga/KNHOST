/**
 * RencanaKirimPanel (G4-A) — papan logistik: semua kiriman yang belum sampai, terlihat sebelum barangnya diambil gudang.
 * Klik baris = menetapkan alamat, tanggal, dan kurir final. Pilih beberapa baris = daftar ambil gabungan untuk gudang, atau
 * menyusun satu perjalanan. Yang diambil sendiri diserahkan dari sini juga.
 */
import { useMemo, useState } from "react";
import { ListChecks, Truck } from "lucide-react";
import Button from "../../../components/Button";
import DateRangeFilter from "../../../components/DateRangeFilter";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import SaringanPt from "../../../components/SaringanPt";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { usePagedList } from "../../../hooks/usePagedList";
import { barangKiriman, barisBarang, tanggal } from "./rencanaApi";
import DaftarAmbil from "./DaftarAmbil";
import PerjalananForm from "./PerjalananForm";
import SerahAmbil from "./SerahAmbil";
import TetapkanKiriman from "./TetapkanKiriman";

// G4-B — lebar kolom dijaga supaya tabelnya muat di 1366 px: kolom Barang tidak tertutup tombol di ujung kanan.
const KOLOM = [
  { key: "order_number", header: "Pesanan", mobile: "subtitle", render: (r) => <span><b className="text-kn-action">{r.order_number}</b>
    {r.dari > 1 && <span className="block text-fs-12 text-kn-text-2">kiriman {r.ke}/{r.dari}</span>}
    {r.sample && <StatusBadge tone="special" label="Sample" className="ml-1.5" />}{r.sisa && !r.gagal && <span className="block text-fs-12 text-kn-warning-text">Sisa yang belum berangkat</span>}</span> },
  { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 140 },
  { key: "tanggal", header: "Tanggal", priority: 1, render: (r) => <span className={r.terlambat ? "text-kn-warning-text" : ""}>{tanggal(r.tanggal)}{r.terlambat ? ", terlambat" : ""}</span> },
  { key: "kota", header: "Tujuan", priority: 2, lebar: 130, render: (r) => (r.cara === "ambil" ? "Ambil sendiri" : r.kota || "Alamat belum diisi") },
  { key: "keadaan", header: "Keadaan", mobile: "badge", render: (r) => <StatusBadge domain="kiriman" status={r.keadaan} /> },
  { key: "kurir_label", header: "Kurir", priority: 3, lebar: 140, render: (r) => (r.cara === "ambil" ? "" : (r.perjalanan || []).map((p) => p.vehicle_plate || p.courier_name || p.number).join(", ") || r.kurir_label) },
  { key: "barang", header: "Barang", priority: 4, mobileWrap: true, lebar: 110,
    render: (r) => (r.gagal ? barisBarang(r).map((x) => <span key={x} className="block whitespace-normal">{x}</span>) : barangKiriman(r)) },
];
const UNDUH = [{ key: "order_number", header: "Pesanan" }, { key: "ke", header: "Kiriman ke", type: "int" }, { key: "customer_name", header: "Pelanggan" },
  { key: "tanggal", header: "Tanggal kirim", type: "date" }, { key: "cara_label", header: "Cara" }, { key: "alamat_ringkas", header: "Alamat" },
  { key: "kota", header: "Kota" }, { key: "kurir_label", header: "Kurir" }, { header: "Barang", get: barangKiriman },
  { key: "keadaan_label", header: "Keadaan" }, { key: "sales_name", header: "Sales" }];
const opsi = (semua, rows) => [{ key: "", label: semua }, ...(rows || []).map((x) => ({ key: x.value, label: x.label, count: x.jumlah }))];
export const bisaDimuat = (r) => Boolean(r.bisa_dimuat) && !r.menunggu_setuju;
/** Barangnya masih di gudang: ikut daftar ambil, termasuk yang diambil sendiri. */
export const bisaDipilih = (r) => bisaDimuat(r) || (!r.menunggu_setuju && ["rencana", "final", "disiapkan", "siap"].includes(r.keadaan));
export const bisaDiserahkan = (r) => r.cara === "ambil" && !r.menunggu_setuju && ["siap", "sj"].includes(r.keadaan);

export default function RencanaKirimPanel({ params = {}, canManage = false, canUpdate = false }) {
  const [cari, setCari] = useState("");
  const [s, setS] = useState({ kapan: "", kota: "", kurir: "", kelompok: "" });
  const [rentang, setRentang] = useState({ start: "", end: "" });
  const [pilih, setPilih] = useState({});           // {id baris: baris} — bertahan saat pindah halaman
  const [buka, setBuka] = useState(null);
  const [susun, setSusun] = useState(null);
  const [ambil, setAmbil] = useState(null);
  const [serah, setSerah] = useState(null);
  const p = useMemo(() => Object.fromEntries(Object.entries({ ...params, ...s, dari: rentang.start, sampai: rentang.end }).filter(([, v]) => v)), [params, s, rentang]);
  const h = usePagedList("/logistics/rencana", { params: p, search: cari, pageSize: 25 });
  const isi = h.raw?.pilihan || {};
  const terpilih = Object.values(pilih);
  const dimuat = terpilih.filter(bisaDimuat);
  const ubah = (k) => (v) => setS((x) => ({ ...x, [k]: v || "" }));
  const selesai = () => { setPilih({}); setSusun(null); setBuka(null); h.refresh(); };
  return (
    <div className="grid gap-3" data-testid="rencana-kirim">
      <ListToolbar testId="rencana-kirim-bilah" count={`${h.total} kiriman${h.raw?.terlambat ? `, ${h.raw.terlambat} terlambat` : ""}`}
        actions={canManage ? (<>
          <Button icon={ListChecks} disabled={!terpilih.length} testId="rencana-daftar-ambil" onClick={() => setAmbil(terpilih)}>Daftar ambil{terpilih.length ? ` (${terpilih.length})` : ""}</Button>
          <Button jenis="utama" icon={Truck} disabled={!dimuat.length} testId="rencana-susun" onClick={() => setSusun(dimuat)}>Susun perjalanan{dimuat.length ? ` (${dimuat.length})` : ""}</Button></>) : null}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari pesanan, toko, kota, atau barang" testId="rencana-cari" />
        <SaringanPt />
        <FilterSelect value={s.kelompok} onChange={ubah("kelompok")} ariaLabel="Keadaan" options={opsi("Semua keadaan", isi.kelompok)} testId="rencana-keadaan" />
        <FilterSelect value={s.kapan} onChange={ubah("kapan")} ariaLabel="Tanggal" options={opsi("Semua tanggal", isi.kapan)} testId="rencana-kapan" />
        <FilterSelect value={s.kota} onChange={ubah("kota")} ariaLabel="Kota tujuan" options={opsi("Semua kota", isi.kota)} testId="rencana-kota" />
        <FilterSelect value={s.kurir} onChange={ubah("kurir")} ariaLabel="Kurir" options={opsi("Semua kurir", isi.kurir)} testId="rencana-kurir" />
        <DateRangeFilter start={rentang.start} end={rentang.end} onChange={setRentang} testId="rencana-tanggal" />
      </ListToolbar>
      <ResponsiveTable testId="rencana-tabel" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="kiriman"
        filtered={Boolean(cari || Object.keys(p).length)} onReset={() => { setCari(""); setS({ kapan: "", kota: "", kurir: "", kelompok: "" }); setRentang({ start: "", end: "" }); }}
        empty="Tidak ada kiriman yang menunggu." onRowClick={setBuka} activeKey={buka?.id} actionsHeader="Perjalanan" stickyActions
        actions={canManage || canUpdate ? (r) => (bisaDiserahkan(r) ? (
          <Button kecil testId={`rencana-serah-${r.id}`} onClick={() => setSerah(r)}>Serahkan</Button>) : canManage && bisaDipilih(r) ? (
          <Button kecil aria-pressed={Boolean(pilih[r.id])} jenis={pilih[r.id] ? "utama" : "biasa"} testId={`rencana-pilih-${r.id}`}
            onClick={() => setPilih((x) => { const n = { ...x }; if (n[r.id]) delete n[r.id]; else n[r.id] = r; return n; })}>{pilih[r.id] ? "Dipilih" : "Pilih"}</Button>) : null) : null}
        footer={<PaginationBar {...propHalaman(h)} label="kiriman" testId="rencana-halaman"
          exportConfig={{ columns: UNDUH, rows: h.items, fetchAll: h.fetchAll, filename: "rencana-kirim" }} />} />
      {buka && <TetapkanKiriman baris={buka} canManage={canManage} onClose={() => setBuka(null)} onSaved={selesai} />}
      {ambil && <DaftarAmbil kiriman={ambil} onClose={() => setAmbil(null)} />}
      {serah && <SerahAmbil baris={serah} canManage={canManage} canUpdate={canUpdate} onClose={() => setSerah(null)} onChanged={h.refresh} />}
      {susun && <PerjalananForm kiriman={susun} onClose={() => setSusun(null)} onSaved={selesai} />}
    </div>
  );
}
