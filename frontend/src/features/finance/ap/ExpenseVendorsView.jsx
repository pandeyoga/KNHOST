/**
 * ExpenseVendorsView (G4-C VB-1) — Keuangan › Hutang › **Pemasok Non-produk** (view `expense-vendors`).
 *
 * Permintaan pemilik 29 Nov: pemasok lain selain pemasok produk (ATK, sewa, listrik, jasa) dikelola Keuangan, tanpa stok,
 * hutangnya jelas dan tidak disatukan dengan pabrik. Satu master pemasok berjenis (F2); pemasok non-produk dipakai semua
 * PT (F4) — tagihannya per PT. Daftar berhalaman (`GET /expense-vendors?page=`, izin `vendor_biaya.view`), cari & saring
 * status, "Tambah pemasok" (`vendor_biaya.create`, pop-up baku), klik baris → rincian (ubah / nonaktifkan).
 */
import { useCallback, useMemo, useState } from "react";
import { Building2, Plus, Receipt } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailModal from "../../../components/DetailModal";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import PaginationBar from "../../../components/PaginationBar";
import { ListToolbar, PageHeader, SearchInput, StatusTabs } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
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
  { header: "Termin", get: (v) => v.payment_term_code }, { header: "Status", get: (v) => (v.status === "inactive" ? "Nonaktif" : "Aktif") },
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
  const keadaan = listStateKind({ loading: paged.loading && !paged.items.length, error: paged.error || null,
    count: paged.items.length, filtered: Boolean(q.trim()) || status !== "active" });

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
        help="Pemasok biaya (ATK, sewa, listrik, jasa, kurir) yang dikelola Keuangan — tanpa PO dan tanpa stok. Hutangnya dicatat sebagai tagihan biaya di Hutang Biaya, terpisah dari hutang pemasok produk."
        actions={can(perms, "vendor_biaya", "create") ? (
          <button type="button" className="primary-button btn-sm" data-testid="expense-vendor-add" onClick={() => setForm({})}>
            <Plus size={14} aria-hidden="true" /> Tambah pemasok</button>) : null} />
      <p className="mb-2 flex items-center gap-1.5 text-fs-12 text-kn-text-2" data-testid="expense-vendors-scope">
        <Building2 size={13} aria-hidden="true" /> Dipakai semua PT; tagihannya per PT.
      </p>
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="expense-vendors-ok" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="expense-vendors-error" />
      <ListToolbar testId="expense-vendors-toolbar" count={`${paged.total} pemasok`}>
        <SearchInput testId="expense-vendors-search" placeholder="Cari nama, kode, NPWP, jenis jasa…" value={q} onChange={setQ}
          className="min-w-[220px] flex-1 sm:max-w-[320px]" />
        <StatusTabs tabs={STATUS} value={status} onChange={setStatus} testIdPrefix="expense-vendors-status" />
      </ListToolbar>
      {keadaan ? (
        <EmptyState kind={keadaan} what="pemasok non-produk" error={paged.error || null} onRetry={paged.refresh}
          onReset={() => { setQ(""); setStatus("active"); }} icon={Receipt}
          title={keadaan === "empty" ? "Belum ada pemasok non-produk." : undefined}
          testId={keadaan === "loading" ? "expense-vendors-loading" : "expense-vendors-empty"} />
      ) : (
        <div className="table-wrap">
          <table className="data-table min-w-[820px]" data-testid="expense-vendors-table">
            <thead><tr><th>Pemasok</th><th>Jenis jasa</th><th>NPWP</th><th>Akun beban bawaan</th><th>Termin</th>
              <th>Status</th><th className="col-sticky-end text-right">Aksi</th></tr></thead>
            <tbody>
              {paged.items.map((v) => (
                <tr key={v.id} className="cursor-pointer" data-testid={`expense-vendor-row-${v.id}`} onClick={() => muatRincian(v)}>
                  <td><p className="font-semibold">{v.name}</p><p className="text-fs-12 text-kn-text-2">{v.code}</p></td>
                  <td>{v.goods_type || "—"}</td>
                  <td>{v.npwp || "—"}</td>
                  <td>{v.default_expense_account_code || "—"}</td>
                  <td>{v.payment_term_code || "—"}</td>
                  <td>{v.status === "inactive" ? "Nonaktif" : "Aktif"}</td>
                  <td className="col-sticky-end text-right">
                    <button type="button" className="secondary-button btn-sm" data-testid={`expense-vendor-open-${v.id}`}
                      onClick={(e) => { e.stopPropagation(); muatRincian(v); }}>Rincian</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-2">
        <PaginationBar testId="expense-vendors-pager" label="pemasok" page={paged.page} pageSize={paged.pageSize}
          total={paged.total} hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next}
          onPageSize={paged.setPageSize}
          exportConfig={{ columns: CSV, rows: paged.items, fetchAll: paged.fetchAll, filename: "vendor-non-produk" }}
          exportSpec={{ dataset: "expense_vendors", label: "vendor-non-produk", search: q,
            filters: status ? [["status", "eq", status]] : [], sort: [{ key: "name", dir: "asc" }] }} />
      </div>
      {(open || detailErr) && (
        <DetailModal onClose={() => { setOpen(null); setDetailErr(""); }} label="Rincian pemasok non-produk"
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
