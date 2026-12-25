/**
 * PantoneFinder (M0) — pemilih warna master bergaya Pantone (reusable lintas menu).
 * Trigger (field) → modal: search, filter family/sistem, cari-terdekat by hex,
 * grid swatch, dan quick-create warna baru. Single-select: onSelect({id,code,name,hex}).
 *
 * Kontrak API: GET/POST ${API}/color-library (+ /nearest). Respons ARRAY telanjang.
 *
 * Modal dirender lewat **portal** (`createPortal`) — komponen ini juga dipakai di dalam
 * `<Field>` = `<label>`, dan klik di dalam label diteruskan peramban ke tombol pemicu,
 * sehingga modal anak-label akan terbuka kembali tiap kali warna dipilih. `INV-UI-09`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Palette, Plus, Check, ChevronDown } from "lucide-react";
import axios, { API } from "../services/apiClient";
import TitikWarna from "./TitikWarna";
import KNSelect from "./KNSelect";
import { apiErrorText } from "../utils/apiError";
import Button from "./Button";
import EmptyState from "./EmptyState";
import ErrorNotice from "./ErrorNotice";
import FilterChips from "./FilterChips";
import FormModal from "./FormModal";
import SearchInput from "./SearchInput";

const SYSTEMS = [
  { value: "", label: "Semua sistem" },
  { value: "KN", label: "KN (milik sendiri)" },
  { value: "TCX", label: "TCX" },
  { value: "TPX", label: "TPX" },
  { value: "C", label: "Coated (C)" },
  { value: "U", label: "Uncoated (U)" },
];

export default function PantoneFinder({
  value = "", valueName = "", valueHex = "", onSelect,
  label = "Pilih warna…", allowCreate = true,
  triggerTestId = "pantone-finder-trigger", disabled = false, compact = false, customerId,
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {compact ? (
        <button
          type="button" data-testid={triggerTestId} disabled={disabled}
          onClick={() => setOpen(true)}
          className="secondary-button"
        >
          {value ? <><TitikWarna hex={valueHex} nama={value} ukuran={13} /> {value}</> : <><Plus size={13} /> {label}</>}
        </button>
      ) : (
        <button
          type="button" data-testid={triggerTestId} disabled={disabled}
          onClick={() => setOpen(true)}
          className="field flex w-full items-center gap-2 text-left disabled:opacity-50"
        >
          {value ? (
            <>
              <TitikWarna hex={valueHex} nama={value} ukuran={18} />
              <span className="min-w-0 flex-1 truncate">
                <span className="font-semibold text-kn-text">{value}</span>
                {valueName ? <span className="text-kn-text-2"> {valueName}</span> : null}
              </span>
            </>
          ) : (
            <span className="flex-1 text-kn-text-2">{label}</span>
          )}
          <ChevronDown size={14} className="text-kn-text-2" />
        </button>
      )}
      {open && createPortal(
        <PantonePickerModal
          allowCreate={allowCreate} customerId={customerId}
          selectedCode={value}
          onClose={() => setOpen(false)}
          onPick={(c) => { onSelect?.(c); setOpen(false); }}
        />,
        document.body)}
    </>
  );
}

/** `customerId` (boleh "") = pemesannya: server hanya mengirim warna yang boleh dipakai pemesan itu. Tidak diisi = semua warna. */
function PantonePickerModal({ selectedCode, allowCreate, customerId, onClose, onPick }) {
  const untuk = useMemo(() => (customerId === undefined ? {} : { customer_id: customerId }), [customerId]);
  const [colors, setColors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [family, setFamily] = useState("");
  const [system, setSystem] = useState("");
  const [hexQuery, setHexQuery] = useState("");
  const [nearestOrder, setNearestOrder] = useState(null); // [ids] or null
  const [showCreate, setShowCreate] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/color-library`, { params: { status: "active", ...untuk } });
      setColors(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(apiErrorText(e, "Pustaka warna gagal dimuat."));
    } finally { setLoading(false); }
  }, [untuk]);
  useEffect(() => { load(); }, [load]);

  const families = useMemo(
    () => [...new Set(colors.map((c) => c.family).filter(Boolean))].sort(), [colors]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    let rows = colors.filter((c) => {
      if (family && c.family !== family) return false;
      if (system && c.system !== system) return false;
      if (s && !`${c.code}${c.name}${c.family}`.toLowerCase().includes(s)) return false;
      return true;
    });
    if (nearestOrder) {
      const rank = new Map(nearestOrder.map((id, i) => [id, i]));
      rows = [...rows].sort((a, b) => (rank.has(a.id) ? rank.get(a.id) : 999) - (rank.has(b.id) ? rank.get(b.id) : 999));
    }
    return rows;
  }, [colors, q, family, system, nearestOrder]);

  const runNearest = async () => {
    const hx = hexQuery.replace("#", "").trim();
    if (!/^[0-9a-fA-F]{6}$/.test(hx)) { setError("Kode warna harus 6 angka atau huruf, contohnya #1A2B3C."); return; }
    setError("");
    try {
      const res = await axios.get(`${API}/color-library/nearest`, { params: { hex: hx, limit: 12, ...untuk } });
      setNearestOrder((res.data.results || []).map((r) => r.id));
    } catch (e) {
      setError(apiErrorText(e, "Warna terdekat gagal dicari."));
    }
  };

  const nearestTopId = nearestOrder?.[0];

  return (
    <FormModal open onClose={onClose} testId="pantone-finder" size="lg" icon={Palette} title="Pilih warna" subtitle={customerId === undefined ? "Pustaka warna" : "Pustaka warna, warna milik pelanggan lain tidak ditampilkan"} {...(showCreate ? {} : { dirty: false })}>
      <div className="space-y-2.5 pb-3" data-testid="pantone-finder-modal">
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput testId="pantone-finder-search-input" placeholder="Cari kode atau nama warna" value={q} onChange={setQ} className="min-w-[180px] !max-w-none flex-1" />
          <KNSelect data-testid="pantone-finder-system-filter" aria-label="Sistem warna" className="field !w-[170px]" value={system} onValueChange={setSystem} options={SYSTEMS} />
          {allowCreate && <Button icon={Plus} testId="pantone-finder-create-toggle" aria-expanded={showCreate} onClick={() => setShowCreate((v) => !v)}>Warna baru</Button>}
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label><span className="field-label">Cari yang paling mirip dengan kode warna</span>
            <input data-testid="pantone-finder-hex-input" className="field w-32" placeholder="misalnya #1F4E79" value={hexQuery} onChange={(e) => setHexQuery(e.target.value)} /></label>
          <Button testId="pantone-finder-hex-search-button" onClick={runNearest}>Cari yang mirip</Button>
          {nearestOrder && <Button jenis="teks" onClick={() => { setNearestOrder(null); setHexQuery(""); }}>Hapus urutan mirip</Button>}
        </div>
        {families.length > 0 && <FilterChips clearable ariaLabel="Kelompok warna" value={family} onChange={(f) => setFamily(f || "")} chipTestId={(f) => `pantone-finder-family-chip-${f}`}
          options={families.map((f) => ({ key: f, label: f }))} />}
        {colors.length > 0 && <ErrorNotice message={error} onDismiss={() => setError("")} />}
      </div>

      {showCreate && (
        <CreateColorInline onCancel={() => setShowCreate(false)} onCreated={(c) => { setShowCreate(false); setColors((prev) => [c, ...prev]); onPick(c); }} />
      )}

      {loading ? <EmptyState kind="loading" what="warna" compact />
        : error && colors.length === 0 ? <EmptyState kind="error" what="warna" text={error} onRetry={load} compact testId="pantone-finder-error-state" />
        : filtered.length === 0 ? <EmptyState kind="filtered" compact title="Tidak ada warna yang cocok." testId="pantone-finder-empty-state" />
        : (
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {filtered.map((c) => {
              const active = c.code === selectedCode;
              const isNearest = c.id === nearestTopId;
              return (
                <button key={c.id} type="button" data-testid={`pantone-finder-swatch-${c.id}`} onClick={() => onPick({ id: c.id, code: c.code, name: c.name, hex: c.hex, exclusive_customer_id: c.exclusive_customer_id || "" })}
                  className={`relative flex flex-col items-center rounded-lg border bg-white p-2 text-center hover:border-kn-action ${active ? "border-kn-action ring-2 ring-kn-action" : isNearest ? "border-dashed border-kn-action" : "border-kn-divider"}`}
                  aria-label={`Pilih warna ${c.code} ${c.name}`}>
                  {active && <Check size={12} className="absolute right-1 top-1 text-kn-action" aria-hidden="true" />}
                  <TitikWarna hex={c.hex} nama={c.code} ukuran={32} />
                  <span className="mt-1 block w-full truncate text-fs-12 font-semibold text-kn-text">{c.code}</span>
                  <span className="block w-full truncate text-fs-12 text-kn-text-2">{c.name}</span>
                  {c.is_customer_color && <span className="mt-0.5 block w-full truncate text-fs-12 text-kn-warning-text" data-testid={`pantone-customer-badge-${c.id}`} title="Warna pelanggan (milik pelanggan atau produk eksklusif)">{c.exclusive_customer_name ? `Eksklusif ${c.exclusive_customer_name}` : "Warna pelanggan"}</span>}
                  {isNearest && <span className="mt-0.5 text-fs-12 font-semibold text-kn-action">Paling mirip</span>}
                </button>
              );
            })}
          </div>
        )}
    </FormModal>
  );
}

function CreateColorInline({ onCancel, onCreated }) {
  const [form, setForm] = useState({ code: "", name: "", hex: "#", system: "KN", family: "" });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");   // 23 Okt — dulu galat (mis. kode kembar) tak terlihat bila daftar warna terisi
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async () => {
    setSaving(true); setErr("");
    try {
      const res = await axios.post(`${API}/color-library`, form);
      onCreated(res.data);
    } catch (e) {
      setErr(apiErrorText(e, "Warna gagal disimpan."));
      setSaving(false);
    }
  };
  return (
    <div data-testid="pantone-finder-create-form" className="mb-3 space-y-3 border-y border-kn-divider py-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label><span className="field-label">Kode *</span><input data-testid="pantone-create-code" className="field w-full" placeholder="KN-XXX-01" value={form.code} onChange={set("code")} /></label>
        <label><span className="field-label">Nama warna *</span><input data-testid="pantone-create-name" className="field w-full" value={form.name} onChange={set("name")} /></label>
        <div><span className="field-label">Warna *</span>
          <span className="flex items-center gap-1.5">
            <input type="color" aria-label="Pilih warna" data-testid="pantone-create-hex-picker" className="h-9 w-10 shrink-0 cursor-pointer rounded border border-kn-divider" value={/^#[0-9a-fA-F]{6}$/.test(form.hex) ? form.hex : "#888888"} onChange={(e) => setForm({ ...form, hex: e.target.value })} />
            <input aria-label="Kode warna" data-testid="pantone-create-hex" className="field min-w-0 flex-1" placeholder="misalnya #1F4E79" value={form.hex} onChange={set("hex")} />
          </span></div>
        <label><span className="field-label">Sistem</span><KNSelect data-testid="pantone-create-system" className="field w-full" value={form.system} onValueChange={(v) => setForm({ ...form, system: v })} options={SYSTEMS.filter((s) => s.value)} /></label>
        <label><span className="field-label">Kelompok</span><input data-testid="pantone-create-family" className="field w-full" placeholder="Contoh: Biru" value={form.family} onChange={set("family")} /></label>
      </div>
      <ErrorNotice message={err} testId="pantone-finder-create-error" />
      <div className="flex justify-end gap-2">
        <Button testId="pantone-finder-create-cancel" onClick={onCancel}>Batal</Button>
        <Button jenis="utama" testId="pantone-finder-create-submit" sibuk={saving} disabled={saving} onClick={submit}>Simpan warna</Button>
      </div>
    </div>
  );
}
