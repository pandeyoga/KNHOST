/**
 * CustomerBillingTab (CR-T5) — tab **Tagihan** kartu pelanggan: jadwal tagihan terbuka satu PT (kolom seperti rincian
 * umur piutang CR-T2: Pesanan · Tagihan · Jatuh tempo · Nilai · Dibayar · Sisa · Telat) + nota denda pelanggan itu
 * (`PenaltyPanel` baku, tombol mengikuti izin `penalty.*`).
 *
 * Sumber: `GET /api/customers/{id}/billing-schedule?entity_id=` (`payment_plan.view`) dan
 * `GET /api/penalties?customer_id=` (`penalty.view`); bagian tanpa izin tidak dimuat. Lebar tabel ±650 px (Pesanan 100 ·
 * Tagihan 120 · Jatuh tempo 90 · Nilai 90 · Dibayar 90 · Sisa 90 · Telat 70). Memuat / galat / kosong dibedakan.
 *
 * Juga: `CustomerOverrideSection` — bagian **Izin kredit** di tab Kredit (dulu tab "Override Kredit").
 *
 * MN-T3 — `show`: "schedule" (bagian kartu "Tagihan & Jadwal"), "penalty" (bagian "Denda & Kasus"), bawaan keduanya.
 * G4-A (E3) — keduanya berhalaman di server dengan "Tampilkan: Semua | Terbuka" (bawaan Semua): jadwal tagihan lewat
 * `status=all|open&page&page_size=10`; nota denda lewat `GET /api/customers/{id}/card/penalties` (`penalty.view`).
 */
import { AlertTriangle, CheckCircle2, Clock3, Route, ShieldAlert, XCircle } from "lucide-react";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { docStatusLabel } from "../../utils/docStatus";
import { can } from "../../config/roles";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — nomor pesanan membuka rincian barang
import PenaltyPanel from "../finance/payments/PenaltyPanel";
import ResponsiveTable from "../../components/ResponsiveTable";
import { SCOPE_LABEL } from "./creditOverrideUi";   // CR-T3 — lingkup izin kredit
import { CardListBar, CardListBody, CardListFoot, useCardList } from "../finance/cards/cardListParts";   // G4-A

const Money = ({ v, strong }) => <span className={`whitespace-nowrap tabular-nums ${strong ? "font-semibold" : ""}`}>{formatCurrency(v)}</span>;

/** "Surat jalan KSC/SJ-1", bukan "Surat jalan · Surat jalan KSC/SJ-1". */
const namaTagihan = (ln) => (!ln.label ? ln.kind_label : ln.label.startsWith(ln.kind_label || "") ? ln.label : `${ln.kind_label} · ${ln.label}`);

function Telat({ days }) {
  if (days > 0) {
    return <span className="flex items-center gap-1 whitespace-nowrap text-fs-12 font-semibold text-kn-danger-text"><AlertTriangle size={12} aria-hidden="true" />telat {days} hari</span>;
  }
  return <span className="block whitespace-nowrap text-fs-12 text-kn-text-2">{days === 0 ? "hari ini" : `${-days} hari lagi`}</span>;
}

export default function CustomerBillingTab({ customer, currentUser, selectedEntity, show = "both" }) {
  const perms = currentUser?.permissions;
  const canPlan = can(perms, "payment_plan", "view") && show !== "penalty";   // = GET /customers/{id}/billing-schedule
  const canPenalty = can(perms, "penalty", "view") && show !== "schedule";    // = GET /customers/{id}/card/penalties
  const entityId = selectedEntity && selectedEntity !== "all" ? selectedEntity : (customer?.entity_id || "");
  return (
    <div data-testid="customer-billing-tab" className="grid gap-3">
      {canPlan && <ScheduleSection customer={customer} perms={perms} entityId={entityId} />}
      {canPenalty && <PenaltySection customer={customer} currentUser={currentUser} entityId={entityId} />}
    </div>
  );
}

/** G4-A (E3) — jadwal tagihan berhalaman di server, "Tampilkan: Semua | Terbuka" (bawaan Semua = lunas ikut);
 *  endpoint yang ada (`status=all|open`, `page`, `page_size`). Pesanan batal/draf memang tanpa baris tagihan. */
function ScheduleSection({ customer, perms, entityId }) {
  const list = useCardList(`/customers/${customer.id}/billing-schedule`, { tampilKey: "tagihan", stateParam: "status",
    params: entityId ? { entity_id: entityId } : {} });
  const totals = list.raw?.totals || {};
  return (
    <section aria-labelledby="customer-billing-schedule-title">
      <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
        <h4 id="customer-billing-schedule-title" className="text-fs-13 font-bold text-kn-text">Jadwal tagihan</h4>
        {list.total > 0 && (
          <span className="text-fs-12 text-kn-text-2" data-testid="customer-billing-sisa">sisa <Money v={totals.outstanding} /></span>
        )}
      </div>
      {/* Jadwal tagihan tidak punya pencarian di server — bilah hanya saringan Tampilkan + jumlah. */}
      <CardListBar testId="customer-billing" label="tagihan" total={list.total} tampil={list.tampil} onTampil={list.setTampil} />
      <CardListBody list={list} testId="customer-billing" empty="Belum ada tagihan." emptyOpen="Tidak ada tagihan terbuka.">
        <ResponsiveTable testId="customer-billing-table" rows={list.items} rowKey={(ln) => `${ln.order_id}:${ln.line_id || ln.seq}`}
          rowTestId={(ln) => `customer-billing-row-${ln.order_id}-${ln.seq}`} columns={[
            { key: "order_number", header: "Pesanan", mobile: "title", render: (ln) => (
              <span className="whitespace-nowrap">
                <DocLink docType="sales_order" docId={ln.order_id} number={ln.order_number} entityId={entityId}
                  perms={perms} className="font-semibold" testId={`customer-billing-doc-${ln.order_id}-${ln.seq}`} />
                <span className="max-sm:hidden">
                  <button type="button" className="icon-button ml-1 align-middle" title="Jejak Dokumen"
                    aria-label={`Jejak dokumen ${ln.order_number}`} data-testid={`customer-billing-trace-${ln.order_id}-${ln.seq}`}
                    onClick={() => openTrace({ docType: "sales_order", docId: ln.order_id, number: ln.order_number })}>
                    <Route size={13} aria-hidden="true" />
                  </button>
                </span>
              </span>) },
            { key: "kind_label", header: "Tagihan", mobile: "subtitle", render: (ln) => (
              <span>{namaTagihan(ln)}
                {(ln.journal_ids || [])[0] && (
                  <span className="block max-sm:hidden">
                    <button type="button" className="link-button text-fs-12"
                      onClick={() => openTrace({ docType: "journal_entry", docId: ln.journal_ids[0], number: (ln.journal_numbers || [])[0] })}>
                      Jurnal {(ln.journal_numbers || [])[0] || ""}
                    </button>
                  </span>
                )}
              </span>) },
            { key: "due_date", header: "Jatuh tempo", render: (ln) => (ln.due_date ? <span className="block">{formatDate(ln.due_date)}<Telat days={ln.days_late} /></span> : "") },
            { key: "amount", header: "Nilai", align: "right", render: (ln) => <span className="block"><Money v={ln.amount} />
              {ln.paid_amount ? <span className="block text-fs-12 text-kn-text-2">dibayar <Money v={ln.paid_amount} /></span> : null}</span> },
            { key: "outstanding", header: "Sisa", align: "right", mobile: "amount", render: (ln) => <Money v={ln.outstanding} strong /> },
          ]} />
      </CardListBody>
      <CardListFoot list={list} testId="customer-billing" label="tagihan" />
    </section>
  );
}

/** G4-A (E3) — nota denda pelanggan lewat pintu kartu berhalaman (`card/penalties`, Semua | Terbuka); keputusan
 *  (terbitkan · bebaskan · ubah · catat bayar) tetap di `PenaltyPanel`, sesudahnya daftar dimuat ulang. */
function PenaltySection({ customer, currentUser, entityId }) {
  const list = useCardList(`/customers/${customer.id}/card/penalties`, { tampilKey: "denda",
    params: entityId ? { entity_id: entityId } : {} });
  return (
    <section aria-labelledby="customer-billing-penalty-title">
      <h4 id="customer-billing-penalty-title" className="mb-1 text-fs-13 font-bold text-kn-text">Nota denda</h4>
      <CardListBar testId="customer-card-penalties" label="nota denda" total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={list.setTampil} placeholder="Cari nomor nota atau pesanan" />
      <CardListBody list={list} testId="customer-card-penalties" empty="Belum ada nota denda." emptyOpen="Tidak ada nota denda terbuka.">
        <PenaltyPanel rows={list.items} currentUser={currentUser} entityId={entityId} onChanged={list.refresh} />
      </CardListBody>
      <CardListFoot list={list} testId="customer-card-penalties" label="nota denda" />
    </section>
  );
}

const OV_STATUS = { approved: ["status-done", CheckCircle2], rejected: ["status-rejected", XCircle] };

function OverrideStatus({ status }) {
  const [cls, Icon] = OV_STATUS[status] || ["status-pending", Clock3];
  return (
    <span className={`status-pill ${cls} inline-flex items-center gap-1`}>
      <Icon size={12} aria-hidden="true" />{docStatusLabel(status)}
    </span>
  );
}

/** Bagian "Izin kredit" di tab Kredit — riwayat izin kredit pelanggan (dulu tab "Override Kredit" / "Izin Kredit"):
 *  lingkup, sisa, masa berlaku, pemakaian (CR-T3). */
export function CustomerOverrideSection({ rows = [] }) {
  return (
    <section className="mt-3" aria-labelledby="customer-override-title" data-testid="customer-override-section">
      <h4 id="customer-override-title" className="mb-1.5 flex items-center gap-1.5 text-fs-13 font-bold text-kn-text">
        <ShieldAlert size={14} aria-hidden="true" />Izin kredit
      </h4>
      {rows.length === 0 ? (
        <p className="text-fs-12 text-kn-text-2" data-testid="customer-override-empty">Belum ada izin kredit.</p>
      ) : (
        <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider">
          {rows.map((ov) => (
            <li key={ov.id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2 text-fs-13"
              data-testid={`customer-override-${ov.id}`}>
              <div className="min-w-0">
                <p className="break-words">{ov.reason_label || ov.reason}{ov.reason_label && ov.reason && ov.reason !== ov.reason_label ? ` — ${ov.reason}` : ""}</p>
                {/* CR-T3 — lingkup, sisa, masa berlaku, dan jejak pemakaian izin */}
                <p className="text-fs-12 text-kn-text-2">
                  <Money v={ov.amount} /> · {SCOPE_LABEL[ov.scope === "pesanan" ? "pesanan" : "pelanggan"]}{ov.order_number ? ` ${ov.order_number}` : ""}
                  {" "}· sisa <Money v={ov.remaining_amount ?? (ov.consumed ? 0 : ov.amount)} />
                  {ov.valid_until ? ` · berlaku sampai ${formatDate(ov.valid_until)}` : ""} · {ov.requested_by} · {formatDate(ov.created_at)}
                </p>
                {(ov.used_by || []).map((u) => (
                  <p key={u.order_id} className="text-fs-12 text-kn-text-2">Dipakai pesanan {u.order_number || u.order_id} · <Money v={u.amount} /> · {formatDate(u.at)}</p>
                ))}
              </div>
              <OverrideStatus status={ov.status} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
