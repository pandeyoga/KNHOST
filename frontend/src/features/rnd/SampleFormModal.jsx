/**
 * SampleFormModal — buat permintaan Labdip / Handfeel / Proofing.
 * 1 sample = 1 SPESIFIKASI (wajib; menggantikan tab Spesifikasi terpisah) — selalu dibuat baru bersama sample:
 *   spesifikasi barang yang dituju (wajib, ikut jenis), lalu permintaan untuk pemasok dan kapan dibutuhkan.
 * Uji bertahap di kain yang sama → tambah JENIS ke permintaan yang sama (tombol "Tambah jenis" di rincian), bukan permintaan baru.
 */
import { useEffect, useState } from "react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import DecimalInput from "../../components/DecimalInput";
import useCatalogMasters from "../../hooks/useCatalogMasters";
import axios, { API } from "../../services/apiClient";
import { createSample, listColors, listDesigns, listSamples, rndMeta, sampleTypes } from "./rndApi";
import { errMsg } from "./rndMeta";
import { Field, Hint, PilihBanyak, PilihSatu } from "./RndField";
import SampleSpecFields, { EMPTY_SPEC, buildSpecPayload, specProblems, toTarget } from "./SampleSpecFields";
import { emptyColor } from "./ColorTargetsEditor";
import ExistingSkuSection from "./ExistingSkuSection";
import { measurementMeta, typeLabel, typeMeta } from "./sampleTypeMeta";
import { REASON_MIN_LENGTH } from "../../services/confirmService";
import { formatQty } from "../../utils/formatters";

const listBaseFabrics = () => axios.get(`${API}/rnd/base-fabrics`).then((r) => r.data?.items || []);
// UAT 24 Okt (audit UI tahap 2) — G5-44: contoh isian per jenis (dulu Handfeel/Proofing/Uji ulang memakai contoh labdip
// "Labdip Katun Combed…", "ΔE 1.5").
const PLACEHOLDERS = {
  labdip: { title: "Contoh: Labdip katun combed 150 gsm biru dongker", brief: "Contoh: cocokkan warna target, kirim contoh kain 3 meter" },
  handfeel: { title: "Contoh: Handfeel rayon twill 180 gsm", brief: "Contoh: rasa lembut dan jatuh seperti kain acuan, kirim 3 meter" },
  proofing: { title: "Contoh: Proofing motif Kawung katun 150 gsm", brief: "Contoh: cetak satu ulangan motif penuh, kirim foto dan 1 meter" },
  existing: { title: "Contoh: Uji ulang barang dari pemasok baru", brief: "Contoh: bandingkan warna dan rasa kainnya dengan barang sekarang, kirim 3 meter" },
  other: { title: "Contoh: Sample katun 150 gsm", brief: "Contoh: yang harus dicocokkan pemasok dan jumlah kirimannya" },
};
const hasAcc = (s, code) => s.status === "decided" || (s.rounds || []).some((r) => r.result === "acc" && (!r.type_code || r.type_code === code));

export default function SampleFormModal({ selectedEntity, prefill, lockType = "", purpose = "", onClose, onSaved }) {
  const [colors, setColors] = useState([]);
  const [designs, setDesigns] = useState([]);
  // UAT 24 Okt (P4.2/P4.3/P4.8) — handfeel induk (labdip produk baru), warna labdip berkelompok, kain dasar lolos.
  const [handfeels, setHandfeels] = useState([]);
  const [parentId, setParentId] = useState(prefill?.parent_sample_id || "");
  // Keputusan pemilik K-16 (26 Okt) — labdip produk baru TANPA handfeel ACC boleh, dengan peringatan + alasan wajib.
  const [skipParent, setSkipParent] = useState(false);
  const [skipReason, setSkipReason] = useState("");
  const [baseFabricWhy, setBaseFabricWhy] = useState("");   // MP-T3 (K-72)
  const [colorTargets, setColorTargets] = useState(prefill?.color_id ? [{ ...emptyColor(), color_id: prefill.color_id }] : [emptyColor()]);
  const [passed, setPassed] = useState(null);
  const [policy, setPolicy] = useState({});
  const [types, setTypes] = useState([]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [f, setF] = useState({
    sample_types: prefill?.sample_types || (prefill?.sample_type ? [prefill.sample_type] : (lockType ? [lockType] : [])),
    title: "", brief: "",
    color_id: prefill?.color_id || "", design_id: prefill?.design_id || "",
    so_id: prefill?.so_id || "", line_code: prefill?.line_code || "",
    target_date: "", qty_requested: "3", unit: "meter",
  });
  const [touched, setTouched] = useState(false);
  const set = (k, v) => { setTouched(true); setF((p) => ({ ...p, [k]: v })); };
  const masters = useCatalogMasters({ current: { base_unit: f.unit } });
  const [catalog, setCatalog] = useState({});
  const [sp, setSp] = useState(EMPTY_SPEC);
  const [mode, setMode] = useState(purpose === "revalidation" ? "existing" : "new");
  const [existing, setExisting] = useState(null);
  const [reval, setReval] = useState({ supplierId: "", reason: "" });
  const isExisting = mode === "existing";
  useEffect(() => {   // UAT 24 Okt (P5.2) — SKU yang diuji ulang terisi dari tautan "Uji ulang SKU ini"
    if (!prefill?.product?.id) return;
    setMode("existing");
    setExisting(prefill.product);
  }, [prefill?.product]);

  useEffect(() => {
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    listColors().then((c) => setColors(Array.isArray(c) ? c : c?.items || [])).catch(() => {});
    listDesigns().then((d) => setDesigns(Array.isArray(d) ? d : d?.items || [])).catch(() => {});
    rndMeta(params).then((m) => setPolicy(m?.policy || {})).catch(() => {});
    listSamples({ ...params, sample_type: "handfeel", purpose: "new_development", limit: 200 })
      .then((r) => setHandfeels((r?.items || []).filter((s) => hasAcc(s, "handfeel")))).catch(() => {});
  }, [selectedEntity]);

  useEffect(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    if (f.line_code) p.line = f.line_code;
    sampleTypes(p).then((rows) => setTypes(Array.isArray(rows) ? rows : [])).catch(() => {});
  }, [selectedEntity, f.line_code]);

  useEffect(() => {
    if (f.sample_types.length || types.length === 0) return;
    if (prefill?.need_design !== undefined) {
      const hit = types.find((t) => Boolean(t.requires_design) === Boolean(prefill.need_design));
      if (hit) setF((p) => ({ ...p, sample_types: [hit.value] }));   // otomatis, bukan isian pengguna
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [types]);

  const toggleType = (code) => setF((p) => ({
    ...p, sample_types: p.sample_types.includes(code) ? p.sample_types.filter((x) => x !== code) : [...p.sample_types, code],
  }));

  const needDesign = f.sample_types.some((c) => typeMeta(c, types).requires_design);
  const isLabdip = f.sample_types.includes("labdip");
  const needParent = isLabdip && !f.sample_types.includes("handfeel") && policy.require_stage_chain !== false && !prefill?.special_order_id;
  useEffect(() => {
    if (needDesign && passed === null && policy.require_stage_chain !== false) {
      listBaseFabrics().then((rows) => setPassed(new Set(rows.map((t) => t.id)))).catch(() => setPassed(new Set()));
    }
  }, [needDesign, passed, policy.require_stage_chain]);
  const skipOk = skipParent && skipReason.trim().length >= REASON_MIN_LENGTH;
  const problems = [...specProblems({ sp, catalog, f, sampleTypes: f.sample_types, types, colorTargets: isLabdip ? colorTargets : null }),
    ...(needParent && !parentId && !skipParent ? ["handfeel yang sudah ACC"] : []),
    ...(needParent && !parentId && skipParent && !skipOk ? [`alasan lanjut tanpa handfeel (minimal ${REASON_MIN_LENGTH} huruf)`] : [])];
  const titleOk = f.title.trim().length > 0;
  const typesOk = f.sample_types.length > 0;
  // K-14 (26 Okt) — alasan minimum seragam 5 huruf (server `rnd_revalidation_service.prepare` sama).
  const existingOk = !!existing && typesOk && !!reval.supplierId && reval.reason.trim().length >= REASON_MIN_LENGTH;
  const canSave = isExisting ? existingOk : titleOk && typesOk && problems.length === 0;

  const submit = async () => {
    setErr(""); setSaving(true);
    try {
      const base = {
        sample_types: f.sample_types, title: f.title, brief: f.brief, so_id: f.so_id,
        target_date: f.target_date, qty_requested: f.qty_requested || 0, unit: f.unit,
      };
      const targets = isLabdip ? colorTargets.map(toTarget) : [];
      const created = await createSample(isExisting ? {
        ...base, product_id: existing.id, unit: existing.base_unit || f.unit,
        revalidation_supplier_id: reval.supplierId, revalidation_reason: reval.reason,
      } : {
        ...base, color_target: targets[0] || (f.color_id ? { color_id: f.color_id } : {}), color_targets: targets,
        design_id: needDesign ? f.design_id : "", line_code: f.line_code, parent_sample_id: needParent || parentId ? parentId : "",
        chain_override_reason: needParent && !parentId && skipParent ? skipReason.trim() : "",
        base_fabric_override_reason: needDesign ? baseFabricWhy.trim() : "",
        special_order_id: prefill?.special_order_id || "",
        spec: buildSpecPayload({ sp, catalog, f, sampleTypes: f.sample_types, colorTargets: isLabdip ? colorTargets : null }),
      });
      onSaved?.(created);
    } catch (e) {
      setErr(errMsg(e, "Permintaan sample belum tersimpan. Coba lagi."));
      setSaving(false);
    }
  };

  const lockLabel = lockType ? typeLabel(lockType, types).split(" (")[0] : "";
  const ph = isExisting ? PLACEHOLDERS.existing
    : PLACEHOLDERS[lockType || f.sample_types[0]] || PLACEHOLDERS.other;
  // G5-44: keterangan per tujuan — uji ulang TIDAK membuat barang/spesifikasi baru.
  const subtitle = (purpose === "revalidation" || isExisting) ? "Untuk barang yang sudah ada. Barang dan spesifikasinya tidak berubah."
    : "Sekaligus membuat spesifikasinya. Barangnya lahir sesudah sample disetujui.";
  const autoTitle = () => {
    if (f.title.trim()) return;
    const parts = [f.sample_types.map((c) => typeLabel(c, types).split(" (")[0]).join("+"), catalog.template_name || sp.base_fabric_name,
      sp.gramasi && `${formatQty(sp.gramasi)} gsm`, colorTargets.length > 1 ? `${colorTargets.length} warna` : (colorTargets[0]?.name || colors.find((c) => c.id === (colorTargets[0]?.color_id || f.color_id))?.name)].filter(Boolean);
    if (parts.length > 1) set("title", parts.join(", "));
  };

  const jenis = (c) => typeLabel(c, types).split(" (")[0];
  return (
    <FormModal open onClose={onClose} title={purpose === "revalidation" ? "Uji ulang barang" : lockType ? `Buat sample ${lockLabel.toLowerCase()}` : "Buat sample"}
      subtitle={subtitle} size="lg" testId="sample-form-modal"
      onSubmit={submit} submitLabel="Simpan permintaan" busy={saving} error={err}
      submitDisabled={!canSave} submitTestId="sample-form-save">
      <div className="grid gap-5">
        {prefill?.source_label && <p className="text-fs-14 text-kn-text-2" data-testid="sample-form-prefill">Diisi dari {prefill.source_label}.</p>}

        <div className="grid gap-3" data-testid="sample-section-spec">
          {!purpose && (!lockType || lockType !== "proofing") && (
            <PilihSatu label="Untuk" testId="sample-mode-picker" awalan="sample-mode" value={mode} onChange={setMode} sebaris
              options={[{ key: "new", label: "Barang baru" }, { key: "existing", label: "Barang yang sudah ada" }]} />
          )}
          {types.length === 0
            ? <p className="text-fs-14 text-kn-warning-text" data-testid="sample-type-empty">Belum ada jenis sample yang aktif. Tambahkan di Pengaturan, Master, Jenis Sampling.</p>
            : (
              <div>
                <PilihBanyak label="Jenis sample *" testId="sample-type-picker" awalan="sample-type" value={f.sample_types} onToggle={toggleType}
                  options={types.map((t) => ({ key: t.value, label: `${t.label}${t.requires_design ? ", perlu desain" : ""}`, disabled: Boolean(lockType) && t.value === lockType, hint: t.notes }))} />
                {typesOk && (
                  <p className="text-fs-12 text-kn-text-2" data-testid="sample-type-summary">
                    Yang diukur: {f.sample_types.map((c) => `${jenis(c)} (${(typeMeta(c, types).measurement_fields || []).map((x) => measurementMeta(x).label).join(", ") || "foto dan catatan"})`).join(", ")}
                  </p>
                )}
              </div>
            )}

          {isExisting ? <ExistingSkuSection product={existing} onPick={setExisting} supplierId={reval.supplierId} reason={reval.reason}
            onRevalChange={(patch) => setReval((p) => ({ ...p, ...patch }))} /> : (
            <>
              {needParent && (
                <div className="grid gap-2">
                  <Field label="Handfeel yang sudah ACC *" testId="sample-parent-wrap">
                    <KNSelect data-testid="sample-parent" className="field" value={parentId} searchable
                      options={[{ value: "", label: handfeels.length ? "Pilih handfeel" : "Belum ada handfeel yang ACC" },
                        ...handfeels.map((s) => ({ value: s.id, label: `${s.number}, ${s.title}` }))]}
                      onValueChange={setParentId} />
                  </Field>
                  {parentId && <p className="text-fs-12 text-kn-text-2">Jenis kain, gramasi, lebar, dan benangnya diambil dari handfeel ini.</p>}
                  {/* G5-44: jalan keluar bila belum ada handfeel ACC. */}
                  {!handfeels.length && types.some((t) => t.value === "handfeel") && (
                    <p className="text-fs-14" data-testid="sample-parent-empty-hint">
                      <button type="button" className="link-button" data-testid="sample-parent-add-handfeel" onClick={() => toggleType("handfeel")}>Uji handfeel sekalian di permintaan ini</button>
                    </p>
                  )}
                  {!parentId && (
                    <div data-testid="sample-parent-skip-wrap">
                      <label className="flex min-h-touch cursor-pointer items-center gap-2 text-fs-14 sm:min-h-0">
                        <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid="sample-parent-skip" checked={skipParent}
                          onChange={(e) => { setTouched(true); setSkipParent(e.target.checked); }} />
                        Lanjut tanpa handfeel ACC
                      </label>
                      {skipParent && (
                        <div className="mt-2 grid gap-3">
                          <Hint tone="warn" testId="sample-parent-skip-warning">Peringatan: kainnya belum teruji, jadi warna yang ACC bisa bergeser bila kainnya nanti diganti.</Hint>
                          <Field label="Alasan *">
                            <textarea className="field" rows={2} data-testid="sample-parent-skip-reason" value={skipReason}
                              onChange={(e) => { setTouched(true); setSkipReason(e.target.value); }} placeholder="Contoh: kainnya sama dengan barang berjalan, pelanggan hanya minta warna baru" />
                          </Field>
                          {skipReason.trim().length > 0 && !skipOk && <p className="text-fs-12 text-kn-warning-text" data-testid="sample-parent-skip-hint">Minimal {REASON_MIN_LENGTH} huruf.</p>}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
              <SampleSpecFields sp={sp} setSp={(v) => { setTouched(true); setSp(v); }} catalog={catalog} setCatalog={setCatalog} f={f} set={set}
                sampleTypes={f.sample_types} types={types} colors={colors} designs={designs}
                colorTargets={colorTargets} setColorTargets={(v) => { setTouched(true); setColorTargets(v); }} maxColors={Number(policy.labdip_max_colors) || 10}
                passedFabrics={policy.require_stage_chain === false ? null : passed} />
              {needDesign && (
                <Field label="Alasan bila kain dasarnya bukan PFP atau jenis kainnya beda" testId="sample-base-fabric-override">
                  <input className="field" data-testid="sample-base-fabric-override-reason" value={baseFabricWhy}
                    onChange={(e) => { setTouched(true); setBaseFabricWhy(e.target.value); }} placeholder="Boleh kosong" />
                </Field>
              )}
            </>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4" data-testid="sample-section-what">
          <label className="block sm:col-span-4"><span className="field-label">Judul{isExisting ? "" : " *"}</span>
            <input className="field" data-testid="sample-title-input" value={f.title} onChange={(e) => set("title", e.target.value)} onBlur={autoTitle} placeholder={ph.title} />
          </label>
          <Field label="Jumlah">
            <DecimalInput className="field text-right tabular-nums" min="0" data-testid="sample-qty-input" value={f.qty_requested}
              onChange={(v) => set("qty_requested", v)} placeholder="3" />
          </Field>
          <Field label="Satuan"><KNSelect data-testid="sample-unit-input" className="field" value={f.unit} options={masters.unitOptions} onValueChange={(v) => set("unit", v)} /></Field>
          <label className="block sm:col-span-2" data-testid="sample-section-when"><span className="field-label">Dibutuhkan tanggal</span>
            <KNDatePicker data-testid="sample-target-date" value={f.target_date} onChange={(v) => set("target_date", v)} placeholder="Boleh kosong" />
          </label>
          {/* UAT 24 Okt (P4.5) — tautan pesanan pelanggan hanya bila sampel lahir dari pesanan (terisi otomatis). */}
          {f.so_id && <p className="text-fs-14 sm:col-span-4" data-testid="sample-so">Untuk pesanan {prefill?.so_number || prefill?.source_label || "pelanggan"}</p>}
          <label className="block sm:col-span-4"><span className="field-label">Permintaan untuk pemasok</span>
            <textarea className="field" rows={3} data-testid="sample-brief-input" value={f.brief} onChange={(e) => set("brief", e.target.value)} placeholder={ph.brief} />
          </label>
        </div>

        {/* Audit UI 24 Okt (039) — panduan netral; berwarna hanya setelah pengguna mulai mengisi. */}
        {!isExisting && problems.length > 0 && typesOk && (
          <p className={`text-fs-14 ${touched ? "text-kn-danger-text" : "text-kn-text-2"}`} data-testid="sample-spec-problems">Belum diisi: {problems.join(", ")}.</p>
        )}
      </div>
    </FormModal>
  );
}
