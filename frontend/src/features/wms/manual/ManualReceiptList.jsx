/**
 * ADAPTASI P1c — Gudang & Logistik › Operasi Gudang › Stok, Transfer & Opname › **Barang Masuk Manual** (BMM; spec
 * §6.2, B-1, B-2, B-5). Barang yang BARU DATANG tanpa PO selama mode adaptasi PT aktif (tab hanya tampil bila aktif +
 * izin `inventory.manual_in` — `OperationsView` + `useAdaptasi`).
 *
 * Templat daftar (`04_POLA_UI` §2.A): judul satu baris (+ ? berisi petunjuk B-1 dari server) · bilah daftar (cari ·
 * Status ▾ · jumlah · + Barang Masuk) · tabel · "Muat berikutnya" (daftar berbatas server). Klik baris = rincian di
 * `DetailModal` (`ManualReceiptDetail`: Posting → Cetak N label RFID); buat/ubah draf = `FormModal`
 * (`ManualReceiptForm`). Unduh Excel belum ada: server belum punya dataset Pusat Export untuk BMM — mutasinya diunduh
 * dari Laporan Mutasi.
 *
 * BMM-IMPOR (pemilik 23 Des) — "Impor Excel" (berkas opname pemilik → draf BMM per PT · pemasok · gudang;
 * `ManualReceiptImport`) di sebelah "+ Barang Masuk", dijaga sama persis dengan tombol itu (tab hanya untuk pemegang
 * `inventory.manual_in` saat mode adaptasi aktif + `EntityGatedButton` mati di "Semua PT"), plus tautan "Unduh templat".
 * Saat rincian draf hasil impor dibuka, pop-up impor disembunyikan lalu kembali ke daftar hasil sesudah rincian ditutup.
 */
import { useMemo, useState } from "react";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { FileSpreadsheet, PackagePlus, Plus } from "lucide-react";
import EntityGatedButton, { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { formatDate, formatQty } from "../../../utils/formatters";
import ListLimitNote from "../ListLimitNote";
import ManualReceiptDetail from "./ManualReceiptDetail";
import ManualReceiptForm from "./ManualReceiptForm";
import ManualReceiptImport, { TombolTemplat } from "./ManualReceiptImport";
import { PILIHAN_STATUS, statusDokumen, useDaftarDokumen } from "./manualShared";

//: Cadangan bila daftar belum termuat — kalimat yang sama dengan `manual_receipt_service.PETUNJUK` (B-1).
export const PETUNJUK_BMM = "Barang Masuk Manual hanya untuk barang yang BARU DATANG (tanpa PO). Stok yang sudah ada di "
  + "rak dicatat lewat Pendaftaran awal gedung, bukan di sini — supaya stok tidak tercatat dua kali.";

const KOLOM = [
  { key: "number", header: "Nomor", mobile: "title",
    render: (d) => <span className="font-mono font-semibold">{d.number}</span> },
  { key: "status", header: "Status", mobile: "badge", render: (d) => {
    const st = statusDokumen(d);
    return <StatusBadge status={d.status} label={st.label} tone={st.tone} icon={st.icon} testId={`bmm-status-${d.id}`} />;
  } },
  { key: "date", header: "Tanggal", render: (d) => formatDate(d.date) },
  { key: "warehouse_name", header: "Gudang", mobile: "subtitle" },
  { key: "supplier_name", header: "Asal", priority: 1, render: (d) => (d.supplier_name || d.supplier_dn_number ? (
    <span>{d.supplier_name || "—"}
      {d.supplier_dn_number && <span className="block text-fs-12 text-kn-text-2">SJ {d.supplier_dn_number}</span>}</span>
  ) : "—") },
  { key: "rolls", header: "Roll", align: "right", priority: 2, className: "tabular-nums whitespace-nowrap",
    render: (d) => `${formatQty(d.total_rolls)} roll${d.total_unit ? ` · ${formatQty(d.total_qty)} ${d.total_unit}` : ""}` },
  { key: "created_by", header: "Dibuat", priority: 3, render: (d) => d.created_by?.name || "—" },
];

export default function ManualReceiptList({ user, selectedEntity, warehouses = [], products = [] , focusDoc = null, onClearFocus }) {
  const ptBelumDipilih = usePtBelumDipilih(selectedEntity);
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [buka, setBuka] = useState("");      // id dokumen di DetailModal
  // tinjauan akhir I2 — tautan dokumen (Laporan Mutasi, Info roll, Jejak Dokumen) → buka rincian dokumen itu
  useFocusDoc(focusDoc, "manual_receipt", (id) => { setBuka(id); }, onClearFocus);
  const [form, setForm] = useState(null);    // { doc } — doc null = draf baru
  const [impor, setImpor] = useState(false); // pop-up Impor Excel
  const [galatTemplat, setGalatTemplat] = useState("");
  const params = useMemo(() => (status ? { status } : {}), [status]);
  const daftar = useDaftarDokumen("/inventory/manual-receipts", { params, search: cari, kunci: selectedEntity });
  const petunjuk = daftar.petunjuk || PETUNJUK_BMM;

  return (
    <div className="space-y-3" data-testid="bmm-view">
      <PageHeader icon={PackagePlus} title="Barang Masuk Manual" help={petunjuk} testId="bmm-header" />
      <ListToolbar testId="bmm-toolbar"
        count={daftar.total > 0 ? `${formatQty(daftar.total)} dokumen` : null}
        actions={(
          <>
            <TombolTemplat testId="bmm-import-template" onError={setGalatTemplat} />
            <EntityGatedButton selectedEntity={selectedEntity} what="mengimpor Barang Masuk Manual" data-testid="bmm-import"
              hint={false} aria-describedby={ptBelumDipilih ? "bmm-create-scope-hint" : undefined}
              className="secondary-button whitespace-nowrap" onClick={() => setImpor(true)}>
              <FileSpreadsheet size={14} aria-hidden="true" /> Impor Excel
            </EntityGatedButton>
            <EntityGatedButton selectedEntity={selectedEntity} what="mencatat Barang Masuk Manual" data-testid="bmm-create"
              className="primary-button whitespace-nowrap" onClick={() => setForm({ doc: null })}>
              <Plus size={14} aria-hidden="true" /> Barang Masuk
            </EntityGatedButton>
          </>
        )}>
        <SearchInput testId="bmm-search" placeholder="Cari nomor, pemasok, no. surat jalan" value={cari} onChange={setCari}
          className="min-w-[200px] flex-1 sm:max-w-[300px]" />
        <KNSelect data-testid="bmm-status-filter" aria-label="Status" className="field !w-auto min-w-[170px]" value={status}
          options={PILIHAN_STATUS} searchable={false} onValueChange={(v) => setStatus(v || "")} />
      </ListToolbar>
      <ErrorNotice testId="bmm-import-template-error" message={galatTemplat} onDismiss={() => setGalatTemplat("")} />
      <div className="section-card section-pad">
        <ResponsiveTable testId="bmm" rows={daftar.items} columns={KOLOM} loading={daftar.loading} error={daftar.error}
          onRetry={daftar.reload} filtered={Boolean(cari.trim() || status)} onReset={() => { setCari(""); setStatus(""); }}
          what="Barang Masuk Manual" empty="Belum ada Barang Masuk Manual." onRowClick={(d) => setBuka(d.id)} />
        <ListLimitNote noun="dokumen" onMore={daftar.loadMore} loading={daftar.moreBusy} testId="bmm-limit"
          meta={{ total: daftar.total, truncated: daftar.truncated, shown: daftar.items.length, skip: 0 }} />
      </div>
      {impor && (
        <ManualReceiptImport warehouses={warehouses} hidden={Boolean(buka || form)} onClose={() => setImpor(false)}
          onCreated={() => daftar.reload()} onOpenBmm={(id) => setBuka(id)} />
      )}
      {form && (
        <ManualReceiptForm doc={form.doc} user={user} warehouses={warehouses} products={products} petunjuk={petunjuk}
          onClose={() => setForm(null)}
          onSaved={(doc) => { setForm(null); setBuka(doc.id); daftar.reload(); }} />
      )}
      {buka && (
        <ManualReceiptDetail key={buka} id={buka} user={user} onClose={() => setBuka("")} onChanged={daftar.reload}
          onEdit={(doc) => { setBuka(""); setForm({ doc }); }} />
      )}
    </div>
  );
}
