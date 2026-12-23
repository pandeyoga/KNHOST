import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import ErrorNotice from "../../../components/ErrorNotice";
import PaginationBar from "../../../components/PaginationBar";
import { formatCurrency } from "../../../utils/formatters";
import { dataScopeOf } from "../../../config/roles";
import { LABEL_JENIS_PEMEGANG } from "../customerReassign";
import {
  KOLOM_PINDAH, KOLOM_TOKO, LABEL_STATUS_TOKO, OPSI_STATUS, bulanBerjalan, teksGalat, useCustomerMovement,
} from "./useCustomerMovement";

const KOLOM_RINGKASAN = [["Sales", null], ["Toko dipegang", "dipegang"], ["Belanja di periode", "belanja_periode"],
  ["Tanpa belanja", "tanpa_belanja"], ["Baru", "baru"], ["Pindah masuk", "pindah_masuk"], ["Pindah keluar", "pindah_keluar"]];
const tgl = (s) => (s ? String(s).slice(0, 10) : "—");

/** Tab "Pergerakan Pelanggan" (hub CRM): ringkasan per sales, daftar toko, riwayat pindah — semua bisa diunduh CSV. */
export default function CustomerMovementView({ currentUser, selectedEntity }) {
  const [awal, akhir] = bulanBerjalan();
  const [dateFrom, setDateFrom] = useState(awal);
  const [dateTo, setDateTo] = useState(akhir);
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

  const { summary, summaryError, summaryLoading, stores, moves } = useCustomerMovement({
    entityId: selectedEntity, dateFrom, dateTo, salesId: bisaPilihSales ? salesId : "", status, search,
  });
  const periode = `${dateFrom || "awal"}_${dateTo || "akhir"}`;
  const salesOptions = [{ value: "", label: "Semua Sales" }, ...salesUsers.map((s) => ({ value: s.id, label: s.name }))];

  return (
    <div className="space-y-4" data-testid="movement-view">
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-[11px] text-[#6B6B73]">Dari
          <input type="date" className="field block" data-testid="movement-date-from" value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)} /></label>
        <label className="text-[11px] text-[#6B6B73]">Sampai
          <input type="date" className="field block" data-testid="movement-date-to" value={dateTo}
            onChange={(e) => setDateTo(e.target.value)} /></label>
        {bisaPilihSales && (
          <KNSelect value={salesId} onValueChange={setSalesId} className="field w-[170px]"
            data-testid="movement-filter-sales" placeholder="Sales" options={salesOptions} />
        )}
        <KNSelect value={status} onValueChange={setStatus} className="field w-[160px]"
          data-testid="movement-filter-status" placeholder="Status" options={OPSI_STATUS} />
      </div>

      <ErrorNotice message={summaryError} testId="movement-summary-error" />
      <div className="section-card">
        <div className="section-head"><h2>Ringkasan per sales</h2></div>
        <div className="section-body overflow-x-auto">
          <table className="w-full text-[12px]" data-testid="movement-summary">
            <thead><tr className="text-left text-[10.5px] uppercase text-[#6B6B73]">
              {KOLOM_RINGKASAN.map(([h]) => <th key={h} className="py-1.5 pr-3 font-bold">{h}</th>)}
            </tr></thead>
            <tbody>
              {summaryLoading && summary.length === 0 && <tr><td colSpan={7} className="py-4 text-center">Memuat...</td></tr>}
              {!summaryLoading && summary.length === 0 && (
                <tr><td colSpan={7} className="py-4 text-center text-[#6B6B73]">Belum ada data pada periode ini.</td></tr>)}
              {summary.map((r) => (
                <tr key={r.sales_id || "lepas"} className="border-t border-[#EFF0F2]" data-testid={`movement-sum-${r.sales_id || "lepas"}`}>
                  <td className="py-1.5 pr-3 font-semibold">{r.sales_name || "Lepas"}</td>
                  {KOLOM_RINGKASAN.slice(1).map(([h, k]) => (
                    <td key={h} className="py-1.5 pr-3 tabular-nums">{r.sales_id === "" && k !== "dipegang" ? "—" : Number(r[k] || 0)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section-card">
        <div className="section-head"><h2>Daftar toko</h2></div>
        <div className="section-body">
          <input className="field mb-2 max-w-xs" data-testid="movement-search" value={search} placeholder="Cari nama / kode / kota..."
            onChange={(e) => setSearch(e.target.value)} />
          <ErrorNotice message={teksGalat(stores.error)} testId="movement-stores-error" />
          <div className="overflow-x-auto">
            <table className="w-full text-[12px] min-w-[720px]" data-testid="movement-stores">
              <thead><tr className="text-left text-[10.5px] uppercase text-[#6B6B73]">
                {["Nama toko / brand", "Sales", "PT", "Belanja terakhir", "Hari", "Nilai periode", "Status"].map((h) => (
                  <th key={h} className="py-1.5 pr-3 font-bold">{h}</th>))}
              </tr></thead>
              <tbody>
                {stores.items.map((r) => (
                  <tr key={r.customer_id} className="border-t border-[#EFF0F2]" data-testid={`movement-store-${r.customer_id}`}>
                    <td className="py-1.5 pr-3"><span className="font-semibold">{r.name}</span>
                      <span className="block text-[11px] text-[#6B6B73]">{r.code} · {r.city}</span></td>
                    <td className="pr-3">{r.sales_name || "—"}</td>
                    <td className="pr-3">{r.entity_name || "—"}</td>
                    <td className="pr-3">{tgl(r.last_order_at)}</td>
                    <td className="pr-3 tabular-nums">{r.hari_tanpa_belanja}</td>
                    <td className="pr-3 tabular-nums">{formatCurrency(r.nilai_belanja_periode || 0)}</td>
                    <td className="pr-3">{LABEL_STATUS_TOKO[r.status] || r.status}</td>
                  </tr>
                ))}
                {!stores.loading && stores.items.length === 0 && (
                  <tr><td colSpan={7} className="py-4 text-center text-[#6B6B73]">Tidak ada toko sesuai saringan.</td></tr>)}
              </tbody>
            </table>
          </div>
          <div className="mt-2">
            <PaginationBar testId="movement-stores-pager" label="toko" page={stores.page} pageSize={stores.pageSize}
              total={stores.total} hasMore={stores.hasMore} loading={stores.loading} onPrev={stores.prev}
              onNext={stores.next} onPageSize={stores.setPageSize}
              exportConfig={{ columns: KOLOM_TOKO, rows: stores.items, fetchAll: stores.fetchAll,
                filename: `pergerakan-pelanggan-${periode}` }} />
          </div>
        </div>
      </div>

      <div className="section-card">
        <div className="section-head"><h2>Riwayat pindah toko</h2></div>
        <div className="section-body">
          <ErrorNotice message={teksGalat(moves.error)} testId="movement-moves-error" />
          <div className="overflow-x-auto">
            <table className="w-full text-[12px] min-w-[720px]" data-testid="movement-moves">
              <thead><tr className="text-left text-[10.5px] uppercase text-[#6B6B73]">
                {["Tanggal", "Nama toko / brand", "Dari → Ke sales", "Dari → Ke PT", "Jenis", "Alasan", "Oleh"].map((h) => (
                  <th key={h} className="py-1.5 pr-3 font-bold">{h}</th>))}
              </tr></thead>
              <tbody>
                {moves.items.map((r, i) => (
                  <tr key={`${r.customer_id}-${r.tanggal}-${i}`} className="border-t border-[#EFF0F2]">
                    <td className="py-1.5 pr-3">{tgl(r.tanggal)}</td>
                    <td className="pr-3 font-semibold">{r.name}</td>
                    <td className="pr-3">{r.dari_sales || "—"} → {r.ke_sales || "—"}</td>
                    <td className="pr-3">{r.dari_pt || "—"} → {r.ke_pt || "—"}</td>
                    <td className="pr-3">{LABEL_JENIS_PEMEGANG[r.kind] || r.kind}</td>
                    <td className="pr-3">{r.reason}</td>
                    <td className="pr-3">{r.by_name}</td>
                  </tr>
                ))}
                {!moves.loading && moves.items.length === 0 && (
                  <tr><td colSpan={7} className="py-4 text-center text-[#6B6B73]">Tidak ada pindah toko pada periode ini.</td></tr>)}
              </tbody>
            </table>
          </div>
          <div className="mt-2">
            <PaginationBar testId="movement-moves-pager" label="perpindahan" page={moves.page} pageSize={moves.pageSize}
              total={moves.total} hasMore={moves.hasMore} loading={moves.loading} onPrev={moves.prev}
              onNext={moves.next} onPageSize={moves.setPageSize}
              exportConfig={{ columns: KOLOM_PINDAH, rows: moves.items, fetchAll: moves.fetchAll,
                filename: `riwayat-pindah-toko-${periode}` }} />
          </div>
        </div>
      </div>
    </div>
  );
}
