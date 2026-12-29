/**
 * ColorLibraryView (M0) — Pustaka Warna (master warna Pantone-style, SHARED).
 * CRUD penuh: cari, filter family/sistem/status, tambah/edit/nonaktifkan warna.
 * Dipakai lintas menu via PantoneFinder. Sumber: /api/color-library.
 * Akses: mengikuti izin `color.*` (admin/manager penuh; MD tambah+ubah; sales tambah).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useViewPreset from "../../hooks/useViewPreset";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import HelpTip from "../../components/HelpTip";
import PageTabs from "../../components/PageTabs";
import PaginationBar from "../../components/PaginationBar";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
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
const STATUS_OPTS = [["active", "Aktif"], ["inactive", "Nonaktif"], ["all", "Semua status"]];
const BANTUAN = {
  internal: "Warna standar perusahaan, acuan produk dan labdip.",
  customer: "Warna milik pelanggan dan warna produk eksklusif, dipisah per pelanggan.",
  supplier: "Nama dan kode warna versi tiap pemasok, tercatat saat labdip disetujui.",
  cocok: "Nama warna di barang yang belum punya warna. Pilih padanannya supaya titik warnanya tampil.",
};
const EKSPOR = [
  { key: "code", header: "Kode" }, { key: "name", header: "Nama" }, { key: "system", header: "Sistem" }, { key: "family", header: "Keluarga warna" },
  { key: "hex", header: "Hex" }, { key: "pantone_code", header: "Pantone" }, { key: "factory_name", header: "Nama di pabrik" },
  { key: "status", header: "Status", get: (c) => (c.status === "active" ? "Aktif" : "Nonaktif") },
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
  const [family, setFamily] = useState("");
  const [system, setSystem] = useState("");
  const [status, setStatus] = useState("active");
  const [modal, setModal] = useState(null); // {mode, color}
  const [history, setHistory] = useState(null); // MD-06 — {colorId, label}
  const [variants, setVariants] = useState(null); // {colorId, supplierId} → modal keterkaitan
  const [rincian, setRincian] = useState("");   // warna yang jendela rinciannya terbuka
  const [tab, setTab] = useState("internal"); // internal | customer | supplier | cocok
  const [cariCocok, setCariCocok] = useState("");      // PRODUK-1 — dibuka dari "Cocokkan" di rincian varian: langsung mencari warnanya
  useViewPreset("color-library", (p) => { if (p.tab) setTab(p.tab); setCariCocok(p.cari || ""); });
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

  const filtered = useMemo(() => internal.filter((c) => (!family || c.family === family) && (!system || c.system === system)), [internal, family, system]);
  const daftar = useDaftarLokal(filtered, ["code", "name", "factory_name", "family"], { pageSize: 24, reset: `${family}|${system}|${status}` });
  const saring = Boolean(daftar.q.trim() || family || system || status !== "active");
  const bersihkan = () => { daftar.setQ(""); setFamily(""); setSystem(""); setStatus("active"); };
  const rinci = rincian && colors.find((c) => c.id === rincian);

  const deactivate = async (c) => {
    const ok = await askConfirm({
      title: `Nonaktifkan warna ${c.code} ${c.name}?`,
      message: "Warna ini tidak lagi muncul di pilihan warna produk baru.",
      confirmLabel: "Nonaktifkan",
      danger: true,
      testId: "color-deactivate-confirm",
    });
    if (!ok) return;
    setError("");
    try { await axios.delete(`${API}/color-library/${c.id}`); setRincian(""); load(); }
    catch (e) { setError(apiErrorText(e, "Gagal menonaktifkan warna.")); }
  };

  return (
    <div data-testid="color-library-view">
      <PageTabs testId="color-subtab" ariaLabel="Jenis warna" value={tab} onChange={setTab} tabs={[
        { key: "internal", label: "Warna internal", count: activeInternalCount },
        { key: "customer", label: "Warna pelanggan", count: customerCount },
        { key: "supplier", label: "Warna pemasok", count: activeColors.reduce((n, c) => n + (c.supplier_variants || []).length, 0) },
        { key: "cocok", label: "Cocokkan warna", count: belumCocok ?? undefined },
      ]} aksi={<HelpTip testId="color-bantuan" text={BANTUAN[tab]} />} />
      {notice && (
        <div className="notice-bar success mb-2 flex flex-wrap items-center gap-2" role="status" data-testid="color-labdip-notice">
          <span className="mr-auto">{notice.text}</span>
          {notice.sampleId && <Button kecil jenis="teks" testId="color-labdip-open" onClick={() => openRnd({ view: "rnd-samples", sampleId: notice.sampleId })}>Buka di R&D</Button>}
          <Button kecil jenis="teks" onClick={() => setNotice(null)}>Tutup</Button>
        </div>
      )}
      {tab === "cocok" && <CocokkanWarnaTab key={cariCocok} cariAwal={cariCocok} bolehUbah={canEdit} onRingkas={(r) => setBelumCocok(r.belum)} />}
      {tab === "supplier" && <SupplierColorsTab onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} />}
      {tab === "customer" && <CustomerColorsTab reloadKey={reloadKey} canApprove={can(perms, "color", "approve")} onOpenLinks={(colorId, supplierId) => setVariants({ colorId, supplierId })} />}
      {tab === "internal" && (
        <>
          <ListToolbar testId="color-bilah" count={loading ? null : `${daftar.shown.length} warna`} actions={(
            <>
              <IconButton icon={RefreshCw} label="Muat ulang" testId="color-refresh" onClick={load} />
              {canCreate && <Button jenis="utama" icon={Plus} testId="color-create-btn" onClick={() => setModal({ mode: "create" })}>Tambah warna</Button>}
            </>
          )}>
            <SearchInput testId="color-search" value={daftar.q} onChange={daftar.setQ} placeholder="Cari kode atau nama warna" />
            <FilterSelect testId="color-family-filter" ariaLabel="Keluarga warna" value={family} onChange={setFamily}
              options={[{ key: "", label: "Semua keluarga warna" }, ...families.map((f) => ({ key: f, label: f, count: internal.filter((c) => c.family === f).length }))]} />
            <FilterSelect testId="color-system-filter" ariaLabel="Sistem warna" value={system} onChange={setSystem} options={[{ key: "", label: "Semua sistem" }, ...SYSTEMS.map((o) => ({ key: o.value, label: o.label }))]} />
            <FilterSelect testId="color-status-filter" ariaLabel="Status warna" value={status} onChange={setStatus}
              options={STATUS_OPTS.map(([key, label]) => ({ key, label, count: key === "all" ? allInternal.length : allInternal.filter((c) => c.status === key).length }))} />
          </ListToolbar>
          <ErrorNotice message={rinci ? "" : error} onRetry={load} onDismiss={() => setError("")} testId="color-error" />
          {loading && !colors.length ? <EmptyState kind="loading" what="warna" testId="color-loading" />
            : daftar.shown.length === 0 ? (error ? null : <EmptyState kind={saring ? "filtered" : "empty"} what="warna" onReset={bersihkan} testId="color-empty"
              actionLabel={canCreate ? "Tambah warna" : undefined} onAction={canCreate ? () => setModal({ mode: "create" }) : undefined} />)
              : (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6" data-testid="color-galeri">
                  {daftar.pageRows.map((c) => <KartuWarna key={c.id} c={c} onClick={() => setRincian(c.id)} />)}
                </div>
              )}
          {daftar.shown.length > daftar.pager.pageSize && (
            <PaginationBar {...daftar.pager} label="warna" testId="color-library-pager" exportConfig={{ filename: "pustaka-warna", rows: daftar.pageRows, fetchAll: async () => daftar.shown, columns: EKSPOR }} />
          )}
        </>
      )}

      <DetailPopup open={!!rinci} onClose={() => setRincian("")} error={error} onDismissError={() => setError("")} testId="color-detail" maxWidth="max-w-xl" title={rinci ? `${rinci.code} ${rinci.name}` : ""}
        badges={rinci?.status === "inactive" ? <StatusBadge tone="neutral" label="Nonaktif" /> : null} footer={rinci && (
          <>
            {canDelete && rinci.status === "active" && <Button jenis="bahaya" testId={`color-delete-${rinci.id}`} onClick={() => deactivate(rinci)}>Nonaktifkan</Button>}
            {canEdit && <Button testId={`color-edit-${rinci.id}`} onClick={() => { setModal({ mode: "edit", color: rinci }); setRincian(""); }}>Ubah</Button>}
            {canCreate && rinci.status !== "inactive" && <Button jenis="utama" testId={`color-labdip-${rinci.id}`} onClick={() => { setLabdipColor(rinci); setRincian(""); }}>Buat labdip</Button>}
          </>
        )}>
        {rinci && <RincianWarna c={rinci} bolehRiwayat={canCreate && rinci.status !== "inactive"} onKeterkaitan={() => setVariants({ colorId: rinci.id, supplierId: "" })}
          onRiwayat={() => setHistory({ colorId: rinci.id, label: `warna ${rinci.code} ${rinci.name}` })} />}
      </DetailPopup>

      {modal && (
        <ColorModal mode={modal.mode} color={modal.color} onClose={() => setModal(null)}
          onSaved={() => { setModal(null); load(); }} />
      )}
      {history && (
        <LabdipHistoryModal colorId={history.colorId} label={history.label} onClose={() => setHistory(null)} />
      )}
      {variants && <ColorLinksModal colorId={variants.colorId} focusSupplierId={variants.supplierId} onClose={() => setVariants(null)} />}
      {labdipColor && (
        <SampleFormModal selectedEntity={selectedEntity} lockType="labdip"
          prefill={{ color_id: labdipColor.id, sample_type: "labdip", source_label: `warna ${labdipColor.code} ${labdipColor.name}` }}
          onClose={() => setLabdipColor(null)}
          onSaved={(created) => {
            setNotice({ text: `Permintaan labdip ${created?.number || ""} untuk warna ${labdipColor.code} dibuat.`, sampleId: created?.id || "" });
            setLabdipColor(null); load();
          }} />
      )}
    </div>
  );
}

/** Satu contoh warna di galeri: warna, kode, nama. Keterangan lain di rincian. */
function KartuWarna({ c, onClick }) {
  const telat = Number(c.labdip_overdue_count) || 0;
  return (
    <button type="button" data-testid={`color-card-${c.id}`} onClick={onClick}
      className={`flex w-full flex-col items-stretch justify-start overflow-hidden rounded-lg border border-kn-divider bg-white text-left hover:border-kn-action ${c.status === "inactive" ? "opacity-60" : ""}`}>
      <span className="block h-20 w-full" style={{ backgroundColor: c.hex }} aria-hidden="true" />
      <span className="block p-3">
        <span className="block truncate text-fs-14 font-semibold">{c.code}</span>
        <span className="block truncate text-fs-14 text-kn-text-2">{c.name}</span>
        {telat > 0 && <span className="mt-1 block"><StatusBadge tone="danger" label={`Labdip telat ${telat}`} testId={`color-labdip-overdue-${c.id}`} /></span>}
      </span>
    </button>
  );
}

function RincianWarna({ c, bolehRiwayat, onKeterkaitan, onRiwayat }) {
  const versi = (c.supplier_variants || []).length;
  const telat = Number(c.labdip_overdue_count) || 0;
  const isi = [
    ["Sistem", SYSTEMS.find((x) => x.value === c.system)?.label || c.system], ["Keluarga warna", c.family], ["Hex", c.hex],
    ["Pantone", c.pantone_code, `color-pantone-${c.id}`], ["Nama di pabrik", c.factory_name, `color-factory-name-${c.id}`],
    ["Asal", (c.source || {}).kind === "labdip" ? `Labdip ${c.source.sample_number || ""}`.trim() : ""],
  ].filter(([, v]) => v);
  return (
    <div className="space-y-4 text-fs-14">
      <div className="h-28 w-full rounded-lg border border-kn-divider" style={{ backgroundColor: c.hex }} />
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {isi.map(([label, nilai, testId]) => <div key={label} data-testid={testId}><dt className="field-label">{label}</dt><dd>{nilai}</dd></div>)}
      </dl>
      <div className="flex flex-wrap gap-2">
        <Button testId={`color-variants-${c.id}`} onClick={onKeterkaitan}>{versi ? `${versi} versi pemasok dan produknya` : "Pemasok dan produk"}</Button>
        {(bolehRiwayat || telat > 0) && <Button testId={`color-history-${c.id}`} onClick={onRiwayat}>{telat > 0 ? `Riwayat labdip, ${telat} telat` : "Riwayat labdip"}</Button>}
      </div>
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
    if (!hexValid) { setGalat("Hex tidak valid, contoh #1A2B3C."); return; }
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
      setGalat(e.response?.data?.detail || "Gagal menyimpan warna.");
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} testId="color-modal" size="md" title={mode === "edit" ? "Ubah warna" : "Tambah warna"} onSubmit={save} busy={saving} error={galat}
      submitLabel="Simpan" submitTestId="color-form-save">
      <div className="mb-3 h-16 w-full rounded-lg border border-kn-divider" style={{ backgroundColor: hexValid ? form.hex : "var(--kn-neutral-soft)" }} aria-hidden="true" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Kode warna, wajib"><input data-testid="color-form-code" className="field" placeholder="KN-BLU-01" value={form.code} onChange={set("code")} disabled={mode === "edit"} autoFocus={mode === "create"} /></Field>
        <Field label="Nama warna, wajib"><input data-testid="color-form-name" className="field" placeholder="Biru Indigo" value={form.name} onChange={set("name")} /></Field>
        <Field label="Hex, wajib" wadah="div">
          <span className="flex items-center gap-2">
            <input type="color" aria-label="Pilih warna" data-testid="color-form-hex-picker" className="h-11 w-12 shrink-0 cursor-pointer rounded border border-kn-divider" value={hexValid ? form.hex : "#888888"} onChange={set("hex")} />
            <input data-testid="color-form-hex" aria-label="Kode warna" className="field" placeholder="misalnya #1F4E79" value={form.hex} onChange={set("hex")} />
          </span>
        </Field>
        <Field label="Sistem"><KNSelect data-testid="color-form-system" className="field" value={form.system} onValueChange={(v) => setForm({ ...form, system: v })} options={SYSTEMS} /></Field>
        <Field label="Keluarga warna"><input data-testid="color-form-family" className="field" placeholder="mis. Biru" value={form.family} onChange={set("family")} /></Field>
        {/* UAT 24 Okt (P3.5) — kode Pantone eksplisit, wajib jelas untuk labdip ke supplier. */}
        <Field label="Kode Pantone"><input data-testid="color-form-pantone" className="field" placeholder="19-4052 TCX" value={form.pantone_code} onChange={(e) => setForm({ ...form, pantone_code: e.target.value.toUpperCase() })} /></Field>
        <Field label="Nama di pabrik atau pemasok"><input data-testid="color-form-factory-name" className="field" placeholder="mis. Navy 19-4028" value={form.factory_name} onChange={set("factory_name")} /></Field>
        <Field label="Milik pelanggan" wadah="div">
          <PelangganSelect testId="color-form-customer" value={form.exclusive_customer_id} label="Warna internal, untuk semua" onSelect={(c) => setForm({ ...form, exclusive_customer_id: c?.id || "" })} />
        </Field>
        {mode === "edit" && (
          <Field label="Status"><KNSelect data-testid="color-form-status" className="field" value={form.status} onValueChange={(v) => setForm({ ...form, status: v })} options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} /></Field>
        )}
      </div>
    </FormModal>
  );
}

function Field({ label, children, wadah: Wadah = "label" }) {   // wadah="div" untuk pemilih yang berisi tombol
  return <Wadah className="block"><span className="field-label">{label}</span>{children}</Wadah>;
}
