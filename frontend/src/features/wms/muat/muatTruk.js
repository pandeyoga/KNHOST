/**
 * muatTruk — satu truk, satu daftar roll (PP-03). Semua layar yang memberangkatkan barang memakai daftar dari server yang sama
 * (`GET …/loading-check`), mengubahnya lewat satu alamat, dan mengirim roll yang tampil di layarnya.
 */
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import { formatDateId } from "../../../components/KNDatePicker";
import { formatQty } from "../../../utils/formatters";

/** Lingkup satu truk untuk server: gudang, kiriman (kosong bila pesanannya satu kiriman), perjalanan (kosong bila belum dipilih). */
export const lingkupMuat = (gudang, kiriman = "", perjalanan = "") => ({ ...(gudang ? { warehouse_id: gudang } : {}), ...(kiriman ? { rencana_id: kiriman } : {}), ...(perjalanan ? { perjalanan_id: perjalanan } : {}) });
const alamat = (orderId) => `${API}/outbound/so/${orderId}/loading-check`;
export const lihatMuat = (orderId, lingkup) => axios.get(alamat(orderId), { params: lingkup }).then((r) => r.data);
/** `isi` = { tambah, lepas, kosongkan, semua, cara }. Jawabannya memuat daftar terbaru (`muatan`) dan yang ditolak beserta sebabnya. */
export const kirimanUbahMuat = (orderId, lingkup, isi) => ({ url: `${alamat(orderId)}/rolls`, data: { ...lingkup, ...isi } });
export const ubahMuat = (orderId, lingkup, isi) => { const k = kirimanUbahMuat(orderId, lingkup, isi); return axios.post(k.url, k.data).then((r) => r.data); };
/** Tombol Kirim: satu permintaan untuk truknya (bila belum ada), daftar rollnya, dan surat jalannya. */
export const alamatKirim = (orderId) => `${API}/outbound/so/${orderId}/dispatch-batch`;
/** Izin mengirim tanpa cek muat, hanya untuk roll yang disebut (`wms.approve`). Dipakai layar Kirim di komputer dan HP, dan tombol Beri izin di lonceng. */
export const izinkanMuat = (orderId, lingkup, rolls, reason) => axios.post(`${alamat(orderId)}/override`, { reason, ...lingkup, roll_ids: rolls.map((r) => r.id) }).then((r) => r.data);
export const mintaIzinMuat = (orderId, isi) => axios.post(`${alamat(orderId)}/minta-izin`, isi).then((r) => r.data);
export const kabariLogistik = (orderId, lingkup) => axios.post(`${API}/outbound/so/${orderId}/kabari-logistik`, { warehouse_id: lingkup.warehouse_id || "", rencana_id: lingkup.rencana_id || "" }).then((r) => r.data);

export const namaTruk = (t) => [t.armada || t.number, t.armada ? t.number : "", t.tanggal ? formatDateId(t.tanggal, "dd MMM yyyy") : ""].filter(Boolean).join(" · ");
export const trukIni = (st) => (st?.truk || []).find((t) => t.perjalanan_id === st.perjalanan_id) || null;
/** Truk yang masih bisa dimuati dari gudang ini. */
export const trukTerbuka = (st) => (st?.truk || []).filter((t) => !t.terbit);
/** Roll yang ikut bila diberangkatkan sekarang. */
export const rollNaik = (st) => (st?.sumber === "belum_dipilih" ? [] : st?.rolls || []);
export const idRollNaik = (st) => rollNaik(st).map((r) => r.id);
export const panjangRoll = (rolls) => {
  const per = {};
  (rolls || []).forEach((r) => { per[r.satuan || ""] = (per[r.satuan || ""] || 0) + Number(r.panjang || 0); });
  return Object.entries(per).map(([u, n]) => `${formatQty(Math.round(n * 100) / 100)} ${u}`.trim()).join(" + ");
};

/** Roll satu muatan dikelompokkan per barang, urut nomor (tidak melompat saat dicentang): `naik` = Set id yang ikut. */
export function kelompokBarang(st, naik, namaBarang = {}) {
  const per = new Map();
  const semua = [...(st?.rolls || []), ...(st?.calon || [])];
  semua.forEach((r) => { const pid = r.product_id || ""; const k = per.get(pid) || []; k.push({ ...r, naik: naik.has(r.id) }); per.set(pid, k); });
  return [...per].map(([pid, rolls]) => {
    const ikut = rolls.filter((r) => r.naik);
    return { pid, nama: namaBarang[pid] || "Barang", satuan: rolls[0]?.satuan || "", rolls: rolls.sort((a, b) => String(a.roll_no).localeCompare(String(b.roll_no), "id", { numeric: true })),
      jumlah: ikut.length, panjang: Math.round(ikut.reduce((n, r) => n + Number(r.panjang || 0), 0) * 100) / 100, jatah: st?.jatah?.[pid] };
  }).sort((a, b) => a.nama.localeCompare(b.nama, "id"));
}
/** Kalimat di kepala kelompok: yang tercentang, dibandingkan jatah truknya, lalu yang tidak ikut. Mis. "3 roll, 270 meter, sesuai jatah truk ini.
 *  2 roll lain tidak ikut." Panjang roll tidak pernah persis, jadi selisih di bawah satu roll disebut angkanya, bukan "kurang". */
export function jumlahKelompok(k) {
  const lain = k.rolls.length - k.jumlah;
  const jatah = k.jatah == null ? "" : Math.abs(k.jatah - k.panjang) < 0.01 ? ", sesuai jatah truk ini" : `, jatah truk ini ${formatQty(k.jatah)} ${k.satuan}`.trimEnd();
  if (!k.jumlah) return `Belum ada yang dicentang dari ${k.rolls.length} roll${k.jatah == null ? "" : jatah}`;
  const isi = `${`${k.jumlah} roll, ${formatQty(k.panjang)} ${k.satuan}`.trim()}${jatah}`;
  return lain ? `${isi}. ${lain} roll lain tidak ikut.` : isi;
}

/** Tiga pilihan pertama di layar Kirim. Kuncinya = `mode` yang dikirim ke server. */
export const CARA_KIRIM = [{ key: "own_fleet", label: "Truk sendiri" }, { key: "expedition", label: "Ekspedisi" }, { key: "diambil", label: "Diambil pelanggan" }];
/** Pilihan awal menurut kurir yang direncanakan sales. */
export const caraRencana = (susun) => ({ ekspedisi: "expedition", kurir_pelanggan: "diambil" }[susun?.kurir?.jenis] || "own_fleet");

const plat = (v) => String(v || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
const nama = (v) => String(v || "").trim().toLowerCase().replace(/\s+/g, " ");
const sopirSama = (p, i) => (p.driver_user_id && i.driver_user_id ? p.driver_user_id === i.driver_user_id : nama(p.driver_name) === nama(i.driver_name));
/** Perjalanan hari ini dari gudang ini dengan truk yang sama dan belum berangkat → `{ sama, sopirLain }`. `sama` (truk dan sopirnya sama) diikuti
 *  kiriman ini; aturannya sama dengan server (`perjalanan_service.truk_sama`). */
export function perjalananTruk(st, isian) {
  if (isian?.mode !== "own_fleet" || !plat(isian.vehicle_plate)) return {};
  const ada = (st?.susun?.perjalanan || []).filter((p) => plat(p.vehicle_plate) === plat(isian.vehicle_plate));
  const sama = ada.find((p) => sopirSama(p, isian));
  return sama ? { sama } : { sopirLain: ada[0] };
}
/** "Ikut JLN-00316, 1 pesanan sudah di truk ini." */
export const kalimatIkut = (p) => `Ikut ${p.number}, ${[p.pesanan ? `${p.pesanan} pesanan sudah di truk ini` : "", p.pesanan_ini ? "barang lain dari pesanan ini juga di sana" : ""].filter(Boolean).join(", dan ") || "truknya belum berangkat"}.`;

/** Truk yang belum disebut atau belum lengkap; "" = lengkap. `isian` = pilihan di layar untuk kiriman yang belum punya truk. */
export function sebabTruk(st, isian, user) {
  if (st?.pilih_truk) return "Kiriman ini dibagi ke beberapa truk. Pilih truknya dulu.";
  if (!st?.perlu_truk && (!st?.susun || !isian || isian.mode === "diambil")) return "";
  if (!bolehSusunTruk(user)) return st.perlu_truk ? "Menunggu bagian logistik menyusun perjalanannya." : "";
  if (!isian) return "Pilih truknya dulu.";
  if (isian.mode === "diambil") return "";
  if (isian.mode === "expedition") return isian.ekspedisi_id ? "" : "Pilih ekspedisinya dulu.";
  if (!isian.vehicle_id && !String(isian.vehicle_plate || "").trim()) return "Pilih atau ketik truknya dulu.";
  return isian.driver_user_id || String(isian.driver_name || "").trim() ? "" : "Pilih atau ketik nama sopirnya dulu.";
}

/** Kenapa truk ini belum bisa diberangkatkan dari sisi daftar rollnya; "" = boleh dicoba. Urutannya sama dengan server. */
export function sebabMuatan(st, isian, user) {
  if (!st || st.terhenti) return "";
  const truk = sebabTruk(st, isian, user);
  if (truk) return truk;
  if (st.sj_terbit?.length) return `Surat jalan ${st.sj_terbit.join(", ")} untuk truk ini sudah terbit.`;
  if (st.potongan_belum_diterima?.length) return `Contoh ${st.potongan_belum_diterima.join(", ")} belum diterima Admin Cutting. Serahkan dulu di Pesanan Sample, Meja Cutting.`;
  return "";
}

/** Truk satu tugas yang belum terbit surat jalannya; [] bila barangnya belum masuk perjalanan mana pun. */
export const trukTugas = (t) => (t?.truk || []).filter((x) => !x.terbit);
export const bolehSusunTruk = (user) => can(user?.permissions, "logistics", "manage");
export const bolehPilihRoll = (user) => can(user?.permissions, "wms", "update");
