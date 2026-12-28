/**
 * ExpenseBillParts (G4-C VB-2, T10) — bagian rincian TAGIHAN BIAYA (pemasok non-produk) di `VendorBillDetailPanel`:
 *  · ExpenseBillLines — baris uraian + akun beban + nilai (tanpa barang, qty, harga PO);
 *  · ExpenseBillAttachments — lampiran bukti SEMUA jenis tagihan (PP-12): lihat (izin lihat), unggah dan hapus selama belum disahkan
 *    (`POST /vendor-bills/{id}/attachments`, izin per jenis di server). Berkas dimuat lewat axios (`AttachmentGallery`), tanpa token di URL.
 */
import { useRef, useState } from "react";
import { Paperclip, Upload } from "lucide-react";
import { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import ResponsiveTable from "../../components/ResponsiveTable";
import AttachmentGallery from "../../components/AttachmentThumb";
import apiErrorText from "../../utils/apiError";
import useIntentKey from "../../hooks/useIntentKey";
import { hapusBukti, niatBerkas, unggahBukti } from "./aksiTagihan";
import { Angka, KakiTotal } from "../finance/tabelUang";

export const tagihanBiaya = (bill) => bill?.bill_type === "expense";

export function ExpenseBillLines({ bill }) {
  const items = Array.isArray(bill?.items) ? bill.items : [];
  return (
    <div className="rounded-md border border-kn-divider px-1 max-sm:px-3" data-testid="eb-detail-lines">
      <ResponsiveTable rows={items} rowKey={(it, i) => it.line_no || i} rowTestId={(it, i) => `eb-detail-line-${i}`} what="baris tagihan" columns={[
        { key: "uraian", header: "Uraian", mobile: "title", lebar: 300, render: (it) => <span className="font-semibold">{it.description || it.product_name}</span> },
        { key: "akun", header: "Akun beban", mobile: "subtitle", lebar: 300,
          render: (it) => `${it.expense_account_code || "–"}${it.expense_account_name ? ` · ${it.expense_account_name}` : ""}` },
        { key: "nilai", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (it) => <Angka v={it.line_total ?? it.price} tebal /> },
      ]} />
      <KakiTotal butir={[
        { label: "DPP", nilai: bill?.dpp ?? bill?.total_amount }, { label: "PPN", nilai: bill?.ppn_amount },
        { label: "Total", nilai: bill?.grand_total, testId: "eb-detail-total" },
      ]} />
    </div>
  );
}

export function ExpenseBillAttachments({ bill, canUpload, onUploaded }) {
  const input = useRef(null);
  const intent = useIntentKey("vb-bukti");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const list = (bill?.attachments || []).filter((a) => a && a.id && !a.is_deleted);
  const items = list.map((a) => ({ url: `${API}/vendor-bills/${bill.id}/attachments/${a.id}`, filename: a.filename,
    content_type: a.content_type }));
  const bolehUnggah = canUpload && (bill?.status === "draft" || (!tagihanBiaya(bill) && bill?.status === "pending_approval"));

  async function unggah(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setErr("");
    try {
      await intent.send(niatBerkas(bill.id, file), (k) => unggahBukti(bill.id, file, k));
      onUploaded?.();
    } catch (ex) {
      setErr(apiErrorText(ex, "Lampiran belum bisa diunggah."));
    } finally { setBusy(false); }
  }

  async function hapus(_it, i) {
    if (busy || !(await askConfirm({ title: `Hapus lampiran ${list[i].filename || "ini"}?`, confirmLabel: "Hapus", danger: true }))) return;
    setBusy(true); setErr("");
    try {
      await intent.send({ bill: bill.id, hapus: list[i].id }, (k) => hapusBukti(bill.id, list[i].id, k));
      onUploaded?.();
    } catch (ex) {
      setErr(apiErrorText(ex, "Lampiran belum bisa dihapus."));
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
        <AttachmentGallery items={items} showName testId="eb-attachment" emptyText="Belum ada lampiran." onHapus={bolehUnggah ? hapus : null} />
      </div>
    </div>
  );
}
