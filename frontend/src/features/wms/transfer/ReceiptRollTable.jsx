/** P03 — tabel roll transfer (status aktual per roll) dan hasil penerimaan terakhir. */
import { STATE_TXT } from "./transferConstants";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";

const TONE = { in_transit: "warning", received: "success", received_damaged: "danger", received_hold: "warning" };

export function ReceiptRollTable({ rows = [], picked, setPicked, editable }) {
  const set = (id, patch) => setPicked({ ...picked, [id]: { ...(picked[id] || {}), ...patch } });
  const bisa = (r) => editable && r.state === "in_transit";
  const adaPilihan = rows.some(bisa);
  return (
    <ResponsiveTable testId="transfer-receipt-table" terpilih={(r) => !!picked[r.roll_id]?.on} rows={rows} rowKey="roll_id" rowTestId={(r) => `receipt-row-${r.roll_no}`} what="roll" cardFields={6}
      columns={[
        { key: "roll_no", header: "Roll", mobile: "title", render: (r) => (
          <label className="inline-flex items-center gap-2">
            {bisa(r) && <input type="checkbox" data-testid={`receipt-pick-${r.roll_no}`} aria-label={`Pilih roll ${r.roll_no}`} checked={!!picked[r.roll_id]?.on}
              onChange={(e) => set(r.roll_id, { on: e.target.checked })} />}
            <b>{r.roll_no}</b></label>) },
        { key: "sku", header: "Barang", mobile: "subtitle", render: (r) => <span title={r.sku}>{r.product_name || r.sku}{r.committed_so ? ", untuk pesanan" : ""}</span> },
        { key: "lot", header: "Lot" },
        { key: "length", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length)} ${r.unit || ""}` },
        { key: "state", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={TONE[r.state] || "neutral"} label={STATE_TXT[r.state] || r.state} testId={`receipt-state-${r.roll_no}`} /> },
        { key: "bin_code", header: "Rak" },
        adaPilihan ? { key: "outcome", header: "Kondisi saat tiba", mobileWrap: true, render: (r) => (bisa(r) && picked[r.roll_id]?.on ? (
          <div className="flex flex-wrap items-center gap-1">
            <KNSelect data-testid={`receipt-outcome-${r.roll_no}`} value={picked[r.roll_id].outcome || "received"} aria-label="Kondisi saat tiba"
              onValueChange={(v) => set(r.roll_id, { outcome: v })} className="field"
              options={[{ value: "received", label: "Baik" }, { value: "damaged", label: "Rusak" }]} />
            {picked[r.roll_id].outcome === "damaged" && <input data-testid={`receipt-note-${r.roll_no}`} value={picked[r.roll_id].note || ""} placeholder="Keterangan rusak"
              aria-label="Keterangan rusak" onChange={(e) => set(r.roll_id, { note: e.target.value })} className="field" />}
          </div>) : "") } : null,
      ].filter(Boolean)} />
  );
}

const RES_TXT = { received: "diterima", damaged: "diterima rusak", hold: "diterima dan ditahan", already: "sudah diterima sebelumnya",
  blocked_rules: "ditolak aturan gudang", wrong_roll: "bukan roll transfer ini", not_in_transit: "tidak sedang di perjalanan" };

export function ReceiptResults({ results = [] }) {
  if (!results.length) return null;
  return (
    <ul data-testid="transfer-receipt-results" className="grid gap-1 text-fs-13">
      {results.map((x, i) => (
        <li key={i} data-testid={`receipt-result-${x.roll_no || x.ref}`} className={["received", "already"].includes(x.result) ? "text-kn-success-text" : "text-kn-danger-text"}>
          <b>{x.roll_no || x.ref}</b> {RES_TXT[x.result] || x.result}{x.bin_code ? ` di rak ${x.bin_code}` : ""}
          {x.placement_error ? `, belum tersimpan di rak: ${x.placement_error}` : ""}
          {x.violations ? `: ${x.violations[0]}` : x.message && !["received"].includes(x.result) ? `: ${x.message}` : ""}
        </li>
      ))}
    </ul>
  );
}
