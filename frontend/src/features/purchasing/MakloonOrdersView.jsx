/**
 * MakloonOrdersView — daftar order makloon (kain/bahan yang dikerjakan mitra) dan jendela rinciannya.
 * GET /makloon-orders?page=… : pencarian, saringan, tenggat, dan nama mitra dihitung server.
 */
import { useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import useFocusDoc from "../../hooks/useFocusDoc";
import { formatDateShort, formatQty } from "../../utils/formatters";
import { domainLabels } from "../../utils/statusVocab";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FocusNotice from "../../components/FocusNotice";
import LineFilter from "../../components/LineFilter";   // FASE L
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringHp from "../../components/SaringHp";
import StatusBadge from "../../components/StatusBadge";
import MakloonOrderDetailPanel from "./MakloonOrderDetailPanel";
import MakloonWizard from "./makloon/MakloonWizard";
import { Samping, cakupan, useDaftarBerstatus } from "./daftarBagian";
import { KOLOM_UNDUH_ORDER_MAKLOON } from "./kolomUnduh";

const DIPROSES = "in_process,partially_received";
const STATUS = Object.entries(domainLabels("makloon_order"));
const hasilAkhir = (o) => { const s = (o.steps || [])[(o.steps || []).length - 1] || {};
  return { jadi: s.status === "received" ? s.actual_output_qty : s.expected_output_qty, unit: s.output_unit || "", pasti: s.status === "received" }; };

const KOLOM = [
  { key: "mko_number", header: "Nomor", mobile: "title", render: (o) => <span className="font-semibold text-kn-action">{o.mko_number}</span> },
  { key: "mitra", header: "Mitra", mobile: "subtitle", lebar: 145, render: (o) => o.mitra_kini || "Belum diisi" },
  { key: "bahan", header: "Bahan", priority: 1, lebar: 130, render: (o) => o.material_name },
  { key: "jumlah", header: "Jumlah bahan", align: "right", priority: 3, render: (o) => `${formatQty(o.material_qty)} ${o.material_unit || ""}` },
  { key: "hasil", header: "Hasil", priority: 2, lebar: 130, render: (o) => o.final_output_name },
  { key: "jadi", header: "Jumlah hasil", align: "right", priority: 4, render: (o) => { const h = hasilAkhir(o);
    return h.jadi ? <>{formatQty(h.jadi)} {h.unit}{!h.pasti && <Samping>perkiraan</Samping>}</> : "—"; } },
  { key: "tenggat", header: "Tenggat", align: "right", priority: 5,
    render: (o) => (o.tenggat ? <span className={o.telat ? "text-kn-danger-text" : ""}>{formatDateShort(o.tenggat)}{o.telat ? " telat" : ""}</span> : "—") },
  { key: "status", header: "Status", mobile: "badge",
    render: (o) => (
      <><StatusBadge domain="makloon_order" status={o.status} />
        {o.approval_status === "pending" && <Samping perlu testId={`mko-approval-badge-${o.id}`}>menunggu persetujuan</Samping>}
        {o.po_bahan_belum && <Samping perlu testId={`mko-po-bahan-badge-${o.id}`}>PO bahan belum dibuat</Samping>}
        {(o.claim_summary?.needs_action || 0) > 0 && <Samping perlu testId={`mko-claim-badge-${o.id}`}>{o.claim_summary.needs_action} klaim</Samping>}</>) },
];

export default function MakloonOrdersView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [cari, setCari] = useState("");
  const [status, setStatus] = useState("");
  const [lini, setLini] = useState("");
  const [buat, setBuat] = useState(false);
  const [rinci, setRinci] = useState(null);
  const [galat, setGalat] = useState("");
  const h = useDaftarBerstatus("/makloon-orders", { params: { ...cakupan(selectedEntity), ...(lini ? { line: lini } : {}) }, status, search: cari });
  const bolehBuat = can(currentUser?.permissions, "makloon_order", "create");   // POST /makloon-orders
  const semua = STATUS.reduce((n, [k]) => n + h.jumlah(k), 0);
  // PK-44 (IA-04) — tautan dokumen membuka rincian order makloon ber-id itu (dicek ada dulu → pemberitahuan bila tidak).
  const fokus = useFocusDoc(focusDoc, "makloon_order", async (id) => {
    await axios.get(`${API}/makloon-orders/${id}`);
    setRinci(id);
  }, onClearFocus);
  const kartu = (key, label, id) => ({ label, value: key ? h.jumlah(key) : semua, active: !!key && status === key, testId: `mko-stat-${id}`,
    onClick: () => setStatus(key && status !== key ? key : "") });
  const kosongkan = () => { setCari(""); setStatus(""); setLini(""); };

  return (
    <div data-testid="makloon-orders-view" className="view-container">
      <PageHeader title={<span data-testid="makloon-orders-title">Order Makloon</span>}
        help="Bahan yang dikirim ke mitra untuk ditenun, dirajut, dicelup, atau dicetak, sampai hasilnya diterima kembali." />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="mko-error" />
      <FocusNotice {...fokus} testId="mko-focus-notice" />
      <MetricRow testId="mko-stats" items={[kartu("", "Semua order", "all"), kartu("draft", "Draf", "draft"), kartu(DIPROSES, "Diproses", "process"),
        kartu("completed", "Selesai", "completed")]} />
      <ListToolbar testId="mko-filters" count={`${h.total} order`}
        actions={bolehBuat && <Button jenis="utama" icon={Plus} testId="create-makloon-order-button" onClick={() => setBuat(true)}>Buat order</Button>}>
        <SearchInput testId="mko-search" placeholder="Cari nomor, bahan, hasil, atau mitra" value={cari} onChange={setCari} />
        <SaringHp testId="mko-saring" aktif={[status, lini].filter(Boolean).length} onReset={() => { setStatus(""); setLini(""); }}>
          <LineFilter value={lini} onChange={setLini} storageKey="makloon-orders" allowed={currentUser?.allowed_line_codes} testId="mko-line-filter" />
          <FilterSelect testId="mko-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
            options={[{ key: "", label: "Semua status", count: semua }, { key: DIPROSES, label: "Diproses (semua)", count: h.jumlah(DIPROSES) },
              ...STATUS.map(([key, label]) => ({ key, label, count: h.jumlah(key) }))]} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="mko-list" what="order makloon" rows={h.items} columns={KOLOM} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(o) => setRinci(o.id)} activeKey={rinci} rowTestId={(o) => `mko-row-${o.id}`} filtered={Boolean(cari || status || lini)} onReset={kosongkan}
        empty="Belum ada order makloon. Buat order untuk mengirim bahan ke mitra."
        footer={<PaginationBar testId="mko-pager" label="order" {...propHalaman(h)}
          exportConfig={{ filename: "order-makloon", columns: KOLOM_UNDUH_ORDER_MAKLOON, rows: h.items, fetchAll: h.fetchAll }}
          exportSpec={{ dataset: "makloon_orders", label: "order-makloon", search: cari, sort: [{ key: "created_at", dir: "desc" }],
            filters: [status && (status.includes(",") ? ["status", "in", status.split(",")] : ["status", "eq", status]), lini && ["line_code", "eq", lini]] }} />} />

      {rinci && <MakloonOrderDetailPanel mkoId={rinci} currentUser={currentUser} onBack={() => setRinci(null)} onChanged={h.refresh} />}
      {buat && <MakloonWizard selectedEntity={selectedEntity} onClose={() => setBuat(false)} onError={setGalat}
        onSaved={(o) => { setBuat(false); h.refresh(); if (o?.id) setRinci(o.id); }} />}
    </div>
  );
}
