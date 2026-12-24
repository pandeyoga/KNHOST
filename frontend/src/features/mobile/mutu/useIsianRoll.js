/**
 * useIsianRoll — isian satu roll yang tidak hilang: tiap perubahan ditulis di HP, dan penyimpanannya tidak pernah terhitung dua kali.
 *
 *   const f = useIsianRoll({ user, doc, line, bagian });
 *   f.isi · f.ubah({ grade: "B" }) · f.tambahFoto(berkas[]) · f.hapusFoto(id) · await f.simpan(susunKiriman) → { antre, doc }
 *
 *  · Aplikasi tertutup di tengah jalan → isiannya dibuka lagi (`f.lanjutan`), berikut fotonya.
 *  · Kunci kirimnya ikut disimpan: menekan Simpan lagi sesudah sinyal putus = kiriman yang sama.
 *  · Tanpa sinyal → masuk antrean kirim. Roll yang masih antre lalu diperbaiki: isi barunya menggantikan yang lama.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { API } from "../../../services/apiClient";
import { ambilFoto, buangFoto, titipFoto, titipIsi } from "../../../utils/fotoTitipan";
import { belumPasti } from "../../../utils/intentKeys";
import { enqueue, newKey, offlinePost, pending, removePending, syncQueue } from "../../../utils/offlineQueue";
import { siapkanFoto } from "../../sales/retur/ajukanRetur";
import { antreanRoll, isianAwal, jalurPeriksa } from "./isiRoll";

const baca = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (_) { return null; } };
const tulis = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* HP penuh: isiannya tetap ada di layar */ } };
const tanpaIsi = (isi) => ({ ...isi, foto: isi.foto.map(({ data, ...f }) => f) });

export default function useIsianRoll({ user, doc, line, bagian }) {
  const kunciDraf = `kn_qc_draf:${user?.id || ""}:${line.id}:${bagian}`;
  const [awal] = useState(() => {
    const draf = baca(kunciDraf);
    return draf?.isi ? { isi: draf.isi, lanjutan: true } : { isi: isianAwal(line, bagian, antreanRoll(pending(), doc.id, line.id, bagian)?.data), lanjutan: false };
  });
  const [isi, setIsi] = useState(awal.isi);
  const [lanjutan, setLanjutan] = useState(awal.lanjutan);
  const [fotoHilang, setFotoHilang] = useState(0);
  const kini = useRef(isi); kini.current = isi;

  const ubah = useCallback((p) => {
    const x = kini.current; const baru = { ...x, ...(typeof p === "function" ? p(x) : p) };
    kini.current = baru;
    tulis(kunciDraf, { ...(baca(kunciDraf) || {}), isi: tanpaIsi(baru) });
    setIsi(baru);
  }, [kunciDraf]);

  // Foto dari isian yang dibuka lagi: isinya diambil dari titipan di HP. Yang sudah tidak ada dilepas dari daftarnya.
  useEffect(() => {
    let hidup = true;
    const cari = awal.isi.foto.filter((f) => !f.server && !f.data);
    if (cari.length) {
      Promise.all(cari.map((f) => ambilFoto(f.id))).then((ada) => {
        if (!hidup) return;
        const isiFoto = new Map(ada.filter(Boolean).map((f) => [f.id, f.data]));
        setFotoHilang(cari.length - isiFoto.size);
        setIsi((x) => ({ ...x, foto: x.foto.filter((f) => f.server || f.data || isiFoto.has(f.id)).map((f) => (isiFoto.has(f.id) ? { ...f, data: isiFoto.get(f.id) } : f)) }));
      });
    }
    return () => { hidup = false; };
  }, [awal]);

  const tambahFoto = async (berkas) => {
    for (const b of berkas) {
      const f = await siapkanFoto(b, true);
      await titipFoto(f);
      ubah((x) => ({ foto: [...x.foto, f] }));
    }
  };
  const lepasTitipan = (ids) => { const antre = pending(); buangFoto(ids.filter((id) => !antre.some((it) => (it.data?.photos || []).some((p) => p.id === id)))); };
  const hapusFoto = (id) => { ubah((x) => ({ foto: x.foto.filter((f) => f.id !== id) })); lepasTitipan([id]); };
  /** Lupakan isian yang belum disimpan; kembali ke yang tercatat. */
  const mulaiLagi = () => {
    lepasTitipan(kini.current.foto.filter((f) => !f.server).map((f) => f.id));
    localStorage.removeItem(kunciDraf);
    setIsi(isianAwal(line, bagian, antreanRoll(pending(), doc.id, line.id, bagian)?.data)); setLanjutan(false);
  };

  /** `susun(isi, { foto })` → isi kiriman. Mengembalikan `{ antre, doc }`; galat dilempar dan isiannya tetap tersimpan di HP. */
  const simpan = async (susun) => {
    const punyaFoto = kini.current.foto.length > 0 || (line[bagian === "md_quality" ? "md_photos" : "qc_photos"] || []).length > 0;
    const foto = await Promise.all(kini.current.foto.map(async (f) => (f.server || f.data ? f : (await ambilFoto(f.id)) || f)));
    const kiriman = susun({ ...kini.current, foto }, { foto: punyaFoto });
    const sidik = JSON.stringify({ ...kiriman, photos: (kiriman.photos || []).map((f) => f.id) });
    const draf = baca(kunciDraf) || {};
    const kunci = draf.sidik === sidik && draf.kunci ? draf.kunci : newKey();
    const catat = (k) => tulis(kunciDraf, { isi: tanpaIsi(kini.current), sidik, kunci: k });
    catat(kunci);
    const url = `${API}${jalurPeriksa(doc.id, line.id)}`;
    const label = `Periksa ${line.roll_no || line.article || "barang"}, ${doc.number}`;
    const lama = antreanRoll(pending(), doc.id, line.id, bagian);
    if (lama) {   // hasil roll ini masih di antrean: yang baru menggantikannya (kunci baru, lalu yang lama dilepas)
      const baru = newKey();
      enqueue({ key: baru, method: "post", url, data: await titipIsi(kiriman), label, entity_id: doc.entity_id });
      removePending(lama.key);
      await syncQueue();
      const sisa = pending().find((it) => it.key === baru);
      if (sisa?.galat) throw new Error(sisa.galat.detail);
      localStorage.removeItem(kunciDraf);
      return { antre: Boolean(sisa), doc: null };
    }
    try {
      const r = await offlinePost(url, kiriman, { label, idempotencyKey: kunci, titip: true, pt: doc.entity_id });
      localStorage.removeItem(kunciDraf);
      if (!r.queued) buangFoto(kini.current.foto.filter((f) => !f.server).map((f) => f.id));
      return { antre: r.queued, doc: r.queued ? null : r.data };
    } catch (e) { if (!belumPasti(e)) catat(""); throw e; }   // ditolak pasti: percobaan berikutnya kiriman baru
  };
  return { isi, ubah, tambahFoto, hapusFoto, simpan, lanjutan, fotoHilang, mulaiLagi };
}
