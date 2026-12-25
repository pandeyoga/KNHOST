/** RQC (spec §10.2, RQ-3g) — daftar kecil "Temuan QC retur" di kartu pelanggan: roll yang sesudah diperiksa QC
 *  Rancamalang ternyata kesalahan pelanggan. Hanya catatan; angka uang pelanggan tidak berubah. Kosong / gagal muat →
 *  tidak tampil (kartu pelanggan tetap utuh). */
import { useEffect, useState } from "react";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { formatDate } from "../../utils/formatters";

const KOLOM = [
  { key: "at", header: "Tanggal", mobile: "subtitle", render: (f) => formatDate(f.at) },
  { key: "return_number", header: "Retur", mobile: "title" },
  { key: "roll_no", header: "Roll" },
  { key: "note", header: "Catatan QC", wrap: true, mobileWrap: true },
];

export default function CustomerReturnFindings({ customerId }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let on = true;
    setRows([]);
    if (!customerId) { setLoading(false); return undefined; }
    setLoading(true);
    (async () => {
      try {
        const res = await axios.get(`${API}/sales-returns-findings`, { params: { customer_id: customerId } });
        const items = res?.data?.items;
        if (on) setRows(Array.isArray(items) ? items : []);
      } catch (_) { /* izin / jaringan: kartu tetap terbaca tanpa daftar ini */ } finally { if (on) setLoading(false); }
    })();
    return () => { on = false; };
  }, [customerId]);
  // RQC-T14 (INV-UX-01) — kerangka tipis selama memuat, supaya daftar tidak muncul tiba-tiba di kartu.
  if (loading) return <div className="mb-3 h-4 w-40 animate-pulse rounded bg-kn-neutral-soft" data-testid="customer-return-findings-loading" />;
  if (!rows.length) return null;
  return (
    <div className="section-card mb-3" data-testid="customer-return-findings">
      <div className="section-head"><h3>Temuan QC retur</h3></div>
      <ResponsiveTable testId="customer-return-findings-table" columns={KOLOM} rows={rows} rowTestId={(f) => `customer-return-finding-${f.id}`} what="temuan" />
    </div>
  );
}
