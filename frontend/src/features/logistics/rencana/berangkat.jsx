/**
 * Langkah berikutnya satu pengiriman, sama di komputer dan HP. Server yang menentukannya (`p.tombol`): Berangkat, Terbitkan surat jalan (gudang
 * bergerbang), atau Serahkan dengan kode. Di sinilah barang keluar dari stok dan penjualannya dicatat, jadi selalu ditanya sekali.
 *
 *   const l = useLangkah(p, { segar, onChanged });      l.utama(), l.label, l.boleh, l.sebab, l.perluFoto, l.ditahan
 */
import { useState } from "react";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { kodeGalat } from "../../wms/alur/alurKirim";
import { batalkanPerjalanan, berangkatkan, keluarkanMuatan, rollTampil, unggahFoto } from "./rencanaApi";

/** Barang yang belum dimuat, satu baris per barang beserta rollnya. */
export function KurangMuat({ rows = [], testId = "kurang-muat" }) {
  return (
    <span className="grid gap-1.5" data-testid={testId}>
      {rows.map((x, i) => (
        <span key={`${x.order_id || ""}-${x.product_id}-${i}`} className="block text-kn-warning-text">
          <span className="block font-medium">{x.product_name} {formatQty(x.qty)} {x.unit}</span>
          <span className="block text-fs-12">{[x.customer_name, x.rolls?.length ? `roll ${x.rolls.map((r) => r.roll_no + (r.diambil ? "" : " (belum diambil)")).join(", ")}` : "belum ada rollnya"].filter(Boolean).join(", ")}</span>
        </span>))}
    </span>
  );
}

/** Surat jalan satu muatan: `ada` = yang sudah tercatat (dikirim ulang, atau sudah terbit), `siap` = yang baru disiapkan untuk truk ini. Kiriman yang
 *  sebagian gagal diantar dan sebagian baru siap membawa keduanya; `tanda` membedakannya (kosong bila tidak ada yang dikirim ulang). */
export function suratMuatan(m) {
  const ada = m.surat_jalan || [], s = m.surat;
  const siap = s && (!ada.length || !(s.berlaku || s.lama || ada.some((x) => x.shipment_no === s.nomor))) ? s : null;
  const ulang = ada.some((x) => x.dikirim_ulang);
  return { ada, siap, ulang, tanda: (x) => (!ulang ? "" : x.dikirim_ulang ? "Dikirim ulang" : "Barang baru") };
}

/** Yang direncanakan naik truk ini tetapi belum ada di surat jalan mana pun: roll yang sudah dipilih untuk surat jalan barunya bukan "belum dimuat". */
export function belumDimuat(m) {
  const { siap } = suratMuatan(m);
  const naik = siap ? (m.rolls || []).filter((r) => r.dimuat) : [];
  return (m.kurang || []).flatMap((x) => {
    const punya = naik.filter((r) => r.product_id === x.product_id);
    if (!punya.length) return [x];
    const rolls = (x.rolls || []).filter((r) => !punya.some((y) => y.roll_no === r.roll_no));
    const samaSatuan = punya.every((r) => r.satuan === x.unit);
    const qty = samaSatuan ? Math.round((x.qty - punya.reduce((n, r) => n + r.panjang, 0)) * 100) / 100 : x.qty;
    return (samaSatuan ? qty > 0.01 : rolls.length > 0) ? [{ ...x, qty, rolls }] : [];
  });
}

const isiMuatan = (m) => {
  const { ada, siap } = suratMuatan(m);
  const tercatat = ada.reduce((n, s) => n + (Number(s.qty_rolls) || 0), 0);
  return { surat: new Set(ada.map((s) => s.shipment_no)).size + (siap ? 1 : 0) || 1, roll: tercatat + (siap?.roll || 0) || m.surat?.roll || m.rolls?.length || 0 };
};
export const isiPengiriman = (p) => {
  const isi = p.muatan.map(isiMuatan), n = (k) => isi.reduce((t, x) => t + x[k], 0);
  return [n("surat") && `${n("surat")} surat jalan`, n("roll") && `${formatQty(n("roll"))} roll`].filter(Boolean).join(", ");
};
/** Yang terjadi pada stok dan buku saat truk ini berangkat: barang yang dikirim ulang sudah tercatat keluar sejak pengiriman pertamanya. */
export function kalimatCatat(p) {
  const s = p.muatan.map(suratMuatan);
  if (!s.some((x) => x.siap && !x.siap.berlaku)) return "Surat jalannya sudah berlaku.";
  return s.some((x) => x.ulang) ? "Barang yang baru keluar dari stok dan penjualannya dicatat hari ini. Yang dikirim ulang sudah tercatat." : "Barangnya keluar dari stok dan penjualannya dicatat hari ini.";
}

/** Muatannya kurang → daftarnya ditampilkan dulu; dibatalkan petugas → null. */
async function denganTanya(id, tahap, rollIds) {
  try { return await berangkatkan(id, { tahap, rollIds }); } catch (e) {
    if (kodeGalat(e) !== "KURANG_MUAT") throw e;
    const jadi = await askConfirm({ title: "Berangkat dengan muatan kurang?", confirmLabel: "Tetap berangkat", cancelLabel: "Muat dulu", testId: "kurang-muat-tanya",
      message: <span className="grid gap-2"><span>Barang ini belum dimuat. Bila tetap berangkat, sisanya kembali ke Siap dimuat.</span><KurangMuat rows={e.response.data.detail.kurang} testId="kurang-muat-daftar" /></span> });
    return jadi ? berangkatkan(id, { tahap, setujuKurang: true, rollIds }) : null;
  }
}

export default function useLangkah(p, { segar, onChanged } = {}) {
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const [tertahan, setDitahan] = useState([]);      // [{ muatan_id, order_number, sebab }] sesudah server menolak berangkat
  const jalankan = async (nama, kerja, kabar) => {
    setSibuk(nama); setGalat("");
    try {
      const r = await kerja();
      if (r !== null) { setDitahan([]); if (kabar) notifySuccess(kabar); }
      await segar?.(); onChanged?.(); setSibuk("");
      return r;
    } catch (e) {
      const kena = kodeGalat(e) === "KIRIMAN_DITAHAN" ? e.response.data.detail.muatan || [] : [];
      setDitahan(kena);
      setGalat(kena.length ? "" : apiErrorText(e, "Belum berhasil. Coba lagi."));      // tiap kiriman yang ditahan sudah menyebut sebab dan jalan keluarnya
      await segar?.(); setSibuk("");
      return null;
    }
  };
  // cek yang sudah diselesaikan atau dibatalkan tidak lagi menahan
  const ditahan = tertahan.filter((x) => x.kode !== "CEK_BERJALAN" || p?.muatan?.find((m) => m.id === x.muatan_id)?.cek);
  const t = p?.tombol || {};
  const lanjut = Boolean(p && (p.terhenti || p.belum_tuntas));
  const aksi = t.aksi || (lanjut ? "berangkat" : "");
  const ekspedisi = p?.mode === "expedition";
  const perluFoto = Boolean(p) && !lanjut && aksi === "berangkat" && p.mode === "own_fleet" && p.muatan.length > 0 && !(p.photos || []).length;
  const utama = async () => {
    if (!lanjut) {
      const isi = isiPengiriman(p);
      const surat = aksi === "surat_jalan";
      const tanya = surat ? { title: "Terbitkan surat jalannya?", message: `${isi}. ${kalimatCatat(p)} Sesudah ini barangnya boleh lewat gerbang dan naik truk.`, confirmLabel: "Terbitkan" }
        : { title: ekspedisi ? "Sudah diserahkan ke kurir?" : "Truknya berangkat sekarang?", confirmLabel: ekspedisi ? "Sudah diserahkan" : "Berangkat",
          message: !p.muatan.length ? "Truk ini hanya menjemput barang retur." : `${isi}. ${kalimatCatat(p)}` };
      if (!(await askConfirm({ ...tanya, testId: "langkah-tanya" }))) return null;
    }
    return jalankan("utama", () => denganTanya(p.id, aksi, lanjut ? undefined : rollTampil(p)), aksi === "surat_jalan" ? "Surat jalan terbit. Barangnya boleh lewat gerbang." : ekspedisi ? `${p.number} diserahkan ke kurir.` : `${p.number} berangkat.`);
  };
  const keluarkan = async (m) => {
    const alasan = await askReason({ title: `Keluarkan ${m.order_number} dari pengiriman ini?`, message: `Barangnya kembali Siap dimuat${m.surat?.nomor && !m.surat.lama ? `, dan nomor surat ${m.surat.nomor} ditandai batal` : ""}.`, reasonLabel: "Kenapa dikeluarkan?", confirmLabel: "Keluarkan" });
    if (alasan) await jalankan("keluar", () => keluarkanMuatan(p.id, m.id, alasan), `${m.order_number} dikeluarkan.`);
  };
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan pengiriman ${p.number}?`, message: p.muatan.length ? `Semua barangnya kembali Siap dimuat${p.muatan.some((m) => m.surat && !m.surat.lama) ? ", dan nomor suratnya ditandai batal" : ""}.${p.muatan.some((m) => m.surat?.lama) ? " Surat jalan lama tetap berlaku." : ""}` : "Barang returnya tidak jadi dijemput truk ini.", confirmLabel: "Batalkan pengiriman", danger: true });
    if (alasan) await jalankan("batal", () => batalkanPerjalanan(p.id, alasan), `Pengiriman ${p.number} dibatalkan.`);
  };
  const foto = (f) => jalankan("foto", () => unggahFoto(p.id, f), "Foto muat tersimpan.");
  return { sibuk, galat, setGalat, ditahan, aksi, lanjut, label: lanjut ? "Lanjutkan" : t.label || "", boleh: lanjut || t.boleh !== false, sebab: lanjut ? "Pencatatannya terhenti di tengah. Tekan Lanjutkan untuk menyelesaikannya." : t.sebab || "",
    perluFoto, utama, keluarkan, batal, foto, jalankan };
}
