import { useState } from "react";
import { FileText, Printer } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { can, roleLabel } from "../../../config/roles";
import { formatCurrency, formatDate, formatQty, formatDecimal } from "../../../utils/formatters";
import { printRollLabelsBulk } from "../../../utils/rollLabels";
import { taxBreakdownRows } from "../../../utils/taxBreakdown";
import Button from "../../../components/Button";
import { DualName } from "../../../components/DualName";
import OrderBriefPanel from "../../../components/OrderBrief";   // G1-A
import QtyDual from "../../../components/QtyDual";      // FASE U — dua satuan
import PerkiraanSelesai from "../../../components/PerkiraanSelesai";   // G6-A
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";   // FIX-6 × FIX-8 — penanda baris PO
import DocRefsPanel from "../../documents/trace/DocRefsPanel";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import RelatedDocsPanel from "../../documents/RelatedDocsPanel";
import { SupplierCardLink } from "../../finance/cards/partyCards";
import { Bagian, DaftarNilai, Samping } from "../../purchasing/daftarBagian";
import { nilaiRetur } from "../../purchasing/hargaRetur";
import { useEntityScope } from "../../../context/EntityScopeContext";
import KirimLabelQrButton from "../../rfid/KirimLabelQr";
import { CetakUlangButton } from "../../rfid/CetakUlangDialog";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";   // Paket B — cetak label RFID dari dokumen
import { kalimatLangkah } from "./hargaBeli";
import { POCloseSettlementPanel } from "./POCloseSettlementPanel";
import PODeviationBanner from "./PODeviationBanner";
import POPenolakan from "./POPenolakan";
import POReceiptVariancePanel from "./POReceiptVariancePanel";
import POTahap from "./POTahap";
import POTimeline from "./POTimeline";
import { POVarianceTasksPanel } from "./POVarianceTasksPanel";
import POVersionHistory from "./POVersionHistory";
import { alasanSetuju, billingState, lateState, lebihKontrak } from "./poUtils";

/** Cetak massal label QR semua roll yang lahir dari PO ini (popup) atau kirim ke antrean printer gudang. */
function PrintPoLabelsButton({ po, tp }) {
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState("");
  const fetchRolls = async () => {
    const { data } = await axios.get(`${API}/rfid/labels`, { params: { po_id: po.id } });
    return data;
  };
  const go = async () => {
    setBusy(true); setInfo("");
    try {
      const data = await fetchRolls();
      if (!data.count) { setInfo("Belum ada roll yang diterima dari PO ini."); return; }
      await printRollLabelsBulk(data.rolls, { po_number: data.po_number || po.po_number });
      setInfo(`${data.count} label dikirim ke printer.`);
    } catch (e) { setInfo(e.response?.data?.detail?.message || "Gagal memuat roll PO."); } finally { setBusy(false); }
  };
  return (
    <>
      <button data-testid={`${tp}print-roll-labels`} disabled={busy} onClick={go} className="secondary-button btn-sm">
        <Printer size={14} /> {busy ? "Menyiapkan…" : "Cetak Label Semua Roll"}
      </button>
      <KirimLabelQrButton ambilRolls={async () => (await fetchRolls()).rolls || []} source={`po:${po.id}`} testId={`${tp}queue-roll-labels`}
        infoTestId={`${tp}queue-roll-labels-info`} className="secondary-button btn-sm" ikon={13} />
      <CetakUlangButton source={`po:${po.id}`} testId={`${tp}cetak-ulang`} className="secondary-button btn-sm" />
      {/* Paket B — label RFID 70 × 22 (tulis chip) roll PO ini, urut nomor roll; dialog konfirmasi dulu */}
      <PrintRfidButton source={`po:${po.id}`} testId={`${tp}print-rfid`} className="secondary-button btn-sm"
        title={`Cetak label RFID — PO ${po.po_number || ""}`.trim()} />
      {info && <span className="text-fs-12 text-kn-text-2" data-testid={`${tp}print-roll-labels-info`}>{info}</span>}
    </>
  );
}

/** Asal harga satu baris (kontrak, harga terakhir, dan seterusnya). */
const ASAL_HARGA = {
  contract: "Kontrak", manual_override: "Diubah manual", manual: "Manual", supplier_item: "Harga terakhir", price_list: "Daftar harga",
  pr_estimate: "Estimasi permintaan", product_master: "Harga di data barang", last_po: "Harga terakhir", blanket: "Kontrak Pembelian", rfq: "Penawaran menang",
  special_order_contract: "Kontrak pemenang sample",
};

function PenandaBaris({ item, i }) {   // FIX-6 — minta inspeksi & retur tolak QC (ganti barang / potong tagihan)
  const ganti = Number(item.replaced_qty || 0); const retur = Number(item.returned_qty || 0);
  if (!item.inspection_requested && ganti <= 0 && retur <= 0) return null;
  return (
    <span className="mt-1 flex flex-wrap gap-1 text-fs-12" data-testid={`po-item-${i}-fix6`}>
      {item.inspection_requested && <StatusBadge tone="special" icon="tag" label="Minta inspeksi" />}
      {ganti > 0 && <StatusBadge tone="info" icon="truck" testId={`po-item-${i}-replaced`}>ganti barang {formatQty(item.replaced_qty)} {item.unit}</StatusBadge>}
      {retur > 0 && <StatusBadge tone="neutral" icon="archive" testId={`po-item-${i}-returned`}>diretur (potong tagihan) {formatQty(item.returned_qty)} {item.unit}</StatusBadge>}
    </span>
  );
}

const KOLOM_BARANG = [
  { key: "barang", header: "Barang", mobile: "title", wrap: true, lebar: 320,
    render: (it, i) => <><DualName item={it} testId={`po-item-dualname-${i}`} /><PenandaBaris item={it} i={i} /></> },
  { key: "pesan", header: "Dipesan", align: "right",
    render: (it, i) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} factor={it.unit_factor} factorTo={it.unit_factor_to} compact testId={`po-item-${i}-plan-dual`} /> },
  { key: "terima", header: "Diterima", align: "right",
    render: (it, i) => {
      const pesan = Number(it.quantity || 0); const persen = pesan > 0 ? Math.min(100, Math.round((Number(it.received_qty || 0) / pesan) * 100)) : 0;
      return <><QtyDual rolls={it.received_rolls} measure={it.received_qty} unit={it.unit} compact testId={`po-item-${i}-recv-dual`} /><Samping>{formatDecimal(persen)}%</Samping></>;
    } },
  { key: "harga", header: "Harga", align: "right",
    render: (it, i) => (
      <span data-testid={`po-item-source-${i}`} title={Array.isArray(it.sourcing_explain) ? it.sourcing_explain.map(kalimatLangkah).join("\n") : undefined}>
        {formatCurrency(it.price || 0)}{Number(it.discount_percent) > 0 && <Samping testId={`po-item-disc-${i}`}>diskon {formatDecimal(it.discount_percent)}%</Samping>}
        {it.price_source && <Samping>{[ASAL_HARGA[it.price_source] || it.price_source, it.contract_number].filter(Boolean).join(" ")}</Samping>}
      </span>
    ) },
  { key: "jumlah", header: "Jumlah", align: "right", mobile: "amount",
    render: (it) => <span className="font-semibold">{formatCurrency(it.line_total ?? it.subtotal ?? Number(it.quantity || 0) * (it.price || 0))}</span> },
];

export const barangDatang = (po) => ["receiving", "partial", "completed", "closed_short"].includes(po.status);

/** Keadaan yang perlu dibaca sebelum hal lain: telat, butuh persetujuan, harga di atas daftar, anggaran, ditutup kurang. */
function Perhatian({ po, perms, onOpenDocument }) {
  const telat = lateState(po);
  const rantai = Array.isArray(po.approval_chain) ? po.approval_chain : [];
  const anggaran = po.budget_check?.warnings || [];
  return (
    <>
      {telat && (
        <p className="notice-bar warning" data-testid="po-compact-late"><span>Tanggal janji pemasok {formatDate(telat.eta)} sudah lewat {telat.days} hari
          dan barangnya belum lengkap. Hubungi pemasok, atau tutup PO bila sisanya tidak akan dikirim.</span></p>
      )}
      {po.status === "waiting_approval" && po.required_approval_role && (
        <p className="notice-bar warning" data-testid="po-approval-badge"><span>Menunggu persetujuan <b>{roleLabel(po.required_approval_role)}</b>
          {rantai.length > 1 ? ` (tingkat ${rantai.filter((l) => l.status === "approved").length + 1} dari ${rantai.length})` : ""}.{alasanSetuju(po) ? ` ${alasanSetuju(po)}${lebihKontrak(po) ? `: ${lebihKontrak(po)}` : ""}.` : ""} Tugas
          barang masuk dibuat sesudah disetujui.</span></p>
      )}
      {po.price_deviation?.flagged && <PODeviationBanner deviation={po.price_deviation} />}
      {anggaran.length > 0 && (
        <div data-testid="po-budget-warning" className="notice-bar warning"><span>
          <b>{po.budget_check?.mode === "block" ? "Melewati anggaran." : "Peringatan anggaran."}</b>{" "}
          {anggaran.map((w, i) => <span key={i} data-testid={`po-budget-warning-${i}`}>{w} </span>)}
          {po.budget_key ? `(anggaran ${po.budget_dimension === "category" ? "kategori" : "akun"} ${po.budget_key})` : ""}
        </span></div>
      )}
      <POPenolakan po={po} perms={perms} onOpenDocument={onOpenDocument} />
    </>
  );
}

/**
 * Isi jendela rincian PO. Hutang dan pembayaran pemasok hanya lewat Tagihan Supplier; di sini cukup keadaannya.
 * Tombol tindakannya ada di kaki jendela (`POCompactPanel`).
 */
export default function PODetailPanel({ po, currentUser, onAmend, onChanged, onOpenDocument }) {
  const { lingkupGudang } = useEntityScope() || {};
  if (!po) return null;
  const perms = currentUser?.permissions;
  const datang = barangDatang(po);
  const grand = Number(po.grand_total ?? po.total_amount ?? 0);
  const billed = Number(po.billed_total ?? 0);
  const unbilled = Number(po.unbilled_total ?? Math.max(grand - billed, 0));
  const nBill = Number(po.bill_count ?? 0);
  const tagihan = billingState(po);
  const items = po.items || [];
  const papan = po.papan || {};
  const termin = [po.payment_term?.code && `${po.payment_term.code}${po.payment_term.net_days ? ` (${po.payment_term.net_days} hari)` : ""}`,
    po.payment_due_date && `jatuh tempo ${formatDate(po.payment_due_date)}`].filter(Boolean).join(", ");
  const pajakHarga = po.price_includes_ppn === true ? "Sudah termasuk PPN" : po.price_includes_ppn === false ? "Belum termasuk PPN" : "";

  return (
    <div className="space-y-4" data-testid="po-detail-panel">
      <Perhatian po={po} perms={perms} onOpenDocument={onOpenDocument} />
      <DaftarNilai testId="po-detail-ringkas" isi={[
        ["Pemasok", <SupplierCardLink key="s" id={po.supplier_id} name={po.supplier_name} perms={perms} testId="po-supplier-card" />],
        ["Dikirim ke", [po.warehouse_name, po.warehouse_city].filter(Boolean).join(", ")],
        ["Tanggal pesan", formatDate(po.order_date || po.created_at)],
        ["Perkiraan datang", po.expected_delivery_date ? formatDate(po.expected_delivery_date) : "", "po-detail-eta"],
        ["Barang mulai masuk", papan.first_receipt_at ? formatDate(papan.first_receipt_at) : ""],
        ["Total", formatCurrency(grand), "po-compact-grand"],
        termin && ["Pembayaran", termin, "po-detail-terms"],
        pajakHarga && ["Harga", pajakHarga],
        po.parent_po_number && ["Dari kontrak", po.parent_po_number],
        papan.pr_number && ["Dari permintaan", papan.pr_number],
        (papan.sales_name || papan.so_numbers?.length > 0) && ["Untuk pesanan", [papan.sales_name, ...(papan.so_numbers || [])].filter(Boolean).join(", "), "po-detail-sales"],
        papan.colors && ["Warna", papan.colors],
        po.notes && ["Keterangan", po.notes],
      ]} />
      <PerkiraanSelesai jenis="po" dok={po} className="border-b border-kn-row py-1.5 max-sm:text-fs-14" onSaved={() => onChanged?.()} />

      <Bagian judul={`Barang (${items.length})`} testId="po-detail-items">
        <ResponsiveTable testId="po-items" rows={items} rowKey={(_, i) => `b${i}`} columns={KOLOM_BARANG} rowTestId={(_, i) => `po-item-${i}`} empty="PO ini belum punya barang."
          below={(it, i) => (it.over_request ? <p className="text-fs-12 text-kn-warning-text" data-testid={`po-item-over-${i}`}>
            Lebih {formatQty(it.over_request.qty)} {it.over_request.unit} dari permintaannya. Alasan: {it.over_request.reason}</p> : null)} />
      </Bagian>
      {datang && <POReceiptVariancePanel variances={po.receipt_variances} />}
      <POVarianceTasksPanel po={po} onAmend={onAmend} onChanged={onChanged} />
      {po.papan && <POTahap papan={po.papan} bolehUbah={can(perms, "purchase_order", "update")} onSaved={onChanged} />}
      <OrderBriefPanel briefs={po.order_briefs} testId="po-order-brief" fileUrl={(id) => `${API}/purchase-orders/${po.id}/order-references/${id}`} />

      <div className="grid grid-cols-1 gap-x-8 gap-y-4 sm:grid-cols-2">
        {po.net_subtotal != null && (
          <Bagian judul="Harga dan pajak" testId="po-pricing-breakdown">
            <DaftarNilai kolom={1} isi={[
              ["Subtotal", formatCurrency(po.total_amount)],
              Number(po.discount_total) > 0 && ["Diskon", `- ${formatCurrency(po.discount_total)}`],
              // K-03 — PPN 12% atas DPP nilai lain → baris "DPP nilai lain (11/12)"; Total = termasuk PPN (sama dengan PDF PO).
              ...taxBreakdownRows(po, { ppnLabel: "PPN Masukan" }).filter((r) => !r.strong).map((r) => [r.label, formatCurrency(r.value)]),
              !(Number(po.ppn_amount) > 0) && ["PPN Masukan", "—"],
              [Number(po.ppn_amount) > 0 ? "Total (termasuk PPN)" : "Total", formatCurrency(po.grand_total), "po-grand-total"],
            ]} />
          </Bagian>
        )}
        {datang && (
          <Bagian judul="Tagihan pemasok" testId="po-billing-summary" kanan={tagihan && <StatusBadge tone={tagihan.perlu ? "warning" : "success"} label={tagihan.label} testId="po-billing-badge" />}>
            <DaftarNilai kolom={1} isi={[
              ["Nilai PO", formatCurrency(grand)],
              [`Sudah ditagih${nBill > 0 ? ` (${nBill} tagihan)` : ""}`, formatCurrency(billed)],
              [`Belum ditagih${po.status === "closed_short" ? " (dari nilai diterima)" : ""}`, formatCurrency(unbilled), "po-unbilled"],
            ]} />
            <p className="mt-1.5 text-fs-12 text-kn-text-2">{po.payment_status === "settled_by_return"
              ? "Seluruh nilai PO dikembalikan lewat retur. Tidak ada hutang tersisa." : "Tagihan dan pembayarannya dibuat di Keuangan, Tagihan Pemasok."}</p>
          </Bagian>
        )}
      </div>
      {po.status === "closed_short" && <POCloseSettlementPanel po={po} />}
      {po.returns?.length > 0 && (
        <Bagian judul="Retur ke pemasok">
          <DaftarNilai kolom={1} isi={po.returns.map((r) => [[r.number, r.debit_note_number].filter(Boolean).join(", "), nilaiRetur(r, lingkupGudang)])} />
        </Bagian>
      )}

      <Bagian judul="Dokumen" testId="po-detail-dokumen">
        <DocumentActionsBar docType="purchase_order" sourceId={po.id} entityId={po.entity_id} number={po.po_number} label="Pesanan Pembelian"
          esignable currentUser={currentUser} />
        {datang && <RelatedDocsPanel title="Penerimaan gudang" sourceId={po.id} entityId={po.entity_id} number={po.po_number} currentUser={currentUser}
          docs={[{ docType: "po_receipt", label: "Bukti terima per PO" }, { docType: "put_away", label: "Daftar taruh di rak" }]} />}
        {(["receiving", "partial", "completed"].includes(po.status)) && (
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {can(perms, "wms", "view") && <PrintPoLabelsButton po={po} tp="popup-" />}
            {po.status === "completed" && <Button kecil icon={FileText} testId="popup-view-receiving-goods-doc"
              onClick={() => window.open(`/api/inbound/po/${po.id}/receiving-goods-document`, "_blank")}>Dokumen penerimaan barang</Button>}
          </div>
        )}
      </Bagian>
      {/* PK-44 (IA-13) — satu panel relasi: referensi tersimpan + garis tahapan PR → PO → terima → biaya masuk → tagihan */}
      <DocRefsPanel docType="purchase_order" docId={po.id} onOpenDocument={onOpenDocument} withStages />
      {po.amendments?.length > 0 && <POVersionHistory amendments={po.amendments} currentVersion={Number(po.version || 1)} />}
      <POTimeline po={po} />
    </div>
  );
}
