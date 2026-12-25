/** TemplatePicker — pilih template konten untuk mengisi form post baru; hapus template milik sendiri. */
import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { IconButton } from "../../components/Button";
import { KNSelect } from "../../components/KNSelect";
import { askConfirm } from "@/services/confirmService";
import { Field } from "../rnd/RndField";
import { mktApi } from "./marketingShared";
import { can } from "../../config/roles";

export default function TemplatePicker({ value, onApply, currentUser }) {
  const [rows, setRows] = useState([]);
  const load = () => mktApi.templates().then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  const cur = rows.find((t) => t.id === value);
  // PR-T7 (#16) — hapus = marketing.update + (pembuat ATAU marketing.delete) — aturan server `DELETE /marketing/templates`
  // sejak PR-T2 (dulu daftar nama peran Manager/Admin).
  const canDelete = cur && can(currentUser?.permissions, "marketing", "update")
    && (can(currentUser?.permissions, "marketing", "delete") || cur.created_by_id === currentUser?.id);

  const remove = async () => {
    const ok = await askConfirm({ title: `Hapus template "${cur.name}"?`, danger: true, testId: "mkt-template-delete-confirm" });
    if (!ok) return;
    await mktApi.deleteTemplate(cur.id);
    onApply(null);
    load();
  };

  if (!rows.length) return <p className="m-0 text-fs-12 text-kn-text-2" data-testid="mkt-template-empty">Belum ada template. Buka rincian konten, lalu pilih Simpan sebagai template.</p>;
  return (
    <div className="flex items-end gap-2" data-testid="mkt-template-picker">
      <div className="min-w-0 flex-1"><Field label="Mulai dari template">
        <KNSelect data-testid="mkt-template-select" className="field !w-full" value={value || ""}
          onValueChange={(v) => onApply(rows.find((t) => t.id === v) || null)}
          options={[{ value: "", label: "Tanpa template" }, ...rows.map((t) => ({ value: t.id, label: `${t.name}${t.used_count ? ` (dipakai ${t.used_count} kali)` : ""}` }))]} />
      </Field></div>
      {canDelete && <IconButton icon={Trash2} label="Hapus template" onClick={remove} testId="mkt-template-delete" />}
    </div>
  );
}
