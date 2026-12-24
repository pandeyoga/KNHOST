/**
 * PoStageModal — FASE P · pop-up **menandai satu tahap** PO di papan per lini.
 *
 * TIGA KEPUTUSAN YANG SENGAJA
 * ===========================
 * 1. **Pop-up, bukan klik-langsung-ubah.** Menandai "celup selesai" adalah
 *    pernyataan yang tercatat namanya di dokumen (user story P-2: *"tercatat siapa
 *    & kapan"*). Satu klik tanpa konfirmasi membuat salah-klik menjadi jejak
 *    palsu yang harus dibatalkan orang lain.
 * 2. **Memakai `FormModal` bersama** — bukan modal sendiri. Dengan begitu Esc,
 *    backdrop, fokus awal, dan tempat galat mengikuti standar yang dijaga
 *    `INV-UI-01`/`INV-UI-03`/`INV-UI-10`. Modal yang memasang pendengar Esc
 *    sendiri pernah membuat isian pengguna hilang (pelajaran FASE U).
 * 3. **Galat tampil DI DALAM pop-up.** Aturan INV-UI-03 C: menaruh galat di bilah
 *    halaman (di belakang lapisan modal) membuat tombol tampak "tidak melakukan
 *    apa-apa" — kelas bug yang sudah pernah dilaporkan pemilik.
 */
import { useEffect, useState } from "react";

import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { Isian } from "./daftarBagian";
import { STAGE_STATUS_LABEL, apiText, longDateTime, setStage } from "./poBoardApi";

export default function PoStageModal({ open, row, stage, onClose, onSaved }) {
  const [status, setStatus] = useState("done");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    // Nilai awal = langkah BERIKUTNYA yang wajar, bukan status sekarang: orang
    // membuka pop-up ini untuk MENGUBAH sesuatu.
    setStatus(stage?.status === "in_progress" ? "done"
      : stage?.status === "done" ? "in_progress" : "in_progress");
    setNote("");
    setError("");
  }, [open, stage?.code, stage?.status]);

  if (!open || !row || !stage) return null;

  const options = Object.entries(STAGE_STATUS_LABEL).map(([value, label]) => ({ value, label }));

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const updated = await setStage(row.po_id, { stage_code: stage.code, status, note });
      onSaved?.(updated);
      onClose?.();
    } catch (e) {
      setError(apiText(e, "Tahap belum tersimpan. Coba lagi."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormModal open={open} onClose={onClose} size="sm" testId="po-stage-modal" title={`Tahap ${stage.label}`} subtitle={`${row.po_number}, ${row.items_label || "—"}`}
      onSubmit={submit} submitLabel="Simpan tahap" submitTestId="po-stage-submit" cancelTestId="po-stage-cancel" busy={busy} error={error}>
      <div className="grid gap-4">
        <p className="text-fs-14">Sekarang: <b data-testid="po-stage-current">{STAGE_STATUS_LABEL[stage.status] || stage.status}</b>
          <span className="block text-fs-12 text-kn-text-2">{[stage.by, stage.by && stage.at && longDateTime(stage.at), stage.note].filter(Boolean).join(", ")}</span></p>
        <Isian label="Menjadi"><KNSelect value={status} onValueChange={setStatus} options={options} className="field" data-testid="po-stage-status" /></Isian>
        <Isian label="Keterangan"><input data-testid="po-stage-note" className="field" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Boleh kosong. Contoh: celup ulang karena warna terlalu tua" /></Isian>
      </div>
    </FormModal>
  );
}
