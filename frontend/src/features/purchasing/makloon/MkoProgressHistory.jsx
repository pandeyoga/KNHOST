// G4-D (N10-06, O10-2) — riwayat catatan progres satu SPK: siapa, kapan, isi (persen, jumlah selesai, janji kirim, catatan)
// dan lampiran opsional (foto/PDF, dibuka di lightbox bersama). Pemegang `makloon_order.update` bisa menambah lampiran
// ke catatan yang masih punya ruang (paling banyak 3 per catatan). Tanpa angka uang.
import { useCallback, useEffect, useState } from "react";
import { Loader2, Paperclip } from "lucide-react";
import DetailPopup from "../../../components/DetailPopup";
import MediaLightbox from "../../../components/MediaLightbox";
import { fetchProgressHistory, progressAttachmentUrl, uploadProgressAttachment } from "./makloonApi";
import { formatDate, formatDateTime, formatQty } from "../../../utils/formatters";

export const MAKS_LAMPIRAN = 3;

export default function MkoProgressHistory({ mkoId, mkoNumber, canAttach, onClose, onChanged }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [viewer, setViewer] = useState(null);

  const load = useCallback(() => fetchProgressHistory(mkoId)
    .then((j) => { setData(j); setErr(""); })
    .catch((e) => setErr(e.response?.data?.detail || "Riwayat progres gagal dimuat.")), [mkoId]);
  useEffect(() => { load(); }, [load]);

  const unggah = async (c, file) => {
    if (!file) return;
    setBusy(c.id);
    try {
      await uploadProgressAttachment(mkoId, c.seq, c.id, file);
      await load();
      onChanged?.();
    } catch (e) {
      setErr(e.response?.data?.detail || "Lampiran gagal diunggah.");
    } finally { setBusy(""); }
  };

  const lihat = (c, a) => setViewer({
    index: Math.max(0, c.lampiran.findIndex((x) => x.id === a.id)),
    items: c.lampiran.map((x) => ({ url: progressAttachmentUrl(mkoId, c.id, x.id), filename: x.filename,
      content_type: x.content_type })),
  });

  return (
    <DetailPopup open onClose={onClose} testId="mko-progress-history" title={`Riwayat progres — ${mkoNumber}`}
      subtitle="Catatan progres mitra di tengah proses, terbaru dulu. Tidak membuat jurnal dan tidak mengubah stok.">
      {err && <p className="mb-2 text-fs-12 text-kn-danger-text" data-testid="mko-progress-history-error">{err}</p>}
      {!data && !err ? (
        <p className="flex items-center gap-2 text-fs-12 text-kn-text-2"><Loader2 size={14} className="spin" /> Memuat riwayat…</p>
      ) : data && data.catatan.length === 0 ? (
        <p className="text-fs-12 text-kn-text-2" data-testid="mko-progress-history-empty">Belum ada catatan progres untuk SPK ini.</p>
      ) : data && (
        <ol className="grid gap-2" data-testid="mko-progress-history-list">
          {data.catatan.map((c) => (
            <li key={c.id} className="rounded-lg border border-kn-divider p-2.5" data-testid={`mko-progress-note-${c.id}`}>
              <p className="flex flex-wrap items-center justify-between gap-1 text-fs-12 text-kn-text-2">
                <span><b className="text-kn-text">{c.by || "—"}</b> · {formatDateTime(c.at)}</span>
                <span>Langkah {c.seq} · {c.stage_label || "proses"} · {c.makloon_name || "mitra"}</span>
              </p>
              <p className="mt-1 text-fs-13">
                {c.pct != null && <b>{formatQty(c.pct)}% selesai</b>}
                {c.qty_done != null && <>{c.pct != null ? " · " : ""}{formatQty(c.qty_done)} {c.output_unit} sudah selesai</>}
                {c.promised_date && <>{c.pct != null || c.qty_done != null ? " · " : ""}janji kirim <b>{formatDate(c.promised_date)}</b></>}
              </p>
              {c.note && <p className="mt-0.5 text-fs-13" data-testid={`mko-progress-note-text-${c.id}`}>{c.note}</p>}
              {(c.lampiran.length > 0 || canAttach) && (
                <p className="mt-1.5 flex flex-wrap items-center gap-2 text-fs-12">
                  {c.lampiran.map((a) => (
                    <button key={a.id} type="button" className="link-button" data-testid={`mko-progress-att-${a.id}`}
                      onClick={() => lihat(c, a)}><Paperclip size={12} /> {a.filename}</button>
                  ))}
                  {canAttach && c.lampiran.length < MAKS_LAMPIRAN && (
                    <label className="link-button cursor-pointer" data-testid={`mko-progress-add-att-${c.id}`}>
                      {busy === c.id ? "Mengunggah…" : "+ Lampiran"}
                      <input type="file" accept="image/jpeg,image/png,image/webp,image/gif,application/pdf" className="sr-only"
                        data-testid={`mko-progress-file-${c.id}`} disabled={busy === c.id}
                        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; unggah(c, f); }} />
                    </label>
                  )}
                </p>
              )}
            </li>
          ))}
        </ol>
      )}
      {viewer && <MediaLightbox items={viewer.items} index={viewer.index} onClose={() => setViewer(null)}
        testId="mko-progress-lightbox" />}
    </DetailPopup>
  );
}
