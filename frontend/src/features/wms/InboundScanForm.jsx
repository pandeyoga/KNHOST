// Form input Goods-Receipt scan (grid field) untuk InboundScanInterface, dipisah
// agar file utama di bawah batas guardrail. State tetap dikelola parent via props.
//
// FASE F-1 — kotak "Actual Qty" digantikan `ReceiveUomPanel`: operator memilih satuan
// (satuan KN atau **satuan supplier**) lalu mengetik qty apa adanya dari surat jalan;
// konversi + jejaknya dihitung server.
import KNSelect from "../../components/KNSelect";
import ReceiveUomPanel from "./inbound/ReceiveUomPanel";
import useDomainEnums from "../../hooks/useDomainEnums";
import BinSelect from "../../components/BinSelect";

export default function InboundScanForm({ scanData, setScanData, uom, warehouseId }) {
  const { options } = useDomainEnums();   // GRN Fase 0.4 — grade dari SSOT (A, A1, A2, B, BS)
  return (
    <div className="space-y-2">
      {/* FASE F-1 — Qty & satuan (boleh satuan supplier) + pratinjau konversi */}
      <ReceiveUomPanel
        uom={uom}
        docUom={scanData.doc_uom}
        docQty={scanData.doc_qty}
        onUomChange={(v) => setScanData({ ...scanData, doc_uom: v })}
        onQtyChange={(v) => setScanData({ ...scanData, doc_qty: v })} />

      <div className="grid grid-cols-3 gap-2">
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Batch</label>
          <input type="text" value={scanData.batch}
            data-testid="scan-batch-input"
            onChange={e => setScanData({ ...scanData, batch: e.target.value })}
            className="field w-full" placeholder="BTK-001" />
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Lot</label>
          <input type="text" value={scanData.lot}
            data-testid="scan-lot-input"
            onChange={e => setScanData({ ...scanData, lot: e.target.value })}
            className="field w-full" placeholder="LOT-001" />
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Dye Lot</label>
          <input type="text" value={scanData.dye_lot}
            data-testid="scan-dye-lot-input"
            onChange={e => setScanData({ ...scanData, dye_lot: e.target.value })}
            className="field w-full" placeholder="DL-RED-01" />
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Grade</label>
          <KNSelect
            data-testid="scan-grade-select"
            className="field w-full"
            value={scanData.grade}
            onValueChange={(v) => setScanData({ ...scanData, grade: v })}
            options={options("grade")}
          />
        </div>
        <div>
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Roll ID</label>
          <input type="text" value={scanData.roll_id}
            data-testid="scan-roll-input"
            onChange={e => setScanData({ ...scanData, roll_id: e.target.value })}
            className="field w-full" placeholder="ROLL-001" />
        </div>
        <div>
          {/* FIX-3a (B3b INP-01) — bin dipilih dari struktur gudang tugas (terikat id), bukan teks bebas. Opsional:
              kosong = roll ditempatkan ke rak sesudah diterima (antrean Penempatan Rak). */}
          <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Bin Location</label>
          <BinSelect data-testid="scan-bin-input" warehouseId={warehouseId} value={scanData.bin_id}
            onChange={(v) => setScanData({ ...scanData, bin_id: v })}
            className="field w-full" />
        </div>
      </div>
    </div>
  );
}
