/**
 * PelangganBerharga — isi awal layar Harga per Pelanggan (T-17): pelanggan yang sudah punya harga sendiri di PT ini, berapa barangnya, yang
 * masih menunggu persetujuan, dan kapan terakhir berubah. Menekan barisnya membuka harganya (`onPilih(baris)`). `onLain` = mencari pelanggan yang
 * belum punya harga sendiri.
 */
import { useState } from "react";
import { UserSearch } from "lucide-react";
import Button from "../../../components/Button";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatDate } from "../../../utils/formatters";

const UNDUH = [
  { key: "name", header: "Pelanggan" }, { key: "code", header: "Kode" }, { key: "city", header: "Kota" }, { key: "berlaku", header: "Harga pelanggan", type: "int" },
  { key: "khusus", header: "Harga khusus", type: "int" }, { key: "menunggu", header: "Menunggu persetujuan", type: "int" }, { key: "terjadwal", header: "Terjadwal", type: "int" },
  { key: "terakhir", header: "Terakhir berubah", type: "date" },
];
const jumlah = (n) => (n ? `${n} barang` : <span className="text-kn-text-2">—</span>);

/** Kartu HP: satu angka yang berisi, bukan tiga tanda strip. */
const ringkas = (r) => (r.berlaku ? `${r.berlaku} barang` : r.khusus ? `${r.khusus} harga khusus` : r.terjadwal ? `${r.terjadwal} terjadwal` : "");

export default function PelangganBerharga({ entityId, onPilih, onLain, bolehAtur = false }) {
  const [cari, setCari] = useState("");
  const daftar = usePagedList("/customer-prices/pelanggan", { pageSize: 25, search: cari, params: { entity_id: entityId } });
  return (
    <div data-testid="cpl-pelanggan">
      <ListToolbar testId="cpl-bilah" count={daftar.loading && !daftar.items.length ? "" : `${daftar.total} pelanggan`} actions={<Button icon={UserSearch} testId="cpl-pilih-lain" onClick={onLain}>{bolehAtur ? "Atur harga pelanggan lain" : "Lihat harga pelanggan lain"}</Button>}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari pelanggan atau kota" testId="cpl-pelanggan-cari" />
      </ListToolbar>
      <ResponsiveTable testId="cpl-pelanggan-tabel" what="pelanggan" rows={daftar.items} rowKey="customer_id" rowTestId={(r) => `cpl-pelanggan-${r.customer_id}`}
        loading={daftar.loading} error={daftar.error} onRetry={daftar.refresh} filtered={Boolean(cari)} onReset={() => setCari("")} aksiKosong={false}
        empty={{ title: "Belum ada pelanggan yang punya harga sendiri di PT ini.", text: "Semua pelanggan memakai harga PT atau harga umum. Tekan tombol di kanan atas untuk memilih pelanggannya." }}
        onRowClick={onPilih}
        columns={[
          { key: "name", header: "Pelanggan", mobile: "title", render: (r) => r.name || "Pelanggan tanpa nama" },
          { key: "city", header: "Kota", mobile: "subtitle", priority: 2, render: (r) => r.city || "—" },
          { key: "berlaku", header: "Harga pelanggan", align: "right", mobile: "amount", render: (r) => <><span className="max-sm:hidden">{jumlah(r.berlaku)}</span><span className="sm:hidden">{ringkas(r)}</span></> },
          { key: "khusus", header: "Harga khusus", align: "right", priority: 1, mobile: "hidden", render: (r) => jumlah(r.khusus) },
          { key: "menunggu", header: "Menunggu persetujuan", align: "right", priority: 1, mobile: "badge",
            render: (r) => (r.menunggu ? <span className="font-semibold text-kn-warning-text max-sm:text-fs-14">{r.menunggu} <span className="sm:hidden">menunggu persetujuan</span><span className="max-sm:hidden">barang</span></span> : <span className="max-sm:hidden">{jumlah(0)}</span>) },
          { key: "terakhir", header: "Terakhir berubah", priority: 3, mobile: "hidden", render: (r) => (r.terakhir ? formatDate(r.terakhir) : "—") },
        ]}
        footer={daftar.total > 0 && <PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="pelanggan" testId="cpl-pelanggan-pager"
          exportSpec={{ tabel: true }} exportConfig={{ columns: UNDUH, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "pelanggan-berharga" }} />} />
    </div>
  );
}
