// G2-F (N10-03, N10-06) — satu baris tenggat · janji kirim · progres terakhir di kartu langkah rincian SPK. Tenggat dipasang
// server saat bahan dikirim (tanggal kirim + lead time langkah/kontrak/mitra); langkah tanpa lead time tidak bertenggat.
// G4-D — tautan "Riwayat progres" membuka semua catatan langkah itu (siapa, kapan, isi, lampiran).
import { useState } from "react";
import { formatDate, formatQty, todayWib, wibDate } from "../../../utils/formatters";
import MkoProgressHistory from "./MkoProgressHistory";

const DASAR = { langkah: "lead time langkah", kontrak: "lead time kontrak", mitra: "lead time mitra" };

function hariAntara(a, b) {
  return Math.round((new Date(`${b}T00:00:00Z`) - new Date(`${a}T00:00:00Z`)) / 86400000);
}

export default function MkoStepDeadline({ step, mkoId = "", mkoNumber = "" }) {
  const [buka, setBuka] = useState(false);
  const due = step.due_date || "";
  if (!due && !step.promised_date && !(step.progress_notes || []).length) return null;
  const notes = step.progress_notes || [];
  const last = notes[notes.length - 1];
  let keadaan = "";
  if (due && step.status === "issued") {
    const sisa = hariAntara(todayWib(), due);
    keadaan = sisa < 0 ? `lewat ${-sisa} hari` : (sisa === 0 ? "hari ini" : `${sisa} hari lagi`);
  } else if (due && step.status === "received" && step.received_at) {
    const telat = hariAntara(due, wibDate(step.received_at));
    keadaan = telat > 0 ? `diterima terlambat ${telat} hari` : "diterima tepat waktu";
  }
  return (
    <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`mko-step-deadline-${step.seq}`}>
      {due && <>Tenggat <b>{formatDate(due)}</b>{step.due_basis ? ` (${DASAR[step.due_basis] || step.due_basis}` : ""}
        {step.due_lead_days ? ` ${step.due_lead_days} hari)` : step.due_basis ? ")" : ""}{keadaan ? ` · ${keadaan}` : ""}</>}
      {step.promised_date && <>{due ? " · " : ""}janji kirim <b>{formatDate(step.promised_date)}</b></>}
      {last && <>{" · "}progres {last.pct != null ? `${formatQty(last.pct)}%` : "dicatat"}
        {last.qty_done != null ? ` (${formatQty(last.qty_done)} ${step.output_unit || ""} selesai)` : ""}
        {last.note ? ` — ${last.note}` : ""} · {last.by}</>}
      {last && mkoId && (
        <>{" · "}<button type="button" className="link-button" data-testid={`mko-step-riwayat-${step.seq}`}
          onClick={() => setBuka(true)}>Riwayat progres ({notes.length})</button></>
      )}
      {buka && <MkoProgressHistory mkoId={mkoId} mkoNumber={mkoNumber} canAttach={false} onClose={() => setBuka(false)} />}
    </p>
  );
}
