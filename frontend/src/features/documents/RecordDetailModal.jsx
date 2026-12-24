/**
 * RecordDetailModal — jendela rincian satu catatan untuk halaman 360°: judul + kode + status, aksi dokumen (Pratinjau, Unduh,
 * Kirim WhatsApp, Tanda tangan), fakta kunci, tabel baris barang, total, dan catatan. Hanya menggambar; pemanggil menyusun
 * datanya dari yang sudah dimuat. API & testid lama tetap (`testId` = jendela, `record-detail-*`).
 */
import { X } from "lucide-react";
import { IconButton } from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import DocumentActionsBar from "./DocumentActionsBar";

const toneClass = {
  success: "pill-success", danger: "pill-danger", warning: "pill-warning",
  info: "status-receiving", muted: "pill-muted",
};

export default function RecordDetailModal({
  open, onClose, icon, title, code, statusText, statusTone = "muted",
  meta = [], items = [], itemColumns = [], totals = [], note,
  docType, sourceId, entityId, number, label, esignable, currentUser,
  customActions, onChanged, testId = "record-detail-modal",
}) {
  if (!open) return null;
  const kolom = itemColumns.map((c, i) => ({ key: c.key || String(i), header: c.label, align: c.align, lebar: i === 0 ? 320 : undefined,
    mobile: i === 0 ? "title" : undefined, render: c.render ? (row) => c.render(row) : undefined }));
  return (
    <DetailModal open onClose={onClose} framed showClose={false} size="lg" label={title || "Rincian"} testId={testId}>
      <div className="mb-3 flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2.5">
          {icon && <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-kn-action-soft">{icon}</div>}
          <div className="min-w-0">
            <p className="modal-title truncate" data-testid="record-detail-title">{title}</p>
            <p className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2">
              {code && <span className="font-semibold text-kn-text">{code}</span>}
              {statusText && <span className={`status-pill ${toneClass[statusTone] || "pill-muted"}`} data-testid="record-detail-status">{statusText}</span>}
            </p>
          </div>
        </div>
        <IconButton icon={X} label="Tutup" onClick={onClose} testId="record-detail-close" className="shrink-0" />
      </div>

      {docType && sourceId && (
        <DocumentActionsBar docType={docType} sourceId={sourceId} entityId={entityId} className="mb-3"
          number={number || code} label={label} esignable={esignable} currentUser={currentUser}
          autoCheckSignature onChanged={onChanged} />
      )}
      {!docType && customActions && (
        <div className="mb-3 flex flex-wrap items-center gap-1.5" data-testid="record-detail-custom-actions">{customActions}</div>
      )}

      {meta.length > 0 && (
        <dl className="mb-3 grid grid-cols-1 gap-x-4 gap-y-3 min-[420px]:grid-cols-2 sm:grid-cols-3" data-testid="record-detail-meta">
          {meta.map((m, i) => (
            <div key={i} className="min-w-0">
              <dt className="text-fs-12 text-kn-text-2">{m.label}</dt>
              <dd className={`text-fs-13 font-semibold ${m.tone || ""}`}>{m.value ?? "—"}</dd>
            </div>
          ))}
        </dl>
      )}

      {kolom.length > 0 && (
        <section>
          <h3 className="mb-2 text-fs-14 font-semibold">Rincian barang</h3>
          <ResponsiveTable testId="record-detail-items" columns={kolom} rows={items} rowKey={(_, i) => i} what="barang"
            empty="Tidak ada baris barang pada dokumen ini." />
        </section>
      )}

      {totals.length > 0 && (
        <div className="mt-3 flex flex-col items-end gap-1" data-testid="record-detail-totals">
          {totals.map((t, i) => (
            <div key={i} className={`flex w-full max-w-[280px] items-center justify-between text-fs-13 ${t.bold ? "font-bold" : ""}`}>
              <span className="text-kn-text-2">{t.label}</span>
              <span className={`tabular-nums ${t.tone || ""}`}>{t.value}</span>
            </div>
          ))}
        </div>
      )}

      {note && <p className="mt-3 rounded-lg bg-kn-neutral-soft px-3 py-2 text-fs-13 text-kn-text">{note}</p>}
    </DetailModal>
  );
}
