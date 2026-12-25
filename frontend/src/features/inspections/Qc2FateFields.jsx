/** RQC-T13 — isian nasib barang pada baris SPK QC retur pemeriksaan dua tahap (spec §5.5(6), §10.2): usulan nasib,
 *  rentang potong + perlakuan, penyebab, temuan. Grade hasil QC memakai kolom "Grade hasil QC" modal (server membaca
 *  grade baris itu untuk usulan "Masuk stok"), jadi tidak diisi dua kali di sini. Aturan & kalimat galat = server
 *  (`return_qc2_bandung.validate_line_extras`). Retur lama (tanpa `flow`) tidak memakai berkas ini. */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { BelumDiisi } from "./DuaHasil";
import { CAUSE_LABEL, CUT_TREATMENT_LABEL, FATE_LABEL, MIN_FINDING, PESAN_RENTANG, PESAN_TEMUAN, pesanBatas } from "../sales/returns/qc2Labels";

export const QC2_KOSONG = { fate: "", cut_from: "", cut_to: "", cut_treatment: "", cause: "", finding: "" };
const opsi = (label) => Object.entries(label).map(([value, l]) => ({ value, label: l }));
const pilihan = (label) => { const v = Object.values(label); return v.length === 2 ? `${v[0]} atau ${v[1]}` : `${v.slice(0, -1).join(", ")}, atau ${v[v.length - 1]}`; };

/** Isian tersimpan baris (`line.qc2`) → nilai form. */
export const qc2FromLine = (line) => ({ ...QC2_KOSONG, ...Object.fromEntries(Object.entries(line?.qc2 || {}).filter(([k, v]) => k in QC2_KOSONG && v != null)) });

/** Kalimat galat isian (sama dengan server) atau "" bila lengkap. */
export function qc2Problem(v, actualQty) {
  if (!FATE_LABEL[v.fate]) return `Pilih usulan nasib barang: ${pilihan(FATE_LABEL)}.`;
  if (v.fate === "potong") {
    const dari = v.cut_from === "" ? null : Number(v.cut_from);
    const sampai = v.cut_to === "" ? null : Number(v.cut_to);
    if (dari == null || sampai == null || Number.isNaN(dari) || Number.isNaN(sampai)) return PESAN_RENTANG;
    const maks = Number(actualQty) || 0;
    if (!(dari >= 0 && dari < sampai && sampai <= maks)) return pesanBatas(maks);
    if (!CUT_TREATMENT_LABEL[v.cut_treatment]) return `Pilih perlakuan potongan cacat: ${pilihan(CUT_TREATMENT_LABEL)}.`;
  }
  if (!CAUSE_LABEL[v.cause]) return `Pilih penyebab: ${pilihan(CAUSE_LABEL)}.`;
  if (v.cause === "pelanggan" && String(v.finding || "").trim().length < MIN_FINDING) return PESAN_TEMUAN;
  return "";
}

/** Bagian payload `inspect` untuk baris qc2 (rentang/perlakuan hanya untuk `potong`). */
export const qc2Payload = (v) => ({ fate: v.fate, cause: v.cause, finding: v.finding,
  ...(v.fate === "potong" ? { cut_from: Number(v.cut_from), cut_to: Number(v.cut_to), cut_treatment: v.cut_treatment } : {}) });

/** SPK retur pelanggan atas retur qc2? Dokumen SPK tidak membawa `flow`, jadi layar bertanya ke `…/qc2/fates` (izin
 *  `inspection.view`/`qc.view`): 200 = qc2; HANYA 409 `BUKAN_ALUR_QC2` = retur lama (tanpa isian nasib). Galat lain (403
 *  peran tanpa izin baca itu, 5xx sesaat) TIDAK menyembunyikan isian — server tetap menuntutnya untuk retur qc2 dan
 *  mengabaikannya untuk retur lama. Baris yang sudah punya `qc2` tersimpan = pasti qc2. Sebelum probe selesai: tersembunyi. */
export function useQc2Spk(doc, open = true, line = null) {
  const [hasil, setHasil] = useState("");   // "" belum tahu · "qc2" · "lama"
  const rid = doc?.kind === "return_customer" && doc?.ref_doc_type === "sales_return" ? doc.ref_doc_id : "";
  useEffect(() => {
    setHasil("");
    if (!open || !rid) return undefined;
    let aktif = true;
    Promise.resolve().then(() => axios.get(`${API}/sales-returns/${rid}/qc2/fates`))
      .then((r) => { if (aktif) setHasil(r?.data ? "qc2" : "lama"); })
      .catch((e) => {
        const d = e?.response?.data?.detail;
        if (aktif) setHasil(e?.response?.status === 409 && d?.code === "BUKAN_ALUR_QC2" ? "lama" : "qc2");
      });
    return () => { aktif = false; };
  }, [open, rid]);
  return Boolean(rid) && (hasil === "qc2" || (hasil === "" && !!line?.qc2));
}

/** `minta`, `belum`: berapa kali Simpan ditekan selagi masih ada isian wajib yang kosong, dan isian mana (lihat `BelumDiisi`). */
export default function Qc2FateFields({ value, onChange, actualQty = 0, minta = 0, belum = null }) {
  const v = { ...QC2_KOSONG, ...(value || {}) };
  const set = (p) => onChange?.({ ...v, ...p });
  const masalah = qc2Problem(v, actualQty);
  const f = "block";
  return (
    <section data-testid="qc2-fate-fields">
      <h4 className="text-fs-14 font-semibold">Usulan nasib barang</h4>
      <p className="mb-2 text-fs-12 text-kn-text-2">Keputusannya diambil di panel Nasib barang retur.</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className={f}><span className="field-label">Usulan nasib</span>
          <KNSelect data-testid="qc2-fate" className="field" searchable={false} value={v.fate} placeholder="Pilih nasib"
            onValueChange={(x) => set({ fate: x || "" })} options={opsi(FATE_LABEL)} /></label>
        <label className={f}><span className="field-label">Penyebab</span>
          <KNSelect data-testid="qc2-cause" className="field" searchable={false} value={v.cause} placeholder="Pilih penyebab"
            onValueChange={(x) => set({ cause: x || "" })} options={opsi(CAUSE_LABEL)} /></label>
        {v.fate === "potong" && (<>
          <label className={f}><span className="field-label">Cacat dari, yard</span>
            <input data-testid="qc2-cut-from" type="number" min="0" step="0.01" className="field text-right tabular-nums" value={v.cut_from} onChange={(e) => set({ cut_from: e.target.value })} /></label>
          <label className={f}><span className="field-label">Cacat sampai, yard</span>
            <input data-testid="qc2-cut-to" type="number" min="0" step="0.01" className="field text-right tabular-nums" value={v.cut_to} onChange={(e) => set({ cut_to: e.target.value })} /></label>
          <label className={`${f} sm:col-span-2`}><span className="field-label">Potongan cacat</span>
            <KNSelect data-testid="qc2-cut-treatment" className="field" searchable={false} value={v.cut_treatment} placeholder="Pilih perlakuan"
              onValueChange={(x) => set({ cut_treatment: x || "" })} options={opsi(CUT_TREATMENT_LABEL)} /></label>
        </>)}
        <label className={`${f} sm:col-span-2`}><span className="field-label">Catatan temuan{v.cause === "pelanggan" ? ", wajib karena dicatat di kartu pelanggan" : ""}</span>
          <textarea data-testid="qc2-finding" rows={2} className="field" maxLength={500} value={v.finding} onChange={(e) => set({ finding: e.target.value })}
            placeholder="Contoh: kain sudah dipotong pelanggan sebelum dikembalikan" /></label>
      </div>
      <BelumDiisi belum={belum} ke={minta} di="nasib" testId="qc2-fate-error" />
      {masalah && !(minta > 0 && belum?.di === "nasib") && <p className="mt-2 text-fs-12 text-kn-danger-text" role="alert" data-testid="qc2-fate-error">{masalah}</p>}
    </section>
  );
}
