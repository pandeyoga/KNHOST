/**
 * PratinjauDokumen — jendela pratinjau cetak satu dokumen + Unduh PDF; dipakai bilah aksi dokumen di layar rincian mana pun.
 * `doc` = { doc_type, source_id, entity_id, number }. Galat = kalimat server (G1-fix Z-I2), bukan teks umum.
 */
import { useEffect, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import { isiPratinjau, unduhPdf } from "./cetakDokumen";
import { renderErrorText } from "./docTypesAccess";

/** Isi cetak satu dokumen di dalam bingkai (dimuat sendiri dari `doc`). */
export function BingkaiCetak({ doc, testId }) {
  const [isi, setIsi] = useState(null);
  const [gagal, setGagal] = useState("");
  const { doc_type: jenis, source_id: id, entity_id: pt } = doc;
  useEffect(() => {
    let hidup = true;
    setIsi(null); setGagal("");
    isiPratinjau({ doc_type: jenis, source_id: id, entity_id: pt }).then((h) => { if (hidup) setIsi(h); })
      .catch(async (e) => { const t = await renderErrorText(e, "Gagal memuat pratinjau."); if (hidup) setGagal(t); });
    return () => { hidup = false; };
  }, [jenis, id, pt]);
  if (gagal) return <ErrorNotice message={gagal} testId={`${testId}-error`} />;
  if (isi === null) {
    return <div className="flex min-h-[40vh] items-center justify-center" role="status" aria-label="Memuat pratinjau"><Loader2 size={24} className="animate-spin text-kn-action" /></div>;
  }
  return (
    <iframe title="Pratinjau dokumen" srcDoc={isi} sandbox="allow-same-origin" data-testid={testId}
      className="w-full rounded-lg border border-kn-divider bg-white p-4 max-sm:p-2" style={{ minHeight: "60vh" }} />
  );
}

export default function PratinjauDokumen({ doc, onClose, testPrefix = "doc-act-preview" }) {
  const [sibuk, setSibuk] = useState(false);
  const [err, setErr] = useState("");
  const unduh = async () => {
    setSibuk(true); setErr("");
    try { await unduhPdf(doc); } catch (e) { setErr(await renderErrorText(e, "Gagal mengunduh PDF.")); } finally { setSibuk(false); }
  };
  return (
    <DetailPopup open onClose={onClose} title={`Pratinjau ${doc.number || "dokumen"}`} testId={`${testPrefix}-modal`} maxWidth="max-w-4xl"
      footer={<Button jenis="utama" icon={Download} sibuk={sibuk} onClick={unduh} testId={`${testPrefix}-unduh`}>Unduh PDF</Button>}>
      <div data-testid={`${testPrefix}-panel`}>
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId={`${testPrefix}-unduh-error`} />
        <BingkaiCetak doc={doc} testId={`${testPrefix}-frame`} />
      </div>
    </DetailPopup>
  );
}
