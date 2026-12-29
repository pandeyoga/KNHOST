/**
 * ExpenseVendorsView (G4-C VB-1) — Keuangan › Hutang › **Pemasok Non-produk** (view `expense-vendors`).
 *
 * Permintaan pemilik 29 Nov: pemasok lain selain pemasok produk (ATK, sewa, listrik, jasa) dikelola Keuangan, tanpa stok,
 * hutangnya jelas dan tidak disatukan dengan pabrik. Satu master pemasok berjenis (F2); pemasok non-produk dipakai semua
 * PT (F4) — tagihannya per PT. Daftar berhalaman (`GET /expense-vendors?page=`, izin `vendor_biaya.view`), cari & saring
 * status, "Tambah pemasok" (`vendor_biaya.create`, pop-up baku), klik baris → rincian (ubah / nonaktifkan).
 */
import { useCallback, useMemo, useState } from "react";
import { Plus, Receipt } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailModal from "../../../components/DetailModal";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import PaginationBar from "../../../components/PaginationBar";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { Angka } from "../tabelUang";
import { usePagedList } from "../../../hooks/usePagedList";
import apiErrorText from "../../../utils/apiError";
import ExpenseVendorDetail from "./ExpenseVendorDetail";
import ExpenseVendorModal from "./ExpenseVendorModal";
import ExpenseBillModal from "../../purchasing/ExpenseBillModal";   // G4-C T10 — Buat tagihan biaya dari rincian
import EntityGatedButton from "../../../components/EntityGatedButton";
import SupplierPrepaymentsPanel from "./SupplierPrepaymentsPanel";   // G5-B (VB-4) — uang muka & jaminan vendor biaya

const STATUS = [{ key: "active", label: "Aktif" }, { key: "inactive", label: "Nonaktif" }, { key: "", label: "Semua" }];
const CSV = [
  { header: "Kode", get: (v) => v.code }, { header: "Nama", get: (v) => v.name },
  { header: "Jenis jasa", get: (v) => v.goods_type }, { header: "NPWP", get: (v) => v.npwp },
  { header: "Akun beban bawaan", get: (v) => v.default_expense_account_code },
  { header: "Termin", get: (v) => v.payment_term_code }, { header: "Sisa hutang", type: "num", get: (v) => v.outstanding }, { header: "Status", get: (v) => (v.status === "inactive" ? "Nonaktif" : "Aktif") },
];

export default function ExpenseVendorsView({ currentUser, selectedEntity = "all" }) {
  const perms = currentUser?.permissions;
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  const [form, setForm] = useState(null);          // {} = tambah, vendor = ubah
  const [open, setOpen] = useState(null);
  const [detailErr, setDetailErr] = useState("");
  const [notice, setNotice] = useState("");
  const [tagihanUntuk, setTagihanUntuk] = useState("");   // G4-C T10 — id pemasok untuk pop-up Buat tagihan biaya
  const [err, setErr] = useState("");
  const params = useMemo(() => (status ? { status } : {}), [status]);
  const paged = usePagedList("/expense-vendors", { pageSize: 20, params, search: q });
  // Sisa hutang hanya dikirim server bagi pemegang izin lihat tagihan biaya.
  const adaSisa = paged.items.some((v) => v.outstanding !== undefined);
  const disaring = Boolean(q.trim()) || status !== "active";

  const muatRincian = useCallback(async (v) => {
    setDetailErr("");
    try {
      const r = await axios.get(`${API}/expense-vendors/${v.id}`);
      setOpen(r.data);
    } catch (e) { setDetailErr(apiErrorText(e, "Rincian pemasok belum bisa dimuat.")); }
  }, []);

  async function ubahStatus(v) {
    setErr("");
    try {
      if (v.status === "inactive") await axios.patch(`${API}/expense-vendors/${v.id}`, { status: "active" });
      else await axios.delete(`${API}/expense-vendors/${v.id}`);
      setNotice(v.status === "inactive" ? "Pemasok diaktifkan kembali." : "Pemasok dinonaktifkan.");
      paged.refresh();
      muatRincian(v);
    } catch (e) { setErr(apiErrorText(e, "Status pemasok belum bisa diubah.")); }
  }

  return (
    <div className="view-container" data-testid="expense-vendors-view">
      <PageHeader icon={Receipt} title="Pemasok Non-produk" testId="expense-vendors-header"
        subtitle="Dipakai semua PT; tagihannya per PT."
        help="Pemasok biaya (ATK, sewa, listrik, jasa, kurir) yang dikelola Keuangan — tanpa PO dan tanpa stok. Hutangnya dicatat sebagai tagihan biaya di Hutang Biaya, terpisah dari hutang pemasok produk." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="expense-vendors-ok" />
      <ErrorNotice message={open ? "" : err} onDismiss={() => setErr("")} testId="expense-vendors-error" />
      <ListToolbar testId="expense-vendors-toolbar" count={`${paged.total} pemasok`} actions={can(perms, "vendor_biaya", "create") ? (
        <Button jenis="utama" icon={Plus} testId="expense-vendor-add" onClick={() => setForm({})}>Pemasok baru</Button>) : null}>
        <SearchInput testId="expense-vendors-search" placeholder="Cari nama, kode, NPWP, atau jenis jasa" value={q} onChange={setQ} />
        <FilterSelect testId="expense-vendors-status" ariaLabel="Status pemasok" value={status} onChange={setStatus} options={STATUS} />
      </ListToolbar>
      <ResponsiveTable testId="expense-vendors-table" rows={paged.items} rowTestId={(v) => `expense-vendor-row-${v.id}`} loading={paged.loading && !paged.items.length}
        error={paged.error || null} onRetry={paged.refresh} what="pemasok non-produk" onRowClick={muatRincian} activeKey={open?.id} cardFields={2}
        filtered={disaring} onReset={() => { setQ(""); setStatus("active"); }}
        empty={disaring ? "Tidak ada pemasok yang cocok dengan saringan ini." : "Belum ada pemasok non-produk."}
        columns={[
          { key: "name", header: "Pemasok", mobile: "title", lebar: 240, render: (v) => <b className="font-semibold">{v.name}</b> },
          { key: "code", header: "Kode", priority: 3 },
          { key: "goods_type", header: "Jenis jasa", mobile: "subtitle", lebar: 180 },
          { key: "npwp", header: "NPWP", priority: 2 },
          { key: "default_expense_account_code", header: "Akun beban", priority: 1 },
          { key: "payment_term_code", header: "Termin", priority: 2 },
          { key: "status", header: "Status", mobile: "badge", render: (v) => <StatusBadge status={v.status === "inactive" ? "inactive" : "active"}
            tone={v.status === "inactive" ? "neutral" : "success"} label={v.status === "inactive" ? "Nonaktif" : "Aktif"} /> },
          adaSisa && { key: "outstanding", header: "Sisa hutang (Rp)", align: "right", mobile: "amount",
            render: (v) => <Angka v={v.outstanding} tebal testId={`expense-vendor-sisa-${v.id}`} /> },
        ]}
        footer={<PaginationBar testId="expense-vendors-pager" label="pemasok" page={paged.page} pageSize={paged.pageSize}
          total={paged.total} hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next}
          onPageSize={paged.setPageSize}
          exportConfig={{ columns: CSV, rows: paged.items, fetchAll: paged.fetchAll, filename: "vendor-non-produk" }}
          exportSpec={{ dataset: "expense_vendors", label: "vendor-non-produk", search: q,
            filters: status ? [["status", "eq", status]] : [], sort: [{ key: "name", dir: "asc" }] }} />} />
      {(open || detailErr) && (
        <DetailModal onClose={() => { setOpen(null); setDetailErr(""); setErr(""); }} error={err} onDismissError={() => setErr("")} label="Rincian pemasok non-produk"
          testId="expense-vendor-detail-modal" framed>
          <ExpenseVendorDetail vendor={open} error={detailErr} currentUser={currentUser}
            onRetry={() => open && muatRincian(open)} onEdit={() => setForm(open)} onToggle={() => ubahStatus(open)}
            extra={open && open.status !== "inactive" && can(currentUser?.permissions, "expense_bill", "create") ? (
              <EntityGatedButton selectedEntity={selectedEntity} what="membuat tagihan biaya" className="primary-button btn-sm"
                data-testid="expense-vendor-create-bill" onClick={() => setTagihanUntuk(open.id)}>
                <Plus size={13} aria-hidden="true" /> Buat tagihan</EntityGatedButton>) : null} />
          {open && (
            <div className="px-4 pb-4">
              <SupplierPrepaymentsPanel pihakId={open.id} pihakNama={open.name} vendorKind="non_produk" currentUser={currentUser}
                selectedEntity={selectedEntity} testId="expense-vendor-ump" />
            </div>
          )}
        </DetailModal>
      )}
      <ExpenseBillModal open={!!tagihanUntuk} vendorId={tagihanUntuk} selectedEntity={selectedEntity}
        onClose={() => setTagihanUntuk("")}
        onCreated={(_b, msg) => { setTagihanUntuk(""); setNotice(`${msg} Ajukan dari Hutang › Tagihan.`); if (open) muatRincian(open); }} />
      <ExpenseVendorModal open={form !== null} vendor={form && form.id ? form : null} onClose={() => setForm(null)}
        onSaved={(v, msg) => { setForm(null); setNotice(msg); paged.refresh(); if (open) setOpen(v); }} />
    </div>
  );
}
