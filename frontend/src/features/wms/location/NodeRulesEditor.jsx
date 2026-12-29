/**
 * Fungsi area dan aturan isi satu baris, rak, tingkat, atau kotak. Aturan anak digabung dengan aturan induknya (anak tidak bisa
 * membuka larangan induk). PREP-C: zona punya bentuk simpan; semua tingkat punya batas artikel dan PT pemilik.
 */
import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import KNSelect from "../../../components/KNSelect";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { FUNCTION_LABEL, FUNCTION_OPTIONS, ZONE_FORM_OPTIONS, ruleSummary } from "./locUtils";
import useRuleRefs from "./useRuleRefs";
import { Centang, KelompokCentang } from "../formParts";

const FABRICS = ["woven", "knit"];

export default function NodeRulesEditor({ node, onChange, testId, kind = "", judul = "", canEdit = true }) {
  const [open, setOpen] = useState(false);
  const r = node.rules || {};
  const refs = useRuleRefs(open);
  const { options } = useDomainEnums();
  const active = options("grade").map((o) => o.value);
  const GRADES = [...active, ...(r.grades || []).filter((g) => !active.includes(g))];
  const set = (patch) => onChange({ ...node, rules: { ...r, ...patch } });
  const toggle = (key, v) => {
    const cur = r[key] || [];
    set({ [key]: cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v] });
  };
  const teks = [node.function && node.function !== "storage" && FUNCTION_LABEL[node.function], ruleSummary(r)].filter(Boolean).join(", ");
  const pilihBanyak = (judul, items, key, tid) => (
    <KelompokCentang judul={judul} items={items} nilai={r[key] || []} onToggle={(g) => toggle(key, g)} testIdOf={(g) => `${tid}-${g}`} disabled={!canEdit} />
  );
  const tunggal = (g) => ({ key: g, label: g });
  return (
    <>
      <Button kecil jenis="teks" icon={SlidersHorizontal} testId={`${testId}-rules-toggle`} onClick={() => setOpen(true)}>{teks || (canEdit ? "Aturan isi" : "Tanpa aturan isi")}</Button>
      <DetailPopup open={open} onClose={() => setOpen(false)} testId={`${testId}-rules-panel`} maxWidth="max-w-lg" title={`Aturan isi ${judul}`.trim()}
        subtitle={`Berlaku untuk semua isi di bawahnya, digabung dengan aturan induknya. ${canEdit ? "Tersimpan setelah Anda menekan Simpan di jendela sebelumnya." : "Untuk mengubahnya, minta Admin Gudang."}`}
        footer={<Button jenis={canEdit ? "utama" : "biasa"} onClick={() => setOpen(false)} testId={`${testId}-rules-done`}>{canEdit ? "Selesai" : "Tutup"}</Button>}>
        <div className="space-y-4 text-fs-13">
          <label className="block"><span className="field-label">Fungsi area</span>
            <KNSelect data-testid={`${testId}-function`} value={node.function || ""} options={FUNCTION_OPTIONS} disabled={!canEdit}
              onValueChange={(v) => onChange({ ...node, function: v })} className="field w-full" />
          </label>
          {kind === "zone" && (
            <label className="block"><span className="field-label">Bentuk simpan baris ini</span>
              <KNSelect data-testid={`${testId}-storage-form`} value={node.storage_form || ""} options={ZONE_FORM_OPTIONS} disabled={!canEdit}
                onValueChange={(v) => onChange({ ...node, storage_form: v })} className="field w-full" />
            </label>
          )}
          <label className="block"><span className="field-label">Kategori yang boleh (pisahkan dengan koma)</span>
            <input data-testid={`${testId}-categories`} defaultValue={(r.categories || []).join(", ")} disabled={!canEdit}
              onBlur={(e) => set({ categories: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })}
              placeholder="Kosong berarti semua" className="field w-full" />
          </label>
          {pilihBanyak("Grade yang boleh", GRADES.map(tunggal), "grades", `${testId}-grade`)}
          {pilihBanyak("Jenis kain yang boleh", FABRICS.map(tunggal), "fabric_types", `${testId}-fabric`)}
          <div>
            <span className="field-label">Artikel yang boleh</span>
            <KNSelect data-testid={`${testId}-template-add`} value="" placeholder="Tambah artikel" searchable aria-label="Tambah artikel" disabled={!canEdit}
              options={refs.templates.filter((t) => !(r.template_ids || []).includes(t.value))}
              onValueChange={(v) => v && toggle("template_ids", v)} className="field w-full" />
            <div className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1">
              {(r.template_ids || []).map((t) => <Centang key={t} checked disabled={!canEdit} label={(refs.templates.find((x) => x.value === t) || {}).label || "Artikel"}
                onChange={() => toggle("template_ids", t)} testId={`${testId}-template-${t}`} />)}
            </div>
          </div>
          {pilihBanyak("PT pemilik yang boleh", refs.owners.map((o) => ({ key: o.value, label: o.label })), "owner_entity_ids", `${testId}-owner`)}
          <div>
            <span className="field-label">Isi satu rak</span>
            <div className="flex flex-wrap gap-x-5 gap-y-1">
              <Centang label="Hanya satu barang" checked={!!r.single_sku} disabled={!canEdit} onChange={(e) => set({ single_sku: e.target.checked })} testId={`${testId}-single-sku`} />
              <Centang label="Hanya satu lot" checked={!!r.single_lot} disabled={!canEdit} onChange={(e) => set({ single_lot: e.target.checked })} testId={`${testId}-single-lot`} />
            </div>
          </div>
        </div>
      </DetailPopup>
    </>
  );
}
