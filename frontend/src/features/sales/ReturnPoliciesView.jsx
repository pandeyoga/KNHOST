/**
 * ReturnPoliciesView (R0) — Pengaturan › Penjualan › Kebijakan Retur.
 * Kebijakan retur jual per cakupan (semua transaksi / kategori / pelanggan). Koleksi `sales_return_policies` (`srp_`),
 * endpoint `/api/sales-return-policies`.
 *
 * G7-L6 — daftar kebijakan di atas; contoh hitung potongan (dulu enam isian terbuka di atas daftar) dibuka lewat tombol;
 * batas retur umum di bawah daftar. Klik baris membuka rinciannya. Izin tulis tetap `sales_return.policy`.
 */
import { useEffect, useMemo, useState } from "react";
import { Calculator, Pencil, Plus, Power, ShieldCheck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ConfirmModal from "../../components/ConfirmModal";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import DecimalInput from "../../components/DecimalInput";
import useListSearch from "../../hooks/useListSearch";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";
import Rincian from "../settings/Rincian";
import ReturnGeneralLimits from "./ReturnGeneralLimits";   // KF-T2 — pengganti panel "Asumsi retur" (PUT /api/settings)
import CutlossSimulator from "./CutlossSimulator";
import PelangganSelect, { pelangganPerId } from "../crm/picker/PelangganSelect";
import { parseDecimal } from "../../utils/decimalInput";

const RETURN_TYPES = [
  { value: "retur", label: "Retur" }, { value: "bs", label: "Barang sisa" },
  { value: "penggantian", label: "Penggantian" }, { value: "komplain", label: "Komplain" },
  { value: "garansi", label: "Garansi" },
];
const OUTCOMES = [
  { value: "refund", label: "Pengembalian dana tunai" }, { value: "store_credit", label: "Saldo pelanggan" },
  { value: "nego", label: "Nego (diskon)" }, { value: "reject", label: "Tolak" },
];
const EMPTY = {
  name: "", scope: "global", scope_ref: "", window_days: 30,
  allowed_return_types: RETURN_TYPES.map((t) => t.value),
  allowed_outcomes: OUTCOMES.map((o) => o.value),
  restocking_fee_pct: 0, require_inspection: true, enforce_window: false,
  link_to_supplier_window: false, condition_requirements: "", notes: "",
};

const CAKUPAN = { global: "Semua transaksi", category: "Kategori", customer: "Pelanggan" };
const TONE_CAKUPAN = { global: "success", category: "info", customer: "special" };
const namaDari = (daftar, nilai) => daftar.filter((x) => (nilai || []).includes(x.value)).map((x) => x.label).join(", ") || "Tidak ada";

/** "Semua transaksi" · "Kategori Katun" · "Pelanggan Toko Maju" (dulu id pelanggan tampil mentah). */
export function berlakuUntuk(p, customers = []) {
  if (p.scope === "customer") return customers.find((c) => c.id === p.scope_ref)?.name || "Pelanggan tertentu";
  return p.scope === "category" ? p.scope_ref || "Kategori" : CAKUPAN.global;
}

export default function ReturnPoliciesView({ currentUser, selectedEntity, entities = [] }) {
  const [rows, setRows] = useState([]);
  const [cats, setCats] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [cakupan, setCakupan] = useState("");
  const [buka, setBuka] = useState(null);        // kebijakan yang rinciannya terbuka
  const [hitung, setHitung] = useState(false);   // jendela "Coba hitung potongan"
  const [formErr, setFormErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [delTarget, setDelTarget] = useState(null);
  // Audit UI 24 Okt (037) — jendela default kebijakan baru = batas umum pelanggan di panel atas
  // (dulu form selalu 30 hari sementara panel menyatakan 21 hari).
  const [defaultWindow, setDefaultWindow] = useState(30);

  const canManage = can(currentUser?.permissions, "sales_return", "policy");   // keputusan owner 2026-10-21 — /sales-return-policies

  useEffect(() => { load(); loadMeta(); }, []); // eslint-disable-line

  async function load() {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/sales-return-policies`);
      setRows(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat kebijakan retur."));
    } finally { setLoading(false); }
  }
  async function loadMeta() {
    const [c, st] = await Promise.all([
      axios.get(`${API}/product-categories`).catch(() => ({ data: [] })),
      axios.get(`${API}/settings/effective`).catch(() => ({ data: {} })),
    ]);
    const win = parseInt(st.data?.returns?.customer_window_days, 10);
    if (win > 0) setDefaultWindow(win);
    setCats(Array.isArray(c.data) ? c.data : []);
  }

  const scopeRefOptions = useMemo(() => {
    if (form.scope === "category") {
      return [{ value: "", label: "Pilih kategori" },
        ...cats.map((c) => ({ value: c.name || c.id, label: c.name || c.id }))];
    }
    return [];
  }, [form.scope, cats]);

  // G5-D — nama pelanggan pada kebijakan ditanyakan per id (dulu dicari di 500 pelanggan pertama).
  const idPelanggan = rows.filter((p) => p.scope === "customer").map((p) => p.scope_ref).filter(Boolean).sort().join(",");
  useEffect(() => {
    if (!idPelanggan) return;
    pelangganPerId(idPelanggan.split(",")).then(setCustomers).catch(() => setCustomers([]));
  }, [idPelanggan]);

  function openCreate() { setFormErr(""); setEditId(null); setForm({ ...EMPTY, window_days: defaultWindow }); setShowForm(true); }
  function openEdit(p) {
    setFormErr(""); setBuka(null); setEditId(p.id);
    setForm({ ...EMPTY, ...p, window_days: p.window_days ?? defaultWindow });
    setShowForm(true);
  }

  const toggle = (field, val) => setForm((f) => {
    const cur = Array.isArray(f[field]) ? f[field] : [];
    return { ...f, [field]: cur.includes(val) ? cur.filter((x) => x !== val) : [...cur, val] };
  });

  async function submit() {
    if (!form.name.trim()) { setFormErr("Nama kebijakan wajib diisi."); return; }
    if ((form.scope === "category" || form.scope === "customer") && !form.scope_ref) {
      setFormErr("Pilih dulu kategori atau pelanggannya."); return;
    }
    const payload = {
      ...form,
      window_days: parseInt(form.window_days, 10) || 0,
      restocking_fee_pct: parseDecimal(form.restocking_fee_pct) || 0,
    };
    setBusy(true); setFormErr("");
    try {
      if (editId) {
        await axios.patch(`${API}/sales-return-policies/${editId}`, { data: payload });
        setNotice(`Kebijakan "${form.name}" diperbarui.`);
      } else {
        await axios.post(`${API}/sales-return-policies`, payload);
        setNotice(`Kebijakan "${form.name}" dibuat.`);
      }
      setShowForm(false); setEditId(null); setForm(EMPTY); await load();
    } catch (e) {
      setFormErr(apiErrorText(e, "Gagal menyimpan kebijakan."));
    } finally { setBusy(false); }
  }

  async function doDelete(p) {
    return tutupBilaBerhasil(() => axios.delete(`${API}/sales-return-policies/${p.id}`), () => {
      setNotice(`Kebijakan "${p.name}" dinonaktifkan.`); setDelTarget(null); load();
    }, "Gagal menonaktifkan.");
  }

  const tersaring = useMemo(() => (cakupan ? rows.filter((p) => p.scope === cakupan) : rows), [rows, cakupan]);
  const srch = useListSearch(tersaring, (p) => `${p.name} ${berlakuUntuk(p, customers)} ${p.notes || ""}`, { testId: "policy" });
  const saringanAktif = !!(srch.q.trim() || cakupan);
  const lepasSaringan = () => { srch.setQ(""); setCakupan(""); };
  const tombol = (p, di = "") => (canManage ? (
    <>
      <Button kecil={!di} icon={Pencil} testId={`edit-policy-${p.id}${di}`} onClick={() => openEdit(p)}>Ubah</Button>
      <Button jenis={di ? "bahaya" : "teks"} kecil={!di} icon={Power} testId={`delete-policy-${p.id}${di}`}
        onClick={() => { setBuka(null); setDelTarget(p); }}>Nonaktifkan</Button>
    </>
  ) : null);
  const kolom = [
    { key: "name", header: "Kebijakan", mobile: "title", render: (p) => <span className="font-semibold">{p.name}</span> },
    { key: "scope", header: "Berlaku untuk", mobile: "subtitle", render: (p) => berlakuUntuk(p, customers) },
    { key: "window_days", header: "Batas waktu", align: "right", mobile: "amount", render: (p) => `${p.window_days ?? 0} hari` },
    { key: "enforce_window", header: "Lewat batas", mobile: "field",
      render: (p) => (p.enforce_window ? "Ditolak" : "Diperingatkan") },
    { key: "require_inspection", header: "Pemeriksaan", mobile: "badge",
      render: (p) => <StatusBadge tone={p.require_inspection ? "info" : "neutral"} label={p.require_inspection ? "Wajib diperiksa" : "Boleh dilewati"} /> },
    { key: "restocking_fee_pct", header: "Biaya restok", align: "right", mobile: "field",
      render: (p) => `${Number(p.restocking_fee_pct || 0).toLocaleString("id-ID")}%` },
  ];

  return (
    <div data-testid="return-policies-view">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="policy-notice" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="policy-error" />
      <ListToolbar testId="policy-bilah" count={loading ? "" : `${srch.shown.length} kebijakan`}
        actions={(
          <>
            <Button icon={Calculator} testId="cutloss-open" onClick={() => setHitung(true)}>Coba hitung potongan</Button>
            {canManage && <Button jenis="utama" icon={Plus} testId="create-policy-button" onClick={openCreate}>Buat kebijakan</Button>}
          </>
        )}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari kebijakan" testId="policy-search" />
        <FilterSelect testId="policy-scope-filter" ariaLabel="Berlaku untuk" value={cakupan} onChange={setCakupan}
          options={[{ key: "", label: "Semua cakupan" }, ...Object.entries(CAKUPAN).map(([key, label]) => ({ key, label }))]} />
      </ListToolbar>
      <ResponsiveTable testId="policy" rows={srch.pageRows} rowKey="id" columns={kolom} loading={loading} what="kebijakan"
        rowTestId={(p) => `policy-row-${p.id}`} onRowClick={setBuka} activeKey={buka?.id} actions={canManage ? (p) => tombol(p) : undefined}
        filtered={saringanAktif} onReset={lepasSaringan} footer={srch.pager}
        empty={saringanAktif ? null : "Belum ada kebijakan retur. Selama kosong, semua retur memakai batas umum di bawah."} />
      <ReturnGeneralLimits selectedEntity={selectedEntity} entities={entities} />

      <DetailPopup open={hitung} onClose={() => setHitung(false)} title="Coba hitung potongan" testId="cutloss-jendela"
        subtitle="Contoh saja, tidak ada yang disimpan" maxWidth="max-w-2xl">
        <CutlossSimulator />
      </DetailPopup>
      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.name || ""} testId="policy-rincian"
        badges={buka ? <StatusBadge tone={TONE_CAKUPAN[buka.scope]} label={CAKUPAN[buka.scope] || buka.scope} testId={`policy-scope-${buka.scope}`} /> : null}
        maxWidth="max-w-xl" footer={buka && canManage ? tombol(buka, "-rincian") : null}>
        {buka ? (
          <Rincian isi={[
            ["Berlaku untuk", berlakuUntuk(buka, customers)],
            ["Batas waktu", `${buka.window_days ?? 0} hari sejak diterima toko`],
            ["Lewat batas waktu", buka.enforce_window ? "Retur ditolak" : "Hanya diperingatkan"],
            ["Batas pemasok", buka.link_to_supplier_window ? "Disamakan dengan batas retur pemasok" : "Tidak disamakan"],
            ["Pemeriksaan barang", buka.require_inspection ? "Wajib" : "Boleh dilewati"],
            ["Biaya restok", `${Number(buka.restocking_fee_pct || 0).toLocaleString("id-ID")}%`],
            ["Jenis retur", namaDari(RETURN_TYPES, buka.allowed_return_types)],
            ["Penyelesaian", namaDari(OUTCOMES, buka.allowed_outcomes)],
            ["Syarat kondisi barang", buka.condition_requirements || "Tidak ditulis"],
            ["Catatan", buka.notes || "Tidak ada"],
          ]} />
        ) : null}
      </DetailPopup>

      <FormModal
        open={showForm && canManage}
        onClose={() => { setShowForm(false); setEditId(null); }}
        title={editId ? "Ubah kebijakan retur" : "Kebijakan retur baru"}
        icon={ShieldCheck}
        size="lg"
        testId="policy-form"
        onSubmit={submit}
        submitLabel={editId ? "Simpan perubahan" : "Buat kebijakan"}
        submitTestId="submit-policy-button"
        cancelTestId="cancel-policy-button"
        error={formErr}
        busy={busy}
      >
        <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Nama kebijakan" req>
                <input data-testid="policy-name-input" value={form.name} className="field"
                  onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="mis. Retur Standar 30 Hari" />
              </Field>
              <Field label="Berlaku untuk">
                <KNSelect data-testid="policy-scope-select" value={form.scope} className="field"
                  onValueChange={(v) => setForm({ ...form, scope: v, scope_ref: "" })}
                  options={[{ value: "global", label: "Semua transaksi" },
                    { value: "category", label: "Satu kategori" }, { value: "customer", label: "Satu pelanggan" }]} />
              </Field>
              {form.scope !== "global" && (
                <Field label={form.scope === "category" ? "Kategori" : "Pelanggan"} req>
                  {form.scope === "customer" ? (
                    <PelangganSelect testId="policy-scoperef-customer" value={form.scope_ref} label="Pilih pelanggan" wajib
                      onSelect={(c) => setForm({ ...form, scope_ref: c.id })} />
                  ) : (
                    <KNSelect data-testid="policy-scoperef-select" value={form.scope_ref} className="field"
                      onValueChange={(v) => setForm({ ...form, scope_ref: v })}
                      placeholder="Pilih..." options={scopeRefOptions} />
                  )}
                </Field>
              )}
              <Field label="Batas waktu retur (hari)">
                <input data-testid="policy-window-input" type="number" min="0" className="field"
                  value={form.window_days} onChange={(e) => setForm({ ...form, window_days: e.target.value })} placeholder={String(defaultWindow)} />
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="policy-window-hint">Batas umum saat ini {defaultWindow} hari sejak diterima toko.</p>
              </Field>
              <Field label="Biaya restok (%)">
                <DecimalInput data-testid="policy-restocking-input" min="0" max="100" className="field tabular-nums"
                  value={form.restocking_fee_pct} onChange={(v) => setForm({ ...form, restocking_fee_pct: v })} placeholder="0" />
              </Field>
            </div>

            <div>
              <span className="form-label mb-1.5 block">Jenis retur yang boleh</span>
              <div className="flex flex-wrap gap-3">
                {RETURN_TYPES.map((t) => (
                  <label key={t.value} className="flex min-h-[32px] cursor-pointer items-center gap-2 text-fs-13">
                    <input type="checkbox" data-testid={`policy-type-${t.value}`}
                      checked={form.allowed_return_types.includes(t.value)} onChange={() => toggle("allowed_return_types", t.value)} />
                    {t.label}
                  </label>
                ))}
              </div>
            </div>
            <div>
              <span className="form-label mb-1.5 block">Penyelesaian yang boleh</span>
              <div className="flex flex-wrap gap-3">
                {OUTCOMES.map((o) => (
                  <label key={o.value} className="flex min-h-[32px] cursor-pointer items-center gap-2 text-fs-13">
                    <input type="checkbox" data-testid={`policy-outcome-${o.value}`}
                      checked={form.allowed_outcomes.includes(o.value)} onChange={() => toggle("allowed_outcomes", o.value)} />
                    {o.label}
                  </label>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap gap-4 pt-1">
              <label className="flex min-h-[32px] cursor-pointer items-center gap-2 text-fs-13">
                <input type="checkbox" data-testid="policy-require-inspection"
                  checked={form.require_inspection} onChange={(e) => setForm({ ...form, require_inspection: e.target.checked })} />
                Barang wajib diperiksa
              </label>
              <label className="flex min-h-[32px] cursor-pointer items-center gap-2 text-fs-13">
                <input type="checkbox" data-testid="policy-enforce-window"
                  checked={form.enforce_window} onChange={(e) => setForm({ ...form, enforce_window: e.target.checked })} />
                Tolak bila lewat batas waktu (bukan hanya peringatan)
              </label>
              <label className="flex min-h-[32px] cursor-pointer items-center gap-2 text-fs-13">
                <input type="checkbox" data-testid="policy-link-supplier"
                  checked={form.link_to_supplier_window} onChange={(e) => setForm({ ...form, link_to_supplier_window: e.target.checked })} />
                Samakan batas waktu dengan batas retur pemasok
              </label>
            </div>

            <Field label="Syarat kondisi barang">
              <input data-testid="policy-condition-input" className="field" value={form.condition_requirements}
                onChange={(e) => setForm({ ...form, condition_requirements: e.target.value })} placeholder="mis. kondisi asli, sertakan bukti foto" />
            </Field>
            <Field label="Catatan">
              <textarea data-testid="policy-notes-input" className="field" rows="2" value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="mis. disepakati bersama tim penjualan" />
            </Field>
        </div>
      </FormModal>

      <ConfirmModal
        open={!!delTarget}
        title={`Nonaktifkan "${delTarget?.name || "Kebijakan"}"?`}
        message="Retur baru tidak lagi memakai kebijakan ini dan kembali ke kebijakan yang lebih umum. Retur yang sudah ada tidak berubah."
        confirmLabel="Nonaktifkan" danger
        onConfirm={() => doDelete(delTarget)} onCancel={() => setDelTarget(null)}
        testId="policy-delete-modal"
      />
    </div>
  );
}

function Field({ label, req, children }) {
  return (
    <div>
      <span className="form-label mb-1 block">{label} {req && <span className="text-kn-danger-text">*</span>}</span>
      {children}
    </div>
  );
}
