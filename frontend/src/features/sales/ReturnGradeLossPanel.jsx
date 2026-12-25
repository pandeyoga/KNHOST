import { useEffect, useState } from "react";
import ResponsiveTable from "../../components/ResponsiveTable";
import { TrendingDown } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatQty } from "../../utils/formatters";

const rp = (n) => formatCurrency(n);

// LN-091-T02 — kerugian turun grade, terpisah dari kredit pelanggan (invoice lama tidak berubah).
export default function ReturnGradeLossPanel({ ret }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    axios.get(`${API}/sales-returns/${ret.id}/grade-impairments`).then((r) => setData(r.data)).catch(() => setData(null));
  }, [ret.id, ret.quarantine_released]);
  if (!data?.items?.length || (data.cost_hidden && !data.items.some((x) => x.grade_after))) return null;   // tanpa izin grade: kosong
  const biaya = !data.cost_hidden;   // G6-C — angka kerugian dibatasi nilai buku: hanya untuk pemegang izin harga modal
  return (
    <div className="section-card" data-testid="return-grade-loss-panel">
      <div className="section-header flex items-center justify-between">
        <span className="inline-flex items-center gap-1.5"><TrendingDown size={14} /> {biaya ? "Kerugian turun grade" : "Turun grade"}</span>
        {biaya && <b className="text-kn-danger-text" data-testid="grade-loss-total">{rp(data.total)}</b>}
      </div>
      {biaya && <p className="px-1 text-fs-12 text-kn-text-2">Dicatat sebagai beban kerugian persediaan (5-9500 pada 1-1300), terpisah dari kredit pelanggan. Faktur lama tidak diubah.</p>}
      <ResponsiveTable testId="grade-loss-table" rows={data.items} rowTestId={(x) => `grade-loss-row-${x.roll_id}`} what="roll" columns={[
        { key: "roll", header: "Roll", mobile: "title", render: (x) => x.roll_no || x.roll_id },
        { key: "grade", header: "Grade", mobile: "subtitle", render: (x) => `${x.grade_before} (${x.factor_before}%) menjadi ${x.grade_after} (${x.factor_after}%)` },
        { key: "jumlah", header: "Jumlah", align: "right", render: (x) => `${formatQty(x.qty)} ${x.unit}` },
        biaya && { key: "daftar", header: "Harga daftar", align: "right", render: (x) => rp(x.list_price) },
        biaya && { key: "selisih", header: "Selisih per satuan", align: "right", render: (x) => `${rp(x.unit_loss)}${x.capped_to_book ? ", dibatasi nilai buku" : ""}` },
        biaya && { key: "rugi", header: "Kerugian", align: "right", mobile: "amount", render: (x) => rp(x.amount) },
        biaya && { key: "jurnal", header: "Jurnal", render: (x) => x.je_number },
      ].filter(Boolean)} />
    </div>
  );
}
