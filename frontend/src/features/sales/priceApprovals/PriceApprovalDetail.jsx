/**
 * PriceApprovalDetail — isi & tombol jendela satu pengajuan harga khusus (dulu kartu besar di daftar).
 * Isi (`PriceApprovalBody`) dan tombol (`PriceApprovalActions`) dipasang pemanggil di `DetailPopup`.
 */
import { Ban, Check, Paperclip, Pencil, Send, Trash2, X } from "lucide-react";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import Button, { IconButton } from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import { API } from "../../../services/apiClient";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { discountInfo, requesterName, deciderName } from "./priceApprovalText";

export const STATUS_HARGA = {
  draft: { label: "Draf", tone: "neutral" }, pending: { label: "Menunggu", tone: "warning" }, approved: { label: "Disetujui", tone: "success" },
  rejected: { label: "Ditolak", tone: "danger" }, superseded: { label: "Digantikan", tone: "neutral" },
  cancelled: { label: "Dibatalkan", tone: "neutral" }, revoked: { label: "Diakhiri", tone: "neutral" },
};

export function StatusHarga({ r }) {
  const m = STATUS_HARGA[r.status] || { label: r.status };
  return <StatusBadge status={r.status} tone={r.is_expired ? "danger" : m.tone} testId={`price-approvals-status-${r.id}`}
    label={r.is_expired ? `${m.label}, lewat masa berlaku` : m.label} />;
}

export function SelisihHarga({ r, penuh = false }) {
  const d = discountInfo(r.discount_percent);
  if (!d) return null;
  return <span data-testid={`price-approvals-diff-${penuh ? "d-" : ""}${r.id}`} className={d.above ? "text-kn-text-2" : "text-kn-warning-text"}>{penuh ? d.long : d.short}</span>;
}

/** Batas bawah harga dari penilai server; dipakai juga di Persetujuan HP (P1-E, M-1). */
export function BatasHarga({ r }) {
  if (!r.guard || !(Number(r.guard.floor) > 0)) return null;
  const aman = r.guard.below_floor === false;
  return (
    <p data-testid={`price-approvals-guard-${r.id}`} className={`text-fs-13 ${aman ? "text-kn-text-2" : "text-kn-warning-text"}`}>
      {r.guard.below_floor === true && <b>Di bawah batas harga. </b>}
      Batas bawah {formatCurrency(r.guard.floor)}/{r.unit}
      {r.guard.hpp > 0 && <> · HPP {formatCurrency(r.guard.hpp)}</>}
      {(r.guard.reasons || []).length > 0 && <>. {r.guard.reasons.join(" ")}</>}
    </p>
  );
}

/** Lampiran bukti satu pengajuan dalam bentuk yang dibaca galeri/penampil. */
export const buktiHarga = (r) => (r.attachments || []).filter((a) => !a.is_deleted).map((a) => ({
  url: `${API}/price-approvals/${r.id}/attachments/${a.id}/download`, filename: a.original_filename, content_type: a.content_type }));

export const bisaDiubah = (r) => ["draft", "pending"].includes(r?.status);
/** Pengajuan yang lahir dari pesanan diubah lewat pesanannya, bukan di sini. */
export const terkunciPesanan = (r) => r?.scope === "order" && !!r?.so_id && r?.status === "pending";

function Isian({ label, children, testId }) {
  if (children === null || children === undefined || children === "") return null;
  return <div className="min-w-0" data-testid={testId}><dt className="text-fs-12 text-kn-text-2">{label}</dt><dd className="break-words text-fs-13 text-kn-text">{children}</dd></div>;
}

export function PriceApprovalBody({ r, onViewAttachment, onDeleteAttachment }) {
  const lampiran = r.attachments || [];
  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
        <Isian label="Harga normal">{formatCurrency(r.normal_price)}</Isian>
        <Isian label="Harga diminta"><b>{formatCurrency(r.requested_price)}</b>{r.unit ? ` / ${r.unit}` : ""}</Isian>
        <Isian label="Selisih"><SelisihHarga r={r} penuh /></Isian>
        <Isian label="Jumlah paling sedikit">{r.min_quantity > 0 ? `${formatQty(r.min_quantity)} ${r.unit || ""}` : ""}</Isian>
        <Isian label="Pengaju" testId={`price-approvals-requester-${r.id}`}>{requesterName(r)}</Isian>
        <Isian label="Diajukan">{r.created_at ? formatDate(r.created_at) : ""}</Isian>
        <Isian label="Berlaku sampai">{r.valid_until ? formatDate(r.valid_until) : ""}</Isian>
        <Isian label={r.status === "rejected" ? "Ditolak oleh" : "Disetujui oleh"}>{r.approved_by_name ? deciderName(r, "—") : ""}</Isian>
        <Isian label="Asal" testId={`price-approvals-source-${r.id}`}>{r.from_pricelist ? "Daftar harga pelanggan" : ""}</Isian>
      </dl>
      {r.reason && <p className="text-fs-13 text-kn-text"><span className="text-kn-text-2">Alasan: </span>{r.reason}</p>}
      <BatasHarga r={r} />
      {r.decision_notes && (
        <p className="text-fs-13 text-kn-text"><span className="text-kn-text-2">Catatan keputusan: </span>{r.decision_notes}</p>
      )}
      <div>
        <p className="mb-1.5 text-fs-12 text-kn-text-2">Bukti</p>
        {lampiran.length === 0 && <p data-testid={`price-approvals-att-empty-${r.id}`} className="text-fs-13 text-kn-text-2">Belum ada bukti dilampirkan.</p>}
        <div className="flex flex-wrap gap-2">
          {lampiran.map((att) => (
            <span key={att.id} data-testid={`price-approvals-att-${att.id}`} className="flex items-center gap-2 rounded-lg border border-kn-divider px-2 py-1">
              <AttachmentThumb size={28} item={{ url: `${API}/price-approvals/${r.id}/attachments/${att.id}/download`,
                filename: att.original_filename, content_type: att.content_type }} onOpen={() => onViewAttachment(r.id, att)}
                testId={`price-approvals-att-thumb-${att.id}`} />
              <button type="button" className="link-button max-w-[180px] truncate text-left" onClick={() => onViewAttachment(r.id, att)} data-testid={`price-approvals-att-view-${att.id}`}>
                {att.original_filename}
              </button>
              {r.status === "draft" && (
                <IconButton kecil icon={Trash2} label="Hapus lampiran" testId={`price-approvals-att-delete-${att.id}`} onClick={() => onDeleteAttachment(r.id, att.id)} />
              )}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

/** Tombol jendela rincian; `aksi` = { unggah, kirim, setujui, tolak, akhiri, ubah, hapus } dari pemanggil. */
export function PriceApprovalActions({ r, canApprove, canReject, sibuk, aksi }) {
  return (
    <>
      {bisaDiubah(r) && (
        <label className={`secondary-button cursor-pointer ${sibuk ? "pointer-events-none opacity-60" : ""}`} data-testid={`price-approvals-upload-${r.id}`}>
          <Paperclip size={16} aria-hidden="true" /> Unggah bukti
          <input type="file" accept="image/*,application/pdf" className="hidden" data-testid={`price-approvals-file-${r.id}`} disabled={sibuk}
            onChange={(e) => { aksi.unggah(r.id, e.target.files?.[0]); e.target.value = ""; }} />
        </label>
      )}
      {bisaDiubah(r) && !terkunciPesanan(r) && (
        <>
          <Button icon={Pencil} testId={`price-approvals-edit-${r.id}`} onClick={() => aksi.ubah(r)}>Ubah</Button>
          <Button icon={Trash2} disabled={sibuk} testId={`price-approvals-delete-${r.id}`} onClick={() => aksi.hapus(r)}>Hapus</Button>
        </>
      )}
      {r.can_revoke && canApprove && (
        <Button jenis="bahaya" icon={Ban} disabled={sibuk} testId={`price-approvals-revoke-${r.id}`} onClick={() => aksi.akhiri(r)}>Akhiri aturan</Button>
      )}
      {r.status === "draft" && (
        <Button jenis="utama" icon={Send} sibuk={sibuk} testId={`price-approvals-submit-d-${r.id}`} onClick={() => aksi.kirim(r)}>Kirim</Button>
      )}
      {r.status === "pending" && canReject && (
        <Button jenis="bahaya" icon={X} disabled={sibuk} testId={`price-approvals-reject-d-${r.id}`} onClick={() => aksi.tolak(r)}>Tolak</Button>
      )}
      {r.status === "pending" && canApprove && (
        <Button jenis="utama" icon={Check} sibuk={sibuk} testId={`price-approvals-approve-d-${r.id}`} onClick={() => aksi.setujui(r)}>Setujui</Button>
      )}
    </>
  );
}
