// G2-F (O10-2) — MD / Admin Gudang mencatat progres mitra di tengah jalan: persen selesai, jumlah yang sudah selesai,
// janji kirim baru (memperbarui perkiraan tiba "barang akan datang"), catatan. Tercatat di Riwayat SPK; tanpa jurnal.
// Izin server: `makloon_order.update` (tombol pembukanya disembunyikan bila tidak dipegang).
import { useState } from "react";
import { ClipboardCheck } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { recordProgress } from "./makloonApi";
import { formatDate } from "../../../utils/formatters";

export default function MkoProgressModal({ row, onClose, onDone }) {
  const [pct, setPct] = useState(row.progress_pct ?? "");
  const [qty, setQty] = useState("");
  const [janji, setJanji] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const unit = row.output_unit || "";
  const submit = async () => {
    setErr("");
    const body = { note: note.trim() };
    if (String(pct).trim() !== "") {
      const p = parseFloat(String(pct).replace(",", "."));
      if (!(p >= 0 && p <= 100)) { setErr("Persen selesai harus 0–100."); return; }
      body.progress_pct = p;
    }
    if (String(qty).trim() !== "") {
      const q = parseFloat(String(qty).replace(",", "."));
      if (!(q >= 0)) { setErr("Jumlah selesai harus angka 0 atau lebih."); return; }
      body.qty_done = q;
    }
    if (janji) body.promised_date = janji;
    if (body.progress_pct === undefined && body.qty_done === undefined && !janji && !body.note) {
      setErr("Isi paling sedikit satu: persen selesai, jumlah yang sudah selesai, janji kirim baru, atau catatan.");
      return;
    }
    setBusy(true);
    try {
      await recordProgress(row.mko_id, row.seq, body);
      onDone?.();
    } catch (e) {
      const d = e.response?.data?.detail;
      setErr(typeof d === "string" ? d : "Progres gagal dicatat.");
    } finally { setBusy(false); }
  };
  const batas = row.promised_date || row.due_date;
  return (
    <FormModal open onClose={onClose} size="md" icon={ClipboardCheck} testId="mko-progress-modal" busy={busy} error={err}
      title={`Catat progres — ${row.mko_number} langkah ${row.seq}`}
      subtitle={`${row.stage_label || "Proses"} di ${row.makloon_name || "mitra"}`
        + (batas ? ` · ${row.promised_date ? "janji kirim" : "tenggat"} ${formatDate(batas)}` : " · tanpa tenggat")}
      onSubmit={submit} submitLabel="Simpan progres" submitTestId="mko-progress-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold">Persen selesai (%)
          <input className="field mt-1" data-testid="mko-progress-pct" inputMode="decimal" value={pct}
            onChange={(e) => setPct(e.target.value)} placeholder="mis. 60" />
        </label>
        <label className="text-fs-12 font-semibold">Sudah selesai{unit ? ` (${unit})` : ""}
          <input className="field mt-1" data-testid="mko-progress-qty" inputMode="decimal" value={qty}
            onChange={(e) => setQty(e.target.value)} placeholder="mis. 1200" />
        </label>
        <label className="text-fs-12 font-semibold">Janji kirim baru
          <input className="field mt-1" type="date" data-testid="mko-progress-janji" value={janji}
            min={row.kirim_tanggal || undefined} onChange={(e) => setJanji(e.target.value)} />
        </label>
        <label className="text-fs-12 font-semibold sm:col-span-2">Catatan
          <textarea className="field mt-1" rows={2} maxLength={300} data-testid="mko-progress-note" value={note}
            onChange={(e) => setNote(e.target.value)} placeholder="mis. mesin tenun kedua menyusul, sisa dikirim Kamis" />
        </label>
      </div>
    </FormModal>
  );
}
