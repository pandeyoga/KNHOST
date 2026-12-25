/**
 * OrderJourneyPanel — FASE E-8 (E8.14 · US12) · **PERJALANAN PESANAN** untuk sales.
 *
 * Pertanyaan yang paling sering ditanyakan pelanggan ke sales adalah "barang saya
 * sampai mana?". Sebelum ini jawabannya cuma bisa didapat dari layar GUDANG — layar
 * yang memang bukan wewenang sales (dan memang 403). Akibatnya sales menelepon admin,
 * atau lebih buruk: menjanjikan tanggal yang ia karang sendiri.
 *
 * Panel ini read-only dan menggabungkan 9 tahap + progres gudang + pengiriman + faktur
 * + pembayaran + **sumber pemenuhan** ("kekurangan 200 yard diambil dari PT lain lewat
 * KANDA/IC-00007") dalam satu tempat, TANPA memberi akses layar gudang.
 */
import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeftRight, CheckCircle2, Circle, CircleDashed, CircleMinus, FileSignature, PackageSearch,
  RefreshCw, Route, Truck, Wallet, XCircle,
} from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import { BilahMaju, Kotak, Pesan } from "../../components/Kotak";
import { IconButton } from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatQty, formatDecimal } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { orderJourney } from "../sales_admin/workDeskApi";
import { openLogistics } from "../logistics/logisticsDeepLink";
import DocumentActionsBar from "../documents/DocumentActionsBar";

const STATE_STYLE = {
  done: { icon: CheckCircle2, cls: "text-kn-success-text" },
  pending: { icon: Circle, cls: "text-kn-field-border" },
  cancelled: { icon: XCircle, cls: "text-kn-danger-text" },
  // Fase 4 · R6 — server menandai langkah yang DILEWATI (sesudahnya sudah selesai) & yang baru SEBAGIAN.
  skipped: { icon: CircleMinus, cls: "text-kn-field-border" },
  partial: { icon: CircleDashed, cls: "text-kn-action" },
};

// G3-A — `currentUser` diteruskan ke bar dokumen (tombol cetak/WA menurut izin; tanpa itu = mode pemanggil lama).
export default function OrderJourneyPanel({ orderId, orderNumber, currentUser }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!orderId) return;
    setLoading(true);
    try { setData(await orderJourney(orderId)); setError(""); }
    catch (e) { setError(apiErrorText(e, "Gagal memuat perjalanan pesanan.")); }
    finally { setLoading(false); }
  }, [orderId]);

  useEffect(() => { load(); }, [load]);

  const steps = Array.isArray(data?.steps) ? data.steps : [];
  const ful = data?.fulfillment || {};
  const tasks = Array.isArray(data?.warehouse_tasks) ? data.warehouse_tasks : [];
  const kirim = Array.isArray(data?.shipments) ? data.shipments : [];
  const logistik = Array.isArray(data?.logistics) ? data.logistics : [];   // FB-02
  const faktur = Array.isArray(data?.tax_invoices) ? data.tax_invoices : [];
  const kwitansi = Array.isArray(data?.receipts) ? data.receipts : [];
  const percent = data?.progress?.percent || 0;

  return (
    <Kotak tepi testId="order-journey-panel" ikon={Route}
      judul={<span data-testid="journey-title">Perjalanan {data?.order_number || orderNumber}</span>}
      kanan={<IconButton icon={RefreshCw} kecil label="Muat ulang perjalanan" onClick={load} disabled={loading} testId="journey-refresh" />}>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")}
                   testId="journey-error" />

      {loading && !data ? (
        <Pesan testId="journey-loading">Menyusun perjalanan pesanan…</Pesan>
      ) : !data ? (
        <Pesan testId="journey-empty">Perjalanan pesanan belum bisa ditampilkan.</Pesan>
      ) : (
        <>
          {/* Tahap sekarang + progres */}
          <div className="px-3 pb-2 pt-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="text-fs-12 font-semibold text-kn-text-2">
                  Tahap sekarang
                </p>
                <p data-testid="journey-current" className="text-fs-13 font-bold text-kn-text">
                  {data.current_label}
                </p>
                <p className="text-fs-12 text-kn-text-2">
                  {data.customer_name}{data.sales_name ? ` · sales ${data.sales_name}` : ""}
                </p>
              </div>
              <span data-testid="journey-progress"
                    className="text-fs-12 font-bold tabular-nums text-kn-action">
                {data.progress?.done || 0}/{data.progress?.total || 0} tahap
              </span>
            </div>
            <BilahMaju persen={percent} baik={!data.cancelled} className="mt-2 h-1.5" />
          </div>

          {/* Ringkasan uang — sales memang ditanya soal ini */}
          <div className="grid grid-cols-1 gap-2 px-3 pb-3 sm:grid-cols-3" data-testid="journey-money">
            <Money label="Nilai pesanan" value={data.grand_total} testId="journey-total" />
            <Money label="Sudah dibayar" value={data.paid_total} tone="text-kn-success-text" testId="journey-paid" />
            <Money label="Sisa tagihan" value={data.outstanding}
                   tone={data.outstanding > 0 ? "text-kn-danger-text" : "text-kn-success-text"} testId="journey-outstanding" />
          </div>
          {data.outstanding > 0 && (
            <p data-testid="journey-ar-split" className="px-3 pb-2 -mt-1 text-fs-12 text-kn-text-2"
               title="Piutang ledger = sudah dikirim/diakui di buku besar; eksposur = belum dikirim">
              Piutang ledger {formatCurrency(data.ar_ledger || 0)} · Eksposur (belum dikirim) {formatCurrency(data.exposure || 0)}
            </p>
          )}
          {data.revenue_recognized_pct > 0 && data.revenue_recognized_pct < 100 && (
            <p data-testid="journey-revenue-prorata"
               className="mx-3 mb-2 rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
              Pendapatan diakui pro-rata <span className="font-semibold">{formatCurrency(data.revenue_recognized_total)}</span>
              {" "}({formatDecimal(data.revenue_recognized_pct)}%) sesuai barang yang sudah keluar lewat surat jalan.
            </p>
          )}
          {data.advance_unrecognized > 0 && (
            <p data-testid="journey-advance-note"
               className="mx-3 mb-3 rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-action">
              <span className="font-semibold">Uang muka {formatCurrency(data.advance_unrecognized)}</span> tertahan sebagai
              kewajiban (2-1400 Uang Muka Pelanggan). Pendapatan diakui saat barang dikirim.
            </p>
          )}

          {/* SUMBER PEMENUHAN — kalimat yang bisa dibacakan ke pelanggan (US12) */}
          {(ful.sentence || (ful.shortages || []).length > 0) && (
            <div className="mx-3 mb-3 rounded-lg bg-kn-warning-soft px-3 py-2"
                 data-testid="journey-fulfillment">
              <p className="flex items-center gap-1.5 text-fs-12 font-semibold text-kn-warning-text">
                <PackageSearch size={11} /> Sumber pemenuhan kekurangan
              </p>
              {ful.sentence && (
                <p data-testid="journey-fulfillment-sentence"
                   className="text-fs-12 font-semibold text-kn-warning-text">{ful.sentence}</p>
              )}
              {ful.ref_number && (
                <p className="mt-0.5 flex items-center gap-1 text-fs-12 text-kn-warning-text">
                  <ArrowLeftRight size={10} />
                  <span data-testid="journey-fulfillment-ref" className="font-bold">
                    {ful.ref_number}
                  </span>
                  {ful.mode_label ? ` · ${ful.mode_label}` : ""}
                </p>
              )}
              {(ful.shortages || []).map((s, i) => (
                <p key={i} data-testid={`journey-shortage-${i}`}
                   className="mt-0.5 text-fs-12 text-kn-warning-text">
                  {s.product_name}: kurang {formatQty(s.backorder_qty)} {s.unit}
                  {s.promise_date ? ` · janji ${String(s.promise_date).slice(0, 10)}` : ""}
                </p>
              ))}
            </div>
          )}

          {/* 9 TAHAP */}
          <div className="border-t border-kn-divider" data-testid="journey-steps">
            {steps.map((s, i) => (
              <StepRow key={s.key} step={s} last={i === steps.length - 1} />
            ))}
          </div>

          {/* F-08 — dokumen tagihan resmi: Faktur Komersial (PDF dari SO), tersedia sejak Surat Jalan pertama */}
          <div className="mx-3 my-2 rounded-lg border border-kn-divider px-3 py-2" data-testid="journey-commercial-invoice">
            <p className="text-fs-12 font-semibold text-kn-text-2">Tagihan (Faktur Komersial)</p>
            {data.commercial_invoice?.available ? (
              <DocumentActionsBar docType="invoice" sourceId={orderId} number={data.commercial_invoice.number || orderNumber}
                                  label="Faktur Komersial" currentUser={currentUser} compact autoCheckSignature={false} />
            ) : (
              <p className="text-fs-12 text-kn-text-2" data-testid="journey-commercial-invoice-pending">
                Faktur Komersial terbit saat barang dikirim (Surat Jalan pertama).
              </p>
            )}
          </div>

          {/* Progres gudang — TANPA memberi akses layar gudang */}
          <Block title="Progres gudang" icon={Truck} testId="journey-tasks"
                 empty="Belum ada tugas gudang untuk pesanan ini." rows={tasks}
                 render={(t) => (
                   <>
                     <span className="truncate text-fs-12 font-semibold">{t.product_name}</span>
                     <span className="text-fs-12 text-kn-text-2">
                       {t.warehouse_name || "—"} · diambil {formatQty(t.picked_qty)} dari{" "}
                       {formatQty(t.quantity)} {t.unit}
                     </span>
                   </>
                 )} />

          <Block title="Surat Jalan" icon={Truck} testId="journey-shipments"
                 empty="Belum ada surat jalan." rows={kirim}
                 render={(s) => (
                   <>
                     {/* G1-E (SJ-2) — satu baris per nomor Surat Jalan (muatan) + "Pengiriman ke-n". */}
                     <span className="truncate text-fs-12 font-semibold text-kn-action">
                       {s.shipment_no}{s.seq ? ` · Pengiriman ke-${s.seq}` : ""}
                     </span>
                     <span className="text-fs-12 text-kn-text-2">
                       {s.product_name || "—"} · {s.qty_text || `${formatQty(s.qty)} ${s.unit}`}
                       {s.qty_rolls != null ? ` · ${formatQty(s.qty_rolls)} roll` : ""}
                       {s.is_partial ? " · kiriman sebagian" : ""}
                     </span>
                   </>
                 )} />

          <Block title="Pelacakan pengiriman" icon={Truck} testId="journey-logistics"
                 empty="Belum ada pengiriman logistik. Surat Jalan belum diangkut." rows={logistik}
                 render={(l) => (
                   <>
                     <span className="flex items-center gap-1.5 text-fs-12 font-semibold">
                       <span className="text-kn-action">{l.number}</span>
                       <StatusBadge status={l.status} label={l.status_label} testId={`journey-logistics-status-${l.id}`}
                         tone={l.status === "delivered" || l.status === "completed" ? "success" : l.status === "failed" ? "danger" : "warning"} />
                     </span>
                     <span className="text-fs-12 text-kn-text-2">
                       {l.mode === "expedition" ? `${l.courier_name || "Ekspedisi"} · resi ${l.tracking_no || "—"}`
                         : l.mode === "self_pickup" ? `Diambil pelanggan${l.pickup_date ? ` · tgl ${l.pickup_date}` : ""}`
                         : `Armada sendiri · ${l.vehicle_plate || "—"} · ${l.driver_name || "—"}`}
                       {l.mode === "self_pickup" && l.pickup_code && (
                         <b className="ml-1 tracking-widest text-kn-special-text" data-testid={`journey-pickup-code-${l.id}`}>kode pickup {l.pickup_code}</b>
                       )}
                       {l.eta ? ` · ETA ${l.eta}` : ""}
                     </span>
                     {l.last_position && (
                       <span className="text-fs-12 text-kn-text-2">Posisi terakhir: <b>{l.last_position.location}</b> ({String(l.last_position.at).slice(0, 16).replace("T", " ")})</span>
                     )}
                     {l.pod && <span className="text-fs-12 text-kn-success-text">Diterima {l.pod.receiver_name}</span>}
                     <button type="button" data-testid={`journey-logistics-open-${l.id}`} onClick={() => openLogistics({ deliveryId: l.id })}
                       className="link-button mt-1 self-start">
                       Buka di Logistik (foto muat, bukti terima, peta posisi)
                     </button>
                   </>
                 )} />

          <Block title="Faktur Pajak" icon={FileSignature} testId="journey-tax"
                 empty="Belum ada faktur pajak. Penerbitannya wewenang Finance." rows={faktur}
                 render={(f) => (
                   <>
                     <span className="truncate text-fs-12 font-semibold text-kn-special-text">
                       {f.number}
                     </span>
                     <span className="text-fs-12 text-kn-text-2">
                       {(f.faktur_date || "").slice(0, 10)} · PPN {formatCurrency(f.ppn_amount)}
                     </span>
                   </>
                 )} />

          <Block title="Uang masuk" icon={Wallet} testId="journey-receipts"
                 empty="Belum ada pembayaran yang dialokasikan ke pesanan ini." rows={kwitansi}
                 render={(k) => (
                   <>
                     <span className="truncate text-fs-12 font-semibold text-kn-success-text">
                       {k.number}
                     </span>
                     <span className="text-fs-12 text-kn-text-2">
                       {(k.receipt_date || "").slice(0, 10)} · {formatCurrency(k.applied)}
                     </span>
                   </>
                 )} />

          <p className="px-3 py-2 text-fs-12 leading-relaxed text-kn-text-2">
            Panel ini hanya membaca. Tindakan gudang, penerbitan faktur pajak, dan
            pencatatan uang masuk dikerjakan peran yang berwenang. Statusnya tetap
            terlihat di sini supaya Anda bisa menjawab pelanggan tanpa menebak.
          </p>
        </>
      )}
    </Kotak>
  );
}

function StepRow({ step, last }) {
  const st = STATE_STYLE[step.state] || STATE_STYLE.pending;
  const Icon = st.icon;
  return (
    <div className="flex gap-2.5 px-3" data-testid={`journey-step-${step.key}`}>
      <div className="flex flex-col items-center pt-2.5">
        <Icon size={14} className={st.cls} aria-hidden="true" />
        {!last && <span className="mt-0.5 w-px flex-1 bg-kn-divider" />}
      </div>
      <div className="min-w-0 flex-1 py-2">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <p className={`text-fs-13 ${step.done ? "font-semibold text-kn-text" : "text-kn-text-2"}`}>
            {step.label}
          </p>
          {step.at && (
            <span className="text-fs-12 tabular-nums text-kn-text-2">
              {String(step.at).slice(0, 16).replace("T", " ")}
            </span>
          )}
          {step.by && <span className="text-fs-12 text-kn-text-2">· {step.by}</span>}
        </div>
        {step.detail && (
          <p className="text-fs-12 text-kn-text-2">{step.detail}</p>
        )}
      </div>
    </div>
  );
}

function Block({ title, icon: Icon, rows, render, empty, testId }) {
  return (
    <div className="border-t border-kn-divider" data-testid={testId}>
      <p className="flex items-center gap-1.5 bg-kn-neutral-soft px-3 py-1.5 text-fs-13 font-semibold text-kn-neutral">
        <Icon size={13} aria-hidden="true" /> {title}
      </p>
      {rows.length === 0 ? (
        <p className="px-3 py-2.5 text-fs-12 text-kn-text-2">{empty}</p>
      ) : (
        <div className="divide-y divide-kn-divider">
          {rows.map((r, i) => (
            <div key={r.id || i} className="flex flex-col px-3 py-1.5">{render(r)}</div>
          ))}
        </div>
      )}
    </div>
  );
}

function Money({ label, value, tone, testId }) {
  return (
    <div className="rounded-lg bg-kn-neutral-soft px-2.5 py-2">
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <p data-testid={testId} className={`text-fs-14 font-semibold tabular-nums ${tone || "text-kn-text"}`}>{formatCurrency(value)}</p>
    </div>
  );
}
