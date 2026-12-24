/**
 * APSupplierDetail (S5, pelatihan keuangan 18 Nov) — rincian hutang SATU pemasok (pop-up dari Keuangan › Hutang ›
 * Hutang per Pemasok). Sumber: `GET /vendor-bills/payables/by-supplier/{id}` (`ap_party_service.supplier_detail`).
 *
 *  · Kepala: nama pemasok (tautan kartu pemasok) · PT · kartu angka yang menyaring tabel tagihan (Sisa hutang · Lewat jatuh
 *    tempo · Bisa dibayar langsung · Lewat kontrabon).
 *  · Bilah: cari tagihan · saringan · pilih semua · jumlah · [Bayar terpilih]. Unduh rekap (CSV) di kaki tabel.
 *  · Tabel tagihan terbuka: centang (hanya tagihan yang bisa dibayar langsung) · umur · sisa · [Bayar] (form satu tagihan
 *    `PaySupplierModal`). Tagihan yang dipegang kontrabon aktif tidak bisa dicentang/dibayar langsung (PK-05) — ditulis
 *    "Bayar lewat kontrabon …".
 *  · Kontrabon terbuka: status, sisa bersih, [Bayar] bila status kontrabon boleh dibayar (kebijakan PT dari server).
 *  · Potongan belum dipakai (nota debit + uang muka ke pemasok): nota debit dipotong lewat kontrabon; uang muka dipotong
 *    otomatis di form Bayar tagihan (G5-B) atau lewat kontrabon.
 *  · G5-B (E7) — Uang muka ke pemasok (`SupplierPrepaymentsPanel`): daftar UMP pemasok ini + "Beri uang muka" + aksi;
 *    izin per jenis hutang pemasok (`vendorKind` dari baris daftar: non-produk → Hutang Biaya).
 *  · Semua PT: tombol bayar mati + alasan tertulis (L4).
 */
import { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, FileText, Layers, PiggyBank, Route, Wallet, X } from "lucide-react";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { ListToolbar, MetricRow, SearchInput } from "../../../components/ListPageParts";
import Button, { IconButton } from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { can } from "../../../config/roles";
import { openTrace } from "../../documents/trace/traceDeepLink";
import DocLink from "../../documents/preview/DocLink";   // Meja gelombang 2 — nomor tagihan/kontrabon membuka rincian barang
import { DocPill, SupplierCardLink } from "../cards/partyCards";
import StatusBadge from "../../../components/StatusBadge";
import EmptyState from "../../../components/EmptyState";
import { Angka, useHalaman } from "../tabelUang";
import { TEKS_PILIH_PT } from "../payments/ReceivePaymentModal";
import { CSV_TAGIHAN, bisaDibayarLangsung } from "./apPartyApi";
import SupplierPrepaymentsPanel from "./SupplierPrepaymentsPanel";

const SARING_TAGIHAN = [
  { key: "semua", label: "Semua tagihan" },
  { key: "lewat", label: "Lewat jatuh tempo" },
  { key: "langsung", label: "Bisa dibayar langsung" },
  { key: "kontrabon", label: "Lewat kontrabon" },
];

/** Umur tagihan: ikon + teks + warna (StatusBadge), bukan warna saja. */
function UmurPill({ b }) {
  const lewat = b.days_past_due > 0;
  return (
    <StatusBadge testId={`ap-detail-age-${b.bill_id}`} className="whitespace-nowrap" tone={lewat ? "danger" : "success"}
      icon={lewat ? "alert" : "check"}
      label={lewat ? `Lewat ${b.days_past_due} hari` : b.days_past_due === 0 ? "Jatuh tempo hari ini" : `${-b.days_past_due} hari lagi`} />
  );
}

const Jejak = ({ docType, id, number, testId }) => (
  <IconButton icon={Route} kecil label={`Jejak dokumen ${number}`} testId={testId} onClick={() => openTrace({ docType, docId: id, number })} />
);

export default function APSupplierDetail({ detail, loading, error, onRetry, onClose, currentUser, allPt, ptName,
  onPayOne, onPayMany, notice = "", vendorKind = "" }) {
  const perms = currentUser?.permissions;
  const canPayBill = can(perms, "vendor_bill", "pay");
  const canPayCb = can(perms, "contra_bon", "pay");
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("semua");
  const [pilih, setPilih] = useState({});
  const bills = detail?.bills || [];
  const t = detail?.totals || {};
  const nama = detail?.supplier?.name || "Rincian hutang pemasok";

  const rows = useMemo(() => {
    const kata = q.trim().toLowerCase();
    return bills.filter((b) => (saring === "lewat" ? b.days_past_due > 0
      : saring === "langsung" ? bisaDibayarLangsung(b) : saring === "kontrabon" ? Boolean(b.contra_bon) : true))
      .filter((b) => !kata || [b.bill_number, b.supplier_invoice_no, b.po_number, b.contra_bon?.number]
        .some((v) => String(v || "").toLowerCase().includes(kata)));
  }, [bills, q, saring]);
  const bisa = bills.filter(bisaDibayarLangsung);
  const terpilih = bisa.filter((b) => pilih[b.bill_id]);
  const totalPilih = terpilih.reduce((s, b) => s + Number(b.outstanding || 0), 0);
  // Review S5 (R-S5-05) — "pilih semua" = tagihan yang TAMPIL menurut cari/saringan (dulu semua tagihan yang bisa dibayar,
  // termasuk yang disembunyikan saringan: menyaring "Lewat jatuh tempo" lalu pilih semua ikut mencentang yang belum jatuh
  // tempo). Centang yang sudah ada di luar saringan tidak diubah.
  const bisaTampil = rows.filter(bisaDibayarLangsung);
  const semuaDipilih = bisaTampil.length > 0 && bisaTampil.every((b) => pilih[b.bill_id]);
  const toggleSemua = () => setPilih((p) => ({ ...p, ...Object.fromEntries(bisaTampil.map((b) => [b.bill_id, !semuaDipilih])) }));

  const h = useHalaman(rows, { pageSize: 10 });

  const kartu = [
    { k: "semua", label: "Sisa hutang", value: formatCurrency(t.outstanding), icon: Wallet, hint: `${t.bill_count || 0} tagihan`, testId: "ap-detail-total" },
    { k: "lewat", label: "Lewat jatuh tempo", value: formatCurrency(t.overdue), icon: AlertTriangle, tone: "var(--kn-danger-text)", testId: "ap-detail-overdue" },
    { k: "langsung", label: "Bisa dibayar langsung", value: formatCurrency(t.payable_direct), icon: CheckCircle2, testId: "ap-detail-direct" },
    { k: "kontrabon", label: "Lewat kontrabon", value: formatCurrency(t.held), icon: Layers, testId: "ap-detail-held" },
  ].map(({ k, ...c }) => ({ ...c, active: saring === k, onClick: () => setSaring(saring === k ? "semua" : k) }));

  return (
    <div className="section-card" data-testid="ap-supplier-detail">
      <div className="section-head flex-wrap items-start gap-x-2 gap-y-1.5">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
          <FileText size={15} className="flex-shrink-0 text-kn-action" aria-hidden="true" />
          <h2 className="min-w-0 normal-case break-words" data-testid="ap-detail-supplier">
            {detail?.supplier?.id
              ? <SupplierCardLink id={detail.supplier.id} name={nama} perms={perms} testId="ap-detail-card" />
              : nama}
          </h2>
          {detail?.supplier?.code && <span className="text-fs-12 font-bold text-kn-action">{detail.supplier.code}</span>}
          {(detail?.entities || []).length > 0 && (
            <span className="text-fs-12 text-kn-text-2" data-testid="ap-detail-pt">· PT {(detail.entities || []).map((e) => e.label).join(", ")}</span>
          )}
        </div>
        <button type="button" data-testid="ap-detail-close" className="icon-button flex-shrink-0" onClick={onClose} aria-label="Tutup"><X size={14} /></button>
      </div>
      <div className="section-body space-y-3">
        {notice && <div className="notice-bar success" role="status" data-testid="ap-detail-notice">{notice}</div>}
        {loading && !detail ? (
          <div className="grid gap-2" data-testid="ap-detail-loading">{[0, 1, 2].map((i) => <div key={i} className="h-9 animate-pulse rounded bg-kn-neutral-soft" />)}</div>
        ) : error ? (
          <div className="notice-bar danger flex flex-wrap items-center gap-2" role="alert" data-testid="ap-detail-error">
            <AlertTriangle size={14} aria-hidden="true" /><span className="min-w-0 flex-1">{error}</span>
            {onRetry && <button type="button" className="secondary-button btn-sm" onClick={onRetry}>Coba lagi</button>}
          </div>
        ) : detail && (
          <>
            <MetricRow testId="ap-detail-metrics" items={kartu} />
            {(canPayBill || canPayCb) && allPt && <p className="text-fs-12 text-kn-text-2" data-testid="ap-detail-pay-scope-note">{TEKS_PILIH_PT}</p>}
            <ListToolbar testId="ap-detail-toolbar" count={`${rows.length} tagihan`}
              actions={canPayBill && (
                <Button jenis="utama" testId="ap-detail-pay-many" disabled={allPt || !terpilih.length}
                  title={!terpilih.length ? "Centang tagihan yang akan dibayar." : undefined} onClick={() => onPayMany?.(terpilih)}>
                  Bayar terpilih ({terpilih.length}){terpilih.length ? ` · ${formatCurrency(totalPilih)}` : ""}
                </Button>
              )}>
              <SearchInput testId="ap-detail-search" placeholder="Cari no. tagihan / faktur / PO…" value={q} onChange={setQ}
                className="min-w-[200px] flex-1 sm:max-w-[300px]" />
              <FilterSelect testId="ap-detail-filter" ariaLabel="Saringan tagihan" value={saring} onChange={(v) => setSaring(v || "semua")} options={SARING_TAGIHAN} />
              {canPayBill && bisaTampil.length > 0 && (
                <label className="flex min-h-[36px] items-center gap-2 text-fs-13 max-sm:min-h-[44px] max-sm:text-fs-14">
                  <input type="checkbox" className="max-sm:h-5 max-sm:w-5" aria-label="Pilih semua tagihan yang bisa dibayar langsung" checked={semuaDipilih}
                    disabled={allPt} onChange={toggleSemua} data-testid="ap-detail-check-all" /> Pilih semua
                </label>
              )}
            </ListToolbar>
            {!rows.length ? (
              <EmptyState compact kind={bills.length ? "filtered" : "empty"} what="tagihan terbuka"
                title={bills.length ? undefined : "Tidak ada tagihan terbuka."} onReset={() => { setQ(""); setSaring("semua"); }}
                testId={bills.length ? "ap-detail-nomatch" : "ap-detail-empty"} />
            ) : (
              <ResponsiveTable testId="ap-detail-bills" rows={h.pageRows} rowKey="bill_id" rowTestId={(b) => `ap-detail-bill-${b.bill_id}`} what="tagihan terbuka"
                columns={[
                  canPayBill && bisaTampil.length > 0 && { key: "pilih", header: "", mobile: "title", render: (b) => (bisaDibayarLangsung(b)
                    ? <input type="checkbox" className="max-sm:h-5 max-sm:w-5" aria-label={`Pilih ${b.bill_number}`} checked={!!pilih[b.bill_id]} disabled={allPt}
                      onChange={(e) => setPilih((p) => ({ ...p, [b.bill_id]: e.target.checked }))} data-testid={`ap-detail-check-${b.bill_id}`} />
                    : <span />) },
                  { key: "bill_number", header: "Tagihan", mobile: "title", render: (b) => (
                    <DocLink docType="vendor_bill" docId={b.bill_id} number={b.bill_number} entityId={b.entity_id} perms={perms}
                      className="font-semibold" testId={`ap-detail-bill-doc-${b.bill_id}`} />) },
                  { key: "supplier_invoice_no", header: "Faktur pemasok", mobile: "subtitle", lebar: 150, render: (b) => b.supplier_invoice_no || "–" },
                  { key: "po_number", header: "PO", render: (b) => b.po_number || "–" },
                  { key: "due_date", header: "Jatuh tempo", priority: 1, render: (b) => (b.due_date ? formatDate(b.due_date) : "–") },
                  { key: "umur", header: "Umur", mobile: "badge", render: (b) => <UmurPill b={b} /> },
                  { key: "grand_total", header: "Total (Rp)", align: "right", priority: 2, render: (b) => <Angka v={b.grand_total} /> },
                  bills.some((b) => Number(b.amount_paid) > 0) && { key: "amount_paid", header: "Dibayar (Rp)", align: "right", render: (b) => <Angka v={b.amount_paid} /> },
                  { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (b) => <Angka v={b.outstanding} tebal testId={`ap-detail-sisa-${b.bill_id}`} /> },
                ]}
                cardFields={2} stickyActions
                actions={(b) => (<span className="inline-flex items-center gap-1.5">
                  {b.bill_id && <Jejak docType="vendor_bill" id={b.bill_id} number={b.bill_number} testId={`ap-detail-bill-trace-${b.bill_id}`} />}
                  {b.contra_bon ? (
                    <span className="text-fs-13 text-kn-text-2" data-testid={`ap-detail-held-${b.bill_id}`}>
                      Bayar lewat kontrabon{b.contra_bon.number ? ` ${b.contra_bon.number}` : ""}
                    </span>
                  ) : canPayBill ? (
                    <Button kecil disabled={allPt} testId={`ap-detail-pay-${b.bill_id}`} onClick={() => onPayOne?.({ type: "vendor_bill", id: b.bill_id })}>Bayar</Button>
                  ) : null}
                </span>)}
                footer={<PaginationBar {...h.bar} testId="ap-detail-bills-pager" label="tagihan" exportConfig={{ columns: CSV_TAGIHAN, ...h.unduh, filename: `rekap-hutang-${(detail?.supplier?.code || nama).replace(/[^\w-]+/g, "-").toLowerCase()}` }} />} />
            )}

            {detail.contra_bons !== null && (
              <div data-testid="ap-detail-contra-bons">
                <h3 className="mb-1.5 flex items-center gap-1.5 text-fs-13 font-bold text-kn-text"><Layers size={14} aria-hidden="true" />Kontrabon terbuka</h3>
                {!(detail.contra_bons || []).length ? (
                  <EmptyState compact kind="empty" what="kontrabon" title="Tidak ada kontrabon terbuka." testId="ap-detail-cb-empty" />
                ) : (
                  <ResponsiveTable testId="ap-detail-cb-table" rows={detail.contra_bons || []} rowTestId={(c) => `ap-detail-cb-${c.id}`} what="kontrabon"
                    columns={[
                      { key: "number", header: "Nomor", mobile: "title", render: (c) => (
                        <DocLink docType="contra_bon" docId={c.id} number={c.number} entityId={c.entity_id} perms={perms}
                          className="font-semibold" testId={`ap-detail-cb-doc-${c.id}`} />) },
                      { key: "status", header: "Status", mobile: "badge", render: (c) => <DocPill status={c.status === "scheduled_payment" ? "scheduled" : c.status} label={c.status_label} /> },
                      { key: "bill_count", header: "Faktur", align: "right", render: (c) => c.bill_count },
                      { key: "net_payable", header: "Bersih (Rp)", align: "right", render: (c) => <Angka v={c.net_payable} /> },
                      { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (c) => <Angka v={c.outstanding} tebal /> },
                    ]}
                    actions={(c) => (<span className="inline-flex items-center gap-1.5">
                      {c.id && <Jejak docType="contra_bon" id={c.id} number={c.number} testId={`ap-detail-cb-trace-${c.id}`} />}
                      {c.payable && canPayCb && Number(c.outstanding) > 0.005 ? (
                        <Button kecil disabled={allPt} testId={`ap-detail-cb-pay-${c.id}`} onClick={() => onPayOne?.({ type: "contra_bon", id: c.id })}>Bayar</Button>
                      ) : (
                        <span className="text-fs-13 text-kn-text-2" data-testid={`ap-detail-cb-wait-${c.id}`}
                          title={c.payable ? undefined : "Belum bisa dibayar — selesaikan dulu langkah kontrabonnya"}>
                          {c.payable ? "–" : "Belum bisa dibayar"}
                        </span>
                      )}
                    </span>)} />
                )}
              </div>
            )}

            <div data-testid="ap-detail-credits">
              <h3 className="mb-1.5 flex items-center gap-1.5 text-fs-13 font-bold text-kn-text"><PiggyBank size={14} aria-hidden="true" />Potongan belum dipakai</h3>
              {!(detail.credits || []).length ? (
                <EmptyState compact kind="empty" what="potongan" title="Tidak ada nota debit atau uang muka ke pemasok yang belum dipotong."
                  testId="ap-detail-credits-empty" />
              ) : (
                <>
                  <ResponsiveTable testId="ap-detail-credits-table" rows={detail.credits || []} rowKey="ref_id" rowTestId={(c) => `ap-detail-credit-${c.ref_id}`} what="potongan"
                    columns={[
                      { key: "label", header: "Dokumen", mobile: "title", lebar: 320 },
                      { key: "po_number", header: "PO", render: (c) => c.po_number || "–" },
                      { key: "date", header: "Tanggal", mobile: "subtitle", render: (c) => (c.date ? formatDate(c.date) : "–") },
                      { key: "amount", header: "Sisa belum dipotong (Rp)", align: "right", mobile: "amount", render: (c) => <Angka v={c.amount} tebal /> },
                    ]} />
                  <p className="mt-1 text-fs-12 text-kn-text-2">Nota debit dipotong lewat kontrabon (Hutang › Kontrabon). Uang muka
                    dipotong otomatis saat membayar tagihan berikutnya pemasok ini di PT yang sama, atau lewat kontrabon.</p>
                </>
              )}
            </div>
            {detail.supplier?.id && (
              <SupplierPrepaymentsPanel pihakId={detail.supplier.id} pihakNama={nama} vendorKind={vendorKind}
                currentUser={currentUser} selectedEntity={allPt ? "all" : undefined} onChanged={onRetry} testId="ap-detail-ump" />
            )}
            {ptName && !allPt && <p className="text-fs-12 text-kn-text-2">Angka milik PT {ptName} saja.</p>}
          </>
        )}
      </div>
    </div>
  );
}
