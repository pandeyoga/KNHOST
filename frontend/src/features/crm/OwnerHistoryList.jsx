import { useEffect, useState } from "react";
import EmptyState from "../../components/EmptyState";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { useEntityScope } from "../../context/EntityScopeContext";
import { apiErrorText } from "../../utils/apiError";
import { entityShortById } from "../../utils/entityLabel";
import { formatDate } from "../../utils/formatters";
import { LABEL_JENIS_PEMEGANG } from "./customerReassign";

/**
 * OwnerHistoryList — riwayat pemegang toko (PLB-T7, spec §6.6): `GET /customers/{id}/owner-history`.
 * Kolom: Periode (`valid_from` sampai `valid_to` atau "sekarang"), Sales, PT, Jenis, Alasan, Oleh. Baris terbaru di atas.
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

  const periode = (r) => `${formatDate(r.valid_from)} sampai ${r.valid_to ? formatDate(r.valid_to) : "sekarang"}`;
  return (
    <Kotak testId={testId} judul="Riwayat pemegang" className="mt-3" tepi>
      <ResponsiveTable testId={`${testId}-tabel`} rows={rows} rowKey={(r, i) => r.id || i} rowTestId={() => `${testId}-row`} what="riwayat" error={err || null}
        empty={<EmptyState title="Belum ada riwayat" testId={`${testId}-empty`} />}
        columns={[
          { key: "periode", header: "Periode", mobile: "subtitle", render: periode },
          { key: "sales", header: "Sales", mobile: "title", render: (r) => r.sales_name },
          { key: "pt", header: "PT", mobile: "badge", render: (r) => entityShortById(entities, r.entity_id, "—") },
          { key: "jenis", header: "Jenis", render: (r) => LABEL_JENIS_PEMEGANG[r.kind] || r.kind },
          { key: "alasan", header: "Alasan", wrap: true, mobileWrap: true, render: (r) => r.reason },
          { key: "oleh", header: "Oleh", render: (r) => r.by_name },
        ]} />
    </Kotak>
  );
}
