/** Fase 2 OD — blok "Persetujuan Pelanggan" atas sample: ACC / minta revisi / tolak + catatan, tanggal, bukti, riwayat. */
import { useState } from "react";
import { Check, Loader2, RotateCcw, Upload, UserCheck, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import KNDatePicker from "../../components/KNDatePicker";
import AttachmentGallery from "../../components/AttachmentThumb";   // UAT 24 Okt (P17)
import { fmtDate } from "./SpecialOrderShared";
import { formatDate, todayWib } from "../../utils/formatters";

const DEC = {
  acc: { label: "ACC", cls: "bg-kn-success-soft text-kn-success-text border-kn-success-text", icon: Check },
  revisi: { label: "Minta revisi", cls: "bg-kn-warning-soft text-kn-warning-text border-kn-warning-text", icon: RotateCcw },
  tolak: { label: "Tolak", cls: "bg-kn-danger-soft text-kn-danger-text border-kn-danger-text", icon: X },
};

export default function SpecialOrderCustomerApprovalPanel({ order, canEdit, onUpdated }) {
  const ch = order.chain || {};
  const review = ch.review || {};
  const history = order.customer_decisions || [];
  const locked = !!(order.pricing || {}).locked;
  const cancelled = order.status === "cancelled";
  const canDecide = canEdit && review.ready && !locked && !cancelled && order.customer_decision !== "acc";
  const [mode, setMode] = useState("");
  const [note, setNote] = useState("");
  const [date, setDate] = useState(todayWib());
  const [contact, setContact] = useState("");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const submit = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/special-orders/${order.id}/customer-decision`, { decision: mode, note, decided_at: date, contact_name: contact });
      const decId = r.data.decision?.id;
      let latest = r.data.special_order;
      for (const f of files) {
        const fd = new FormData(); fd.append("file", f); fd.append("decision_id", decId);
        const up = await axios.post(`${API}/special-orders/${order.id}/customer-decision/evidence`, fd);
        latest = up.data.special_order;
      }
      onUpdated?.(latest); setMode(""); setNote(""); setFiles([]); setContact("");
    } catch (e) { setErr(e.response?.data?.detail || "Gagal menyimpan keputusan pelanggan."); } finally { setBusy(false); }
  };

  const uploadMore = async (decId, fs) => {
    setBusy(true); setErr("");
    try {
      let latest = null;
      for (const f of fs) { const fd = new FormData(); fd.append("file", f); fd.append("decision_id", decId); latest = (await axios.post(`${API}/special-orders/${order.id}/customer-decision/evidence`, fd)).data.special_order; }
      if (latest) onUpdated?.(latest);
    } catch (e) { setErr(e.response?.data?.detail || "Unggah bukti gagal."); } finally { setBusy(false); }
  };

  if (!order.chain) return null;
  const basis = (review.samples || []).length > 1
    ? review.samples.map((s) => `${s.number} (${(s.sample_types || []).join("+")}${s.supplier_name ? ` · ${s.supplier_name}` : ""})`).join(", ")
    : review.sample ? `sample ${review.sample.number}${review.sample.decision?.supplier_name ? ` · pemenang ${review.sample.decision.supplier_name}` : ""}` : review.design ? `desain ${review.design.code} (ACC)` : "";

  return (
    <section className="section-card !p-3" data-testid="od-customer-approval">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1 text-fs-12 font-bold text-kn-text-2"><UserCheck size={12} /> Keputusan pelanggan (dicatat Sales){review.object_label ? ` · objek: ${review.object_label}` : ""}</p>
        {order.customer_decision === "acc" && <span className={`rounded-full border px-2 py-0.5 text-fs-12 font-bold ${DEC.acc.cls}`} data-testid="od-customer-status-acc">Pelanggan ACC · {formatDate(order.customer_decision_at)}</span>}
      </div>
      {!review.ready ? (
        <p className="rounded-lg border border-dashed border-kn-divider px-3 py-3 text-fs-12 text-kn-text-2" data-testid="od-customer-not-ready">
          {review.waiting_for?.length
            ? `Menunggu ${review.object === "proofing" ? "proofing kain" : "sample"} selesai diputus R&D: ${review.waiting_for.join(", ")}.`
            : "Belum ada sample yang diputus pemenang (atau desain ACC). Blok ini aktif setelah R&D menutup sampling."}
        </p>
      ) : (
        <p className="text-fs-12 text-kn-neutral" data-testid="od-customer-basis">Dasar keputusan: <b>{basis}</b></p>
      )}
      {(review.proofing_rounds || []).length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1 text-fs-12" data-testid="od-proofing-rounds">
          <span className="font-semibold text-kn-text-2">Ronde proofing:</span>
          {review.proofing_rounds.map((r) => (
            <span key={r.number} className={`rounded-full border px-2 py-px font-semibold ${r.status === "decided" ? "border-kn-success-text bg-kn-success-soft text-kn-success-text" : "border-kn-warning-text bg-kn-warning-soft text-kn-warning-text"}`} data-testid={`od-proofing-round-${r.round}`}>
              R{r.round} · {r.number}{r.design_version ? ` · artwork v${r.design_version}` : ""}
            </span>
          ))}
        </div>
      )}
      {review.ready && !cancelled && order.customer_decision !== "acc" && (
        <p className="mt-1.5 rounded-lg border border-kn-warning-text bg-kn-warning-soft px-2.5 py-1.5 text-fs-12 font-semibold text-kn-warning-text" data-testid="od-customer-reminder">
          Pengingat: menunggu keputusan pelanggan atas {review.object_label || "hasil"}.
        </p>
      )}

      {canDecide && !mode && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {Object.entries(DEC).map(([k, m]) => { const I = m.icon; return (
            <button key={k} type="button" className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-fs-12 font-bold ${m.cls}`} data-testid={`od-customer-${k}-button`} onClick={() => setMode(k)}><I size={12} /> {m.label}</button>
          ); })}
        </div>
      )}
      {mode && (
        <div className="mt-2 grid gap-2 rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5" data-testid="od-customer-form">
          <p className="text-fs-12 font-bold">Catat keputusan pelanggan: <span className={`rounded-full border px-2 py-px ${DEC[mode].cls}`}>{DEC[mode].label}</span></p>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="text-fs-12 font-semibold text-kn-text-2">Tanggal keputusan<KNDatePicker className="mt-0.5 w-full font-normal" clearable={false} value={date} onChange={setDate} data-testid="od-customer-date" /></label>
            <label className="text-fs-12 font-semibold text-kn-text-2">Nama kontak pelanggan<input className="input mt-0.5 w-full" value={contact} onChange={(e) => setContact(e.target.value)} placeholder="mis. Ibu Rina (purchasing)" data-testid="od-customer-contact" /></label>
          </div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Catatan {mode !== "acc" && <span className="text-kn-danger-text">*wajib</span>}
            <textarea className="textarea mt-0.5 w-full" rows={2} value={note} onChange={(e) => setNote(e.target.value)} data-testid="od-customer-note"
              placeholder={mode === "acc" ? "mis. disetujui via WA, warna & handfeel sesuai" : mode === "revisi" ? "apa yang harus diperbaiki (warna terlalu gelap, handfeel kurang lembut…)" : "alasan penolakan"} />
          </label>
          <label className="secondary-button w-fit cursor-pointer !py-1 text-fs-12" data-testid="od-customer-evidence-label">
            <Upload size={12} /> Bukti (foto / screenshot WA / PDF) {files.length ? `· ${files.length} berkas` : ""}
            <input type="file" multiple accept="image/*,.pdf" className="hidden" data-testid="od-customer-evidence" onChange={(e) => setFiles(Array.from(e.target.files || []))} />
          </label>
          {mode === "revisi" && <p className="text-fs-12 text-kn-warning-text">Sample baru dibuat otomatis dengan spesifikasi yang sama.</p>}
          {mode === "tolak" && <p className="text-fs-12 text-kn-danger-text">Pesanan khusus ini akan dibatalkan.</p>}
          {err && <p className="text-fs-12 text-kn-danger-text" data-testid="od-customer-error">{err}</p>}
          <div className="flex gap-2">
            <button type="button" className="primary-button !py-1 text-fs-12" disabled={busy || (mode !== "acc" && !note.trim())} onClick={submit} data-testid="od-customer-submit">{busy ? <Loader2 size={12} className="spin" /> : <Check size={12} />} Simpan keputusan</button>
            <button type="button" className="secondary-button !py-1 text-fs-12" disabled={busy} onClick={() => { setMode(""); setErr(""); }} data-testid="od-customer-cancel">Batal</button>
          </div>
        </div>
      )}
      {!mode && err && <p className="mt-1 text-fs-12 text-kn-danger-text">{err}</p>}

      <div className="mt-3">
        <p className="mb-1 text-fs-12 font-bold text-kn-text-2">Riwayat keputusan pelanggan · {history.length}</p>
        {history.length === 0 ? <p className="text-fs-12 text-kn-text-2" data-testid="od-customer-history-empty">belum ada keputusan tercatat</p> : (
          <ol className="grid gap-1.5" data-testid="od-customer-history">
            {[...history].reverse().map((d) => { const m = DEC[d.decision] || DEC.acc; return (
              <li key={d.id} className="rounded-lg border border-kn-divider p-2 text-fs-12" data-testid={`od-customer-decision-${d.id}`}>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className={`rounded-full border px-2 py-px text-fs-12 font-bold ${m.cls}`}>{m.label}</span>
                  {d.object_label && <span className="rounded-full bg-kn-action-soft px-2 py-px text-fs-12 font-semibold text-kn-action" data-testid={`od-customer-decision-object-${d.id}`}>{d.object_label}</span>}
                  <b>{formatDate(d.decided_at)}</b>
                  {d.contact_name && <span className="text-kn-text-2">· {d.contact_name}</span>}
                  <span className="text-kn-text-2">· dicatat {d.recorded_by} {fmtDate(d.recorded_at)}</span>
                  {d.sample_number && <span className="font-mono text-kn-text-2">· {d.sample_number}</span>}
                  {d.design_code && <span className="font-mono text-kn-text-2">· {d.design_code}</span>}
                  {d.revision_sample_number && <span className="rounded-full bg-kn-warning-soft px-2 py-px text-fs-12 font-bold text-kn-warning-text">→ sample baru {d.revision_sample_number}</span>}
                </div>
                {d.note && <p className="mt-1 text-kn-neutral">{d.note}</p>}
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  <AttachmentGallery size={48} testId={`od-customer-evidence-${d.id}`}
                    items={(d.evidence || []).map((f) => ({ url: `${API}/special-orders/${order.id}/customer-decision/evidence/${f.id}`,
                      filename: f.filename, content_type: f.content_type, caption: f.caption }))} />
                  {canEdit && !locked && (
                    <label className="cursor-pointer rounded-md border border-dashed border-kn-divider px-2 py-1 text-fs-12 text-kn-text-2 hover:border-kn-action" data-testid={`od-customer-evidence-add-${d.id}`}>
                      <Upload size={10} className="inline" /> tambah bukti
                      <input type="file" multiple accept="image/*,.pdf" className="hidden" onChange={(e) => { const fs = Array.from(e.target.files || []); if (fs.length) uploadMore(d.id, fs); e.target.value = ""; }} />
                    </label>
                  )}
                </div>
              </li>
            ); })}
          </ol>
        )}
      </div>
    </section>
  );
}
