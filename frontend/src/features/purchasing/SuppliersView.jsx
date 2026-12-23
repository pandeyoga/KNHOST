import { useEffect, useMemo, useState } from "react";
import LocationFields, { locationIncomplete } from "../../components/LocationFields";
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
import axios, { API } from "../../services/apiClient";
import { Truck, Plus, Search, Pencil, Power, X, BarChart3, Clock, Globe, Lock } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import GroupEntityBadge, { isGroupEntityPartner } from "../../components/GroupEntityBadge";
import Supplier360Panel from "./Supplier360Panel";
import ErrorNotice from "../../components/ErrorNotice";
import ConfirmModal from "../../components/ConfirmModal";
import FormModal from "../../components/FormModal";
import PaginationBar from "../../components/PaginationBar";
import { ReturnPolicyEditor } from "../../components/ReturnPolicyEditor";
import { SupplierBankFields, bankSummary } from "./SupplierBankFields";
import SupplierLabelPatternEditor, { DEFAULT_LABEL_PATTERN } from "./SupplierLabelPatternEditor";
import { usePagedList } from "../../hooks/usePagedList";
import { can } from "../../config/roles";
import apiErrorText from "../../utils/apiError";
import { alasanKunci, usulKodeSingkat } from "../catalog/kodeProduk";

// FASE P6 — kolom Unduh CSV (mengikuti kolom tabel supplier).
const CSV_COLUMNS = [
  { key: "code", header: "Kode" },
  { key: "kode_singkat", header: "Kode Singkat" },   // KODE — segmen pemasok di kode produk
  { key: "name", header: "Nama Supplier" },
  { key: "goods_type", header: "Jenis Barang" },
  { header: "Asal", get: (s) => (s.origin_type === "import" ? (s.country || "Impor") : "Lokal") },
  { key: "npwp", header: "NPWP" },
  { key: "pic_name", header: "PIC" },
  { key: "phone", header: "Telepon" },
  { key: "city", header: "Kota" },
  { key: "lead_time_days", header: "Lead Time (hari)", type: "int" },
  { key: "status", header: "Status" },
];

/**
 * SuppliersView (Fase 3 — Master Pemasok / Supplier).
 * CRUD supplier: list, search, create, edit, deactivate.
 * Depth #3 — detail panel (price-list + scorecard) + lead_time_days.
 * Koleksi kanonik: suppliers (prefix sup_).
 *
 * KODE (22 Des, spec kode produk baru §5.1) — isian **Kode singkat** (3 huruf/angka, mis. ABC) = segmen pemasok di kode
 * produk `KF-WV26000001-L-ABC`; usulan otomatis dari nama, admin yang menetapkan. Sesudah dipakai satu kode artikel kodenya
 * terkunci: isian non-aktif beserta alasan (`kode_singkat_kunci` dari daftar berhalaman; server menolak 409).
 *
 * KODE P-10 (22 Des) — baris pemasok GRUP (cermin badan usaha grup, satu salinan per PT tuan rumah) hanya bisa diubah
 * KODE SINGKAT-nya (izin `supplier.update`): satu kode bersama untuk semua salinan PT mitra itu — server mengisi semua
 * salinannya. Identitas lain (nama, NPWP, alamat, status) tetap dari Pengaturan › Perusahaan (PT) › Profil PT.
 */
const DEFAULT_RETURN_POLICY = {
  window_days: 30, refund_modes: ["ap_credit"], returnable_to_supplier: true,
  rma_required: false, restocking_fee_pct: 0, condition_requirements: "",
  custom_fields: {}, notes: "",
};
const EMPTY_FORM = {
  name: "", npwp: "", pic_name: "", phone: "", email: "",
  address: "", city: "", country_code: "", province: "", province_code: "", city_code: "", district: "", district_code: "", postal_code: "",
  goods_type: "", payment_term_code: "", lead_time_days: "",
  entity_id: "", notes: "", kode_singkat: "",
  origin_type: "local", country: "", return_policy: { ...DEFAULT_RETURN_POLICY },
  bank: {},
  label_pattern: { ...DEFAULT_LABEL_PATTERN },
};

function StatusPill({ status }) {
  const cls = status === "active" ? "pill-success" : "pill-muted";
  const label = status === "active" ? "Aktif" : "Nonaktif";
  return <span data-testid={`supplier-status-${status}`} className={`status-pill ${cls}`}>{label}</span>;
}

export default function SuppliersView({ currentUser, selectedEntity }) {
  const [entities, setEntities] = useState([]);
  const [terms, setTerms] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState(null);
  const [kunciKode, setKunciKode] = useState("");   // KODE — alasan kode singkat terkunci ("" = boleh diubah)
  const [grupEdit, setGrupEdit] = useState(null);   // KODE P-10 — baris pemasok grup yang diubah kode singkatnya
  const [form, setForm] = useState(EMPTY_FORM);
  const [tried, setTried] = useState(false);   // G0-08 — galat blok alamat tampil setelah Simpan ditekan
  const [detailId, setDetailId] = useState(null);
  const [deactivateTarget, setDeactivateTarget] = useState(null);

  // Sisir gerbang peran (2026-10-20): buat = supplier.create, ubah = supplier.update, nonaktif = supplier.delete.
  const canCreate = can(currentUser?.permissions, "supplier", "create");
  const canUpdate = can(currentUser?.permissions, "supplier", "update");
  const canDeactivate = can(currentUser?.permissions, "supplier", "delete");

  // P2 — paginasi server-side + pencarian q server-side.
  // G4-C (VB-1) — Pembelian › Supplier hanya pemasok PRODUK; vendor non-produk dikelola di Keuangan › Hutang.
  const params = useMemo(() => (
    (selectedEntity && selectedEntity !== "all") ? { entity_id: selectedEntity, jenis: "produk" } : { jenis: "produk" }
  ), [selectedEntity]);
  const paged = usePagedList("/suppliers", { pageSize: 20, params, search });
  const suppliers = paged.items;
  const loading = paged.loading;
  const loadAll = paged.refresh;

  useEffect(() => { loadMeta(); }, []); // eslint-disable-line

  async function loadMeta() {
    try {
      const [eRes, tRes] = await Promise.all([
        axios.get(`${API}/entities`).catch(() => ({ data: [] })),
        axios.get(`${API}/payment-terms`).catch(() => ({ data: [] })),
      ]);
      setEntities(Array.isArray(eRes.data) ? eRes.data : []);
      setTerms(Array.isArray(tRes.data) ? tRes.data.filter((t) => t.active !== false) : []);
    } catch (e) { /* non-blocking */ }
  }

  function openCreate() {
    setEditId(null);
    setGrupEdit(null);
    setKunciKode("");
    setForm({ ...EMPTY_FORM, entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : "" });
    setTried(false);
    setShowForm(true);
  }

  function openEdit(s) {
    setTried(false);
    setEditId(s.id);
    setGrupEdit(isGroupEntityPartner(s) ? s : null);
    setKunciKode(alasanKunci(s.kode_singkat_kunci));
    setForm({
      name: s.name || "", npwp: s.npwp || "", pic_name: s.pic_name || "", phone: s.phone || "",
      email: s.email || "", address: s.address || "", ...pickLoc(s),
      goods_type: s.goods_type || "", payment_term_code: s.payment_term_code || "",
      lead_time_days: s.lead_time_days != null ? String(s.lead_time_days) : "",
      entity_id: s.entity_id || "", notes: s.notes || "", kode_singkat: s.kode_singkat || "",
      origin_type: s.origin_type || "local", country: s.country || "",
      return_policy: { ...DEFAULT_RETURN_POLICY, ...(s.return_policy || {}) },
      bank: { ...(s.bank || {}) },
      label_pattern: { ...DEFAULT_LABEL_PATTERN, ...(s.label_pattern || {}) },
    });
    setShowForm(true);
  }

  async function simpanKodeGrup() {
    // KODE P-10 — baris pemasok grup: hanya kode singkat yang dikirim; server mengisi semua salinan PT mitra itu.
    if (kunciKode) { setError(kunciKode); return; }
    const kodeSingkat = String(form.kode_singkat || "").trim().toUpperCase();
    if (kodeSingkat && !/^[A-Z0-9]{3}$/.test(kodeSingkat)) {
      setError("Kode singkat pemasok harus tepat 3 huruf/angka (mis. ABC).");
      return;
    }
    try {
      await axios.patch(`${API}/suppliers/${editId}`, { data: { kode_singkat: kodeSingkat } });
      setNotice(`Kode singkat ${grupEdit?.name || "pemasok grup"} disimpan — berlaku untuk semua salinannya.`);
      setShowForm(false);
      setForm(EMPTY_FORM);
      setEditId(null);
      setGrupEdit(null);
      await loadAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyimpan kode singkat."));
    }
  }

  async function handleSubmit() {
    setTried(true);
    if (grupEdit) { await simpanKodeGrup(); return; }
    if (!form.name.trim()) { setError("Nama supplier wajib diisi."); return; }
    const locErr = locationIncomplete(pickLoc(form));
    if (locErr) { setError(`Alamat: ${locErr}`); return; }
    const kodeSingkat = String(form.kode_singkat || "").trim().toUpperCase();
    if (!kunciKode && kodeSingkat && !/^[A-Z0-9]{3}$/.test(kodeSingkat)) {
      setError("Kode singkat pemasok harus tepat 3 huruf/angka (mis. ABC).");
      return;
    }
    const payload = { ...form, kode_singkat: kodeSingkat, lead_time_days: parseInt(form.lead_time_days, 10) || 0 };
    if (kunciKode) delete payload.kode_singkat;   // KODE — kode terkunci tidak dikirim
    try {
      if (editId) {
        await axios.patch(`${API}/suppliers/${editId}`, { data: payload });
        setNotice(`Supplier ${form.name} diperbarui.`);
      } else {
        const res = await axios.post(`${API}/suppliers`, payload);
        setNotice(`Supplier ${res.data.code} — ${res.data.name} dibuat.`);
      }
      setShowForm(false);
      setForm(EMPTY_FORM);
      setEditId(null);
      await loadAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyimpan supplier."));
    }
  }

  async function handleDeactivate(s) {
    setDeactivateTarget(s);
  }

  async function doDeactivate(s) {
    try {
      await axios.delete(`${API}/suppliers/${s.id}`);
      setNotice(`Supplier ${s.name} dinonaktifkan.`);
      setDeactivateTarget(null);
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal menonaktifkan supplier.");
      setDeactivateTarget(null);
    }
  }

  const filtered = suppliers;

  // Isian kode singkat — satu bentuk untuk formulir pemasok biasa & formulir kode singkat baris grup (P-10).
  const kodeSingkatField = (
    <Field label="Kode singkat (di kode produk)">
      <input data-testid="supplier-kode-singkat-input" value={form.kode_singkat} maxLength={3}
        disabled={!!kunciKode} title={kunciKode || undefined}
        onChange={(e) => setForm({ ...form, kode_singkat: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") })}
        className="field font-mono uppercase" placeholder={usulKodeSingkat(form.name) ? `mis. ${usulKodeSingkat(form.name)}` : "mis. ABC"} />
      {kunciKode ? (
        <p data-testid="supplier-kode-singkat-locked" className="mt-1 flex items-start gap-1 text-[10.5px] text-[#8C4A00]">
          <Lock size={10} className="mt-0.5 shrink-0" aria-hidden="true" />{kunciKode}
        </p>
      ) : (
        <p className="mt-1 text-[10.5px] text-[#6B6B73]">
          3 huruf/angka di kode produk (KF-WV26000001-L-<b>ABC</b>); terkunci sesudah dipakai.
          {!form.kode_singkat && usulKodeSingkat(form.name) && (
            <button type="button" className="link-button ml-1" data-testid="supplier-kode-singkat-usul"
              onClick={() => setForm({ ...form, kode_singkat: usulKodeSingkat(form.name) })}>Pakai usulan {usulKodeSingkat(form.name)}</button>
          )}
        </p>
      )}
    </Field>
  );

  // Tombol aksi per baris — dipakai tabel desktop & kartu HP supaya aturannya satu.
  const rowActions = (s, withTestIds = true) => (
    <div className="flex shrink-0 items-center justify-end gap-1">
      <button data-testid={withTestIds ? `detail-supplier-${s.id}` : undefined} onClick={() => setDetailId(s.id)}
        className="icon-button text-[#0058CC]" title="Supplier 360°" aria-label={`Detail ${s.name}`}><BarChart3 size={13} /></button>
      {(canUpdate || canDeactivate) && !isGroupEntityPartner(s) && (
        <>
          {canUpdate && <button data-testid={withTestIds ? `edit-supplier-${s.id}` : undefined} onClick={() => openEdit(s)} className="icon-button" title="Ubah" aria-label={`Ubah ${s.name}`}><Pencil size={13} /></button>}
          {canDeactivate && s.status === "active" && (
            <button data-testid={withTestIds ? `deactivate-supplier-${s.id}` : undefined} onClick={() => handleDeactivate(s)} className="icon-button text-red-400 hover:text-red-600" title="Nonaktifkan" aria-label={`Nonaktifkan ${s.name}`}><Power size={13} /></button>
          )}
        </>
      )}
      {(canUpdate || canDeactivate) && isGroupEntityPartner(s) && (
        // Baris ini CERMIN `business_entities`: identitas & statusnya diubah
        // dari layar Badan Usaha & Akses, bukan dari sini — kalau tidak,
        // cermin dan aslinya bisa berbeda dan pagar PO ikut salah menilai.
        // KODE P-10 — yang boleh diubah di sini hanya KODE SINGKAT (bersama untuk semua salinan PT mitra ini).
        <>
          {canUpdate && <button data-testid={withTestIds ? `edit-supplier-${s.id}` : undefined} onClick={() => openEdit(s)}
            className="icon-button" title="Ubah kode singkat (berlaku untuk semua salinan)" aria-label={`Ubah kode singkat ${s.name}`}><Pencil size={13} /></button>}
          <span data-testid={withTestIds ? `group-entity-locked-${s.id}` : undefined}
            title="Nama, NPWP, alamat & status diubah dari Pengaturan › Perusahaan (PT) › Profil PT (baris ini cerminnya)"
            aria-label="Diubah dari Pengaturan › Perusahaan (PT) › Profil PT"
            className="icon-button cursor-help text-[#8E8E93]"><Lock size={13} /></span>
        </>
      )}
    </div>
  );

  if (detailId) {
    return <Supplier360Panel supplierId={detailId} currentUser={currentUser} selectedEntity={selectedEntity} onError={setError}
      onBack={() => { setDetailId(null); loadAll(); }}
      onEdit={(s) => { setDetailId(null); openEdit(s); }} />;
  }

  return (
    <div data-testid="suppliers-view">
      {notice && (
        <div className="notice-bar success" data-testid="supplier-notice">
          <span>{notice}</span><button onClick={() => setNotice("")}><X size={13} /></button>
        </div>
      )}
      <ErrorNotice message={error || paged.error} onRetry={loadAll} onDismiss={() => setError("")} testId="supplier-error" />

      {/* Header */}
      <div className="section-card mb-3">
        <div className="section-head">
          <div className="flex items-center gap-2 min-w-0">
            <Truck size={16} className="text-[#0058CC]" />
            <h2 data-testid="suppliers-title">Master Pemasok (Supplier)</h2>
          </div>
          {canCreate && (
            <button data-testid="create-supplier-button" onClick={openCreate} className="primary-button">
              <Plus size={13} /> Buat Supplier
            </button>
          )}
        </div>
        <div className="section-body">
          <div className="relative max-w-sm">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
            <input data-testid="supplier-search" value={search} onChange={(e) => setSearch(e.target.value)}
              className="field !pl-8" placeholder="Cari nama / kode / NPWP / kota…" />
          </div>
        </div>
      </div>

      {/* FASE P4 — form Buat/Ubah menjadi POP-UP.
          Sebelumnya form ini menyelip di antara kartu ringkasan dan tabel: daftar supplier
          terdorong ke bawah lipatan sehingga pengguna sering tak sadar formnya sudah terbuka
          (lalu menyimpulkan tombolnya tidak berfungsi). Logika form tidak diubah. */}
      <FormModal
        open={showForm && (editId ? canUpdate : canCreate)}
        onClose={() => { setShowForm(false); setEditId(null); setGrupEdit(null); }}
        title={grupEdit ? "Ubah Kode Singkat Pemasok Grup" : editId ? "Ubah Supplier" : "Supplier Baru"}
        subtitle={grupEdit ? "Satu kode singkat bersama untuk semua salinan pemasok grup ini" : "Data pemasok, termin pembayaran & kebijakan retur"}
        icon={Truck}
        size="lg"
        testId="supplier-form"
        onSubmit={handleSubmit}
        submitLabel={grupEdit ? "Simpan Kode Singkat" : editId ? "Simpan Perubahan" : "Buat Supplier"}
        submitDisabled={!!grupEdit && !!kunciKode}
        submitTestId="submit-supplier-button"
        cancelTestId="cancel-supplier-button"
        error={error}
      >
        {grupEdit ? (
          <div className="space-y-3" data-testid="supplier-grup-form">
            <div>
              <p className="text-fs-12 font-semibold text-kn-text-2">Pemasok grup</p>
              <p className="flex items-center gap-1.5 text-fs-14 font-semibold text-kn-text">
                {grupEdit.name}<GroupEntityBadge partner={grupEdit} />
              </p>
            </div>
            {kodeSingkatField}
            <p data-testid="supplier-kode-singkat-salinan" className="rounded-lg bg-kn-special-soft px-3 py-2 text-fs-12 text-kn-special-text">
              Berlaku untuk semua salinan {grupEdit.name}: pemasok grup ini tercatat di buku setiap PT, dan kode singkatnya
              satu untuk semua salinan (kode produk barang dari {grupEdit.group_entity_short_name || grupEdit.name} memakai kode yang sama).
            </p>
            <p className="text-fs-12 text-kn-text-2">
              Nama, NPWP, alamat, dan status mengikuti Pengaturan › Perusahaan (PT) › Profil PT — tidak diubah dari layar ini.
            </p>
          </div>
        ) : (
        <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Nama Supplier" req>
                <input data-testid="supplier-name-input" value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })} className="field" placeholder="PT Pemasok Benang" />
              </Field>
              {kodeSingkatField}
              <Field label="NPWP">
                <input data-testid="supplier-npwp-input" value={form.npwp}
                  onChange={(e) => setForm({ ...form, npwp: e.target.value })} className="field" placeholder="00.000.000.0-000.000" />
              </Field>
              <Field label="Nama PIC">
                <input data-testid="supplier-pic-input" value={form.pic_name}
                  onChange={(e) => setForm({ ...form, pic_name: e.target.value })} className="field" placeholder="Nama kontak" />
              </Field>
              <Field label="Telepon">
                <input data-testid="supplier-phone-input" value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })} className="field" placeholder="0812xxxx" />
              </Field>
              <Field label="Email">
                <input data-testid="supplier-email-input" value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })} className="field" placeholder="sales@pemasok.co.id" />
              </Field>
              <LocationFields testId="supplier-loc" value={pickLoc(form)} showErrors={tried} onChange={(patch) => setForm((p) => ({ ...p, ...patch }))} />
              <Field label="Jenis Barang">
                <input data-testid="supplier-goods-input" value={form.goods_type}
                  onChange={(e) => setForm({ ...form, goods_type: e.target.value })} className="field" placeholder="Benang / Kain / Bahan Printing" />
              </Field>
              <Field label="Termin Pembayaran">
                <KNSelect data-testid="supplier-term-select" value={form.payment_term_code}
                  onValueChange={(v) => setForm({ ...form, payment_term_code: v })} className="field" placeholder="Pilih Termin"
                  options={[{ value: "", label: "— Tidak ditentukan —" }, ...terms.map((t) => ({ value: t.code, label: t.name }))]} />
              </Field>
              <Field label="Lead Time Default (hari)">
                <input data-testid="supplier-leadtime-input" type="number" value={form.lead_time_days}
                  onChange={(e) => setForm({ ...form, lead_time_days: e.target.value })} className="field" placeholder="mis. 7" />
              </Field>
              <Field label="Entitas">
                <KNSelect data-testid="supplier-entity-select" value={form.entity_id}
                  onValueChange={(v) => setForm({ ...form, entity_id: v })} className="field" placeholder="Pilih Entitas"
                  options={[{ value: "", label: "— Default (PT Kain Suka Cita) —" }, ...entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name }))]} />
              </Field>
              <Field label="Alamat">
                <input data-testid="supplier-address-input" value={form.address}
                  onChange={(e) => setForm({ ...form, address: e.target.value })} className="field" placeholder="Alamat lengkap" />
              </Field>
              <Field label="Asal Barang">
                <KNSelect data-testid="supplier-origin-select" value={form.origin_type}
                  onValueChange={(v) => setForm({ ...form, origin_type: v })} className="field" placeholder="Pilih Asal"
                  options={[{ value: "local", label: "Lokal (Dalam Negeri)" }, { value: "import", label: "Impor (Luar Negeri)" }]} />
              </Field>
              {form.origin_type === "import" && (
                <Field label="Negara Asal">
                  <div className="relative">
                    <Globe size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
                    <input data-testid="supplier-country-input" value={form.country}
                      onChange={(e) => setForm({ ...form, country: e.target.value })} className="field !pl-8" placeholder="mis. China / India" />
                  </div>
                </Field>
              )}
            </div>
            <ReturnPolicyEditor
              value={form.return_policy}
              isImport={form.origin_type === "import"}
              onChange={(rp) => setForm({ ...form, return_policy: rp })} />
            <SupplierBankFields
              value={form.bank}
              isImport={form.origin_type === "import"}
              onChange={(bank) => setForm({ ...form, bank })} />
            <SupplierLabelPatternEditor
              value={form.label_pattern}
              onChange={(label_pattern) => setForm({ ...form, label_pattern })} />
            <Field label="Catatan">
              <textarea data-testid="supplier-notes-input" value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })} className="field" rows="2" placeholder="Catatan tambahan..." />
            </Field>
        </div>
        )}
      </FormModal>

      {/* Table — desktop: tabel grid; HP (< md): kartu ringkas supaya nama & tombol tidak hilang. */}
      <div className="section-card">
        {!loading && filtered.length > 0 && (
          <div className="divide-y divide-[#EFF0F2] md:hidden" data-testid="supplier-cards">
            {filtered.map((s) => (
              <div key={s.id} className="flex items-start gap-2 px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5">
                    <span className="truncate text-[13px] font-semibold text-[#1C1C1E]">{s.name}</span>
                    <StatusPill status={s.status} />
                  </p>
                  <p className="truncate text-[11px] text-[#6B6B73]">
                    <span className="font-bold text-[#0058CC]">{s.code}</span>{s.kode_singkat ? ` · ${s.kode_singkat}` : ""} · {s.goods_type || "—"}
                  </p>
                  <p className="truncate text-[11px] text-[#6B6B73]">
                    {s.city || "—"} · lead time {s.lead_time_days || 0} hari{s.origin_type === "import" ? ` · Impor${s.country ? ` (${s.country})` : ""}` : ""}
                  </p>
                </div>
                {rowActions(s, false)}
              </div>
            ))}
          </div>
        )}
        <div className={`overflow-x-auto ${!loading && filtered.length > 0 ? "hidden md:block" : ""}`}>
          <div className="min-w-[860px]">
          <div className="grid grid-cols-[90px_1.4fr_1fr_120px_90px_120px] whitespace-nowrap px-3 py-1.5 bg-[#FAFBFC] text-[11px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">
            <span>Kode</span><span>Nama / Jenis</span><span>NPWP / Kontak</span><span>Kota / Lead</span><span>Status</span><span className="text-right">Aksi</span>
          </div>
          {loading ? (
            <div className="py-10 text-center text-[12px] text-[#6B6B73]">Memuat supplier...</div>
          ) : filtered.length === 0 ? (
            <div className="py-12 text-center text-[12px] text-[#6B6B73]">
              <Truck className="mx-auto mb-2 text-gray-300" size={28} />
              <p>{search ? "Tidak ada supplier cocok." : "Belum ada supplier. Buat supplier pertama."}</p>
            </div>
          ) : (
            <div className="divide-y divide-[#EFF0F2]">
              {filtered.map((s) => (
                <div key={s.id} data-testid={`supplier-row-${s.id}`}
                  className="grid grid-cols-[90px_1.4fr_1fr_120px_90px_120px] items-center px-3 py-2.5 hover:bg-[#FAFBFC]">
                  <span className="text-[11.5px] font-bold text-[#0058CC]">{s.code}
                    <span data-testid={`supplier-kode-singkat-${s.id}`} className="block font-mono text-[10.5px] font-semibold text-[#6B6B73]" title={alasanKunci(s.kode_singkat_kunci) || undefined}>
                      {s.kode_singkat || "—"}{alasanKunci(s.kode_singkat_kunci) && <Lock size={9} className="ml-0.5 inline text-[#8C4A00]" aria-label="terkunci" />}
                    </span>
                  </span>
                  <div className="min-w-0">
                    <p className="text-[12px] font-semibold truncate">{s.name}</p>
                    <p className="text-[11px] text-[#6B6B73] truncate flex items-center gap-1">
                      <EntityBadge entityId={s.entity_id} />
                      {/* E7.2/E7.7 — badan usaha grup memang MUNCUL di daftar pemasok
                          (keputusan pemilik), jadi harus jelas bedanya dari pemasok luar. */}
                      <GroupEntityBadge partner={s} />
                      {s.origin_type === "import" && (
                        <span data-testid={`supplier-origin-${s.id}`} className="status-pill pill-muted shrink-0" title={s.country || "Impor"}>
                          <Globe size={9} className="inline" /> Impor
                        </span>
                      )}
                      <span className="truncate">{s.goods_type || "—"}</span>
                    </p>
                  </div>
                  <div className="min-w-0">
                    <p className="text-[11px] tabular-nums truncate">{s.npwp || "—"}</p>
                    <p className="text-[11px] text-[#6B6B73] truncate">{s.pic_name} {s.phone ? `· ${s.phone}` : ""}</p>
                    {bankSummary(s.bank) && (
                      <p className="text-[11px] text-[#0058CC] truncate" data-testid={`supplier-bank-${s.id}`} title={bankSummary(s.bank)}>{bankSummary(s.bank)}</p>
                    )}
                  </div>
                  <div className="min-w-0">
                    <p className="text-[11px] truncate">{s.city || "—"}</p>
                    <p className="text-[11px] text-[#6B6B73] truncate flex items-center gap-1"><Clock size={10} />{s.lead_time_days || 0} hari</p>
                  </div>
                  <StatusPill status={s.status} />
                  {rowActions(s)}
                </div>
              ))}
            </div>
          )}
          </div>
        </div>
        <div className="px-3 py-2 border-t border-[#EFF0F2]">
          <PaginationBar
            testId="supplier-pager" label="supplier"
            page={paged.page} pageSize={paged.pageSize} total={paged.total}
            hasMore={paged.hasMore} loading={paged.loading}
            onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
            exportConfig={{ columns: CSV_COLUMNS, rows: filtered,
              fetchAll: paged.fetchAll, filename: "supplier" }}
          />
        </div>
      </div>

      <ConfirmModal
        open={!!deactivateTarget}
        title={`Nonaktifkan ${deactivateTarget?.name || "Supplier"}`}
        message="Supplier yang dinonaktifkan tidak akan muncul saat membuat PO/PR baru. Anda dapat mengaktifkannya kembali nanti."
        confirmLabel="Nonaktifkan"
        danger
        onConfirm={() => doDeactivate(deactivateTarget)}
        onCancel={() => setDeactivateTarget(null)}
        testId="supplier-deactivate-modal"
      />
    </div>
  );
}

function Field({ label, req, children }) {
  return (
    <div>
      <label className="block text-[11px] font-semibold text-[#6B6B73] mb-1">
        {label} {req && <span className="req">*</span>}
      </label>
      {children}
    </div>
  );
}
