/**
 * RoundActionModal — dua peran: "submit" (setor hasil round: catatan + hasil ukur dinamis dari master
 * jenis + biaya; lampiran WAJIB sudah diunggah) dan "assess" (nilai hasil: acc | revisi | tolak + skor).
 */
import { useEffect, useMemo, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { Bagian } from "../purchasing/daftarBagian";
import { Field, Footer, Hint } from "./RndField";
import { measurementFieldsOf, measurementMeta, typeLabel } from "./sampleTypeMeta";
import { samplePerformers } from "./rndApi";
import DecimalInput from "../../components/DecimalInput";

const RESULT_OPTS = [
  { value: "acc", label: "ACC, diterima" },
  { value: "revisi", label: "Revisi, minta diperbaiki di ronde berikutnya" },
  { value: "tolak", label: "Tolak, pemasok ini tidak dilanjutkan" },
];

export default function RoundActionModal({ mode, sampleId, round, types, measurements, onClose, onConfirm, busy, error = "" }) {
  const isSubmit = mode === "submit";
  const [performers, setPerformers] = useState([]);
  const [performer, setPerformer] = useState("");
  useEffect(() => {
    if (isSubmit && sampleId) samplePerformers(sampleId).then((d) => setPerformers(d.items || [])).catch(() => setPerformers([]));
  }, [isSubmit, sampleId]);
  const typeCode = String(round?.type_code || "").toLowerCase();
  const fields = useMemo(() => measurementFieldsOf(typeCode, types), [typeCode, types]);
  const [note, setNote] = useState("");
  const [cost, setCost] = useState("");
  const [result, setResult] = useState("acc");
  const [score, setScore] = useState("");
  const [m, setM] = useState({});
  const setMeas = (k, v) => setM((p) => ({ ...p, [k]: v }));
  const nAttach = (round?.attachments || []).length;
  const missing = fields.filter((f) => String(m[f] ?? "").trim() === "");

  const confirm = () => {
    if (isSubmit) {
      onConfirm({ note, cost: cost || 0, performed_by_user_id: performer, measurements: Object.fromEntries(fields.map((k) => [k, String(m[k] ?? "").trim() === "" ? null : m[k]])) });
    } else {
      onConfirm({ result, score: score === "" ? null : score, note });
    }
  };

  return (
    <FormModal open onClose={onClose} size="md" testId="round-action-modal" error={error}
      title={isSubmit ? `Setor hasil ronde ${round?.round_no}` : `Nilai hasil ronde ${round?.round_no}`}
      subtitle={<span data-testid="round-modal-context">{typeLabel(typeCode, types)}, {round?.supplier_name || ""}</span>}
      footer={<Footer onClose={onClose} onConfirm={confirm} busy={busy} testId="round-modal-confirm"
        confirmLabel={isSubmit ? "Setor hasil" : "Simpan penilaian"} disabled={isSubmit && (!note.trim() || !performer)} />}>
      <div className="grid gap-4">
        {isSubmit ? (
          <>
            {nAttach ? <p className="text-fs-14 text-kn-text-2" data-testid="round-attach-hint">{nAttach} foto atau berkas bukti sudah diunggah.</p>
              : <Hint tone="warn" testId="round-attach-hint">Belum ada bukti. Unggah foto atau berkas hasilnya dulu di ronde ini, baru setor.</Hint>}
            <Field label="Dikerjakan oleh *">
              <KNSelect data-testid="round-performer-select" className="field" value={performer} placeholder="Pilih yang mengerjakan sample"
                options={performers.map((u) => ({ value: u.id, label: u.name }))} onValueChange={setPerformer} />
              <span className="mt-1 block text-fs-12 text-kn-text-2" data-testid="round-performer-hint">Orang yang mengerjakan samplenya. Nama Anda tercatat sebagai yang mengisi.</span>
            </Field>
            <Field label="Catatan hasil *">
              <textarea className="field" rows={3} data-testid="round-note-input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Contoh: warna sedikit lebih tua dari target, handfeel bagus" />
            </Field>
            <Bagian judul="Hasil ukur dan biaya">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" data-testid="round-meas-fields">
                {fields.map((key) => {
                  const meta = measurementMeta(key, measurements);
                  return (
                    <Field key={key} label={`${meta.label}${meta.unit ? `, ${meta.unit}` : ""}`}>
                      <input className="field" data-testid={`round-meas-${key}`} value={m[key] ?? ""} title={meta.hint || undefined}
                        onChange={(e) => setMeas(key, e.target.value)} placeholder={meta.min != null ? `${meta.min} sampai ${meta.max}` : ""} />
                    </Field>
                  );
                })}
                <Field label="Biaya sample, Rp"><MoneyInput className="field" testId="round-cost-input" value={cost} onChange={(v) => setCost(v)} placeholder="Boleh kosong" /></Field>
              </div>
              {missing.length > 0 && (
                <p className="mt-2 text-fs-12 text-kn-warning-text" data-testid="round-meas-missing">Belum diisi: {missing.map((k) => measurementMeta(k, measurements).label).join(", ")}. Semuanya wajib sebelum disetor.</p>
              )}
            </Bagian>
          </>
        ) : (
          <>
            <Field label="Hasil"><KNSelect data-testid="round-result-select" className="field" value={result} options={RESULT_OPTS} onValueChange={setResult} /></Field>
            <Field label={`Nilai 0 sampai 100${result === "acc" ? "" : ", boleh kosong"}`}><DecimalInput className="field" data-testid="round-score-input" value={score} onChange={setScore} placeholder="92" /></Field>
            <Field label="Catatan"><textarea className="field" rows={2} data-testid="round-assess-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Boleh kosong" /></Field>
          </>
        )}
      </div>
    </FormModal>
  );
}
