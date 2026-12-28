import { useCallback, useEffect, useMemo, useState } from "react";
import { can } from "../../../config/roles";
import { Plus, Settings } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import EntityBadge from "../../../components/EntityBadge";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { ErrorBox, GrnStatusBadge } from "./GrnBits";
import GrnCreateWizard from "./GrnCreateWizard";
import GrnDetail from "./GrnDetail";
import SupplierVariancePanel from "./SupplierVariancePanel";
import InboundScanInterface from "../InboundScanInterface";
import AkanDatang from "../inbound/AkanDatang";   // G3-A — barang yang ditunggu, semua PT di gudangnya
import useReceivingMode from "../../../hooks/useReceivingMode";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import SaringanGudang from "../../../components/SaringanGudang";
import HelpTip from "../../../components/HelpTip";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import SaringanPt from "../../../components/SaringanPt";
import { errText, grnApi } from "./grnApi";
import StatusBadge from "../../../components/StatusBadge";
import { formatDate, formatDateTime, formatQty } from "../../../utils/formatters";
import DocNumber, { docEntityId } from "../../../components/DocNumber";   // FIX-8 (UI-58) — nomor dokumen satu skema tampilan
import PageTabs from "../../../components/PageTabs";
import { warehouseOptions } from "../warehouseOptions";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote, { metaFromHeaders } from "../ListLimitNote";   // FIX-5 (LST-01)

const FILTERS = [["", "Semua status"], ["draft,review", "Tinjau SJ"], ["counting", "Hitung"], ["reconcile,closing", "Rekonsiliasi"], ["closed", "Ditutup"], ["rejected,cancelled", "Batal atau ditolak"]];
const mkoPreset = () => {
  const q = new URLSearchParams(window.location.search);
  return q.get("mko") ? { partner_type: "makloon", partner_id: q.get("makloon") || "", warehouse_id: q.get("wh") || "", po_ids: [q.get("mko")] } : null;
};

/** Operasi Gudang › Barang Masuk: Kedatangan, Akan datang, Selisih pemasok, Terima per PO (cara lama). */
export default function GoodsReceiptsView({ currentUser, selectedEntity, focusDoc, onClearFocus, onOpenPO, onOpenDocument }) {
  const { menuGudang } = useEntityScope() || {};
  const [tab, setTab] = useState("list");
  const [rows, setRows] = useState(null);   // 23 Okt — null = sedang dimuat (dulu [] → "Belum ada kedatangan" saat memuat)
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [kindF, setKindF] = useState("");
  const [whF, setWhF] = useState("");
  const [openId, setOpenId] = useState(() => new URLSearchParams(window.location.search).get("grn") || "");
  const [wizard, setWizard] = useState(mkoPreset);
  const [legacyPo, setLegacyPo] = useState("");
  const [err, setErr] = useState("");
  const [loadErr, setLoadErr] = useState(null);   // FIX-8 (B1b UI-49) — galat muat daftar (403 ≠ "belum ada")
  const { isGrn, entityOf, data: modeData } = useReceivingMode();
  // G3-A — "Semua PT" (termasuk akun gudang, yang tidak memilih PT): cara lama hilang bila tidak ada PT yang memakainya lagi.
  const ptDilihat = selectedEntity && selectedEntity !== "all" ? [selectedEntity] : (modeData?.entities || []).map((e) => e.entity_id);
  const grnOnly = ptDilihat.length > 0 && ptDilihat.every((id) => isGrn(id) && !(entityOf(id)?.legacy_in_flight || []).length);
  // PR-T7 (#20) — tab "Scan Terima per PO" (mode lama) = `wms.update` (POST /inbound/tasks/* — pemindaian terima);
  // pintasan Pengaturan OCR = boleh membuka salah satu tab layar tujuannya (`ReceivingOcrSettings`): goods_receipt.review
  // (Profil SJ, Sample Uji OCR) · .approve (Biaya OCR) · .configure (Mode Penerimaan). Dulu daftar nama peran.
  const showLegacy = can(currentUser?.permissions, "wms", "update") && !grnOnly;
  const canOcrSettings = ["review", "approve", "configure"].some((a) => can(currentUser?.permissions, "goods_receipt", a));
  const bolehLihatTugas = can(currentUser?.permissions, "wms", "view");   // GET /inbound/tasks
  const canCreateGrn = can(currentUser?.permissions, "goods_receipt", "create");   // FE-04 — POST /goods-receipts
  // FIX-1 (K-B1-02) — kedatangan lintas PT di gedung lokasi kerja: buka/aksi GRN dikirim atas nama PT GRN.
  // FIX-5 (B3b LST-01) — dulu 100 kedatangan terbaru dipotong diam-diam (angka chip = baris termuat): kini jumlah
  // sungguhan dari server + "Muat berikutnya".
  const [meta, setMeta] = useState(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const load = useCallback(() => grnApi.listPage({ status, q }).then(({ rows: r, res }) => {
    const list = rememberDocEntities(r);
    setRows(list);
    setMeta(metaFromHeaders(res, list.length, 0));
    setLoadErr(null);
  }).catch((e) => { setErr(errText(e)); setLoadErr(e); setRows((r) => r || []); }), [status, q]);
  const loadMore = async () => {
    setMoreBusy(true);
    try {
      const { rows: r, res } = await grnApi.listPage({ status, q, skip: (rows || []).length });
      const list = rememberDocEntities(r);
      const next = [...(rows || []), ...list];
      setRows(next);
      setMeta(metaFromHeaders(res, next.length, 0));
    } catch (e) { setErr(errText(e)); } finally { setMoreBusy(false); }
  };
  useEffect(() => { if (!openId) load(); }, [load, openId, selectedEntity]);
  const visible = useMemo(() => (rows || []).filter((r) => (!kindF || r.partner_type === kindF) && (!whF || r.warehouse_id === whF)),
    [rows, kindF, whF]);
  const whOptions = useMemo(() => warehouseOptions(rows, whF), [rows, whF]);
  useEffect(() => {
    if (!focusDoc?.focus_id) return;
    if (focusDoc.focus_type === "goods_receipt") setOpenId(focusDoc.focus_id);
    if (focusDoc.focus_type === "purchase_order" && focusDoc.tab === "inbound" && showLegacy) {
      setTab("legacy"); setLegacyPo(focusDoc.focus_id);
    } else if (focusDoc.focus_type === "purchase_order" && focusDoc.tab === "inbound" && !canCreateGrn && onOpenDocument) {
      // PK-44 — tautan tugas terima (Jejak Dokumen) = PO induknya. Peran yang tidak memindai terima dan tidak membuat
      // kedatangan dibuka di rincian PO-nya (bukan wizard kedatangan baru yang pasti ditolak).
      onOpenDocument({ view: "purchasing", focus_type: "purchase_order", focus_id: focusDoc.focus_id, origin: focusDoc.origin });
    } else if (focusDoc.focus_type === "purchase_order") {
      axios.get(`${API}/purchase-orders/${focusDoc.focus_id}`).then((r) => setWizard({
        partner_type: "supplier", partner_id: r.data.supplier_id, warehouse_id: r.data.warehouse_id, po_ids: [r.data.id],
      })).catch((e) => setErr(errText(e)));
    }
    onClearFocus?.();
  }, [focusDoc, onClearFocus]); // eslint-disable-line react-hooks/exhaustive-deps

  // Barang yang tiba dibuka di cara terima yang dipakai PT-nya; tugas yang sedang dihitung → kedatangannya.
  const terima = (t) => {
    if (t.grn_active_id) setOpenId(t.grn_active_id);
    else if (showLegacy && (!isGrn(t.entity_id) || t.legacy_in_flight)) { setLegacyPo(t.po_id || ""); setTab("legacy"); }
    else setWizard({ partner_type: "supplier", partner_id: t.supplier_id || "", warehouse_id: t.warehouse_id || "", po_ids: [t.po_id].filter(Boolean) });
  };

  if (openId) return <div className="p-4 pb-28 lg:p-0 lg:pb-4"><GrnDetail grnId={openId} user={currentUser} onBack={() => setOpenId("")} /></div>;
  const tabs = [["list", "Kedatangan"], ...(bolehLihatTugas ? [["datang", "Akan datang"]] : []), ["variance", "Selisih pemasok"], ...(showLegacy ? [["legacy", "Terima per PO"]] : [])];
  const clientFilter = Boolean(kindF || whF);
  return (
    <div className="p-4 pb-28 lg:p-0 lg:pb-4" data-testid="goods-receipts-view">
      <PageTabs value={tab} onChange={setTab} ariaLabel="Tab Barang Masuk"
        tabs={tabs.map(([k, l]) => ({ key: k, label: l, testId: `grn-view-tab-${k}` }))} aksi={(<>
        <HelpTip testId="grn-bantuan" text="Kedatangan: foto surat jalan dibaca otomatis, lalu barang dihitung dan dicocokkan dengan PO. Akan datang: barang yang sudah dipesan dan ditunggu gudang. Selisih pemasok: rekap selisih kedatangan per pemasok. Terima per PO: cara lama, hanya untuk PT yang masih memakainya." />
        {canOcrSettings && (
          <a data-testid="grn-open-ocr-settings" href="?view=settings-receiving-ocr" title="Profil surat jalan, contoh uji, biaya baca foto, dan cara terima"
            className="secondary-button shrink-0"><Settings size={16} aria-hidden="true" /> Pengaturan baca surat jalan</a>
        )}
      </>)} />
      <ErrorBox text={err} />
      {tab === "variance" ? <SupplierVariancePanel onOpenGrn={setOpenId} /> : tab === "datang" ? (
        <AkanDatang onTerima={canCreateGrn || showLegacy ? terima : undefined} />
      ) : tab === "legacy" ? (
        <div data-testid="grn-legacy-inbound">
          <InboundScanInterface user={currentUser} focusPoId={legacyPo} onFocusConsumed={() => setLegacyPo("")} onOpenPO={onOpenPO}
            onOpenDocument={onOpenDocument} />
        </div>
      ) : (<>
        {/* Status disaring server; jenis mitra & gudang menyaring kedatangan yang sudah dimuat. */}
        <ListToolbar testId="grn-filter-bar" count={rows ? `${formatQty(clientFilter ? visible.length : (meta?.total ?? rows.length))} kedatangan` : "Memuat…"} actions={(
          <>
            <ExportMenu dataset="goods_receipts" label="kedatangan" scope="work" testId="grn-export"
              filters={[status && ["status", "in", status.split(",")], kindF && ["partner_type", "eq", kindF],
                whF && ["warehouse_id", "eq", whF]]} search={q} sort={[{ key: "created_at", dir: "desc" }]} />
            {canCreateGrn && <Button jenis="utama" icon={Plus} testId="grn-new-button" onClick={() => setWizard({})}>Kedatangan baru</Button>}
          </>
        )}>
          <SearchInput value={q} onChange={setQ} placeholder="Cari nomor kedatangan, surat jalan, atau mitra" testId="grn-search" />
          <SaringanPt />
          <FilterSelect testId="grn-status" ariaLabel="Status kedatangan" value={status} onChange={setStatus} options={FILTERS.map(([key, label]) => ({ key, label }))} />
          <FilterSelect testId="grn-kind" ariaLabel="Jenis mitra" value={kindF} onChange={setKindF}
            options={[{ key: "", label: "Semua mitra" }, { key: "supplier", label: "Pemasok" }, { key: "makloon", label: "Makloon" }]} />
          <SaringanGudang testId="grn-wh" value={whF} onChange={setWhF} options={whOptions} />
        </ListToolbar>
        <ResponsiveTable testId="grn-list" rows={visible} rowKey="id" rowTestId={(r) => `grn-card-${r.id}`} onRowClick={(r) => setOpenId(r.id)}
          loading={rows === null} error={loadErr} onRetry={load} what="kedatangan" filtered={Boolean(status || q || clientFilter)}
          onReset={() => { setStatus(""); setQ(""); setKindF(""); setWhF(""); }}
          empty={canCreateGrn ? "Belum ada kedatangan. Catat barang yang tiba lewat Kedatangan baru." : "Belum ada kedatangan."}
          footer={<ListLimitNote meta={meta} noun="kedatangan" onMore={loadMore} loading={moreBusy} testId="grn-list-limit"
            hint={clientFilter ? "saringan jenis mitra dan gudang hanya atas kedatangan yang sudah dimuat." : ""} />}
          columns={[
            { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => (
              <span className="inline-flex items-center gap-1.5">
                <DocNumber number={r.number} entityId={docEntityId(r)} testId={`grn-number-${r.id}`} />{!menuGudang && r.work_entity_id && <EntityBadge entityId={r.work_entity_id} />}
              </span>) },
            { key: "partner_name", header: "Pemasok atau mitra", mobile: "title", lebar: 230 },
            { key: "dn_number", header: "Surat jalan", lebar: 160, render: (r) => r.dn_number || "Belum diisi" },
            { key: "warehouse_name", header: "Gudang", lebar: 180, render: (r) => <span data-testid={`grn-card-wh-${r.id}`}>{r.warehouse_name || "Belum diisi"}</span> },
            { key: "lines", header: "Barang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.lines || 0)} baris` },
            { key: "created_at", header: "Dicatat", render: (r) => <span title={[formatDateTime(r.created_at), r.created_by].filter(Boolean).join(", ")}>{formatDate(r.created_at)}</span> },
            { key: "status", header: "Status", mobile: "badge", render: (r) => (
              <span className="inline-flex items-center gap-1"><GrnStatusBadge status={r.status} />
                {r.open_blockers > 0 && <StatusBadge tone="danger" icon="alert">{r.open_blockers} selisih</StatusBadge>}</span>) },
          ]} />
      </>)}
      {wizard && <GrnCreateWizard preset={wizard} onClose={() => setWizard(null)} onCreated={(g) => { setWizard(null); setOpenId(g.id); }} />}
    </div>
  );
}
