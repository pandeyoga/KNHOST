/**
 * ExpenseBillParts (G4-C VB-2, T10) — bagian rincian TAGIHAN BIAYA (pemasok non-produk) di `VendorBillDetailPanel`:
 *  · ExpenseBillLines — baris uraian + akun beban + nilai (tanpa barang, qty, harga PO);
 *  · ExpenseBillAttachments — lampiran faktur: lihat (izin lihat), unggah saat draf (`expense_bill.update`,
 *    `POST /expense-bills/{id}/attachments`). Berkas dimuat lewat axios (`AttachmentGallery`), tanpa token di URL.
 */
import { useRef, useState } from "react";
import { Paperclip, Upload } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import AttachmentGallery from "../../components/AttachmentThumb";
import apiErrorText from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";

export const tagihanBiaya = (bill) => bill?.bill_type === "expense";

export function ExpenseBillLines({ bill }) {
  const items = Array.isArray(bill?.items) ? bill.items : [];
  return (
    <div className="rounded-md border border-kn-divider overflow-x-auto" data-testid="eb-detail-lines">
      <div className="min-w-[520px]">
        <div className="grid grid-cols-[1.6fr_1.4fr_130px] px-2.5 py-1.5 bg-kn-neutral-soft text-fs-11 font-bold uppercase text-kn-text-2 border-b border-kn-divider">
          <span>Uraian</span><span>Akun beban</span><span className="text-right">Nilai</span>
        </div>
        {items.map((it, i) => (
          <div key={it.line_no || i} data-testid={`eb-detail-line-${i}`}
            className="grid grid-cols-[1.6fr_1.4fr_130px] items-center px-2.5 py-1.5 border-b border-kn-divider last:border-0 text-fs-12">
            <span className="font-semibold">{it.description || it.product_name}</span>
            <span className="text-kn-text-2">{it.expense_account_code}{it.expense_account_name ? ` · ${it.expense_account_name}` : ""}</span>
            <span className="text-right tabular-nums">{formatCurrency(it.line_total ?? it.price)}</span>
          </div>
        ))}
        <div className="grid grid-cols-[1.6fr_1.4fr_130px] px-2.5 py-1.5 bg-kn-neutral-soft border-t border-kn-divider text-fs-12">
          <span className="col-span-2 text-right pr-2 font-semibold text-kn-text-2">
            DPP {formatCurrency(bill?.dpp ?? bill?.total_amount)} · PPN {formatCurrency(bill?.ppn_amount)} · Total</span>
          <span className="text-right font-bold tabular-nums" data-testid="eb-detail-total">{formatCurrency(bill?.grand_total)}</span>
        </div>
      </div>
    </div>
  );
}

export function ExpenseBillAttachments({ bill, canUpload, onUploaded }) {
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const list = (bill?.attachments || []).filter((a) => a && a.id && !a.is_deleted);
  const items = list.map((a) => ({ url: `${API}/expense-bills/${bill.id}/attachments/${a.id}`, filename: a.filename,
    content_type: a.content_type }));
  const bolehUnggah = canUpload && bill?.status === "draft";

  async function unggah(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setErr("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      await axios.post(`${API}/expense-bills/${bill.id}/attachments`, fd);
      onUploaded?.();
    } catch (ex) {
      setErr(apiErrorText(ex, "Lampiran belum bisa diunggah."));
    } finally { setBusy(false); }
  }

  return (
    <div className="rounded-md border border-kn-divider px-3 py-2" data-testid="eb-detail-attachments">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-fs-12 font-semibold"><Paperclip size={13} /> Lampiran faktur ({list.length})</span>
        {bolehUnggah && (
          <>
            <input ref={input} type="file" className="hidden" data-testid="eb-attachment-input" onChange={unggah} />
            <button type="button" className="secondary-button btn-sm" disabled={busy} data-testid="eb-attachment-upload"
              onClick={() => input.current?.click()}><Upload size={12} /> Unggah</button>
          </>
        )}
      </div>
      {err && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid="eb-attachment-error">{err}</p>}
      <div className="mt-1.5">
        <AttachmentGallery items={items} showName testId="eb-attachment" emptyText="Belum ada lampiran." />
      </div>
    </div>
  );
}
