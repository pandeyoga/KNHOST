/** RQC (spec §5.3, §10.2) — pil tahap barang + daftar lokasi & pemegang per roll untuk retur qc2. Tidak menggambar
 *  apa pun untuk retur lama. */
import { goodsStageText, goodsStageTone, isQc2, rollLocationText } from "./qc2Labels";

export function Qc2GoodsStagePill({ ret, warehouses }) {
  if (!isQc2(ret) || !ret.goods_stage) return null;
  return (
    <span className={`status-pill ${goodsStageTone(ret.goods_stage)}`} data-testid="return-goods-stage-pill"
      title="Posisi barang retur (terpisah dari status uang pelanggan)">
      {goodsStageText(ret, warehouses)}
    </span>
  );
}

/** Lokasi per roll — nomor roll dari `items[].roll_nos`, lokasi & pemegang dari `roll_locations`. */
export function Qc2RollLocations({ ret, warehouses }) {
  if (!isQc2(ret)) return null;
  const locs = ret.roll_locations || {};
  const rows = (ret.items || []).flatMap((it) => (it.roll_ids || []).map((rid) => ({
    rid, no: (it.roll_nos || {})[rid] || rid, loc: locs[rid] })));
  if (!rows.length) return null;
  return (
    <div className="section-notes" data-testid="return-roll-locations">
      <p className="mb-1 font-semibold">Lokasi barang per roll</p>
      <ul className="space-y-0.5">
        {rows.map((r) => (
          <li key={r.rid} className="flex justify-between gap-3" data-testid={`return-roll-location-${r.no}`}>
            <span className="font-mono">{r.no}</span>
            <span>{rollLocationText(r.loc, warehouses, ret, r.rid)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
