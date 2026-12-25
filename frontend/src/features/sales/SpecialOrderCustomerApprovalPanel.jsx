/** Fase 2 OD — blok "Persetujuan Pelanggan" atas sample: ACC / minta revisi / tolak + catatan, tanggal, bukti, riwayat. */
import { useState } from "react";
import { Upload, UserCheck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import EmptyState from "../../components/EmptyState";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import KNDatePicker from "../../components/KNDatePicker";
import { Kotak } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import AttachmentGallery from "../../components/AttachmentThumb";   // UAT 24 Okt (P17)
import { fmtDate } from "./SpecialOrderShared";
import { formatDate, todayWib } from "../../utils/formatters";

const DEC = {
  acc: { label: "ACC", aksi: "Pelanggan ACC", tone: "success" },
  revisi: { label: "Minta revisi", aksi: "Minta revisi", tone: "warning" },
  tolak: { label: "Tolak", aksi: "Pelanggan menolak", tone: "danger" },
};
const Putusan = ({ d, testId }) => <StatusBadge testId={testId} tone={(DEC[d] || DEC.acc).tone} label={(DEC[d] || DEC.acc).label} />;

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
    } catch (e) { setErr(apiErrorText(e, "Keputusan pelanggan gagal disimpan.")); } finally { setBusy(false); }
  };

  const uploadMore = async (decId, fs) => {
    setBusy(true); setErr("");
    try {
      let latest = null;
      for (const f of fs) { const fd = new FormData(); fd.append("file", f); fd.append("decision_id", decId); latest = (await axios.post(`${API}/special-orders/${order.id}/customer-decision/evidence`, fd)).data.special_order; }
      if (latest) onUpdated?.(latest);
    } catch (e) { setErr(apiErrorText(e, "Bukti gagal diunggah.")); } finally { setBusy(false); }
  };

  if (!order.chain) return null;
  const basis = (review.samples || []).length > 1
    ? review.samples.map((s) => `${s.number} (${[(s.sample_types || []).join("+"), s.supplier_name].filter(Boolean).join(", ")})`).join(", ")
    : review.sample ? `sample ${review.sample.number}${review.sample.decision?.supplier_name ? `, pemenang ${review.sample.decision.supplier_name}` : ""}` : review.design ? `desain ${review.design.code} (ACC)` : "";

  return (
    <Kotak testId="od-customer-approval" ikon={UserCheck} judul="Keputusan pelanggan" kelasIsi="space-y-3 text-fs-13"
      kanan={order.customer_decision === "acc" && <StatusBadge testId="od-customer-status-acc" tone="success" label={`Pelanggan ACC ${formatDate(order.customer_decision_at)}`} />}>
      {!review.ready ? (
        <p className="text-kn-text-2" data-testid="od-customer-not-ready">
          {review.waiting_for?.length
            ? `Menunggu ${review.object === "proofing" ? "proofing kain" : "sample"} selesai diputus R&D: ${review.waiting_for.join(", ")}.`
            : "Belum ada sample yang diputus atau desain yang disetujui. Keputusan pelanggan bisa dicatat sesudah R&D selesai."}
        </p>
      ) : (
        <p data-testid="od-customer-basis">Yang diputus: {[review.object_label, basis].filter(Boolean).join(", ")}</p>
      )}
      {(review.proofing_rounds || []).length > 0 && (
        <p className="text-kn-text-2" data-testid="od-proofing-rounds">Ronde proofing: {review.proofing_rounds.map((r, i) => (
          <span key={r.number} data-testid={`od-proofing-round-${r.round}`}>{i > 0 ? ", " : ""}R{r.round} {r.number}{r.design_version ? ` artwork v${r.design_version}` : ""} ({r.status === "decided" ? "selesai" : "berjalan"})</span>
        ))}</p>
      )}
      {review.ready && !cancelled && order.customer_decision !== "acc" && (
        <p className="notice-bar warning" data-testid="od-customer-reminder">Menunggu keputusan pelanggan atas {review.object_label || "hasilnya"}.</p>
      )}

      {canDecide && !mode && (
        <div className="flex flex-wrap gap-2">
          {["tolak", "revisi", "acc"].map((k) => <Button key={k} jenis={k === "acc" ? "utama" : "biasa"} testId={`od-customer-${k}-button`} onClick={() => setMode(k)}>{DEC[k].aksi}</Button>)}
        </div>
      )}
      {mode && (
        <div className="space-y-3 rounded-md bg-kn-neutral-soft p-3" data-testid="od-customer-form">
          <p className="flex items-center gap-2">Catat keputusan: <Putusan d={mode} /></p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block"><span className="field-label">Tanggal keputusan</span><KNDatePicker className="w-full" clearable={false} value={date} onChange={setDate} data-testid="od-customer-date" /></label>
            <label className="block"><span className="field-label">Nama kontak pelanggan</span><input className="field w-full" value={contact} onChange={(e) => setContact(e.target.value)} placeholder="Contoh: Ibu Rina (purchasing)" data-testid="od-customer-contact" /></label>
          </div>
          <label className="block"><span className="field-label">{mode === "acc" ? "Catatan (opsional)" : mode === "revisi" ? "Apa yang harus diperbaiki (wajib)" : "Alasan penolakan (wajib)"}</span>
            <textarea className="textarea w-full" rows={2} value={note} onChange={(e) => setNote(e.target.value)} data-testid="od-customer-note"
              placeholder={mode === "acc" ? "Contoh: disetujui lewat WA, warna dan handfeel sesuai" : mode === "revisi" ? "Contoh: warna terlalu gelap" : ""} />
          </label>
          <label className="secondary-button w-fit cursor-pointer" data-testid="od-customer-evidence-label">
            <Upload size={14} aria-hidden="true" /> Bukti (foto, tangkapan layar, atau PDF){files.length ? `: ${files.length} berkas` : ""}
            <input type="file" multiple accept="image/*,.pdf" className="hidden" data-testid="od-customer-evidence" onChange={(e) => setFiles(Array.from(e.target.files || []))} />
          </label>
          {mode === "revisi" && <p className="text-kn-text-2">Sample baru dibuat otomatis dengan spesifikasi yang sama.</p>}
          {mode === "tolak" && <p className="text-kn-danger-text">Pesanan khusus ini akan dibatalkan.</p>}
          <ErrorNotice message={err} testId="od-customer-error" />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => { setMode(""); setErr(""); }} testId="od-customer-cancel">Batal</Button>
            <Button jenis="utama" sibuk={busy} disabled={mode !== "acc" && !note.trim()} onClick={submit} testId="od-customer-submit">Simpan keputusan</Button>
          </div>
        </div>
      )}
      {!mode && <ErrorNotice message={err} testId="od-customer-upload-error" />}

      {history.length === 0 ? <EmptyState compact title="Belum ada keputusan yang dicatat." testId="od-customer-history-empty" /> : (
        <ol className="divide-y divide-kn-divider border-t border-kn-divider" data-testid="od-customer-history">
          {[...history].reverse().map((d) => (
            <li key={d.id} className="space-y-1 py-2" data-testid={`od-customer-decision-${d.id}`}>
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Putusan d={d.decision} />
                <span>{formatDate(d.decided_at)}{d.contact_name ? `, ${d.contact_name}` : ""}</span>
              </p>
              <p className="text-fs-12 text-kn-text-2">
                {d.object_label && <span data-testid={`od-customer-decision-object-${d.id}`}>{d.object_label}, </span>}
                {[d.sample_number, d.design_code].filter(Boolean).map((x) => `${x}, `)}dicatat {d.recorded_by} {fmtDate(d.recorded_at)}
                {d.revision_sample_number ? `. Sample baru ${d.revision_sample_number}` : ""}
              </p>
              {d.note && <p>{d.note}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <AttachmentGallery size={48} testId={`od-customer-evidence-${d.id}`}
                  items={(d.evidence || []).map((f) => ({ url: `${API}/special-orders/${order.id}/customer-decision/evidence/${f.id}`,
                    filename: f.filename, content_type: f.content_type, caption: f.caption }))} />
                {canEdit && !locked && (
                  <label className="link-button cursor-pointer" data-testid={`od-customer-evidence-add-${d.id}`}>
                    <Upload size={14} aria-hidden="true" /> Tambah bukti
                    <input type="file" multiple accept="image/*,.pdf" className="hidden" onChange={(e) => { const fs = Array.from(e.target.files || []); if (fs.length) uploadMore(d.id, fs); e.target.value = ""; }} />
                  </label>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Kotak>
  );
}
