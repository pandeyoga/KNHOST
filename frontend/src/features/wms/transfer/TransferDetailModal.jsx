/** TransferDetailModal — detail view + lifecycle actions for a single transfer. */
import { useEffect, useState } from "react";
import { can } from "../../../config/roles";
import axios, { API } from "../../../services/apiClient";
import { formatQty, formatCurrency } from "../../../utils/formatters";
import { StatusBadge } from "./transferConstants";
import TransferReceiptPanel from "./TransferReceiptPanel";
import MuatanTransfer, { rollDimuat, rollTransfer } from "./MuatanTransfer";
import { askConfirm } from "../../../services/confirmService";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import ErrorNotice from "../../../components/ErrorNotice";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ResponsiveTable from "../../../components/ResponsiveTable";
import BaseStatusBadge from "../../../components/StatusBadge";
import QtyDual from "../../../components/QtyDual";      // FASE U — dua satuan
import { entityShortFromCtx } from "../../../utils/entityLabel";

export default function TransferDetailModal({ transfer, user, onClose, onApprove, onReject, onUpdateStatus, onCancel,
  actionError = "", onDismissActionError, onReceiptChanged }) {
  const je = transfer?.je_intercompany || null;
  const isIC = transfer?.transfer_kind === "inter_entity";
  // FE-04 — dulu hanya `role === "manager"`; server memakai izin transfer.approve / transfer.reject.
  const canApproveTransfer = can(user?.permissions, "transfer", "approve");
  const canRejectTransfer = can(user?.permissions, "transfer", "reject");
  const [ruleCheck, setRuleCheck] = useState([]);
  const [ruleReason, setRuleReason] = useState("");
  const showReceipt = !isIC && ["dispatched", "partially_received", "completed", "returning"].includes(transfer.status);
  useEffect(() => {
    if (!isIC || transfer.status !== "waiting_approval") return;
    axios.get(`${API}/transfers/${transfer.id}`).then((r) => setRuleCheck(r.data?.dest_rule_check || [])).catch(() => {});
  }, [isIC, transfer.id, transfer.status]);
  const st = transfer.status;
  const semuaRoll = rollTransfer(transfer);
  const [dimuat, setDimuat] = useState(null);        // hasil centang di jendela ini; null = catatan dokumennya
  useEffect(() => { setDimuat(null); }, [transfer.id, transfer.muat?.updated_at]);
  const naik = dimuat || rollDimuat(transfer, semuaRoll);
  const siapMuat = !isIC && ["approved", "picking", "staging"].includes(st) && semuaRoll.length > 0;
  // PP-03 (PG-918) — hanya roll yang tercatat dimuat yang berangkat; yang tertinggal disebut sebelum petugas memutuskan.
  const lanjut = async (status) => {
    if (status !== "dispatched" || isIC || !semuaRoll.length) { onUpdateStatus(transfer.id, status); return; }
    const sisa = semuaRoll.filter((r) => !naik.includes(r.roll_id));
    if (sisa.length && !(await askConfirm({ title: `Berangkatkan ${naik.length} roll saja?`, message: `${sisa.length} roll belum dimuat: ${sisa.slice(0, 6).map((r) => r.roll_no).join(", ")}${sisa.length > 6 ? `, dan ${sisa.length - 6} lagi` : ""}. Roll itu tetap di ${transfer.source_warehouse_name || "gudang asal"}.`,
      confirmLabel: `Berangkatkan ${naik.length} roll`, testId: "transfer-kurang-muat" }))) return;
    onUpdateStatus(transfer.id, status, { roll_ids: naik, setuju_kurang: sisa.length > 0 });
  };
  const menunggu = st === "waiting_approval";
  const bolehBatal = !["completed", "rejected", "cancelled", "partially_received", "returning", "returned"].includes(st);
  const LANJUT = {
    approved: ["start-picking-button", "picking", "Mulai pengambilan"],
    picking: ["move-to-staging-button", "staging", "Tandai siap dimuat"],
    staging: ["dispatch-button", "dispatched", "Berangkatkan"],
  }[st];
  const info = [
    isIC && ["PT asal", entityShortFromCtx(transfer.source_entity_id, transfer.source_entity_name || "Belum diisi"), "transfer-detail-source-entity"],
    isIC && ["PT tujuan", entityShortFromCtx(transfer.dest_entity_id, transfer.dest_entity_name || "Belum diisi"), "transfer-detail-dest-entity"],
    (!isIC || transfer.source_warehouse_name) && ["Gudang asal", transfer.source_warehouse_name || "Belum diisi"],
    (!isIC || transfer.dest_warehouse_name) && ["Gudang tujuan", transfer.dest_warehouse_name || "Belum diisi"],
    transfer.sales_order_number && ["Untuk pesanan", [transfer.sales_order_number, transfer.sales_order_customer].filter(Boolean).join(", "), "transfer-detail-so"],
    transfer.requested_by && ["Diajukan oleh", transfer.requested_by],
    transfer.approved_by && ["Disetujui oleh", transfer.approved_by],
    transfer.notes && ["Catatan", transfer.notes],
  ].filter(Boolean);
  const tombol = [
    menunggu && canRejectTransfer && <Button key="tolak" jenis="bahaya" testId="reject-transfer-button" onClick={() => onReject(transfer.id)}>Tolak</Button>,
    bolehBatal && <Button key="batal" testId="cancel-transfer-button" onClick={() => onCancel(transfer.id)}>Batalkan transfer</Button>,
    menunggu && canApproveTransfer && (
      <Button key="setuju" jenis="utama" testId="approve-transfer-button" onClick={() => onApprove(transfer.id, ruleReason)}>
        {isIC ? "Setujui dan pindahkan kepemilikan" : "Setujui"}</Button>),
    LANJUT && <Button key="lanjut" jenis="utama" testId={LANJUT[0]} disabled={siapMuat && st === "staging" && !naik.length} onClick={() => lanjut(LANJUT[1])}>{LANJUT[2]}</Button>,
  ].filter(Boolean);
  // Fase 3 · P5 (D-16) — satu jendela untuk transfer antar gudang dan antar PT; aksinya mengikuti jenis dan statusnya.
  return (
    <DetailPopup open onClose={onClose} testId="transfer-detail" maxWidth="max-w-4xl"
      title={transfer.code || "Rincian transfer"}
      badges={<><StatusBadge status={st} /><BaseStatusBadge tone={isIC ? "special" : "neutral"} icon="tag" testId="transfer-detail-kind">{isIC ? "Antar PT" : "Antar gudang"}</BaseStatusBadge></>}
      footer={tombol.length ? tombol : null}>
      <div className="grid gap-5 text-fs-14" data-testid="transfer-detail-modal">
        <DocumentActionsBar docType="transfer" sourceId={transfer.id} entityId={transfer.entity_id} number={transfer.code}
          label="Surat jalan transfer" esignable={false} autoCheckSignature={false} currentUser={user} />
        {/* FASE P5 — kegagalan setujui/tolak/batal tampil di jendela ini, bukan di halaman yang tertutup. */}
        <ErrorNotice message={actionError} onDismiss={onDismissActionError} testId="transfer-action-error" />
        {st === "returning" && (
          <p data-testid="transfer-returning-hint" className="text-kn-warning-text">
            Transfer ini dibatalkan saat di jalan. Terima kembali tiap roll di gudang asal supaya rollnya bisa dipakai lagi.</p>
        )}
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
          {info.map(([k, v, tid]) => (
            <div key={k} data-testid={tid} className="flex justify-between gap-3 border-b border-kn-divider pb-1">
              <dt className="text-kn-text-2">{k}</dt><dd className="text-right font-semibold">{v}</dd></div>
          ))}
        </dl>
        {ruleCheck.length > 0 && (
          <div data-testid="transfer-detail-rule-check" className="grid gap-2">
            <p className="font-semibold text-kn-danger-text">{ruleCheck.length} roll melanggar aturan gudang untuk pemilik barunya</p>
            <ul className="list-disc pl-5">{ruleCheck.slice(0, 5).map((v) => <li key={v.roll_id}>{v.roll_no} di {v.warehouse}: {v.violations[0]}</li>)}</ul>
            <label className="grid gap-1"><span className="text-fs-13 font-semibold">Alasan pengecualian, wajib diisi agar bisa disetujui</span>
              <input data-testid="transfer-approve-rule-reason" value={ruleReason} onChange={(e) => setRuleReason(e.target.value)} className="field" /></label>
          </div>
        )}
        {siapMuat && <MuatanTransfer transfer={transfer} dimuat={naik} boleh={can(user?.permissions, "transfer", "update")} onUbah={setDimuat} />}
        {(transfer.tertinggal || []).length > 0 && <p data-testid="transfer-tertinggal">{transfer.tertinggal.length} roll tidak ikut dimuat dan tetap di {transfer.source_warehouse_name || "gudang asal"}: {transfer.tertinggal.map((r) => r.roll_no).join(", ")}.</p>}
        {showReceipt && <TransferReceiptPanel transfer={transfer} user={user} onChanged={onReceiptChanged} />}
        <section className="grid gap-2">
          <h4 className="font-bold">Barang</h4>
          <ResponsiveTable testId="transfer-items" rows={transfer.items || []} rowKey={(it, i) => `${it.product_id || it.sku}-${i}`} empty="Belum ada barang."
            columns={[
              { key: "product_name", header: "Barang", mobile: "title", render: (it) => <span title={it.sku}>{it.product_name || it.sku}</span> },
              { key: "lots", header: "Lot", render: (it) => (it.lots || []).join(", ") },
              isIC ? null : { key: "owner", header: "Pemilik", render: (it) => (it.owner_entity_id ? entityShortFromCtx(it.owner_entity_id) : "") },
              { key: "rolls", header: "Roll", align: "right", render: (it) => it.qty_rolls || it.rolls?.length || "" },
              { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.qty} unit={it.unit} /> },
            ].filter(Boolean)} />
        </section>
        {/* M-3 — jurnal antar PT (hanya transfer antar PT, sebesar biaya). */}
        {isIC && je && <JurnalAntarPt je={je} />}
      </div>
    </DetailPopup>
  );
}

function JurnalAntarPt({ je }) {
  return (
    <section data-testid="transfer-detail-je-intercompany" className="grid gap-2">
      <h4 className="font-bold">Jurnal antar PT, sebesar biaya</h4>
      {!je.posted ? (
        <p data-testid="je-ic-not-posted">Jurnalnya belum dibuat: {je.reason === "zero_cost"
          ? "barang ini belum punya harga pokok."
          : je.reason === "already_posted" ? "jurnal untuk transfer ini sudah pernah dibuat."
            : <>sebabnya tercatat di <a href="?view=posting-failures" className="font-semibold text-kn-action underline">Jurnal gagal</a>.</>}</p>
      ) : (
        <>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
            {[["Jumlah nilai", formatCurrency(je.total), "je-ic-total"], ["Nomor pasangan", je.pair_id, "je-ic-pair"],
              je.source_je && [`Jurnal ${entityShortFromCtx(je.source_je.entity_id)}`, je.source_je.number, "je-ic-source"],
              je.dest_je && [`Jurnal ${entityShortFromCtx(je.dest_je.entity_id)}`, je.dest_je.number, "je-ic-dest"]].filter(Boolean).map(([k, v, tid]) => (
              <div key={tid} className="flex justify-between gap-3 border-b border-kn-divider pb-1"><dt className="text-kn-text-2">{k}</dt>
                <dd data-testid={tid} className="break-all text-right font-semibold">{v}</dd></div>
            ))}
          </dl>
          {Array.isArray(je.breakdown) && je.breakdown.length > 0 && (
            <ResponsiveTable testId="je-ic-breakdown" rows={je.breakdown} rowKey={(b, i) => `${b.sku}-${i}`} columns={[
              { key: "name", header: "Barang", mobile: "title", render: (b) => <span title={b.sku}>{b.name || b.sku}</span> },
              { key: "qty", header: "Jumlah", align: "right", render: (b) => formatQty(b.qty) },
              { key: "unit_cost", header: "Biaya per satuan", align: "right", render: (b) => (b.unit_cost === undefined ? "" : formatCurrency(b.unit_cost)) },
              { key: "value", header: "Nilai", align: "right", mobile: "amount", render: (b) => formatCurrency(b.value) },
            ]} />
          )}
        </>
      )}
    </section>
  );
}
