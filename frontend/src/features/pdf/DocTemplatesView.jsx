/**
 * DocTemplatesView — Pengaturan › Dokumen & Notifikasi › **Template Dokumen** (`pdf-templates`, fase 3 · P2, D-01).
 *
 * KENAPA: template dokumen dulu diurus di EMPAT tempat — Template PDF (desainer), Template Dokumen Dasar (AdminView
 * tab templates), Master per Badan Usaha (kind `document-templates`, koleksi SAMA dengan Template Dasar) dan kartu
 * "template aktif" di Pusat Cetak. Satu data diedit dua layar. Kini satu layar dengan dua tab:
 *   · "Kop & tata letak dasar" — tabel berlapis global → badan usaha (`EntityMasterKindPanel`, aturan lapisan sama
 *     dengan Master per Badan Usaha) + form terlengkap dari AdminView (`DocTemplateForm`) + Pratinjau;
 *   · "Desainer PDF" — `PdfTemplateDesigner`: hanya bagi pemegang izin `pdf_template.manage` (lihat gerbang di bawah).
 * Alias `?view=doc-templates-basic` → tab dasar. Hak tulis dijaga server (izin `template`): manajer membaca.
 */
import { useState } from "react";
import { Eye } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import PageTabs from "../../components/PageTabs";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { can, hiddenByRoleSetting } from "../../config/roles";
import EntityMasterKindPanel from "../settings/masters/EntityMasterKindPanel";
import DocTemplateForm from "../admin/DocTemplateForm";
import PdfTemplateDesigner from "./PdfTemplateDesigner";

export default function DocTemplatesView({ currentUser, selectedEntity, entities = [], orders = [], initialTab = "" }) {
  // "Desainer PDF" = alat TULIS template & kop (setiap simpan di `/api/pdf/templates|branding` berizin
  // `pdf_template.manage`). Wewenang dari IZIN, bukan nama peran (`docs/blueprint/02_STANDAR.md` §3 Z2): dulu
  // `roleCanSee(["admin"], …, "pdf-templates")` — peran bawaan selain Admin (Manajer, dan Finance di data acuan) yang
  // memegang `pdf_template.manage` tidak melihat desainernya, padahal server menerima simpanannya dan "Lengkapi PT"
  // (KP-T2 butir kop & tanda tangan) mengarahkan mereka ke layar ini; sebaliknya modul Dokumen tingkat "Lihat saja"
  // melihat tombol simpan yang pasti 403. Pengaturan peran yang menyembunyikan `pdf-templates` tetap dipatuhi.
  const designerAllowed = can(currentUser?.permissions, "pdf_template", "manage")
    && !hiddenByRoleSetting(currentUser?.role, "pdf-templates");
  const pick = (t) => (t === "desainer" && designerAllowed ? "desainer" : "dasar");
  const [tab, setTab] = useState(() => pick(initialTab));
  useViewPreset("pdf-templates", (p) => { if (p.tab) setTab(pick(p.tab)); });
  const [preview, setPreview] = useState(null);    // { name, html, error }
  const sampleOrder = (orders || [])[0] || null;

  const openPreview = async (row) => {
    setPreview({ name: row.name, html: "", error: "", loading: true });
    try {
      const r = await axios.post(`${API}/document-templates/${row.id}/preview`, { source_id: sampleOrder.id }, { responseType: "text" });
      setPreview({ name: row.name, html: r.data, error: "" });
    } catch (e) {
      setPreview({ name: row.name, html: "", error: apiErrorText(e, "Gagal memuat pratinjau template.") });
    }
  };

  return (
    <div className="grid gap-3" data-testid="doc-templates-view">
      <PageTabs testId="doc-templates-tabs" value={tab} onChange={setTab} ariaLabel="Template Dokumen"
        tabs={[
          { key: "dasar", label: "Kop dan tata letak dasar" },
          { key: "desainer", label: "Desainer PDF", hidden: !designerAllowed },
        ]} />

      {tab === "desainer" && designerAllowed ? (
        <PdfTemplateDesigner currentUser={currentUser} selectedEntity={selectedEntity} entities={entities} />
      ) : (
        <EntityMasterKindPanel kind="document-templates" entities={entities} selectedEntity={selectedEntity}
          testId="doc-templates-basic-panel" showRibbon
          hintOverride="Kop surat, kolom tabel, kertas, tanda tangan, dan urutan bagian untuk cetak dasar Faktur. Surat Jalan dicetak per muatan dari Pusat Dokumen. Tiap PT boleh punya salinan sendiri."
          renderForm={({ mode, values, setValues }) => (
            <DocTemplateForm values={values} setValues={setValues} lockType={mode === "edit"} />
          )}
          rowActions={(r, diRincian) => (!sampleOrder || r.is_active === false ? null : diRincian ? (
            <Button icon={Eye} testId={`doc-template-preview-${r.id}-rincian`} onClick={() => openPreview(r)}>Pratinjau</Button>
          ) : (
            <IconButton kecil icon={Eye} testId={`doc-template-preview-${r.id}`}
              label={`Pratinjau memakai pesanan ${sampleOrder.number || ""}`} onClick={() => openPreview(r)} />
          ))} />
      )}

      <DetailPopup open={!!preview} onClose={() => setPreview(null)} maxWidth="max-w-4xl" testId="doc-template-preview"
        title={`Pratinjau ${preview?.name || "template"}`} subtitle={sampleOrder?.number ? `Contoh memakai pesanan ${sampleOrder.number}` : ""}>
        {preview?.error ? <ErrorNotice message={preview.error} testId="doc-template-preview-error" />
          : preview?.loading ? <LoadingLine />
            : <iframe data-testid="template-live-preview-frame" title="Pratinjau template"
              className="h-[60dvh] w-full rounded-md border border-kn-divider bg-white" srcDoc={preview?.html || ""} />}
      </DetailPopup>
    </div>
  );
}
