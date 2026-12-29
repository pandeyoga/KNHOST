/**
 * LandedCostView — Biaya Masuk: ongkos angkut, bea, asuransi, dan bongkar muat yang dibebankan ke nilai roll barang PO.
 * Nilai roll baru berubah sesudah dokumennya disetujui.
 */
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { useCanDecideMap } from "../../hooks/useCanDecide";   // KP-T4
import useFocusDoc from "../../hooks/useFocusDoc";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDateShort } from "../../utils/formatters";
import { domainLabels } from "../../utils/statusVocab";
import Button from "../../components/Button";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FocusNotice from "../../components/FocusNotice";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import LandedCostCreateModal from "./LandedCostCreateModal";
import LandedCostDetailPanel, { tanyaSetujui } from "./LandedCostDetailPanel";
import { cakupan, useDaftarBerstatus } from "./daftarBagian";

const STATUS = Object.entries(domainLabels("landed_cost"));
// KP-T4 — parameter pertanyaan "boleh memutus?" untuk dokumen yang menunggu persetujuan.
const lcDecideParams = (v) => (v.status === "pending_approval" ? { docKind: "landed_cost", entityId: v.entity_id, amount: v.total_cost || 0 } : null);
const poTeks = (v) => { const n = v.po_numbers || []; return n.length > 1 ? `${n[0]} +${n.length - 1} lainnya` : n[0]; };
const sisa = (v) => Number(v.financials?.outstanding || 0);
const KABAR = { submit: "dikirim untuk disetujui", approve: "disetujui, nilai rollnya sudah ditambah", reject: "ditolak", cancel: "dibatalkan", pay: "pembayarannya dicatat",
  batal: "dibatalkan, harga pokok rollnya turun lagi", batal_bayar: "pembayarannya dibatalkan, hutangnya terbuka lagi" };

const KOLOM = [
  { key: "voucher_number", header: "Nomor", mobile: "title", render: (v) => <span className="font-semibold text-kn-action">{v.voucher_number}</span> },
  { key: "provider_name", header: "Penyedia jasa", mobile: "subtitle", lebar: 220 },
  { key: "po", header: "PO", priority: 1, render: poTeks },
  { key: "tanggal", header: "Tanggal", align: "right", priority: 4, render: (v) => formatDateShort(v.voucher_date || v.created_at) },
  { key: "roll", header: "Roll", align: "right", priority: 3, render: (v) => `${v.target_roll_count || 0} roll` },
  { key: "total_cost", header: "Total biaya", align: "right", mobile: "amount", render: (v) => formatCurrency(v.total_cost) },
  { key: "sisa", header: "Belum dibayar", align: "right", priority: 2, render: (v) => <span className={sisa(v) > 0 ? "font-semibold" : "text-kn-text-2"}>{formatCurrency(sisa(v))}</span> },
  { key: "status", header: "Status", mobile: "badge", render: (v) => <StatusBadge domain="landed_cost" status={v.status} /> },
];
const CSV = [
  { key: "voucher_number", header: "Nomor" }, { key: "provider_name", header: "Penyedia Jasa" }, { key: "supplier_invoice_no", header: "No. Faktur" },
  { header: "PO", get: (v) => (v.po_numbers || []).join(", ") }, { header: "Tanggal", type: "date", get: (v) => v.voucher_date || v.created_at },
  { header: "Dibagi Menurut", get: (v) => ({ value: "Nilai", quantity: "Panjang" }[v.effective_basis || v.basis] || "") },
  { header: "Roll", type: "int", get: (v) => v.target_roll_count || 0 }, { header: "Total Biaya", type: "num", get: (v) => v.total_cost || 0 },
  { header: "Belum Dibayar", type: "num", get: sisa }, { header: "Status", get: (v) => domainLabels("landed_cost")[v.status] || v.status },
];

export default function LandedCostView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [ringkas, setRingkas] = useState(null);
  const [buat, setBuat] = useState(false);
  const [pos, setPos] = useState(null);      // null = belum termuat, bukan "belum ada PO"
  const [galatPo, setGalatPo] = useState("");
  const [rinci, setRinci] = useState(null);
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");
  const h = useDaftarBerstatus("/landed-costs", { params: cakupan(selectedEntity), status, search: cari });

  // KP-T4 — boleh setujui/tolak = jawaban server (izin + Aturan Persetujuan), bukan peringkat peran di layar.
  const semuaBaris = rinci && !h.items.some((v) => v.id === rinci.id) ? [...h.items, rinci] : h.items;
  const decide = useCanDecideMap(semuaBaris, lcDecideParams);
  const bolehPutus = (v) => !!(v && decide[v.id]?.allowed);
  const bolehBuat = can(currentUser?.permissions, "landed_cost", "create");   // POST /landed-costs
  // PK-44 (IA-04) — tautan dokumen membuka rincian biaya masuk ber-id itu.
  const fokus = useFocusDoc(focusDoc, "landed_cost", async (id) => setRinci((await axios.get(`${API}/landed-costs/${id}`)).data), onClearFocus);

  const muatRingkas = () => axios.get(`${API}/landed-costs/payables/summary`, { params: cakupan(selectedEntity) })
    .then((r) => setRingkas(r.data)).catch(() => setRingkas(null));
  useEffect(() => { setRinci(null); muatRingkas(); }, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps

  const segar = () => { h.refresh(); muatRingkas(); };
  async function muatPo() {
    setPos(null); setGalatPo("");
    try {
      const r = await axios.get(`${API}/purchase-orders`, { params: { ...cakupan(selectedEntity), ringkas: 1 } });
      setPos((Array.isArray(r.data) ? r.data : []).filter((p) => !["waiting_approval", "rejected", "cancelled", "draft"].includes(p.status)));
    } catch (e) { setGalatPo(apiErrorText(e, "Daftar PO tidak bisa dimuat.")); }
  }
  const bukaBuat = () => { setBuat(true); muatPo(); };
  function sesudah(aksi, dok) { setNotice(`${dok.voucher_number} ${KABAR[aksi] || aksi}.`); setRinci((r) => (r?.id === dok.id ? dok : r)); segar(); }
  async function cepat(v, aksi) {
    const ya = aksi === "approve" ? await tanyaSetujui(v)
      : await askConfirm({ title: `Kirim ${v.voucher_number} untuk disetujui?`, message: `Total biaya ${formatCurrency(v.total_cost)}.`, confirmLabel: "Kirim" });
    if (!ya) return;
    setSibuk(v.id);
    try { sesudah(aksi, (await axios.post(`${API}/landed-costs/${v.id}/${aksi}`, {})).data); }
    catch (e) { setGalat(apiErrorText(e, "Dokumen tidak bisa diproses.")); }
    finally { setSibuk(""); }
  }

  const semua = STATUS.reduce((n, [k]) => n + h.jumlah(k), 0);
  const kartu = (key, label, id, hint) => ({ label, hint, value: key ? h.jumlah(key) : semua, active: !!key && status === key, testId: `lc-tab-${id}`,
    onClick: () => setStatus(key && status !== key ? key : "") });
  const kosongkan = () => { setCari(""); setStatus(""); };

  return (
    <div data-testid="landed-cost-view" className="view-container">
      <PageHeader title={<span data-testid="landed-cost-title">Biaya Masuk</span>}
        help="Ongkos angkut, bea, asuransi, dan bongkar muat dibagi ke roll barang PO. Nilai roll baru berubah sesudah dokumennya disetujui." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="lc-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="lc-error" />
      <FocusNotice {...fokus} testId="lc-focus-notice" />
      <MetricRow testId="lc-summary" items={[
        kartu("", "Semua dokumen", "all", ringkas ? `${formatCurrency(ringkas.total_applied)} sudah dibebankan` : ""),
        kartu("pending_approval", "Menunggu persetujuan", "pending_approval"),
        kartu("applied", "Belum lunas", "applied", ringkas ? `Sisa ${formatCurrency(ringkas.total_outstanding)}` : ""),
        kartu("paid", "Lunas", "paid"),
      ]} />
      <ListToolbar testId="lc-toolbar" count={`${h.total} dokumen`}
        actions={bolehBuat && (
          <EntityGatedButton selectedEntity={selectedEntity} what="mencatat biaya masuk" data-testid="create-landed-cost-button"
            onClick={bukaBuat} className="primary-button"><Plus size={16} aria-hidden="true" /> Buat biaya masuk</EntityGatedButton>
        )}>
        <SearchInput testId="lc-search" placeholder="Cari nomor, PO, penyedia, atau faktur" value={cari} onChange={setCari} />
        <FilterSelect testId="lc-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={[{ key: "", label: "Semua status", count: semua }, ...STATUS.map(([key, label]) => ({ key, label, count: h.jumlah(key) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="lc-list" what="biaya masuk" rows={h.items} columns={KOLOM} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={setRinci} activeKey={rinci?.id} rowTestId={(v) => `lc-row-${v.id}`} filtered={Boolean(cari || status)} onReset={kosongkan} actionsHeader=""
        actions={(v) => (
          <>
            {v.status === "draft" && <Button kecil sibuk={sibuk === v.id} testId={`lc-quick-submit-${v.id}`} onClick={() => cepat(v, "submit")}>Kirim</Button>}
            {v.status === "pending_approval" && bolehPutus(v) && <Button kecil sibuk={sibuk === v.id} testId={`lc-quick-approve-${v.id}`} onClick={() => cepat(v, "approve")}>Setujui</Button>}
            {v.status === "applied" && <Button kecil testId={`lc-quick-pay-${v.id}`} onClick={() => setRinci({ ...v, bukaBayar: true })}>Bayar</Button>}
          </>
        )}
        empty="Belum ada biaya masuk. Buat dari PO yang barangnya sudah diterima."
        footer={<PaginationBar testId="lc-pager" label="dokumen" {...propHalaman(h)} exportConfig={{ filename: "biaya-masuk", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      <LandedCostCreateModal open={buat} pos={pos} galatPo={galatPo} onMuatPo={muatPo} selectedEntity={selectedEntity} onClose={() => setBuat(false)}
        onCreated={(v) => { setBuat(false); setNotice(`${v.voucher_number} ${v.status === "pending_approval" ? "dibuat dan menunggu persetujuan" : "disimpan sebagai draf"}.`); segar(); }} />
      {rinci && <LandedCostDetailPanel key={rinci.id} voucher={rinci} canApprove={bolehPutus(rinci)} decideHint={decide[rinci.id]?.message || ""}
        onClose={() => setRinci(null)} onAction={sesudah} />}
    </div>
  );
}
