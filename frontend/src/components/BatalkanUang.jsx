/**
 * BatalkanUang — PP-41 · satu tombol untuk membatalkan uang yang sudah tercatat, dipasang di dokumennya.
 *
 * Tekan → server menjawab boleh atau tidak beserta akibatnya (`GET /pembatalan/…`, tanpa tulisan) → jendela alasan menyebut akibatnya → `POST`.
 * Yang ditolak (sudah dicocokkan, bulan ditutup, sudah dipakai dokumen lain, butuh orang kedua) menulis sebab dan jalan keluarnya di bawah tombol.
 * Tanpa izin → tidak dirender. `onDone(dokumen)` = dokumen sesudah dibatalkan.
 */
import { useState } from "react";
import axios, { API } from "../services/apiClient";
import { askReason } from "../services/confirmService";
import { apiErrorText } from "../utils/apiError";
import { moneyPost } from "../utils/moneyRequest";
import useIntentKey from "../hooks/useIntentKey";
import { alamatBatal, bolehBatalkan } from "../utils/pembatalanUang";
import Button from "./Button";

export default function BatalkanUang({ jenis, docId, butir = "", label, biaya = false, kecil = true, tombol = "teks", disabled = false, onDone }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const intent = useIntentKey("batal-uang");
  if (!docId || !bolehBatalkan(jenis, { biaya })) return null;
  const id = `batal-${jenis}-${butir || docId}`;

  async function tekan(e) {
    e?.stopPropagation?.();   // di dalam baris tabel: barisnya tidak ikut terbuka
    setSibuk(true); setGalat("");
    try {
      const n = (await axios.get(`${API}${alamatBatal(jenis, docId, butir)}`)).data || {};
      if (!n.boleh) { setGalat(n.sebab || "Belum bisa dibatalkan."); return; }
      const alasan = await askReason({ title: n.judul, message: n.akibat, danger: true, confirmLabel: n.tombol, reasonLabel: "Alasan", reasonMinLength: n.alasan_min, testId: `${id}-alasan` });
      if (alasan === null) return;
      const isi = { alasan };
      const r = await intent.send({ jenis, docId, butir, ...isi }, (k) => moneyPost(`${API}${alamatBatal(jenis, docId, butir)}`, isi, k));
      onDone?.(r.data || {});
    } catch (err) { setGalat(apiErrorText(err, "Belum berhasil dibatalkan. Coba lagi.")); } finally { setSibuk(false); }
  }

  return (
    <span className="inline-flex max-w-full flex-col items-end gap-1">
      <Button kecil={kecil} jenis={tombol} testId={id} sibuk={sibuk} disabled={disabled || sibuk} onClick={tekan}>{label}</Button>
      {galat && <span role="alert" className="max-w-xs whitespace-normal text-left text-fs-13 text-kn-danger-text" data-testid={`${id}-galat`}>{galat}</span>}
    </span>
  );
}
