/**
 * SampleFinishModal — mode "finish": tandai Sample JADI (server menolak bila belum ada round ACC);
 * mode "deliver": catat Kirim Sample — tujuan WAJIB, tidak mungkin sebelum jadi.
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useState } from "react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { Field, Footer } from "./RndField";
import { DELIVER_LABEL } from "./sampleTypeMeta";
import { todayWib } from "../../utils/formatters";

export default function SampleFinishModal({ mode = "finish", sample, targets, busy, onClose, onConfirm, error = "" }) {
  const isFinish = mode === "finish";
  // Cek UI UAT v3 (S13) — tanggal kosong dulu jadi "hari ini" versi server (UTC): sample jadi 22 Okt WIB tercatat 21 Okt.
  // 15 Nov: bawaan = hari ini WIB (bukan zona perangkat).
  const [date, setDate] = useState(() => todayWib());
  const [note, setNote] = useState("");
  const [to, setTo] = useState("");
  const [toName, setToName] = useState("");
  const opts = targets && targets.length ? targets : Object.entries(DELIVER_LABEL).map(([value, label]) => ({ value, label }));
  const options = [{ value: "", label: "Pilih penerima" }, ...opts];
  const aksi = isFinish ? "Terima sampel fisik" : "Catat pengiriman";
  return (
    <FormModal open onClose={onClose} size="md" testId={isFinish ? "sample-finish-modal" : "sample-deliver-modal"} error={error}
      // UAT 24 Okt (audit UI tahap 2) — G5-45: satu nama aksi dari tombol sampai jendela.
      title={aksi} subtitle={sample?.number}
      footer={<Footer onClose={onClose} busy={busy} disabled={!isFinish && !to}
        testId={isFinish ? "sample-finish-confirm" : "sample-deliver-confirm"} confirmLabel={aksi}
        title={!isFinish && !to ? "Pilih penerimanya dulu" : ""}
        onConfirm={() => onConfirm(isFinish ? { date, note } : { to, to_name: toName, date, note })} />}>
      <div className="grid gap-4">
        {!isFinish && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Dikirim ke *">
              <KNSelect data-testid="sample-deliver-to" className="field" value={to} options={options} onValueChange={setTo} />
            </Field>
            <Field label="Nama penerima">
              <input className="field" data-testid="sample-deliver-name" value={toName} onChange={(e) => setToName(e.target.value)} placeholder="Boleh kosong" />
            </Field>
          </div>
        )}
        <Field label={isFinish ? "Tanggal diterima dari pemasok" : "Tanggal kirim"}>
          <KNDatePicker data-testid={isFinish ? "sample-finish-date" : "sample-deliver-date"} value={date} onChange={setDate} />
        </Field>
        <Field label="Catatan">
          <textarea className="field" rows={2} data-testid={isFinish ? "sample-finish-note" : "sample-deliver-note"} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Boleh kosong" />
        </Field>
      </div>
    </FormModal>
  );
}
