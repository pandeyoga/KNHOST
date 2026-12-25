/**
 * ARAgingDetail — rincian piutang SATU pelanggan (pop-up dari layar Piutang `ar-aging`).
 *
 * Fase 3 · P4 — diekstrak dari ARAgingView.jsx (batas 500 baris) dan:
 *  · kepala panel di HP 390 px: dulu satu baris kaku (judul + ringkasan + lencana kredit + "Buat Nota Denda" + ×)
 *    sehingga tombol × berada di x≈403 (di luar layar) dan panel bisa digeser ke samping. Kini baris 1 = judul + ×
 *    (selalu terlihat), baris 2 = ringkasan + aksi, keduanya membungkus;
 *  · L-07: tabel mentah → `.table-wrap` + `.data-table` baku (bergulir di dalam wadahnya sendiri).
 * PK-43 (UX-15) — **Terima pembayaran** (MN-T3; dulu "Catat Pembayaran") (`ar-aging-pay`, bilah aksi kepala panel) dan **Bayar** per pesanan
 * (`ar-aging-pay-{id}`, kolom aksi menempel kanan) membuka form kwitansi baku (`onPay`). Tampil hanya bagi pemegang
 * `ar_receipt.create`; di "Semua PT" mati dengan alasan tertulis di bilah sendiri.
 * PK-41 (K-16) — tiap pesanan bisa dibuka menjadi baris per surat jalan (Tagihan, Tanggal, Jatuh Tempo, Nilai,
 * Terbayar, Sisa, Hari Lewat) + satu baris "Belum dikirim"; status umur = ikon + teks + warna (`StatusBadge`).
 * CR-T2 — bagian **Jadwal Tagihan**: baris jadwal tersimpan seluruh pesanan pelanggan (surat jalan, uang muka, baris
 * rencana cicilan, nota debit) dengan kolom Pesanan, Tagihan, Jatuh tempo, Nilai, Dibayar, Sisa, Telat (hari); pesanan dan
 * jurnalnya terbuka lewat Jejak Dokumen (L8). Memuat / galat / kosong ("Tidak ada tagihan terbuka.") dibedakan.
 * S5 (pelatihan 18 Nov, permintaan pemilik "piutang per pelanggan … aksinya lengkap") — dari satu tempat: **Rekening koran**
 * (kepala panel; tab yang sama dengan kartu pelanggan `CustomerStatementTab`: tampil, Cetak PDF, Salin pengingat — izin
 * `ar_receipt.view`/`credit_profile.view`, server `GET /customers/{id}/statement`) dan **Janji bayar** per pesanan (form
 * tindak lanjut penagihan yang sama dengan Penagihan & Penerimaan `WorklistFollowup`, izin `order.update` =
 * `POST /customers/{id}/followups`). Terima pembayaran (beberapa pesanan, titipan) tetap form `ReceivePaymentModal`.
 */
import { useState } from "react";
import { BookOpen, ChevronDown, ChevronRight, PhoneCall, Receipt, Wallet, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Bagian } from "../../components/Kotak";
import { formatCurrency, formatDate } from "../../utils/formatters";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import StoreCreditBadge from "../../components/StoreCreditBadge";
import { BarisSuratJalan, BillingSchedule } from "./ARAgingJadwal";
import PenaltyPanel from "./payments/PenaltyPanel";
import { Angka } from "./tabelUang";
import { openTrace } from "../documents/trace/traceDeepLink";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — nomor pesanan membuka rincian barang
import { penaltyMeta } from "./payments/paymentApi";
// INV-ROLE-01 — wewenang dibaca dari IZIN, bukan dari daftar nama peran.
import { can } from "../../config/roles";
import { AskKnButton } from "../../components/AskKnButton";
import EntityGatedButton, { EntityGateNote } from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import CustomerStatementTab from "../crm/CustomerStatementTab";   // S5 — rekening koran dari rincian piutang
import { WorklistFollowup } from "../crm/CollectionWorklist";   // S5 — janji bayar per pesanan

// UAT 24 Okt (audit UI tahap 2) — G1-15: tanggal tampilan satu format ("25 Okt 2026", WIB) via formatDate.
const fmtDate = (iso) => formatDate(iso);

const PAY_WHAT = "mencatat pembayaran";

export default function ARAgingDetail({ detail, customerId, loading, currentUser, accruing, onAccrue, onRefresh, onClose,
  selectedEntity, onPay, notice = "", error = "", accrueNotice = null }) {
  // INV-ROLE-01 — sama seperti di layar induk: izin, bukan nama peran.
  const canAccrue = can(currentUser?.permissions || {}, "penalty", "issue");
  const canPay = Boolean(onPay) && can(currentUser?.permissions || {}, "ar_receipt", "create");   // PK-43
  const [open, setOpen] = useState({});   // PK-41 — pesanan yang rincian surat jalannya dibuka
  const toggle = (oid) => setOpen((o) => ({ ...o, [oid]: !o[oid] }));
  // S5 — rekening koran (izin baca sama dengan server `IZIN_RK`) & janji bayar (izin `order.update`).
  const perms = currentUser?.permissions || {};
  const canStatement = can(perms, "ar_receipt", "view") || can(perms, "credit_profile", "view");
  const canPromise = can(perms, "order", "update");
  const [showStatement, setShowStatement] = useState(false);
  const [followFor, setFollowFor] = useState(null);   // baris pesanan yang dicatat janji bayarnya
  const [followMsg, setFollowMsg] = useState("");
  const stmtCustomer = { id: customerId, name: detail?.customer_name || "",
    entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "" };
  const t = detail?.totals || {};
  // M34 — tombol nota denda nonaktif + alasan bila tidak ada estimasi denda yang belum jadi nota.
  const accrueReason = !detail ? "" : (t.denda_undocumented || 0) > 0.01 ? ""
    : "Tidak ada denda baru: semua denda sudah jadi nota atau belum ada tagihan lewat tenggang.";
  // Kolom denda hanya dipasang bila ada pesanan yang punya taksiran atau nota denda.
  const adaDenda = (detail?.items || []).some((it) => it.denda_estimate > 0 || (it.penalties || []).length > 0);
  // Isi sel yang sama untuk tabel (komputer) dan kartu (HP).
  const nomor = (it) => (<>
    <IconButton kecil className="mr-1 align-middle" icon={open[it.order_id] ? ChevronDown : ChevronRight} aria-expanded={!!open[it.order_id]}
      testId={`ar-detail-toggle-${it.order_id}`} label={`${open[it.order_id] ? "Tutup" : "Buka"} rincian surat jalan ${it.order_number}`}
      onClick={() => toggle(it.order_id)} />
    <DocLink docType="sales_order" docId={it.order_id} number={it.order_number} entityId={it.entity_id}
      perms={perms} testId={`ar-aging-order-${it.order_id}`} />
    {it.has_plan && (
      <span className="ml-1 text-fs-12 text-kn-text-2" title={`Rencana pembayaran ${it.plan_number}`}>(cicilan)</span>
    )}
  </>);
  const nota = (it) => ((it.penalties || []).length === 0 ? (
    it.denda_estimate > 0
      ? <span className="text-fs-12 font-semibold text-kn-text-2">belum jadi nota</span>
      : <span className="text-kn-text-2">—</span>
  ) : (
    <div className="flex flex-wrap items-center gap-1">
      {(it.penalties || []).map((p) => {
        const pm = penaltyMeta(p.status);
        return (
          <button key={p.id} type="button"
            data-testid={`ar-detail-penalty-${p.id}`}
            title={`${p.line_label || ""} ${formatCurrency(p.amount)}${p.je_number ? `, jurnal ${p.je_number}` : ""}`}
            onClick={() => openTrace({ docType: "penalty", docId: p.id, number: p.number })}
            className="rounded px-1.5 py-0.5 text-fs-12 font-bold hover:underline"
            style={{ background: pm.bg, color: pm.fg }}>
            {p.number}, {formatCurrency(p.amount)}
          </button>
        );
      })}
    </div>
  ));
  const aksi = (it) => (<>
    {canPromise && Number(it.outstanding || 0) > 0.005 && (
      <Button kecil icon={PhoneCall} testId={`ar-aging-promise-${it.order_id}`} title="Catat janji bayar atau tindak lanjut penagihan"
        onClick={() => { setFollowMsg(""); setFollowFor(it); }}>Janji bayar</Button>
    )}
    {canPay && Number(it.outstanding || 0) > 0.005 && (
      <EntityGatedButton selectedEntity={selectedEntity} what={PAY_WHAT} hint={false}
        aria-describedby="ar-aging-pay-scope-note" data-testid={`ar-aging-pay-${it.order_id}`}
        className="secondary-button btn-sm whitespace-nowrap" onClick={() => onPay(it.order_id)}>
        Bayar
      </EntityGatedButton>
    )}
  </>);
  return (
    <div data-testid="ar-aging-detail">
      <div className="flex flex-wrap items-start gap-x-2 gap-y-2 border-b border-kn-divider pb-3" data-testid="ar-aging-detail-head">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
          <h2 className="min-w-0 break-words text-fs-18 font-bold" data-testid="ar-aging-detail-customer">{detail?.customer_name || "Rincian piutang"}</h2>
          <StoreCreditBadge customerId={customerId} testId="ar-aging-store-credit" />
        </div>
        <IconButton icon={X} label="Tutup" testId="ar-aging-detail-close" onClick={onClose} />
        {(detail || canAccrue || canPay) && (
          <div className="flex basis-full flex-wrap items-center gap-x-3 gap-y-1.5">
            {detail && (
              <span className="min-w-0 text-fs-13 text-kn-text-2" data-testid="ar-aging-detail-summary">
                Belum lunas <b className="tabular-nums">{formatCurrency(t.total)}</b>{" "}
                (tercatat <b className="tabular-nums" data-testid="ar-detail-ledger-total">{formatCurrency(t.ar_ledger || 0)}</b>
                {", "}belum dikirim <b className="tabular-nums" data-testid="ar-detail-exposure-total">{formatCurrency(t.exposure || 0)}</b>)
              </span>
            )}
            <div className="ml-auto flex flex-wrap items-center gap-2">
              {/* AG-T3 — "Tanya soal layar ini" (Asisten Keuangan; tampil menurut izin, bukan nama peran). */}
              <AskKnButton type="ar_receipt" id={customerId} label={detail?.customer_name || ""}
                buttonLabel="Tanya soal layar ini" className="secondary-button btn-sm" />
              {canStatement && (
                <Button kecil icon={BookOpen} testId="ar-aging-statement" aria-pressed={showStatement} onClick={() => setShowStatement((v) => !v)}>
                  {showStatement ? "Tutup rekening koran" : "Rekening koran"}</Button>
              )}
              {canAccrue && (
                <Button kecil icon={Receipt} sibuk={accruing} testId="ar-aging-accrue" disabled={Boolean(accrueReason)} title={accrueReason || undefined}
                  aria-describedby={accrueReason ? "ar-aging-accrue-reason" : undefined} onClick={onAccrue}>Buat nota denda</Button>
              )}
              {canPay && (
                <EntityGatedButton selectedEntity={selectedEntity} what={PAY_WHAT} hint={false}
                  aria-describedby="ar-aging-pay-scope-note" data-testid="ar-aging-pay"
                  className="primary-button btn-sm whitespace-nowrap" disabled={loading}
                  onClick={() => onPay()}>
                  <Wallet size={13} aria-hidden="true" /> Terima pembayaran
                </EntityGatedButton>
              )}
            </div>
          </div>
        )}
      </div>
      <div className="space-y-3 pt-3">
        {/* PK-43 — alasan tombol bayar yang mati di "Semua PT" di bilah sendiri (kepala panel sudah berisi aksi). */}
        {canPay && <EntityGateNote selectedEntity={selectedEntity} what={PAY_WHAT} testId="ar-aging-pay-scope-note" className="!mb-0" />}
        {notice && <div className="notice-bar success" role="status" data-testid="ar-aging-detail-notice">{notice}</div>}
        {accrueNotice?.text && (
          <div className={`notice-bar ${accrueNotice.tone}`} role={accrueNotice.tone === "danger" ? "alert" : "status"}
            data-testid="ar-aging-accrue-notice">{accrueNotice.text}</div>
        )}
        {followMsg && <div className="notice-bar success" role="status" data-testid="ar-aging-followup-notice">{followMsg}</div>}
        {canStatement && showStatement && (
          <Bagian judul="Rekening koran" testId="ar-aging-statement-panel">
            <CustomerStatementTab customer={stmtCustomer} currentUser={currentUser} selectedEntity={selectedEntity} />
          </Bagian>
        )}
        {canAccrue && accrueReason && (
          <p id="ar-aging-accrue-reason" className="text-fs-12 text-kn-neutral" data-testid="ar-aging-accrue-reason">
            {accrueReason}
          </p>
        )}
        {loading ? (
          <div className="grid gap-2" data-testid="ar-aging-detail-loading">{[0, 1, 2].map((i) => <div key={i} className="h-9 bg-kn-neutral-soft rounded animate-pulse" />)}</div>
        ) : error ? (
          <ErrorNotice message={error} onRetry={onRefresh} testId="ar-aging-detail-error" />
        ) : !detail || (detail.items || []).length === 0 ? (
          <div className="py-8 text-center text-fs-12 text-kn-text-2" data-testid="ar-aging-detail-empty">Tidak ada pesanan terbuka.</div>
        ) : (
          <>
            <ResponsiveTable testId="ar-aging-detail-table" rows={detail.items} rowKey="order_id" rowTestId={(it) => `ar-detail-row-${it.order_id}`} what="pesanan"
              actions={canPay || canPromise ? aksi : undefined} stickyActions columns={[
                { key: "nomor", header: "Pesanan", mobile: "title", render: nomor },
                // PK-41: jatuh tempo surat jalan tertua yang masih bersisa (per surat jalan dan termin).
                { key: "tempo", header: "Jatuh tempo", mobile: "subtitle", render: (it) => (
                  <span data-testid={`ar-detail-due-${it.order_id}`}>{it.due_date ? fmtDate(it.due_date) : "–"}</span>) },
                { key: "umur", header: "Umur", mobile: "badge", render: (it) => <AgeStatus it={it} /> },
                { key: "total", header: "Total (Rp)", align: "right", render: (it) => <Angka v={it.grand_total} /> },
                { key: "bayar", header: "Terbayar (Rp)", align: "right", render: (it) => <Angka v={it.paid_total} /> },
                { key: "sisa", header: "Belum lunas (Rp)", align: "right", mobile: "amount", render: (it) => <Angka v={it.outstanding} tebal /> },
                { key: "tercatat", header: <span title="Barang sudah dikirim dan tercatat sebagai piutang">Tercatat (Rp)</span>, align: "right",
                  render: (it) => <span data-testid={`ar-detail-split-${it.order_id}`}><Angka v={it.ar_ledger} /></span> },
                { key: "belum", header: <span title="Nilai pesanan yang belum dikirim">Belum dikirim (Rp)</span>, align: "right", render: (it) => <Angka v={it.exposure} /> },
                adaDenda && { key: "denda", header: "Taksiran denda (Rp)", align: "right", render: (it) => <Angka v={it.denda_estimate} /> },
                adaDenda && { key: "nota", header: "Nota denda", mobileWrap: true, render: (it) => <span data-testid={`ar-detail-penalties-${it.order_id}`}>{nota(it)}</span> },
              ]}
              below={(it) => open[it.order_id] && <div data-testid={`ar-detail-lines-${it.order_id}`}><BarisSuratJalan it={it} /></div>} />

            <BillingSchedule items={detail.items || []} perms={perms} />

            {/* Nota denda nyata + keputusannya (terbitkan / ubah / bebaskan / catat bayar) */}
            <Bagian garis judul="Nota denda pelanggan ini" ket={`usulan ${formatCurrency(t.penalty_draft)}, terbit belum dibayar ${formatCurrency(t.penalty_issued)}, dibebaskan ${formatCurrency(t.penalty_waived)}`}
              kanan={(t.denda_undocumented || 0) > 0.01 && (
                <span className="text-fs-13 text-kn-warning-text" data-testid="ar-aging-undocumented">taksiran {formatCurrency(t.denda_undocumented)} belum jadi nota</span>)}>
              <PenaltyPanel rows={detail.penalties || []} currentUser={currentUser}
                entityId={detail.entity_id || ""} onChanged={onRefresh} />
            </Bagian>
          </>
        )}
      </div>
      {followFor && (
        <WorklistFollowup row={{ customer_id: customerId, customer_name: detail?.customer_name || "", order_id: followFor.order_id,
          order_number: followFor.order_number, outstanding: followFor.outstanding, overdue: followFor.overdue,
          days_late: followFor.days_late }}
          onClose={() => setFollowFor(null)}
          onDone={(m) => { setFollowFor(null); setFollowMsg(m || "Tindak lanjut dicatat."); onRefresh?.(); }} />
      )}
    </div>
  );
}

/** PK-41 — status umur pesanan: ikon + teks + warna (bukan warna saja). */
function AgeStatus({ it }) {
  const testId = `ar-detail-age-${it.order_id}`;
  if (!it.due_date) return <StatusBadge tone="neutral" icon="truck" label="Belum dikirim" testId={testId} />;
  return it.overdue
    ? <StatusBadge tone="danger" icon="alert" label={`Telat ${it.days_late} hari`} testId={testId} />
    : <StatusBadge tone="success" icon="check" label="Belum jatuh tempo" testId={testId} />;
}
