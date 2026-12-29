/**
 * isianHasil — satu-satunya daftar isian hasil pemeriksaan di layar, sama dengan `ISIAN` di `backend/services/hasil_baris.py`
 * (kesamaannya diuji `tests_mem/test_GB_G3-C_hasil_utuh.py`). Dipakai pengirim (HP, isian satu roll, lembar), pembanding dua hasil,
 * dan keterangan "Ikut tersimpan", supaya isian baru tidak terlewat di salah satunya.
 *
 * Satu simpan = satu hasil utuh dari satu orang: `isiUtuh` selalu mengirim semua isian; yang kosong berarti kosong.
 */
import { formatQty } from "../../utils/formatters";
import { CAUSE_LABEL, CUT_TREATMENT_LABEL, FATE_LABEL } from "../sales/returns/qc2Labels";
import { INS_COLOR_LABEL, INS_DECISION_LABEL, INS_HANDFEEL_LABEL } from "./inspectionsApi";

const PUTUSAN = { ...INS_DECISION_LABEL, terima: "Lolos", tolak: "Tidak lolos, ditahan" };
export const KEADAAN = { ok: "Baik", minor: "Cacat ringan", damaged: "Rusak" };
const ada = (v) => v !== null && v !== undefined && v !== "";
const nama = (peta) => (v) => peta[v] || v;
const ukuran = (satuan) => (v) => [formatQty(v), satuan].filter(Boolean).join(" ");
const jumlah = (cacat, kali = () => 1) => (cacat || []).reduce((n, d) => n + (Number(d.count) || 0) * kali(d), 0);
export const yardGrade = (v) => Object.keys(v || {}).filter((k) => Number(v[k]) > 0).map((k) => `${k} ${formatQty(v[k])} yard`).join(", ");

/** Cacat dalam satu kalimat: jumlah, poin, lalu yang sudah diberi kode atau letak. */
export function teksCacat(cacat, poin) {
  const rinci = (cacat || []).filter((d) => d.code || ada(d.at_yard)).map((d) => `${d.code || "tanpa kode"} ${d.point_value} poin${Number(d.count) > 1 ? ` ${d.count} kali` : ""}${ada(d.at_yard) ? ` di yard ${formatQty(d.at_yard)}` : ""}`);
  const sisa = rinci.length - 5;
  return `${jumlah(cacat)} cacat, ${formatQty(ada(poin) ? poin : jumlah(cacat, (d) => Number(d.point_value) || 0))} poin${rinci.length ? `: ${rinci.slice(0, 5).join("; ")}${sisa > 0 ? `; ${sisa} lagi` : ""}` : ""}`;
}

/* key = nama di kiriman · baca = nilainya di baris SPK · teks = tulisannya di layar · kosong = nilai bila tidak diisi */
export const ISIAN = {
  qc: [
    { key: "grade", label: "Grade", kosong: "", baca: (l) => l.grade_after },
    { key: "defects", label: "Cacat", kosong: [], baca: (l) => l.defects, teks: teksCacat, selalu: true },
    { key: "decision", label: "Hasil", kosong: "", baca: (l) => l.decision, teks: nama(PUTUSAN) },
    { key: "condition", label: "Keadaan barang", kosong: "", baca: (l) => l.condition, teks: nama(KEADAAN) },
    { key: "actual_qty", label: "Jumlah sebenarnya", kosong: null, baca: (l) => l.actual_qty, teks: ukuran("") },
    { key: "inspect_length_yard", label: "Panjang diukur", kosong: null, baca: (l) => l.inspect_form?.inspect_length_yard, teks: ukuran("yard") },
    { key: "width_actual", label: "Lebar", kosong: null, baca: (l) => l.width_actual, teks: ukuran("cm") },
    { key: "gsm_actual", label: "Gramasi", kosong: null, baca: (l) => l.gsm_actual, teks: ukuran("g/m²") },
    { key: "yard_split", label: "Yard per grade", kosong: {}, baca: (l) => l.yard_split, teks: yardGrade },
    { key: "repair_note", label: "Perbaikan", kosong: "", baca: (l) => l.repair_note },
    { key: "fate", label: "Usulan nasib barang", kosong: "", baca: (l) => l.qc2?.fate, teks: nama(FATE_LABEL) },
    { key: "cut_from", label: "Cacat dari", kosong: null, baca: (l) => l.qc2?.cut_from, teks: ukuran("yard") },
    { key: "cut_to", label: "Cacat sampai", kosong: null, baca: (l) => l.qc2?.cut_to, teks: ukuran("yard") },
    { key: "cut_treatment", label: "Potongan cacat", kosong: "", baca: (l) => l.qc2?.cut_treatment, teks: nama(CUT_TREATMENT_LABEL) },
    { key: "cause", label: "Penyebab", kosong: "", baca: (l) => l.qc2?.cause, teks: nama(CAUSE_LABEL) },
    { key: "finding", label: "Temuan", kosong: "", baca: (l) => l.qc2?.finding },
    { key: "remark", label: "Catatan", kosong: "", baca: (l) => ("qc_remark" in l ? l.qc_remark : l.remark) },
  ],
  md_quality: [
    { key: "color_result", label: "Warna", kosong: "", baca: (l) => l.color_result, teks: nama(INS_COLOR_LABEL) },
    { key: "handfeel_result", label: "Handfeel", kosong: "", baca: (l) => l.handfeel_result, teks: nama(INS_HANDFEEL_LABEL) },
    { key: "handfeel_score", label: "Skor handfeel", kosong: null, baca: (l) => l.handfeel_score, teks: ukuran("") },
    { key: "delta_e", label: "Selisih warna (ΔE)", kosong: null, baca: (l) => l.delta_e, teks: ukuran("") },
    { key: "remark", label: "Catatan", kosong: "", baca: (l) => ("md_remark" in l ? l.md_remark : l.remark) },
  ],
};
const TANDA = { qc: ["qc_at", "qc_by", "qc_kunci", "qc_photos"], md_quality: ["md_quality_at", "md_quality_by", "md_kunci", "md_photos"] };
const bagianDari = (part) => (ISIAN[part] ? [part] : Object.keys(ISIAN));
const terisi = (v) => ada(v) && v !== 0 && !(Array.isArray(v) && !v.length) && !(typeof v === "object" && !Array.isArray(v) && !Object.values(v).some(Number));

/** Foto yang tercatat di baris, bentuknya sama dengan foto di isian; `server` = sudah ada di server. */
export const fotoTercatat = (line, part) => bagianDari(part).flatMap((b) => line?.[TANDA[b][3]] || []).map((f) => ({ id: f.ref, name: f.filename, type: f.content_type, server: f.id }));
/** Foto yang sudah diterima server cukup tandanya; yang baru membawa isinya. */
const fotoKirim = (foto) => (foto || []).map((f) => (f.server ? { id: f.id } : { id: f.id, name: f.name, type: f.type, data: f.data }));

/** Nilai isian di baris SPK, apa adanya. */
export const nilaiBaris = (line, part) => Object.fromEntries(bagianDari(part).flatMap((b) => ISIAN[b].map((x) => [x.key, x.baca(line) ?? x.kosong])));
/** Catatan di baris untuk bagian yang dibuka. Isian gabungan memuat catatan kedua bagian supaya tidak ada yang hilang waktu disimpan. */
export const catatanBaris = (line, part) => (ISIAN[part] ? nilaiBaris(line, part).remark : line.remark || [...new Set([line.qc_remark, line.md_remark].filter(Boolean))].join("; ")) || "";
/** Hasil yang tercatat di baris, bentuknya sama dengan `tercatat` dari server; `null` bila belum ada. */
export function hasilTercatat(line, bagian) {
  const [at, by, kunci, foto] = TANDA[bagian];
  return line[at] ? { part: bagian, at: line[at], by: line[by] || "", kunci: line[kunci] || "", ditahan: Boolean(line.hold), ...(bagian === "qc" ? { points: line.points_snapshot } : {}),
    ...nilaiBaris(line, bagian), photos: line[foto] || [] } : null;
}

/** Isi `POST …/inspect`: semua isian bagian itu, yang tidak disebut dikirim kosong. */
export const isiUtuh = (part, isi) => ({ part, ...Object.fromEntries(bagianDari(part).flatMap((b) => ISIAN[b].map((x) => [x.key, terisi(isi[x.key]) || isi[x.key] === 0 ? isi[x.key] : x.kosong]))), photos: fotoKirim(isi.photos) });

const tulis = (x, h) => (terisi(h[x.key]) || x.selalu ? (x.teks ? x.teks(h[x.key], h.points) : String(h[x.key])) : "");
/** `[label, tulisan hasil sendiri, tulisan hasil tercatat]` untuk tiap isian yang terisi di salah satunya. */
export const barisBanding = (saya, tercatat) => ISIAN[tercatat.part].map((x) => [x.label, tulis(x, saya), tulis(x, tercatat)]).filter(([, a, b]) => a || b);
/** Isian yang ikut tersimpan padahal tidak punya kotak di layar itu, dalam satu kalimat; "" bila tidak ada. */
export const ikutTersimpan = (part, isi, kunci) => bagianDari(part).flatMap((b) => ISIAN[b]).filter((x) => kunci.includes(x.key) && terisi(isi[x.key])).map((x) => `${x.label.toLowerCase()} ${tulis(x, isi)}`).join("; ");

/** Mengganti hasil tidak melepas tahanan roll; sebutkan siapa yang bisa. `baru` = tahanannya baru saja terpasang. */
export function kalimatTahanan(meta, doc, baru = false) {
  const peran = meta?.pelepas_tahanan?.[doc?.kind] || [];
  const siapa = peran.length > 1 ? `${peran.slice(0, -1).join(", ")} atau ${peran[peran.length - 1]}` : peran[0] || "pemegang akses lepas tahanan";
  return `Roll ini ${baru ? "ditahan." : "sedang ditahan. Mengganti hasil tidak melepas tahanannya."} Yang bisa melepas: ${siapa}, dengan alasan.`;
}
