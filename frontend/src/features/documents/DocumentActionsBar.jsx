// DocumentActionsBar — bar aksi dokumen reusable untuk detail-view tiap modul:
// Pratinjau · Unduh PDF · Tanda Tangan (E-Sign) · Kirim WhatsApp.
// Menggunakan kembali ESignModal & WhatsAppModal (Pusat Dokumen).
// Fase 4 · R2 (L-03) — pratinjau `div fixed inset-0 z-[65]` buatan sendiri (tanpa Esc, klik latar tanpa gestur
// utuh) → `DetailModal framed` (pola yang sama dengan pratinjau Pusat Dokumen fase 3). Testid tetap
// (`doc-act-preview-modal` = kartu pop-up, `doc-act-preview-close`, `doc-act-preview-frame`).
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import DetailModal from "../../components/DetailModal";
import ESignModal from "./ESignModal";
import WhatsAppModal from "./WhatsAppModal";
import { docTypeAccess, fetchDocTypes, renderErrorText, userKeyOf } from "./docTypesAccess";
import { Eye, Download, PenLine, MessageCircle, Loader2, X, ShieldCheck } from "lucide-react";

export default function DocumentActionsBar({
  docType, sourceId, entityId, number, label: labelProp,
  currentUser, esignable: esignableProp, onChanged, className = "", compact = false,
  autoCheckSignature = true,
  // UAT 24 Okt (audit UI tahap 2, permintaan G4-15 & G5-50) — dokumen batal tidak ditawari Kirim WA / Tanda Tangan.
  // `hideWhatsapp` / `hideEsign` eksplisit; `status` batal (cancelled/void/rejected/expired) menyembunyikan keduanya.
  hideWhatsapp = false, hideEsign = false, status = "",
}) {
  const [meta, setMeta] = useState({ label: labelProp || "", esignable: esignableProp });
  const [preview, setPreview] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [esignOpen, setEsignOpen] = useState(false);
  const [waOpen, setWaOpen] = useState(false);
  const [signed, setSigned] = useState(null); // {verification_code}
  const [err, setErr] = useState("");
  const [types, setTypes] = useState(null);    // jenis dokumen yang boleh dilihat pengguna ini (null = belum dimuat)

  // Uji peran kustom 18 Nov (agen A) — Pratinjau/Unduh PDF = GET /pdf/render (`document.print`), Kirim WA = `document_delivery
  // .send`, status tanda tangan = GET /esign/signatures (`esign.view`), tanda tangan = POST /esign/request (`esign.sign`,
  // PR-T7 #7). Izin tidak dikirim = boleh (pemanggil lama tanpa `currentUser`); server tetap menegakkan.
  // G1-fix (Z-I2) — server juga mensyaratkan izin LIHAT modul dokumen jenis itu (07-G3: gudang tidak mencetak Tagihan
  // Supplier; sales tidak mencetak Surat Pengambilan). Jenis yang boleh = `/pdf/doc-types` per pengguna (`docTypeAccess`).
  const perms = currentUser?.permissions;
  const hasPerms = !!perms;
  const userKey = userKeyOf(currentUser);
  const akses = docTypeAccess(perms, types, docType);
  const canPrint = akses.print;
  const canSend = akses.send;
  const canSign = akses.sign;
  const canSeeSign = akses.seeSign;
  const dead = ["cancelled", "canceled", "void", "voided", "rejected", "expired"].includes(String(status || "").toLowerCase());
  const showWa = !hideWhatsapp && !dead && canSend;
  const showEsign = !hideEsign && !dead;

  useEffect(() => {
    const metaFixed = esignableProp !== undefined && labelProp;
    if (metaFixed) setMeta({ label: labelProp, esignable: esignableProp });
    if (metaFixed && !hasPerms) return undefined;   // pemanggil lama: label tetap, tanpa izin = tanpa daftar jenis
    let active = true;
    fetchDocTypes(userKey, perms).then((dts) => {
      if (!active) return;
      setTypes(dts);
      const d = dts.find((x) => x.doc_type === docType);
      if (d && !metaFixed) setMeta({ label: labelProp || d.label, esignable: esignableProp ?? d.esignable });
    });
    return () => { active = false; };
  }, [docType, labelProp, esignableProp, userKey, hasPerms, perms]);

  // Cek status tanda tangan terkini (untuk badge).
  // `force` melewati gate autoCheckSignature agar badge tetap muncul setelah
  // user menandatangani (aksi eksplisit tunggal, bukan fetch massal di list).
  const loadSignature = useCallback(async (force = false) => {
    if (!sourceId || !canSeeSign || (!autoCheckSignature && !force)) return;
    try {
      const r = await axios.get(`${API}/esign/signatures/${docType}/${sourceId}`);
      const sigs = r.data?.signatures || [];
      setSigned(sigs.length ? { verification_code: sigs[0].verification_code } : null);
    } catch (e) { /* ignore */ }
  }, [docType, sourceId, autoCheckSignature, canSeeSign]);

  useEffect(() => { loadSignature(); }, [loadSignature]);

  const docObj = { doc_type: docType, source_id: sourceId, entity_id: entityId, number, label: meta.label };

  const openPreview = async () => {
    setPreview({ html: "", loading: true });
    try {
      const r = await axios.get(`${API}/pdf/render/${docType}/${sourceId}`, {
        params: { format: "html", entity_id: entityId || undefined },
        headers: { Accept: "text/html" },
      });
      setPreview({ html: typeof r.data === "string" ? r.data : "", loading: false });
    } catch (e) {
      // G1-fix (Z-I2) — kalimat server (403 Z6 "Anda belum punya akses …"), bukan teks generik.
      setPreview({ html: "", loading: false, error: await renderErrorText(e, "Gagal memuat pratinjau.") });
    }
  };

  const downloadPdf = async () => {
    setDownloading(true); setErr("");
    try {
      const r = await axios.get(`${API}/pdf/render/${docType}/${sourceId}`, {
        params: { format: "pdf", entity_id: entityId || undefined, download: true },
        responseType: "blob",
      });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = `${docType}-${number || sourceId}.pdf`;
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    } catch (e) { setErr(await renderErrorText(e, "Gagal mengunduh PDF.")); }
    finally { setDownloading(false); }
  };

  if (!sourceId) return null;
  const btnCls = compact
    ? "flex h-8 w-8 items-center justify-center rounded-md border transition-colors"
    : "flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[12px] font-semibold transition-colors";

  return (
    <div className={`flex flex-wrap items-center gap-1.5 ${className}`} data-testid={`doc-actions-${docType}`}>
      {canPrint && <button type="button" onClick={openPreview} title="Pratinjau"
        className={`${btnCls} border-[#EDEEF1] text-[#4A4B52] hover:bg-[#F2F3F5]`} data-testid="doc-act-preview">
        <Eye size={15} />{!compact && "Pratinjau"}
      </button>}
      {canPrint && <button type="button" onClick={downloadPdf} title="Unduh PDF" disabled={downloading}
        className={`${btnCls} border-[#EDEEF1] text-[#4A4B52] hover:bg-[#F2F3F5]`} data-testid="doc-act-download">
        {downloading ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />}{!compact && "Unduh PDF"}
      </button>}
      {meta.esignable && canSign && showEsign && (
        <button type="button" onClick={() => setEsignOpen(true)} title="Tanda Tangan Elektronik"
          className={`${btnCls} border-[#BBD3FF] bg-[#EAF2FF] text-[#0058CC] hover:bg-[#DBEAFE]`} data-testid="doc-act-esign">
          <PenLine size={15} />{!compact && (signed ? "Tanda Tangan Ulang" : "Tanda Tangan")}
        </button>
      )}
      {showWa && (
        <button type="button" onClick={() => setWaOpen(true)} title="Kirim via WhatsApp"
          className={`${btnCls} border-[#BFE6CE] text-[#1F7A45] hover:bg-[#E7F8EE]`} data-testid="doc-act-wa">
          <MessageCircle size={15} />{!compact && "Kirim WA"}
        </button>
      )}
      {signed && (
        <span className="inline-flex items-center gap-1 rounded-full bg-[#ECFAF1] px-2 py-0.5 text-[10.5px] font-semibold text-[#1F7A45]"
          title={`Kode verifikasi: ${signed.verification_code}`} data-testid="doc-act-signed-badge">
          <ShieldCheck size={11} /> {signed.verification_code}
        </span>
      )}
      {err && <span className="text-[11px] font-medium text-[#C0392B]">{err}</span>}

      {/* Preview modal */}
      {preview && (
        <DetailModal open onClose={() => setPreview(null)} framed size="lg" showClose={false}
          label={`Pratinjau ${number || sourceId}`} testId="doc-act-preview-modal">
          <div className="flex flex-col" data-testid="doc-act-preview-panel">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#EDEEF1] pb-3">
              <h3 className="min-w-0 text-[14px] font-bold">Pratinjau · {number || sourceId}</h3>
              <div className="flex items-center gap-2">
                <button type="button" className="secondary-button !py-1" onClick={downloadPdf} disabled={downloading}>
                  <Download size={13} /> Unduh PDF
                </button>
                <button type="button" onClick={() => setPreview(null)} className="icon-button" aria-label="Tutup"
                  data-testid="doc-act-preview-close"><X size={16} /></button>
              </div>
            </div>
            {err && <div className="notice-bar danger"><span>{err}</span></div>}
            <div className="rounded-lg bg-[#F2F3F5] p-3">
              {preview.loading ? (
                <div className="flex min-h-[40vh] items-center justify-center"><Loader2 size={24} className="animate-spin text-[#0058CC]" /></div>
              ) : preview.error ? (
                <div className="notice-bar danger"><span>{preview.error}</span></div>
              ) : (
                <iframe title="Pratinjau" srcDoc={preview.html} sandbox="allow-same-origin"
                  className="h-full w-full rounded-lg border border-[#E5E6EB] bg-white" style={{ minHeight: "70vh" }} data-testid="doc-act-preview-frame" />
              )}
            </div>
          </div>
        </DetailModal>
      )}

      <ESignModal open={esignOpen} onClose={() => setEsignOpen(false)} doc={docObj} currentUser={currentUser}
        onSigned={() => { loadSignature(true); onChanged && onChanged(); }} />
      <WhatsAppModal open={waOpen} onClose={() => setWaOpen(false)} doc={docObj}
        onSent={() => { onChanged && onChanged(); }} />
    </div>
  );
}
