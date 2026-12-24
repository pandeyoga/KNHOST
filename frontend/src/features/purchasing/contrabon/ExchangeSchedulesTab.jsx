/**
 * FASE G-7 · US1 — **JADWAL TUKAR FAKTUR** per pemasok.
 *
 * Pemasok tekstil datang pada hari tetap (mis. "setiap Selasa"). Kalau harinya terlewat, fakturnya menumpuk satu siklus
 * penuh dan pembayaran ikut tertunda. Layar ini menyimpan jadwalnya, menghitung siklus berikutnya, dan menunjukkan ANGKA
 * yang bisa ditindak (siap dikontrabon · belum ditagih). Pengingat otomatis berjalan harian 07:30 WIB.
 */
import { BellRing } from "lucide-react";
import { useState } from "react";
import Button from "../../../components/Button";
import HelpTip from "../../../components/HelpTip";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency } from "../../../utils/formatters";
import { Angka, useHalaman } from "../../finance/tabelUang";
import { fmtDate, humanDays } from "./contraBonApi";

const terjadwal = (r) => (r.invoice_exchange || {}).mode !== "none";

export default function ExchangeSchedulesTab({ data, loading, onEdit, onCreateFor, onRunReminder, busy, canWrite = true }) {
  const [cari, setCari] = useState("");
  const [saring, setSaring] = useState("");   // "" | terjadwal | ingat | siap
  const semua = data?.rows || [];
  const dueSoon = data?.due_soon || [];
  const kata = cari.trim().toLowerCase();
  const rows = semua.filter((r) => (saring === "terjadwal" ? terjadwal(r) : saring === "ingat" ? r.due_reminder : saring === "siap" ? r.billable_count > 0 : true))
    .filter((r) => !kata || `${r.supplier_name} ${r.supplier_code || ""}`.toLowerCase().includes(kata));
  const h = useHalaman(rows);
  // PK-17 — peran tanpa izin lihat tagihan pemasok: server mengosongkan nilai (`amount_hidden`), layar menulis "—".
  const hidden = !!data?.amount_hidden;
  // G4-C R2 — GR belum ditagih = Hutang Usaha: `null` bagi pelaku yang hanya melihat Hutang Biaya → "—"
  const grTutup = hidden || (semua.length > 0 && semua.every((r) => r.unbilled_gr_value == null));
  const jumlah = (k) => formatCurrency(semua.reduce((a, r) => a + Number(r[k] || 0), 0));
  const kartu = (k) => ({ active: saring === k, onClick: () => setSaring((v) => (v === k ? "" : k)) });
  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="cb-schedules-tab">
      <MetricRow testId="cb-sched-kpi" items={[
        { label: "Pemasok terjadwal", value: <span data-testid="cb-sched-count">{data?.scheduled_count || 0}</span>,
          hint: `${data?.unscheduled_count || 0} belum punya jadwal`, ...kartu("terjadwal") },
        { label: "Perlu diingatkan", value: <span data-testid="cb-sched-duesoon">{dueSoon.length}</span>,
          tone: dueSoon.length ? "var(--kn-warning-text)" : undefined, hint: `${data?.reminder_days_before ?? 1} hari sebelum jadwal`, ...kartu("ingat") },
        { label: "Siap dikontrabon", value: <span data-testid="cb-sched-billable">{hidden ? "—" : jumlah("billable_value")}</span>,
          hint: "tagihan yang belum masuk kontrabon", ...kartu("siap") },
        { label: "Belum ditagih pemasok", value: <span data-testid="cb-sched-unbilled">{grTutup ? "—" : jumlah("unbilled_gr_value")}</span>,
          hint: "barang diterima, faktur belum datang" },
      ]} />
      <ListToolbar testId="cb-sched-toolbar" count={loading ? "" : `${rows.length} pemasok`} actions={canWrite && (
        <Button icon={BellRing} sibuk={busy === "reminder"} testId="cb-run-reminder" onClick={onRunReminder}>Kirim pengingat sekarang</Button>)}>
        <SearchInput value={cari} onChange={setCari} testId="cb-sched-search" placeholder="Cari pemasok" />
        <HelpTip testId="cb-sched-help" text="Pengingat otomatis berjalan setiap hari pukul 07:30 WIB dan menyebut jumlah tagihan yang siap dikontrabon." />
      </ListToolbar>
      <ResponsiveTable testId="cb-sched-table" rows={h.pageRows} rowKey="supplier_id" rowTestId={(r) => `cb-sched-row-${r.supplier_id}`} loading={loading}
        what="jadwal tukar faktur" onRowClick={canWrite ? onEdit : undefined} filtered={!!kata || !!saring} cardFields={2}
        onReset={() => { setCari(""); setSaring(""); }}
        empty={kata || saring ? "Tidak ada pemasok yang cocok." : "Belum ada pemasok pada PT ini."}
        columns={[
          { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 240, render: (r) => (
            <b className="font-semibold" title={[r.supplier_code, r.payment_term_code && `termin ${r.payment_term_code}`].filter(Boolean).join(" · ") || undefined}>{r.supplier_name}</b>) },
          { key: "schedule_label", header: "Jadwal", mobile: "subtitle", lebar: 200,
            render: (r) => (terjadwal(r) ? r.schedule_label : <span className="text-kn-text-2">Belum dijadwalkan</span>) },
          { key: "pic", header: "Petugas pemasok", priority: 3, render: (r) => (r.invoice_exchange || {}).pic_name },
          { key: "next_exchange_date", header: "Berikutnya", priority: 1, render: (r) => (r.next_exchange_date ? fmtDate(r.next_exchange_date) : "") },
          { key: "days_left", header: "Sisa hari", mobile: "badge", render: (r) => (!r.next_exchange_date ? null : r.due_reminder
            ? <StatusBadge status="due_soon" tone="warning" icon="alert" label={`${humanDays(r.days_left)} lagi`} /> : `${humanDays(r.days_left)} lagi`) },
          { key: "billable_count", header: "Faktur siap", align: "right", priority: 2, render: (r) => r.billable_count || "–" },
          { key: "billable_value", header: "Siap dikontrabon (Rp)", align: "right", mobile: "amount", render: (r) => (hidden ? "—" : <Angka v={r.billable_value} tebal />) },
          { key: "unbilled_gr_value", header: "Belum ditagih (Rp)", align: "right", priority: 2,
            render: (r) => (hidden || r.unbilled_gr_value == null ? "—" : <Angka v={r.unbilled_gr_value} title={`${r.unbilled_gr_po_count || 0} pesanan pembelian`} />) },
        ]}
        actions={canWrite ? (r) => (<>
          <Button kecil testId={`cb-sched-edit-${r.supplier_id}`} onClick={() => onEdit(r)}>{terjadwal(r) ? "Ubah jadwal" : "Atur jadwal"}</Button>
          {r.billable_count > 0 && <Button kecil testId={`cb-sched-make-${r.supplier_id}`} onClick={() => onCreateFor(r.supplier_id)}>Kontrabon</Button>}
        </>) : undefined}
        footer={rows.length > 0 ? <PaginationBar {...h.bar} testId="cb-sched-pager" label="pemasok" exportConfig={{ columns: [
          { key: "supplier_name", header: "Pemasok" }, { header: "Jadwal", get: (r) => (terjadwal(r) ? r.schedule_label : "Belum dijadwalkan") },
          { header: "Petugas pemasok", get: (r) => (r.invoice_exchange || {}).pic_name || "" }, { key: "next_exchange_date", header: "Berikutnya", type: "date" },
          { key: "billable_count", header: "Faktur siap", type: "int" },
          { header: "Siap dikontrabon", get: (r) => (hidden ? "" : r.billable_value), type: "num" },
          { header: "Belum ditagih", get: (r) => (hidden ? "" : r.unbilled_gr_value ?? ""), type: "num" },
        ], ...h.unduh, filename: "jadwal-tukar-faktur" }} /> : null} />
    </div>
  );
}
