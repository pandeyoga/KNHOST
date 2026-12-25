/**
 * isiRoll — isian pemeriksaan satu roll di HP: dari data server (atau kiriman yang masih menunggu sinyal) ke isian layar, lalu
 * ke kiriman `POST /inspections/{id}/lines/{roll}/inspect`. Tidak ada poin atau grade yang dihitung di sini.
 */
import { parseDecimal } from "../../../utils/decimalInput";
import { bentrok, milikSaya } from "../../../utils/offlineQueue";
import { QC2_KOSONG, qc2FromLine, qc2Payload } from "../../inspections/Qc2FateFields";

const KOLOM_CACAT = ["point_value", "count", "interval", "code", "note", "at_yard"];
const kosong = (v) => v === null || v === undefined || v === "";
/** Cacat yang dicatat tanpa posisi, kode, atau keterangan: hanya jumlah per poin, seperti tombol tambah di HP. */
export const polos = (d) => kosong(d.interval) && kosong(d.at_yard) && !d.code && !d.note;

export const cacatPerPoin = (cacat, poin) => (cacat || []).filter((d) => Number(d.point_value) === poin).reduce((n, d) => n + (Number(d.count) || 0), 0);

/** Tambah atau kurangi satu cacat. Catatan berposisi dari lembar komputer tidak ikut berubah selama masih ada yang polos. */
export function ubahCacat(cacat, poin, langkah) {
  const baris = [...(cacat || [])];
  const milik = baris.map((d, i) => [d, i]).filter(([d]) => Number(d.point_value) === poin && (langkah > 0 || Number(d.count) > 0));
  const [, i] = milik.find(([d]) => polos(d)) || (langkah < 0 ? milik[milik.length - 1] : null) || [];
  if (i === undefined) return langkah > 0 ? [...baris, { point_value: poin, count: langkah }] : baris;
  baris[i] = { ...baris[i], count: Math.max(0, (Number(baris[i].count) || 0) + langkah) };
  return baris.filter((d) => Number(d.count) > 0);
}

/** Satu baris per cacat, untuk dirinci satu per satu. */
export const urai = (cacat) => (cacat || []).flatMap((d) => Array.from({ length: Number(d.count) || 0 }, () => ({ ...d, count: 1 }))).sort((a, b) => a.point_value - b.point_value);
/** Kebalikan `urai`: cacat yang rinciannya sama digabung lagi jumlahnya. */
export function gabung(satuan) {
  const jadi = new Map();
  satuan.forEach((d) => {
    const k = JSON.stringify(KOLOM_CACAT.filter((x) => x !== "count").map((x) => (kosong(d[x]) ? null : d[x])));
    if (jadi.has(k)) jadi.get(k).count += 1; else jadi.set(k, { ...Object.fromEntries(Object.entries(d).filter(([, v]) => !kosong(v))), count: 1 });
  });
  return [...jadi.values()];
}

const teks = (v) => (v === null || v === undefined || v === "" ? "" : String(v).replace(".", ","));
const angka = (v) => { const n = parseDecimal(v); return v === "" || Number.isNaN(n) ? null : n; };

/** Hasil tersimpan di baris SPK, dalam bentuk yang sama dengan kiriman. */
function dariBaris(line, bagian) {
  const md = bagian === "md_quality";
  return {
    defects: line.defects || [], inspect_length_yard: line.inspect_form?.inspect_length_yard, gsm_actual: line.gsm_actual, width_actual: line.width_actual,
    grade: line.grade_rule?.grade_source === "user" ? line.grade || line.grade_after || "" : "",
    decision: line.decision, remark: md ? line.md_remark : line.qc_remark, condition: line.condition || line.claim?.condition || "ok",
    actual_qty: line.actual_qty ?? line.quantity, ...qc2FromLine(line),
    color_result: line.color_result, handfeel_result: line.handfeel_result, handfeel_score: line.handfeel_score, delta_e: line.delta_e,
    photos: (line[md ? "md_photos" : "qc_photos"] || []).map((f) => ({ id: f.ref, name: f.filename, type: f.content_type, server: f.id })),
  };
}

/** Isian awal layar: kiriman yang masih menunggu sinyal didahulukan daripada data server. */
export function isianAwal(line, bagian, kiriman = null) {
  const s = dariBaris(line, bagian);
  const k = kiriman ? { ...s, photos: [], ...kiriman } : s;   // kiriman tanpa foto = roll itu memang tidak difoto pengirimnya
  // Foto dari hasil sendiri yang sementara itu digantikan petugas lain tetap ada di server, di hasil lamanya.
  const lama = (line.hasil_lama || []).flatMap((h) => h.photos || []).map((f) => ({ id: f.ref, name: f.filename, type: f.content_type, server: f.id }));
  const server = new Map([...lama, ...s.photos].map((f) => [f.id, f]));
  return {
    cacat: (k.defects || []).map((d) => Object.fromEntries(KOLOM_CACAT.filter((x) => !kosong(d[x])).map((x) => [x, d[x]]))),
    panjang: teks(k.inspect_length_yard), gramasi: teks(k.gsm_actual), lebar: teks(k.width_actual), grade: k.grade || "",
    putusan: k.decision || "terima", catatan: k.remark || "", kondisi: k.condition || "ok", jumlah: teks(k.actual_qty),
    nasib: { ...QC2_KOSONG, ...Object.fromEntries(Object.keys(QC2_KOSONG).filter((x) => k[x] !== undefined && k[x] !== null).map((x) => [x, k[x]])) },
    warna: k.color_result || "", handfeel: k.handfeel_result || "", skor: k.handfeel_score ? Number(k.handfeel_score) : 0,
    foto: (k.photos || []).map((f) => server.get(f.id) || { id: f.id, name: f.name || "foto.jpg", type: f.type || "image/jpeg", ...(f.data ? { data: f.data } : {}) }),
  };
}

/** Foto yang sudah diterima server cukup tandanya; yang baru membawa isinya. */
const fotoKirim = (foto) => foto.map((f) => (f.server ? { id: f.id } : { id: f.id, name: f.name, type: f.type, data: f.data }));

/** Isi `POST …/inspect` untuk bagian cacat 4 poin. `berputusan` = SPK yang memutus tiap roll (cacat 4 poin, periksa acak). */
export const kirimanQc = (isi, { berputusan = false, retur = false, dua = false, foto = true } = {}) => ({
  part: "qc", defects: isi.cacat, inspect_length_yard: angka(isi.panjang), gsm_actual: angka(isi.gramasi), width_actual: angka(isi.lebar),
  grade: isi.grade, remark: isi.catatan.trim(), ...(berputusan ? { decision: isi.putusan } : {}),
  ...(retur ? { condition: isi.kondisi, actual_qty: angka(isi.jumlah) } : {}), ...(dua ? qc2Payload(isi.nasib) : {}),
  ...(foto ? { photos: fotoKirim(isi.foto) } : {}),
});

/** Isi `POST …/inspect` untuk bagian warna dan handfeel. */
export const kirimanMd = (isi, { foto = true } = {}) => ({
  part: "md_quality", color_result: isi.warna, handfeel_result: isi.handfeel, handfeel_score: isi.skor || null, remark: isi.catatan.trim(),
  ...(foto ? { photos: fotoKirim(isi.foto) } : {}),
});

export const jalurPeriksa = (spkId, lineId) => `/inspections/${spkId}/lines/${lineId}/inspect`;
/** Butir antrean kirim milik satu roll dan bagian (hasil yang sudah disimpan tetapi belum sampai ke server). */
export const antreanRoll = (antrean, spkId, lineId, bagian) => antrean.filter((it) => milikSaya(it) && it.data?.part === bagian
  && String(it.url).endsWith(jalurPeriksa(spkId, lineId))).pop() || null;
export const adaAntreanSpk = (antrean, spkId) => antrean.some((it) => milikSaya(it) && String(it.url).includes(`/inspections/${spkId}/`));

/** Hasil roll ini di HP ditolak karena petugas lain sudah memeriksanya: petugas harus memilih. */
export const perluUlang = (butir) => Boolean(bentrok(butir));

/** Hasil yang tercatat di baris, bentuknya sama dengan `tercatat` dari server (`services/hasil_baris.py`); `null` bila belum ada. */
export function hasilTercatat(line, bagian) {
  const md = bagian === "md_quality";
  const at = md ? line.md_quality_at : line.qc_at;
  return at ? { part: bagian, at, kunci: (md ? line.md_kunci : line.qc_kunci) || "", by: (md ? line.md_quality_by : line.qc_by) || "", photos: line[md ? "md_photos" : "qc_photos"] || [],
    ...(md ? { color_result: line.color_result, handfeel_result: line.handfeel_result, handfeel_score: line.handfeel_score, remark: line.md_remark }
      : { grade: line.grade_after, points: line.points_snapshot, decision: line.decision, defects: line.defects || [], remark: line.qc_remark }) } : null;
}

/** Roll ini sudah diperiksa untuk bagian itu? */
export const sudahDiperiksa = (line, bagian) => Boolean(bagian === "md_quality" ? line.md_quality_at : line.qc_at);
