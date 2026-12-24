/** L03 LN-034 — keputusan PIC atas uji ulang GAGAL: uji ulang, keputusan operasional, atau override (tetap GAGAL). */
import { useState } from "react";
import FormModal from "../../components/FormModal";
import { Field, Footer, Hint, PilihSatu } from "./RndField";

const ACTIONS = [
  { key: "retest", label: "Uji ulang", hint: "Uji sekali lagi ke pemasok yang sama." },
  { key: "operational_note", label: "Tindak lanjut lain", hint: "Tulis apa yang dilakukan dan dokumen mana yang kena." },
  { key: "override", label: "Tetap lanjut", hint: "Hasilnya tetap tercatat gagal." },
];

export default function PicDecisionModal({ sample, canOverride, onClose, onConfirm, busy, error = "" }) {
  const rv = sample.revalidation || {};
  const [action, setAction] = useState("retest");
  const [reason, setReason] = useState("");
  const [docs, setDocs] = useState("");
  const [scopeNote, setScopeNote] = useState("");
  const scope = action === "retest" ? {} : { documents: docs.split(",").map((d) => d.trim()).filter(Boolean), note: scopeNote };
  const body = { action, reason, scope };
  return (
    <FormModal open onClose={onClose} size="md" testId="pic-decision-modal" error={error}
      title="Putuskan uji ulang yang gagal" subtitle={[sample.number, rv.supplier_name, sample.product_sku].filter(Boolean).join(", ")}
      footer={<Footer onClose={onClose} onConfirm={() => onConfirm(body)} busy={busy} testId="pic-decision-confirm"
        confirmLabel="Simpan keputusan" disabled={reason.trim().length < 5} title={reason.trim().length < 5 ? "Tulis alasannya dulu" : ""} />}>
      <div className="grid gap-4">
        <Hint tone="danger" testId="pic-decision-fail-note">Temuan: {sample.decision?.note || "tidak ditulis"}</Hint>
        <PilihSatu label="Keputusan" testId="pic-action-picker" awalan="pic-action" value={action} onChange={setAction}
          options={ACTIONS.map((o) => (o.key === "override" && !canOverride ? { ...o, disabled: true, hint: "Anda belum punya izin untuk ini." } : o))} />
        <Field label="Alasan *">
          <textarea className="field" rows={2} data-testid="pic-decision-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Contoh: ganti benang lalu uji ulang" />
        </Field>
        {action !== "retest" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Nomor dokumen, pisahkan dengan koma">
              <input className="field" data-testid="pic-scope-documents" value={docs} onChange={(e) => setDocs(e.target.value)} placeholder="Contoh: PO-00012, MKO-00004" />
            </Field>
            <Field label="Catatan">
              <input className="field" data-testid="pic-scope-note" value={scopeNote} onChange={(e) => setScopeNote(e.target.value)} placeholder="Contoh: hanya stok lama" />
            </Field>
          </div>
        )}
      </div>
    </FormModal>
  );
}
