/**
 * InspectLineModal — FASE I · **isi hasil pemeriksaan SATU baris** (pop-up).
 *
 * Yang diketik petugas hanya KENYATAAN: cacat yang dilihat (4-point), gramasi & lebar
 * hasil ukur, lalu hasil banding terhadap sample yang di-ACC (warna & handfeel).
 * Poin cacat dan grade **tidak diisi di sini** — keduanya dihitung server
 * (`qc_inspection_service` → `grade_service`). Kalau layar boleh mengirimnya, lahir
 * sumber kebenaran kedua yang tidak pernah cocok dengan roll-nya (§3.4 rencana).
 *
 * G3-C — satu simpan = satu hasil utuh (`isianHasil.js`): yang tersimpan persis isian di form ini, termasuk putusan dan fotonya.
 * Bila orang lain sudah mengisi roll yang sama, kedua hasilnya dibandingkan dulu (`DuaHasil`).
 *
 * Angka poin yang tampil di bawah hanya **pratinjau aritmetika yang sama** (nilai ×
 * jumlah) supaya petugas tahu akibat isiannya sebelum menyimpan; yang disimpan tetap
 * hitungan server, dan panel rincian menampilkan hasil dari server itu.
 */
import { useMemo, useState } from "react";
import { X } from "lucide-react";
import FormModal from "../../components/FormModal";
import { AttachmentThumb } from "../../components/AttachmentThumb";
import { IconButton } from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import QtyDual from "../../components/QtyDual";
import { Angka, Bagian, Isian } from "../purchasing/daftarBagian";
import { API } from "../../services/apiClient";
import DuaHasil, { BelumDiisi } from "./DuaHasil";
import IkutTersimpan from "./IkutTersimpan";
import { alasanKurang, PUTUSAN_PESANAN } from "./hasilPesanan";   // GQ-1
import { catatanBaris, fotoTercatat, isiUtuh, kalimatTahanan, KEADAAN, nilaiBaris } from "./isianHasil";
import MdqCutBox from "./MdqCutBox";
import { apiText, getInspection, hasilLain, inspectLine, sudahTerlihat, INS_COLOR_LABEL, INS_HANDFEEL_LABEL } from "./inspectionsApi";
import IntervalDefectGrid from "./IntervalDefectGrid";
import Qc2FateFields, { qc2FromLine, qc2Payload, qc2Problem, QC2_KOSONG, useQc2Spk } from "./Qc2FateFields";   // RQC-T13
import { roleLabel } from "../../config/roles";
import useGrades, { GradeLoadNote } from "../../hooks/useGrades";   // FIX-8 (UI-49) — galat grade terlihat
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { tampilAngka } from "../../utils/decimalInput";

// Nilai poin 4-point yang sah (D-01): 1 · 2 · 3 · 4 — makin panjang cacatnya, makin besar.
const POINT_ROWS = [
  { value: 1, label: "Sampai 3 inci, 1 poin" }, { value: 2, label: "3–6 inci, 2 poin" }, { value: 3, label: "6–9 inci, 3 poin" }, { value: 4, label: "Lebih dari 9 inci atau lubang, 4 poin" },
];

const KOSONG = { 1: "", 2: "", 3: "", 4: "" };

// PR-T7 — nama bagian periksa memakai label peran dari registry (penjaga INV-ROLE-01 kini mengenal 13 peran).
const PART_TITLE = { md_quality: `${roleLabel("md_quality")} · warna dan handfeel`, qc: `${roleLabel("qc")} · 4 titik dan ukuran`, "": "Hasil periksa" };
// 23 Okt — SPK retur pelanggan: kondisi & qty aktual per roll ikut diisi (hasilnya menjadi hasil retur saat SPK ditutup).
const RETURN_CONDITIONS = Object.entries(KEADAAN).map(([value, label]) => ({ value, label }));
const PUTUSAN = [{ value: "terima", label: "Lolos" }, { value: "tolak", label: "Tidak lolos, tahan" }];

export default function InspectLineModal({ open, onClose, doc, line, meta, onSaved, part = "" }) {
  const showQuality = part !== "qc";
  const showQc = part !== "md_quality";
  const isReturn = doc?.kind === "return_customer";
  const pesanan = doc?.kind === "sales_order";          // GQ-1 — QC yang diminta sales
  const berputusan = showQc && (pesanan || ["qc_4point", "random_check"].includes(doc?.kind));   // SPK yang memutus tiap roll
  const [counts, setCounts] = useState(KOSONG);
  const [ivRows, setIvRows] = useState([]);
  const [inspectLen, setInspectLen] = useState("");
  const [form, setForm] = useState({
    gsm_actual: "", width_actual: "", color_result: "", handfeel_result: "",
    handfeel_score: "", delta_e: "", remark: "", grade: "", condition: "ok", actual_qty: "", decision: "",
  });
  const [titipan, setTitipan] = useState({});           // G3-C — isian lembar yang tidak punya kotak di sini
  const [foto, setFoto] = useState([]);
  const [lain, setLain] = useState(null);               // hasil orang lain yang belum dipilih
  // FIX-8 (B1b UI-49) — dulu `.catch(() => setGrades([]))`: 403 grade_master.view (peran gudang) = pemilih kosong diam.
  const { grades, error: gradesError } = useGrades();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [minta, setMinta] = useState(0);                // berapa kali Simpan ditekan selagi ada isian wajib yang kosong
  const [terlihat, setTerlihat] = useState([]);         // G3-C — hasil yang sudah dilihat pengisi form ini
  const qc2 = useQc2Spk(doc, open, line) && isReturn;   // RQC-T13 — SPK retur pemeriksaan dua tahap
  const [qc2v, setQc2v] = useState(QC2_KOSONG);

  // Isi ulang setiap kali baris berganti — tanpa ini hasil roll sebelumnya
  // “menempel” di form roll berikutnya (kelas bug yang paling mudah lolos uji).
  useSaatBuka(open && line && `${line.id}|${part || ""}`, () => {
    // Buka ulang baris yang sudah diinspeksi → muat hasil tersimpan (bukan form kosong yang menimpa data).
    const saved = line.defects || [];
    const c = { ...KOSONG };
    const bare = (d) => d.interval == null && !d.code && !d.note;   // ringkasan cepat = tanpa posisi/kode/keterangan
    saved.filter(bare).forEach((d) => { c[d.point_value] = String((Number(c[d.point_value]) || 0) + Number(d.count || 0)); });
    setCounts(c);
    setIvRows(saved.filter((d) => !bare(d)).map((d) => ({ interval: d.interval ?? "", code: d.code || "", point_value: d.point_value, count: d.count, note: d.note || "", at_yard: d.at_yard ?? null })));
    setInspectLen(line.inspect_form?.inspect_length_yard ?? "");
    setForm({
      gsm_actual: line.gsm_actual ?? "",
      width_actual: line.width_actual ?? "",
      color_result: line.color_result || "",
      handfeel_result: line.handfeel_result || "",
      handfeel_score: line.handfeel_score ?? "",
      delta_e: line.delta_e ?? "",
      // Trial 22 Okt (F4) — catatan MD Quality & QC terpisah (dulu satu kolom → saling menimpa).
      remark: catatanBaris(line, part),
      grade: line.grade_rule?.grade_source === "user" ? (line.grade || line.grade_after || "") : "",
      condition: line.condition || line.claim?.condition || "ok",
      actual_qty: line.actual_qty ?? line.quantity ?? "",
      decision: line.decision || "",
    });
    setQc2v(qc2FromLine(line));
    setTitipan(nilaiBaris(line, part)); setFoto(fotoTercatat(line, part)); setLain(null);
    setErr(""); setMinta(0); setTerlihat(sudahTerlihat(line));
  });

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  const previewPoints = useMemo(
    () => POINT_ROWS.reduce((sum, r) => sum + (Number(counts[r.value]) || 0) * r.value, 0)
      + ivRows.reduce((s, r) => s + (Number(r.count) || 0) * Number(r.point_value || 0), 0),
    [counts, ivRows]);

  const colorOptions = (meta?.color_results || []).length
    ? meta.color_results
    : Object.entries(INS_COLOR_LABEL).map(([value, label]) => ({ value, label }));
  const handfeelOptions = (meta?.handfeel_results || []).length
    ? meta.handfeel_results
    : Object.entries(INS_HANDFEEL_LABEL).map(([value, label]) => ({ value, label }));

  const policy = meta?.policy || {};
  const akanDitahan =
    (form.color_result && form.color_result !== "sesuai"
      && policy.color_mismatch_action === "tahan")
    || (form.handfeel_result && form.handfeel_result !== "sesuai"
      && policy.handfeel_mismatch_action === "tahan");

  // Trial 22 Okt (F5, keputusan pemilik) — grade roll diisi petugas QC; saran sistem hanya bila `qc.grade_from_points` hidup.
  const gradeAuto = Boolean(meta?.grade_auto);
  const angka = (v) => (v === "" ? null : Number(v));
  /** Seluruh isian form ini: yang dikirim dan yang tampil di pembanding. */
  const isian = () => ({
    ...(showQc ? {
      yard_split: titipan.yard_split, repair_note: titipan.repair_note, decision: form.decision || (berputusan ? "terima" : ""),
      defects: POINT_ROWS
        .filter((r) => Number(counts[r.value]) > 0)
        .map((r) => ({ point_value: r.value, count: Number(counts[r.value]) }))
        .concat(ivRows.filter((r) => Number(r.count) > 0).map((r) => ({ ...r, count: Number(r.count), interval: r.interval === "" ? null : r.interval, at_yard: r.interval === "" ? null : r.at_yard }))),
      inspect_length_yard: angka(inspectLen), gsm_actual: angka(form.gsm_actual), width_actual: angka(form.width_actual), grade: form.grade || "",
      ...(isReturn ? { condition: form.condition, actual_qty: angka(form.actual_qty) } : {}),
      ...(qc2 ? qc2Payload(qc2v) : {}),   // RQC-T13
    } : {}),
    ...(showQuality ? { color_result: form.color_result, handfeel_result: form.handfeel_result, handfeel_score: angka(form.handfeel_score), delta_e: angka(form.delta_e) } : {}),
    remark: form.remark.trim(), photos: foto,
  });
  const minAlasan = Number(policy.min_reason_length) || 15;
  const gagalPesanan = pesanan && form.decision === "tolak";
  const nasibKurang = qc2 && showQc ? qc2Problem(qc2v, form.actual_qty) : "";   // RQC-T13
  const belum = (line?.roll_id || isReturn) && showQc && !gradeAuto && !form.grade ? { di: "grade", pesan: "Pilih grade roll dulu." } : nasibKurang ? { di: "nasib", pesan: nasibKurang }
    : pesanan && alasanKurang(form.decision, form.remark, minAlasan) ? { di: "catatan", pesan: alasanKurang(form.decision, form.remark, minAlasan) } : null;
  async function simpan(timpa = false) {
    if (!line || (lain && !timpa)) return;
    setErr("");
    if (belum) { setMinta((n) => n + 1); return; }
    setBusy(true);
    const seen = timpa ? [...terlihat, lain.at] : terlihat;
    try {
      onSaved?.(await inspectLine(doc.id, line.id, { ...isiUtuh(part, isian()), seen }));
    } catch (e) {
      const h = hasilLain(e);
      setTerlihat(seen); setLain(h || lain);
      if (!h) setErr(apiText(e, "Hasil pemeriksaan belum tersimpan. Coba lagi."));
    } finally { setBusy(false); }
  }
  async function pakaiTercatat() {
    setBusy(true); setErr("");
    try { onSaved?.(await getInspection(doc.id)); } catch (e) { setErr(apiText(e, "Hasil yang tercatat belum bisa dimuat. Coba lagi.")); } finally { setBusy(false); }
  }

  if (!line) return null;

  const jalur = `${API}/inspections/${doc.id}/lines/${line.id}`;
  const pilihanGrade = grades.map((g) => ({ value: g.code, label: g.name?.startsWith(g.code) ? g.name : `${g.code} · ${g.name}` }));
  const isiGrade = (
    <KNSelect data-testid="ins-grade-input" className="field" value={form.grade} onValueChange={(v) => set({ grade: v })} placeholder="Pilih grade"
      options={[...(gradeAuto && line.roll_id ? [{ value: "", label: "Ikuti saran dari total poin" }] : []), ...pilihanGrade]} />
  );
  const gradeKosong = <BelumDiisi belum={belum} ke={minta} di="grade" testId="ins-line-belum-diisi" />;
  return (
    <FormModal
      open={open} onClose={onClose}
      title={`${PART_TITLE[part] || PART_TITLE[""]} · ${line.roll_no || line.sku || "barang retur"}`}
      subtitle={doc?.baseline_sample_number
        ? `Dibandingkan dengan sample ${doc.baseline_sample_number}${doc.baseline_color ? `, ${doc.baseline_color}` : ""}`
        : "Belum ada sample ACC, jadi warna dan handfeel dicatat sebagai pengamatan"}
      size="lg" testId="ins-line-modal"
      onSubmit={() => simpan()} submitLabel="Simpan hasil" submitDisabled={Boolean(lain)} busy={busy} error={err}
      submitTestId="ins-line-submit"
    >
      <div className="grid gap-5">
        {lain && (
          <DuaHasil saya={{ ...isian(), photos: foto }} tercatat={lain} jalur={jalur} sibuk={busy} testId="ins-line"
            tahanan={line.hold || lain.ditahan ? kalimatTahanan(meta, doc) : ""} onPakaiSaya={() => simpan(true)} onPakaiTercatat={pakaiTercatat}>
            {lain.sendiri ? "Anda sudah memeriksa roll ini dari layar lain." : `${lain.by || "Petugas lain"} sudah memeriksa roll ini sesudah Anda membukanya.`} Bandingkan, lalu pilih hasil yang dipakai.</DuaHasil>
        )}
        {!lain && line.hold && doc.kind !== "random_check" && <p className="notice-bar warning" data-testid="ins-line-tahanan"><span>{kalimatTahanan(meta, doc)}</span></p>}
        <p className="text-fs-14">
          <b>{line.article || "—"}</b>, <QtyDual rolls={line.qty_rolls} measure={line.quantity} unit={line.unit} testId="ins-line-modal-qty" />
          <span className="block text-fs-12 text-kn-text-2">{[line.lot && `lot ${line.lot}`, line.dye_lot && `dye lot ${line.dye_lot}`,
            line.gsm_standard && `standar ${tampilAngka(line.gsm_standard)} gsm${line.width_standard ? `, lebar ${tampilAngka(line.width_standard)} cm` : ""}`].filter(Boolean).join(", ")}</span>
        </p>
        {isReturn && line.claim && (
          <p className="notice-bar warning" data-testid="ins-return-claim"><span>Kata pelanggan: {[line.claim.reason || "tanpa alasan", line.claim.condition === "damaged" && "dilaporkan rusak",
            line.claim.hangtag_missing && "hangtag hilang", line.claim.cut_by_customer && "sudah dipotong pelanggan"].filter(Boolean).join(", ")}</span></p>
        )}
        {part !== "qc" && <MdqCutBox doc={doc} line={line} />}

        {showQuality && (
          <Bagian judul="Dibandingkan dengan sample">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Isian label="Warna"><KNSelect data-testid="ins-color-select" value={form.color_result} onValueChange={(v) => set({ color_result: v })} options={colorOptions} className="field" placeholder="Pilih hasil warna" /></Isian>
              <Isian label="Handfeel"><KNSelect data-testid="ins-handfeel-select" value={form.handfeel_result} onValueChange={(v) => set({ handfeel_result: v })} options={handfeelOptions} className="field" placeholder="Pilih hasil handfeel" /></Isian>
              <Isian label="Selisih warna (ΔE)"><Angka penuh testId="ins-delta-e" step="0.1" min="0" value={form.delta_e} onChange={(v) => set({ delta_e: v })} placeholder="Boleh kosong" /></Isian>
              <Isian label="Skor handfeel, 1 sampai 5"><Angka penuh testId="ins-handfeel-score" min="1" max="5" value={form.handfeel_score} onChange={(v) => set({ handfeel_score: v })} placeholder="Boleh kosong" /></Isian>
            </div>
          </Bagian>
        )}

        {/* Cacat 4 titik — hanya untuk baris yang menunjuk ROLL fisik */}
        {line.roll_id && showQc ? (
          <Bagian judul="Cacat yang terlihat" kanan={<span className="text-fs-14" data-testid="ins-points-preview">Total <b className="tabular-nums">{previewPoints}</b> poin</span>}>
            <IntervalDefectGrid length={inspectLen} setLength={setInspectLen} rows={ivRows} setRows={setIvRows}
              stockUnit={line.unit} stockQty={line.quantity}
              intervalYard={policy.inspection_points?.interval_yard}
              minPoints={policy.inspection_points?.min_points} />{/* KF-T7 — titik inspeksi dari Pengaturan */}
            <p className="mb-1.5 mt-4 text-fs-12 text-kn-text-2">Atau isi jumlahnya saja, tanpa posisi:</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {POINT_ROWS.map((r) => (
                <Isian key={r.value} label={r.label}><Angka penuh testId={`ins-defect-${r.value}`} min="0" value={counts[r.value]} onChange={(v) => setCounts((c) => ({ ...c, [r.value]: v }))} placeholder="0" /></Isian>
              ))}
            </div>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Isian label="Gsm sebenarnya"><Angka penuh testId="ins-gsm-actual" step="0.1" value={form.gsm_actual} onChange={(v) => set({ gsm_actual: v })} placeholder={line.gsm_standard ? tampilAngka(line.gsm_standard) : ""} /></Isian>
              <Isian label="Lebar sebenarnya, cm"><Angka penuh testId="ins-width-actual" step="0.1" value={form.width_actual} onChange={(v) => set({ width_actual: v })} placeholder={line.width_standard ? tampilAngka(line.width_standard) : ""} /></Isian>
              <div><Isian label={`Grade${(line.roll_id || isReturn) && !gradeAuto ? " *" : ""}${line.grade_before ? `, tercatat ${line.grade_before}` : ""}`}>{isiGrade}</Isian>{gradeKosong}</div>
            </div>
            <GradeLoadNote error={gradesError} testId="ins-grade-load-note" />
          </Bagian>
        ) : !showQc ? null : isReturn ? (
          <div data-testid="ins-line-no-roll" className="sm:w-64"><Isian label="Grade barang retur">{isiGrade}</Isian>{gradeKosong}<GradeLoadNote error={gradesError} testId="ins-grade-load-note-return" /></div>
        ) : (
          <p data-testid="ins-line-no-roll" className="text-fs-14 text-kn-text-2">Baris ini tidak menunjuk roll di gudang, jadi poin cacat tidak dihitung.</p>
        )}

        {isReturn && showQc && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="ins-return-fields">
            <Isian label="Keadaan barang"><KNSelect data-testid="ins-return-condition" className="field" value={form.condition} searchable={false} onValueChange={(v) => set({ condition: v })} options={RETURN_CONDITIONS} /></Isian>
            <Isian label={`Jumlah sebenarnya, ${line.unit}`}><Angka penuh testId="ins-return-actual" min="0" step="0.01" value={form.actual_qty} onChange={(v) => set({ actual_qty: v })} /></Isian>
          </div>
        )}
        {qc2 && showQc && <Qc2FateFields value={qc2v} onChange={setQc2v} actualQty={form.actual_qty} minta={minta} belum={belum} />}

        {berputusan && <div className="sm:w-64"><Isian label="Hasil roll ini"><KNSelect data-testid="ins-line-decision" className="field" searchable={false} value={form.decision || "terima"} onValueChange={(v) => set({ decision: v })} options={pesanan ? PUTUSAN_PESANAN : PUTUSAN} /></Isian></div>}
        {foto.length > 0 && (
          <div><span className="field-label">Foto yang ikut tersimpan</span>
            <span className="flex flex-wrap gap-2" data-testid="ins-line-foto">{foto.map((f, i) => (
              <span key={f.id} className="relative"><AttachmentThumb item={{ url: `${jalur}/photos/${f.server}`, filename: f.name || "foto.jpg", content_type: f.type }} size={64} testId={`ins-line-foto-${i}`} />
                <IconButton icon={X} label={`Lepas foto ${i + 1}`} kecil className="absolute -right-2 -top-2" onClick={() => setFoto((x) => x.filter((y) => y.id !== f.id))} testId={`ins-line-foto-lepas-${i}`} /></span>))}</span>
          </div>)}
        {showQc && <IkutTersimpan part="qc" isi={{ ...titipan, decision: form.decision }} kunci={["yard_split", "repair_note", ...(berputusan ? [] : ["decision"])]}
          onKosongkan={() => { setTitipan({}); if (!berputusan) set({ decision: "" }); }} testId="ins-line-ikut" />}
        <Isian label={gagalPesanan ? "Kenapa tidak lolos" : "Catatan"}><textarea data-testid="ins-line-remark" className="field" rows={2} placeholder="Contoh: warna lebih tua di 2 meter awal" value={form.remark} onChange={(e) => set({ remark: e.target.value })} /></Isian>
        <BelumDiisi belum={belum} ke={minta} di="catatan" testId="ins-line-alasan-kurang" />
        {showQuality && akanDitahan && (
          <p data-testid="ins-will-hold-warning" className="notice-bar warning"><span>Barang ini akan ditahan. Roll belum boleh masuk rak sampai MD Quality atau manajer melepasnya.</span></p>
        )}
      </div>
    </FormModal>
  );
}
