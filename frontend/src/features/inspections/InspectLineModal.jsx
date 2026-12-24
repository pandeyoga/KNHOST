/**
 * InspectLineModal — FASE I · **isi hasil pemeriksaan SATU baris** (pop-up).
 *
 * Yang diketik petugas hanya KENYATAAN: cacat yang dilihat (4-point), gramasi & lebar
 * hasil ukur, lalu hasil banding terhadap sample yang di-ACC (warna & handfeel).
 * Poin cacat dan grade **tidak diisi di sini** — keduanya dihitung server
 * (`qc_inspection_service` → `grade_service`). Kalau layar boleh mengirimnya, lahir
 * sumber kebenaran kedua yang tidak pernah cocok dengan roll-nya (§3.4 rencana).
 *
 * Angka poin yang tampil di bawah hanya **pratinjau aritmetika yang sama** (nilai ×
 * jumlah) supaya petugas tahu akibat isiannya sebelum menyimpan; yang disimpan tetap
 * hitungan server, dan panel rincian menampilkan hasil dari server itu.
 */
import { useEffect, useMemo, useState } from "react";
import { Ruler } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import QtyDual from "../../components/QtyDual";
import MdqCutBox from "./MdqCutBox";
import { apiText, inspectLine, INS_COLOR_LABEL, INS_HANDFEEL_LABEL } from "./inspectionsApi";
import IntervalDefectGrid from "./IntervalDefectGrid";
import Qc2FateFields, { qc2FromLine, qc2Payload, qc2Problem, QC2_KOSONG, useQc2Spk } from "./Qc2FateFields";   // RQC-T13
import { roleLabel } from "../../config/roles";
import useGrades, { GradeLoadNote } from "../../hooks/useGrades";   // FIX-8 (UI-49) — galat grade terlihat

// Nilai poin 4-point yang sah (D-01): 1 · 2 · 3 · 4 — makin panjang cacatnya, makin besar.
const POINT_ROWS = [
  { value: 1, label: "1 poin", hint: "cacat sampai 3 inci" },
  { value: 2, label: "2 poin", hint: "3–6 inci" },
  { value: 3, label: "3 poin", hint: "6–9 inci" },
  { value: 4, label: "4 poin", hint: "lebih dari 9 inci / lubang" },
];

const KOSONG = { 1: "", 2: "", 3: "", 4: "" };

// PR-T7 — nama bagian periksa memakai label peran dari registry (penjaga INV-ROLE-01 kini mengenal 13 peran).
const PART_TITLE = { md_quality: `${roleLabel("md_quality")} · warna & handfeel`, qc: `${roleLabel("qc")} · 4-point & ukur`, "": "Hasil periksa" };
// 23 Okt — SPK retur pelanggan: kondisi & qty aktual per roll ikut diisi (hasilnya menjadi hasil retur saat SPK ditutup).
const RETURN_CONDITIONS = [{ value: "ok", label: "Baik" }, { value: "minor", label: "Cacat ringan" }, { value: "damaged", label: "Rusak" }];

export default function InspectLineModal({ open, onClose, doc, line, meta, onSaved, part = "" }) {
  const showQuality = part !== "qc";
  const showQc = part !== "md_quality";
  const isReturn = doc?.kind === "return_customer";
  const [counts, setCounts] = useState(KOSONG);
  const [ivRows, setIvRows] = useState([]);
  const [inspectLen, setInspectLen] = useState("");
  const [form, setForm] = useState({
    gsm_actual: "", width_actual: "", color_result: "", handfeel_result: "",
    handfeel_score: "", delta_e: "", remark: "", grade: "", condition: "ok", actual_qty: "",
  });
  // FIX-8 (B1b UI-49) — dulu `.catch(() => setGrades([]))`: 403 grade_master.view (peran gudang) = pemilih kosong diam.
  const { grades, error: gradesError } = useGrades();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const qc2 = useQc2Spk(doc, open, line) && isReturn;   // RQC-T13 — SPK retur pemeriksaan dua tahap
  const [qc2v, setQc2v] = useState(QC2_KOSONG);

  // Isi ulang setiap kali baris berganti — tanpa ini hasil roll sebelumnya
  // “menempel” di form roll berikutnya (kelas bug yang paling mudah lolos uji).
  useEffect(() => {
    if (!open || !line) return;
    // Buka ulang baris yang sudah diinspeksi → muat hasil tersimpan (bukan form kosong yang menimpa data).
    const saved = line.defects || [];
    const c = { ...KOSONG };
    const bare = (d) => d.interval == null && !d.code && !d.note;   // ringkasan cepat = tanpa posisi/kode/keterangan
    saved.filter(bare).forEach((d) => { c[d.point_value] = String((Number(c[d.point_value]) || 0) + Number(d.count || 0)); });
    setCounts(c);
    setIvRows(saved.filter((d) => !bare(d)).map((d) => ({ interval: d.interval ?? "", code: d.code || "", point_value: d.point_value, count: d.count, note: d.note || "" })));
    setInspectLen(line.inspect_form?.inspect_length_yard ?? "");
    setForm({
      gsm_actual: line.gsm_actual ?? "",
      width_actual: line.width_actual ?? "",
      color_result: line.color_result || "",
      handfeel_result: line.handfeel_result || "",
      handfeel_score: line.handfeel_score ?? "",
      delta_e: line.delta_e ?? "",
      // Trial 22 Okt (F4) — catatan MD Quality & QC terpisah (dulu satu kolom → saling menimpa).
      remark: (part === "md_quality" ? line.md_remark : part === "qc" ? line.qc_remark : line.remark) || line.remark || "",
      grade: line.grade_rule?.grade_source === "user" ? (line.grade || line.grade_after || "") : "",
      condition: line.condition || line.claim?.condition || "ok",
      actual_qty: line.actual_qty ?? line.quantity ?? "",
    });
    setQc2v(qc2FromLine(line));
    setErr("");
  }, [open, line, part]);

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
  async function simpan() {
    if (!line) return;
    if ((line.roll_id || isReturn) && showQc && !gradeAuto && !form.grade) { setErr("Pilih grade roll — grade ditentukan petugas QC dari total poin."); return; }
    if (qc2 && showQc) { const m = qc2Problem(qc2v, form.actual_qty); if (m) { setErr(m); return; } }   // RQC-T13
    setBusy(true); setErr("");
    try {
      const defects = POINT_ROWS
        .filter((r) => Number(counts[r.value]) > 0)
        .map((r) => ({ point_value: r.value, count: Number(counts[r.value]) }))
        .concat(ivRows.filter((r) => Number(r.count) > 0).map((r) => ({ ...r, count: Number(r.count), interval: r.interval === "" ? null : r.interval })));
      const fresh = await inspectLine(doc.id, line.id, {
        part,
        defects,
        inspect_length_yard: inspectLen === "" ? null : Number(inspectLen),
        gsm_actual: form.gsm_actual === "" ? null : Number(form.gsm_actual),
        width_actual: form.width_actual === "" ? null : Number(form.width_actual),
        color_result: form.color_result,
        handfeel_result: form.handfeel_result,
        handfeel_score: form.handfeel_score === "" ? null : Number(form.handfeel_score),
        delta_e: form.delta_e === "" ? null : Number(form.delta_e),
        grade: form.grade || "",
        remark: form.remark,
        ...(isReturn && showQc ? { condition: form.condition, actual_qty: form.actual_qty === "" ? null : Number(form.actual_qty) } : {}),
        ...(qc2 && showQc ? qc2Payload(qc2v) : {}),   // RQC-T13
      });
      onSaved?.(fresh);
    } catch (e) {
      setErr(apiText(e, "Gagal menyimpan hasil pemeriksaan."));
    } finally { setBusy(false); }
  }

  if (!line) return null;

  return (
    <FormModal
      open={open} onClose={onClose}
      title={`${PART_TITLE[part] || PART_TITLE[""]} · ${line.roll_no || line.sku || "barang retur"}`}
      subtitle={doc?.baseline_sample_number
        ? `Dibandingkan dengan sample yang di-ACC: ${doc.baseline_sample_number}${doc.baseline_color ? ` · ${doc.baseline_color}` : ""}`
        : "Belum ada sample ACC untuk barang ini — hasil warna & handfeel dicatat sebagai pengamatan"}
      icon={Ruler} size="lg" testId="ins-line-modal"
      onSubmit={simpan} submitLabel="Simpan hasil" busy={busy} error={err}
      submitTestId="ins-line-submit"
    >
      <div className="grid gap-3">
        {part !== "qc" && <MdqCutBox doc={doc} line={line} />}
        <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-3 py-2">
          <p className="text-fs-12 text-kn-text-2">
            {line.article || "—"}{line.lot ? ` · lot ${line.lot}` : ""}
            {line.dye_lot ? ` · dye lot ${line.dye_lot}` : ""}
          </p>
          <p className="mt-0.5 text-fs-12 font-semibold text-kn-text">
            <QtyDual rolls={line.qty_rolls} measure={line.quantity} unit={line.unit}
              testId="ins-line-modal-qty" />
            {line.gsm_standard ? <span className="ml-2 text-fs-12 font-normal text-kn-text-2">
              standar {line.gsm_standard} g/m²
              {line.width_standard ? ` · ${line.width_standard} cm` : ""}
            </span> : null}
          </p>
        </div>

        {isReturn && line.claim && (
          <div className="rounded-lg border border-kn-warning-text bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="ins-return-claim">
            <b>Klaim pelanggan:</b> {line.claim.reason || "—"}
            {line.claim.condition === "damaged" ? " · dilaporkan rusak" : ""}
            {line.claim.hangtag_missing ? " · hangtag hilang" : ""}
            {line.claim.cut_by_customer ? " · sudah dipotong pelanggan" : ""}
          </div>
        )}

        {/* Cacat 4-point — hanya untuk baris yang menunjuk ROLL fisik */}
        {line.roll_id && showQc ? (
          <div>
            <IntervalDefectGrid length={inspectLen} setLength={setInspectLen} rows={ivRows} setRows={setIvRows}
              stockUnit={line.unit} stockQty={line.quantity}
              intervalYard={policy.inspection_points?.interval_yard}
              minPoints={policy.inspection_points?.min_points} />{/* KF-T7 — titik inspeksi dari Pengaturan */}
            <span className="field-label mt-2 block">Ringkasan cepat tanpa posisi (jumlah per nilai poin)</span>
            <div className="grid gap-2 sm:grid-cols-4">
              {POINT_ROWS.map((r) => (
                <label key={r.value} className="block">
                  <span className="block text-fs-12 text-kn-text-2">
                    {r.label} <span className="text-kn-text-2">({r.hint})</span>
                  </span>
                  <input data-testid={`ins-defect-${r.value}`} type="number" min="0"
                    className="field" value={counts[r.value]}
                    onChange={(e) => setCounts((c) => ({ ...c, [r.value]: e.target.value }))} />
                </label>
              ))}
            </div>
            <p data-testid="ins-points-preview" className="mt-1 text-fs-12 text-kn-text-2">
              Total poin: <strong className="tabular-nums">{previewPoints}</strong>{" "}
              — kode cacat, poin & grade diisi petugas.{gradeAuto ? " Bila grade dikosongkan, sistem memakai saran dari total poin." : " Grade ditentukan petugas dari total poin — sistem tidak mengisi otomatis."}
            </p>
            <div className="mt-2 flex items-center gap-2 text-fs-12">Grade hasil QC
              <div className="w-48"><KNSelect data-testid="ins-grade-input" className="field" value={form.grade} onValueChange={(v) => set({ grade: v })}
                placeholder="Pilih grade…"
                options={[...(gradeAuto ? [{ value: "", label: "— saran sistem —" }] : []), ...grades.map((g) => ({ value: g.code, label: g.name?.startsWith(g.code) ? g.name : `${g.code} · ${g.name}` }))]} /></div>
            </div>
            <GradeLoadNote error={gradesError} testId="ins-grade-load-note" />
          </div>
        ) : !showQc ? null : isReturn ? (
          <div className="flex items-center gap-2 text-fs-12" data-testid="ins-line-no-roll">Grade barang retur
            <div className="w-48"><KNSelect data-testid="ins-grade-input" className="field" value={form.grade} onValueChange={(v) => set({ grade: v })}
              placeholder="Pilih grade…" options={grades.map((g) => ({ value: g.code, label: g.name?.startsWith(g.code) ? g.name : `${g.code} · ${g.name}` }))} /></div>
            <GradeLoadNote error={gradesError} testId="ins-grade-load-note-return" />
          </div>
        ) : (
          <p data-testid="ins-line-no-roll" className="text-fs-12 text-kn-text-2">
            Baris retur tidak menunjuk roll gudang, jadi tidak ada perhitungan poin cacat
            di sini. Hasil per barang retur tetap tercatat di dokumen returnya.
          </p>
        )}

        {isReturn && showQc && (
          <div className="grid gap-3 sm:grid-cols-2" data-testid="ins-return-fields">
            <label className="block">
              <span className="field-label">Kondisi hasil QC</span>
              <KNSelect data-testid="ins-return-condition" className="field" value={form.condition} searchable={false}
                onValueChange={(v) => set({ condition: v })} options={RETURN_CONDITIONS} />
            </label>
            <label className="block">
              <span className="field-label">Qty aktual hasil ukur ({line.unit})</span>
              <input data-testid="ins-return-actual" type="number" min="0" step="0.01" className="field text-right tabular-nums"
                value={form.actual_qty} onChange={(e) => set({ actual_qty: e.target.value })} />
            </label>
          </div>
        )}

        {qc2 && showQc && <Qc2FateFields value={qc2v} onChange={setQc2v} actualQty={form.actual_qty} />}

        <div className="grid gap-3 sm:grid-cols-2">
          {showQuality && (<>
          <label className="block">
            <span className="field-label">Hasil banding WARNA</span>
            <KNSelect data-testid="ins-color-select" value={form.color_result}
              onValueChange={(v) => set({ color_result: v })} options={colorOptions}
              className="field" placeholder="Pilih hasil warna" />
          </label>
          <label className="block">
            <span className="field-label">Hasil banding HANDFEEL</span>
            <KNSelect data-testid="ins-handfeel-select" value={form.handfeel_result}
              onValueChange={(v) => set({ handfeel_result: v })} options={handfeelOptions}
              className="field" placeholder="Pilih hasil handfeel" />
          </label>
          <label className="block">
            <span className="field-label">Selisih warna ΔE (opsional)</span>
            <input data-testid="ins-delta-e" type="number" step="0.1" min="0" className="field"
              value={form.delta_e} onChange={(e) => set({ delta_e: e.target.value })}
              placeholder="mis. 1.8" />
          </label>
          <label className="block">
            <span className="field-label">Skor handfeel (1–5)</span>
            <input data-testid="ins-handfeel-score" type="number" min="1" max="5" className="field"
              value={form.handfeel_score}
              onChange={(e) => set({ handfeel_score: e.target.value })} />
          </label>
          </>)}
          {line.roll_id && showQc ? (
            <>
              <label className="block">
                <span className="field-label">Gramasi aktual (g/m²)</span>
                <input data-testid="ins-gsm-actual" type="number" step="0.1" className="field"
                  value={form.gsm_actual} onChange={(e) => set({ gsm_actual: e.target.value })} />
              </label>
              <label className="block">
                <span className="field-label">Lebar aktual (cm)</span>
                <input data-testid="ins-width-actual" type="number" step="0.1" className="field"
                  value={form.width_actual}
                  onChange={(e) => set({ width_actual: e.target.value })} />
              </label>
            </>
          ) : null}
          <label className="block sm:col-span-2">
            <span className="field-label">Catatan pemeriksaan</span>
            <textarea data-testid="ins-line-remark" className="field" rows={2}
              placeholder="mis. Shade lebih tua dari sample pada 2 meter awal."
              value={form.remark} onChange={(e) => set({ remark: e.target.value })} />
          </label>
        </div>

        {showQuality && akanDitahan && (
          <p data-testid="ins-will-hold-warning"
            className="rounded-md border border-kn-warning-text bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
            Dengan kebijakan yang berlaku, hasil ini akan <strong>MENAHAN</strong> barang:
            roll tidak boleh ditempatkan ke rak sampai MD Quality (atau manajer) melepasnya ber-alasan.
          </p>
        )}
      </div>
    </FormModal>
  );
}
