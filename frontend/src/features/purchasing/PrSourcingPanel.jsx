/**
 * PrSourcingPanel (FASE E) — Routing & REALISASI Purchase Requisition per BARIS.
 *
 * Satu PR sering campur: sebagian barang dibeli jadi (`purchase`), sebagian diproses
 * lewat mitra (`makloon`). Panel ini menampilkan progres realisasi per baris dan
 * menyediakan dua aksi: **Realisasi ke PO** (boleh sebagian baris) dan
 * **Buat Order Makloon** (1 klik → Wizard Makloon ter-prefill dari Resep Proses).
 */
import { useCallback, useEffect, useState } from "react";
import { Boxes, RefreshCw, ShoppingCart } from "lucide-react";
import KNDatePicker from "@/components/KNDatePicker";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import { GroupEntityNotice, isGroupEntityPartner, supplierOptionLabel } from "../../components/GroupEntityBadge";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import SiteSelect from "../../components/SiteSelect";
import StatusBadge from "../../components/StatusBadge";
import { CentangBaris, Isian, Samping } from "./daftarBagian";
import MakloonWizard from "./makloon/MakloonWizard";
import { kabarPoBahan } from "./makloon/MkoPoBahan";
import { AlasanPemasok, denganPeringatan } from "./PemasokPesananKhusus";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";
import { FULFILLMENT_META, makloonPrefill, prSourcing, realizePo, REALIZATION_META } from "./supplier-items/supplierItemsApi";

const NADA = { open: "neutral", partially_realized: "warning", realized: "success" };

export default function PrSourcingPanel({ pr, suppliers, warehouses, onChanged, reload }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState([]);            // line_no baris purchase terpilih
  const [showPo, setShowPo] = useState(false);
  const [supplierId, setSupplierId] = useState(pr.preferred_supplier_id || "");
  const lebih = useAlasanLebih();
  const [alasan, setAlasan] = useState("");   // G1-H — pemasok bukan pemenang sample pesanan khusus
  const [siteId, setSiteId] = useState(pr.ship_to_site_id || "");
  const [expDate, setExpDate] = useState("");
  const [wizard, setWizard] = useState(null);         // { lineNo, prefill }
  const [poErr, setPoErr] = useState("");             // Fase 4 · R3 — galat pop-up realisasi (tampil di pop-up)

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
  // FASE E-7 (E7.2) — pemasok terpilih pada modal realisasi (lencana + tombol mati).
  const selectedSupplier = (suppliers || []).find((s) => s.id === supplierId) || null;
  const supplierIsGroupEntity = isGroupEntityPartner(selectedSupplier);
  const summary = data?.summary || {};
  const openPurchase = lines.filter((l) => l.fulfillment_mode === "purchase" && l.remaining_qty > 0);
  const canAct = pr.status === "approved" || pr.status === "converted";

  function toggle(lineNo) {
    setPicked((prev) => (prev.includes(lineNo) ? prev.filter((n) => n !== lineNo) : [...prev, lineNo]));
  }

  async function doRealizePo() {
    if (!supplierId) { setPoErr("Pilih pemasoknya dulu."); return; }
    setBusy(true); setPoErr("");
    try {
      const res = await realizePo(pr.id, {
        supplier_id: supplierId, ship_to_site_id: siteId, warehouse_id: siteId ? "" : (pr.warehouse_id || ""),
        line_nos: picked, expected_delivery_date: expDate, supplier_reason: alasan.trim(), over_reason: lebih.kirim,
      });
      onChanged?.(denganPeringatan(`${res.po.po_number} dibuat.`, res), res);
      setShowPo(false); setPicked([]); lebih.kosongkan();
      await load();
      reload?.(pr.id);
    } catch (e) {
      setPoErr(lebih.galat(e, "PO tidak bisa dibuat."));
    } finally { setBusy(false); }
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
            <Button icon={ShoppingCart} testId="pr-realize-po-open" onClick={() => { setPoErr(""); setShowPo(true); }}>Buat PO dari baris ini</Button>
          </div>
        </div>
      )}

      <FormModal open={showPo} onClose={() => setShowPo(false)} size="sm" icon={ShoppingCart} testId="pr-realize-po-modal"
        title={`Buat PO dari ${pr.number}`}
        subtitle="Harga diambil dari kontrak pembelian bila ada, lalu perkiraan permintaan, barang pemasok, daftar harga, terakhir data barang."
        busy={busy} error={poErr}
        footer={(
          <div className="kn-modal-actions">
            <Button disabled={busy} onClick={() => setShowPo(false)}>Batal</Button>
            <Button jenis="utama" testId="pr-realize-confirm" sibuk={busy} disabled={supplierIsGroupEntity} onClick={doRealizePo}
              title={supplierIsGroupEntity ? `${selectedSupplier?.name} adalah PT di dalam grup. Pakai menu Antar PT.` : undefined}>
              {supplierIsGroupEntity ? "Pakai menu Antar PT" : "Buat PO"}</Button>
          </div>
        )}>
        <div className="grid gap-3">
          <Isian label="Pemasok *">
            <KNSelect data-testid="pr-realize-supplier" className="field" value={supplierId} searchable
              onValueChange={setSupplierId} placeholder="Pilih pemasok" options={suppliers.map((s) => ({ value: s.id, label: supplierOptionLabel(s) }))} />
          </Isian>
          {isGroupEntityPartner(selectedSupplier) && <GroupEntityNotice partner={selectedSupplier} docLabel="PO dari permintaan ini" />}
          <AlasanPemasok prs={[pr]} value={alasan} onChange={setAlasan} testId="pr-realize-supplier-reason" />
          <AlasanLebih lebih={lebih} testId="pr-realize-over-reason" />
          <SiteSelect testId="pr-realize-site" value={siteId} onChange={setSiteId} entityId={pr.entity_id || ""} />
          <Isian label="Perkiraan tanggal terima"><KNDatePicker data-testid="pr-sourcing-exp-date" value={expDate} onChange={setExpDate} /></Isian>
          <p className="text-fs-14 text-kn-text-2">Baris yang masuk: <b data-testid="pr-realize-lines">
            {(picked.length > 0 ? picked : openPurchase.map((l) => l.line_no)).join(", ")}</b></p>
        </div>
      </FormModal>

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
