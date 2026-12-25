// G2-F (O10-2) — MD / Admin Gudang mencatat progres mitra di tengah jalan: persen selesai, jumlah yang sudah selesai,
// janji kirim baru (memperbarui perkiraan tiba "barang akan datang"), catatan. Tercatat di Riwayat SPK; tanpa jurnal.
// Izin server: `makloon_order.update` (tombol pembukanya disembunyikan bila tidak dipegang).
import { useState } from "react";
import { ClipboardCheck } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import { recordProgress, uploadProgressAttachment } from "./makloonApi";
import { MAKS_LAMPIRAN } from "./MkoProgressHistory";
import { formatDate } from "../../../utils/formatters";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

export default function MkoProgressModal({ row, onClose, onDone }) {
  const [pct, setPct] = useState(row.progress_pct ?? "");
  const [qty, setQty] = useState("");
  const [janji, setJanji] = useState("");
  const [note, setNote] = useState("");
  const [files, setFiles] = useState([]);       // lampiran opsional — diunggah sesudah catatan tersimpan
  const [saved, setSaved] = useState(false);    // catatan sudah tersimpan tetapi ada lampiran yang gagal
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const unit = row.output_unit || "";
  const submit = async () => {
    setErr("");
    const body = { note: note.trim() };
    if (String(pct).trim() !== "") {
      const p = parseDecimal(pct);
      if (!(p >= 0 && p <= 100)) { setErr("Persen selesai harus 0–100."); return; }
      body.progress_pct = p;
    }
    if (String(qty).trim() !== "") {
      const q = parseDecimal(qty);
      if (!(q >= 0)) { setErr("Jumlah selesai harus angka 0 atau lebih."); return; }
      body.qty_done = q;
    }
    if (janji) body.promised_date = janji;
    if (body.progress_pct === undefined && body.qty_done === undefined && !janji && !body.note) {
      setErr("Isi paling sedikit satu: persen selesai, jumlah yang sudah selesai, janji kirim baru, atau catatan.");
      return;
    }
    setBusy(true);
    let sudah = false;
    try {
      const j = await recordProgress(row.mko_id, row.seq, body);
      sudah = true;
      if (files.length) {
        const cat = ((j?.steps || []).find((x) => x.seq === row.seq)?.progress_notes || []).slice(-1)[0];
        const gagal = [];
        for (const f of files) {
          try { await uploadProgressAttachment(row.mko_id, row.seq, cat?.id, f); }
          catch (e2) { gagal.push(`${f.name} (${e2.response?.data?.detail || "gagal diunggah"})`); }
        }
        if (gagal.length) {
          // Catatan sudah tersimpan — jangan menyuruh mengetik ulang; lampiran bisa ditambah dari Riwayat progres.
          setSaved(true);
          setFiles([]);
          setErr(`Catatan progres tersimpan, tetapi lampiran belum terunggah: ${gagal.join("; ")}. Tutup lalu tambahkan dari Riwayat progres.`);
          return;
        }
      }
      onDone?.();
    } catch (e) {
      const d = e.response?.data?.detail;
      setErr(sudah ? "Catatan tersimpan, tetapi lampiran gagal diunggah." : (typeof d === "string" ? d : "Progres gagal dicatat."));
    } finally { setBusy(false); }
  };
  const pilihFile = (e) => {
    const baru = Array.from(e.target.files || []);
    e.target.value = "";
    if (files.length + baru.length > MAKS_LAMPIRAN) { setErr(`Paling banyak ${MAKS_LAMPIRAN} lampiran per catatan.`); return; }
    setErr("");
    setFiles([...files, ...baru]);
  };
  const batas = row.promised_date || row.due_date;
  return (
    <FormModal open onClose={saved ? () => onDone?.() : onClose} size="md" icon={ClipboardCheck} testId="mko-progress-modal" busy={busy} error={err}
      title={`Catat progres — ${row.mko_number} langkah ${row.seq}`}
      subtitle={`${row.stage_label || "Proses"} di ${row.makloon_name || "mitra"}`
        + (batas ? ` · ${row.promised_date ? "janji kirim" : "tenggat"} ${formatDate(batas)}` : " · tanpa tenggat")}
      onSubmit={saved ? () => onDone?.() : submit} submitLabel={saved ? "Tutup" : "Simpan progres"}
      submitTestId="mko-progress-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold">Persen selesai (%)
          <DecimalInput className="field mt-1" data-testid="mko-progress-pct" value={pct}
            onChange={setPct} placeholder="mis. 60" />
        </label>
        <label className="text-fs-12 font-semibold">Sudah selesai{unit ? ` (${unit})` : ""}
          <DecimalInput className="field mt-1" data-testid="mko-progress-qty" value={qty}
            onChange={setQty} placeholder="mis. 1200" />
        </label>
        <label className="text-fs-12 font-semibold">Janji kirim baru
          <KNDatePicker className="mt-1" data-testid="mko-progress-janji" value={janji} min={row.kirim_tanggal || undefined} onChange={(v) => setJanji(v || "")} />
        </label>
        <label className="text-fs-12 font-semibold sm:col-span-2">Catatan
          <textarea className="field mt-1" rows={2} maxLength={300} data-testid="mko-progress-note" value={note}
            onChange={(e) => setNote(e.target.value)} placeholder="mis. mesin tenun kedua menyusul, sisa dikirim Kamis" />
        </label>
        {!saved && (
          <div className="sm:col-span-2">
            <label className="text-fs-12 font-semibold">Lampiran (opsional, foto atau PDF, paling banyak {MAKS_LAMPIRAN})
              <input type="file" multiple className="field mt-1" data-testid="mko-progress-files"
                accept="image/jpeg,image/png,image/webp,image/gif,application/pdf" onChange={pilihFile} />
            </label>
            {files.length > 0 && (
              <ul className="mt-1 grid gap-0.5 text-fs-12" data-testid="mko-progress-file-list">
                {files.map((f, i) => (
                  <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-2">
                    <span className="truncate">{f.name}</span>
                    <button type="button" className="link-button" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Hapus</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </FormModal>
  );
}
