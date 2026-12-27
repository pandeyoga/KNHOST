/**
 * SampleSpecPanel — spesifikasi barang yang dituju di jendela sample (satu sample satu spesifikasi). Bisa diubah sebelum
 * disetujui lewat `SpecFormModal` yang sama dengan Spesifikasi Baru; warna dan desain dikunci karena ronde sample berjalan
 * di atasnya. Sample lama tanpa spesifikasi bisa dilengkapi di sini.
 */
import { useEffect, useState } from "react";
import { ClipboardList, Save } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { colorText } from "../../components/OrderBrief";   // G1-A
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatQty } from "../../utils/formatters";
import axios, { API } from "../../services/apiClient";
import { listColors, listDesigns, listSpecs, sampleTypes as fetchTypes } from "./rndApi";
import { Bagian, DaftarNilai } from "../purchasing/daftarBagian";
import { errMsg, fabricLabel, nadaPil, SPEC_STATUS_META, variantText } from "./rndMeta";
import { Footer } from "./RndField";
import SampleSpecFields, { EMPTY_SPEC, buildSpecPayload, specProblems } from "./SampleSpecFields";
import SpecFormModal from "./SpecFormModal";


export default function SampleSpecPanel({ sample, canEdit, onChanged, types = [] }) {
  // UAT 24 Okt (audit UI tahap 2) — G5-45: satu sumber spesifikasi. Kepala rincian menyebut "dari KSC/SPEC-…" tetapi
  // kartu ini berbunyi "Belum ada spesifikasi — data lama" bila server tak menyertakan `spec`. Kini: bila nomor
  // spesifikasi tercatat, kartunya dicari lewat nomor itu; bila tetap tidak ketemu, kalimatnya jujur menyebut nomornya.
  const [found, setFound] = useState(null);
  const [lookup, setLookup] = useState("");   // "" | "loading" | "missing"
  const wantNumber = !sample.spec && (sample.spec_number || "");
  useEffect(() => {
    if (!wantNumber) { setFound(null); setLookup(""); return undefined; }
    let alive = true;
    setLookup("loading");
    listSpecs({ q: wantNumber, limit: 5 })
      .then((r) => {
        const hit = (r?.items || []).find((x) => x.number === wantNumber) || null;
        if (alive) { setFound(hit); setLookup(hit ? "" : "missing"); }
      })
      .catch(() => { if (alive) setLookup("missing"); });
    return () => { alive = false; };
  }, [wantNumber]);
  const spec = sample.spec || found || null;
  const [modal, setModal] = useState(""); // "complete" | "edit"
  const editable = canEdit && spec && ["draft", "review"].includes(spec.status);
  const t = spec?.target || {};
  const md = sample.master_data || {};

  const kurang = [!t.gramasi && "gramasi", !t.lebar && "lebar"].filter(Boolean).join(" dan ");
  const nantiPemenang = "Diisi saat pemenang dipilih";

  return (
    <Bagian testId="sample-spec-panel" judul={spec ? (
      <span className="flex flex-wrap items-center gap-2">Spesifikasi <span className="font-normal text-kn-text-2" data-testid="sample-spec-number">{spec.number}</span>
        <span data-testid="sample-spec-status"><StatusBadge status={spec.status} tone={nadaPil((SPEC_STATUS_META[spec.status] || {}).cls)} label={(SPEC_STATUS_META[spec.status] || {}).label || spec.status} /></span></span>
    ) : "Spesifikasi"} kanan={editable && <Button kecil testId="sample-spec-edit-button" onClick={() => setModal("edit")}>Ubah</Button>}>
      {!spec && lookup === "loading" ? (
        <div className="h-10 animate-pulse rounded-md bg-kn-neutral-soft" data-testid="sample-spec-loading" />
      ) : !spec && wantNumber ? (
        <p className="notice-bar warning" data-testid="sample-spec-missing"><span>Spesifikasi {wantNumber} tercatat di sini, tetapi isinya tidak bisa dimuat. Mungkin milik badan usaha lain. Buka lewat menu Spesifikasi Produk.</span></p>
      ) : !spec ? (
        <div className="flex flex-wrap items-center justify-between gap-3" data-testid="sample-spec-missing">
          <p className="min-w-0 flex-1 basis-60 text-fs-14 text-kn-warning-text">Belum ada spesifikasi. Tanpa itu kode barangnya tidak bisa dibuat.</p>
          {canEdit && <Button testId="sample-spec-complete-button" onClick={() => setModal("complete")}>Lengkapi spesifikasi</Button>}
        </div>
      ) : (
        <>
          <DaftarNilai testId="sample-spec-summary" isi={[
            ["Induk barang", md.template?.name || (spec.template_id ? "Sudah dipilih" : <span className="font-normal text-kn-warning-text">Belum dipilih</span>)],
            ["Varian", variantText(spec.variant_attrs)],
            ["Jenis kain", fabricLabel(t.fabric_type)],
            ["Gramasi", t.gramasi && `${formatQty(t.gramasi)} gsm`],
            ["Lebar", t.lebar && `${formatQty(t.lebar)} cm`],
            ["Satuan", spec.base_unit || sample.unit],
            (t.yarn_count || t.epi || t.ppi) && ["Konstruksi", [t.yarn_count && `${t.yarn_count}${t.yarn_count_system ? ` ${t.yarn_count_system}` : ""}`, t.epi && `EPI ${t.epi}`, t.ppi && `PPI ${t.ppi}`].filter(Boolean).join(", ")],
            ["Warna", colorText(spec.color_target)],
            ["Nama di pemasok", sample.decision?.supplier_item_name || <span className="font-normal text-kn-text-2">{nantiPemenang}</span>],
            ["Warna di pemasok", [sample.decision?.supplier_color_name, sample.decision?.supplier_color_code].filter(Boolean).join(", ") || <span className="font-normal text-kn-text-2">{nantiPemenang}</span>],
            ["Desain", (spec.design_code || sample.design_code) && `${spec.design_code || sample.design_code} v${spec.design_version || sample.design_version || 1}`],
            ["Kain dasar", spec.base_fabric_name],
            ["Harga yang dituju", Number(spec.target_price) > 0 && formatCurrency(spec.target_price)],
            ["Kode barang", spec.product_sku || spec.sku_hint || <span className="font-normal text-kn-text-2">Dibuat saat disetujui</span>],
          ]} />
          {spec.notes && <p className="mt-2 whitespace-pre-wrap text-fs-14 text-kn-text-2">Catatan: {spec.notes}</p>}
        </>
      )}
      {/* 23 Okt — OD dari HP tidak membawa gramasi/lebar; diingatkan SEBELUM pemenang dipilih. */}
      {spec && !spec.product_sku && kurang && (
        <p className="notice-bar warning mt-2" data-testid="sample-spec-incomplete"><span>Isi {kurang} sebelum memilih pemenang. Tanpa itu kode barangnya tidak dibuat.</span></p>
      )}

      {modal === "complete" && <CompleteSpecModal sample={sample} onClose={() => setModal("")} onDone={() => { setModal(""); onChanged?.(); }} />}
      {modal === "edit" && (
        <SpecFormModal spec={spec} types={types} lockLinks gantiVarian={md.kode_sku?.warna_beda || md.kode_sku?.warna_ragu} templateName={md.template?.name || ""}
          onClose={() => setModal("")} onSaved={() => { setModal(""); onChanged?.(); }} />
      )}
    </Bagian>
  );
}

function CompleteSpecModal({ sample, onClose, onDone }) {
  const [types, setTypes] = useState([]);
  const [colors, setColors] = useState([]);
  const [designs, setDesigns] = useState([]);
  const [catalog, setCatalog] = useState({});
  const [sp, setSp] = useState(EMPTY_SPEC);
  const [f, setF] = useState({ title: sample.title || "", unit: sample.unit || "meter", line_code: sample.line_code || "",
    color_id: sample.color_target?.color_id || "", design_id: sample.design_id || "", so_id: sample.so_id || "" });
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const sampleTypes = sample.sample_types || [];
  useEffect(() => {
    fetchTypes({}).then((r) => setTypes(Array.isArray(r) ? r : [])).catch(() => {});
    listColors().then((c) => setColors(Array.isArray(c) ? c : c?.items || [])).catch(() => {});
    listDesigns().then((d) => setDesigns(Array.isArray(d) ? d : d?.items || [])).catch(() => {});
  }, []);
  const problems = specProblems({ sp, catalog, f, sampleTypes, types });
  const save = async () => {
    setBusy(true); setErr("");
    try {
      await axios.post(`${API}/rnd/samples/${sample.id}/spec`, buildSpecPayload({ sp, catalog, f, sampleTypes }));
      onDone();
    } catch (e) { setErr(errMsg(e, "Spesifikasi belum tersimpan.")); setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="lg" testId="sample-spec-complete-modal" icon={ClipboardList} error={err}
      title={`Lengkapi spesifikasi ${sample.number}`}
      footer={<Footer onClose={onClose} onConfirm={save} busy={busy} disabled={problems.length > 0} icon={Save} testId="sample-spec-complete-save" confirmLabel="Simpan spesifikasi" />}>
      <div className="grid gap-3">
        <SampleSpecFields sp={sp} setSp={setSp} catalog={catalog} setCatalog={setCatalog} f={f} set={set}
          sampleTypes={sampleTypes} types={types} colors={colors} designs={designs} testPrefix="complete-spec" />
        {problems.length > 0 && <p className="text-fs-12 text-kn-danger-text" data-testid="complete-spec-problems">Belum lengkap: {problems.join(", ")}.</p>}
      </div>
    </FormModal>
  );
}
