/**
 * kartuStok (STOK-1) — nama tujuh kartu stok dan kalimatnya, satu untuk komputer dan HP. Angkanya dihitung server (`backend/services/stock_figures.py`
 * `BahanStok`); layar tidak menjumlah stok.
 */
import { formatQty } from "../../utils/formatters";

export const KARTU = [
  { key: "tersedia", label: "Tersedia", tone: "success", icon: "check", arti: "Bisa dipesan sekarang tanpa memilih roll" },
  { key: "dipesan", label: "Dipesan", tone: "info", icon: "dot", arti: "Untuk pesanan yang sudah jalan" },
  { key: "keep", label: "Keep", tone: "warning", icon: "clock", arti: "Ditahan untuk pesanan yang belum jalan" },
  { key: "disisihkan", label: "Disisihkan", tone: "neutral", icon: "tag", arti: "Untuk satu toko, belum ada pesanannya" },
  { key: "di_jalan", label: "Di jalan", tone: "info", icon: "truck", luar: true, arti: "Sudah berupa roll, belum sampai di gudang tujuannya" },
  { key: "ke_transit", label: "Dibawa ke Transit", pendek: "Ke Transit", tone: "info", icon: "truck", luar: true, arti: "Barang pesanan yang sedang dibawa ke Transit, juga yang sedang kembali" },
  { key: "akan_datang", label: "Akan datang", tone: "neutral", icon: "clock", luar: true, arti: "Belum berupa roll: PO, barang PT lain yang disetujui, hasil makloon, dan retur" },
];
export const BELUM_BISA = { key: "belum_bisa", label: "Belum bisa dipakai", tone: "danger", icon: "alert" };
/** Keadaan yang rollnya nyata, jadi bisa disaring di daftar roll. */
export const KEADAAN_ROLL = [...KARTU.filter((k) => k.key !== "akan_datang"), BELUM_BISA];

/** "12 roll", "kira-kira 20 roll"; tanpa jumlah roll di dokumennya = "". */
export function banyakRoll(isi) {
  if (!isi || isi.rolls === null || isi.rolls === undefined) return "";
  return `${isi.kira ? "kira-kira " : ""}${formatQty(isi.rolls)} roll`;
}

/** "1.000 yard" · "3.150 yard, 300 kg". Satuan berbeda tidak pernah dijumlahkan. */
export function banyakPanjang(isi, satuan = "") {
  if (!isi) return "";
  if (isi.per_satuan) {
    const ada = Object.entries(isi.per_satuan).filter(([, q]) => Math.abs(Number(q) || 0) > 0.004).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    return ada.map(([u, q]) => `${formatQty(q)} ${u}`).join(", ");
  }
  return `${formatQty(isi.qty || 0)} ${satuan}`.trim();
}

export const berisi = (isi) => Boolean(isi) && (Number(isi.rolls) !== 0 || Math.abs(Number(isi.qty) || 0) > 0.004 || Boolean(banyakPanjang({ per_satuan: isi.per_satuan || {} })));

/** Yang ada di gudang tetapi tidak di kartu mana pun: `{ rolls, teks }`, mis. "3 sedang diperiksa, 1 mutunya di bawah kodenya". `sebab` = kelanjutan
 *  kalimat "belum bisa dipakai"; kosong bagi yang tidak melihat mutu (`stock_figures.tanpa_sebab`). */
export function sisaStok(sisa, satuan = "") {
  const daftar = Object.values(sisa || {}).filter((s) => berisi(s));
  const teks = daftar.filter((s) => Number(s.rolls) > 0).map((s) => `${formatQty(s.rolls)} ${s.label}`).join(", ");
  return {
    rolls: daftar.reduce((n, s) => n + (Number(s.rolls) || 0), 0),
    teks, sebab: teks && !sisa.lain ? `: ${teks}` : "",
    // dicadangkan menurut jumlah, rollnya belum dipilih: panjangnya sudah keluar dari Tersedia, rollnya belum bisa disebut
    tanpaRoll: daftar.filter((s) => !Number(s.rolls)).map((s) => `${banyakPanjang(s, satuan)} ${s.label}`).join(", "),
  };
}

/** "75 + 28 + 12 + 2 + 4 = 121 roll" */
export function jumlahDiGudang(data) {
  const bagian = [...KARTU.filter((k) => !k.luar).map((k) => Number(data?.kartu?.[k.key]?.rolls) || 0), sisaStok(data?.sisa).rolls];
  return `${bagian.filter((n, i) => n > 0 || i === 0).map((n) => formatQty(n)).join(" + ")} = ${formatQty(data?.di_gudang?.rolls || 0)} roll`;
}

/** Yang membeli barang menjawab "perlu pesan lagi?", jadi Siap dijanjikan ditulis lebih dulu daripada Tersedia. Ditentukan izinnya. */
export function janjiDulu(perms, can) {
  return can(perms, "purchase_requisition", "create") && !can(perms, "order", "create") && !can(perms, "inventory", "update");
}

const LEPAS = "gudangnya belum ditentukan";
/** Yang ditulis kecil di bawah Siap dijanjikan: pesanan yang menunggu. Disaring per gudang, yang gudangnya belum ditentukan tidak ikut dikurangkan di
 *  gudang itu, jadi disebut sendiri supaya angka 0 tidak terbaca "tidak ada yang menunggu". */
export function kakiSiap(siap, satuan) {
  const sebut = (isi, kata) => isi?.qty > 0 && `${banyakRoll(isi) || banyakPanjang(isi, satuan)} ${kata}`;
  const lepas = siap?.tanpa_gudang;
  return [sebut(siap?.menunggu, "ditunggu pesanan"), sebut(lepas?.menunggu, `ditunggu pesanan, ${LEPAS}`), sebut(lepas?.akan_datang, `akan datang, ${LEPAS}`)].filter(Boolean);
}

/** Barang yang rollnya bernomor persis yang diketik (`roll` di jawaban papan): barisnya, siap dibuka beserta nomor rollnya. */
export function barangDariRoll(jawaban, cari) {
  const roll = jawaban?.roll;
  if (!roll || roll.roll_no.toLowerCase() !== cari.trim().toLowerCase()) return null;
  const barang = (jawaban.items || []).find((x) => x.product_id === roll.product_id);
  return barang ? { ...barang, cariRoll: roll.roll_no } : null;
}
