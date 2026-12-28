/**
 * DocumentCenter — Pusat Dokumen: semua dokumen per jenis, satu baris per dokumen. Klik baris = rincian (nilai termasuk rincian
 * pajaknya, tanda tangan, kiriman terakhir, dan isi cetaknya); semua aksi ada di satu menu bernama di ujung baris.
 *  - PR-T7 (#7): tanda tangan = `esign.sign`; Pengaturan WhatsApp = `document_delivery.manage`; kirim = `document_delivery.send`.
 *  - G1-fix (Z-I1/Z-I2): `/pdf/doc-types` = jenis yang modulnya boleh dilihat + `can_print` (predikat cetak server).
 *  - G5-50: dokumen batal/ditolak tidak ditawari Tanda Tangan Elektronik dan Kirim WhatsApp.
 *  - K-03 (26 Okt): kolom nilai = TOTAL termasuk PPN; DPP dan DPP nilai lain (11/12) ada di rincian.
 *  - Buat label produk (dulu tab "Cetak PDF & Label", alamat `documents`) dibuka dari menu Lainnya; alamat lama langsung
 *    membukanya, dan peran yang tab lamanya disembunyikan tidak melihat butirnya (`canOpen("documents")`).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Barcode, Download, Eye, FileText, MessageCircle, PenLine, Route, Settings } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import KNSelect from "../../components/KNSelect";
import { AngkaPendukung } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";
import { formatCurrency, formatDate, formatDateTime } from "../../utils/formatters";
import ESignModal from "./ESignModal";
import LabelProduk from "./LabelProduk";
import { BingkaiCetak } from "./PratinjauDokumen";
import WhatsAppModal from "./WhatsAppModal";
import WhatsAppSettings from "./WhatsAppSettings";
import { unduhPdf } from "./cetakDokumen";
import { renderErrorText } from "./docTypesAccess";
import { openTrace } from "./trace/traceDeepLink";

const DC_STATUS_LABEL = {
  waiting_stock: "Pending (menunggu barang)", partially_shipped: "Sebagian dikirim", partially_picked: "Sebagian diambil",
  picked: "Sudah diambil", confirmed: "Terkonfirmasi", paid: "Lunas", unpaid: "Belum lunas",
  partial: "Sebagian dibayar", partially_paid: "Sebagian dibayar", posted: "Terposting", issued: "Terbit",
  normal: "Normal", pengganti: "Pengganti", batal: "Batal", void: "Dianulir", expired: "Kedaluwarsa",
};
const dcStatus = (s) => DC_STATUS_LABEL[s] || docStatusLabel(s);
const DEAD_STATUS = ["cancelled", "canceled", "void", "voided", "rejected", "expired"];
const TERBARU = 150;   // tanpa kata cari: dokumen terbaru saja
const CARI = 1000;     // dengan kata cari: menelusuri lebih jauh ke belakang

export default function DocumentCenter({ currentUser, selectedEntity, entities = [], bukaLabel = false }) {
  const nav = useAppNav();
  const perms = currentUser?.permissions;
  const canSign = can(perms, "esign", "sign");
  const canManageWa = can(perms, "document_delivery", "manage");
  const canSend = can(perms, "document_delivery", "send");
  const bolehLabel = can(perms, "document", "create") && nav.canOpen("documents");
  const [docTypes, setDocTypes] = useState([]);
  const [docType, setDocType] = useState("");
  const [entityId, setEntityId] = useState(selectedEntity || "all");
  const [search, setSearch] = useState("");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [galat, setGalat] = useState("");       // daftar gagal dimuat
  const [err, setErr] = useState("");           // aksi gagal
  const [buka, setBuka] = useState(null);
  const [esignDoc, setEsignDoc] = useState(null);
  const [waDoc, setWaDoc] = useState(null);
  const [showWaSettings, setShowWaSettings] = useState(false);
  const [label, setLabel] = useState(bukaLabel);
  const [mengunduh, setMengunduh] = useState("");
  useViewPreset("document-center", (p) => { if (p?.section === "label") setLabel(true); });

  const jenis = useMemo(() => docTypes.find((d) => d.doc_type === docType) || {}, [docTypes, docType]);
  const bolehCetak = jenis.can_print !== false;

  useEffect(() => {
    axios.get(`${API}/pdf/doc-types`).then((r) => {
      setDocTypes(r.data || []);
      if (r.data?.length) setDocType((p) => p || r.data[0].doc_type); else setLoading(false);
    }).catch((e) => { setGalat(apiErrorText(e, "Gagal memuat jenis dokumen.")); setLoading(false); });
  }, []);

  const load = useCallback(async () => {
    if (!docType) return;
    setLoading(true); setGalat("");
    try {
      const r = await axios.get(`${API}/pdf/documents/${docType}`, {
        params: { entity_id: entityId, q: search || undefined, limit: search ? CARI : TERBARU },
      });
      setRows(r.data.documents || []);
    } catch (e) { setGalat(apiErrorText(e, "Gagal memuat dokumen.")); setRows([]); }
    finally { setLoading(false); }
  }, [docType, entityId, search]);
  useEffect(() => {
    const t = setTimeout(load, 350);
    return () => clearTimeout(t);
  }, [load]);

  const d = useDaftarLokal(rows, null, { reset: `${docType}|${entityId}|${search}` });
  const meta = (x) => ({ doc_type: docType, source_id: x.source_id, entity_id: x.entity_id, number: x.number, label: jenis.label || "" });
  const hidup = (x) => !DEAD_STATUS.includes(String(x.status || "").toLowerCase());
  const unduh = async (x) => {
    setMengunduh(x.source_id); setErr("");
    try { await unduhPdf(meta(x)); } catch (e) { setErr(await renderErrorText(e, "Gagal mengunduh PDF.")); } finally { setMengunduh(""); }
  };
  const lacak = (x) => openTrace({ docType: x.trace_type, docId: x.source_id, number: x.number });
  const bisa = { ttd: (x) => x.esignable && canSign && hidup(x), wa: (x) => canSend && hidup(x) };
  const kiriman = (x) => (x.last_delivery ? `${formatDateTime(x.last_delivery.sent_at)}${x.last_delivery.to ? ` ke ${x.last_delivery.to}` : ""}` : "Belum pernah");

  const kolom = [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (x) => <span className="font-semibold">{x.number}</span> },
    { key: "date", header: "Tanggal", render: (x) => (x.date ? formatDate(x.date) : null) },
    { key: "party", header: "Pihak", mobile: "title", lebar: 260 },
    { key: "amount", header: <span data-testid="dc-col-total">Total + PPN</span>, mobileLabel: "Total + PPN", align: "right", mobile: "amount",
      render: (x) => <span className="font-semibold" data-testid={`dc-amount-${x.source_id}`}>{formatCurrency(x.amount)}</span> },
    { key: "status", header: "Status", mobile: "badge", render: (x) => (x.status ? <StatusBadge status={x.status} label={dcStatus(x.status)} /> : null) },
    { key: "signed", header: "Tanda tangan", render: (x) => (x.signed
      ? <StatusBadge tone="success" icon="shield" label="Sudah" title={`Kode verifikasi: ${x.verification_code}`} testId={`dc-signed-${x.source_id}`} />
      : <span className="text-kn-text-2">Belum</span>) },
    { key: "ref_count", header: "Surat terkait", align: "right", render: (x) => (x.trace_type ? x.ref_count || 0 : null) },
  ];
  const aksi = (x) => (
    <RowMenu label={`Aksi ${x.number}`} testId={`dc-menu-${x.source_id}`} items={[
      bolehCetak && { key: "lihat", label: "Pratinjau", icon: Eye, testId: `dc-preview-${x.source_id}`, onClick: () => setBuka(x) },
      bolehCetak && { key: "pdf", label: "Unduh PDF", icon: Download, testId: `dc-download-${x.source_id}`, disabled: !!mengunduh, onClick: () => unduh(x) },
      bisa.ttd(x) && { key: "ttd", label: "Tanda tangan elektronik", icon: PenLine, testId: `dc-esign-${x.source_id}`, onClick: () => setEsignDoc(meta(x)) },
      bisa.wa(x) && { key: "wa", label: x.last_delivery ? "Kirim WhatsApp lagi" : "Kirim WhatsApp", icon: MessageCircle, testId: `dc-wa-${x.source_id}`, onClick: () => setWaDoc(meta(x)) },
      x.trace_type && { key: "jejak", label: "Lihat jejak dokumen", icon: Route, testId: `dc-trace-${x.source_id}`, onClick: () => lacak(x) },
    ]} />
  );

  return (
    <div className="view-container" data-testid="document-center">
      <ListToolbar testId="dc-toolbar" count={loading ? null : `${rows.length}${rows.length === TERBARU && !search ? " terbaru" : ""} dokumen`}
        actions={<RowMenu teks="Lainnya" label="Alat dokumen lain" testId="dc-lainnya" items={[
          bolehLabel && { key: "label", label: "Buat label produk", icon: Barcode, testId: "dc-label", onClick: () => setLabel(true) },
          nav.canOpen("pdf-templates") && { key: "templat", label: "Atur template dokumen", icon: FileText, testId: "documents-templates-link",
            onClick: () => nav.go("pdf-templates", { preset: { tab: "dasar" } }) },
          canManageWa && { key: "wa", label: "Pengaturan WhatsApp", icon: Settings, testId: "dc-wa-settings", onClick: () => setShowWaSettings(true) },
        ]} />}>
        <KNSelect value={docType} onValueChange={setDocType} options={docTypes.map((x) => ({ value: x.doc_type, label: x.label }))}
          className="field !w-[230px]" searchable placeholder="Jenis dokumen" aria-label="Jenis dokumen" data-testid="dc-doctype-select" />
        <SearchInput value={search} onChange={setSearch} placeholder="Cari nomor, pihak, atau status" testId="dc-search" />
        {entities.length > 1 && (
          <FilterSelect testId="dc-entity-select" ariaLabel="Badan usaha" value={entityId} onChange={(v) => setEntityId(v || "all")}
            options={[{ key: "all", label: "Semua PT" }, ...entities.map((e) => ({ key: e.id, label: e.short_name || e.legal_name || e.id }))]} />
        )}
      </ListToolbar>
      <ErrorNotice message={buka ? "" : err} onDismiss={() => setErr("")} testId="dc-error" />

      <ResponsiveTable testId="dc-table" columns={kolom} rows={d.pageRows} rowKey="source_id" what="dokumen" loading={loading} error={galat} onRetry={load}
        rowTestId={(x) => `dc-row-${x.source_id}`} onRowClick={setBuka} activeKey={buka?.source_id} actions={aksi}
        filtered={!!search} onReset={() => setSearch("")}
        empty={search ? "Tidak ada dokumen yang cocok dengan pencarian." : `Belum ada ${jenis.label || "dokumen"} untuk PT yang dipilih.`}
        footer={rows.length > 0 && (
          <PaginationBar {...d.pager} label="dokumen" testId="document-center-pager" exportConfig={{ filename: `dokumen-${docType}`, rows,
            columns: [{ key: "number", header: "Nomor" }, { key: "date", header: "Tanggal", type: "date" }, { key: "party", header: "Pihak" },
              { key: "amount", header: "Total termasuk PPN", type: "currency" }, { key: "amount_dpp", header: "DPP", type: "currency" },
              { key: "status", header: "Status", render: (x) => dcStatus(x.status) }, { key: "verification_code", header: "Kode tanda tangan" }] }} />)} />

      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} error={err} onDismissError={() => setErr("")} title={buka.number || "Dokumen"} subtitle={[jenis.label, buka.party].filter(Boolean).join(" · ")}
          badges={buka.status ? <StatusBadge status={buka.status} label={dcStatus(buka.status)} /> : null} testId="dc-preview-modal" maxWidth="max-w-4xl"
          footer={<>
            {buka.trace_type && <Button icon={Route} onClick={() => lacak(buka)} testId="dc-rinci-jejak">Jejak dokumen</Button>}
            {bisa.ttd(buka) && <Button icon={PenLine} onClick={() => setEsignDoc(meta(buka))} testId="dc-rinci-ttd">Tanda tangan elektronik</Button>}
            {bisa.wa(buka) && <Button icon={MessageCircle} onClick={() => setWaDoc(meta(buka))} testId="dc-rinci-wa">Kirim WhatsApp</Button>}
            {bolehCetak && <Button jenis="utama" icon={Download} sibuk={mengunduh === buka.source_id} onClick={() => unduh(buka)} testId="dc-rinci-pdf">Unduh PDF</Button>}
          </>}>
          <AngkaPendukung items={[
            { nama: "Tanggal", nilai: buka.date ? formatDate(buka.date) : "—" },
            { nama: buka.amount_includes_ppn ? "Total termasuk PPN" : "Total", nilai: formatCurrency(buka.amount) },
            buka.amount_includes_ppn && { nama: "DPP (sebelum PPN)", nilai: formatCurrency(buka.amount_dpp), testId: `dc-dpp-${buka.source_id}` },
            buka.amount_includes_ppn && !!buka.dpp_nilai_lain && { nama: "DPP nilai lain (11/12)", nilai: formatCurrency(buka.dpp_nilai_lain) },
            { nama: "Tanda tangan", nilai: buka.signed ? buka.verification_code : "Belum", ket: buka.signed ? "Kode verifikasi" : "" },
            canSend && { nama: "Dikirim WhatsApp", nilai: kiriman(buka) },
          ]} />
          {bolehCetak && <div className="mt-4" data-testid="dc-preview-panel"><BingkaiCetak doc={meta(buka)} testId="dc-preview-frame" /></div>}
        </DetailPopup>
      )}

      <ESignModal open={!!esignDoc} onClose={() => setEsignDoc(null)} doc={esignDoc} currentUser={currentUser} onSigned={load} />
      <WhatsAppModal open={!!waDoc} onClose={() => setWaDoc(null)} doc={waDoc} onSent={load} />
      <WhatsAppSettings open={showWaSettings} onClose={() => setShowWaSettings(false)} />
      {label && bolehLabel && <LabelProduk onClose={() => setLabel(false)} />}
    </div>
  );
}
