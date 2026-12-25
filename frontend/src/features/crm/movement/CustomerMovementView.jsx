import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import DateRangeFilter from "../../../components/DateRangeFilter";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { dataScopeOf } from "../../../config/roles";
import { LABEL_JENIS_PEMEGANG } from "../customerReassign";
import {
  KOLOM_PINDAH, KOLOM_TOKO, LABEL_STATUS_TOKO, OPSI_STATUS, bulanBerjalan, teksGalat, useCustomerMovement,
} from "./useCustomerMovement";

const TAMPILAN = [{ key: "sales", label: "Ringkasan per sales" }, { key: "toko", label: "Daftar toko" }, { key: "pindah", label: "Riwayat pindah toko" }];
const ANGKA_SALES = [["dipegang", "Toko dipegang"], ["belanja_periode", "Belanja di periode"], ["tanpa_belanja", "Tanpa belanja"],
  ["baru", "Baru"], ["pindah_masuk", "Pindah masuk"], ["pindah_keluar", "Pindah keluar"]];
const NADA_TOKO = { baru: "info", aktif: "success", tanpa_belanja: "warning", diam: "danger", lepas: "neutral" };
const ubahan = (dari, ke) => (dari === ke ? ke || "—" : `${dari || "—"} → ${ke || "—"}`);

/** Tab "Pergerakan Pelanggan": satu tabel, jenisnya dipilih di bilah (ringkasan per sales, daftar toko, riwayat pindah). */
export default function CustomerMovementView({ currentUser, selectedEntity }) {
  const [awal, akhir] = bulanBerjalan();
  const [tampilan, setTampilan] = useState("sales");
  const [tanggal, setTanggal] = useState({ start: awal, end: akhir });
  const [salesId, setSalesId] = useState("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [salesUsers, setSalesUsers] = useState([]);
  // Saringan Sales hanya untuk cakupan data "semua"; sales ber-cakupan sendiri dipaksa server ke datanya.
  const bisaPilihSales = dataScopeOf(currentUser?.role) === "semua";

  useEffect(() => {
    if (!bisaPilihSales) return;
    axios.get(`${API}/sales-users`).then((r) => setSalesUsers(r.data || [])).catch(() => {});
  }, [bisaPilihSales]);

  const { summary, summaryError, summaryLoading, reloadSummary, stores, moves } = useCustomerMovement({
    entityId: selectedEntity, dateFrom: tanggal.start, dateTo: tanggal.end, salesId: bisaPilihSales ? salesId : "", status, search,
  });
  const periode = `${tanggal.start || "awal"}_${tanggal.end || "akhir"}`;
  const jumlah = { sales: `${summary.length} sales`, toko: `${stores.total} toko`, pindah: `${moves.total} perpindahan` }[tampilan];

  return (
    <div className="space-y-3" data-testid="movement-view">
      <ListToolbar testId="movement-bilah" count={jumlah}>
        <FilterSelect value={tampilan} onChange={setTampilan} ariaLabel="Yang ditampilkan" testId="movement-tampilan" options={TAMPILAN} />
        {tampilan === "toko" && <SearchInput value={search} onChange={setSearch} placeholder="Cari nama, kode, atau kota" testId="movement-search" />}
        <DateRangeFilter start={tanggal.start} end={tanggal.end} onChange={setTanggal} testId="movement-tanggal" startTestId="movement-date-from" endTestId="movement-date-to" />
        {bisaPilihSales && <FilterSelect value={salesId} onChange={setSalesId} ariaLabel="Sales" testId="movement-filter-sales"
          options={[{ key: "", label: "Semua sales" }, ...salesUsers.map((s) => ({ key: s.id, label: s.name }))]} />}
        {tampilan === "toko" && <FilterSelect value={status} onChange={setStatus} ariaLabel="Status toko" testId="movement-filter-status"
          options={OPSI_STATUS.map((o) => ({ key: o.value, label: o.value ? o.label : "Semua status" }))} />}
      </ListToolbar>

      {tampilan === "sales" && (
        <ResponsiveTable testId="movement-summary" rows={summary} rowKey={(r) => r.sales_id || "lepas"} rowTestId={(r) => `movement-sum-${r.sales_id || "lepas"}`}
          what="ringkasan" loading={summaryLoading} error={summaryError} onRetry={reloadSummary} empty="Belum ada data pada periode ini." cardFields={6}
          columns={[
            { key: "sales_name", header: "Sales", mobile: "title", render: (r) => <b>{r.sales_name || "Lepas"}</b> },
            ...ANGKA_SALES.map(([k, header]) => ({ key: k, header, align: "right", render: (r) => (r.sales_id === "" && k !== "dipegang" ? "—" : Number(r[k] || 0)) })),
          ]} />
      )}

      {tampilan === "toko" && (
        <ResponsiveTable testId="movement-stores" rows={stores.items} rowKey="customer_id" rowTestId={(r) => `movement-store-${r.customer_id}`}
          what="toko" loading={stores.loading} error={teksGalat(stores.error)} onRetry={stores.refresh}
          filtered={Boolean(search || status || salesId)} onReset={() => { setSearch(""); setStatus(""); setSalesId(""); }} empty="Belum ada toko."
          columns={[
            { key: "name", header: "Nama toko", mobile: "title", render: (r) => <b>{r.name}</b> },
            { key: "code", header: "Kode dan kota", mobile: "subtitle", render: (r) => [r.code, r.city].filter(Boolean).join(" · ") },
            { key: "sales_name", header: "Sales", render: (r) => r.sales_name || "—" },
            { key: "entity_name", header: "PT", priority: 2, render: (r) => r.entity_name || "—" },
            { key: "last_order_at", header: "Belanja terakhir", render: (r) => formatDate(r.last_order_at) },
            { key: "hari", header: "Hari tanpa belanja", align: "right", render: (r) => r.hari_tanpa_belanja },
            { key: "nilai", header: "Nilai di periode", align: "right", mobile: "amount", render: (r) => formatCurrency(r.nilai_belanja_periode || 0) },
            { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={NADA_TOKO[r.status] || "neutral"} label={LABEL_STATUS_TOKO[r.status] || r.status} /> },
          ]}
          footer={<PaginationBar {...propHalaman(stores)} testId="movement-stores-pager" label="toko"
            exportConfig={{ columns: KOLOM_TOKO, rows: stores.items, fetchAll: stores.fetchAll, filename: `pergerakan-pelanggan-${periode}` }} />} />
      )}

      {tampilan === "pindah" && (
        <ResponsiveTable testId="movement-moves" rows={moves.items} rowKey={(r) => `${r.customer_id}-${r.tanggal}-${r.ke_sales || ""}-${r.ke_pt || ""}`}
          what="perpindahan" loading={moves.loading} error={teksGalat(moves.error)} onRetry={moves.refresh}
          filtered={Boolean(salesId)} onReset={() => setSalesId("")} empty="Tidak ada pindah toko pada periode ini."
          columns={[
            { key: "tanggal", header: "Tanggal", mobile: "subtitle", render: (r) => formatDate(r.tanggal) },
            { key: "name", header: "Nama toko", mobile: "title", render: (r) => <b>{r.name}</b> },
            { key: "sales", header: "Sales", wrap: true, render: (r) => ubahan(r.dari_sales, r.ke_sales) },
            { key: "pt", header: "PT", wrap: true, render: (r) => ubahan(r.dari_pt, r.ke_pt) },
            { key: "kind", header: "Jenis", mobile: "badge", render: (r) => LABEL_JENIS_PEMEGANG[r.kind] || r.kind },
            { key: "reason", header: "Alasan", wrap: true, render: (r) => r.reason || "—" },
            { key: "by_name", header: "Oleh", priority: 2, render: (r) => r.by_name || "—" },
          ]}
          footer={<PaginationBar {...propHalaman(moves)} testId="movement-moves-pager" label="perpindahan"
            exportConfig={{ columns: KOLOM_PINDAH, rows: moves.items, fetchAll: moves.fetchAll, filename: `riwayat-pindah-toko-${periode}` }} />} />
      )}
    </div>
  );
}
