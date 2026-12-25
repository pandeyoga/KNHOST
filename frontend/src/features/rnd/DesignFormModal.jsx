/**
 * DesignFormModal — Desain Baru / Ubah Desain (revisi klien 17 Sep 2026).
 * Kode OTOMATIS: inisial desainer · Kategori Pattern · Kategori Design · urut (mis. SRI-SLR-AO-001).
 * Tanpa "jenis desain", tanpa palet warna, tanpa peruntukan produk (itu ditetapkan penilai saat ACC).
 *
 * Fase 4 · R4 (L-03) — `FormModal` baku (dulu lapisan `fixed inset-0` buatan sendiri): Esc/klik latar lewat
 * tumpukan lapisan, galat di kaki pop-up, layar penuh 1 kolom di HP (isian TIDAK diringkas). Master kategori
 * dibuka sebagai pop-up saudara (bukan bersarang di dalam kartu). Aksen ungu → biru baku (L-08).
 */
import { useEffect, useState } from "react";
import { Layers, Save, Settings2 } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import { createDesign, patchDesign, studioCategories, studioNextCode } from "./rndApi";
import { errMsg } from "./rndMeta";
import TagInput from "./design/TagInput";
import CategoryManagerModal from "./design/CategoryManagerModal";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal } from "../../utils/decimalInput";

export default function DesignFormModal({ mode = "create", design, canManageMaster = false, onClose, onSaved }) {
  const [f, setF] = useState({
    title: design?.title || "",
    category_code: design?.category_code || "",
    design_category_code: design?.design_category_code || "",
    repeat_cm: design?.repeat_cm ?? "",
    screen_count: design?.screen_count ?? "",
    story: design?.story || "",
    tags: design?.tags || [],
  });
  const [patternCats, setPatternCats] = useState([]);
  const [designCats, setDesignCats] = useState([]);
  const [preview, setPreview] = useState(null);
  const [catModal, setCatModal] = useState(null); // axis: pattern | design
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const isEdit = mode === "edit";

  const loadCats = () => {
    studioCategories({ design_type: "pattern" }).then(setPatternCats).catch(() => setPatternCats([]));
    studioCategories({ design_type: "design" }).then(setDesignCats).catch(() => setDesignCats([]));
  };
  useEffect(() => { loadCats(); }, []);
  useEffect(() => {
    if (isEdit) return;
    studioNextCode({ category_code: f.category_code, design_category_code: f.design_category_code })
      .then(setPreview).catch(() => setPreview(null));
  }, [f.category_code, f.design_category_code, isEdit]);

  const num = (v) => (v === "" || v === null ? null : parseDecimal(v));

  const save = async () => {
    setErr("");
    if (!f.title.trim()) { setErr("Judul desain wajib diisi."); return; }
    if (!f.category_code) { setErr("Pilih Kategori Pattern (salur, batik, bunga, …)."); return; }
    if (!f.design_category_code) { setErr("Pilih Kategori Design (allover / pinggiran)."); return; }
    setSaving(true);
    try {
      const body = {
        title: f.title, category_code: f.category_code, design_category_code: f.design_category_code,
        repeat_cm: num(f.repeat_cm), screen_count: num(f.screen_count), story: f.story, tags: f.tags,
      };
      const res = isEdit ? await patchDesign(design.id, body) : await createDesign(body);
      onSaved?.(res);
    } catch (e) {
      setErr(errMsg(e, "Desain gagal disimpan."));
      setSaving(false);
    }
  };

  const opts = (rows) => rows.map((c) => ({ value: c.code, label: `${c.code} — ${c.name}` }));
  const manageBtn = (axis) => canManageMaster && (
    <button type="button" className="inline-flex items-center gap-1 text-fs-12 text-kn-action hover:underline"
      data-testid={`design-manage-categories-${axis}`} onClick={() => setCatModal(axis)}>
      <Settings2 size={10} /> kelola
    </button>
  );

  return (
    <>
      <FormModal open onClose={onClose} busy={saving} error={err} size="md" icon={Layers}
        title={isEdit ? "Ubah Desain" : "Desain Baru"} testId="design-form-modal"
        subtitle={isEdit ? `Kode ${design?.code || "—"} tetap; isian lain bisa diubah.` : "Kode desain dibuat otomatis dari inisial desainer + kategori."}
        footer={(
          <div className="flex items-center justify-end gap-2">
            <button type="button" className="secondary-button" onClick={onClose} disabled={saving} data-testid="design-form-cancel">Batal</button>
            <button type="button" className="primary-button" onClick={save} disabled={saving} data-testid="design-form-save">
              <Save size={13} /> {saving ? "Menyimpan…" : "Simpan"}
            </button>
          </div>
        )}>
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <Field label="Judul desain *">
              <input className="field" data-testid="design-title-input" value={f.title}
                onChange={(e) => set("title", e.target.value)} placeholder="Contoh: Salur Pelangi Senja" />
            </Field>
            <Field label={isEdit ? "Kode desain" : "Kode desain (otomatis)"}>
              <div className="field flex items-center justify-between bg-kn-neutral-soft font-mono text-fs-14 font-bold text-kn-text"
                data-testid="design-code-preview">
                <span>{isEdit ? design?.code : (preview?.code || "…")}</span>
                {!isEdit && preview && (
                  <span className="text-fs-12 font-normal text-kn-text-2" title={`Pola: ${preview.pattern}`}>
                    {preview.designer_code} · {preview.parts?.CAT || "—"} · {preview.parts?.DCAT || "—"}
                  </span>
                )}
              </div>
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <Field label={<span className="flex items-center justify-between">Kategori Pattern * {manageBtn("pattern")}</span>}>
              <KNSelect data-testid="design-category-select" className="field" value={f.category_code}
                options={opts(patternCats)} placeholder="salur / batik / bunga / polkadot…" onValueChange={(v) => set("category_code", v)} searchable />
            </Field>
            <Field label={<span className="flex items-center justify-between">Kategori Design * {manageBtn("design")}</span>}>
              <KNSelect data-testid="design-dcategory-select" className="field" value={f.design_category_code}
                options={opts(designCats)} placeholder="allover / pinggiran" onValueChange={(v) => set("design_category_code", v)} searchable />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <Field label="Repeat (cm)">
              <DecimalInput className="field" data-testid="design-repeat-input" value={f.repeat_cm}
                onChange={(v) => set("repeat_cm", v)} placeholder="32" />
            </Field>
            <Field label="Jumlah screen">
              <input className="field" data-testid="design-screens-input" value={f.screen_count}
                onChange={(e) => set("screen_count", e.target.value)} placeholder="4" />
            </Field>
          </div>

          <Field label="Cerita / catatan desain">
            <textarea className="field" rows={2} data-testid="design-story-input" value={f.story}
              onChange={(e) => set("story", e.target.value)} placeholder="Contoh: inspirasi salur pelangi untuk koleksi lebaran" />
          </Field>
          <Field label="Tag (tersimpan — ketik sedikit lalu pilih)">
            <TagInput value={f.tags} onChange={(v) => set("tags", v)} testId="design-tags" />
          </Field>
          {!isEdit && (
            <p className="rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-action" data-testid="design-form-hint">
              Setelah disimpan: unggah berkas desain (boleh 1–7 file sekaligus) → <b>Ajukan</b>. Peruntukan produk ditentukan
              penilai saat ACC; setelah ACC Anda wajib mengunggah varian warna + mockup.
            </p>
          )}
        </div>
      </FormModal>
      {/* Pop-up saudara (bukan anak kartu): lapisan Esc/latar teratas = master kategori. */}
      {catModal && (
        <CategoryManagerModal designType={catModal} onClose={() => { setCatModal(null); loadCats(); }} />
      )}
    </>
  );
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">{label}</span>
      {children}
    </label>
  );
}
