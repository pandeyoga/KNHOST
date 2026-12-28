/**
 * FASE G-7 — bagian-bagian panel detail kontrabon (dipisah agar tiap berkas tetap
 * ramping): total, daftar faktur + selisih 3-way, potongan, keputusan, pembayaran,
 * penerimaan barang terkait, dan jejak waktu.
 */
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { Scissors, Trash2, Banknote, History, PackageCheck, AlertTriangle, Undo2, Ban } from "lucide-react";
import { formatCurrency } from "../../../utils/formatters";
import { docStatusLabel } from "../../../utils/docStatus";
import { kalimatDilewati } from "../../finance/payments/potonganBayar";
import DocLink from "../../documents/preview/DocLink";   // Meja gelombang 2 — nomor faktur membuka rincian barang
import { EVENT_LABEL, EXCEPTION_TYPE_LABEL, fmtDate, fmtDateTime } from "./contraBonApi";

export function TotalsGrid({ totals }) {
  const t = totals || {};
  // Kartu di panel detail lebih sempit daripada kartu KPI layar induk, jadi angkanya
  // memakai ukuran kompak sendiri (bukan `.stat-value` 19px) supaya nominal besar
  // seperti "Rp 17.662.320" tidak terpotong di tengah — sempat terlihat terpotong.
  const cell = "rounded-md border border-kn-divider bg-white px-2 py-1.5";
  const lbl = "text-fs-12 font-bold text-kn-text-2";
  // Pelatihan 18 Nov (F12): `break-words` memotong nominal di tengah ("Rp 1.287.60" + "0"). Nominal tidak boleh
  // terbelah: satu baris, dan lima kartu sejajar baru di layar sangat lebar (panel rincian sempit).
  const val = "mt-0.5 whitespace-nowrap text-fs-13 font-bold tabular-nums leading-tight";
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-3 2xl:grid-cols-5"
      data-testid="cb-detail-totals">
      <div className={cell}>
        <p className={lbl}>Nilai faktur</p>
        <p className={`${val} text-kn-text`} data-testid="cb-total-bills">
          {formatCurrency(t.bills_total)}
        </p>
      </div>
      <div className={cell}>
        <p className={lbl}>Potongan</p>
        <p className={`${val} text-kn-warning-text`} data-testid="cb-total-deductions">
          {formatCurrency(t.deductions_total)}
        </p>
      </div>
      <div className={cell}>
        <p className={lbl}>Nilai bersih</p>
        <p className={`${val} text-kn-action`} data-testid="cb-total-net">
          {formatCurrency(t.net_payable)}
        </p>
      </div>
      <div className={cell}>
        <p className={lbl}>Sudah dibayar</p>
        <p className={`${val} text-kn-success-text`} data-testid="cb-total-paid">
          {formatCurrency(t.paid_total)}
        </p>
      </div>
      <div className={cell}>
        <p className={lbl}>Sisa</p>
        <p className={`${val} ${Number(t.outstanding) > 0 ? "text-kn-danger-text" : "text-kn-success-text"}`}
          data-testid="cb-total-outstanding">
          {formatCurrency(t.outstanding)}
        </p>
      </div>
    </div>
  );
}

export function BillsSection({ cb, canDecide, onDecide, perms }) {
  const decided = new Set((cb.decisions || []).map((d) => d.exception_key));
  return (
    <div data-testid="cb-detail-bills">
      <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
        Faktur yang ditukar ({(cb.bills || []).length})
      </p>
      <ResponsiveTable testId="cb-bills" rowKey="bill_id" what="tagihan" rows={cb.bills || []} rowTestId={(b) => `cb-bill-${b.bill_id}`} columns={[
        { key: "bill_number", header: "Tagihan", wrap: true, render: (b) => (
          <>
            <DocLink docType="vendor_bill" docId={b.bill_id} number={b.bill_number} entityId={cb.entity_id} perms={perms} testId={`cb-bill-doc-${b.bill_id}`} />
            <span className="block text-fs-12 text-kn-text-2">Faktur pemasok {b.supplier_invoice_no || "belum diisi"}</span>
            {Number(b.claim_deduction_info) > 0 && <span className="block text-fs-12 text-kn-warning-text">Sudah termasuk potongan makloon {formatCurrency(b.claim_deduction_info)}</span>}
          </>
        ) },
        { key: "po_number", header: "PO" },
        { key: "due_date", header: "Jatuh tempo", render: (b) => fmtDate(b.due_date) },
        { key: "applied_amount", header: "Ditarik", align: "right", mobile: "amount", render: (b) => (
          <>{formatCurrency(b.applied_amount)}<span className="block text-fs-12 font-normal text-kn-text-2">dari {formatCurrency(b.grand_total)}</span></>
        ) },
        { key: "match", header: "Cocok dengan PO dan barang", wrap: true, mobileWrap: true, render: (b) => {
          const exc = (b.match || {}).exceptions || [];
          if (exc.length === 0) return <span className="text-kn-success-text">Cocok</span>;
          return exc.map((e) => (
            <div key={e.key} className="py-0.5" data-testid={`cb-exception-${e.key}`}>
              <b className="text-kn-warning-text">{EXCEPTION_TYPE_LABEL[e.type] || "Selisih"}</b>
              <span className="block">{e.detail}</span>
              {decided.has(e.key) ? <span className="block text-kn-success-text">Sudah diputus</span>
                : canDecide && <Button kecil onClick={() => onDecide(e)} testId={`cb-decide-${e.key}`}>Putuskan selisih</Button>}
            </div>
          ));
        } },
      ]} />
    </div>
  );
}

export function DeductionsSection({ cb, canEdit, onAdd, onRemove, busy, canTarik = false, onTarik, akibatTarik = {} }) {
  const rows = cb.deductions || [];
  const ditarik = cb.deductions_ditarik || [];
  return (
    <div data-testid="cb-detail-deductions">
      <div className="mb-1 flex items-center justify-between">
        <p className="text-fs-12 font-bold text-kn-text-2">
          Potongan ({rows.length})
        </p>
        {canEdit && (
          <button className="link-button" data-testid="cb-add-deduction" onClick={onAdd}>
            <Scissors size={11} /> Tambah potongan
          </button>
        )}
      </div>
      {rows.length === 0
        ? (
          <p className="rounded-md border border-dashed border-kn-divider px-2 py-2 text-fs-12 text-kn-text-2"
            data-testid="cb-deductions-empty">
            Belum ada potongan. Retur beli, uang muka, denda supplier, dan selisih 3-way bisa
            dipotong di sini — semuanya menunjuk dokumen nyata.
          </p>
        )
        : (
          <div className="space-y-1">
            {rows.map((d) => (
              <div key={d.id} data-testid={`cb-deduction-${d.id}`}
                className="flex items-start justify-between gap-2 rounded-md border border-kn-divider bg-white px-2 py-1.5">
                <div className="min-w-0">
                  <p className="text-fs-12 font-semibold text-kn-text">
                    {d.label} · {formatCurrency(d.amount)}
                  </p>
                  <p className="text-fs-12 text-kn-text-2">
                    {d.ref_number ? `${d.ref_number} · ` : ""}
                    {d.posts_gl ? "berjurnal saat dibayar" : "tanpa jurnal baru (sudah ada di sumber)"}
                    {d.applied_at ? " · sudah mengurangi tagihan" : ""}
                  </p>
                  {d.note && <p className="text-fs-12 text-kn-text-2">{d.note}</p>}
                  {canTarik && d.applied_at && akibatTarik[d.id] && (
                    <p className="text-fs-12 text-kn-warning-text" data-testid={`cb-akibat-tarik-${d.id}`}>{akibatTarik[d.id]}</p>
                  )}
                </div>
                {canEdit && !d.applied_at && (
                  <button className="link-button" style={{ color: "var(--kn-danger-text)" }}
                    data-testid={`cb-remove-deduction-${d.id}`}
                    disabled={busy === `ded-${d.id}`} onClick={() => onRemove(d.id)}>
                    <Trash2 size={11} /> Hapus
                  </button>
                )}
                {canTarik && d.applied_at && (   /* PP-13 — salah potong, atau pemasok menolak returnya: pembayaran lainnya tetap */
                  <button className="link-button shrink-0 whitespace-nowrap" data-testid={`cb-tarik-deduction-${d.id}`}
                    disabled={!!busy} onClick={() => onTarik(d)}>
                    <Undo2 size={11} /> Tarik potongan
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      {ditarik.map((d) => (
        <p key={d.id} className="mt-1 text-fs-12 text-kn-text-2" data-testid={`cb-ditarik-${d.id}`}>
          Ditarik: {d.label} {d.ref_number || ""} {formatCurrency(d.amount)} · {d.ditarik_by} · {d.ditarik_alasan}
        </p>
      ))}
    </div>
  );
}

export function DecisionsSection({ cb }) {
  const rows = cb.decisions || [];
  if (!rows.length) return null;
  return (
    <div data-testid="cb-detail-decisions">
      <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
        Keputusan selisih ({rows.length})
      </p>
      <div className="space-y-1">
        {rows.map((d, i) => (
          <div key={`${d.exception_key}-${i}`}
            className="rounded-md border border-kn-divider bg-kn-neutral-soft px-2 py-1.5"
            data-testid={`cb-decision-row-${d.exception_key}`}>
            <p className="text-fs-12 font-semibold text-kn-text">
              {d.action === "accept" ? "Selisih diterima"
                : d.action === "deduct" ? "Selisih dipotong" : "Disengketakan"}
              {" · "}{formatCurrency(d.amount)}
            </p>
            <p className="text-fs-12 text-kn-text-2">
              {d.reason_label || d.reason_code} · {d.by} · {fmtDateTime(d.at)}
            </p>
            {d.exception_detail && (
              <p className="text-fs-12 text-kn-text-2">{d.exception_detail}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

/** Perbaikan G4 (X-1) — `canVoid` + `onVoid(p)`: batalkan satu pembayaran di tingkat kontrabon (semua fakturnya terbuka
 *  lagi); pembayaran yang dibatalkan tampil dicoret beserta alasannya. */
export function PaymentsSection({ cb, canVoid = false, onVoid = null, busy = "" }) {
  const rows = cb.payments || [];
  const sch = cb.schedule || {};
  return (
    <div data-testid="cb-detail-payments">
      <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
        Pembayaran ({rows.length})
      </p>
      {sch.planned_payment_date && (
        <p className="mb-1 rounded-md bg-kn-neutral-soft px-2 py-1.5 text-fs-12 text-kn-text"
          data-testid="cb-detail-schedule">
          Dijadwalkan {fmtDate(sch.planned_payment_date)} · {sch.method || "transfer"}
          {sch.notes ? ` · ${sch.notes}` : ""}
        </p>
      )}
      {rows.length === 0
        ? (
          <p className="rounded-md border border-dashed border-kn-divider px-2 py-2 text-fs-12 text-kn-text-2">
            Belum ada pembayaran. Satu kontrabon dibayar SEKALI untuk seluruh fakturnya.
          </p>
        )
        : (
          <div className="space-y-1">
            {rows.map((p) => (
              <div key={p.id} data-testid={`cb-payment-${p.id}`}
                className="rounded-md border border-kn-divider bg-white px-2 py-1.5">
                <p className="flex flex-wrap items-center gap-1 text-fs-12 font-semibold text-kn-text">
                  <Banknote size={11} className="text-kn-success-text" />
                  <span className={p.voided ? "line-through text-kn-text-2" : ""}>{formatCurrency(p.amount)} · {p.method}</span>
                  {p.voided && (
                    <span className="status-pill bg-kn-danger-soft text-kn-danger-text" data-testid={`cb-payment-voided-${p.id}`}>
                      <Ban size={11} aria-hidden="true" /> Dibatalkan
                    </span>
                  )}
                  {!p.voided && canVoid && onVoid && (
                    <button type="button" className="ghost-button btn-sm ml-auto" disabled={!!busy}
                      data-testid={`cb-payment-void-${p.id}`} onClick={() => onVoid(p)}>
                      <Undo2 size={11} aria-hidden="true" /> Batalkan
                    </button>
                  )}
                </p>
                {p.voided && (
                  <p className="text-fs-12 text-kn-text-2" data-testid={`cb-payment-void-reason-${p.id}`}>
                    {p.void_reason}{p.voided_by ? ` · ${p.voided_by}` : ""}
                  </p>
                )}
                <p className="text-fs-12 text-kn-text-2">
                  kas {p.cash_txn_number || "—"} · {fmtDateTime(p.paid_at)} · oleh {p.paid_by}
                  {p.bank_line_id ? " · dari mutasi bank" : ""}
                </p>
                {(p.potongan_dilewati || []).length > 0 && (
                  <p className="text-fs-12 text-kn-warning-text" data-testid={`cb-payment-dilewati-${p.id}`}>
                    {kalimatDilewati(p.potongan_dilewati, p.alasan_dilewati, rpTampil)}
                  </p>
                )}
                {(p.allocations || []).length > 0 && (
                  <p className="text-fs-12 text-kn-text-2">
                    melunasi {(p.allocations || []).map((a) => `${a.bill_number} `
                      + `${formatCurrency(a.amount)}`).join(" · ")}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
    </div>
  );
}

export function ReceiptSection({ receipt, loading }) {
  const rows = receipt?.goods_receipts || [];
  return (
    <div data-testid="cb-detail-grn">
      <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
        Penerimaan barang terkait ({rows.length})
      </p>
      {loading && <p className="text-fs-12 text-kn-text-2">Memuat penerimaan barang…</p>}
      {!loading && rows.length === 0 && (
        <p className="rounded-md border border-dashed border-kn-divider px-2 py-2 text-fs-12 text-kn-text-2">
          Tidak ada tugas penerimaan gudang yang tercatat untuk PO di kontrabon ini.
        </p>
      )}
      {!loading && rows.length > 0 && (
        <div className="space-y-1">
          {rows.map((g) => (
            <p key={`${g.grn_task_id}-${g.bill_number}`}
              className="flex items-center gap-1 rounded-md border border-kn-divider bg-white px-2 py-1 text-fs-12">
              <PackageCheck size={11} className="text-kn-action" />
              {/* Pelatihan 18 Nov (F12): dulu "tugas 945058 · completed" (potongan id & status mentah). */}
              {g.po_number} · penerimaan gudang · {docStatusLabel(g.status)}
              <span className="text-kn-text-2">
                {g.completed_at ? ` · ${fmtDate(g.completed_at)}` : ""}
              </span>
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

export function TimelineSection({ cb }) {
  const rows = [...(cb.timeline || [])].reverse();
  return (
    <div data-testid="cb-detail-timeline">
      <p className="mb-1 flex items-center gap-1 text-fs-12 font-bold text-kn-text-2">
        <History size={11} /> Jejak waktu ({rows.length})
      </p>
      {rows.length === 0
        ? <p className="text-fs-12 text-kn-text-2">Belum ada jejak.</p>
        : (
          <div className="space-y-1">
            {rows.map((e, i) => (
              <div key={`${e.at}-${i}`} className="flex gap-2">
                <span className="mt-[5px] h-1.5 w-1.5 shrink-0 rounded-full bg-kn-action" />
                <div className="min-w-0">
                  <p className="text-fs-12 font-semibold text-kn-text">
                    {e.label || EVENT_LABEL[e.event] || e.event}
                  </p>
                  <p className="text-fs-12 text-kn-text-2">
                    {fmtDateTime(e.at)}{e.actor ? ` · ${e.actor}` : ""}
                  </p>
                  {e.note && <p className="text-fs-12 text-kn-text-2">{e.note}</p>}
                </div>
              </div>
            ))}
          </div>
        )}
    </div>
  );
}

/** Nominal yang disembunyikan server (`null`) tidak boleh terbaca "Rp 0". */
const rpTampil = (v) => (v === null || v === undefined ? "(nilai disembunyikan)" : formatCurrency(v));

/** PP-13 — nilainya naik sesudah disetujui (potongan ditarik): sisanya baru bisa dibayar sesudah disetujui lagi. */
export function NaikBanner({ cb }) {
  const n = cb.naik_sesudah_disetujui;
  if (!n) return null;
  return (
    <div className="notice-bar warning" data-testid="cb-naik-banner">
      <AlertTriangle size={14} className="shrink-0" aria-hidden="true" />
      <span className="text-fs-12">{n.sebab}{n.oleh ? ` oleh ${n.oleh}` : ""}. Nilai bersih naik dari {rpTampil(n.approved_net)} yang disetujui menjadi {rpTampil(n.net_sekarang)}.
        Sisanya dibayar sesudah kontrabon ini disetujui lagi.</span>
    </div>
  );
}

export function DisputeBanner({ cb }) {
  if (cb.status !== "disputed") return null;
  return (
    <div className="flex items-start gap-1.5 rounded-md border border-kn-divider bg-kn-danger-soft px-2 py-1.5"
      data-testid="cb-dispute-banner">
      <AlertTriangle size={12} className="mt-[2px] shrink-0 text-kn-danger-text" />
      <p className="text-fs-12 text-kn-danger-text">
        Kontrabon disengketakan{cb.dispute_note ? ` — ${cb.dispute_note}` : ""}. Setelah supplier
        mengoreksi fakturnya, ajukan ulang dari tombol di atas.
      </p>
    </div>
  );
}
