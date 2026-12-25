/**
 * DocTraceView — Jejak Dokumen: daftar surat selebar layar; jejak satu surat (semua surat yang berkaitan) tampil di jendela
 * rincian. Bisa dimulai dari surat mana pun, dari tombol "Jejak dokumen" di layar lain, atau dari QR pada dokumen cetak.
 * Angka & urutan tahap berasal dari `GET /documents/trace/...` (server), bukan hitungan ulang di layar.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Copy, ExternalLink, GitBranch, Loader2, Printer, Settings2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import { AngkaPendukung } from "../../../components/Kotak";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency } from "../../../utils/formatters";
import { ranahDokumen } from "../../../utils/statusVocab";
import { openConfig } from "../../settings/config/configDeepLink";
import Obrolan from "../../kerja/Obrolan";
import { renderErrorText } from "../docTypesAccess";
import RiwayatDokumen from "./RiwayatDokumen";
import TraceBackfill from "./TraceBackfill";
import TraceGraph from "./TraceGraph";
import TraceSearch from "./TraceSearch";
import { HIDDEN_AMOUNT, HIDDEN_AMOUNT_HINT, canOpenNode, errText, fetchTrace, hasAmount, isAmountHidden, nomorDok, shortDate, traceUrl } from "./traceApi";

const JANGKAUAN = [{ key: "0", label: "Bawaan" }, ...[1, 2, 3, 4, 6, 8].map((d) => ({ key: String(d), label: `${d} tingkat` }))];
const LANGKAH_DIINGAT = 9;

export default function DocTraceView({ currentUser, selectedEntity, anchor, anchorNonce, onOpenDocument, onAnchorConsumed }) {
  const [cur, setCur] = useState(null);          // {docType, docId, number}
  const [trace, setTrace] = useState(null);
  const [depth, setDepth] = useState(0);         // 0 = pakai aturan di Pusat Pengaturan
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState([]);
  const [printing, setPrinting] = useState(false);
  const [susun, setSusun] = useState(false);

  // Pintasan Pusat Pengaturan = settings.view; susun ulang relasi = pdf_template.manage.
  const canOpenConfig = can(currentUser?.permissions, "settings", "view");
  const canBackfill = can(currentUser?.permissions, "pdf_template", "manage");

  const load = useCallback(async (target, d) => {
    if (!target?.docType || !target?.docId) return;
    setLoading(true); setError("");
    try { setTrace(await fetchTrace(target.docType, target.docId, d || 0)); }
    catch (e) { setTrace(null); setError(errText(e, "Gagal memuat jejak dokumen.")); }
    finally { setLoading(false); }
  }, []);

  // Jangkar dari tombol di layar lain / QR dokumen cetak.
  useEffect(() => {
    if (!anchor?.docType || !anchor?.docId) return;
    const t = { docType: anchor.docType, docId: anchor.docId, number: anchor.number };
    setCur(t); setHistory([]); load(t, depth);
    if (onAnchorConsumed) onAnchorConsumed();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anchorNonce, anchor?.docId]);

  const buka = (n) => {
    const next = { docType: n.doc_type, docId: n.doc_id, number: nomorDok(n) };
    if (cur?.docId === next.docId) return;
    if (cur) setHistory((h) => [...h.slice(1 - LANGKAH_DIINGAT), cur]);
    setCur(next); load(next, depth);
  };
  const tutup = () => { setCur(null); setTrace(null); setHistory([]); setError(""); };
  const back = () => {
    const prev = history[history.length - 1];
    if (!prev) return;
    setHistory((h) => h.slice(0, -1)); setCur(prev); load(prev, depth);
  };
  const changeDepth = (v) => { const d = Number(v) || 0; setDepth(d); load(cur, d); };

  const a = trace?.anchor;
  const nomor = a ? nomorDok(a) : cur?.number || "Dokumen";
  const copyLink = async () => {
    const url = traceUrl(cur.docType, cur.docId);
    try { await navigator.clipboard.writeText(url); notifySuccess(`Tautan jejak ${nomor} disalin.`); }
    catch { setError(`Tautan belum bisa disalin otomatis: ${url}`); }
  };
  const printPdf = async () => {
    setPrinting(true);
    try {
      const r = await axios.get(`${API}/documents/trace/${cur.docType}/${cur.docId}/print`, {
        params: { depth: depth || undefined, format: "pdf" }, responseType: "blob",
      });
      const url = URL.createObjectURL(r.data);
      const el = document.createElement("a");
      el.href = url; el.download = `jejak-${nomor.replace(/\//g, "-")}.pdf`;
      document.body.appendChild(el); el.click(); el.remove();
      URL.revokeObjectURL(url);
    } catch (e) { setError(await renderErrorText(e, "Gagal mencetak jejak dokumen.")); }
    finally { setPrinting(false); }
  };
  const nilai = () => { if (isAmountHidden(a)) return HIDDEN_AMOUNT; return hasAmount(a) ? formatCurrency(a.amount) : "—"; };

  return (
    <div className="view-container" data-testid="doc-trace-view">
      <TraceSearch entityId={selectedEntity} onPick={buka} activeKey={a?.key}
        aksi={(
          <RowMenu teks="Lainnya" label="Alat jejak dokumen lain" testId="trace-lainnya" items={[
            canOpenConfig && { key: "aturan", label: "Aturan relasi dan cetak", icon: Settings2, testId: "trace-open-config", onClick: () => openConfig({ group: "dokumen" }) },
            canBackfill && { key: "susun", label: "Susun ulang relasi dokumen lama", icon: GitBranch, testId: "trace-admin-tools", onClick: () => setSusun(true) },
          ]} />
        )} />

      {cur && (
        <DetailPopup open onClose={tutup} title={`Jejak ${nomor}`} testId="trace-detail" maxWidth="max-w-4xl"
          subtitle={a ? [a.label, a.title, shortDate(a.date)].filter(Boolean).join(" · ") : ""}
          badges={a ? <>{a.status ? <StatusBadge status={a.status} label={a.status_label} domain={ranahDokumen(a.doc_type)} /> : null}<EntityBadge entityId={a.entity_id} /></> : null}
          footer={<>
            {history.length > 0 && <Button icon={ArrowLeft} onClick={back} testId="trace-back">Kembali</Button>}
            <Button icon={Copy} onClick={copyLink} testId="trace-copy-link">Salin tautan</Button>
            <Button icon={Printer} sibuk={printing} disabled={!a} onClick={printPdf} testId="trace-print-pdf">Cetak jejak</Button>
            {a?.link?.view && onOpenDocument && (
              <Button jenis="utama" icon={ExternalLink} disabled={!canOpenNode(a)} title={canOpenNode(a) ? undefined : HIDDEN_AMOUNT_HINT}
                onClick={() => canOpenNode(a) && onOpenDocument(a.link)} testId="trace-open-anchor">Buka dokumen</Button>
            )}
          </>}>
          <ErrorNotice message={error} onRetry={() => load(cur, depth)} onDismiss={() => setError("")} testId="trace-error" />
          {loading && (
            <p className="flex items-center justify-center gap-2 py-16 text-fs-13 text-kn-text-2" role="status" data-testid="trace-loading">
              <Loader2 size={18} className="animate-spin text-kn-action" /> Menelusuri dokumen yang berkaitan…
            </p>
          )}
          {!loading && a && (
            <div data-testid="trace-anchor-card">
              <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                <AngkaPendukung testId="trace-kpis" items={[
                  { nama: "Dokumen", nilai: trace.node_count || 0, testId: "trace-kpi-docs" },
                  { nama: "Hubungan", nilai: trace.edge_count || 0, testId: "trace-kpi-edges" },
                  { nama: "Nilai dokumen", nilai: nilai(), testId: "trace-kpi-amount" },
                ]} />
                <FilterSelect testId="trace-depth-picker" ariaLabel="Jangkauan penelusuran" value={String(depth)} onChange={changeDepth}
                  options={JANGKAUAN.map((o) => ({ ...o, label: o.key === "0" ? `Jangkauan bawaan (${trace.depth || 0} tingkat)` : `Jangkauan ${o.label}` }))} />
              </div>
              {Number(trace.truncated) > 0 && (
                <div className="notice-bar warning mb-3" data-testid="trace-truncated">
                  <span>Masih ada {trace.truncated} hubungan di luar jangkauan ini. Tambah jangkauan untuk melihatnya.</span>
                </div>
              )}
              {Number(trace.node_count) <= 1 && (
                <p className="mb-3 text-fs-13 text-kn-text-2" data-testid="trace-no-relations">
                  Belum ada surat lain yang tertaut ke dokumen ini. Surat turunannya tertaut otomatis saat dibuat.
                </p>
              )}
              <TraceGraph trace={trace} onAnchor={buka}
                onOpen={(n) => onOpenDocument && onOpenDocument({ ...n.link, from_trace: { docType: cur.docType, docId: cur.docId, number: nomor } })} />
              <RiwayatDokumen key={a.key} docType={a.doc_type || cur.docType} docId={a.doc_id || cur.docId} />
              <div className="mt-3"><Obrolan key={a.key} tipe={a.doc_type || cur.docType} id={a.doc_id || cur.docId} judul="Obrolan dokumen ini" /></div>
              <p className="mt-3 text-fs-12 text-kn-text-2" data-testid="trace-public-url">QR pada dokumen cetak membuka jejak ini.</p>
            </div>
          )}
        </DetailPopup>
      )}
      {susun && <TraceBackfill onClose={() => setSusun(false)} onDone={() => cur && load(cur, depth)} />}
    </div>
  );
}
