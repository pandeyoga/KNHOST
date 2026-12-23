import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { useEntityScope } from "../../context/EntityScopeContext";
import { apiErrorText } from "../../utils/apiError";
import { entityShortById } from "../../utils/entityLabel";
import { formatDate } from "../../utils/formatters";
import { LABEL_JENIS_PEMEGANG } from "./customerReassign";

/**
 * OwnerHistoryList — riwayat pemegang toko (PLB-T7, spec §6.6): `GET /customers/{id}/owner-history`.
 * Kolom: Periode (`valid_from`–`valid_to` atau "sekarang"), Sales, PT, Jenis, Alasan, Oleh. Baris terbaru di atas.
 * Pemanggil memasang ulang (`key`) bila pemegang berubah. `rows` (opsional) = data sudah ada, tanpa memuat.
 */
export default function OwnerHistoryList({ customerId, rows: rowsAwal, testId = "owner-history" }) {
  const { entities } = useEntityScope();
  const [rows, setRows] = useState(rowsAwal || []);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (rowsAwal || !customerId) return undefined;
    let aktif = true;
    axios.get(`${API}/customers/${customerId}/owner-history`)
      .then((r) => {
        const d = r?.data;
        if (aktif) setRows(Array.isArray(d) ? d : Array.isArray(d?.items) ? d.items : []);
      })
      .catch((e) => { if (aktif) setErr(apiErrorText(e, "Riwayat pemegang belum bisa dimuat.")); });
    return () => { aktif = false; };
  }, [customerId, rowsAwal]);

  const periode = (r) => `${formatDate(r.valid_from)} – ${r.valid_to ? formatDate(r.valid_to) : "sekarang"}`;
  return (
    <div className="section-card" data-testid={testId}>
      <div className="section-head"><h3 className="text-fs-13 font-semibold">Riwayat pemegang</h3></div>
      {err && <p role="alert" className="section-body text-fs-12 text-kn-danger-text" data-testid={`${testId}-error`}>{err}</p>}
      {!err && rows.length === 0 && <p className="section-body text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>Belum ada riwayat.</p>}
      {rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="data-table w-full text-fs-12">
            <thead><tr><th>Periode</th><th>Sales</th><th>PT</th><th>Jenis</th><th>Alasan</th><th>Oleh</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.id || i} data-testid={`${testId}-row`}>
                  <td>{periode(r)}</td>
                  <td>{r.sales_name || "—"}</td>
                  <td>{entityShortById(entities, r.entity_id, "—")}</td>
                  <td>{LABEL_JENIS_PEMEGANG[r.kind] || r.kind || "—"}</td>
                  <td>{r.reason || "—"}</td>
                  <td>{r.by_name || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
