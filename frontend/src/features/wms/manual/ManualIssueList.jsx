/**
 * ADAPTASI P1c — Gudang & Logistik › Operasi Gudang › Stok, Transfer & Opname › **Barang Keluar Manual** (BKL; spec
 * §6.2, B-3, B-4, A-4). Roll yang keluar TANPA SO selama mode adaptasi PT aktif (tab hanya bila aktif + izin
 * `inventory.manual_out`). Tujuan keluar = pengaturan `inventory.tujuan_keluar_manual` dari `adaptasi/status`.
 *
 * Templat daftar (`04_POLA_UI` §2.A): judul (+ ? petunjuk server) · bilah daftar (cari · Status ▾ · Tujuan ▾ · jumlah ·
 * + Barang Keluar) · tabel · "Muat berikutnya". Klik baris = rincian `DetailModal` (`ManualIssueDetail`: Posting →
 * Cetak surat jalan + label sisa); buat/ubah draf = `FormModal` (`ManualIssueForm`, pindai roll). Unduh Excel belum ada
 * (server belum punya dataset Pusat Export BKL — mutasinya di Laporan Mutasi).
 */
import { useMemo, useState } from "react";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { PackageMinus, Plus } from "lucide-react";
import EntityGatedButton from "../../../components/EntityGatedButton";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { formatDate, formatQty } from "../../../utils/formatters";
import ListLimitNote from "../ListLimitNote";
import { kalimatPecahan } from "../../../utils/pecahanPt";   // G3-A
import { notifySuccess } from "../../../utils/feedback";
import ManualIssueDetail from "./ManualIssueDetail";
import ManualIssueForm from "./ManualIssueForm";
import { PILIHAN_STATUS, statusDokumen, useDaftarDokumen } from "./manualShared";
import SaringanPt from "../../../components/SaringanPt";

//: Cadangan bila daftar belum termuat — ringkasan `manual_issue_service.PETUNJUK`.
export const PETUNJUK_BKL = "Barang Keluar Manual mencatat roll yang keluar TANPA pesanan penjualan (mode adaptasi). Draf "
  + "tidak memesan roll; keluar sebagian = roll dipotong, sisanya tetap di gudang dan labelnya perlu dicetak ulang.";

const KOLOM = [
  { key: "number", header: "Nomor", mobile: "title",
    render: (d) => <span className="font-mono font-semibold">{d.number}</span> },
  { key: "status", header: "Status", mobile: "badge", render: (d) => {
    const st = statusDokumen(d);
    return <StatusBadge status={d.status} label={st.label} tone={st.tone} icon={st.icon} testId={`bkl-status-${d.id}`} />;
  } },
  { key: "date", header: "Tanggal", render: (d) => formatDate(d.date) },
  { key: "warehouse_name", header: "Gudang", mobile: "subtitle" },
  { key: "tujuan_label", header: "Tujuan · penerima", priority: 1, render: (d) => (
    <span>{d.tujuan_label || "—"}
      {d.recipient_name && <span className="block text-fs-12 text-kn-text-2">{d.recipient_name}</span>}</span>
  ) },
  { key: "rolls", header: "Roll", align: "right", priority: 2, className: "tabular-nums whitespace-nowrap",
    render: (d) => `${formatQty(d.status === "posted" ? d.total_rolls : d.line_count)} roll` },
  { key: "created_by", header: "Dibuat", priority: 3, render: (d) => d.created_by?.name || "—" },
];

export default function ManualIssueList({ user, selectedEntity, warehouses = [], tujuan = [] , focusDoc = null, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [kodeTujuan, setKodeTujuan] = useState("");
  const [cari, setCari] = useState("");
  const [buka, setBuka] = useState("");
  // tinjauan akhir I2 — tautan dokumen (Laporan Mutasi, Info roll, Jejak Dokumen) → buka rincian dokumen itu
  useFocusDoc(focusDoc, "manual_issue", (id) => { setBuka(id); }, onClearFocus);
  const [form, setForm] = useState(null);
  const params = useMemo(() => ({ ...(status ? { status } : {}), ...(kodeTujuan ? { tujuan: kodeTujuan } : {}) }),
    [status, kodeTujuan]);
  const daftar = useDaftarDokumen("/inventory/manual-issues", { params, search: cari, kunci: selectedEntity });
  const petunjuk = daftar.petunjuk || PETUNJUK_BKL;
  const opsiTujuan = [{ value: "", label: "Semua tujuan" }, ...tujuan.map((t) => ({ value: t.kode, label: t.label || t.kode }))];

  return (
    <div className="space-y-3" data-testid="bkl-view">
      <PageHeader icon={PackageMinus} title="Barang Keluar Manual" help={petunjuk} testId="bkl-header" />
      <ListToolbar testId="bkl-toolbar"
        count={daftar.total > 0 ? `${formatQty(daftar.total)} dokumen` : null}
        actions={(
          <EntityGatedButton selectedEntity={selectedEntity} what="mencatat Barang Keluar Manual" data-testid="bkl-create"
            className="primary-button whitespace-nowrap" onClick={() => setForm({ doc: null })}>
            <Plus size={14} aria-hidden="true" /> Barang Keluar
          </EntityGatedButton>
        )}>
        <SearchInput testId="bkl-search" placeholder="Cari nomor, penerima, kendaraan, sopir" value={cari} onChange={setCari}
          className="min-w-[200px] flex-1 sm:max-w-[300px]" />
        <SaringanPt />
        <KNSelect data-testid="bkl-status-filter" aria-label="Status" className="field !w-auto min-w-[170px]" value={status}
          options={PILIHAN_STATUS} searchable={false} onValueChange={(v) => setStatus(v || "")} />
        <KNSelect data-testid="bkl-tujuan-filter" aria-label="Tujuan" className="field !w-auto min-w-[170px]"
          value={kodeTujuan} options={opsiTujuan} searchable={false} onValueChange={(v) => setKodeTujuan(v || "")} />
      </ListToolbar>
      <div>
        <ResponsiveTable testId="bkl" rows={daftar.items} columns={KOLOM} loading={daftar.loading} error={daftar.error}
          onRetry={daftar.reload} filtered={Boolean(cari.trim() || status || kodeTujuan)}
          onReset={() => { setCari(""); setStatus(""); setKodeTujuan(""); }}
          what="Barang Keluar Manual" empty="Belum ada Barang Keluar Manual." onRowClick={(d) => setBuka(d.id)} />
        <ListLimitNote noun="dokumen" onMore={daftar.loadMore} loading={daftar.moreBusy} testId="bkl-limit"
          meta={{ total: daftar.total, truncated: daftar.truncated, shown: daftar.items.length, skip: 0 }} />
      </div>
      {form && (
        <ManualIssueForm doc={form.doc} user={user} warehouses={warehouses} tujuan={tujuan}
          selectedEntity={selectedEntity}
          onClose={() => setForm(null)}
          onSaved={(doc) => {
            const pecah = kalimatPecahan(doc, "Barang Keluar Manual");
            if (pecah) notifySuccess("Draf tersimpan", pecah);
            setForm(null); setBuka(doc.id); daftar.reload();
          }} />
      )}
      {buka && (
        <ManualIssueDetail key={buka} id={buka} user={user} onClose={() => setBuka("")} onChanged={daftar.reload}
          onEdit={(doc) => { setBuka(""); setForm({ doc }); }} />
      )}
    </div>
  );
}
