// DocumentActionsBar — bar aksi dokumen reusable untuk detail-view tiap modul:
// Pratinjau · Unduh PDF · Tanda Tangan (E-Sign) · Kirim WhatsApp.
// Menggunakan kembali ESignModal & WhatsAppModal (Pusat Dokumen).
// Pratinjau = `PratinjauDokumen` (jendela baku); permintaan cetak = `cetakDokumen.js`.
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import ESignModal from "./ESignModal";
import PratinjauDokumen from "./PratinjauDokumen";
import WhatsAppModal from "./WhatsAppModal";
import { cetakPdf, unduhPdf } from "./cetakDokumen";
import { docTypeAccess, fetchDocTypes, renderErrorText, userKeyOf } from "./docTypesAccess";
import { Eye, Download, PenLine, MessageCircle, Printer } from "lucide-react";

export default function DocumentActionsBar({
  docType, sourceId, entityId, number, label: labelProp,
  currentUser, esignable: esignableProp, onChanged, className = "", compact = false,
  autoCheckSignature = true,
  // UAT 24 Okt (audit UI tahap 2, permintaan G4-15 & G5-50) — dokumen batal tidak ditawari Kirim WA / Tanda Tangan.
  // `hideWhatsapp` / `hideEsign` eksplisit; `status` batal (cancelled/void/rejected/expired) menyembunyikan keduanya.
  hideWhatsapp = false, hideEsign = false, status = "",
  // PP-03 — dokumen baru terbit: "Cetak <nama>" jadi tombol utama, disusul Unduh dan Kirim WhatsApp dengan tulisan. `hp` = selebar layar.
  cetakDulu = false, hp = false,
}) {
  const [meta, setMeta] = useState({ label: labelProp || "", esignable: esignableProp });
  const [preview, setPreview] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [mencetak, setMencetak] = useState(false);
  const [terunduh, setTerunduh] = useState(false);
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

  const downloadPdf = async () => {
    setDownloading(true); setErr("");
    try { await unduhPdf(docObj); }
    catch (e) { setErr(await renderErrorText(e, "Gagal mengunduh PDF.")); }
    finally { setDownloading(false); }
  };

  const cetak = async () => {
    setMencetak(true); setErr("");
    try { setTerunduh((await cetakPdf(docObj)) === "unduh"); }
    catch (e) { setErr(await renderErrorText(e, "Belum bisa dicetak. Coba lagi, atau unduh PDF-nya.")); }
    finally { setMencetak(false); }
  };

  if (!sourceId) return null;
  if (cetakDulu) {
    const lebar = hp ? "btn-touch w-full" : "";
    return (
      <div className={`${hp ? "grid gap-2" : "flex flex-wrap items-center gap-2"} ${className}`} data-testid={`doc-actions-${docType}`}>
        {canPrint && <Button jenis="utama" icon={Printer} className={hp ? `${lebar} btn-primary-cta` : ""} sibuk={mencetak} onClick={cetak} testId="doc-act-print">Cetak {(meta.label || "dokumen").toLowerCase()}</Button>}
        {canPrint && <Button icon={Download} className={lebar} sibuk={downloading} onClick={downloadPdf} testId="doc-act-download">Unduh</Button>}
        {showWa && <Button icon={MessageCircle} className={lebar} onClick={() => setWaOpen(true)} testId="doc-act-wa">Kirim WhatsApp</Button>}
        {terunduh && <p role="status" className="w-full text-fs-13 text-kn-text-2" data-testid="doc-act-print-unduh">PDF-nya sudah terunduh. Buka berkasnya, lalu cetak dari sana.</p>}
        {err && <span role="alert" className="w-full text-fs-13 text-kn-danger-text">{err}</span>}
        <WhatsAppModal open={waOpen} onClose={() => setWaOpen(false)} doc={docObj} onSent={() => { onChanged && onChanged(); }} />
      </div>
    );
  }
  // `compact` = ikon saja (namanya tetap terbaca saat disorot dan oleh pembaca layar); bawaan = tombol kecil bernama.
  const aksi = (props) => (compact
    ? <IconButton kecil icon={props.icon} label={props.label} testId={props.testId} onClick={props.onClick} disabled={props.sibuk} />
    : <Button kecil icon={props.icon} sibuk={props.sibuk} testId={props.testId} onClick={props.onClick}>{props.label}</Button>);

  return (
    <div className={`flex flex-wrap items-center gap-1.5 ${className}`} data-testid={`doc-actions-${docType}`}>
      {canPrint && aksi({ icon: Eye, label: "Pratinjau", testId: "doc-act-preview", onClick: () => setPreview(true) })}
      {canPrint && aksi({ icon: Download, label: "Unduh PDF", testId: "doc-act-download", onClick: downloadPdf, sibuk: downloading })}
      {meta.esignable && canSign && showEsign && aksi({ icon: PenLine, label: signed ? "Tanda tangan ulang" : "Tanda tangan",
        testId: "doc-act-esign", onClick: () => setEsignOpen(true) })}
      {showWa && aksi({ icon: MessageCircle, label: "Kirim WhatsApp", testId: "doc-act-wa", onClick: () => setWaOpen(true) })}
      {signed && (
        <StatusBadge tone="success" icon="shield" label={`Bertanda tangan ${signed.verification_code}`}
          title={`Kode verifikasi: ${signed.verification_code}`} testId="doc-act-signed-badge" />
      )}
      {err && <span role="alert" className="text-fs-12 font-medium text-kn-danger-text">{err}</span>}

      {preview && <PratinjauDokumen doc={docObj} onClose={() => setPreview(false)} />}

      <ESignModal open={esignOpen} onClose={() => setEsignOpen(false)} doc={docObj} currentUser={currentUser}
        onSigned={() => { loadSignature(true); onChanged && onChanged(); }} />
      <WhatsAppModal open={waOpen} onClose={() => setWaOpen(false)} doc={docObj}
        onSent={() => { onChanged && onChanged(); }} />
    </div>
  );
}
