/** RQC (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3, §10.2) — label layar retur alur
 *  pemeriksaan dua tahap (`flow === "qc2"`). Retur lama (tanpa `flow`) tidak memakai satu pun label di sini. */

export const isQc2 = (ret) => ret?.flow === "qc2";

/** Status dokumen `*_settled` qc2 = sisi uang pelanggan selesai; barangnya bisa masih berjalan (`goods_stage`). */
export const UANG_SELESAI_LABEL = "Uang pelanggan selesai";
export const MONEY_SETTLED = ["refund_settled", "credit_settled", "nego_settled", "settled"];

/** Barang belum sampai di gudang KN mana pun (= `BELUM_TIBA` di backend `return_qc2_desk.py`). Uangnya bisa sudah selesai. */
const BELUM_TIBA = ["at_customer", "with_holder"];
const BARANG_BERAKHIR = ["returned_to_customer", "not_returning", "lost"];
export const BELUM_KEMBALI_LABEL = "Barang belum kembali";
export const barangBelumKembali = (ret) => isQc2(ret) && BELUM_TIBA.includes(ret.goods_stage)
  && !["draft", "pending_approval", "rejected", "cancelled"].includes(ret.status);
/** Label status retur dua tahap yang uangnya sudah selesai; kosong = pakai label status biasa. Barang yang belum tiba tidak
 *  pernah terbaca "Selesai". */
export const labelUangSelesai = (ret) => (!isQc2(ret) || !MONEY_SETTLED.includes(ret.status) ? ""
  : barangBelumKembali(ret) ? BELUM_KEMBALI_LABEL : UANG_SELESAI_LABEL);

/** Tahap barang untuk peta langkah: tiap langkah selesai menurut barangnya sendiri, bukan menurut status uang. */
export function langkahBarang(ret) {
  const tahap = ret?.goods_stage || "at_customer";
  const akhir = BARANG_BERAKHIR.includes(tahap);
  const n = Object.values(ret?.goods_counts || {}).reduce((a, x) => a + (Number(x) || 0), 0);
  const sudahQc = ["qc_done", "done"].reduce((a, k) => a + (Number(ret?.goods_counts?.[k]) || 0), 0);
  return {
    tahap, n, sudahQc,
    tiba: akhir || !BELUM_TIBA.includes(tahap),
    qc: akhir || ["qc_done", "done"].includes(tahap),
    nasib: akhir || tahap === "done",
  };
}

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

/** Tanda hangtag/label satu roll — satu kalimat di dialog Setujui dan rincian; kosong = lengkap. */
export const tandaHangtag = (d) => (d?.hangtag_missing && d?.label_missing ? "Hangtag atau label hilang/rusak"
  : d?.hangtag_missing ? "Hangtag hilang" : d?.label_missing ? "Label hilang/rusak" : "");

// ─── RQC-T13 — kiriman ke Rancamalang, nasib barang, klaim pemasok (spec §5.5(4)-(7), §10.2, §12) ─────────────────────
/** Rupiah utuh untuk kalimat konfirmasi (tanpa spasi tak-pecah, supaya teks persis dan bisa diuji). */
export const rp = (n) => `Rp ${new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 }).format(Number(n) || 0)}`;

export const MANIFEST_STATUS_LABEL = { draft: "Draf", dispatched: "Berangkat", partially_arrived: "Tiba sebagian",
  arrived: "Tiba", cancelled: "Dibatalkan" };
export const MANIFEST_STATUS_TONE = { draft: "pill-muted", dispatched: "pill-info", partially_arrived: "pill-warning",
  arrived: "pill-success", cancelled: "pill-danger" };
export const MANIFEST_MODES = { own_fleet: "Armada KN", third_party: "Ekspedisi pihak ketiga" };

/** Padanan `FATES`/`CAUSES`/`CUT_TREATMENTS` di `backend/services/return_qc2_bandung.py`. */
export const FATE_LABEL = { stok: "Masuk stok", potong: "Potong bagian cacat", buang: "Dibuang" };
export const CAUSE_LABEL = { pemasok: "Cacat dari pemasok", makloon: "Cacat dari makloon", pelanggan: "Kesalahan pelanggan",
  pengiriman: "Rusak di pengiriman", tidak_cacat: "Tidak cacat", tidak_diketahui: "Belum diketahui" };
export const CUT_TREATMENT_LABEL = { bs: "Potongan jadi BS", dispose: "Potongan dibuang" };
export const MIN_FINDING = 5;
/** Kalimat galat isian nasib — sama dengan server (`PESAN_RENTANG`, `PESAN_BATAS`, `PESAN_TEMUAN`). */
export const PESAN_RENTANG = "Usulan Potong bagian cacat butuh rentang cacat dari–sampai (yard).";
export const PESAN_TEMUAN = "Penyebab Kesalahan pelanggan wajib disertai catatan temuan (minimal 5 huruf) — dicatat di kartu pelanggan.";
export const pesanBatas = (maks) => `Rentang cacat harus 0 ≤ dari < sampai ≤ panjang aktual (${Number(maks) || 0}).`;

export const CLAIM_STATUS_LABEL = { draf: "Draf", diperiksa: "Diperiksa", diteruskan: "Diteruskan", dibatalkan: "Dibatalkan" };
export const CLAIM_PARTY_LABEL = { pemasok: "Pemasok", makloon: "Makloon", belum_diketahui: "Belum diketahui" };
