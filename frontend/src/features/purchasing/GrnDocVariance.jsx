import { useEffect, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import { Bagian } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { grnApi } from "../wms/grn/grnApi";
import { formatDate, formatPct, formatQty } from "../../utils/formatters";

export const RES_LABEL = { accept_note: "Diterima dengan catatan", claim_supplier: "Klaim pemasok", claim_makloon: "Klaim makloon", reject_goods: "Barang ditolak", accept_bs: "Diterima sebagai BS" };
const nada = (v) => (v < 0 ? "text-kn-danger-text" : v > 0 ? "text-kn-warning-text" : "text-kn-success-text");
const tanda = (v) => `${v > 0 ? "+" : ""}${formatQty(v)}`;

/** Pencocokan tagihan (baca-saja): qty surat jalan vs hitung fisik per baris PO / langkah MKO dari kedatangan tertutup. */
export default function GrnDocVariance({ poId, mkoId, stepSeq, testId = "grn-doc-variance" }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!poId && !mkoId) return;
    const params = poId ? { po_id: poId } : { mko_id: mkoId, ...(stepSeq != null ? { step_seq: stepSeq } : {}) };
    grnApi.docVariance(params).then(setData).catch((e) => setErr(e?.response?.status === 403 ? "" : "Gagal memuat data kedatangan."));
  }, [poId, mkoId, stepSeq]);
  if (!data && !err) return null;
  const rows = data?.rows || [];
  return (
    <Bagian testId={testId} judul="Surat jalan dan hitungan gudang" kanan={data?.claims > 0
      && <StatusBadge tone="danger" label={`${data.claims} baris diklaim`} testId={`${testId}-claims`} />}>
      {err && <ErrorNotice message={err} testId={`${testId}-error`} />}
      {rows.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-x-6 gap-y-1 text-fs-13">
          {data.summary.map((s) => (
            <p key={`${s.product_id}-${s.role}`} data-testid={`${testId}-sum-${s.product_id}-${s.role}`} className="tabular-nums">
              <b>{s.product_name}</b>{s.role === "byproduct" ? " (barang sisa)" : ""}: surat jalan {formatQty(s.declared_qty)}, hitungan {formatQty(s.counted_qty)} {s.unit},
              selisih <b className={nada(s.diff_qty)}>{tanda(s.diff_qty)}</b>
            </p>
          ))}
        </div>
      )}
      {data && (
        <ResponsiveTable testId={`${testId}-table`} rows={rows} rowKey={(r) => `${r.grn_id}-${r.line_no}`} what="kedatangan"
          rowTestId={(r) => `${testId}-row-${r.grn_number}-${r.line_no}`}
          empty={<span data-testid={`${testId}-empty`} className="text-fs-13 text-kn-text-2">Belum ada kedatangan yang selesai dihitung untuk dokumen ini. Penerimaan lewat jalur lama tidak punya angka surat jalan.</span>}
          columns={[
            { key: "grn_number", header: "Kedatangan", mobile: "subtitle", render: (r) => <b>{r.grn_number}</b> },
            { key: "dn_number", header: "No. surat jalan", render: (r) => [r.dn_number, r.dn_date && formatDate(r.dn_date)].filter(Boolean).join(", ") },
            { key: "product_name", header: "Barang", mobile: "title", lebar: 220, render: (r) => (
              <>
                {r.product_name}{r.role === "byproduct" ? " (sisa)" : ""}
                {r.supplier_text && <span className="block text-fs-12 text-kn-text-2">di surat jalan: {r.supplier_text}</span>}
              </>) },
            { key: "supplier_text", header: "Nama di surat jalan", lebar: 160 },
            { key: "declared_qty", header: "Di surat jalan", align: "right", render: (r) => (r.declared_qty == null ? null : `${formatQty(r.declared_qty)} ${r.unit}`) },
            { key: "counted_qty", header: "Hitungan", align: "right", render: (r) => `${formatQty(r.counted_qty)} ${r.unit}` },
            { key: "diff_qty", header: "Selisih", align: "right", mobile: "amount", render: (r) => (r.diff_qty == null ? null
              : <b className={nada(r.diff_qty)}>{tanda(r.diff_qty)}{r.diff_pct ? ` (${formatPct(r.diff_pct, 1, { trim: true })})` : ""}</b>) },
            { key: "rolls", header: "Roll", align: "right", render: (r) => `${r.counted_rolls ?? 0} dari ${r.declared_rolls ?? "–"}` },
            { key: "status", header: "Hasil", mobile: "badge", render: (r) => (r.resolutions.length ? r.resolutions.map((a) => RES_LABEL[a] || a).join(", ") : r.classes.includes("match") ? "Cocok" : null) },
          ]} />
      )}
    </Bagian>
  );
}
