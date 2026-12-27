import { AttachmentThumb } from "../../components/AttachmentThumb";
import MediaLightbox from "../../components/MediaLightbox";
import { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatDate, formatQty } from "../../utils/formatters";
import ReturnCameraButton from "./ReturnCameraButton";

const STAGE = {
  awaiting_release: ["Menunggu lepas karantina", "neutral"],
  internal_pending: ["Tahap 1, menunggu keputusan", "warning"],
  kept_internal: ["Disimpan pemilik", "success"],
  internal_in_progress: ["Retur antar-PT berjalan", "info"],
  supplier_pending: ["Tahap 2, menunggu keputusan", "warning"],
  supplier_keep: ["Disimpan sebagai stok", "success"],
  supplier_supplier_return: ["Retur ke pemasok", "info"],
  supplier_dispose: ["BS dibuang", "danger"],
  supplier_dispose_failed: ["Buang BS terhenti, lanjutkan", "danger"],
  closed: ["Selesai", "neutral"],
  no_internal_origin: ["Bukan dari PT lain", "neutral"],
  other_owner: ["Milik PT lain", "neutral"],
};
const BISA = ["internal_pending", "supplier_pending", "supplier_dispose_failed"];
const errText = (e) => e.response?.data?.detail?.message || e.response?.data?.detail || e.message;

/** Tabel roll yang menunggu keputusan tujuannya; dipakai rincian retur dan Retur Masuk antar-PT. */
export function TabelNasibRoll({ rows, sel, onToggle, testId = "disposition-table" }) {
  return (
    <ResponsiveTable testId={testId} rowKey="roll_id" what="roll" terpilih={sel ? (r) => sel.includes(r.roll_id) : undefined} rows={rows} rowTestId={(r) => `disposition-row-${r.roll_id}`} columns={[
      { key: "roll_no", header: "Roll", render: (r) => {
        const isi = <span><b>{r.roll_no || "Roll tanpa nomor"}</b><span className="block text-fs-12 font-normal text-kn-text-2">Grade {r.grade || "belum diisi"}{r.sellable ? "" : ", belum siap jual"}</span></span>;
        return BISA.includes(r.stage) ? (
          <label className="flex min-h-11 items-center gap-2"><input type="checkbox" className="h-5 w-5 shrink-0" data-testid={`disposition-check-${r.roll_id}`} checked={sel.includes(r.roll_id)} onChange={() => onToggle(r)} />{isi}</label>
        ) : isi;
      } },
      { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${r.unit}` },
      { key: "owner_name", header: "Pemilik", render: (r) => <span data-testid={`disposition-owner-${r.roll_id}`}>{r.owner_name}</span> },
      { key: "asal", header: "Asal", wrap: true, mobileWrap: true, render: (r) => (
        <>{r.seller_name ? `${r.seller_name} ke ${r.buyer_name}, ${r.origin_interco_number}` : "—"}
          {r.supplier_name ? <span className="block text-kn-text-2">{r.supplier_name}{r.po_number ? `, ${r.po_number}` : ""}</span> : null}</>
      ) },
      { key: "batas", header: "Batas retur pemasok", render: (r) => (
        <span data-testid={`disposition-deadline-${r.roll_id}`}>{formatDate(r.supplier_deadline) || "—"}{r.supplier_window_expired ? <span className="block text-kn-danger-text">lewat</span> : null}</span>
      ) },
      { key: "tahap", header: "Tahap", wrap: true, mobileWrap: true, render: (r) => {
        const [label, tone] = STAGE[r.stage] || ["Lainnya", "neutral"];
        return (
          <>
            <StatusBadge tone={tone} label={label} testId={`disposition-stage-${r.roll_id}`} />
            {(r.internal?.interco_return_number || r.supplier?.purchase_return_numbers) && (
              <span className="block text-fs-12 text-kn-text-2">{[r.internal?.interco_return_number, r.supplier?.purchase_return_numbers].filter(Boolean).join(" ")}</span>)}
            {r.supplier?.auto && <span className="block text-fs-12 text-kn-text-2">otomatis, masa retur pemasok lewat</span>}
            {r.stage === "supplier_dispose_failed" && r.supplier?.error && (
              <span className="block text-fs-12 text-kn-danger-text" data-testid={`disposition-error-${r.roll_id}`}>Terhenti: {r.supplier.error}</span>)}
          </>
        );
      } },
    ]} />
  );
}

export function DispositionActionBar({ returnId, imgs, stage, sel, rows, onDone, onPhoto }) {
  const [reason, setReason] = useState("");
  const [photos, setPhotos] = useState([]);
  const [view, setView] = useState(-1);   // UAT 24 Okt (P17) — pratinjau foto sebelum dipilih
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const expired = rows.some((r) => sel.includes(r.roll_id) && r.supplier_window_expired);
  const one = rows.find((r) => sel.includes(r.roll_id)) || {};
  const go = async (decision) => {
    setBusy(true); setMsg("");
    try {
      const path = stage === "internal_pending" ? "internal" : "supplier";
      const { data } = await axios.post(`${API}/sales-returns/${returnId}/disposition/${path}`, { roll_ids: sel, decision, reason, attachment_ids: photos });
      setMsg((data.interco_returns || []).map((x) => x.number).join(", ") || (data.purchase_returns || []).map((x) => x.number).join(", ") || "Keputusan tersimpan.");
      setReason(""); setPhotos([]); onDone();
    } catch (e) { setMsg(errText(e)); } finally { setBusy(false); }
  };
  const btn = (decision, label, testid, disabled) => (
    <Button kecil testId={testid} disabled={busy || disabled || !sel.length} onClick={() => go(decision)}>{label}</Button>
  );
  if (stage === "supplier_dispose_failed") {
    // AUD-RET-01 — buang BS terhenti di tengah: lanjutkan langkah yang tertinggal (alasan & foto memakai keputusan awal)
    return (
      <div className="mt-2 space-y-2 rounded-lg bg-kn-danger-soft p-3" data-testid="disposition-actions">
        <p className="text-fs-14">Buang BS sebelumnya terhenti di tengah. Melanjutkan hanya menyelesaikan langkah yang tertinggal, jurnal dan stok tidak dihitung dua kali.</p>
        <div className="flex items-center gap-2">
          {btn("dispose", "Lanjutkan buang BS", "disposition-dispose-resume")}
          {busy && <Loader2 size={13} className="spin" />}
        </div>
        {msg && <p className="text-fs-14" role="status" data-testid="disposition-msg">{msg}</p>}
      </div>
    );
  }
  return (
    <div className="mt-2 space-y-2 rounded-lg border border-kn-divider p-3" data-testid="disposition-actions">
      <input data-testid="disposition-reason" className="field w-full" aria-label="Alasan keputusan" placeholder="Alasan keputusan, minimal 5 huruf" value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        {stage === "internal_pending" ? <>
          {btn("keep", `Simpan di ${one.owner_name || "pemilik"}`, "disposition-keep-internal")}
          {btn("return_internal", `Kembalikan ke ${one.seller_name || "PT pemasok"}`, "disposition-return-internal")}
        </> : <>
          {btn("keep", "Simpan sebagai stok", "disposition-keep-stock")}
          {btn("supplier_return", "Retur ke pemasok", "disposition-supplier-return", expired)}
          {btn("dispose", "Buang BS", "disposition-dispose", !photos.length)}
        </>}
        {busy && <Loader2 size={13} className="spin" />}
      </div>
      {stage === "supplier_pending" && (
        <div className="flex flex-wrap items-center gap-3 text-fs-14">
          <span className="text-kn-text-2">Foto bukti buang BS</span>
          <ReturnCameraButton returnId={returnId} uploadUrl={`${API}/sales-returns/${returnId}/disposition/photos`} testId="disposition-camera"
            onUploaded={(att) => { setPhotos((p) => [...p, att.id]); onPhoto?.(); }} />
          {!imgs.length && <span className="text-kn-text-2">Belum ada foto di lampiran</span>}
          {imgs.map((a, i) => <label key={a.id} className="inline-flex items-center gap-1"><input type="checkbox" data-testid={`disposition-photo-${a.id}`}
            checked={photos.includes(a.id)} onChange={() => setPhotos((p) => (p.includes(a.id) ? p.filter((x) => x !== a.id) : [...p, a.id]))} />
            {a.url && <AttachmentThumb item={a} size={30} onOpen={(e) => { e.preventDefault(); setView(i); }} testId={`disposition-thumb-${a.id}`} />}{a.filename}</label>)}
          {view >= 0 && <MediaLightbox items={imgs} index={view} onClose={() => setView(-1)} testId="disposition-lightbox" />}
        </div>
      )}
      {expired && <p className="text-fs-14 text-kn-danger-text" data-testid="disposition-expired-note">Masa retur pemasok sudah lewat, hanya bisa disimpan sebagai stok.</p>}
      {stage === "internal_pending" && <p className="text-fs-14 text-kn-text-2">Retur antar-PT: PT pemasok wajib menerima; lokasi fisik di gudang bersama tidak berubah, hanya pemiliknya.</p>}
      {msg && <p className="text-fs-14" role="status" data-testid="disposition-msg">{msg}</p>}
    </div>
  );
}

export default function ReturnDispositionPanel({ ret, canApprove, onChanged }) {
  const [data, setData] = useState(null);
  const [sel, setSel] = useState([]);
  const load = useCallback(() => {
    axios.get(`${API}/sales-returns/${ret.id}/disposition`).then((r) => { setData(r.data); setSel([]); }).catch(() => setData(null));
  }, [ret.id]);
  useEffect(() => { load(); }, [load, ret.status]);
  const rows = data?.rows || [];
  if (!rows.some((r) => r.stage !== "no_internal_origin")) return null;
  const selStage = rows.find((r) => r.roll_id === sel[0])?.stage;
  const imgs = [...(ret.attachments || []).map((a) => ({ ...a, url: `${API}/sales-returns/${ret.id}/attachments/${a.id}/download` })),
    ...(ret.disposition_photos || []).map((a) => ({ ...a, url: `${API}/sales-returns/${ret.id}/disposition/photos/${a.id}` }))]
    .filter((a) => !a.is_deleted && (a.content_type || "").startsWith("image/"));
  const toggle = (r) => setSel((s) => (s.includes(r.roll_id) ? s.filter((x) => x !== r.roll_id)
    : (selStage && selStage !== r.stage ? [r.roll_id] : [...s, r.roll_id])));
  return (
    <Kotak testId="return-disposition-panel" judul="Tujuan barang retur">
      <p className="mb-2 text-fs-13 text-kn-text-2">Tahap 1: PT pembeli menyimpan atau mengembalikan ke PT pemasok. Tahap 2: PT pemasok menyimpan, meretur ke pemasok (paling lama {data.supplier_window_days} hari sejak terima), atau membuang BS dengan foto.</p>
      <TabelNasibRoll rows={rows} sel={sel} onToggle={toggle} />
      {canApprove && sel.length > 0 && <DispositionActionBar returnId={ret.id} imgs={imgs} stage={selStage} sel={sel} rows={rows} onDone={load} onPhoto={onChanged} />}
    </Kotak>
  );
}
