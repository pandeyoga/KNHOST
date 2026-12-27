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

export const namaTruk = (t) => [t.armada || t.number, t.armada ? t.number : "", t.tanggal ? formatDateId(t.tanggal, "dd MMM yyyy") : ""].filter(Boolean).join(" · ");
export const trukIni = (st) => (st?.truk || []).find((t) => t.perjalanan_id === st.perjalanan_id) || null;
/** Roll yang ikut bila diberangkatkan sekarang. */
export const rollNaik = (st) => (st?.sumber === "belum_dipilih" ? [] : st?.rolls || []);
export const idRollNaik = (st) => rollNaik(st).map((r) => r.id);
export const panjangRoll = (rolls) => {
  const per = {};
  (rolls || []).forEach((r) => { per[r.satuan || ""] = (per[r.satuan || ""] || 0) + Number(r.panjang || 0); });
  return Object.entries(per).map(([u, n]) => `${formatQty(Math.round(n * 100) / 100)} ${u}`.trim()).join(" + ");
};

/** Kenapa truk ini belum bisa diberangkatkan dari sisi daftar rollnya; "" = boleh dicoba. Urutannya sama dengan server. */
export function sebabMuatan(st) {
  if (!st) return "";
  if (st.perlu_truk) return "Kiriman ini belum masuk perjalanan. Susun perjalanannya dulu.";
  if (st.pilih_truk) return "Kiriman ini dibagi ke beberapa truk. Pilih truknya dulu.";
  if (st.sj_terbit?.length) return `Surat jalan ${st.sj_terbit.join(", ")} untuk truk ini sudah terbit.`;
  if (st.sumber === "belum_dipilih") return "Pilih dulu roll yang naik truk ini.";
  if (st.potongan_belum_diterima?.length) return `Contoh ${st.potongan_belum_diterima.join(", ")} belum diterima Admin Cutting. Serahkan dulu di Pesanan Sample, Meja Cutting.`;
  return "";
}

/** Truk satu tugas yang belum terbit surat jalannya; [] bila barangnya belum masuk perjalanan mana pun. */
export const trukTugas = (t) => (t?.truk || []).filter((x) => !x.terbit);
export const bolehSusunTruk = (user) => can(user?.permissions, "logistics", "manage");
export const bolehPilihRoll = (user) => can(user?.permissions, "wms", "update");
