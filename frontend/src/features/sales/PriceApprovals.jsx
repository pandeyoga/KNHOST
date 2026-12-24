/**
 * Persetujuan Harga Khusus — satu baris per pengajuan, terbuka pada yang menunggu (20 per halaman). Klik baris = jendela
 * rincian (harga, batas bawah, bukti, semua tombol). Setujui/Tolak memakai dialog bersama `services/approvalDecisions.js`.
 * Harga disetujui dipakai otomatis di kasir. Koleksi `price_approvals`; jawaban server = objek/daftar langsung.
 */
import { useEffect, useMemo, useState } from "react";
import MediaLightbox from "../../components/MediaLightbox";
import axios, { API } from "../../services/apiClient";
import { BadgePercent, Plus } from "lucide-react";
import { PriceApprovalForm } from "./priceApprovals/PriceApprovalForm";
import SpecialPriceRequestForm from "../pricing/SpecialPriceRequestForm";
import { PriceApprovalActions, PriceApprovalBody, STATUS_HARGA, SelisihHarga, StatusHarga } from "./priceApprovals/PriceApprovalDetail";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { PageHeader } from "../../components/ListPageParts";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { can } from "../../config/roles";
import { approvePrice, rejectPrice } from "../../services/approvalDecisions";
import { REASON_MIN_LENGTH, askConfirm, askReason } from "../../services/confirmService";
import { formatCurrency, formatDateShort } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { apiErrorText } from "../../utils/apiError";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { hariSejak, lamaTunggu, nadaTunggu } from "../approvals/queueActions";
import { customerOptionLabel, discountInfo, requesterName } from "./priceApprovals/priceApprovalText";

const STATUS = ["pending", "approved", "rejected", "draft", "superseded", "revoked", "cancelled"];
const EMPTY_FORM = { customer_id: "", product_id: "", requested_price: "", min_quantity: "", valid_until: "", reason: "" };

const CSV = [
  { key: "customer_name", header: "Pelanggan" }, { key: "sku", header: "Kode barang" }, { key: "product_name", header: "Barang" },
  { key: "normal_price", header: "Harga normal", type: "num" }, { key: "requested_price", header: "Harga diminta", type: "num" },
  { header: "Selisih", get: (r) => discountInfo(r.discount_percent)?.short || "" }, { header: "Pengaju", get: (r) => requesterName(r, "") },
  { key: "created_at", header: "Diajukan", type: "date" }, { key: "valid_until", header: "Berlaku sampai", type: "date" },
  { header: "Status", get: (r) => STATUS_HARGA[r.status]?.label || r.status }, { key: "reason", header: "Alasan" },
];

const KOLOM = [
  { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 200, render: (r) => <span className="font-semibold">{r.customer_name}</span> },
  { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 230, render: (r) => r.product_name || r.sku },
  { key: "normal_price", header: "Harga normal", align: "right", priority: 1, render: (r) => formatCurrency(r.normal_price) },
  { key: "requested_price", header: "Diminta", align: "right", mobile: "amount",
    render: (r) => <span className="font-semibold" data-testid={`price-approvals-price-${r.id}`}>{formatCurrency(r.requested_price)}</span> },
  { key: "discount_percent", header: "Selisih", align: "right", priority: 0, render: (r) => <SelisihHarga r={r} /> },
  { key: "requested_by_name", header: "Pengaju", priority: 2, lebar: 130, render: (r) => requesterName(r) },
  { key: "created_at", header: "Diajukan", align: "right", priority: 3,
    render: (r) => {
      const h = r.status === "pending" ? hariSejak(r.created_at) : null;
      return h === null ? formatDateShort(r.created_at) : <span className={nadaTunggu(h)} title={formatDateShort(r.created_at)}>{lamaTunggu(h)}</span>;
    } },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusHarga r={r} /> },
];

export default function PriceApprovals({ currentUser = {}, focusDoc = null, onClearFocus }) {
  // Izin efektif = endpoint: setujui & akhiri aturan = price_approval.approve, tolak = price_approval.reject.
  const canApprove = can(currentUser?.permissions, "price_approval", "approve");
  const canReject = can(currentUser?.permissions, "price_approval", "reject");

  const [rows, setRows] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("pending");
  const [busyId, setBusyId] = useState("");
  const [bukaId, setBukaId] = useState("");

  // form (create / edit)
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState("");
  const [form, setForm] = useState(EMPTY_FORM);
  const [formErr, setFormErr] = useState("");

  // FE-06 — dibuka dari Meja Saya / Pusat Persetujuan: tampilkan PENGAJUAN ASAL. Server memeriksa akses lewat GET satu
  // dokumen; dokumen hilang/di luar akses diberi pesan yang jelas.
  const [focusId, setFocusId] = useState("");
  const [focusRow, setFocusRow] = useState(null);
  const [focusMsg, setFocusMsg] = useState("");
  const loadFocus = async (id) => {
    try {
      const r = await axios.get(`${API}/price-approvals/${id}`);
      setFocusRow(r.data || null); setFocusId(id); setFocusMsg("");
      return true;
    } catch (e) {
      setFocusId(""); setFocusRow(null);
      setFocusMsg(e.response?.status === 404 || e.response?.status === 403
        ? "Pengajuan yang dituju tidak ditemukan atau di luar akses Anda. Mungkin sudah dihapus atau milik badan usaha lain."
        : apiErrorText(e, "Gagal membuka pengajuan yang dituju."));
      return false;
    }
  };
  useEffect(() => {
    const id = focusDoc?.focus_id;
    if (!id) return;
    setFilter("all");
    loadFocus(id).then((ada) => { if (ada) setBukaId(id); }).finally(() => onClearFocus && onClearFocus());
  }, [focusDoc?.focus_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const pa = await axios.get(`${API}/price-approvals`);
      setRows(Array.isArray(pa.data) ? pa.data : []);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pengajuan harga."));
      setRows([]);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Pilihan pelanggan & barang hanya dipakai form, jadi dimuat saat form dibuka.
  useEffect(() => {
    if (!showForm || customers.length || products.length) return;
    Promise.all([axios.get(`${API}/customers`), axios.get(`${API}/products`)])
      .then(([cu, pr]) => { setCustomers(Array.isArray(cu.data) ? cu.data : []); setProducts(Array.isArray(pr.data) ? pr.data : []); })
      .catch((e) => setFormErr(apiErrorText(e, "Gagal memuat pilihan pelanggan dan barang.")));
  }, [showForm]); // eslint-disable-line react-hooks/exhaustive-deps

  const resetForm = () => { setForm(EMPTY_FORM); setEditId(""); setShowForm(false); setFormErr(""); };

  const openCreate = () => { setForm(EMPTY_FORM); setEditId(""); setFormErr(""); setShowForm(true); };

  const openEdit = (r) => {
    setEditId(r.id);
    setForm({
      customer_id: r.customer_id, product_id: r.product_id,
      requested_price: String(r.requested_price ?? ""),
      min_quantity: String(r.min_quantity ?? ""),
      valid_until: (r.valid_until || "").slice(0, 10),
      reason: r.reason || "",
    });
    setFormErr("");
    setShowForm(true);
  };

  const submitForm = async (submitNow) => {
    setFormErr("");
    const price = parseFloat(form.requested_price);
    if (!form.customer_id || !form.product_id) { setFormErr("Pilih pelanggan dan produk."); return; }
    if (!price || price <= 0) { setFormErr("Harga khusus harus lebih dari 0."); return; }
    setBusyId("form");
    try {
      if (editId) {
        await axios.patch(`${API}/price-approvals/${editId}`, {
          data: {
            requested_price: price,
            min_quantity: parseFloat(form.min_quantity) || 0,
            valid_until: form.valid_until || "",
            reason: form.reason || "",
          },
        });
      } else {
        await axios.post(`${API}/price-approvals`, {
          customer_id: form.customer_id,
          product_id: form.product_id,
          requested_price: price,
          min_quantity: parseFloat(form.min_quantity) || 0,
          valid_until: form.valid_until || "",
          reason: form.reason || "",
          submit_now: !!submitNow,
        });
      }
      resetForm();
      await load();
    } catch (e) {
      setFormErr(e.response?.data?.detail || "Gagal menyimpan pengajuan.");
    } finally {
      setBusyId("");
    }
  };

  /** Jalankan satu aksi lalu muat ulang; `fn` mengembalikan `null` bila pengguna membatalkan dialognya. */
  const runAction = async (id, fn, pesan = "") => {
    setBusyId(id);
    setError("");
    try {
      const hasil = await fn();
      if (hasil === null) return false;
      if (pesan || hasil?.message) notifySuccess(hasil?.message || pesan);
      await load();
      if (focusId) await loadFocus(focusId);
      return true;
    } catch (e) {
      setError(apiErrorText(e, "Aksi gagal diproses."));
      return false;
    } finally {
      setBusyId("");
    }
  };

  const aksi = {
    kirim: (r) => runAction(r.id, () => axios.post(`${API}/price-approvals/${r.id}/submit`, {}), "Pengajuan dikirim."),
    setujui: (r) => runAction(r.id, () => approvePrice(r)),
    tolak: (r) => runAction(r.id, () => rejectPrice(r)),
    // F1b — akhiri aturan yang sudah disetujui (promo selesai / kesepakatan batal); alasannya wajib.
    akhiri: (r) => runAction(r.id, async () => {
      const alasan = await askReason({ title: `Akhiri harga khusus ${r.customer_name || ""}?`, message: `${r.product_name || r.sku} · ${formatCurrency(r.requested_price)}. Harga kembali ke daftar harga biasa.`,
        confirmLabel: "Akhiri aturan", danger: true, reasonLabel: "Alasan mengakhiri", reasonPlaceholder: "mis. promo selesai", reasonRequired: true,
        reasonMinLength: REASON_MIN_LENGTH, testId: "price-revoke-dialog" });
      return alasan === null ? null : axios.post(`${API}/price-approvals/${r.id}/revoke`, { decision_notes: alasan });
    }, "Aturan harga diakhiri."),
    hapus: async (r) => {
      const ok = await runAction(r.id, async () => ((await askConfirm({ title: "Hapus pengajuan ini?",
        message: `${r.customer_name || ""} · ${r.product_name || r.sku}`, confirmLabel: "Hapus", danger: true, testId: "price-delete-dialog" }))
        ? axios.delete(`${API}/price-approvals/${r.id}`) : null), "Pengajuan dihapus.");
      if (ok) { setBukaId(""); if (focusId === r.id) { setFocusId(""); setFocusRow(null); } }
    },
    ubah: (r) => { setBukaId(""); openEdit(r); },
    unggah: (id, file) => file && runAction(id, () => {
      const fd = new FormData();
      fd.append("file", file);
      return axios.post(`${API}/price-approvals/${id}/attachments`, fd, { headers: { "Content-Type": "multipart/form-data" } });
    }, "Bukti terunggah."),
  };
  const deleteAttachment = (id, attId) => runAction(id, async () => ((await askConfirm({ title: "Hapus lampiran ini?", confirmLabel: "Hapus", danger: true }))
    ? axios.delete(`${API}/price-approvals/${id}/attachments/${attId}`) : null), "Lampiran dihapus.");

  // UAT 24 Okt (P17) — lampiran dibuka di lightbox halaman yang sama (dulu blob di tab baru, tanpa thumbnail).
  const [viewer, setViewer] = useState(null);
  const viewAttachment = (id, att) => {
    const rec = rows.find((x) => x.id === id) || focusRow || {};
    const list = (rec.attachments || []).filter((a) => !a.is_deleted);
    setViewer({ index: Math.max(0, list.findIndex((a) => a.id === att.id)),
      items: list.map((a) => ({ url: `${API}/price-approvals/${id}/attachments/${a.id}/download`, filename: a.original_filename,
        content_type: a.content_type })) });
  };

  const saring = useMemo(() => (focusId ? [rows.find((r) => r.id === focusId) || focusRow].filter(Boolean)
    : rows.filter((r) => filter === "all" || r.status === filter)), [rows, filter, focusId, focusRow]);
  const d = useDaftarLokal(saring, ["customer_name", "product_name", "sku", "requested_by_name", "requested_by"], { reset: filter });
  const hitung = useMemo(() => rows.reduce((c, r) => { c[r.status] = (c[r.status] || 0) + 1; return c; }, {}), [rows]);
  const dibuka = bukaId ? rows.find((r) => r.id === bukaId) || (focusRow?.id === bukaId ? focusRow : null) : null;
  const tanpaFokus = () => { setFocusId(""); setFocusRow(null); };
  const labelStatus = STATUS_HARGA[filter]?.label.toLowerCase();

  return (
    <div data-testid="price-approvals-view" className="view-container">
      <PageHeader title="Persetujuan Harga Khusus" testId="price-approvals-title"
        help="Harga khusus per pelanggan dan barang. Yang disetujui dan masih berlaku dipakai otomatis saat pesanan dibuat." />
      <FormModal
        open={showForm}
        onClose={resetForm}
        title={editId ? "Ubah pengajuan harga" : "Ajukan harga khusus"}
        subtitle="Harga di luar daftar harga perlu persetujuan manajer"
        icon={BadgePercent}
        size="lg"
        testId="price-approval-modal"
      >
        {/* Audit UI 24 Okt (002) — SATU alur pengajuan baru: pemilih pelanggan & produk tetap di atas, form
            harga + bukti (SpecialPriceRequestForm) terpasang sejak awal. Dulu isi modal DIGANTI begitu pelanggan &
            produk terpilih → harga/berlaku/alasan yang sudah diketik hilang & "Simpan sebagai Draft" tak tercapai. */}
        {!editId ? (
          <div className="grid gap-3" data-testid="price-approvals-create">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="grid gap-1">
                <span className="field-label">Pelanggan *</span>
                <KNSelect data-testid="price-approvals-customer" className="field" searchable aria-label="Pelanggan"
                  value={form.customer_id} onValueChange={(v) => setForm((f) => ({ ...f, customer_id: v }))}
                  placeholder="Pilih pelanggan"
                  options={customers.map((c) => ({ value: c.id, label: customerOptionLabel(c) }))} />
              </label>
              <label className="grid gap-1">
                <span className="field-label">Barang *</span>
                <KNSelect data-testid="price-approvals-product" className="field" searchable aria-label="Barang"
                  value={form.product_id} onValueChange={(v) => setForm((f) => ({ ...f, product_id: v }))}
                  placeholder="Pilih barang"
                  options={products.map((p) => ({ value: p.id, label: `${p.name} (${p.sku})` }))} />
              </label>
            </div>
            <SpecialPriceRequestForm allowDraft
              product={products.find((p) => p.id === form.product_id)}
              customer={customers.find((c) => c.id === form.customer_id)}
              onSubmitted={() => { resetForm(); load(); }} onCancel={resetForm} />
          </div>
        ) : (
        <PriceApprovalForm
          variant="modal"
          editId={editId}
          form={form}
          setForm={setForm}
          formErr={formErr}
          busyId={busyId}
          customers={customers}
          products={products}
          onClose={resetForm}
          onSubmit={submitForm}
        />
        )}
      </FormModal>

      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="price-approvals-error" />
      <ErrorNotice message={focusMsg} onDismiss={() => setFocusMsg("")} testId="price-approvals-focus-missing" />
      {focusId && (
        <div data-testid="price-approvals-focus" className="notice-bar info mb-2">
          <span>Hanya pengajuan yang dibuka dari antrean{focusRow?.customer_name ? `: ${focusRow.customer_name}, ${focusRow.product_name || ""}` : ""}.</span>
          <Button jenis="teks" kecil testId="price-approvals-focus-clear" onClick={tanpaFokus}>Tampilkan semua</Button>
        </div>
      )}

      <ListToolbar testId="price-approvals-bar" count={`${d.shown.length} pengajuan`}
        actions={<Button jenis="utama" icon={Plus} testId="price-approvals-new" onClick={openCreate}>Ajukan harga</Button>}>
        <SearchInput testId="price-approvals-search" placeholder="Cari pelanggan atau barang" value={d.q} onChange={d.setQ} />
        <FilterSelect testId="price-approvals-filter" ariaLabel="Status" value={filter} onChange={(v) => { tanpaFokus(); setFilter(v); }}
          options={[{ key: "all", label: "Semua status", count: rows.length },
            ...STATUS.map((k) => ({ key: k, label: STATUS_HARGA[k].label, count: hitung[k] || 0 }))]} />
      </ListToolbar>
      <ResponsiveTable testId="price-approvals-table" columns={KOLOM} rows={d.pageRows} what="pengajuan" loading={loading && rows.length === 0 && !focusRow}
        rowTestId={(r) => `price-approvals-card-${r.id}`} activeKey={bukaId || undefined} onRowClick={(r) => setBukaId(r.id)} cardFields={2}
        actions={(r) => {
          const sibuk = busyId === r.id;
          if (r.status === "draft") return <Button kecil sibuk={sibuk} testId={`price-approvals-submit-${r.id}`} onClick={() => aksi.kirim(r)}>Kirim</Button>;
          if (r.status !== "pending" || !(canApprove || canReject)) return null;
          return (
            <span className="inline-flex items-center gap-1.5">
              {canReject && <Button kecil disabled={sibuk} testId={`price-approvals-reject-${r.id}`} onClick={() => aksi.tolak(r)}>Tolak</Button>}
              {canApprove && <Button kecil sibuk={sibuk} testId={`price-approvals-approve-${r.id}`} onClick={() => aksi.setujui(r)}>Setujui</Button>}
            </span>
          );
        }}
        empty={(
          <EmptyState compact testId="price-approvals-empty"
            title={rows.length === 0 ? "Belum ada pengajuan harga khusus."
              : d.q.trim() ? `Tidak ada pengajuan yang cocok dengan “${d.q.trim()}”${filter !== "all" ? ` berstatus ${labelStatus}` : ""}.`
                : filter === "pending" ? "Tidak ada harga khusus yang menunggu." : `Tidak ada pengajuan berstatus ${labelStatus}.`}
            actionLabel={rows.length ? `Tampilkan semua (${rows.length})` : "Ajukan harga"}
            onAction={rows.length ? () => { d.setQ(""); setFilter("all"); } : openCreate} />
        )}
        footer={d.shown.length > 0 && (
          <PaginationBar {...d.pager} testId="price-approvals-pager" label="pengajuan"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "harga-khusus" }} />
        )} />

      <DetailPopup open={!!dibuka} onClose={() => setBukaId("")} testId="price-approvals-detail" maxWidth="max-w-2xl"
        title={dibuka?.customer_name} subtitle={dibuka ? [dibuka.product_name, dibuka.sku].filter(Boolean).join(" · ") : ""}
        badges={dibuka && <StatusHarga r={dibuka} />}
        footer={dibuka && <PriceApprovalActions r={dibuka} canApprove={canApprove} canReject={canReject} sibuk={busyId === dibuka.id} aksi={aksi} />}>
        {dibuka && <PriceApprovalBody r={dibuka} onViewAttachment={viewAttachment} onDeleteAttachment={deleteAttachment} />}
        {error && <ErrorNotice message={error} onDismiss={() => setError("")} testId="price-approvals-detail-error" />}
      </DetailPopup>
      {viewer && <MediaLightbox items={viewer.items} index={viewer.index} onClose={() => setViewer(null)} testId="price-approvals-lightbox" />}
    </div>
  );
}
