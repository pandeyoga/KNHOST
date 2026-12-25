/**
 * useIsianRoll — isian satu roll yang tidak hilang: tiap perubahan ditulis di HP, penyimpanannya tidak pernah terhitung dua kali,
 * dan tidak pernah menimpa hasil petugas lain yang belum dilihat.
 *
 *   const f = useIsianRoll({ user, doc, line, bagian, antre });
 *   f.isi · f.ubah({ grade: "B" }) · f.tambahFoto(berkas[]) · f.hapusFoto(id) · await f.simpan(susunKiriman) → { antre, doc }
 *   f.lain (hasil petugas lain yang belum dipilih) → f.simpan(susun, true) memakai hasil sendiri · f.pakaiTercatat() melepasnya
 *
 *  · Aplikasi tertutup di tengah jalan → isiannya dibuka lagi (`f.lanjutan`), berikut fotonya.
 *  · Kunci kirimnya ikut disimpan: menekan Simpan lagi sesudah sinyal putus = kiriman yang sama.
 *  · Tanpa sinyal → masuk antrean kirim. Roll yang masih antre lalu diperbaiki: isi barunya menggantikan yang lama.
 *  · `dilihat` = tanda hasil yang sudah tercatat waktu petugas mulai mengisi, ditambah kunci kirimannya sendiri yang jawabannya
 *    belum sampai. Ikut dikirim (`seen`): server menolak bila sementara itu ada hasil lain.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { API } from "../../../services/apiClient";
import { ambilFoto, buangFoto, titipFoto, titipIsi } from "../../../utils/fotoTitipan";
import { belumPasti, kodeGalat } from "../../../utils/intentKeys";
import { enqueue, newKey, offlinePost, pending, removePending, syncQueue } from "../../../utils/offlineQueue";
import { siapkanFoto } from "../../sales/retur/ajukanRetur";
import { antreanRoll, hasilTercatat, isianAwal, jalurPeriksa, perluUlang } from "./isiRoll";

const baca = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (_) { return null; } };
const tulis = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* HP penuh: isiannya tetap ada di layar */ } };
const tanpaIsi = (isi) => ({ ...isi, foto: isi.foto.map(({ data, ...f }) => f) });
const unik = (daftar) => [...new Set(daftar.filter(Boolean))];

export default function useIsianRoll({ user, doc, line, bagian, antre = null }) {
  const kunciDraf = `kn_qc_draf:${user?.id || ""}:${line.id}:${bagian}`;
  const diAntrean = () => antreanRoll(pending(), doc.id, line.id, bagian);
  const milikAntrean = (it) => (it ? [...(it.data?.seen || []), it.key] : []);
  const tercatat = hasilTercatat(line, bagian);
  const [awal] = useState(() => {
    const draf = baca(kunciDraf); const it = diAntrean();
    return { isi: draf?.isi || isianAwal(line, bagian, it?.data), lanjutan: Boolean(draf?.isi),
      dilihat: draf?.isi ? unik([...(draf.dilihat || []), ...milikAntrean(it)]) : it ? milikAntrean(it) : unik([tercatat?.at]) };
  });
  const [isi, setIsi] = useState(awal.isi);
  const [dilihat, setDilihat] = useState(awal.dilihat);
  const [lanjutan, setLanjutan] = useState(awal.lanjutan);
  const [ditolak, setDitolak] = useState(null);       // hasil petugas lain menurut penolakan server
  const [baruOleh, setBaruOleh] = useState("");       // form yang belum disentuh mengikuti hasil yang baru tercatat
  const [fotoHilang, setFotoHilang] = useState(0);
  const kini = useRef(isi); kini.current = isi;

  const ubah = useCallback((p) => {
    const x = kini.current; const baru = { ...x, ...(typeof p === "function" ? p(x) : p) };
    kini.current = baru;
    tulis(kunciDraf, { ...(baca(kunciDraf) || {}), isi: tanpaIsi(baru), dilihat });
    setIsi(baru);
  }, [kunciDraf, dilihat]);

  // Hasil petugas lain yang belum pernah dilihat pengisi: dari baris SPK yang baru dimuat, atau dari penolakan server.
  const asing = (h) => (h?.at && !dilihat.includes(h.at) && !(h.kunci && dilihat.includes(h.kunci)) ? h : null);
  const lain = [asing(tercatat), asing(ditolak), perluUlang(antre) ? asing(antre.galat.tercatat) : null].filter(Boolean).sort((a, b) => (a.at < b.at ? 1 : -1))[0] || null;

  // Form yang belum disentuh tidak punya apa-apa untuk dibandingkan: cukup menampilkan hasil yang baru tercatat.
  useEffect(() => {
    if (!asing(tercatat) || baca(kunciDraf)?.isi || diAntrean()) return;
    const baru = isianAwal(line, bagian);
    kini.current = baru; setIsi(baru); setDilihat([tercatat.at]); setBaruOleh(tercatat.by || "petugas lain");
  }, [tercatat?.at]);   // eslint-disable-line react-hooks/exhaustive-deps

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
  const lepasTitipan = (ids) => { const q = pending(); buangFoto(ids.filter((id) => !q.some((it) => (it.data?.photos || []).some((p) => p.id === id)))); };
  const hapusFoto = (id) => { ubah((x) => ({ foto: x.foto.filter((f) => f.id !== id) })); lepasTitipan([id]); };
  /** Lupakan isian yang belum disimpan; kembali ke yang tercatat (atau yang masih menunggu sinyal). */
  const mulaiLagi = () => {
    const it = diAntrean();
    lepasTitipan(kini.current.foto.filter((f) => !f.server).map((f) => f.id));
    localStorage.removeItem(kunciDraf);
    const baru = isianAwal(line, bagian, it?.data);
    kini.current = baru; setIsi(baru); setDilihat(it ? milikAntrean(it) : unik([tercatat?.at])); setLanjutan(false); setDitolak(null);
  };
  /** Hasil petugas lain yang dipakai: isian sendiri dan kirimannya di antrean dilepas. */
  const pakaiTercatat = () => { const it = diAntrean(); if (it) removePending(it.key); mulaiLagi(); };

  /** `susun(isi, { foto })` → isi kiriman; `timpa` = hasil petugas lain sudah dilihat dan hasil sendiri yang dipakai.
   *  Mengembalikan `{ antre, doc }`; galat dilempar dan isiannya tetap tersimpan di HP. */
  const simpan = async (susun, timpa = false) => {
    const punyaFoto = timpa || kini.current.foto.length > 0 || (line[bagian === "md_quality" ? "md_photos" : "qc_photos"] || []).length > 0;
    const foto = await Promise.all(kini.current.foto.map(async (f) => (f.server || f.data ? f : (await ambilFoto(f.id)) || f)));
    const hasil = susun({ ...kini.current, foto }, { foto: punyaFoto });
    const lama = diAntrean();
    const draf = baca(kunciDraf) || {};
    const sidik = JSON.stringify({ ...hasil, photos: (hasil.photos || []).map((f) => f.id) });
    const ulang = !timpa && draf.sidik === sidik && draf.kunci;          // isi yang sama dan jawabannya belum pasti = kiriman yang sama
    const seen = ulang ? draf.seen || [] : unik([...dilihat, ...milikAntrean(lama), draf.kunci, timpa && lain?.at]);
    const kunci = ulang ? draf.kunci : newKey();
    const kiriman = { ...hasil, seen };
    const catat = (k) => tulis(kunciDraf, { isi: tanpaIsi(kini.current), dilihat: seen, seen, sidik, kunci: k });
    catat(kunci); setDilihat(seen);
    const beda = (galat, h) => { if (h) setDitolak(h); return Object.assign(galat, { beda: true }); };
    const url = `${API}${jalurPeriksa(doc.id, line.id)}`;
    const label = `Periksa ${line.roll_no || line.article || "barang"}, ${doc.number}`;
    if (lama) {   // hasil roll ini masih di antrean: yang baru menggantikannya (kunci baru, lalu yang lama dilepas)
      const baru = newKey();
      enqueue({ key: baru, method: "post", url, data: await titipIsi(kiriman), label, entity_id: doc.entity_id });
      removePending(lama.key);
      await syncQueue();
      const sisa = pending().find((it) => it.key === baru);
      if (sisa?.galat) { catat(""); const g = new Error(sisa.galat.detail); throw perluUlang(sisa) ? beda(g, sisa.galat.tercatat) : g; }
      localStorage.removeItem(kunciDraf);
      return { antre: Boolean(sisa), doc: null };
    }
    try {
      const r = await offlinePost(url, kiriman, { label, idempotencyKey: kunci, titip: true, pt: doc.entity_id });
      localStorage.removeItem(kunciDraf);
      if (!r.queued) buangFoto(kini.current.foto.filter((f) => !f.server).map((f) => f.id));
      return { antre: r.queued, doc: r.queued ? null : r.data };
    } catch (e) {
      if (!belumPasti(e)) catat("");   // ditolak pasti: percobaan berikutnya kiriman baru
      throw kodeGalat(e) === "BARIS_BERUBAH" ? beda(e, e.response.data.detail.tercatat) : e;
    }
  };
  return { isi, ubah, tambahFoto, hapusFoto, simpan, lanjutan, fotoHilang, mulaiLagi, lain, pakaiTercatat, baruOleh };
}
