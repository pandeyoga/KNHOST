/** PreviewTable — contoh baris berkas sebelum diunduh + apa saja yang ikut (saringan, periode, urutan, cakupan PT). */
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatDate, formatDateTime } from "../../utils/formatters";

const fmt = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });

function cell(col, v) {
  if (v === null || v === undefined || v === "") return null;
  if (col.type === "money") return `Rp ${fmt.format(v)}`;
  if (col.type === "number") return fmt.format(v);
  if (col.type === "bool") return v ? "Ya" : "Tidak";
  if (col.type === "datetime") return formatDateTime(v);
  if (col.type === "date") return formatDate(v);
  return String(v);
}

export default function PreviewTable({ data, datasetId = "", scopeText = "", loading = false }) {
  if (!data && !loading) return null;
  const kolom = (data?.columns || []).map((c, i) => ({ key: c.key, header: c.label, align: ["money", "number"].includes(c.type) ? "right" : undefined,
    mobile: i === 0 ? "title" : undefined, render: (r) => cell(c, r[c.key]) }));
  // Server menulis pilihan bawaan dalam tanda kurung ("(semua tanggal)"); yang disebut hanya yang dipilih sendiri.
  const ikut = [["Saringan", data?.filter_text], ["Periode", data?.date_text], ["Urutan", data?.sort_text]].filter(([, t]) => t && !/^\(.*\)$/.test(t)).map(([n, t]) => `${n}: ${t}`);
  return (
    <div data-testid="export-preview">
      {data && (
        <div className="mb-2 text-fs-13 text-kn-text-2">
          <p className="text-kn-text"><span data-testid="export-preview-total"><b>{fmt.format(data.total)}</b> baris akan diunduh</span>, contoh {data.shown} baris di bawah. {data.grain}.</p>
          {ikut.length > 0 && <p data-testid="export-preview-filter">{ikut.join(" · ")}</p>}
          {/* G5-52 — cakupan baris disebut (angka bisa beda dari layar lain yang hanya badan usaha aktif / tanpa pesanan sampel). */}
          {scopeText && <p data-testid="export-preview-scope">Cakupan: {scopeText}{datasetId === "sales_orders" ? ", termasuk pesanan sampel dan batal" : ""}</p>}
        </div>
      )}
      <ResponsiveTable testId="export-preview-table" columns={kolom.length ? kolom : [{ key: "x", header: "Baris contoh" }]} rows={data?.rows || []} rowKey={(_, i) => i}
        rowTestId={(_, i) => `export-preview-row-${i}`} loading={loading && !data} what="baris" empty="Tidak ada data yang cocok dengan periode dan saringan ini." />
    </div>
  );
}
