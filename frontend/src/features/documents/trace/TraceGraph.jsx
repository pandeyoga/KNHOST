/**
 * TraceGraph — rantai dokumen, dikelompokkan per tahap dari hulu ke hilir (urutan dari server, tidak ditebak di layar), lalu
 * daftar hubungan antar surat. Nomor yang diklik = telusuri dari dokumen itu; Buka = layar dokumennya.
 */
import { useState } from "react";
import { Download, ExternalLink, Eye } from "lucide-react";
import { IconButton } from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import MediaLightbox from "../../../components/MediaLightbox";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { unduhPdf } from "../cetakDokumen";
import { API } from "../../../services/apiClient";
import { ranahDokumen } from "../../../utils/statusVocab";
import { formatCurrency } from "../../../utils/formatters";
import { sourceLabel } from "../../finance/glSourceLabels";
import { renderErrorText } from "../docTypesAccess";
import { HIDDEN_AMOUNT, HIDDEN_AMOUNT_HINT, canOpenNode, hasAmount, isAmountHidden, nomorDok, relTone, shortDate } from "./traceApi";

// Catatan relasi jurnal datang sebagai kode (`shipment_revenue`) → label buku besar; teks bebas tetap apa adanya.
const noteLabel = (n) => (/^[a-z][a-z0-9_]*$/.test(String(n || "")) ? sourceLabel(n) : n);

/** UAT 24 Okt (P16.2) — PDF dokumen (pratinjau di halaman / unduh) tanpa pindah layar. */
const pdfUrl = (node) => `${API}/pdf/render/${node.pdf_doc_type}/${node.doc_id}?format=pdf${node.entity_id ? `&entity_id=${node.entity_id}` : ""}`;

function BarisDokumen({ node, isAnchor, onAnchor, onOpen }) {
  const [view, setView] = useState(false);
  const [busy, setBusy] = useState(false);
  const [galat, setGalat] = useState("");
  const download = async () => {
    setBusy(true); setGalat("");
    try { await unduhPdf({ doc_type: node.pdf_doc_type, source_id: node.doc_id, number: node.number, entity_id: node.entity_id }); }
    catch (e) { setGalat(await renderErrorText(e, "Gagal mengunduh PDF.")); }
    finally { setBusy(false); }
  };
  // PK-17 (K-18) — nominal disembunyikan server: tertulis "Nilai disembunyikan", tombol buka & cetak mati.
  const hidden = isAmountHidden(node);
  const openable = canOpenNode(node);
  const cetak = !hidden && node.pdf_doc_type;
  return (
    <li data-testid={`trace-node-${node.doc_id}`} aria-current={isAnchor ? "true" : undefined}
      className={`flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 ${isAnchor ? "bg-kn-action-soft" : ""}`}>
      <div className="min-w-0 flex-1 basis-[220px]">
        <p className="flex flex-wrap items-center gap-2">
          <button type="button" data-testid={`trace-anchor-${node.doc_id}`} onClick={() => onAnchor(node)} disabled={isAnchor}
            title={isAnchor ? undefined : "Telusuri dari dokumen ini"}
            className={`min-h-[28px] text-left text-fs-14 font-semibold ${isAnchor ? "text-kn-text" : "text-kn-action hover:underline"}`}>{nomorDok(node)}</button>
          {node.status && <StatusBadge status={node.status} label={node.status_label} domain={ranahDokumen(node.doc_type)} />}
          {isAnchor && <span className="text-fs-12 font-semibold text-kn-action">Dokumen ini</span>}
        </p>
        <p className="truncate text-fs-12 text-kn-text-2">{[node.title, shortDate(node.date)].filter(Boolean).join(" · ")}</p>
        {hidden && <p className="text-fs-12 text-kn-text-2" data-testid={`trace-hidden-hint-${node.doc_id}`}>{HIDDEN_AMOUNT_HINT}</p>}
        {!hidden && !node.pdf_doc_type && (node.pdf_denied
          // G1-fix (Z-I2) — server mematikan cetak dokumen ini untuk pembaca tanpa izin cetak jenisnya.
          ? <p className="text-fs-12 text-kn-text-2" data-testid={`trace-pdf-noaccess-${node.doc_id}`}>Tanpa akses cetak</p>
          : <p className="text-fs-12 text-kn-text-2" data-testid={`trace-pdf-none-${node.doc_id}`}>Belum bisa dicetak</p>)}
        {galat && <p role="alert" className="text-fs-12 text-kn-danger" data-testid={`trace-pdf-galat-${node.doc_id}`}>{galat}</p>}
      </div>
      <EntityBadge entityId={node.entity_id} />
      <div className="ml-auto text-right text-fs-13 tabular-nums">
        {hidden ? <span className="text-kn-text-2" title={HIDDEN_AMOUNT_HINT} data-testid={`trace-amount-hidden-${node.doc_id}`}>{HIDDEN_AMOUNT}</span>
          : hasAmount(node) && <span className="font-semibold">{formatCurrency(node.amount)}</span>}
      </div>
      <div className="flex shrink-0 justify-end gap-1 sm:w-[104px]">
        {cetak && <IconButton kecil icon={Eye} label={`Pratinjau ${nomorDok(node)}`} testId={`trace-pdf-view-${node.doc_id}`} onClick={() => setView(true)} />}
        {cetak && <IconButton kecil icon={Download} label={`Unduh PDF ${nomorDok(node)}`} testId={`trace-pdf-download-${node.doc_id}`} disabled={busy} onClick={download} />}
        {node.link?.view && <IconButton kecil icon={ExternalLink} label={openable ? `Buka ${nomorDok(node)}` : HIDDEN_AMOUNT_HINT} testId={`trace-open-${node.doc_id}`}
          disabled={!openable} onClick={() => openable && onOpen(node)} />}
      </div>
      {view && <MediaLightbox items={[{ url: pdfUrl(node), downloadUrl: `${pdfUrl(node)}&download=true`, filename: `${node.label || "Dokumen"} ${node.number || ""}`.trim().replace(/\//g, "-") + ".pdf",
        content_type: "application/pdf", caption: `${node.label || ""} ${nomorDok(node)}`.trim() }]} onClose={() => setView(false)} testId="trace-pdf-lightbox" />}
    </li>
  );
}

export default function TraceGraph({ trace, onAnchor, onOpen }) {
  const groups = trace?.groups || [];
  const byKey = Object.fromEntries((trace?.nodes || []).map((n) => [n.key, n]));
  if (!groups.length) return null;
  const nomor = (k) => (byKey[k] ? nomorDok(byKey[k]) : "Dokumen di luar jangkauan");
  const edges = (trace.edges || []).map((e, i) => ({ ...e, i }));

  return (
    <div className="grid gap-4">
      <section data-testid="trace-graph" aria-label="Rantai dokumen">
        {groups.map((g) => (
          <div key={g.doc_type} className="mb-3">
            <h4 className="mb-1 text-fs-13 font-semibold text-kn-text-2">{g.label}{g.docs.length > 1 ? ` (${g.docs.length})` : ""}</h4>
            <ul className="divide-y divide-kn-divider overflow-hidden rounded-lg border border-kn-divider">
              {g.docs.map((n) => <BarisDokumen key={n.key} node={n} isAnchor={n.is_anchor} onAnchor={onAnchor} onOpen={onOpen} />)}
            </ul>
          </div>
        ))}
      </section>

      {edges.length > 0 && (
        <section data-testid="trace-edges">
          <h4 className="mb-2 text-fs-14 font-semibold">Hubungan antar surat</h4>
          <ResponsiveTable testId="trace-edges-table" rows={edges} rowKey="i" rowTestId={(e) => `trace-edge-${e.i}`} what="hubungan"
            empty="Dokumen ini belum menaut surat lain."
            columns={[
              { key: "from", header: "Dari", mobile: "title", render: (e) => <span className="font-semibold">{nomor(e.from)}</span> },
              { key: "rel", header: "Hubungan", mobile: "badge", render: (e) => <StatusBadge tone={relTone(e.rel)} label={e.rel_label || e.rel} /> },
              { key: "to", header: "Ke", mobile: "subtitle", render: (e) => <span className="font-semibold">{nomor(e.to)}</span> },
              { key: "note", header: "Catatan", render: (e) => noteLabel(e.note) },
            ]} />
        </section>
      )}
    </div>
  );
}
