/**
 * previewParts (Meja gelombang 2) — bagian bersama isi pratinjau dokumen: baris fakta, tabel barang, ringkasan total.
 * Dipakai semua `bodies/*` supaya semua jenis dokumen tampil serupa (huruf: label 12/400, nilai 13/600, label kolom 12/600).
 */
import useIsMobile from "../../../hooks/useIsMobile";
import ResponsiveTable from "../../../components/ResponsiveTable";

/** Pasangan label–nilai. `items` = [{ key, label, content, strong? }] — `strong` (600) hanya untuk uang/angka kunci, bawaan 400; item dengan `content` kosong dilewati. */
export function PreviewFacts({ items = [], testId = "doc-preview-facts" }) {
  const rows = items.filter((i) => i && i.content !== "" && i.content !== null && i.content !== undefined && i.content !== false);
  if (!rows.length) return null;
  return (
    <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-2" data-testid={testId}>
      {rows.map((i) => (
        <div key={i.key} className="flex items-baseline gap-2" data-testid={`${testId}-${i.key}`}>
          <dt className="shrink-0 text-fs-12 text-kn-text-2">{i.label}</dt>
          <dd className={`min-w-0 break-words text-fs-13 text-kn-text ${i.strong ? "font-semibold" : "font-normal"}`}>{i.content}</dd>
        </div>
      ))}
    </dl>
  );
}

const ALIGN = { right: "text-right", center: "text-center" };

/** Tabel baris. `columns` = [{ key, label, align?, render?(row) }]; sel tanpa `render` menampilkan `row[key]`.
 *  `dense` (G4-A, kartu pihak) — huruf 12 dan sel rapat untuk baris barang sebaris di bawah baris dokumen. */
export function PreviewLines({ columns = [], rows = [], testId = "doc-preview-lines", empty = "Belum ada baris.", dense = false }) {
  const hp = useIsMobile(640);
  if (!rows.length) return <p className="text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>{empty}</p>;
  // Di HP kolom paling kanan (Subtotal, Alasan) dulu terpotong dan harus digeser: barisnya menjadi kartu yang sama dengan daftar lain.
  if (hp && !dense && columns.length > 2) {
    const angka = [...columns].reverse().find((c) => c.align === "right");
    return (
      <ResponsiveTable testId={testId} mode="cards" halaman={false} rows={rows} rowKey={(r, i) => r.id || r.line_id || r.product_id || i} rowTestId={(_, i) => `${testId}-row-${i}`} cardFields={columns.length}
        columns={columns.map((c, i) => ({ key: c.key, header: c.label, align: c.align, wrap: true,
          // judul kartu turun baris: nama barang yang mirip dibedakan ujungnya (warna, grade)
          render: i === 0 ? (r, n) => <span className="block whitespace-normal break-words">{c.render ? c.render(r, n) : r[c.key]}</span> : c.render, mobileWrap: true,
          mobile: i === 0 ? "title" : c === angka ? "amount" : "field" }))} />
    );
  }
  const pad = dense ? "py-0.5" : "py-1.5";
  return (
    <div className="overflow-x-auto" data-testid={testId}>
      <table className={`kn-tabel-polos w-full ${dense ? "text-fs-12" : "text-fs-13"}`}>
        <thead>
          <tr className="border-b border-kn-divider">
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`py-1 pr-2 text-fs-12 font-semibold text-kn-text-2 ${ALIGN[c.align] || "text-left"}`}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, idx) => (
            <tr key={r.id || r.line_id || r.product_id || idx} className="border-b border-kn-divider align-top last:border-0" data-testid={`${testId}-row-${idx}`}>
              {columns.map((c) => (
                <td key={c.key} className={`${pad} pr-2 font-normal text-kn-text ${ALIGN[c.align] || "text-left"}`}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Ringkasan total. `rows` = [{ label, value, strong? }] — baris `strong` memakai nilai 13/600, lainnya 13/400. */
export function PreviewTotals({ rows = [], testId = "doc-preview-totals" }) {
  const shown = rows.filter((r) => r && r.value !== "" && r.value !== null && r.value !== undefined);
  if (!shown.length) return null;
  return (
    <dl className="ml-auto grid w-full max-w-xs gap-1" data-testid={testId}>
      {shown.map((r, idx) => (
        <div key={`${r.label}-${idx}`} className="flex items-baseline justify-between gap-3">
          <dt className="text-fs-12 text-kn-text-2">{r.label}</dt>
          <dd className={`text-fs-13 tabular-nums text-kn-text ${r.strong ? "font-semibold" : "font-normal"}`}>{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Nama barang dengan kodenya di bawahnya (`product_name`, `sku`). */
export const BarangKode = ({ b }) => <span><span className="font-semibold">{b.product_name}</span>{b.sku && <span className="block text-fs-12 text-kn-text-2">{b.sku}</span>}</span>;

/** Nomor pesanan: tombol yang membuka ringkasannya bila pembacanya berizin, selain itu teks biasa. `doc` = { order_id, order_number, entity_id }. */
export function NomorPesanan({ doc, push, canPush }) {
  if (!canPush?.("sales_order") || !doc.order_id) return <span>{doc.order_number}</span>;
  return (
    <button type="button" className="link-button text-left" data-testid="doc-preview-order" title="Lihat ringkasan pesanan"
      onClick={() => push({ docType: "sales_order", docId: doc.order_id, number: doc.order_number, ...(doc.entity_id ? { entityId: doc.entity_id } : {}) })}>{doc.order_number}</button>
  );
}

/** Kabar penting di atas isi pratinjau. `nada`: "danger" | "warning" | "info". */
export const Pita = ({ nada = "info", children }) => <p className={`notice-bar ${nada} !mb-0`}><span>{children}</span></p>;
