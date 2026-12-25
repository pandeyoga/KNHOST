import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Ruler } from "lucide-react";
import { formatQty } from "../../utils/formatters";
import DecimalInput from "../../components/DecimalInput";
import RollGradePanel from "./RollGradePanel";
import RollHoldControl from "./inventory/RollHoldControl";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana baku
import { LEGACY_TONE } from "../../utils/statusVocab";
import { apiErrorText } from "../../utils/apiError";
import { Angka, Bagian, Isian } from "../purchasing/daftarBagian";
import { GradeLoadNote } from "../../hooks/useGrades";
import { tampilAngka } from "../../utils/decimalInput";   // FIX-8 (UI-49) — 403 Master Grade ≠ "tidak ada grade"

/**
 * RollInspectionModal (Fase 6.2) — periksa tiap roll yang ditahan: jumlah cacat menurut panjangnya (cara 4 titik), gsm dan
 * lebar sebenarnya, lot, lalu grade. Poin = nilai cacat × jumlahnya; batas poin tiap grade dari Pusat Pengaturan.
 *
 * Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (tanpa kaki: tiap roll punya tombol simpannya).
 * Layar penuh di HP; Esc berlapis (panel Grade / dialog Tahan di atasnya menutup dirinya dulu); klik latar tidak
 * membuang isian. Testid `roll-inspection-modal`, `roll-inspect-thresholds`, `roll-*` per roll tetap.
 */
const POINT_LEVELS = [
  { pv: 1, label: "Sampai 3 inci, 1 poin" },
  { pv: 2, label: "3–6 inci, 2 poin" },
  { pv: 3, label: "6–9 inci, 3 poin" },
  { pv: 4, label: "Lebih dari 9 inci, 4 poin" },
];

export default function RollInspectionModal({ taskId, taskLabel, entityId, currentUser, onClose, onDone }) {
  const [rolls, setRolls] = useState([]);
  // Fase A · D-01 — ambang 5 tingkat (A|A1|A2|B|BS); a1/a2 di-interpolasi backend
  // bila konfigurasi lama hanya berisi a_max & b_max.
  const [thresholds, setThresholds] = useState({ a_max: 20, a1_max: 26.67, a2_max: 33.33, b_max: 40 });
  const [gradePanelRoll, setGradePanelRoll] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [openRoll, setOpenRoll] = useState(null);
  const [form, setForm] = useState({});       // pv -> count
  const [gsm, setGsm] = useState("");
  const [width, setWidth] = useState("");
  const [note, setNote] = useState("");
  // FASE C (D-10) — inspeksi = titik input lot kedua (lot supplier & dye lot/shade)
  const [lotDraft, setLotDraft] = useState({ supplier_lot: "", dye_lot: "", shade_ref: "" });
  const [lotSettings, setLotSettings] = useState(null);
  const [lotWarnings, setLotWarnings] = useState([]);
  const [busy, setBusy] = useState(false);
  // Trial 22 Okt (F5) — grade roll diisi petugas QC (wajib selama `qc.grade_from_points` mati).
  const [grade, setGrade] = useState("");
  const [grades, setGrades] = useState([]);
  const [gradesError, setGradesError] = useState(null);

  useEffect(() => { load(); }, [taskId]); // eslint-disable-line

  async function load() {
    setLoading(true);
    try {
      const params = (entityId && entityId !== "all") ? { entity_id: entityId } : {};
      const [r, t, ls, gr] = await Promise.all([
        axios.get(`${API}/inbound/qc/tasks/${taskId}/rolls`),
        axios.get(`${API}/qc/grade-thresholds`, { params }).catch(() => ({ data: { a_max: 20, b_max: 40 } })),
        axios.get(`${API}/lots/settings`).catch(() => ({ data: { enforcement_mode: "warn",
          require_supplier_lot: true, require_dye_lot: true } })),
        axios.get(`${API}/master/grades`).catch((e) => ({ data: [], error: e })),   // FIX-8 (UI-49) — galat dibawa
      ]);
      setGrades((gr.data || []).filter((g) => g.active !== false));
      setGradesError(gr.error || null);
      setRolls(Array.isArray(r.data) ? r.data : []);
      setThresholds(t.data || { a_max: 20, b_max: 40 });
      setLotSettings(ls.data || null);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Roll belum bisa dimuat."));
    } finally { setLoading(false); }
  }

  function openForm(roll) {
    setOpenRoll(roll.id);
    const insp = roll.inspection || {};
    const f = {};
    (insp.defects || []).forEach((d) => { f[d.point_value] = d.count; });
    setForm(f);
    setGsm(insp.gsm_actual ?? "");
    setWidth(insp.width_actual ?? "");
    setNote(insp.note || "");
    setGrade(insp.rule?.grade_source === "user" ? (roll.grade || "") : "");
    setLotWarnings([]);
    setLotDraft({
      supplier_lot: roll.supplier_lot || "",
      dye_lot: roll.dye_lot || "",
      shade_ref: roll.shade_ref || "",
    });
  }

  const points = useMemo(
    () => POINT_LEVELS.reduce((s, lv) => s + lv.pv * (Number(form[lv.pv]) || 0), 0), [form]);
  // Fase A · D-01 — prediksi grade 5 tingkat sesuai ambang server.
  const predictedGrade = points <= thresholds.a_max ? "A"
    : points <= (thresholds.a1_max ?? thresholds.a_max) ? "A1"
    : points <= (thresholds.a2_max ?? thresholds.b_max) ? "A2"
    : points <= thresholds.b_max ? "B" : "BS";

  async function save(rollId) {
    if (!thresholds.grade_auto && !grade) { setError("Pilih grade roll dulu."); return; }
    setBusy(true);
    try {
      const defects = POINT_LEVELS
        .filter((lv) => Number(form[lv.pv]) > 0)
        .map((lv) => ({ point_value: lv.pv, count: Number(form[lv.pv]) }));
      // PS-15 — kirim apa adanya (boleh "182,5"); backend memakai parse_decimal.
      // FASE C — lot supplier / dye lot / shade ikut disimpan ke lot (SSOT).
      const res = await axios.post(`${API}/inbound/rolls/${rollId}/inspect`, {
        defects, gsm_actual: gsm === "" ? null : gsm,
        width_actual: width === "" ? null : width, note,
        supplier_lot: lotDraft.supplier_lot || "",
        dye_lot: lotDraft.dye_lot || "",
        shade_ref: lotDraft.shade_ref || "",
        grade,
      });
      setLotWarnings(res.data?.lot_warnings || []);
      setOpenRoll(null);
      await load();
      onDone?.();
    } catch (e) {
      setError(apiErrorText(e, "Hasil pemeriksaan belum tersimpan."));
    } finally { setBusy(false); }
  }

  const gradeTone = (g) => (g === "A" || g === "A1") ? "pill-success"
    : (g === "A2" || g === "B") ? "pill-warning" : g === "BS" ? "pill-danger" : "pill-muted";

  const blokir = lotSettings?.enforcement_mode === "block";

  return (
    <>
      <FormModal open onClose={onClose} size="lg" icon={Ruler} testId="roll-inspection-modal" title="Periksa per roll" subtitle={taskLabel}>
        <div className="grid gap-3">
          {error && <ErrorNotice message={error} onDismiss={() => setError("")} testId="roll-inspect-error" />}
          <GradeLoadNote error={gradesError} testId="roll-inspect-grade-load-note" />
          <p className="text-fs-12 text-kn-text-2" data-testid="roll-inspect-thresholds">
            Batas poin tiap grade: A sampai {formatQty(thresholds.a_max)}, A1 sampai {formatQty(thresholds.a1_max)}, A2 sampai {formatQty(thresholds.a2_max)}, B sampai {formatQty(thresholds.b_max)}, lebih dari itu BS.
          </p>
          {loading ? (
            <p className="py-10 text-center text-fs-14 text-kn-text-2">Memuat roll…</p>
          ) : rolls.length === 0 ? (
            <p className="py-10 text-center text-fs-14 text-kn-text-2" data-testid="roll-inspect-empty">Tidak ada roll yang ditahan untuk barang ini.</p>
          ) : (
            <div className="border-t border-kn-divider">
              {rolls.map((roll) => (
                <div key={roll.id} data-testid={`roll-card-${roll.id}`} className="border-b border-kn-row py-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 basis-56">
                      <p className="flex flex-wrap items-center gap-2 text-fs-14 font-semibold">{roll.roll_no}
                        {roll.grade && <StatusBadge tone={LEGACY_TONE[gradeTone(roll.grade)]} icon="tag" testId={`roll-grade-${roll.id}`}>Grade {roll.grade}</StatusBadge>}
                        {roll.status === "blocked" && <StatusBadge status="blocked" icon="pause" testId={`roll-held-badge-${roll.id}`}>Ditahan</StatusBadge>}
                        {roll.inspected && <span className="font-normal text-kn-text-2">sudah diperiksa{roll.inspection?.points != null ? `, ${formatQty(roll.inspection.points)} poin` : ""}</span>}
                      </p>
                      {roll.status === "blocked" && roll.hold?.reason && <p className="text-fs-12 text-kn-warning-text" data-testid={`roll-held-reason-${roll.id}`}>Ditahan: {roll.hold.reason}</p>}
                      <p className="text-fs-12 text-kn-text-2">
                        {[`${formatQty(roll.length_initial)} ${roll.unit}`, roll.gsm_standard && `standar ${formatQty(roll.gsm_standard)} gsm`, roll.width_standard && `lebar ${formatQty(roll.width_standard)} cm`].filter(Boolean).join(", ")}
                      </p>
                      <p className="text-fs-12 text-kn-text-2" data-testid={`roll-lot-info-${roll.id}`}>
                        {roll.lot_number ? `Lot ${roll.lot_number}` : "Tanpa lot"}, lot pemasok {roll.supplier_lot || "belum diisi"}, dye lot {roll.dye_lot || "belum diisi"}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <RollHoldControl roll={roll} onChanged={load} size="md" />
                      <Button testId={`roll-grade-history-btn-${roll.id}`} title="Riwayat dan ganti grade" onClick={() => setGradePanelRoll(roll)}>Grade</Button>
                      <Button testId={`roll-inspect-btn-${roll.id}`} onClick={() => (openRoll === roll.id ? setOpenRoll(null) : openForm(roll))}>{openRoll === roll.id ? "Tutup" : roll.inspected ? "Ubah" : "Periksa"}</Button>
                    </div>
                  </div>

                  {openRoll === roll.id && (
                    <div className="mt-3 grid gap-4 rounded-md bg-kn-neutral-soft p-3" data-testid={`roll-inspect-form-${roll.id}`}>
                      <Bagian judul="Jumlah cacat menurut panjangnya" kanan={<span className="text-fs-14">Total <b className="tabular-nums" data-testid={`roll-points-${roll.id}`}>{points}</b> poin</span>}>
                        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                          {POINT_LEVELS.map((lv) => (
                            <Isian key={lv.pv} label={lv.label}><Angka penuh min="0" label={lv.label} testId={`roll-defect-${lv.pv}`} value={form[lv.pv] ?? ""} placeholder="0" onChange={(v) => setForm((f) => ({ ...f, [lv.pv]: v }))} /></Isian>
                          ))}
                        </div>
                      </Bagian>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <Isian label="Gsm sebenarnya"><DecimalInput data-testid={`roll-gsm-${roll.id}`} value={gsm} onChange={setGsm} min={0} placeholder={tampilAngka(roll.gsm_standard)} /></Isian>
                        <Isian label="Lebar sebenarnya, cm"><DecimalInput data-testid={`roll-width-${roll.id}`} value={width} onChange={setWidth} min={0} placeholder={tampilAngka(roll.width_standard)} /></Isian>
                        <Isian label="Catatan"><input value={note} onChange={(e) => setNote(e.target.value)} className="field" placeholder="Boleh kosong" /></Isian>
                      </div>
                      {/* FASE C (D-10) — lengkapi identitas lot saat pemeriksaan (PS-10) */}
                      <div data-testid={`roll-lot-fields-${roll.id}`}>
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <Isian label={`Lot pemasok${blokir ? " *" : ""}`}><input data-testid={`roll-supplier-lot-${roll.id}`} className="field" value={lotDraft.supplier_lot} placeholder="Contoh: SUP-2024-118" onChange={(e) => setLotDraft({ ...lotDraft, supplier_lot: e.target.value })} /></Isian>
                          <Isian label={`Dye lot${blokir ? " *" : ""}`}><input data-testid={`roll-dye-lot-${roll.id}`} className="field" value={lotDraft.dye_lot} placeholder="Contoh: DL-RED-01" onChange={(e) => setLotDraft({ ...lotDraft, dye_lot: e.target.value })} /></Isian>
                          <Isian label="Acuan warna"><input data-testid={`roll-shade-ref-${roll.id}`} className="field" value={lotDraft.shade_ref} placeholder="Contoh: SHADE-A" onChange={(e) => setLotDraft({ ...lotDraft, shade_ref: e.target.value })} /></Isian>
                        </div>
                        {!blokir && <p className="mt-1 text-fs-12 text-kn-text-2">Lot boleh kosong, tetapi sebaiknya diisi supaya warna satu lot mudah dilacak.</p>}
                        {lotWarnings.length > 0 && <div className="mt-1" data-testid={`roll-lot-warnings-${roll.id}`}>{lotWarnings.map((w) => <p key={w} className="text-fs-12 text-kn-warning-text">{w}</p>)}</div>}
                      </div>
                      <div className="flex flex-wrap items-end justify-between gap-3">
                        <Isian label="Grade" className="min-w-44"><KNSelect data-testid={`roll-grade-input-${roll.id}`} className="field" value={grade} onValueChange={setGrade} aria-label="Grade"
                          options={[{ value: "", label: thresholds.grade_auto ? `Menurut poin: ${predictedGrade}` : "Pilih grade" }, ...grades.map((g) => ({ value: g.code, label: g.code }))]} /></Isian>
                        <Button jenis="utama" testId={`roll-inspect-save-${roll.id}`} sibuk={busy} onClick={() => save(roll.id)}>Simpan hasil</Button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </FormModal>
      {gradePanelRoll && (
        <RollGradePanel rollId={gradePanelRoll.id} rollNo={gradePanelRoll.roll_no}
          currentUser={currentUser} onClose={() => setGradePanelRoll(null)}
          onChanged={() => { load(); onDone?.(); }} />
      )}
    </>
  );
}
