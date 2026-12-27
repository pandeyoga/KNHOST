/** P03 IMP-26 — transfer untuk memenuhi SO: pilih SO yang punya roll berkomitmen di gudang asal. */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";

export default function TransferSoPicker({ sourceWarehouseId, soId, onSoChange, onAddRolls }) {
  const [options, setOptions] = useState([]);
  const [rolls, setRolls] = useState([]);
  const [sel, setSel] = useState({});

  useEffect(() => {
    if (!sourceWarehouseId) { setOptions([]); return; }
    axios.get(`${API}/transfers/so-options`, { params: { source_warehouse_id: sourceWarehouseId } })
      .then((r) => setOptions(r.data || [])).catch(() => setOptions([]));
  }, [sourceWarehouseId]);
  useEffect(() => {
    setSel({});
    if (!soId || !sourceWarehouseId) { setRolls([]); return; }
    axios.get(`${API}/transfers/so-rolls`, { params: { sales_order_id: soId, source_warehouse_id: sourceWarehouseId } })
      .then((r) => setRolls(r.data || [])).catch(() => setRolls([]));
  }, [soId, sourceWarehouseId]);

  const add = () => {
    const chosen = rolls.filter((r) => sel[r.roll_id]);
    const byProd = {};
    chosen.forEach((r) => {
      const it = byProd[r.product_id] || (byProd[r.product_id] = { product_id: r.product_id, roll_ids: [], rolls: [], qty: 0, unit: r.unit });
      it.roll_ids.push(r.roll_id); it.rolls.push(r); it.qty = Math.round((it.qty + r.length) * 100) / 100;
    });
    onAddRolls(Object.values(byProd));
    setSel({});
  };
  if (!sourceWarehouseId) return null;
  return (
    <div data-testid="transfer-so-picker" className="grid gap-2">
      <label className="block text-fs-13 font-semibold">Untuk memenuhi pesanan, boleh kosong</label>
      <KNSelect data-testid="transfer-so-select" className="field" value={soId} onValueChange={onSoChange} searchable
        options={[{ value: "", label: options.length ? "Tidak untuk pesanan tertentu" : "Tidak ada pesanan dengan roll yang disisihkan di gudang ini" },
          ...options.map((s) => ({ value: s.id, label: `${s.number}, ${s.customer_name || "tanpa nama"} (${s.rolls_here} roll di sini)` }))]} />
      {soId && (
        <>
          <p className="text-fs-13 text-kn-text-2">Roll yang disisihkan untuk pesanan ini ikut pindah dan tetap disisihkan selama perjalanan.</p>
          <ResponsiveTable testId="so-rolls" terpilih={(r) => !!sel[r.roll_id]} rows={rolls} rowKey="roll_id" rowTestId={(r) => `so-roll-${r.roll_no}`} empty="Tidak ada roll pesanan ini di gudang asal."
            columns={[
              { key: "roll_no", header: "Roll", mobile: "title", render: (r) => (
                <label className="inline-flex items-center gap-2"><input type="checkbox" disabled={!!r.in_transfer} checked={!!sel[r.roll_id]}
                  aria-label={`Pilih roll ${r.roll_no}`} onChange={(e) => setSel({ ...sel, [r.roll_id]: e.target.checked })} /><b>{r.roll_no}</b></label>) },
              { key: "sku", header: "Barang", mobile: "subtitle", render: (r) => r.product_name || r.sku },
              { key: "length", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length)} ${r.unit || ""}` },
              { key: "in_transfer", header: "Keterangan", render: (r) => (r.in_transfer ? `Sudah di ${r.in_transfer}` : "") },
            ]} />
          <div><Button kecil testId="transfer-so-add" disabled={!Object.values(sel).some(Boolean)} onClick={add}>Tambahkan roll terpilih</Button></div>
        </>
      )}
    </div>
  );
}
