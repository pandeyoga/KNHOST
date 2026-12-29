/** OngkirPanel (G4-A) — ongkir nyata per perjalanan per PT: yang belum dibayarkan ke pengangkut dan yang belum ditagihkan ke pelanggan. */
import { useEffect, useMemo, useState } from "react";
import DateRangeFilter from "../../../components/DateRangeFilter";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import SaringanPt from "../../../components/SaringanPt";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { usePagedList } from "../../../hooks/usePagedList";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { formatCurrency } from "../../../utils/formatters";
import OngkirRinci from "./OngkirRinci";
import { tanggal } from "./rencanaApi";

const NAMA = { tagihan: "Tagihan", kas: "Kas kecil" };
const bayar = (d) => (d.dokumen_aktif ? `${NAMA[d.dokumen_aktif.jenis]} ${d.dokumen_aktif.number}` : d.status === "batal" ? "Dibatalkan" : "Belum dicatat");
const pesanan = (d) => (d.rincian || []).map((r) => r.order_number).join(", ");
const KOLOM = [
  { key: "sumber", header: "Perjalanan", mobile: "subtitle", render: (d) => <b className="text-kn-action">{d.sumber.number}</b> },
  { key: "pengangkut", header: "Kendaraan / ekspedisi", mobile: "title" },
  { key: "tanggal", header: "Tanggal", priority: 1, render: (d) => tanggal(d.tanggal) },
  { key: "pesanan", header: "Pesanan", priority: 2, mobileWrap: true, value: pesanan },
  { key: "entity_name", header: "PT", priority: 3 },
  { key: "amount", header: "Ongkir", align: "right", priority: 1, render: (d) => formatCurrency(d.amount) },
  { key: "ditanggung_pelanggan", header: "Ditanggung pelanggan", align: "right", priority: 3, render: (d) => (d.ditanggung_pelanggan ? formatCurrency(d.ditanggung_pelanggan) : "") },
  { key: "bayar", header: "Pembayaran", priority: 2, value: bayar },
];
const UNDUH = [{ header: "Perjalanan", get: (d) => d.sumber.number }, { key: "tanggal", header: "Tanggal", type: "date" }, { key: "pengangkut", header: "Kendaraan / ekspedisi" }, { key: "entity_name", header: "PT" },
  { header: "Pesanan", get: pesanan }, { key: "nomor_tagihan", header: "Nomor tagihan" }, { key: "amount", header: "Ongkir", type: "money" }, { key: "ditanggung_kn", header: "Ditanggung perusahaan", type: "money" },
  { key: "ditanggung_pelanggan", header: "Ditanggung pelanggan", type: "money" }, { header: "Pembayaran", get: bayar }];
const KELOMPOK = [["", "Semua ongkir", "semua"], ["dokumen", "Pembayaran belum dicatat", "dokumen"], ["tagih", "Belum ditagih ke pelanggan", "tagih"], ["batal", "Dibatalkan", "batal"]];

export default function OngkirPanel({ currentUser, params: luar = {} }) {
  const [cari, setCari] = useState("");
  const [kelompok, setKelompok] = useState("");
  const [rentang, setRentang] = useState({ start: "", end: "" });
  const [buka, setBuka] = useState(null);
  const params = useMemo(() => Object.fromEntries(Object.entries({ ...luar, kelompok, dari: rentang.start, sampai: rentang.end }).filter(([, v]) => v)), [luar, kelompok, rentang]);
  const h = usePagedList("/logistics/ongkir", { params, search: cari, pageSize: 25 });
  useEffect(() => { rememberDocEntities(h.items); }, [h.items]);
  const jumlah = h.raw?.counts || {};
  return (
    <div className="grid gap-3" data-testid="ongkir">
      <ListToolbar testId="ongkir-bilah" count={`${h.total} catatan · ${formatCurrency(h.raw?.total_amount || 0)}`}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari perjalanan, ekspedisi, toko, atau nomor tagihan" testId="ongkir-cari" />
        <SaringanPt />
        <FilterSelect value={kelompok} onChange={(v) => setKelompok(v || "")} ariaLabel="Kelompok ongkir" testId="ongkir-kelompok" options={KELOMPOK.map(([key, label, n]) => ({ key, label, count: jumlah[n] || 0 }))} />
        <DateRangeFilter start={rentang.start} end={rentang.end} onChange={setRentang} testId="ongkir-rentang" />
      </ListToolbar>
      <ResponsiveTable testId="ongkir-tabel" columns={KOLOM} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="ongkir"
        filtered={Boolean(cari || kelompok || rentang.start || rentang.end)} onReset={() => { setCari(""); setKelompok(""); setRentang({ start: "", end: "" }); }}
        empty="Belum ada ongkir. Catat dari rincian perjalanan." onRowClick={(d) => setBuka(d.id)} activeKey={buka}
        footer={<PaginationBar {...propHalaman(h)} label="ongkir" testId="ongkir-halaman" exportConfig={{ columns: UNDUH, rows: h.items, fetchAll: h.fetchAll, filename: "ongkir" }} />} />
      {buka && <OngkirRinci id={buka} currentUser={currentUser} onClose={() => setBuka(null)} onChanged={h.refresh} />}
    </div>
  );
}
