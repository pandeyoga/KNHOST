/** RQC (spec §5.5(2), §10.2, §12) — isian putusan "boleh retur" untuk retur qc2: tanda hangtag/label hilang (centang
 *  "Sudah saya periksa" + catatan ≥ 5 huruf) dan perkiraan panjang roll yang dipotong pelanggan (boleh diubah pemutus,
 *  0 < x ≤ panjang Surat Jalan). Server memeriksa ulang (`TANDA_BELUM_DIPERIKSA`, `PERKIRAAN_DI_LUAR_BATAS`); layar
 *  menahan tombol Setujui lebih dulu supaya tidak ada permintaan setengah jalan.
 *
 *  `value = {ack_flags, ack_note, roll_qty_overrides: {roll_id: qty}}`. Pemakai: dialog Pusat Persetujuan & detail retur. */
import { useState } from "react";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import MediaLightbox from "../../../components/MediaLightbox";
import { API } from "../../../services/apiClient";
import { isQc2 } from "./qc2Labels";

export const CATATAN_MIN = 5;
export const EMPTY_QC2 = { ack_flags: false, ack_note: "", roll_qty_overrides: {} };

const num = (v) => (v === null || v === undefined || v === "" ? null : Number(v));

function claimed(ret) {
  return (ret?.items || []).flatMap((it) => (it.roll_ids || []).map((rid) => {
    const d = (it.roll_details || {})[rid] || {};
    return { rid, it, d, no: (it.roll_nos || {})[rid] || rid, unit: it.unit || "" };
  }));
}
export const flaggedRolls = (ret) => claimed(ret).filter((r) => r.d.hangtag_missing || r.d.label_missing);
export const cutRolls = (ret) => claimed(ret).filter((r) => r.d.cut_by_customer || r.d.est_length != null)
  .map((r) => ({ ...r, est: num(r.d.est_length) ?? num((r.it.roll_qtys || {})[r.rid]), max: Number(r.d.shipped_qty || 0) }));

export const batasText = (no, maks, unit) =>
  `Perkiraan panjang ${no} harus lebih dari 0 dan tidak lebih dari ${maks} ${unit} (panjang di Surat Jalan).`;

/** Galat batas per roll {roll_id: pesan} untuk perkiraan yang diubah. */
export function batasErrors(ret, value) {
  const out = {};
  for (const r of cutRolls(ret)) {
    const x = (value?.roll_qty_overrides || {})[r.rid];
    if (x === undefined) continue;
    if (!Number.isFinite(x) || x <= 0 || x > r.max + 1e-6) out[r.rid] = batasText(r.no, r.max, r.unit);
  }
  return out;
}

/** Alasan tombol Setujui ditahan ("" = boleh). */
export function qc2ApproveBlock(ret, value) {
  if (!isQc2(ret) || ret.status !== "pending_approval") return "";
  if (Object.keys(batasErrors(ret, value)).length) return "Perbaiki perkiraan panjang yang di luar batas.";
  if (flaggedRolls(ret).length && (!value?.ack_flags || String(value?.ack_note || "").trim().length < CATATAN_MIN))
    return `Centang "Sudah saya periksa" dan tulis catatan (minimal ${CATATAN_MIN} huruf) dulu.`;
  return "";
}

export const qc2Payload = (value) => ({
  ack_flags: !!value?.ack_flags, ack_note: String(value?.ack_note || "").trim(),
  roll_qty_overrides: { ...(value?.roll_qty_overrides || {}) },
});

/** Keadaan isian per retur (disetel ulang saat ganti retur, saat render — tanpa satu bingkai pun berisi retur lama). */
export function useQc2Approval(ret) {
  const [value, setValue] = useState(EMPTY_QC2);
  const [forId, setForId] = useState(ret?.id || "");
  if ((ret?.id || "") !== forId) { setForId(ret?.id || ""); setValue(EMPTY_QC2); }
  const active = isQc2(ret) && ret.status === "pending_approval";
  return { active, value, setValue, block: active ? qc2ApproveBlock(ret, value) : "", payload: () => qc2Payload(value) };
}

/** Foto bukti per roll (`attachments[]`, belum dihapus); kunci "" = foto untuk seluruh retur (G6-C: diambil satu kali). */
export function rollPhotos(ret) {
  const per = {};
  for (const a of ret?.attachments || []) {
    if (a.is_deleted) continue;
    const kunci = a.roll_id || "";
    (per[kunci] = per[kunci] || []).push({ id: a.id, filename: a.filename, content_type: a.content_type,
      url: `${API}/sales-returns/${ret.id}/attachments/${a.id}/download` });
  }
  return per;
}

function RollPhotos({ rolls, photos }) {
  const [open, setOpen] = useState(null);   // {items, index}
  const rows = [{ rid: "", no: "Semua barang" }, ...rolls].filter((r) => (photos[r.rid] || []).length);
  if (!rows.length) return null;
  return (
    <div data-testid="qc2-photos" className="space-y-1">
      <p className="text-kn-text-2">Foto dari toko</p>
      {rows.map((r) => (
        <div key={r.rid} className="flex flex-wrap items-center gap-2" data-testid={`qc2-photos-${r.rid ? r.no : "umum"}`}>
          <span className="w-24 font-semibold">{r.no}</span>
          {photos[r.rid].map((p, i) => (
            <AttachmentThumb key={p.id} item={p} size={48} testId={`qc2-photo-${p.id}`}
              onOpen={() => setOpen({ items: photos[r.rid], index: i })} />
          ))}
        </div>
      ))}
      {open && <MediaLightbox items={open.items} index={open.index} onClose={() => setOpen(null)} testId="qc2-photo-lightbox" />}
    </div>
  );
}

export default function Qc2ApprovalFields({ ret, value, onChange }) {
  const [drafts, setDrafts] = useState({});
  if (!isQc2(ret)) return null;
  const flags = flaggedRolls(ret);
  const cuts = cutRolls(ret);
  const photos = rollPhotos(ret);
  const rolls = claimed(ret);
  if (!flags.length && !cuts.length && !Object.keys(photos).length) return null;
  const errs = batasErrors(ret, value);
  const set = (patch) => onChange({ ...EMPTY_QC2, ...value, ...patch });
  const draftOf = (r) => (drafts[r.rid] !== undefined ? drafts[r.rid] : String(r.est ?? ""));

  function setEstimate(r, text) {
    setDrafts((d) => ({ ...d, [r.rid]: text }));
    const x = text.trim() === "" ? 0 : Number(text.replace(",", "."));
    const next = { ...(value?.roll_qty_overrides || {}) };
    if (Number.isFinite(x) && Math.abs(x - Number(r.est ?? NaN)) < 1e-9) delete next[r.rid];
    else next[r.rid] = Number.isFinite(x) ? x : 0;   // di luar batas → ditahan `batasErrors`
    set({ roll_qty_overrides: next });
  }

  return (
    <div className="space-y-2 rounded-lg border border-kn-divider bg-white p-3 text-fs-12" data-testid="qc2-approval-fields">
      <p className="font-semibold text-kn-text">Yang perlu diperiksa sebelum disetujui</p>
      {flags.length > 0 && (
        <div data-testid="qc2-flagged" className="space-y-1.5">
          <ul className="space-y-0.5">
            {flags.map((r) => (
              <li key={r.rid} data-testid={`qc2-flag-${r.no}`}>
                <span className="font-mono font-semibold">{r.no}</span>
                {r.d.hangtag_missing && <span className="ml-2 rounded bg-kn-warning-soft px-1.5 py-0.5 text-kn-warning-text">Hangtag hilang</span>}
                {r.d.label_missing && <span className="ml-2 rounded bg-kn-warning-soft px-1.5 py-0.5 text-kn-warning-text">Label hilang/rusak</span>}
              </li>
            ))}
          </ul>
          <label className="flex items-center gap-2">
            <input type="checkbox" data-testid="qc2-ack-flags" checked={!!value?.ack_flags}
              onChange={(e) => set({ ack_flags: e.target.checked })} />
            Sudah saya periksa
          </label>
          <textarea rows={2} data-testid="qc2-ack-note" value={value?.ack_note || ""} maxLength={500}
            onChange={(e) => set({ ack_note: e.target.value })}
            className="w-full rounded-lg border border-kn-field-border bg-white px-3 py-2 text-fs-12 outline-none focus:border-kn-action"
            placeholder={`Catatan pemeriksaan (minimal ${CATATAN_MIN} huruf)…`} />
        </div>
      )}
      <RollPhotos rolls={rolls} photos={photos} />
      {cuts.length > 0 && (
        <div data-testid="qc2-estimates" className="space-y-1">
          <p className="text-kn-text-2">Perkiraan panjang roll yang dipotong pelanggan — boleh diubah, paling panjang sama dengan Surat Jalan.</p>
          {cuts.map((r) => (
            <div key={r.rid} className="flex flex-wrap items-center gap-2">
              <span className="w-24 font-mono font-semibold">{r.no}</span>
              <input type="text" inputMode="decimal" data-testid={`qc2-est-${r.rid}`} value={draftOf(r)}
                onChange={(e) => setEstimate(r, e.target.value)}
                className="w-24 rounded-lg border border-kn-field-border bg-white px-2 py-1 text-right tabular-nums outline-none focus:border-kn-action" />
              <span className="text-kn-text-2">{r.unit} (Surat Jalan {r.max} {r.unit})</span>
              {errs[r.rid] && <span role="alert" data-testid={`qc2-est-error-${r.rid}`} className="w-full text-kn-danger-text">{errs[r.rid]}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
