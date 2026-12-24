/**
 * ColorLibraryView (M0) — Pustaka Warna (master warna Pantone-style, SHARED).
 * CRUD penuh: cari, filter family/sistem/status, tambah/edit/nonaktifkan warna.
 * Dipakai lintas menu via PantoneFinder. Sumber: /api/color-library.
 * Akses: mengikuti izin `color.*` (admin/manager penuh; MD tambah+ubah; sales tambah).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Palette, Search, Plus, RefreshCw, Pencil, Ban, X, Save, Layers, History, AlertTriangle, Pipette, Users } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import usePagedRows from "../../hooks/usePagedRows";
import KNSelect from "../../components/KNSelect";
import { OptionTabs } from "../../components/ListControls";
import ErrorNotice from "../../components/ErrorNotice";
import { overlayDismiss } from "@/utils/overlayDismiss";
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
  // terisi (dulu pindah ke halaman R&D dan membuka pop-up berjudul "R&D Produk Baru").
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
      setError(e.response?.data?.detail || "Gagal memuat pustaka warna.");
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
      title: `Nonaktifkan warna "${c.code} · ${c.name}"?`,
      message: "Warna ini tidak lagi muncul di pilihan warna produk baru.",
      confirmLabel: "Nonaktifkan",
      danger: true,
      testId: "color-deactivate-confirm",
    });
    if (!ok) return;
    try { await axios.delete(`${API}/color-library/${c.id}`); load(); }
    catch (e) { setError(e.response?.data?.detail || "Gagal menonaktifkan warna."); }
  };

  const familyOpts = [{ value: "", label: "Semua keluarga warna" }, ...families.map((f) => ({ value: f, label: f }))];

  return (
    <div data-testid="color-library-view">
      <div className="mb-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi testId="color-kpi-total" label="Warna Internal Aktif" value={activeInternalCount} icon={Palette} />
        <Kpi testId="color-kpi-family" label="Keluarga warna" value={families.length} icon={Layers} tone="#6B219A" />
        <Kpi testId="color-kpi-customer" label="Warna Pelanggan" value={customerCount} icon={Users} tone="#B45309" />
        <div className="section-card hidden lg:block">
          <div className="section-body flex items-center gap-3 py-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#EAF2FF]"><Palette size={17} className="text-[#0058CC]" /></div>
            <p className="text-[11px] leading-tight text-[#6B6B73]">Master warna dipakai di <b>Produk</b>, <b>Template Varian</b>, <b>POS</b> & <b>Makloon</b>. Pilih warna via <b>PantoneFinder</b>, bukan teks bebas.</p>
          </div>
        </div>
      </div>

      <div className="section-card">
        <div className="flex flex-wrap items-center gap-1.5 border-b border-[#EFF0F2] px-3 pt-2.5" data-testid="color-subtabs">
          {[["internal", "Warna Internal", Palette, activeInternalCount], ["customer", "Warna Pelanggan", Users, customerCount], ["supplier", "Warna Supplier", Layers, activeColors.reduce((n, c) => n + (c.supplier_variants || []).length, 0)], ["cocok", "Cocokkan Warna", Pipette, belumCocok]].map(([k, label, Icon, n]) => (
            <button key={k} type="button" data-testid={`color-subtab-${k}`} onClick={() => setTab(k)}
              className={`-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-[12px] font-semibold transition-colors ${tab === k ? "border-[#0058CC] text-[#0058CC]" : "border-transparent text-[#6B6B73] hover:text-[#1C1C1E]"}`}>
              <Icon size={13} /> {label} {n !== null && <span className="rounded bg-[#F5F5F7] px-1.5 text-[11px] text-[#6B6B73]">{n}</span>}
            </button>
          ))}
          <p className="ml-auto hidden pb-2 text-[11px] text-[#8E8E93] md:block">
            {tab === "internal" ? "Warna standar KN (Pantone-style) — acuan produk & labdip."
              : tab === "customer" ? "Warna milik pelanggan & warna produk eksklusif — dipisah per pelanggan."
                : tab === "supplier" ? "Nama/kode warna versi tiap supplier — lahir dari labdip ACC, tertaut ke warna internal & produk."
                  : "Nama warna di barang yang belum punya warna. Pilih padanannya supaya titik warnanya tampil."}
          </p>
        </div>
        {tab === "cocok" ? <CocokkanWarnaTab bolehUbah={canEdit} onRingkas={(r) => setBelumCocok(r.belum)} />
          : tab === "supplier" ? <SupplierColorsTab onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} />
          : tab === "customer" ? <CustomerColorsTab reloadKey={reloadKey} canApprove={can(perms, "color", "approve")} onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} /> : (<>
        <div className="section-head flex-wrap gap-2">
          <div className="relative min-w-[180px] flex-1">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9A9BA3]" />
            <input data-testid="color-search" className="field w-full pl-8" placeholder="Cari kode / nama warna…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <KNSelect data-testid="color-family-filter" className="field w-[150px]" value={family} onValueChange={setFamily} options={familyOpts} />
          <KNSelect data-testid="color-system-filter" className="field w-[140px]" value={system} onValueChange={setSystem} options={[{ value: "", label: "Semua Sistem" }, ...SYSTEMS]} />
          <OptionTabs testId="color-status-filter" value={status} onChange={setStatus} options={STATUS_OPTS}
            countOf={(v) => (v === "all" || !v ? allInternal.length : allInternal.filter((c) => c.status === v).length)} />
          <button data-testid="color-refresh" className="icon-button" onClick={load} aria-label="Muat ulang" title="Muat ulang"><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></button>
          {canCreate && (
            <button data-testid="color-create-btn" className="primary-button" onClick={() => setModal({ mode: "create" })}><Plus size={14} /> Tambah Warna</button>
          )}
        </div>
        <div className="section-body">
          <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="color-error" />
          {notice && (
            <div className="notice-bar success mb-2 flex flex-wrap items-center gap-2 text-[12px]" data-testid="color-labdip-notice">
              <span>{notice.text}</span>
              {notice.sampleId && (
                <button type="button" className="link-button" data-testid="color-labdip-open"
                  onClick={() => openRnd({ view: "rnd-samples", sampleId: notice.sampleId })}>Buka di R&D →</button>
              )}
              <button type="button" className="ml-auto" aria-label="Tutup" onClick={() => setNotice(null)}><X size={12} /></button>
            </div>
          )}
          {loading ? (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
              {Array.from({ length: 12 }).map((_, i) => <div key={i} className="h-[104px] animate-pulse rounded-lg bg-[#F5F5F7]" />)}
            </div>
          ) : filtered.length === 0 ? (
            <div data-testid="color-empty" className="py-14 text-center text-[12px] text-[#8E8E93]">
              <Palette size={28} className="mx-auto mb-2 text-gray-300" />Belum ada warna yang cocok.
              {canCreate && <div className="mt-2"><button className="secondary-button" onClick={() => setModal({ mode: "create" })}><Plus size={13} /> Tambah Warna</button></div>}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
              {filtered.length > 24 && <div className="col-span-full">{colorPager}</div>}
              {pagedColors.map((c) => (
                <div key={c.id} data-testid={`color-card-${c.id}`} className={`group relative overflow-hidden rounded-lg border ${c.status === "inactive" ? "border-dashed border-[#E5E5EA] opacity-60" : "border-[#E5E5EA]"} bg-white`}>
                  <div className="h-14 w-full" style={{ backgroundColor: c.hex }} />
                  {Number(c.labdip_overdue_count) > 0 && (
                    <button type="button" data-testid={`color-labdip-overdue-${c.id}`}
                      title={`${c.labdip_overdue_count} putaran labdip lewat tanggal butuh — klik untuk riwayat`}
                      onClick={() => setHistory({ colorId: c.id, label: `warna ${c.code} · ${c.name}` })}
                      className="absolute left-1.5 top-1.5 flex items-center gap-1 rounded bg-[#C62828] px-1.5 py-0.5 text-[9.5px] font-bold text-white shadow">
                      <AlertTriangle size={10} /> Labdip telat {c.labdip_overdue_count}
                    </button>
                  )}
                  <div className="p-2">
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-[12px] font-bold text-[#1C1C1E]">{c.code}</span>
                      <span className="shrink-0 rounded bg-[#F5F5F7] px-1 text-[10px] font-bold text-[#6B6B73]">{c.system}</span>
                    </div>
                    <p className="truncate text-[11px] text-[#6B6B73]">{c.name}</p>
                    {(c.pantone_code || (c.source || {}).kind === "labdip") && (
                      <p className="truncate text-[11px] text-[#6B6B73]" data-testid={`color-pantone-${c.id}`}>
                        {c.pantone_code ? `Pantone ${c.pantone_code}` : ""}{(c.source || {}).kind === "labdip" ? `${c.pantone_code ? " · " : ""}lahir dari labdip ${c.source.sample_number || ""}` : ""}
                      </p>
                    )}
                    {c.factory_name && (
                      <p className="truncate text-[11px] text-[#6B6B73]" data-testid={`color-factory-name-${c.id}`} title="Nama versi pabrik/supplier">pabrik: {c.factory_name}</p>
                    )}
                    <button type="button" data-testid={`color-variants-${c.id}`} onClick={() => setVariants({ colorId: c.id, supplierId: "" })}
                      title="Keterkaitan: warna internal ↔ versi supplier ↔ master produk"
                      className={`mt-0.5 inline-flex max-w-full items-center gap-1 rounded px-1.5 py-px text-[11px] font-semibold ${(c.supplier_variants || []).length ? "bg-[#EEF4FF] text-[#0058CC] hover:bg-[#DCE8FF]" : "bg-[#F5F5F7] text-[#8E8E93] hover:bg-[#ECECEF]"}`}>
                      <Layers size={10} className="shrink-0" /> <span className="truncate">{(c.supplier_variants || []).length} versi supplier</span>
                    </button>
                    <p className="mt-0.5 flex items-center justify-between gap-1 text-[11px] text-[#8E8E93]">
                      <span className="truncate">{c.family || "—"}</span>
                      <span className="font-mono">{c.hex}</span>
                    </p>
                    {canCreate && c.status !== "inactive" && (
                      <div className="mt-1.5 flex gap-1">
                        <button data-testid={`color-labdip-${c.id}`}
                          title="Buat permintaan labdip memakai warna ini (warna dari pustaka, bukan teks bebas)"
                          className="flex-1 rounded border border-[#E5E5EA] px-1 py-[3px] text-[11px] font-bold text-[#0058CC] hover:border-[#0058CC] hover:bg-[#F2F7FF]"
                          onClick={() => setLabdipColor(c)}>
                          Buat Labdip
                        </button>
                        <button data-testid={`color-history-${c.id}`}
                          title="Riwayat labdip warna ini: putaran, tanggal butuh, hasil"
                          className="rounded border border-[#E5E5EA] px-1.5 py-[3px] text-[#6B6B73] hover:border-[#0058CC] hover:text-[#0058CC]"
                          onClick={() => setHistory({ colorId: c.id, label: `warna ${c.code} · ${c.name}` })}>
                          <History size={11} />
                        </button>
                      </div>
                    )}
                  </div>
                  {(canEdit || canDelete) && (
                    <div className="absolute right-1 top-1 flex gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                      {canEdit && <button data-testid={`color-edit-${c.id}`} className="rounded bg-white/90 p-1 shadow-sm hover:bg-white" onClick={() => setModal({ mode: "edit", color: c })} aria-label="Ubah"><Pencil size={12} className="text-[#0058CC]" /></button>}
                      {canDelete && c.status === "active" && (
                        <button data-testid={`color-delete-${c.id}`} className="rounded bg-white/90 p-1 shadow-sm hover:bg-white" onClick={() => deactivate(c)} aria-label="Nonaktifkan"><Ban size={12} className="text-[#A8221A]" /></button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
        </>)}
      </div>

      {modal && (
        <ColorModal mode={modal.mode} color={modal.color} onClose={() => setModal(null)}
          onSaved={() => { setModal(null); load(); }} onError={setError} />
      )}
      {history && (
        <LabdipHistoryModal colorId={history.colorId} label={history.label} onClose={() => setHistory(null)} />
      )}
      {variants && <ColorLinksModal colorId={variants.colorId} focusSupplierId={variants.supplierId} onClose={() => setVariants(null)} />}
      {labdipColor && (
        <SampleFormModal selectedEntity={selectedEntity} lockType="labdip"
          prefill={{ color_id: labdipColor.id, sample_type: "labdip", source_label: `warna ${labdipColor.code} · ${labdipColor.name}` }}
          onClose={() => setLabdipColor(null)}
          onSaved={(created) => {
            setNotice({ text: `Permintaan labdip ${created?.number || ""} untuk warna ${labdipColor.code} dibuat.`, sampleId: created?.id || "" });
            setLabdipColor(null); load();
          }} />
      )}
    </div>
  );
}

function Kpi({ label, value, icon: Icon, tone = "#0058CC", testId }) {
  return (
    <div className="section-card" data-testid={testId}>
      <div className="section-body flex items-center gap-3 py-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg" style={{ backgroundColor: `${tone}14` }}><Icon size={17} style={{ color: tone }} /></div>
        <div><p className="text-[10px] font-bold uppercase text-[#8E8E93]">{label}</p><p className="text-[18px] font-bold tabular-nums leading-tight">{value}</p></div>
      </div>
    </div>
  );
}

function ColorModal({ mode, color, onClose, onSaved, onError }) {
  const [form, setForm] = useState({
    code: color?.code || "", name: color?.name || "", factory_name: color?.factory_name || "", hex: color?.hex || "#",
    system: color?.system || "KN", family: color?.family || "", status: color?.status || "active",
    pantone_code: color?.pantone_code || "",
    exclusive_customer_id: color?.exclusive_customer_id || "",
  });
  const [customers, setCustomers] = useState([]);
  useEffect(() => {
    axios.get(`${API}/customers`).then((r) => setCustomers(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => {});
  }, []);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const hexValid = /^#[0-9a-fA-F]{6}$/.test(form.hex);

  const save = async () => {
    if (mode === "create" && !form.code.trim()) { onError("Kode warna wajib diisi."); return; }
    if (!hexValid) { onError("Hex tidak valid (mis. #1A2B3C)."); return; }
    setSaving(true);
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
      onError(e.response?.data?.detail || "Gagal menyimpan warna.");
      setSaving(false);
    }
  };

  return (
    <div data-testid="color-modal" className="fixed inset-0 z-[160] flex items-center justify-center bg-black/50 p-4" {...overlayDismiss(onClose)}>
      <div className="w-full max-w-[460px] overflow-hidden rounded-xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-[#EFF0F2] px-4 py-3">
          <h2 className="flex items-center gap-2 text-[15px] font-bold"><Palette size={16} className="text-[#0058CC]" /> {mode === "edit" ? "Ubah Warna" : "Tambah Warna"}</h2>
          <button className="icon-button" onClick={onClose} aria-label="Tutup"><X size={18} /></button>
        </div>
        <div className="space-y-3 p-4">
          <div className="flex items-center gap-3">
            <div className="h-16 w-16 shrink-0 rounded-lg border border-[#E5E5EA]" style={{ backgroundColor: hexValid ? form.hex : "#F5F5F7" }} />
            <div className="flex-1 space-y-2">
              <Field label="Kode Warna *">
                <input data-testid="color-form-code" className="field" placeholder="KN-BLU-01" value={form.code} onChange={set("code")} disabled={mode === "edit"} autoFocus={mode === "create"} />
              </Field>
              <Field label="Nama Warna KN *">
                <input data-testid="color-form-name" className="field" placeholder="Biru Indigo" value={form.name} onChange={set("name")} />
              </Field>
              <Field label="Nama versi pabrik / supplier">
                <input data-testid="color-form-factory-name" className="field" placeholder="mis. Navy 19-4028 (nama di pabrik)" value={form.factory_name} onChange={set("factory_name")} />
              </Field>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Hex *">
              <div className="flex items-center gap-1.5">
                <input type="color" data-testid="color-form-hex-picker" className="h-9 w-10 shrink-0 cursor-pointer rounded border border-[#E5E5EA]" value={hexValid ? form.hex : "#888888"} onChange={(e) => setForm({ ...form, hex: e.target.value })} />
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
              <input data-testid="color-form-pantone" className="field font-mono" placeholder="19-4052 TCX / 186 C" value={form.pantone_code}
                onChange={(e) => setForm({ ...form, pantone_code: e.target.value.toUpperCase() })} />
            </Field>
            <Field label="Milik pelanggan (eksklusif)">
              <KNSelect data-testid="color-form-customer" className="field" value={form.exclusive_customer_id} searchable
                onValueChange={(v) => setForm({ ...form, exclusive_customer_id: v })}
                options={[{ value: "", label: "— Warna internal (umum) —" }, ...customers.map((c) => ({ value: c.id, label: c.name }))]} />
            </Field>
            {mode === "edit" && (
              <Field label="Status">
                <KNSelect data-testid="color-form-status" className="field" value={form.status} onValueChange={(v) => setForm({ ...form, status: v })} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} />
              </Field>
            )}
          </div>
        </div>
        <div className="flex justify-end gap-2 border-t border-[#EFF0F2] px-4 py-3">
          <button className="secondary-button" onClick={onClose}>Batal</button>
          <button data-testid="color-form-save" className="primary-button" onClick={save} disabled={saving}><Save size={14} /> {saving ? "Menyimpan…" : "Simpan"}</button>
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-bold uppercase tracking-wide text-[#8E8E93]">{label}</span>
      {children}
    </label>
  );
}
