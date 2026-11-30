import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Edit3, Truck, Building2, Clock, MapPin, PhoneCall, Wallet, AlertTriangle, PiggyBank, FileText, Scale } from "lucide-react";
import { DetailBack } from "../../components/DetailParts";   // satu tombol kembali (gabung dengan layar asal)
import { formatCurrency, formatDate } from "../../utils/formatters";
import RecordDetailModal from "../documents/RecordDetailModal";
import SupplierPriceList from "./SupplierPriceList";
import SupplierScorecard from "./SupplierScorecard";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import FilterChips from "../../components/FilterChips";
import PagedRows from "../../components/PagedRows";
import { MetricRow } from "../../components/ListPageParts";
import { can } from "../../config/roles";
import { docStatusLabel } from "../../utils/docStatus";
import { DocPill, SectionState } from "../finance/cards/partyCards";
import PaySupplierModal from "../finance/payments/PaySupplierModal";
import { TEKS_PILIH_PT } from "../finance/payments/ReceivePaymentModal";
// G4-A (Kartu Bagian 1) — daftar kartu pemasok berhalaman di server, barang di baris.
import { SupplierBills, SupplierContraBons, SupplierLanded, SupplierPayments, SupplierPos, SupplierReceipts,
  SupplierReturns } from "./SupplierCardLists";
import SupplierStatementTab from "./SupplierStatementTab";   // G5-A T7 — rekening koran pemasok (E5)

/**
 * Kartu pemasok (dulu "Supplier 360°") — MN-T3.
 *  · `variant="card"`: dibuka dari baris mana pun lewat `openSupplierCard(id)` (pop-up rincian `PartyCardHost`).
 *  · `variant="page"` (bawaan): layar Pemasok — komponen sama, ditambah kolom profil & tombol Ubah.
 * Kepala: nama, PT, tiga angka "Saldo hutang" · "Jatuh tempo 7 hari" · "Uang muka ke pemasok" (`payables` dari
 * `GET /suppliers/{id}/360`; Semua PT = angka per PT berlabel, tanpa dijumlah). Bagian (menurut `sections_allowed`):
 * Tagihan · Kontrabon · Pembayaran · Retur · PO & Biaya Masuk · Penerimaan · Lainnya (harga, dokumen, skor, riwayat).
 * G4-A — isi bagian dibaca berhalaman dari `GET /suppliers/{id}/card/{daftar}` (`SupplierCardLists.jsx`); barang tampil
 * di bawah baris dokumen tanpa klik; chip = `counts` dari `/360`. Pagar layar = pagar server: PO `purchase_order.view`,
 * Biaya Masuk `landed_cost.view`, Penerimaan `goods_receipt.view` ATAU `purchase_order.view`.
 * Baris tagihan/kontrabon yang masih bersisa punya tombol "Bayar" (izin `vendor_bill.pay` / `contra_bon.pay`) yang
 * membuka satu form `PaySupplierModal`; Semua PT → tombol mati + alasan tertulis di atas tabel.
 * Lebar tabel (kartu ±864 px; halaman 1280 px kolom kanan ±686 px): Tagihan 7 kolom ±666 px, Kontrabon 7 kolom ±652 px,
 * Pembayaran 5 kolom ±588 px; kolom aksi `col-sticky-end`.
 * G5-A T7 (keputusan pemilik E5, konflik 1) — kepala + "Posisi bersih" per PT (`GET /suppliers/{id}/net-position`: hutang −
 * nota debit − uang muka; kalimat server; lewat jatuh tempo di bawah Saldo hutang); kartu angka itu membuka bagian baru
 * **Rekening koran** (`SupplierStatementTab`, `vendor_bill.view` atau `expense_bill.view` — G5 perbaikan akhir M-3; isi per
 * jenis hutang yang terlihat). Satu kartu untuk pemasok produk & non-produk: bagian
 * khusus barang tidak dikirim server (`sections_allowed`) untuk `vendor_kind = non_produk`; jenisnya ditulis di kepala.
 */
const SECTIONS = [
  { key: "tagihan", label: "Tagihan" },
  { key: "kontrabon", label: "Kontrabon" },
  { key: "pembayaran", label: "Pembayaran" },
  { key: "retur", label: "Retur" },
  { key: "po_biaya", label: "PO & Biaya Masuk" },
  { key: "penerimaan", label: "Penerimaan" },
  { key: "rekening_koran", label: "Rekening koran" },
  { key: "lainnya", label: "Lainnya" },
];
/** G5-A T7 — label jenis vendor (bawaan produk; isian `vendor_kind` lahir di paket vendor biaya). */
const JENIS_VENDOR = { produk: "Pemasok produk", non_produk: "Vendor non-produk" };
const OTHER = [
  { key: "prices", label: "Daftar harga" },
  { key: "documents", label: "Dokumen" },
  { key: "scorecard", label: "Skor" },
];
// S5 (pelatihan 18 Nov) — status kontrabon yang bisa dibayar (pintu PK-05: disetujui · dijadwalkan bayar · terverifikasi bila
// kebijakan PT tidak mewajibkan persetujuan). Dulu "scheduled" (tidak ada status itu) → kontrabon "Dijadwalkan bayar" —
// langkah bayar yang sebenarnya — tidak punya tombol Bayar di kartu pemasok.
const CB_PAYABLE = new Set(["approved", "scheduled_payment", "verified"]);
const money = (v) => formatCurrency(v === null || v === undefined || v === "" ? 0 : v);
const fmtDate = (s) => (s ? formatDate(s) : "—");

export default function Supplier360Panel({ supplierId, currentUser, selectedEntity, onBack, onEdit, onError, variant = "page" }) {
  const isCard = variant === "card";
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState("");
  const [section, setSection] = useState("");
  const [other, setOther] = useState("prices");
  const [record, setRecord] = useState(null);
  const [payFor, setPayFor] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);   // G4-A — naik sesudah Bayar → daftar kartu dimuat ulang
  const [notice, setNotice] = useState("");
  const perms = currentUser?.permissions;
  const canManage = can(perms, "supplier", "update");
  const canAudit = can(perms, "audit", "view");
  const canPayBill = can(perms, "vendor_bill", "pay");
  const canPayCb = can(perms, "contra_bon", "pay");
  // G4-C (M25) — bayar tagihan/kontrabon Hutang Biaya = izin `expense_bill.pay` (sama dengan pintu server per jenis).
  const canPayBiaya = can(perms, "expense_bill", "pay");
  const hutangBiaya = (row) => row?.bill_type === "expense" || row?.ap_ledger === "biaya";
  const allPt = !selectedEntity || selectedEntity === "all";

  useEffect(() => { load(); }, [supplierId]); // eslint-disable-line
  // G5-A T7 — posisi bersih per PT (buku pembantu; galat tidak mengosongkan kepala lain).
  const [net, setNet] = useState(null);
  // G5 perbaikan akhir (M-3) — posisi bersih: salah satu izin lihat jenis hutang (server menyaring per jenis).
  const canNet = can(perms, "vendor_bill", "view") || can(perms, "expense_bill", "view");
  useEffect(() => {
    let alive = true;
    if (!canNet) { setNet(null); return undefined; }
    axios.get(`${API}/suppliers/${supplierId}/net-position`)
      .then((r) => { if (alive) setNet(r.data); })
      .catch(() => { if (alive) setNet(null); });
    return () => { alive = false; };
  }, [supplierId, canNet, selectedEntity]);
  async function load() {
    setLoading(true);
    try { const r = await axios.get(`${API}/suppliers/${supplierId}/360`); setData(r.data); setLoadErr(""); }
    catch (e) {
      const msg = e.response?.data?.detail || "Kartu pemasok belum bisa dimuat.";
      if (isCard) setLoadErr(msg); else { onError?.(msg); onBack?.(); }
    } finally { setLoading(false); }
  }

  const sections = useMemo(() => {
    const ok = new Set(data?.sections_allowed || []);
    return SECTIONS.filter((s) => ok.has(s.key));
  }, [data]);
  const active = sections.some((s) => s.key === section) ? section : sections[0]?.key || "";

  if (loading && !data) return <div className="section-card section-pad text-center text-fs-12 text-kn-text-2" data-testid="supplier-360-loading">Memuat kartu pemasok…</div>;
  if (loadErr) return <div className="section-card section-pad text-fs-13 text-kn-danger-text" role="alert" data-testid="supplier-360-error">{loadErr}</div>;
  if (!data) return null;

  const allowed = new Set(data.sections_allowed || []);
  const pay = data.payables;
  const entityId = data.entity_id;
  const docs = data.documents || [];
  const counts = data.counts || {};
  const canPo = can(perms, "purchase_order", "view");          // = GET /suppliers/{id}/card/po
  const canLanded = can(perms, "landed_cost", "view");         // = GET /suppliers/{id}/card/biaya_masuk
  const hitungPoBiaya = (counts.po ?? null) === null && (counts.biaya_masuk ?? null) === null ? undefined
    : (Number(counts.po) || 0) + (Number(counts.biaya_masuk) || 0);
  const ptOf = (id) => (data.scope_entities || []).find((e) => e.entity_id === id)?.label || "";
  const netOf = (id) => (net?.by_entity || []).find((e) => e.entity_id === id) || null;
  const bukaRk = allowed.has("rekening_koran") ? () => setSection("rekening_koran") : undefined;
  const netItem = (row, tid) => (row ? [{ label: "Posisi bersih", value: money(row.bersih), icon: Scale, hint: row.kalimat,
    onClick: bukaRk, testId: tid }] : []);

  function openDoc(d) {
    setRecord({
      icon: <FileText size={17} className="text-kn-action" />, title: d.number, code: d.number,
      statusText: docStatusLabel(d.status), statusTone: "muted",
      docType: d.doc_type, sourceId: d.source_id, number: d.number, entityId, label: d.label,
      esignable: ["purchase_order", "vendor_bill"].includes(d.doc_type),
      meta: [{ label: "Jenis", value: d.label }, { label: "Tanggal", value: fmtDate(d.date) }, { label: "Nilai", value: money(d.amount) }],
    });
  }

  const payNote = (canPayBill || canPayCb || canPayBiaya) && allPt && (
    <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="supplier-360-pay-scope-note">{TEKS_PILIH_PT}</p>
  );
  const PayBtn = ({ type, row, outstanding }) => {
    const ok = type === "vendor_bill"
      ? (hutangBiaya(row) ? canPayBiaya : canPayBill) && row.status === "posted"
      : canPayCb && (!hutangBiaya(row) || canPayBiaya) && CB_PAYABLE.has(row.status);
    if (!ok || !(Number(outstanding) > 0.01)) return <span className="text-fs-12 text-kn-text-2">—</span>;
    return (
      <button type="button" className="primary-button btn-sm whitespace-nowrap" disabled={allPt}
        data-testid={`supplier-360-pay-${row.id}`} onClick={() => setPayFor({ type, id: row.id })}>
        <Wallet size={12} aria-hidden="true" /> Bayar
      </button>
    );
  };

  const head = (
    <div className="section-card mb-3">
      <div className="section-head">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Truck size={18} className="text-kn-action" aria-hidden="true" />
            <h2 className="truncate" data-testid="supplier-360-name">{data.name}</h2>
            <span className="text-fs-12 font-bold text-kn-action">{data.code}</span>
            <DocPill status={data.status === "active" ? "done" : "draft"} label={data.status === "active" ? "Aktif" : "Nonaktif"} />
          </div>
          <p className="mt-0.5 flex flex-wrap items-center gap-2 text-fs-12 text-kn-text-2">
            {data.city && <span className="flex items-center gap-1"><Building2 size={12} aria-hidden="true" />{data.city}</span>}
            {entityId && <span>· PT {ptOf(entityId) || entityId}</span>}
            {data.goods_type && <span>· {data.goods_type}</span>}
            {data.vendor_kind && data.vendor_kind !== "produk" && (
              <span data-testid="supplier-360-kind">· {JENIS_VENDOR[data.vendor_kind] || data.vendor_kind}</span>
            )}
            {data.lead_time_days > 0 && <span className="flex items-center gap-1"><Clock size={12} aria-hidden="true" />{data.lead_time_days} hari lead</span>}
          </p>
        </div>
        {!isCard && canManage && <button data-testid="supplier-360-edit" onClick={() => onEdit?.(data)} className="secondary-button btn-sm whitespace-nowrap"><Edit3 size={13} /> Ubah</button>}
      </div>
      {allowed.has("ringkasan") && pay && (
        <div className="section-body pt-0" data-testid="supplier-card-head">
          {pay.single_entity ? (
            <MetricRow testId="supplier-card-metrics" items={[
              { label: "Saldo hutang", value: money(pay.outstanding), icon: Wallet, testId: "supplier-card-payable",
                hint: netOf(pay.entity_id) && Number(netOf(pay.entity_id).overdue) ? `lewat jatuh tempo ${money(netOf(pay.entity_id).overdue)}` : "" },
              { label: `Jatuh tempo ${pay.due_soon_days} hari`, value: money(pay.due_soon), icon: AlertTriangle, testId: "supplier-card-due" },
              { label: "Uang muka ke pemasok", value: money(pay.advance), icon: PiggyBank, testId: "supplier-card-advance" },
              ...netItem(netOf(pay.entity_id), "supplier-card-net"),
            ]} />
          ) : (
            <div className="grid gap-2" data-testid="supplier-card-per-pt">
              {(pay.by_entity || []).map((e) => (
                <div key={e.entity_id}>
                  <p className="field-label">PT {e.label}</p>
                  <MetricRow testId={`supplier-card-metrics-${e.entity_id}`} items={[
                    { label: "Saldo hutang", value: money(e.outstanding), icon: Wallet },
                    { label: `Jatuh tempo ${e.due_soon_days ?? pay.due_soon_days} hari`, value: money(e.due_soon), icon: AlertTriangle },
                    { label: "Uang muka ke pemasok", value: money(e.advance), icon: PiggyBank },
                    ...netItem(netOf(e.entity_id), `supplier-card-net-${e.entity_id}`),
                  ]} />
                </div>
              ))}
              <p className="text-fs-12 text-kn-text-2">Semua PT: angka per PT, tidak dijumlah lintas PT.</p>
            </div>
          )}
        </div>
      )}
    </div>
  );

  const listProps = { supplierId: data.id, perms, allPt, ptOf, refreshKey };
  const body = (
    <div className="section-card self-start" data-testid="supplier-360-sections">
      <div className="section-head">
        <FilterChips testId="supplier-360-section" ariaLabel="Bagian kartu pemasok" value={active} onChange={setSection}
          options={sections.map((s) => ({ ...s, count: { tagihan: counts.tagihan, kontrabon: counts.kontrabon, pembayaran: counts.pembayaran,
            retur: counts.retur, po_biaya: hitungPoBiaya, penerimaan: counts.penerimaan }[s.key] ?? undefined }))}
          chipTestId={(k) => `supplier-360-tab-${k}`} />
      </div>
      <div className="section-body">
        {active === "tagihan" && <SupplierBills {...listProps} PayBtn={PayBtn} payNote={payNote} />}
        {active === "kontrabon" && <SupplierContraBons {...listProps} PayBtn={PayBtn} payNote={payNote} />}
        {active === "pembayaran" && <SupplierPayments {...listProps} />}
        {active === "retur" && <SupplierReturns {...listProps} />}
        {active === "po_biaya" && (
          <div className="grid gap-4">
            {canPo && <div><h4 className="mb-1 text-fs-13 font-bold">Pesanan pembelian</h4><SupplierPos {...listProps} /></div>}
            {canLanded && <div><h4 className="mb-1 text-fs-13 font-bold">Biaya masuk barang</h4><SupplierLanded {...listProps} /></div>}
          </div>
        )}
        {active === "penerimaan" && <SupplierReceipts {...listProps} />}
        {active === "rekening_koran" && <SupplierStatementTab supplier={data} currentUser={currentUser} selectedEntity={selectedEntity} />}
        {active === "lainnya" && (
          <div className="grid gap-2">
            <FilterChips testId="supplier-360-other" ariaLabel="Lainnya" value={other} onChange={setOther}
              options={[...OTHER, ...(canAudit ? [{ key: "changes", label: "Riwayat perubahan" }] : [])]} chipTestId={(k) => `supplier-360-other-${k}`} />
            {other === "prices" && (
              <div className="space-y-3" data-testid="supplier-360-prices">
                <SupplierPriceList supplierId={data.id} canManage={canManage} />
                <PriceHistory history={data.price_history || []} />
              </div>
            )}
            {other === "documents" && <RowList testId="supplier-360-list-documents" rows={docs} onClick={openDoc}
              render={(d) => ({ id: d.source_id, title: `${d.label} · ${d.number}`, sub: `${fmtDate(d.date)} · ${docStatusLabel(d.status)}`, amount: money(d.amount) })} />}
            {other === "scorecard" && <SupplierScorecard supplierId={data.id} />}
            {other === "changes" && canAudit && <AuditHistoryPanel entityType="supplier" entityId={data.id} testIdPrefix="supplier-360-changes" />}
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div data-testid={isCard ? "supplier-card-panel" : "supplier-360-panel"}>
      {!isCard && <DetailBack onBack={onBack} label="Kembali ke daftar" testId="supplier-360-back" className="secondary-button btn-sm mb-3" iconSize={13} />}
      {notice && (
        <div className="notice-bar success mb-3" data-testid="supplier-360-notice">
          <span>{notice}</span><button type="button" onClick={() => setNotice("")} aria-label="Tutup">×</button>
        </div>
      )}
      {head}
      {isCard ? body : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[320px_1fr]">
          <ProfileCard data={data} />
          {body}
        </div>
      )}
      <RecordDetailModal open={!!record} onClose={() => setRecord(null)} currentUser={currentUser} onChanged={load} {...(record || {})} />
      {payFor && (
        <PaySupplierModal target={payFor} onClose={() => setPayFor(null)}
          onPaid={(_, msg) => { setPayFor(null); setNotice(msg || "Pembayaran dicatat."); setRefreshKey((k) => k + 1); load(); }} />
      )}
    </div>
  );
}

function ProfileCard({ data }) {
  const fin = data.finance || {};
  return (
    <div className="section-card self-start">
      <div className="section-head"><h3 className="text-fs-13 font-bold">Profil & Kontak</h3></div>
      <div className="section-body space-y-2 text-fs-12">
        <p className="flex items-center gap-2"><PhoneCall size={12} className="text-kn-text-2" aria-hidden="true" /><span className="font-semibold">{data.pic_name || "—"}</span>{data.phone ? <span className="ml-auto text-kn-text-2">{data.phone}</span> : null}</p>
        {data.email && <p className="pl-5 text-kn-text-2">{data.email}</p>}
        <p className="flex items-start gap-2"><MapPin size={12} className="mt-0.5 text-kn-text-2" aria-hidden="true" /><span>{[data.address, data.city].filter(Boolean).join(", ") || "—"}</span></p>
        <div className="space-y-1 border-t border-kn-divider pt-2">
          {data.npwp && <p><span className="text-kn-text-2">NPWP:</span> {data.npwp}</p>}
          <p><span className="text-kn-text-2">Jenis Barang:</span> {data.goods_type || "—"}</p>
          <p><span className="text-kn-text-2">Termin Pembayaran:</span> {data.payment_term_code || fin.payment_term_code || "—"}</p>
          <p><span className="text-kn-text-2">Lead time:</span> {fin.lead_time_days || 0} hari{fin.avg_lead_time_days != null ? ` (rata-rata ${fin.avg_lead_time_days})` : ""}</p>
          {fin.rating != null && <p><span className="text-kn-text-2">Rating:</span> {fin.rating} / 5</p>}
        </div>
        {data.notes && <p className="border-t border-kn-divider pt-2">{data.notes}</p>}
      </div>
    </div>
  );
}

function RowList({ rows, render, onClick, testId }) {
  if (!rows.length) return <p className="py-4 text-center text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>Belum ada data.</p>;
  return (
    <div data-testid={testId}>
      <table className="w-full"><tbody className="divide-y divide-kn-divider">
        <PagedRows rows={rows} pageSize={10} testId={`${testId}-pager`}>{(row, i) => {
          const r = render(row);
          return (
            <tr key={r.id || i}><td>
              <button type="button" data-testid={`${testId}-row-${r.id || i}`} onClick={() => onClick(row)}
                className="ghost-button flex w-full items-center justify-between gap-2 text-left text-fs-12">
                <span className="min-w-0"><span className="block truncate font-semibold text-kn-action">{r.title}</span><span className="block text-kn-text-2">{r.sub}</span></span>
                <span className="shrink-0 whitespace-nowrap font-semibold tabular-nums">{r.amount}</span>
              </button>
            </td></tr>
          );
        }}</PagedRows>
      </tbody></table>
      <p className="mt-1 text-fs-12 text-kn-text-2">{rows.length} baris</p>
    </div>
  );
}

function PriceHistory({ history }) {
  if (!history.length) return null;
  return (
    <div className="section-card" data-testid="supplier-360-price-history">
      <div className="section-head"><h3 className="text-fs-13 font-bold">Riwayat Harga (dari PO)</h3></div>
      <div className="section-body space-y-2">
        {history.map((h) => (
          <div key={h.product_id} className="rounded-lg border border-kn-divider p-2">
            <div className="mb-1 flex items-center justify-between gap-2">
              <p className="text-fs-12 font-semibold">{h.product_name}</p>
              <span className="text-fs-12 text-kn-text-2">terakhir <b className="text-kn-action">{money(h.last_price)}</b> · {h.points} titik</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {h.entries.slice(0, 8).map((e, i) => (
                <span key={i} className="status-pill status-draft" title={`${e.po_number} · ${fmtDate(e.date)}`}>
                  {money(e.price)} · {fmtDate(e.date)}
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
