/**
 * PrSourcingPanel (FASE E) — Routing & REALISASI Purchase Requisition per BARIS.
 *
 * Satu PR sering campur: sebagian barang dibeli jadi (`purchase`), sebagian diproses
 * lewat mitra (`makloon`). Panel ini menampilkan progres realisasi per baris dan
 * menyediakan dua aksi: **Buat PO** (semua baris beli, atau yang dipilih; membuka form Buat PO yang sudah terisi) dan
 * **Buat Order Makloon** (1 klik → Wizard Makloon ter-prefill dari Resep Proses).
 */
import { useCallback, useEffect, useState } from "react";
import { Boxes, RefreshCw, ShoppingCart } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { CentangBaris, Samping } from "./daftarBagian";
import BuatPOModal from "../admin/po/BuatPOModal";
import MakloonWizard from "./makloon/MakloonWizard";
import { kabarPoBahan } from "./makloon/MkoPoBahan";
import { denganPeringatan } from "./PemasokPesananKhusus";
import { FULFILLMENT_META, makloonPrefill, prSourcing, REALIZATION_META } from "./supplier-items/supplierItemsApi";

const NADA = { open: "neutral", partially_realized: "warning", realized: "success" };

export default function PrSourcingPanel({ pr, onChanged, reload }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState([]);            // line_no baris purchase terpilih
  const [showPo, setShowPo] = useState(false);
  const [wizard, setWizard] = useState(null);         // { lineNo, prefill }

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await prSourcing(pr.id);
      setData(res);
      setErr("");
    } catch (e) {
      setErr(apiErrorText(e, "Pemenuhan tidak bisa dimuat."));
    } finally { setLoading(false); }
  }, [pr.id]);

  useEffect(() => { load(); }, [load, pr.status, pr.po_number]);   // sesudah PR dijadikan PO, pemenuhannya ikut terbaru

  const lines = data?.lines || [];
  const summary = data?.summary || {};
  const openPurchase = lines.filter((l) => l.fulfillment_mode === "purchase" && l.remaining_qty > 0);
  const canAct = pr.status === "approved" || pr.status === "converted";

  function toggle(lineNo) {
    setPicked((prev) => (prev.includes(lineNo) ? prev.filter((n) => n !== lineNo) : [...prev, lineNo]));
  }

  async function openWizard(lineNo) {
    setBusy(true); setErr("");
    try {
      const pre = await makloonPrefill(pr.id, lineNo);
      if (!pre.ready) { setErr(pre.reason || "Resep makloon untuk barang ini belum ada."); return; }
      setWizard({ lineNo, prefill: pre });
    } catch (e) {
      setErr(apiErrorText(e, "Order makloon tidak bisa disiapkan."));
    } finally { setBusy(false); }
  }

  const kolom = [
    canAct && openPurchase.length > 0 && { key: "pilih", header: "", mobile: "subtitle", render: (l) => (l.fulfillment_mode === "purchase" && l.remaining_qty > 0
      ? <CentangBaris testId={`pr-source-pick-${l.line_no}`} label={`Pilih ${l.product_name}`} checked={picked.includes(l.line_no)} onChange={() => toggle(l.line_no)} />
      : <span aria-hidden="true" />) },
    { key: "product_name", header: "Barang", mobile: "title", lebar: 260 },
    { key: "mode", header: "Pemenuhan", mobile: "subtitle",
      render: (l) => <span data-testid={`pr-source-mode-${l.line_no}`}>{(FULFILLMENT_META[l.fulfillment_mode] || {}).label || l.fulfillment_mode}</span> },
    { key: "quantity", header: "Diminta", align: "right", render: (l) => `${formatQty(l.quantity)} ${l.unit || ""}` },
    { key: "remaining_qty", header: "Sisa", align: "right",
      render: (l) => <b data-testid={`pr-source-remaining-${l.line_no}`}>{formatQty(l.remaining_qty)} {l.unit}</b> },
    { key: "jejak", header: "Sudah jadi", lebar: 280, render: (l) => ((l.realizations || []).length === 0 ? "Belum ada" : (l.realizations || []).map((r, i) => (
      // G4-12: yang PO-nya batal/ditolak dicoret — jumlahnya terbuka lagi.
      <span key={i} data-testid={`pr-source-ref-${l.line_no}-${i}`} className="mr-2"
        title={r.voided ? `${r.ref_number} batal, jumlahnya terbuka lagi${r.voided_reason ? `: ${r.voided_reason}` : ""}` : undefined}>
        <span className={r.voided ? "text-kn-text-2 line-through" : "font-semibold"}>{r.ref_number}</span><Samping>{formatQty(r.qty)}{r.voided ? ", batal" : ""}</Samping>
      </span>))) },
  ];

  return (
    <section data-testid="pr-sourcing-panel">
      <div className="mb-2 flex items-center gap-2">
        <h3 className="text-fs-14 font-bold">Pemenuhan</h3>
        <StatusBadge testId="pr-realization-status" tone={NADA[summary.realization_status] || "neutral"} icon="dot"
          label={(REALIZATION_META[summary.realization_status] || {}).label || "—"} />
        <span className="text-fs-14 text-kn-text-2"><span data-testid="pr-kpi-lines">{summary.realized_lines ?? 0}/{summary.total_lines ?? 0}</span> baris,
          {" "}<span data-testid="pr-kpi-qty">{formatQty(summary.realized_qty || 0)} / {formatQty(summary.total_qty || 0)}</span></span>
        <IconButton kecil className="ml-auto" icon={RefreshCw} label="Muat ulang pemenuhan" testId="pr-sourcing-refresh" onClick={load} />
      </div>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="pr-sourcing-error" />
      <ResponsiveTable testId="pr-sourcing" columns={kolom} rows={lines} rowKey="line_no" loading={loading && !data} rowTestId={(l) => `pr-source-line-${l.line_no}`}
        empty="Belum ada baris di permintaan ini." what="baris"
        actions={canAct && lines.some((l) => l.fulfillment_mode === "makloon" && l.remaining_qty > 0) ? (l) => (l.remaining_qty > 0 && l.fulfillment_mode === "makloon" ? (
          <Button kecil icon={Boxes} testId={`pr-source-makloon-${l.line_no}`} disabled={busy} onClick={() => openWizard(l.line_no)}>Buat order makloon</Button>) : null) : undefined} />
      {canAct && openPurchase.length > 0 && (
        <div className="kn-toolbar mt-2">
          <span className="text-fs-14 text-kn-text-2">{picked.length > 0 ? `${picked.length} baris dipilih.` : `Tanpa pilihan, semua ${openPurchase.length} baris beli masuk satu PO.`}</span>
          <div className="kn-toolbar-actions">
            <Button jenis="utama" icon={ShoppingCart} testId="pr-realize-po-open" onClick={() => setShowPo(true)}>{picked.length ? "Buat PO dari baris terpilih" : "Buat PO"}</Button>
          </div>
        </div>
      )}

      {showPo && (
        <BuatPOModal prs={[pr]} pilih={picked.length ? { [pr.id]: picked } : null} onClose={() => setShowPo(false)}
          onSaved={(po, hasil) => { onChanged?.(denganPeringatan(`${po.po_number} dibuat.`, hasil), hasil); setShowPo(false); setPicked([]); load(); reload?.(pr.id); }} />
      )}

      {/* Wizard Makloon ter-prefill dari baris PR */}
      {wizard && (
        <MakloonWizard
          selectedEntity={pr.entity_id}
          prefill={wizard.prefill}
          prContext={{ pr_id: pr.id, pr_number: pr.number, line_no: wizard.lineNo }}
          onClose={() => { setWizard(null); reload?.(pr.id); }}   /* yang ditolak karena nilainya: PR kini menunggu persetujuan */
          onSaved={(order) => {
            setWizard(null);
            onChanged?.(`Order Makloon ${order?.mko_number || ""} dibuat dari ${pr.number}.`);
            if (kabarPoBahan(order)) setErr(kabarPoBahan(order));
            load();
            reload?.(pr.id);
          }}
          onError={setErr}
        />
      )}
    </section>
  );
}
