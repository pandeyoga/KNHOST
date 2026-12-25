import { useState } from "react";
import { AlertTriangle, CheckCircle2, Pencil, Send, ShoppingCart, XCircle } from "lucide-react";
import KNDatePicker from "@/components/KNDatePicker";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { actorLabel } from "../../utils/actorLabel";
import { apiErrorText } from "../../utils/apiError";
import { roleLabel } from "../../config/roles";
import { askConfirm, askReason, REASON_MIN_LENGTH } from "../../services/confirmService";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import { DualName } from "../../components/DualName";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import OrderBriefPanel from "../../components/OrderBrief";   // G1-A
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import ResponsiveTable from "../../components/ResponsiveTable";
import SiteSelect from "../../components/SiteSelect";
import StatusBadge from "../../components/StatusBadge";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { DaftarNilai, Isian, Samping } from "./daftarBagian";
import { AlasanPemasok, PeringatanPemasok, denganPeringatan } from "./PemasokPesananKhusus";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";
import PrLineQtyModal from "./PrLineQtyModal";   // AS-02 — ubah qty beli baris
import PrSourcingPanel from "./PrSourcingPanel";
import { akibatSetujuPr, SOURCE_LABEL, kabarSetujuPr, tingkatPr } from "./prConstants";
import { FULFILLMENT_META } from "./supplier-items/supplierItemsApi";

/** Jendela rincian PR + tindakannya (ajukan, setujui, tolak, batalkan, jadikan PO). */
export default function DetailPanel({ pr, suppliers, warehouses, currentUser, onBack, onChanged, reload }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [showConvert, setShowConvert] = useState(false);
  const [convSupplier, setConvSupplier] = useState(pr.preferred_supplier_id || "");
  const lebih = useAlasanLebih();
  const [convAlasan, setConvAlasan] = useState("");   // G1-H — pemasok bukan pemenang sample pesanan khusus
  const [ingat, setIngat] = useState([]);             // G1-H — peringatan PO yang baru dibuat, tampil di jendela ini
  const [convSite, setConvSite] = useState(pr.ship_to_site_id || "");
  const [convDate, setConvDate] = useState("");
  const [showReject, setShowReject] = useState(false);   // H3 — tangkap alasan tolak
  const [rejectReason, setRejectReason] = useState("");
  const [qtyLine, setQtyLine] = useState(null);         // AS-02 — baris yang qty-nya diubah
  // Fase 4 · R3 (L-03) — galat pop-up konversi/tolak tampil DI pop-up, bukan di bilah halaman di belakang lapisan.
  const [dlgErr, setDlgErr] = useState("");

  const nonCatalog = (pr.items || []).some((it) => !it.product_id);
  const canEditQty = ["draft", "pending_approval", "approved"].includes(pr.status);

  const kabari = (pesan, hasil) => { setIngat(hasil?.warnings || []); onChanged(pesan); };

  async function act(path, body) {
    setBusy(true); setErr("");
    try {
      const res = await axios.post(`${API}/purchase-requisitions/${pr.id}${path}`, body || {});
      onChanged(path === "/approve" ? kabarSetujuPr(res?.data) : "Tindakan berhasil.");
      reload(pr.id);
    } catch (e) {
      setErr(apiErrorText(e, "Tindakan gagal."));
    } finally { setBusy(false); }
  }

  // UAT 24 Okt (audit UI tahap 2) — G4-11: Setujui & Batalkan dulu langsung POST tanpa dialog (padahal
  // Tolak wajib alasan). Setujui → konfirmasi; Batalkan → alasan (dikirim sebagai `notes`).
  async function approve() {
    const ok = await askConfirm({
      title: `Setujui ${pr.number}?`,
      message: `Estimasi ${formatCurrency(pr.total_est_amount)}. ${akibatSetujuPr(pr)}`,
      confirmLabel: "Setujui",
    });
    if (ok) act("/approve");
  }

  async function cancel() {
    const reason = await askReason({
      title: `Batalkan ${pr.number}?`,
      message: "Permintaan yang dibatalkan tidak bisa diajukan atau dijadikan PO lagi. Cadangan bahan dilepas.",
      reasonLabel: "Alasan pembatalan",
      confirmLabel: "Batalkan permintaan",
      danger: true,
    });
    if (reason !== null) act("/cancel", { notes: reason });
  }

  async function doReject() {
    if (rejectReason.trim().length < REASON_MIN_LENGTH) { setDlgErr(`Alasan penolakan minimal ${REASON_MIN_LENGTH} huruf.`); return; }
    setBusy(true); setDlgErr("");
    try {
      await axios.post(`${API}/purchase-requisitions/${pr.id}/reject`, { notes: rejectReason.trim() });
      onChanged(`${pr.number} ditolak.`);
      setShowReject(false);
      reload(pr.id);
    } catch (e) {
      setDlgErr(apiErrorText(e, "Gagal menolak PR."));
    } finally { setBusy(false); }
  }

  async function doConvert() {
    if (!convSupplier) { setDlgErr("Pilih pemasoknya dulu."); return; }
    setBusy(true); setDlgErr("");
    try {
      const res = await axios.post(`${API}/purchase-requisitions/${pr.id}/convert-to-po`, {
        supplier_id: convSupplier, ship_to_site_id: convSite, warehouse_id: convSite ? "" : (pr.warehouse_id || ""),
        expected_delivery_date: convDate, supplier_reason: convAlasan.trim(), over_reason: lebih.kirim,
      });
      kabari(denganPeringatan(`${res.data.po.po_number} dibuat.`, res.data), res.data);
      setShowConvert(false); lebih.kosongkan();
      reload(pr.id);
    } catch (e) {
      setDlgErr(lebih.galat(e, "Konversi gagal."));
    } finally { setBusy(false); }
  }

  const putusan = pr.status === "pending_approval" ? pr.decision : null;   // G1-H — dinilai server untuk pengguna ini
  const bisaBatal = ["draft", "pending_approval", "approved"].includes(pr.status);
  const kaki = bisaBatal ? (
    <>
      <Button testId="pr-action-cancel" disabled={busy} onClick={cancel}>Batalkan</Button>
      {pr.status === "draft" && <Button jenis="utama" icon={Send} testId="pr-action-submit" disabled={busy} onClick={() => act("/submit")}>Ajukan</Button>}
      {putusan?.can_reject && <Button jenis="bahaya" icon={XCircle} testId="pr-action-reject" disabled={busy}
        onClick={() => { setRejectReason(""); setDlgErr(""); setShowReject(true); }}>Tolak</Button>}
      {putusan?.can_approve && <Button jenis="utama" icon={CheckCircle2} testId="pr-action-approve" disabled={busy} onClick={approve}>Setujui</Button>}
      {pr.status === "approved" && <Button jenis="utama" icon={ShoppingCart} testId="pr-action-convert" disabled={busy || nonCatalog}
        title={nonCatalog ? "Ada barang yang belum terdaftar" : undefined}
        onClick={() => { setDlgErr(""); setShowConvert(true); }}>Jadikan PO</Button>}
    </>
  ) : null;
  const kolomBarang = [
    { key: "barang", header: "Barang", mobile: "title", lebar: 320, render: (it, i) => <DualName item={it} testId={`pr-detail-dualname-${i}`} /> },
    { key: "kode", header: "Kode", mobile: "subtitle", render: (it) => (it.product_id ? it.sku : <span className="text-kn-warning-text">belum terdaftar</span>) },
    { key: "mode", header: "Pemenuhan", mobile: "badge",
      render: (it, i) => <span data-testid={`pr-detail-mode-${i}`}>{(FULFILLMENT_META[it.fulfillment_mode || "purchase"] || {}).label || "Beli"}</span> },
    { key: "qty", header: "Jumlah", align: "right",
      render: (it, i) => (
        <span className="inline-flex items-center gap-1.5">
          <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} factor={it.unit_factor} factorTo={it.unit_factor_to} />
          {it.order_qty != null && Number(it.extra_qty) > 0 && (
            <Samping testId={`pr-detail-extra-${i}`}>pesanan {formatQty(it.order_qty)}, +{formatQty(it.extra_qty)} stok</Samping>)}
        </span>) },
    { key: "harga", header: "Perkiraan harga", align: "right", render: (it) => formatCurrency(it.est_price) },
    { key: "subtotal", header: "Jumlah harga", align: "right", render: (it) => <b>{formatCurrency(it.subtotal)}</b> },
  ];

  return (
    <>
      <DetailPopup open onClose={onBack} testId="pr-detail" maxWidth="max-w-5xl"
        title={<span data-testid="pr-detail-number">{pr.number}</span>} subtitle={SOURCE_LABEL[pr.source] || pr.source}
        badges={<StatusBadge status={pr.status} domain="purchase_requisition" testId={`pr-status-pill-${pr.status}`} />} footer={kaki}>
        <div className="grid gap-4">
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="pr-detail-error" />
          {putusan && !putusan.can_approve && <p className="notice-bar info" data-testid="pr-action-waiting">
            <span>{`Menunggu ${putusan.waiting_for}.${putusan.message ? ` ${putusan.message}` : ""}`}</span></p>}
          <PeringatanPemasok isi={ingat} testId="pr-supplier-warnings" />
          <DaftarNilai isi={[
            ["Dikirim ke", [pr.ship_to_site_name, pr.warehouse_name].filter(Boolean).join(" · ")],
            ["Dibutuhkan", pr.needed_by_date ? formatDate(pr.needed_by_date) : ""],
            ["Pemasok pilihan", pr.preferred_supplier_name], ["Peminta", actorLabel(pr.created_by)],
            ["Persetujuan", tingkatPr(pr) || (pr.approval_required ? `Perlu ${roleLabel(pr.required_approval_role || "manager")}` : "Tidak perlu"), "pr-approval-levels"],
            ["Perkiraan nilai", formatCurrency(pr.total_est_amount)],
            pr.po_number && ["PO", pr.po_number, "pr-linked-po"], pr.reason && ["Alasan", pr.reason],
            pr.split_from?.number && ["Dipisah dari", pr.split_from.number, "pr-split-from"],
            ...(pr.over_need || []).map((x, i) => ["Dibeli lebih", `${formatQty(x.lebih)} ${x.unit} di atas kebutuhan pesanan khusus. Alasan: ${x.reason}`, `pr-over-need-${i}`]),
          ]} />
          <DocumentActionsBar docType="purchase_requisition" sourceId={pr.id} entityId={pr.entity_id}
            number={pr.number} label="Permintaan Pembelian" currentUser={currentUser || { role: "admin" }} />
          <OrderBriefPanel briefs={pr.order_briefs} testId="pr-order-brief" fileUrl={(id) => `${API}/purchase-requisitions/${pr.id}/order-references/${id}`} />
          {nonCatalog && (
            <div className="notice-bar warning"><AlertTriangle size={14} aria-hidden="true" />
              <span>Ada barang yang belum terdaftar (dari pesanan khusus). Daftarkan barangnya dulu sebelum dijadikan PO.</span></div>
          )}
          <ResponsiveTable testId="pr-detail-items" columns={kolomBarang} rows={pr.items || []} rowKey={(it, i) => it.line_no ?? i}
            rowTestId={(it, i) => `pr-detail-item-${i}`} empty="Belum ada barang di permintaan ini."
            actions={canEditQty ? (it) => it.line_no != null && (   /* permintaan lama tanpa nomor baris tidak bisa diubah per baris */
              <Button kecil jenis="teks" icon={Pencil} testId={`pr-detail-qty-edit-${(pr.items || []).indexOf(it)}`}
                title="Ubah jumlah beli, boleh di atas kebutuhan pesanan" aria-label="Ubah jumlah" onClick={() => setQtyLine(it)}>Ubah</Button>) : undefined} />
          {["approved", "converted"].includes(pr.status) && (   /* FASE E — pemenuhan per baris: beli atau makloon */
            <PrSourcingPanel pr={pr} suppliers={suppliers} warehouses={warehouses} onChanged={kabari} reload={reload} />
          )}
        </div>
      </DetailPopup>

      <FormModal open={showConvert} onClose={() => setShowConvert(false)} size="sm" icon={ShoppingCart}
        title={`Jadikan ${pr.number} pesanan pembelian`} subtitle="Pilih pemasok dan lokasi kirim."
        testId="pr-convert-modal" onSubmit={doConvert} submitTestId="pr-convert-confirm"
        submitLabel={busy ? "Memproses…" : "Buat PO"} busy={busy} error={dlgErr}>
        <div className="grid gap-3">
          <Isian label="Pemasok *">
            <KNSelect data-testid="pr-convert-supplier" className="field" value={convSupplier} searchable onValueChange={setConvSupplier}
              placeholder="Pilih pemasok" options={suppliers.map((s) => ({ value: s.id, label: s.name }))} />
          </Isian>
          <AlasanPemasok prs={[pr]} value={convAlasan} onChange={setConvAlasan} testId="pr-convert-supplier-reason" />
          <AlasanLebih lebih={lebih} testId="pr-convert-over-reason" />
          <SiteSelect testId="pr-convert-site" value={convSite} onChange={setConvSite} entityId={pr.entity_id || ""} />
          <Isian label="Perkiraan tanggal terima"><KNDatePicker data-testid="pr-convert-date" value={convDate} onChange={setConvDate} /></Isian>
        </div>
      </FormModal>

      {/* AS-02 — ubah qty beli baris */}
      {qtyLine && (
        <PrLineQtyModal pr={pr} line={qtyLine} onClose={() => setQtyLine(null)}
          onDone={() => { setQtyLine(null); onChanged("Jumlah beli diperbarui."); reload(pr.id); }} />
      )}

      {/* H3 — Reject modal (alasan wajib, bukan hardcode). Fase 4 · R3 (L-03): FormModal; alasan ≥ 5 huruf (K-14). */}
      <FormModal open={showReject} onClose={() => setShowReject(false)} size="sm" icon={XCircle}
        title={`Tolak ${pr.number}`} subtitle="Alasannya tersimpan di riwayat."
        testId="pr-reject-modal" onSubmit={doReject} busy={busy} error={dlgErr}
        footer={(
          <div className="kn-modal-actions">
            <Button disabled={busy} onClick={() => setShowReject(false)}>Batal</Button>
            <Button jenis="bahaya" type="submit" testId="pr-reject-confirm" sibuk={busy}
              disabled={rejectReason.trim().length < REASON_MIN_LENGTH}>Tolak</Button>
          </div>
        )}>
        <Isian label={`Alasan penolakan * (minimal ${REASON_MIN_LENGTH} huruf)`}>
          <textarea data-testid="pr-reject-reason" className="field" rows="3" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)}
            placeholder="Contoh: nilai di atas anggaran" />
        </Isian>
      </FormModal>
    </>
  );
}
