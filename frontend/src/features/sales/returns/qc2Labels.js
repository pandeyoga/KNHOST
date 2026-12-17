/** RQC (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3, §10.2) — label layar retur alur
 *  pemeriksaan dua tahap (`flow === "qc2"`). Retur lama (tanpa `flow`) tidak memakai satu pun label di sini. */

export const isQc2 = (ret) => ret?.flow === "qc2";

/** Status dokumen `*_settled` qc2 = sisi uang pelanggan selesai; barangnya bisa masih berjalan (`goods_stage`). */
export const UANG_SELESAI_LABEL = "Uang pelanggan selesai";
export const MONEY_SETTLED = ["refund_settled", "credit_settled", "nego_settled", "settled"];

/** Teks tahap barang persis spec §5.3; `{pemegang}` = nama pemegang, `{nama}` = nama gudang. */
export const GOODS_STAGE_LABEL = {
  at_customer: "Masih di pelanggan",
  with_holder: "Dibawa {pemegang}",
  at_warehouse: "Di gudang {nama}",
  in_transit: "Dalam kiriman ke Rancamalang",
  at_qc: "Tiba di Rancamalang — menunggu QC",
  qc_done: "Sudah QC — menunggu nasib barang",
  done: "Tuntas",
  returned_to_customer: "Dikembalikan ke pelanggan",
  not_returning: "Barang tidak kembali (diskon)",
  lost: "Hilang di perjalanan",
};

const GOODS_TONE = {
  at_customer: "pill-muted", with_holder: "pill-warning", at_warehouse: "pill-info", in_transit: "pill-info",
  at_qc: "pill-purple", qc_done: "pill-purple", done: "pill-success", returned_to_customer: "pill-muted",
  not_returning: "pill-muted", lost: "pill-danger",
};
export const goodsStageTone = (stage) => GOODS_TONE[stage] || "pill-muted";

const uniq = (xs) => [...new Set(xs.filter(Boolean))];

/** Nama pemegang / gudang dari `roll_locations` (sebelum pindai `warehouses` terisi nama, daftar gudang jadi cadangan). */
function namesAt(ret, stages, pick, only = () => true) {
  return uniq(Object.values(ret?.roll_locations || {}).filter((l) => stages.includes(l?.stage) && only(l)).map(pick));
}

export function goodsStageText(ret, warehouses = []) {
  if (!isQc2(ret) || !ret.goods_stage) return "";
  const tpl = GOODS_STAGE_LABEL[ret.goods_stage];
  if (!tpl) return ret.goods_stage;
  const gudang = (l) => l?.warehouse_name || (warehouses || []).find((w) => w.id === l?.warehouse_id)?.name || "";
  return tpl
    .replace("{pemegang}", namesAt(ret, ["with_holder"], (l) => l?.holder?.name).join(", ") || "pemegang")
    .replace("{nama}", namesAt(ret, ["received", "arrived"], gudang, (l) => !l?.is_qc_area).join(", ") || "KN");   // gudang QC (Rancamalang) bukan "gudang"
}

/** Teks satu roll (kolom "Lokasi" di detail), urutan sama dengan server (`roll_goods_stage`): hilang/dikembalikan →
 *  lokasi lain → tanpa lokasi: roll diputus "Diskon" = barang tidak kembali, selain itu masih di pelanggan. Roll di area QC
 *  hanya "Di Rancamalang" (hasil QC/nasib per roll ada di panel Nasib barang, bukan di lokasi). */
export function rollLocationText(loc, warehouses = [], ret = null, rollId = "") {
  if (!loc?.stage) {
    return ((ret?.roll_outcomes || {})[rollId] || {}).outcome === "discount"
      ? GOODS_STAGE_LABEL.not_returning : GOODS_STAGE_LABEL.at_customer;
  }
  const wh = loc.warehouse_name || (warehouses || []).find((w) => w.id === loc.warehouse_id)?.name || "";
  switch (loc.stage) {
    case "with_holder": return GOODS_STAGE_LABEL.with_holder.replace("{pemegang}", loc.holder?.name || "pemegang");
    case "received": case "arrived":
      return loc.is_qc_area ? "Di Rancamalang" : GOODS_STAGE_LABEL.at_warehouse.replace("{nama}", wh || "KN");
    case "in_transit": return GOODS_STAGE_LABEL.in_transit;
    case "returned_to_customer": return GOODS_STAGE_LABEL.returned_to_customer;
    case "lost": return GOODS_STAGE_LABEL.lost;
    default: return loc.stage;
  }
}
