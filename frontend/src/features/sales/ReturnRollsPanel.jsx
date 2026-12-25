/** Item & roll yang diretur (permintaan pemilik 23 Okt) — detail PER ROLL: qty, kondisi, alasan, checklist (hangtag
 *  hilang / sudah dipotong) & foto; keputusan Terima/Tolak per roll sebelum ACC oleh pemegang izin `decide_rolls`
 *  modul retur itu (dapat diatur di matriks akses). Roll ditolak keluar dari retur (scan, QC, nilai uang).
 *  Satu panel untuk retur pelanggan, retur ke supplier & retur antar-PT: pemanggil memetakan barisnya ke bentuk
 *  retur pelanggan (`quantity_returned`, `unit_price_est`, `line_total_est`, `roll_nos`) dan memberi URL-nya. */
import AttachmentGallery from "../../components/AttachmentThumb";
import { useMemo, useState } from "react";
import { Package } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import { Panel } from "../../components/DetailParts";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import QtyDual from "../../components/QtyDual";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { tandaHangtag } from "./returns/qc2Labels";
import { lengthAlt } from "../../utils/uom";   // 23 Okt — padanan yard↔meter

// UAT 24 Okt (audit UI tahap 2) — G2-15: kondisi di panel ini = LAPORAN AWAL saat retur dibuat; hasil QC per roll
// (mis. "Cacat ringan") ada di panel SPK. Dulu "minor" ikut tampil "Rusak"/"Baik" tanpa keterangan sumber.
export const COND_LABEL = { ok: ["success", "Baik"], minor: ["warning", "Cacat ringan"], damaged: ["warning", "Rusak"], major: ["danger", "Cacat berat"] };
const condBadge = (cond) => COND_LABEL[cond] || ["success", "Baik"];

/** Kondisi (laporan awal) + checklist satu roll dalam SATU sel — sama untuk roll aktif maupun yang ditolak.
 *  Fase 4 · R4 (L-06): dulu dua kolom terpisah (Kondisi · Checklist) yang ikut membuat tabel min 760 px. */
function CondCell({ d, cond }) {
  const [tone, label] = condBadge(cond);
  return (
    <span>
      <StatusBadge tone={tone} label={label} />
      {(tandaHangtag(d) || d.cut_by_customer) && <span className="mt-0.5 block text-fs-12 text-kn-warning-text">{[tandaHangtag(d), d.cut_by_customer && "Sudah dipotong"].filter(Boolean).join(", ")}</span>}
    </span>
  );
}

/** Foto bukti satu roll — thumbnail + lightbox di halaman yang sama (UAT 24 Okt P17). */
function PhotoCell({ d, photos, href }) {
  return (
    <AttachmentGallery items={photos.map((a) => ({ url: href(a), filename: a.filename, content_type: a.content_type }))}
      size={32} testId={`roll-photo-${d.roll_id || "x"}`} emptyText="—" />
  );
}

export default function ReturnRollsPanel({ ret, items, fullView, canDecide, estimatedValue, onChanged,
  decideUrl, attachmentHref, canReject = true, title = "Barang yang diretur", hint, testId = "return-items-panel",
  valueLabel = "Estimasi nilai retur (harga transaksi SO per satuan dasar; angka resmi = Nota Kredit)" }) {
  const href = attachmentHref || ((a) => `${API}/sales-returns/${ret.id}/attachments/${a.id}/download`);
  const [draft, setDraft] = useState({});   // { roll_id: { decision, reason } }
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const photos = useMemo(() => {
    const m = {};
    (ret.attachments || []).filter((a) => !a.is_deleted && a.roll_id).forEach((a) => { (m[a.roll_id] = m[a.roll_id] || []).push(a); });
    return m;
  }, [ret.attachments]);
  const pending = Object.entries(draft).filter(([, d]) => d.decision);

  async function save() {
    const bad = pending.filter(([, d]) => d.decision === "reject" && (d.reason || "").trim().length < 5);
    if (bad.length) { setErr("Isi alasan tolak (min. 5 huruf) untuk setiap roll yang ditolak."); return; }
    setBusy(true); setErr("");
    try {
      await axios.post(decideUrl || `${API}/sales-returns/${ret.id}/roll-decisions`,
        { decisions: pending.map(([roll_id, d]) => ({ roll_id, decision: d.decision, reason: (d.reason || "").trim() })) });
      setDraft({});
      onChanged?.();
    } catch (e) {
      setErr(apiErrorText(e, "Keputusan roll gagal disimpan."));
    } finally { setBusy(false); }
  }

  return (
    <Panel icon={Package} title={`${title} (${items.length} barang)`} testId={testId}>
      <div className="space-y-3">
        {items.map((item, i) => {
          const rolls = item.roll_ids || [];
          const det = item.roll_details || {};
          const nos = item.roll_nos || {};
          return (
            <div key={`${item.product_id}-${i}`} data-testid={`return-item-${i}`}>
              <div className="flex flex-wrap items-start justify-between gap-2 pb-2">
                <div className="min-w-0">
                  <p className="text-fs-13 font-semibold">{item.product_name || item.product_id}</p>
                  <p className="text-fs-12 text-kn-text-2">{item.sku || "—"}</p>
                </div>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-13 tabular-nums">
                  <span>Diklaim <b><QtyDual rolls={item.qty_rolls} measure={item.quantity_returned} unit={item.unit} compact /></b>
                    {lengthAlt(item.quantity_returned, item.unit) && <span className="text-kn-text-2"> {lengthAlt(item.quantity_returned, item.unit)}</span>}</span>
                  {fullView && item.unit_price_est != null && (
                    <span className="text-kn-text-2" data-testid={`return-item-value-${i}`}>{formatCurrency(item.unit_price_est)}/{item.unit} · <b className="text-kn-text">{formatCurrency(item.line_total_est)}</b></span>
                  )}
                </div>
              </div>
              {/* Fase 4 · R4 (L-06) — tabel roll = ResponsiveTable tanpa `min-width: 760` (dulu bergulir ke samping di
                  1440 px karena panel hanya 1,6/2,6 lebar layar): Kondisi + checklist satu kolom; di HP kartu per roll. */}
              <ResponsiveTable testId={`${testId}-rolls-${i}`} rowKey="key" cardFields={5}
                rows={[
                  ...rolls.map((rid) => ({ key: rid, kind: "active", rid, d: det[rid] || {} })),
                  ...(item.rejected_rolls || []).map((r) => ({ key: `rej-${r.roll_id}`, kind: "rejected", rid: r.roll_id, r, d: det[r.roll_id] || {} })),
                ]}
                rowTestId={(row) => (row.kind === "rejected" ? `return-roll-rejected-${row.rid}` : `return-roll-${row.rid}`)}
                empty={<span className="text-fs-13 text-kn-text-2">Baris tanpa roll. Kondisi {condBadge(item.condition)[1].toLowerCase()}, alasan: {item.reason || "—"}</span>}
                columns={[
                  { key: "roll", header: "Roll", mobile: "title", render: (row) => (row.kind === "rejected"
                    ? <span className="font-semibold text-kn-text-2 line-through">{row.r.roll_no}</span>
                    : <span className="font-semibold">{nos[row.rid] || row.rid}</span>) },
                  { key: "qty", header: "Jumlah", align: "right", priority: 2, render: (row) => (row.kind === "rejected"
                    ? <span className="tabular-nums text-kn-text-2 line-through">{formatQty(row.r.qty)} {row.r.unit}</span>
                    : <span className="tabular-nums">{formatQty((item.roll_qtys || {})[row.rid])} {item.unit}</span>) },
                  { key: "cond", header: <span title="Kondisi yang dilaporkan saat retur dibuat. Hasil QC aktual per roll ada di panel SPK.">Kondisi (laporan awal)</span>,
                    mobileLabel: "Kondisi (laporan awal)", priority: 3,
                    render: (row) => <CondCell d={row.d} cond={row.d.condition || item.condition} /> },
                  { key: "reason", header: "Alasan", priority: 4,
                    render: (row) => <span>{(row.kind === "rejected" ? row.d.reason : (row.d.reason || item.reason)) || "—"}</span> },
                  { key: "photo", header: "Foto", priority: 5,
                    render: (row) => <PhotoCell d={row.d} photos={photos[row.rid] || []} href={href} /> },
                  { key: "decision", header: "Keputusan", priority: 1, render: (row) => {
                    if (row.kind === "rejected") {
                      return <span><StatusBadge tone="danger" label={row.r.by_supplier ? "Ditolak supplier" : "Ditolak"} />
                        <span className="mt-0.5 block text-fs-12 text-kn-text-2">{[row.r.reason, row.r.by].filter(Boolean).join(", oleh ")}</span></span>;
                    }
                    const { rid, d } = row;
                    const dr = draft[rid] || {};
                    if (!canDecide) {
                      return d.decision === "accept" ? <StatusBadge tone="success" testId={`roll-decision-${rid}`} label="Diterima" /> : "—";
                    }
                    return (
                      <div className="min-w-[180px] space-y-1">
                        <FilterChips ariaLabel={`Keputusan roll ${nos[rid] || rid}`} className="chips-isian" value={dr.decision || d.decision || ""}
                          options={[{ key: "accept", label: "Terima", testId: `roll-accept-${rid}` }, ...(canReject ? [{ key: "reject", label: "Tolak", testId: `roll-reject-${rid}` }] : [])]}
                          onChange={(v) => setDraft((x) => ({ ...x, [rid]: { decision: v || "accept", reason: v === "reject" ? x[rid]?.reason || "" : "" } }))} />
                        {dr.decision === "reject" && (
                          <input className="field w-full" placeholder="Contoh: kain sudah dipotong"
                            aria-label={`Alasan tolak roll ${nos[rid] || rid}`}
                            data-testid={`roll-reject-reason-${rid}`} value={dr.reason || ""}
                            onChange={(e) => setDraft((x) => ({ ...x, [rid]: { ...x[rid], reason: e.target.value } }))} />
                        )}
                      </div>
                    );
                  } },
                ]} />
            </div>
          );
        })}
      </div>
      {fullView && estimatedValue != null && (
        <div className="mt-3 flex items-start justify-between gap-3 border-t border-kn-divider pt-2 text-fs-13" data-testid="return-estimated-value">
          <span className="text-kn-text-2">{valueLabel}</span>
          <b className="tabular-nums">{formatCurrency(estimatedValue)}</b>
        </div>
      )}
      {canDecide && (
        <div className="mt-3 space-y-2 border-t border-kn-divider pt-2">
          <p className="text-fs-13 text-kn-text-2">{hint || "Roll yang ditolak keluar dari retur dan tetap di pelanggan. Roll tanpa keputusan ikut disetujui saat retur disetujui."}</p>
          <ErrorNotice message={err} testId="roll-decisions-error" />
          <Button testId="roll-decisions-save" sibuk={busy} disabled={!pending.length} onClick={save}>Simpan keputusan roll ({pending.length})</Button>
        </div>
      )}
    </Panel>
  );
}
