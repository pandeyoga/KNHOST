/** CategoryManagerModal — master Kategori Pattern & Kategori Design (admin & manager bisa menambah pilihan sendiri).
 *
 * Fase 4 · R4 (L-03) — `FormModal` baku (dulu lapisan `fixed inset-0` buatan sendiri tanpa Esc berlapis): galat
 * tampil di kaki pop-up, layar penuh di HP. Pilihan jenis master = `PageTabs` (dulu pil ungu buatan sendiri);
 * aksen ungu → biru baku (L-08). Testid lama (`category-*`) dipertahankan. */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import PageTabs from "../../../components/PageTabs";
import { createCategory, patchCategory, studioCategories } from "../rndApi";
import { errMsg } from "../rndMeta";

const TYPES = [
  { key: "pattern", label: "Kategori motif", testId: "category-type-pattern" },
  { key: "design", label: "Kategori desain", testId: "category-type-design" },
];

export default function CategoryManagerModal({ designType = "pattern", onClose }) {
  const [type, setType] = useState(designType);
  const [rows, setRows] = useState([]);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => studioCategories({ design_type: type, status: "all" }).then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, [type]); // eslint-disable-line react-hooks/exhaustive-deps

  const add = async () => {
    setErr(""); setBusy(true);
    try {
      await createCategory({ design_type: type, code, name });
      setCode(""); setName(""); await load();
    } catch (e) { setErr(errMsg(e, "Kategori belum tersimpan. Coba lagi.")); } finally { setBusy(false); }
  };
  const toggle = async (r) => {
    setErr("");
    try { await patchCategory(r.id, { status: r.status === "active" ? "inactive" : "active" }); await load(); }
    catch (e) { setErr(errMsg(e, "Statusnya belum berubah. Coba lagi.")); }
  };

  return (
    <FormModal open onClose={onClose} busy={busy} error={err} size="sm" title="Kategori desain" testId="category-manager-modal"
      footer={<div className="kn-modal-actions"><Button testId="category-manager-close" onClick={onClose} disabled={busy}>Tutup</Button></div>}>
      <div className="grid gap-4">
        <PageTabs testId="category-type-tabs" value={type} onChange={(k) => { setType(k); setErr(""); }} tabs={TYPES}
          ariaLabel="Jenis kategori" className="!mb-0" />
        <div className="flex gap-2">
          <input className="field !w-24" placeholder="Kode" value={code} maxLength={6} data-testid="category-code-input"
            aria-label="Kode kategori" onChange={(e) => setCode(e.target.value.toUpperCase())} />
          <input className="field min-w-0 flex-1" placeholder="Nama kategori" value={name} data-testid="category-name-input"
            aria-label="Nama kategori" onChange={(e) => setName(e.target.value)} />
          <Button jenis="utama" testId="category-add-button" disabled={busy || code.length < 2 || !name.trim()} onClick={add}>Tambah</Button>
        </div>
        <ul className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
          {rows.map((r) => (
            <li key={r.id} className={`flex items-center justify-between gap-2 py-1.5 ${r.status === "active" ? "" : "text-kn-text-2"}`} data-testid={`category-row-${r.code}`}>
              <span className="min-w-0"><b>{r.code}</b> {r.name}{r.status !== "active" && ", tidak dipakai"}</span>
              <Button jenis="teks" kecil testId={`category-toggle-${r.code}`} onClick={() => toggle(r)}>{r.status === "active" ? "Nonaktifkan" : "Aktifkan"}</Button>
            </li>
          ))}
          {rows.length === 0 && <li className="py-3 text-kn-text-2">Belum ada kategori.</li>}
        </ul>
      </div>
    </FormModal>
  );
}
