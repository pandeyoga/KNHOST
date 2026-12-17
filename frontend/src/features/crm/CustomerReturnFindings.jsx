/** RQC (spec §10.2, RQ-3g) — daftar kecil "Temuan QC retur" di kartu pelanggan: roll yang sesudah diperiksa QC
 *  Rancamalang ternyata kesalahan pelanggan. Hanya catatan; angka uang pelanggan tidak berubah. Kosong / gagal muat →
 *  tidak tampil (kartu pelanggan tetap utuh). */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { formatDate } from "../../utils/formatters";

export default function CustomerReturnFindings({ customerId }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let on = true;
    setRows([]);
    if (!customerId) return undefined;
    (async () => {
      try {
        const res = await axios.get(`${API}/sales-returns-findings`, { params: { customer_id: customerId } });
        const items = res?.data?.items;
        if (on) setRows(Array.isArray(items) ? items : []);
      } catch (_) { /* izin / jaringan: kartu tetap terbaca tanpa daftar ini */ }
    })();
    return () => { on = false; };
  }, [customerId]);
  if (!rows.length) return null;
  return (
    <div className="section-card mb-3" data-testid="customer-return-findings">
      <div className="section-head"><h3>Temuan QC retur</h3></div>
      <div className="section-body overflow-x-auto">
        <table className="data-table" data-testid="customer-return-findings-table">
          <thead><tr><th>Tanggal</th><th>Retur</th><th>Roll</th><th>Catatan QC</th></tr></thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.id} data-testid={`customer-return-finding-${f.id}`}>
                <td className="whitespace-nowrap text-fs-12">{formatDate(f.at)}</td>
                <td className="font-mono text-fs-12">{f.return_number || "—"}</td>
                <td className="font-mono text-fs-12">{f.roll_no || "—"}</td>
                <td className="text-fs-12">{f.note || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
