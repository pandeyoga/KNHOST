// PdfTemplateDesigner — Fase 3: Advanced PDF Configuration UI.
// Editor template per doc_type + branding per entitas + pratinjau HTML live (debounced)
// + unduh PDF. Konsumsi endpoint /api/pdf/* (lihat routers/pdf.py).
//
// KP-T6 (KP-18, KP-19, KP-34) — identitas kop (nama, alamat, NPWP, kontak) hanya-baca dari Profil PT; kop yang masih
// memakai teks lama diselesaikan lewat dua tombol (alasan + konfirmasi yang menyebut PT). Pemilih **Berlaku untuk**:
// "Semua PT" atau PT terpilih — lapisan PT hanya untuk naskah, tempat & tanggal, tanda tangan, tanda air.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import { Kotak } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import PdfEditorTabs from "./PdfEditorTabs";
import { DEFAULT_CODE } from "./pdfConstants";
import { askConfirm, askReason } from "../../services/confirmService";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { renderErrorText } from "../documents/docTypesAccess";
import { Download, RefreshCw } from "lucide-react";
import { formatDateTime } from "../../utils/formatters";

export default function PdfTemplateDesigner({ currentUser, selectedEntity, entities = [] }) {
  const [docTypes, setDocTypes] = useState([]);       // dari /pdf/templates (berlapis: __default__ + jenis)
  const [docType, setDocType] = useState(DEFAULT_CODE);
  const [config, setConfig] = useState(null);
  const [meta, setMeta] = useState(null);             // {customized, version, updated_at, updated_by, override_keys}
  const [defaultEffective, setDefaultEffective] = useState(null);
  const [placeholders, setPlaceholders] = useState([]);
  const [keyLabels, setKeyLabels] = useState({});      // KP-T6 — label isian (bukan nama field)
  const [scope, setScope] = useState("all");          // KP-T6 — "all" (semua PT) | "pt" (PT terpilih)
  const [groupConfig, setGroupConfig] = useState(null);
  const [ptLayerKeys, setPtLayerKeys] = useState([]);
  const [newImages, setNewImages] = useState({});     // {header_image_b64|footer_image_b64|stamp_b64: dataURL|""}
  const isDefault = docType === DEFAULT_CODE;
  // Pratinjau __default__ memakai dokumen nyata jenis pertama yang punya data.
  const previewDocType = isDefault ? (docTypes.find((d) => d.doc_type !== DEFAULT_CODE)?.doc_type || "invoice") : docType;
  const [entityId, setEntityId] = useState("");
  const [branding, setBranding] = useState(null);
  const [newLogo, setNewLogo] = useState(null);       // data-URL logo baru (belum disimpan)
  const [sample, setSample] = useState(null);         // {source_id, number, entity_id, label}
  const [previewHtml, setPreviewHtml] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [previewNonce, setPreviewNonce] = useState(0);
  const [savingTpl, setSavingTpl] = useState(false);
  const [savingBrand, setSavingBrand] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [brandingMsg, setBrandingMsg] = useState("");
  const [brandingErr, setBrandingErr] = useState("");
  const [resolving, setResolving] = useState(false);
  const flash = useRef(null);
  const nav = useAppNav();
  const perms = currentUser?.permissions;
  const ptScope = scope === "pt";
  const layerEntity = ptScope ? entityId : "";

  const docTypeOptions = useMemo(
    () => docTypes.map((d) => ({ value: d.doc_type,
      label: `${d.label}${d.customized ? " (disetel)" : ""}`,
      group: d.doc_type === DEFAULT_CODE ? "Bawaan" : (d.module || "Lainnya") })), [docTypes]);
  const entityOptions = useMemo(
    () => entities.map((e) => ({ value: e.id, label: e.legal_name || e.short_name || e.id })), [entities]);
  const ptName = entityOptions.find((o) => o.value === entityId)?.label || "PT ini";
  const scopeOptions = useMemo(() => [
    { value: "all", label: "Semua PT" },
    { value: "pt", label: entityId ? `Hanya ${ptName}` : "PT terpilih" },
  ], [entityId, ptName]);

  const flashMsg = useCallback((text) => {
    setMsg(text); setErr("");
    if (flash.current) clearTimeout(flash.current);
    flash.current = setTimeout(() => setMsg(""), 3500);
  }, []);

  // init entity dari konteks aktif
  useEffect(() => {
    if (!entities.length || entityId) return;
    const initial = (selectedEntity && selectedEntity !== "all" && entities.some((e) => e.id === selectedEntity))
      ? selectedEntity : entities[0].id;
    setEntityId(initial);
  }, [entities, selectedEntity, entityId]);

  // muat daftar jenis dokumen berlapis (+ status disetel/versi)
  const loadTargets = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/pdf/templates`);
      setDocTypes(r.data.data || []); setPlaceholders(r.data.placeholders || []);
    } catch (e) { setErr(e.response?.data?.detail || "Gagal memuat daftar dokumen."); }
  }, []);
  useEffect(() => { loadTargets(); }, [loadTargets]);

  // muat template cfg saat docType / lapisan (semua PT | PT terpilih) berubah
  const applyTemplate = useCallback((d) => {
    setConfig(d.config); setMeta(d.meta || null);
    setGroupConfig(d.group_config || null); setPtLayerKeys(d.pt_layer_keys || []);
    if (d.default_effective) setDefaultEffective(d.default_effective);
    if (d.placeholders) setPlaceholders(d.placeholders);
    if (d.key_labels) setKeyLabels(d.key_labels);
  }, []);
  useEffect(() => {
    if (!docType || (ptScope && !layerEntity)) return;
    (async () => {
      try {
        const r = await axios.get(`${API}/pdf/templates/${docType}`,
          { params: layerEntity ? { entity_id: layerEntity } : undefined });
        applyTemplate(r.data);
      } catch (e) { setErr(e.response?.data?.detail || "Gagal memuat template."); }
    })();
  }, [docType, ptScope, layerEntity, applyTemplate]);

  // muat branding saat entitas berubah
  useEffect(() => {
    if (!entityId) return;
    setNewLogo(null); setNewImages({}); setBrandingMsg(""); setBrandingErr("");
    (async () => {
      try {
        const r = await axios.get(`${API}/pdf/branding/${entityId}`);
        setBranding(r.data);
      } catch (e) { setBranding(null); }
    })();
  }, [entityId]);

  // muat sample doc saat docType/entitas berubah
  useEffect(() => {
    if (!previewDocType) return;
    (async () => {
      try {
        const r = await axios.get(`${API}/pdf/sample/${previewDocType}`, { params: { entity_id: entityId || undefined } });
        setSample(r.data);
      } catch (e) { setSample(null); }
    })();
  }, [previewDocType, entityId]);

  // pratinjau debounced (config/docType/entity/sample/nonce)
  const cfgKey = config ? JSON.stringify(config) : "";
  useEffect(() => {
    if (!docType || !config) return undefined;
    if (!sample || !sample.source_id) { setPreviewHtml(""); setPreviewError(""); return undefined; }
    setPreviewLoading(true); setPreviewError("");
    const t = setTimeout(async () => {
      try {
        // KP-T6 — saat menyunting aturan semua PT, aturan khusus PT terpilih tetap diterapkan di atasnya
        // (pratinjau = yang benar-benar tercetak untuk PT itu).
        const r = await axios.post(`${API}/pdf/preview`, {
          doc_type: previewDocType, source_id: sample.source_id,
          entity_id: entityId || sample.entity_id, config, layer: ptScope ? undefined : "all",
        }, { headers: { Accept: "text/html" } });
        setPreviewHtml(typeof r.data === "string" ? r.data : String(r.data || ""));
      } catch (e) {
        setPreviewError(e.response?.data?.detail || "Gagal memuat pratinjau.");
        setPreviewHtml("");
      } finally { setPreviewLoading(false); }
    }, 550);
    return () => clearTimeout(t);
  }, [cfgKey, previewDocType, entityId, sample?.source_id, previewNonce, ptScope]); // eslint-disable-line

  const patch = useCallback((k, v) => setConfig((c) => ({ ...(c || {}), [k]: v })), []);

  const onLogoFile = useCallback((file) => {
    if (file.size > 1024 * 1024) { setBrandingErr("Ukuran logo maksimal 1 MB."); return; }
    const reader = new FileReader();
    reader.onload = () => { setNewLogo(reader.result); setBrandingErr(""); };
    reader.readAsDataURL(file);
  }, []);
  const onRemoveLogo = useCallback(() => {
    setNewLogo("");                                   // "" = minta hapus saat simpan
    setBranding((b) => ({ ...(b || {}), logo_src: "" }));
  }, []);
  // Gambar kop / footer / cap — null = hapus, dataURL = ganti (disimpan bersama branding)
  const onImageFile = useCallback((key, file) => {
    if (file === null) { setNewImages((m) => ({ ...m, [key]: "" })); return; }
    if (file.size > 1024 * 1024) { setBrandingErr("Ukuran gambar maksimal 1 MB."); return; }
    const reader = new FileReader();
    reader.onload = () => { setNewImages((m) => ({ ...m, [key]: reader.result })); setBrandingErr(""); };
    reader.readAsDataURL(file);
  }, []);

  async function saveTemplate() {
    if (!docType || !config) return;
    setSavingTpl(true); setErr("");
    try {
      const r = await axios.put(`${API}/pdf/templates/${docType}`, { config },
        { params: layerEntity ? { entity_id: layerEntity } : undefined });
      applyTemplate(r.data);
      flashMsg(ptScope ? `Aturan khusus ${ptName} tersimpan — PT lain tidak berubah.`
        : isDefault ? "Bawaan seluruh dokumen tersimpan — semua jenis yang tidak menimpanya ikut berubah." : "Template tersimpan (hanya perbedaan dari bawaan yang disimpan).");
      loadTargets();
    } catch (e) { setErr(e.response?.data?.detail || "Gagal menyimpan template."); }
    finally { setSavingTpl(false); }
  }

  async function saveBranding() {
    if (!entityId) return;
    setSavingBrand(true); setBrandingErr(""); setBrandingMsg("");
    try {
      // KP-T6 — hanya logo & gambar; nama, alamat, NPWP, dan kontak diubah di Profil PT.
      const payload = {};
      if (newLogo !== null) payload.logo_b64 = newLogo; // data-url atau "" (hapus)
      Object.entries(newImages).forEach(([k, v]) => { payload[k] = v; });
      const r = await axios.put(`${API}/pdf/branding/${entityId}`, payload);
      setBranding(r.data); setNewLogo(null); setNewImages({});
      setBrandingMsg("Logo & gambar kop tersimpan.");
      setPreviewNonce((n) => n + 1);                  // segarkan pratinjau (branding server-side)
    } catch (e) { setBrandingErr(e.response?.data?.detail || "Gagal menyimpan logo & gambar kop."); }
    finally { setSavingBrand(false); }
  }

  // KP-T6 — kop yang masih memakai teks lama: pemilik memilih sumbernya (alasan wajib, konfirmasi menyebut PT).
  async function resolveIdentity(action) {
    if (!entityId) return;
    const pakai = action === "pakai_profil";
    const reason = await askReason({
      title: pakai ? `Pakai data Profil PT untuk kop ${ptName}?` : `Salin teks kop ${ptName} ke Profil PT?`,
      description: pakai
        ? `Kop semua dokumen ${ptName} akan mencetak nama, alamat, NPWP, dan kontak dari Profil PT. Teks kop lama tidak dipakai lagi. Dokumen yang sudah terbit tidak berubah.`
        : `Teks yang tercetak sekarang ditulis ke Profil PT ${ptName} (isian yang kosong tidak menghapus Profil PT), lalu kop memakai Profil PT.`,
      confirmLabel: pakai ? "Pakai data Profil PT" : "Salin ke Profil PT",
      reasonLabel: "Alasan", testId: "pdf-identity-confirm",
    });
    if (reason === null) return;
    setResolving(true); setBrandingErr(""); setBrandingMsg("");
    try {
      const r = await axios.post(`${API}/pdf/branding/${entityId}/identity`, { action, reason });
      setBranding(r.data);
      setBrandingMsg(pakai ? "Kop kini memakai data Profil PT." : "Teks kop disalin ke Profil PT.");
      setPreviewNonce((n) => n + 1);
    } catch (e) { setBrandingErr(e.response?.data?.detail || "Gagal menyelesaikan identitas kop."); }
    finally { setResolving(false); }
  }
  // KP-T9 — Profil PT kini tab sendiri (Pengaturan › Perusahaan (PT) › Profil PT); preset `{entity_id}` membuka detailnya.
  const canOpenProfile = nav.canOpen("settings-pt-profile");
  const openProfile = () => nav.go("settings-pt-profile", { preset: { entity_id: entityId } });

  async function resetDefaults() {
    // Pola sipro: reset = BUANG override di server; dokumen yang sudah terbit tidak berubah.
    const docLabel = docTypes.find((d) => d.doc_type === docType)?.label || docType;
    const ok = await askConfirm(ptScope ? {
      title: `Kembalikan ${docLabel} ${ptName} ke aturan semua PT?`,
      description: `Naskah, tempat, tanda tangan, dan tanda air khusus ${ptName} untuk jenis dokumen ini dibuang. PT lain dan dokumen yang sudah terbit tidak berubah.`,
      confirmLabel: "Kembalikan", danger: true } : {
      title: isDefault ? "Kembalikan bawaan seluruh dokumen ke setelan pabrik?" : `Buang setelan khusus "${docLabel}"?`,
      description: isDefault ? "Semua jenis dokumen yang tidak menimpanya akan kembali ke gaya pabrik. Dokumen yang sudah terbit tidak berubah."
        : "Jenis dokumen ini akan kembali mengikuti bawaan seluruh dokumen. Dokumen yang sudah terbit tidak berubah.",
      confirmLabel: "Kembalikan", danger: true });
    if (!ok) return;
    try {
      const r = await axios.delete(`${API}/pdf/templates/${docType}`,
        { params: layerEntity ? { entity_id: layerEntity } : undefined });
      applyTemplate(r.data);
      flashMsg(ptScope ? `${ptName} kembali mengikuti aturan semua PT.` : "Dikembalikan ke bawaan."); loadTargets();
    } catch (e) { setErr(e.response?.data?.detail || "Gagal mengembalikan ke bawaan."); }
  }

  async function downloadPdf() {
    if (!sample?.source_id) return;
    setDownloading(true); setErr("");
    try {
      const r = await axios.get(`${API}/pdf/render/${previewDocType}/${sample.source_id}`, {
        params: { format: "pdf", entity_id: entityId || sample.entity_id, download: true },
        responseType: "blob",
      });
      const blobUrl = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = blobUrl; a.download = `${previewDocType}-${sample.number || sample.source_id}.pdf`;
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(blobUrl);
      flashMsg("PDF diunduh.");
    } catch (e) { setErr(await renderErrorText(e, "Gagal mengunduh PDF.")); }
    finally { setDownloading(false); }
  }

  const hasSample = !!(sample && sample.source_id);
  const labelOf = (k) => keyLabels[k] || k;
  const overrideText = (meta?.override_keys || []).map(labelOf).join(", ");

  return (
    <div className="grid gap-4" data-testid="pdf-template-designer">
      {/* Toolbar */}
      <Kotak kelasIsi="space-y-2">
        <div className="flex flex-wrap items-end gap-3">
          <div className="grid gap-1">
            <label className="field-label">Jenis dokumen</label>
            <KNSelect value={docType} onValueChange={setDocType} options={docTypeOptions}
              className="field !w-[240px] max-sm:!w-full" searchable placeholder="Pilih dokumen…" data-testid="pdf-doctype-select" />
          </div>
          <div className="grid gap-1">
            <label className="field-label">PT</label>
            <KNSelect value={entityId} onValueChange={setEntityId} options={entityOptions}
              className="field !w-[220px]" placeholder="Pilih PT…" data-testid="pdf-entity-select" />
          </div>
          <div className="grid gap-1">
            <label className="field-label">Berlaku untuk</label>
            <KNSelect value={scope} onValueChange={setScope} options={scopeOptions}
              className="field !w-[220px]" data-testid="pdf-scope-select" />
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Button onClick={resetDefaults} testId="pdf-reset-default" disabled={!meta?.customized}
              title={meta?.customized ? (ptScope ? "Buang aturan khusus PT ini" : "Buang setelan dan kembali ke bawaan") : "Belum ada setelan khusus"}>
              {ptScope ? "Kembali ke aturan semua PT" : isDefault ? "Setelan pabrik" : "Ikuti bawaan"}
            </Button>
            <Button icon={Download} sibuk={downloading} onClick={downloadPdf} disabled={downloading || !hasSample} testId="pdf-download">Unduh PDF</Button>
            {/* UAT 24 Okt (audit UI tahap 2, G5-53) — dua tombol simpan berbeda cakupan kini dijelaskan. */}
            <Button jenis="utama" onClick={saveTemplate} sibuk={savingTpl} disabled={savingTpl || !config} testId="pdf-save-template"
              title={ptScope ? `Menyimpan naskah, tempat, tanda tangan, dan tanda air khusus ${ptName} untuk jenis dokumen ini.` : "Menyimpan tata letak, tabel, isian tambahan, dan tanda tangan untuk jenis dokumen ini. Logo dan gambar kop disimpan di tab Kop surat."}>
              Simpan template
            </Button>
          </div>
        </div>
        {/* Standar UI — tombol yang mati diberi alasan tertulis (bukan hanya tooltip). */}
        {(!meta?.customized || !hasSample) && (
          <p className="text-fs-12 text-kn-text-2" data-testid="pdf-toolbar-reasons">
            {!meta?.customized && <span data-testid="pdf-reset-reason">{ptScope ? "Kembali ke aturan semua PT: belum ada aturan khusus PT ini." : `${isDefault ? "Setelan pabrik" : "Ikuti bawaan"}: belum ada setelan khusus.`}</span>}
            {!meta?.customized && !hasSample && " "}
            {!hasSample && <span data-testid="pdf-download-reason">Unduh PDF: belum ada dokumen contoh untuk PT ini.</span>}
          </p>
        )}
        <p className="text-fs-12 text-kn-text-2" data-testid="pdf-save-scope-hint">
          “Simpan template” menyimpan tata letak, tabel, isian, dan tanda tangan jenis dokumen ini. “Simpan logo dan gambar” di tab Kop surat menyimpan logo, gambar kop, dan cap PT untuk semua dokumen. Nama, alamat, NPWP, dan kontak diambil dari Profil PT.
        </p>
        <div className="flex flex-wrap items-center justify-between gap-2 text-fs-12 text-kn-text-2" data-testid="pdf-layer-info">
          {ptScope ? (
            <span data-testid="pdf-layer-info-pt">Aturan khusus {ptName}: hanya naskah, tempat dan tanggal, tanda tangan, dan tanda air. Bagian lain diatur untuk semua PT. {overrideText ? <>Yang khusus PT ini: {overrideText}.</> : "Saat ini mengikuti aturan semua PT."}</span>
          ) : isDefault ? (
            <span>Gaya dan kop di sini dipakai semua dokumen. Pilih jenis dokumen untuk mengaturnya sendiri, contohnya kolom tanda tangan surat jalan yang berbeda dari faktur.</span>
          ) : (
            <span>Yang disimpan untuk jenis ini hanya perbedaannya dari bawaan. {overrideText ? <>Yang berbeda: {overrideText}.</> : "Saat ini mengikuti bawaan sepenuhnya."}</span>
          )}
          {meta?.customized && <span data-testid="pdf-meta-version">Versi {meta.version}, {formatDateTime(meta.updated_at)}, {meta.updated_by}</span>}
        </div>
        <OkNotice message={msg} onDismiss={() => setMsg("")} testId="pdf-msg" />
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="pdf-err" />
      </Kotak>

      {/* Editor + Preview */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,440px)_minmax(0,1fr)] items-start">
        {config ? (
          <PdfEditorTabs
            config={config} patch={patch}
            branding={branding}
            onLogoFile={onLogoFile} onRemoveLogo={onRemoveLogo} onSaveBranding={saveBranding}
            savingBrand={savingBrand} brandingMsg={brandingMsg} brandingErr={brandingErr}
            newLogoPreview={newLogo}
            onImageFile={onImageFile} newImages={newImages} placeholders={placeholders}
            defaultEffective={defaultEffective} isDefault={isDefault}
            ptScope={ptScope} ptLayerKeys={ptLayerKeys} groupConfig={groupConfig} ptName={ptName}
            onResolveIdentity={resolveIdentity} resolving={resolving}
            canResolveIdentity={can(perms, "entity", "update") && can(perms, "pdf_template", "manage")}
            onOpenProfile={canOpenProfile ? openProfile : null}
          />
        ) : (
          <EmptyState kind="loading" what="tata letak" />
        )}

        {/* Preview pane */}
        <Kotak testId="pdf-preview-pane" judul={(
          <>Pratinjau{sample?.number ? ` ${sample.number}` : ""}{isDefault && <span className="font-normal text-kn-text-2"> (contoh: {docTypes.find((d) => d.doc_type === previewDocType)?.label || previewDocType})</span>}</>
        )}
          kanan={<Button kecil icon={RefreshCw} sibuk={previewLoading} onClick={() => setPreviewNonce((n) => n + 1)} disabled={!hasSample} testId="pdf-preview-refresh">Segarkan</Button>}>
            {!hasSample ? (
              <EmptyState kind="empty" title={`Belum ada ${sample?.label || "dokumen"} untuk PT ini`} text="Buat dokumennya dulu, atau pilih PT atau jenis dokumen lain untuk melihat pratinjau." />
            ) : previewError ? (
              <ErrorNotice message={previewError} testId="pdf-preview-error" />
            ) : (
              <iframe
                title="Pratinjau PDF"
                srcDoc={previewHtml}
                data-testid="pdf-preview-frame"
                sandbox="allow-same-origin"
                className="w-full rounded-lg border border-kn-divider bg-white"
                style={{ height: "78vh" }}
              />
            )}
        </Kotak>
      </div>
    </div>
  );
}
