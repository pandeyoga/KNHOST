/**
 * MakloonSelect (M1 — Master-Inline) — pemilih mitra makloon + quick-create.
 * Dipakai di form Resep Proses & Order Makloon. onSelect(makloon).
 *
 * FASE T: `PROCESS_LABELS` yang dulu hidup di sini DIHAPUS. Label jenis proses adalah
 * kosakata domain, bukan milik komponen pemilih mitra — dan daftarnya di sini hanya
 * memuat 5 dari 8 nilai yang sungguhan (`rajut`/`pre_treatment`/`screen` hilang), jadi
 * enam layar yang mengimpornya diam-diam kehilangan tiga pilihan. Sekarang: registry
 * hidup lewat `hooks/useProcessTypes` + cadangan di `constants/makloonVocab`.
 *
 * Modal dirender lewat **portal** (`createPortal`) karena komponen ini dipakai di dalam
 * `<Field>` = `<label>`: klik di dalam label diteruskan peramban ke tombol pemicunya,
 * sehingga modal yang lahir sebagai anak label akan **terbuka kembali** tiap kali
 * pemakai memilih mitra. Dijaga gate `INV-UI-09`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Factory, Plus, Check, ChevronDown } from "lucide-react";
import axios, { API } from "../services/apiClient";
import useProcessTypes from "../hooks/useProcessTypes";
import { apiErrorText } from "../utils/apiError";
import Button from "./Button";
import EmptyState from "./EmptyState";
import ErrorNotice from "./ErrorNotice";
import FilterChips from "./FilterChips";
import FormModal from "./FormModal";
import SearchInput from "./SearchInput";

export default function MakloonSelect({
  value = "", valueName = "", onSelect, processType = "",
  label = "Pilih makloon…", triggerTestId = "makloon-select-trigger", allowCreate = true, disabled = false,
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" data-testid={triggerTestId} disabled={disabled} onClick={() => setOpen(true)}
        className="field flex w-full items-center gap-2 text-left disabled:opacity-50">
        <Factory size={14} className="shrink-0 text-kn-action" />
        <span className={`min-w-0 flex-1 truncate ${value ? "text-kn-text" : "text-kn-text-2"}`}>{value ? valueName : label}</span>
        <ChevronDown size={14} className="text-kn-text-2" />
      </button>
      {open && createPortal(
        <MakloonPickerModal processType={processType} selectedId={value} allowCreate={allowCreate}
          onClose={() => setOpen(false)} onPick={(m) => { onSelect?.(m); setOpen(false); }} />,
        document.body)}
    </>
  );
}

function MakloonPickerModal({ processType, selectedId, allowCreate, onClose, onPick }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const { labelOf: processLabel } = useProcessTypes();

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/makloons`, { params: { status: "active" } });
      setRows(Array.isArray(res.data) ? res.data : []);
    } catch (e) { setError(apiErrorText(e, "Daftar mitra gagal dimuat.")); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    return rows.filter((m) => {
      if (processType && !(m.process_types || []).includes(processType)) return false;
      if (s && !`${m.code}${m.name}${m.city}`.toLowerCase().includes(s)) return false;
      return true;
    });
  }, [rows, q, processType]);

  return (
    <FormModal open onClose={onClose} testId="makloon-select-modal" icon={Factory} title="Pilih mitra makloon" {...(showCreate ? {} : { dirty: false })}>
      <div className="mb-2 flex items-center gap-2">
        <SearchInput testId="makloon-select-search" placeholder="Cari nama, kode, atau kota" value={q} onChange={setQ} className="min-w-0 !max-w-none flex-1" />
        {allowCreate && <Button icon={Plus} testId="makloon-select-create-toggle" aria-expanded={showCreate} onClick={() => setShowCreate((v) => !v)}>Mitra baru</Button>}
      </div>
      {showCreate && <QuickCreateMakloon onCancel={() => setShowCreate(false)}
        onCreated={(m) => { setShowCreate(false); setRows((p) => [m, ...p]); onPick(m); }} />}
      {loading ? <EmptyState kind="loading" what="mitra" compact />
        : error ? <EmptyState kind="error" what="mitra" text={error} onRetry={load} compact testId="makloon-select-error" />
        : filtered.length === 0 ? <EmptyState kind="empty" compact testId="makloon-select-empty" title={`Tidak ada mitra${processType ? ` untuk proses ${processLabel(processType)}` : ""}${q.trim() ? " yang cocok" : ""}.`} />
        : filtered.map((m) => (
          <button key={m.id} type="button" data-testid={`makloon-select-item-${m.id}`} onClick={() => onPick(m)}
            className={`flex min-h-touch w-full items-center gap-2 rounded-lg border px-3 py-2 text-left transition ${m.id === selectedId ? "border-kn-action bg-kn-action-soft" : "border-transparent hover:bg-kn-neutral-soft"}`}>
            <div className="min-w-0 flex-1">
              <p className="truncate text-fs-13 font-semibold">{m.name} <span className="font-normal text-kn-text-2">{m.code}</span></p>
              <p className="truncate text-fs-12 text-kn-text-2">{[m.city, ...(m.process_types || []).map((p) => processLabel(p))].filter(Boolean).join(", ") || "Kota dan proses belum diisi"}</p>
            </div>
            {m.id === selectedId && <Check size={16} className="shrink-0 text-kn-action" aria-label="Sedang dipilih" />}
          </button>
        ))}
    </FormModal>
  );
}

function QuickCreateMakloon({ onCancel, onCreated }) {
  const [form, setForm] = useState({ name: "", city: "", pic_name: "", phone: "", process_types: [] });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");   // 23 Okt — dulu galat MENGGANTI daftar makloon di belakang form
  const { options: processOptions } = useProcessTypes();
  const isi = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async () => {
    if (!form.name.trim()) { setErr("Nama mitra wajib diisi."); return; }
    setSaving(true); setErr("");
    try { const res = await axios.post(`${API}/makloons`, form); onCreated(res.data); }
    catch (e) { setErr(apiErrorText(e, "Mitra gagal disimpan.")); setSaving(false); }
  };
  return (
    <div data-testid="makloon-quick-create" className="mb-3 space-y-3 border-y border-kn-divider py-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label><span className="field-label">Nama mitra *</span><input data-testid="makloon-qc-name" className="field w-full" value={form.name} onChange={isi("name")} /></label>
        <label><span className="field-label">Kota</span><input data-testid="makloon-qc-city" className="field w-full" value={form.city} onChange={isi("city")} /></label>
        <label><span className="field-label">Orang yang dihubungi</span><input data-testid="makloon-qc-pic" className="field w-full" value={form.pic_name} onChange={isi("pic_name")} /></label>
        <label><span className="field-label">Telepon</span><input data-testid="makloon-qc-phone" className="field w-full" value={form.phone} onChange={isi("phone")} /></label>
      </div>
      <div><p className="field-label">Proses yang dikerjakan</p>
        <FilterChips multiple className="chips-isian" ariaLabel="Proses yang dikerjakan" value={form.process_types} onChange={(process_types) => setForm({ ...form, process_types })}
          options={processOptions().map(({ value, label }) => ({ key: value, label }))} /></div>
      <ErrorNotice message={err} testId="makloon-qc-error" />
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>Batal</Button>
        <Button jenis="utama" testId="makloon-qc-submit" sibuk={saving} disabled={saving} onClick={submit}>Simpan mitra</Button>
      </div>
    </div>
  );
}
