/**
 * ColorLibraryView (M0) — Pustaka Warna (master warna Pantone-style, SHARED).
 * CRUD penuh: cari, filter family/sistem/status, tambah/edit/nonaktifkan warna.
 * Dipakai lintas menu via PantoneFinder. Sumber: /api/color-library.
 * Akses: mengikuti izin `color.*` (admin/manager penuh; MD tambah+ubah; sales tambah).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Ban, History, Layers, Pencil, Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import usePagedRows from "../../hooks/usePagedRows";
import KNSelect from "../../components/KNSelect";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { openRnd } from "../rnd/rndDeepLink";
import LabdipHistoryModal from "../rnd/LabdipHistoryModal";   // MD-06 — riwayat labdip per warna
import SampleFormModal from "../rnd/SampleFormModal";
import { useEntityScope } from "../../context/EntityScopeContext";
import ColorLinksModal from "./ColorLinksModal";
import SupplierColorsTab from "./SupplierColorsTab";
import CustomerColorsTab from "./CustomerColorsTab";
import CocokkanWarnaTab from "./CocokkanWarnaTab";   // G5-B (S16)
import { askConfirm } from "@/services/confirmService";
import { can } from "../../config/roles";
import PelangganSelect from "../crm/picker/PelangganSelect";

const SYSTEMS = [
  { value: "KN", label: "KN (Internal)" },
  { value: "TCX", label: "TCX" }, { value: "TPX", label: "TPX" },
  { value: "C", label: "Coated (C)" }, { value: "U", label: "Uncoated (U)" },
];
const STATUS_OPTS = [
  { value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }, { value: "all", label: "Semua" },
];

export default function ColorLibraryView({ currentUser }) {
  // Tombol mengikuti izin server (color.create/update/delete), bukan daftar peran tetap — MD boleh tambah & ubah.
  const perms = currentUser?.permissions;
  const canCreate = can(perms, "color", "create");
  const canEdit = can(perms, "color", "update");
  const canDelete = can(perms, "color", "delete");

  const [colors, setColors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [family, setFamily] = useState("");
  const [system, setSystem] = useState("");
  const [status, setStatus] = useState("active");
  const [modal, setModal] = useState(null); // {mode, color}
  const [history, setHistory] = useState(null); // MD-06 — {colorId, label}
  const [variants, setVariants] = useState(null); // {colorId, supplierId} → modal keterkaitan
  const [tab, setTab] = useState("internal"); // internal | customer | supplier | cocok
  const [belumCocok, setBelumCocok] = useState(null);   // jumlah nama warna tanpa padanan; terisi sesudah tabnya dibuka
  const [reloadKey, setReloadKey] = useState(0);
  // UAT 24 Okt (audit UI tahap 2) — G2-12: "Buat Labdip" membuka pop-up Sample Labdip DI LAYAR INI dengan warna
  // terisi (dulu pindah ke halaman R&D dan membuka pop-up permintaan sample).
  const [labdipColor, setLabdipColor] = useState(null);   // warna sumber labdip
  const [notice, setNotice] = useState(null);             // {text, sampleId}
  const { selectedEntity } = useEntityScope();

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      // Muat SEMUA status sekali, saring di klien — supaya hitungan tab Aktif/Nonaktif/Semua
      // selalu benar (sebelumnya hanya status terpilih yang dimuat → "Semua 0" padahal "Aktif 109").
      const res = await axios.get(`${API}/color-library`, { params: { status: "all" } });
      setColors(Array.isArray(res.data) ? res.data : []);
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pustaka warna."));
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  // Warna milik pelanggan / hanya dipakai produk eksklusif → tab "Warna Pelanggan", bukan Warna Internal.
  const allInternal = useMemo(() => colors.filter((c) => !c.is_customer_color), [colors]);
  const internal = useMemo(
    () => (status === "all" ? allInternal : allInternal.filter((c) => c.status === status)), [allInternal, status]);
  const activeColors = useMemo(() => colors.filter((c) => c.status === "active"), [colors]);
  const activeInternalCount = activeColors.filter((c) => !c.is_customer_color).length;
  const customerCount = activeColors.length - activeInternalCount;
  const families = useMemo(
    () => [...new Set(internal.map((c) => c.family).filter(Boolean))].sort(), [internal]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    return internal.filter((c) => {
      if (family && c.family !== family) return false;
      if (system && c.system !== system) return false;
      if (s && !`${c.code}${c.name}${c.factory_name || ""}${c.family}`.toLowerCase().includes(s)) return false;
      return true;
    });
  }, [internal, q, family, system]);
  const { pageRows: pagedColors, pager: colorPager } = usePagedRows(filtered, { pageSize: 24, testId: "color-library-pager" });

  const deactivate = async (c) => {
    const ok = await askConfirm({
      title: `Nonaktifkan warna ${c.code}, ${c.name}?`,
      message: "Warna ini tidak lagi muncul di pilihan warna produk baru.",
      confirmLabel: "Nonaktifkan",
      danger: true,
      testId: "color-deactivate-confirm",
    });
    if (!ok) return;
    try { await axios.delete(`${API}/color-library/${c.id}`); load(); }
    catch (e) { setError(apiErrorText(e, "Gagal menonaktifkan warna.")); }
  };

  const jumlahStatus = (v) => (v === "all" ? allInternal.length : allInternal.filter((c) => c.status === v).length);
  const TAB = [
    { key: "internal", label: "Warna internal", count: activeInternalCount },
    { key: "customer", label: "Warna pelanggan", count: customerCount },
    { key: "supplier", label: "Warna pemasok", count: activeColors.reduce((n, c) => n + (c.supplier_variants || []).length, 0) },
    { key: "cocok", label: "Belum dicocokkan", count: belumCocok ?? undefined },
  ];
  const KETERANGAN = { internal: "Warna acuan untuk barang dan labdip.", customer: "Warna milik pelanggan dan warna barang khusus, dipisah per pelanggan.",
    supplier: "Nama dan kode warna versi tiap pemasok, dari labdip yang disetujui.", cocok: "Nama warna di barang yang belum punya warna. Pilih padanannya supaya titik warnanya tampil." };

  return (
    <div data-testid="color-library-view" className="space-y-4">
      <div className="space-y-2">
        <FilterChips testId="color-subtabs" chipTestId={(k) => `color-subtab-${k}`} value={tab} onChange={setTab} ariaLabel="Kelompok warna" options={TAB} />
        <p className="text-fs-13 text-kn-text-2">{KETERANGAN[tab]}</p>
      </div>
      <div>
        {tab === "cocok" ? <CocokkanWarnaTab bolehUbah={canEdit} onRingkas={(r) => setBelumCocok(r.belum)} />
          : tab === "supplier" ? <SupplierColorsTab onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} />
          : tab === "customer" ? <CustomerColorsTab reloadKey={reloadKey} canApprove={can(perms, "color", "approve")} onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} /> : (<>
        <ListToolbar testId="color-toolbar" className="mb-3" count={loading ? "" : `${filtered.length} warna, ${families.length} keluarga warna`}
          actions={canCreate && <Button jenis="utama" icon={Plus} testId="color-create-btn" onClick={() => setModal({ mode: "create" })}>Tambah warna</Button>}>
          <SearchInput value={q} onChange={setQ} placeholder="Cari kode atau nama warna" testId="color-search" />
          <FilterSelect testId="color-family-filter" ariaLabel="Keluarga warna" value={family} onChange={(v) => setFamily(v || "")} options={[{ key: "", label: "Semua keluarga warna" }, ...families.map((f) => ({ key: f, label: f }))]} />
          <FilterSelect testId="color-system-filter" ariaLabel="Sistem warna" value={system} onChange={(v) => setSystem(v || "")} options={[{ key: "", label: "Semua sistem" }, ...SYSTEMS.map((x) => ({ key: x.value, label: x.label }))]} />
          <FilterSelect testId="color-status-filter" ariaLabel="Keadaan" value={status} onChange={(v) => setStatus(v || "active")} options={STATUS_OPTS.map((x) => ({ key: x.value, label: x.label, count: jumlahStatus(x.value) }))} />
        </ListToolbar>
        <div>
          <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="color-error" />
          {notice && (
            <div className="notice-bar success mb-2 flex flex-wrap items-center gap-2 text-fs-12" data-testid="color-labdip-notice">
              <span>{notice.text}</span>
              {notice.sampleId && (
                <button type="button" className="link-button" data-testid="color-labdip-open"
                  onClick={() => openRnd({ view: "rnd-samples", sampleId: notice.sampleId })}>Buka di R&D</button>
              )}
              <Button jenis="teks" kecil className="ml-auto" onClick={() => setNotice(null)}>Tutup</Button>
            </div>
          )}
          {loading || filtered.length === 0 ? (
            <EmptyState kind={loading ? "loading" : (q || family || system || status !== "active") ? "filtered" : "empty"} what="warna" testId="color-empty"
              onReset={() => { setQ(""); setFamily(""); setSystem(""); setStatus("active"); }} />
          ) : (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
              {filtered.length > 24 && <div className="col-span-full">{colorPager}</div>}
              {pagedColors.map((c) => (
                <div key={c.id} data-testid={`color-card-${c.id}`} className={`group relative overflow-hidden rounded-lg border ${c.status === "inactive" ? "border-dashed border-kn-divider opacity-60" : "border-kn-divider"} bg-white`}>
                  <div className="h-14 w-full" style={{ backgroundColor: c.hex }} />
                  {Number(c.labdip_overdue_count) > 0 && (
                    <button type="button" data-testid={`color-labdip-overdue-${c.id}`}
                      title={`${c.labdip_overdue_count} putaran labdip lewat tanggal butuh. Tekan untuk riwayatnya`}
                      onClick={() => setHistory({ colorId: c.id, label: `warna ${c.code}, ${c.name}` })}
                      className="absolute left-1.5 top-1.5 flex items-center gap-1 rounded bg-kn-danger px-1.5 py-0.5 text-fs-12 font-bold text-white shadow">
                      <AlertTriangle size={10} /> Labdip terlambat {c.labdip_overdue_count}
                    </button>
                  )}
                  <div className="p-2">
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-fs-12 font-bold text-kn-text">{c.code}</span>
                      <span className="shrink-0 rounded bg-kn-neutral-soft px-1 text-fs-12 font-bold text-kn-text-2">{c.system}</span>
                    </div>
                    <p className="truncate text-fs-12 text-kn-text-2">{c.name}</p>
                    {(c.pantone_code || (c.source || {}).kind === "labdip") && (
                      <p className="truncate text-fs-12 text-kn-text-2" data-testid={`color-pantone-${c.id}`}>
                        {c.pantone_code ? `Pantone ${c.pantone_code}` : ""}{(c.source || {}).kind === "labdip" ? `${c.pantone_code ? ", " : ""}dari labdip ${c.source.sample_number || ""}` : ""}
                      </p>
                    )}
                    {c.factory_name && (
                      <p className="truncate text-fs-12 text-kn-text-2" data-testid={`color-factory-name-${c.id}`} title="Nama versi pabrik">Di pabrik: {c.factory_name}</p>
                    )}
                    <button type="button" data-testid={`color-variants-${c.id}`} onClick={() => setVariants({ colorId: c.id, supplierId: "" })}
                      title="Kaitan warna ini dengan versi pemasok dan barang"
                      className={`mt-0.5 inline-flex max-w-full items-center gap-1 rounded px-1.5 py-px max-sm:min-h-[44px] text-fs-12 font-semibold ${(c.supplier_variants || []).length ? "bg-kn-action-soft text-kn-action hover:bg-kn-action-soft" : "bg-kn-neutral-soft text-kn-text-2 hover:bg-kn-neutral-soft"}`}>
                      <Layers size={10} className="shrink-0" /> <span className="truncate">{(c.supplier_variants || []).length} versi pemasok</span>
                    </button>
                    <p className="mt-0.5 flex items-center justify-between gap-1 text-fs-12 text-kn-text-2">
                      <span className="truncate">{c.family || "Tanpa keluarga"}</span>
                      <span>{c.hex}</span>
                    </p>
                    <div className="mt-2 flex items-center justify-between gap-1">
                      {canCreate && c.status !== "inactive" ? <Button kecil testId={`color-labdip-${c.id}`} onClick={() => setLabdipColor(c)}>Buat labdip</Button> : <span />}
                      <RowMenu label={`Aksi lain ${c.code}`} testId={`color-menu-${c.id}`} items={[
                        canCreate && c.status !== "inactive" && { key: "riwayat", label: "Riwayat labdip", icon: History, testId: `color-history-${c.id}`, onClick: () => setHistory({ colorId: c.id, label: `warna ${c.code}, ${c.name}` }) },
                        canEdit && { key: "ubah", label: "Ubah warna", icon: Pencil, testId: `color-edit-${c.id}`, onClick: () => setModal({ mode: "edit", color: c }) },
                        canDelete && c.status === "active" && { key: "nonaktif", label: "Nonaktifkan", icon: Ban, bahaya: true, testId: `color-delete-${c.id}`, onClick: () => deactivate(c) },
                      ]} />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
        </>)}
      </div>

      {modal && (
        <ColorModal mode={modal.mode} color={modal.color} onClose={() => setModal(null)}
          onSaved={() => { notifySuccess(modal.mode === "edit" ? "Warna diperbarui" : "Warna ditambahkan"); setModal(null); load(); }} />
      )}
      {history && (
        <LabdipHistoryModal colorId={history.colorId} label={history.label} onClose={() => setHistory(null)} />
      )}
      {variants && <ColorLinksModal colorId={variants.colorId} focusSupplierId={variants.supplierId} onClose={() => setVariants(null)} />}
      {labdipColor && (
        <SampleFormModal selectedEntity={selectedEntity} lockType="labdip"
          prefill={{ color_id: labdipColor.id, sample_type: "labdip", source_label: `warna ${labdipColor.code}, ${labdipColor.name}` }}
          onClose={() => setLabdipColor(null)}
          onSaved={(created) => {
            setNotice({ text: `Permintaan labdip ${created?.number || ""} untuk warna ${labdipColor.code} dibuat.`, sampleId: created?.id || "" });
            setLabdipColor(null); load();
          }} />
      )}
    </div>
  );
}

function ColorModal({ mode, color, onClose, onSaved }) {
  const [form, setForm] = useState({
    code: color?.code || "", name: color?.name || "", factory_name: color?.factory_name || "", hex: color?.hex || "#",
    system: color?.system || "KN", family: color?.family || "", status: color?.status || "active",
    pantone_code: color?.pantone_code || "",
    exclusive_customer_id: color?.exclusive_customer_id || "",
  });
  const [saving, setSaving] = useState(false);
  const [galat, setGalat] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const hexValid = /^#[0-9a-fA-F]{6}$/.test(form.hex);

  const save = async () => {
    if (mode === "create" && !form.code.trim()) { setGalat("Kode warna wajib diisi."); return; }
    if (!hexValid) { setGalat("Kode hex belum benar, contohnya #1A2B3C."); return; }
    setSaving(true); setGalat("");
    try {
      if (mode === "edit") {
        await axios.patch(`${API}/color-library/${color.id}`, {
          name: form.name, factory_name: form.factory_name, hex: form.hex, system: form.system, family: form.family, status: form.status,
          exclusive_customer_id: form.exclusive_customer_id, pantone_code: form.pantone_code,
        });
      } else {
        await axios.post(`${API}/color-library`, form);
      }
      onSaved();
    } catch (e) {
      setGalat(apiErrorText(e, "Gagal menyimpan warna."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} title={mode === "edit" ? `Ubah warna ${color.code}` : "Tambah warna"} testId="color-modal" size="sm" busy={saving} error={galat}
      footer={({ tutup }) => (<><Button onClick={tutup} disabled={saving}>Batal</Button><Button jenis="utama" testId="color-form-save" sibuk={saving} onClick={save}>Simpan</Button></>)}>
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <div className="h-16 w-16 shrink-0 rounded-lg border border-kn-divider" style={{ backgroundColor: hexValid ? form.hex : "#F5F5F7" }} />
            <div className="flex-1 space-y-2">
              <Field label="Kode warna *">
                <input data-testid="color-form-code" className="field" placeholder="KN-BLU-01" value={form.code} onChange={set("code")} disabled={mode === "edit"} autoFocus={mode === "create"} />
              </Field>
              <Field label="Nama warna *">
                <input data-testid="color-form-name" className="field" placeholder="Biru Indigo" value={form.name} onChange={set("name")} />
              </Field>
              <Field label="Nama versi pabrik">
                <input data-testid="color-form-factory-name" className="field" placeholder="mis. Navy 19-4028" value={form.factory_name} onChange={set("factory_name")} />
              </Field>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Hex *">
              <div className="flex items-center gap-1.5">
                <input type="color" data-testid="color-form-hex-picker" className="h-9 w-10 shrink-0 cursor-pointer rounded border border-kn-divider" value={hexValid ? form.hex : "#888888"} onChange={(e) => setForm({ ...form, hex: e.target.value })} />
                <input data-testid="color-form-hex" className="field" placeholder="#RRGGBB" value={form.hex} onChange={set("hex")} />
              </div>
            </Field>
            <Field label="Sistem">
              <KNSelect data-testid="color-form-system" className="field" value={form.system} onValueChange={(v) => setForm({ ...form, system: v })} options={SYSTEMS} />
            </Field>
            <Field label="Keluarga warna">
              <input data-testid="color-form-family" className="field" placeholder="Biru / Merah / …" value={form.family} onChange={set("family")} />
            </Field>
            {/* UAT 24 Okt (P3.5) — kode Pantone eksplisit, wajib jelas untuk labdip ke supplier. */}
            <Field label="Kode Pantone">
              <input data-testid="color-form-pantone" className="field" placeholder="19-4052 TCX atau 186 C" value={form.pantone_code}
                onChange={(e) => setForm({ ...form, pantone_code: e.target.value.toUpperCase() })} />
            </Field>
            <Field label="Khusus milik pelanggan" wadah="div">
              <PelangganSelect testId="color-form-customer" value={form.exclusive_customer_id} label="Warna internal, untuk umum"
                onSelect={(c) => setForm({ ...form, exclusive_customer_id: c?.id || "" })} />
            </Field>
            {mode === "edit" && (
              <Field label="Status">
                <KNSelect data-testid="color-form-status" className="field" value={form.status} onValueChange={(v) => setForm({ ...form, status: v })} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} />
              </Field>
            )}
          </div>
        </div>
    </FormModal>
  );
}

function Field({ label, children, wadah: Wadah = "label" }) {   // wadah="div" untuk pemilih yang berisi tombol
  return (
    <Wadah className="block">
      <span className="field-label">{label}</span>
      {children}
    </Wadah>
  );
}
