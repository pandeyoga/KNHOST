/** Riwayat perubahan satu pemetaan akun (`GET /gl/account-mappings/history`). */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import DetailPopup from "../../../components/DetailPopup";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatDateTime } from "../../../utils/formatters";

export function MappingHistory({ mkey, label, entityId, onClose }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    axios.get(`${API}/gl/account-mappings/history`, { params: { key: mkey, ...(entityId ? { entity_id: entityId } : { entity_id: "" }) } })
      .then((r) => setRows(r.data || [])).catch((e) => { setError(e); setRows([]); });
  }, [mkey, entityId]);
  const akun = (c) => c || "Belum dipilih";
  return (
    <DetailPopup open onClose={onClose} title="Riwayat perubahan akun" subtitle={label} testId="glmap-history-modal" maxWidth="max-w-3xl">
      <ResponsiveTable testId="glmap-history" rows={rows || []} loading={rows === null} error={error} what="perubahan" columns={[
        { key: "at", header: "Waktu", mobile: "subtitle", render: (h) => formatDateTime(h.at) },
        { key: "by", header: "Oleh", mobile: "field" },
        { key: "kode", header: "Perubahan", mobile: "title", render: (h) => `${akun(h.from_code)} menjadi ${akun(h.to_code)}${h.action === "reset" ? ", dikembalikan" : ""}` },
        { key: "scope_type", header: "Berlaku untuk", mobile: "field", render: (h) => (h.scope_type === "entity" ? "PT ini" : "Semua PT") },
        { key: "reason", header: "Alasan", wrap: true, mobile: "field" },
      ]} empty={<span data-testid="glmap-history-empty">Belum pernah diubah.</span>} />
    </DetailPopup>
  );
}
