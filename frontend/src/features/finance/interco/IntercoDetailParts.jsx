/**
 * FASE G-6 / G-6b — Bagian presentasi **DETAIL PANEL** transaksi antar-PT.
 *
 * Dipisah dari `IntercoDetailPanel.jsx` (pola `ContraBonParts` di G-7) supaya
 * berkas layar tetap di bawah panduan panjang dan tiap blok bukti bisa dibaca
 * sendiri: kartu per PT, blok jurnal, tabel jurnal, dan timeline.
 */
import { FileText, BookOpen, Scissors, ShieldCheck, Ruler, PenLine, AlertTriangle } from "lucide-react";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import StatusBadge from "../../../components/StatusBadge";
import { STATUS_TONE, STATUS_LABEL, ACC_LABEL, fmtDate } from "./intercoApi";
import QtyDual from "../../../components/QtyDual";      // FASE U — dua satuan

export function Section({ icon: Icon, title, testid, children }) {
  return (
    <div className="border-t border-kn-divider px-6 py-4" data-testid={testid}>
      <h3 className="text-fs-13 font-semibold text-kn-text flex items-center gap-2 mb-3">
        <Icon size={15} /> {title}
      </h3>
      {children}
    </div>
  );
}

export function SidePanel({ role, doc, journal, extraJournal, extraLabel, adjJournal }) {
  if (!doc) return <div className="p-6 text-kn-text-2">-</div>;
  const isSeller = role === "seller";
  return (
    <div className="p-6" data-testid={`interco-detail-${role}`}>
      <div className="flex items-center justify-between mb-3">
        <div>
          <div className="text-fs-12 font-medium text-kn-text-2">
            {isSeller ? "PT Penjual" : "PT Pembeli"}
          </div>
          <div className="text-fs-14 font-semibold text-kn-text mt-0.5">
            {isSeller ? doc.seller_entity_name : doc.buyer_entity_name}
          </div>
        </div>
        <StatusBadge status={doc.status} tone={STATUS_TONE[doc.status] || "neutral"} label={STATUS_LABEL[doc.status] || "Lainnya"} />
      </div>
      <div className="text-fs-12 text-kn-text-2 mb-3">
        Dokumen: <span className="font-medium text-kn-neutral">{doc.number}</span>
        {" · "}
        <span>lawan: {doc.counterpart_number}</span>
        {doc.warehouse_transfer_code && (
          <> {" · "}<span>tugas gudang: {doc.warehouse_transfer_code}</span></>
        )}
      </div>

      <div className="rounded-lg border border-kn-divider overflow-hidden mb-4">
        <div className="px-3 py-2 bg-kn-neutral-soft text-fs-12 font-medium text-kn-neutral flex items-center gap-2">
          <FileText size={13} /> {isSeller ? "SO / Surat Jalan / Invoice Internal" : "PO Internal / Vendor Bill"}
        </div>
        <table className="w-full text-fs-13">
          <thead className="bg-white text-kn-text-2">
            <tr className="text-fs-12">
              <th className="text-left px-3 py-1.5 font-normal">Barang</th>
              <th className="text-right px-3 py-1.5 font-normal">Qty</th>
              <th className="text-right px-3 py-1.5 font-normal">Harga</th>
              <th className="text-right px-3 py-1.5 font-normal">Jumlah</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-kn-divider">
            {(doc.items || []).map((it, i) => (
              <tr key={i}>
                <td className="px-3 py-1.5">
                  <div className="font-medium text-kn-text">{it.product_name || it.sku}</div>
                  <div className="text-fs-12 text-kn-text-2">
                    {it.sku}
                    {it.price_source === "fixed_price" && " · harga kontrak internal"}
                    {it.price_source === "at_cost" && " · sesuai HPP penjual"}
                    {it.price_source === "override" && " · harga manual"}
                  </div>
                </td>
                <td className="px-3 py-1.5 text-right tabular-nums"><QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} /></td>
                <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(it.unit_price)}</td>
                <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(it.line_subtotal)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="bg-kn-neutral-soft text-kn-neutral">
            <tr className="text-fs-12">
              <td colSpan={3} className="px-3 py-1.5 text-right">Subtotal</td>
              <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(doc.subtotal)}</td>
            </tr>
            {doc.tax_apply && (
              <tr className="text-fs-12">
                <td colSpan={3} className="px-3 py-1.5 text-right">PPN {doc.tax_rate}%</td>
                <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(doc.tax_amount)}</td>
              </tr>
            )}
            <tr className="text-fs-13 font-medium">
              <td colSpan={3} className="px-3 py-2 text-right">Total</td>
              <td className="px-3 py-2 text-right tabular-nums text-kn-text">{formatCurrency(doc.grand_total)}</td>
            </tr>
            {doc.settled_amount > 0 && (
              <tr className="text-fs-12">
                <td colSpan={3} className="px-3 py-1.5 text-right text-kn-success-text">Terlunasi</td>
                <td className="px-3 py-1.5 text-right tabular-nums text-kn-success-text">−{formatCurrency(doc.settled_amount)}</td>
              </tr>
            )}
          </tfoot>
        </table>
      </div>

      {journal ? (
        <JournalBlock
          title={isSeller ? "Jurnal Buku Penjual" : "Jurnal Buku Pembeli"}
          je={journal}
          testid={`interco-detail-journal-${role}`}
        />
      ) : (
        <div className="rounded-lg border border-dashed border-kn-divider px-3 py-3 text-fs-12 text-kn-text-2"
             data-testid={`interco-detail-journal-${role}-empty`}>
          Belum ada jurnal — dokumen masih draf (jurnal terbit saat dikonfirmasi).
        </div>
      )}
      {adjJournal && (
        <div className="mt-2">
          <JournalBlock title="Jurnal Penyesuaian Panjang Roll" je={adjJournal}
                        testid={`interco-detail-journal-${role}-adj`} />
        </div>
      )}
      {extraJournal && (
        <div className="mt-2">
          <JournalBlock title={extraLabel} je={extraJournal}
                        testid={`interco-detail-journal-${role}-extra`} />
        </div>
      )}
    </div>
  );
}

const fmtLen = (n) => formatQty(n);

/** PK-30 — catatan dokumen: penyesuaian panjang roll, harga/PPN di luar kontrak, pembeli bukan PKP (ikon + teks). */
export function IntercoTermsNotes({ seller, buyer }) {
  if (!seller) return null;
  const adj = seller.length_adjustment;
  const ov = seller.terms_override;
  const warn = (buyer || seller).tax_warning === "pembeli_non_pkp";
  if (!adj && !ov && !warn) return null;
  const unitOf = (pid) => ((seller.items || []).find((it) => it.product_id === pid) || {}).unit || "";
  return (
    <div className="mx-6 mb-3 space-y-2" data-testid="interco-detail-notes">
      {adj && (
        <p className="flex items-start gap-2 rounded-lg bg-kn-action-soft px-3 py-2 text-fs-13 text-kn-action"
          data-testid="interco-detail-length-adjustment">
          <Ruler size={14} className="mt-0.5 flex-shrink-0" />
          <span>
            Disesuaikan ke panjang roll aktual:{" "}
            {(adj.lines || []).map((l) => `${fmtLen(l.from_qty)} → ${fmtLen(l.to_qty)} ${unitOf(l.product_id)}`.trim())
              .join(", ")}, nilai {formatCurrency(adj.from_subtotal)} → {formatCurrency(adj.to_subtotal)}.
          </span>
        </p>
      )}
      {ov && (
        <p className="flex items-start gap-2 rounded-lg bg-kn-special-soft px-3 py-2 text-fs-13 text-kn-special-text"
          data-testid="interco-detail-terms-override">
          <PenLine size={14} className="mt-0.5 flex-shrink-0" />
          <span>Harga/PPN di luar kontrak oleh {ov.by || "—"}: {ov.reason}</span>
        </p>
      )}
      {warn && (
        <p className="flex items-start gap-2 rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-13 text-kn-warning-text"
          data-testid="interco-detail-tax-warning">
          <AlertTriangle size={14} className="mt-0.5 flex-shrink-0" />
          <span>PT pembeli bukan PKP: PPN masukan {formatCurrency((buyer || seller).tax_amount)} tidak dapat
            dikreditkan.</span>
        </p>
      )}
    </div>
  );
}

export function JournalBlock({ title, je, testid }) {
  const balanced = Math.abs((je.total_debit || 0) - (je.total_credit || 0)) < 0.01;
  return (
    <div className="rounded-lg border border-kn-divider overflow-hidden" data-testid={testid}>
      <div className="px-3 py-2 bg-kn-neutral-soft text-fs-12 font-medium text-kn-neutral flex items-center gap-2">
        <BookOpen size={13} /> {title}
        <span className="text-kn-text-2 font-normal">{je.number}</span>
        <span className={`ml-auto text-fs-12 px-1.5 py-0.5 rounded font-semibold ${
          balanced ? "bg-kn-neutral-soft text-kn-success-text" : "bg-kn-danger-soft text-kn-danger-text"}`}>
          {balanced ? "SEIMBANG" : "TIDAK SEIMBANG"}
        </span>
      </div>
      <JournalTable lines={je.lines || []} />
    </div>
  );
}

export function JournalTable({ lines }) {
  const td = lines.reduce((s, l) => s + (Number(l.debit) || 0), 0);
  const tc = lines.reduce((s, l) => s + (Number(l.credit) || 0), 0);
  return (
    <table className="w-full text-fs-12">
      <thead className="text-kn-text-2">
        <tr>
          <th className="text-left px-3 py-1 font-normal">Akun</th>
          <th className="text-right px-3 py-1 font-normal">Debit</th>
          <th className="text-right px-3 py-1 font-normal">Kredit</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-kn-divider">
        {lines.map((l, i) => (
          <tr key={i}>
            <td className="px-3 py-1 text-kn-neutral">
              <span className="font-mono text-fs-12 text-kn-text-2">{l.account_code}</span>{" "}
              <span className="text-kn-text">
                {l.account_name || ACC_LABEL[l.account_code] || ""}
              </span>
              {l.description && (
                <div className="text-fs-12 text-kn-text-2">{l.description}</div>
              )}
            </td>
            <td className="px-3 py-1 text-right tabular-nums">
              {Number(l.debit) > 0 ? formatCurrency(l.debit) : "—"}
            </td>
            <td className="px-3 py-1 text-right tabular-nums">
              {Number(l.credit) > 0 ? formatCurrency(l.credit) : "—"}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot className="bg-kn-neutral-soft font-medium text-kn-neutral">
        <tr>
          <td className="px-3 py-1.5 text-right">Total</td>
          <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(td)}</td>
          <td className="px-3 py-1.5 text-right tabular-nums">{formatCurrency(tc)}</td>
        </tr>
      </tfoot>
    </table>
  );
}

export function Timeline({ doc }) {
  const steps = [
    { key: "created_at",   label: "Dibuat" },
    { key: "confirmed_at", label: "Dikonfirmasi" },
    { key: "shipped_at",   label: "Dikirim" },
    { key: "received_at",  label: "Diterima (barang berpindah di gudang)" },
    { key: "invoiced_at",  label: "Difakturkan" },
    { key: "settled_at",   label: "Lunas" },
    { key: "cancelled_at", label: "Dibatalkan" },
  ].filter((s) => doc?.[s.key]);
  if (steps.length === 0) return <div className="text-fs-12 text-kn-text-2">Belum ada jejak waktu.</div>;
  return (
    <ol className="relative border-l border-kn-divider ml-2 space-y-3" data-testid="interco-detail-timeline">
      {steps.map((s) => (
        <li key={s.key} className="ml-4">
          <div className="absolute -left-1.5 w-3 h-3 rounded-full bg-kn-action border border-white" />
          <div className="text-fs-13 font-medium text-kn-text">{s.label}</div>
          <div className="text-fs-12 text-kn-text-2">
            {fmtDate(doc[s.key])} · {doc[`${s.key.replace("_at", "")}_by`] || doc.created_by || "—"}
          </div>
          {s.key === "cancelled_at" && doc.cancel_reason && (
            <div className="text-fs-12 text-kn-danger-text mt-0.5">Alasan: {doc.cancel_reason}</div>
          )}
        </li>
      ))}
    </ol>
  );
}
