import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { aksiTagihan } from "./aksiTagihan";
import { confirmBillApprove } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import useIntentKey from "../../hooks/useIntentKey";
import { Receipt, Plus, RefreshCw, Scale } from "lucide-react";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";   // pola UI 16 Nov
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate, sumMoney, todayWib } from "../../utils/formatters";
import { Angka, useHalaman } from "../finance/tabelUang";
import ErrorNotice from "../../components/ErrorNotice";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import EntityBadge from "../../components/EntityBadge";
import PaginationBar from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";

// FASE P6 — kolom Unduh CSV (mengikuti kolom tabel vendor bill).
const CSV_COLUMNS = [
  { key: "bill_number", header: "Nomor Tagihan" },
  { key: "supplier_name", header: "Supplier" },
  { key: "po_number", header: "No. PO" },
  { header: "Jenis", get: (b) => (b.bill_type === "expense" ? "Tagihan biaya" : "Tagihan pemasok") },   // G4-C T10
  { header: "Jumlah Item", type: "int", get: (b) => b.items?.length || 0 },
  { key: "grand_total", header: "Total", type: "num" },
  { header: "Sisa", type: "num", get: (b) => Number(b.financials?.outstanding ?? b.outstanding ?? 0) },
  { key: "match_status", header: "Match" },
  { key: "status", header: "Status" },
  { key: "supplier_invoice_no", header: "Inv. Supplier" },
  { key: "due_date", header: "Jatuh Tempo", type: "date" },
];
import VendorBillCreateModal from "./VendorBillCreateModal";
import ExpenseBillModal from "./ExpenseBillModal";   // G4-C T10 — tagihan biaya pemasok non-produk
import VendorBillDetailPanel from "./VendorBillDetailPanel";
import DetailModal from "../../components/DetailModal";
import { can } from "../../config/roles";
import { useCanDecideMap } from "../../hooks/useCanDecide";   // KP-T4
import useFocusDoc from "../../hooks/useFocusDoc";
import useViewPreset from "../../hooks/useViewPreset";   // tinjauan akhir G6 M-1 — tab dari baris papan
import FocusNotice from "../../components/FocusNotice";
import { SupplierCardLink } from "../finance/cards/partyCards";   // MN-T3 — nama pemasok → kartu pemasok
import PaySupplierModal from "../finance/payments/PaySupplierModal";   // MN-T3 — satu form Bayar pemasok
import { labelDitahan } from "./tagihanPo";
import { labelBerulang } from "../finance/recurring/recurringShared";   // G6-A (VB-3) — draf berulang

/**
 * VendorBillsView (Fase 5.2 — P0-2) — Tagihan Supplier (Vendor Bill) + 3-Way Matching.
 * AP berbasis bill posted. PO ↔ GR ↔ Bill dicocokkan dengan toleransi qty & harga.
 * G4-C T10 (VB-2) — tagihan BIAYA pemasok non-produk tampil di daftar yang sama bagi pemegang `expense_bill.view`
 * (server menyaring per jenis hutang, T8); saringan Jenis (`?ledger=usaha|biaya`) bagi pemegang kedua izin lihat;
 * tombol "Buat tagihan biaya" (`expense_bill.create`, satu PT); rekonsiliasi Hutang Biaya di bawah rekonsiliasi usaha.
 */
const JENIS = [
  { key: "", label: "Semua jenis" },
  { key: "usaha", label: "Tagihan pemasok (Hutang Usaha)" },
  { key: "biaya", label: "Tagihan biaya (Hutang Biaya)" },
];
const biayaBill = (b) => b?.bill_type === "expense";
const TABS = [
  { key: "all", label: "Semua" },
  { key: "draft", label: "Draf" },
  { key: "pending_approval", label: "Menunggu Persetujuan" },
  { key: "posted", label: "Terposting (belum lunas)" },
  { key: "paid", label: "Lunas" },
  { key: "cancelled", label: "Dibatalkan" },
];

const STATUS_LABEL = { draft: "Draf", pending_approval: "Menunggu persetujuan", posted: "Terposting", paid: "Lunas", cancelled: "Dibatalkan",
  awaiting_invoice: "Menunggu faktur" };   // tagihan jasa makloon (MP-T4b) — dulu kode mentah
const COCOK = { matched: { label: "Cocok", tone: "success", icon: "check" }, warning: { label: "Selisih", tone: "warning", icon: "alert" },
  blocked: { tone: "danger", icon: "ban" } };
const LEWAT = ["1-30", "31-60", "61-90", ">90"];
// PK-41 (RP-07) — judul kelompok umur hutang dari server (`aging_labels`); cadangan = judul baku.
const AP_LABELS = { not_due: "Belum jatuh tempo", "1-30": "1–30 hari", "31-60": "31–60 hari", "61-90": "61–90 hari", ">90": "> 90 hari" };
function apLabel(summary, key) {
  return (summary?.aging_labels || []).find((b) => b.key === key)?.label || AP_LABELS[key];
}

/** PK-41 (RP-07) — kartu pencocokan sisa tagihan ↔ saldo akun hutang (angka rupiah utuh satu baris). */
function ApReconciliation({ rec }) {
  const rp = (v, testId) => <b className="whitespace-nowrap tabular-nums text-kn-text" data-testid={testId}>{formatCurrency(v || 0)}</b>;
  const beda = Math.abs(Number(rec.unexplained || 0)) >= 0.005;
  return (
    <div className="text-fs-13 text-kn-text-2" data-testid="vb-ap-reconciliation">
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span>Tagihan belum lunas</span>{" "}{rp(rec.bills_outstanding, "vb-rec-bills")}
        {" "}<span>+ Biaya masuk belum dibayar</span>{" "}{rp(rec.landed_cost_outstanding, "vb-rec-landed")}
        {" "}<span>− Nota debit belum dipotong</span>{" "}{rp(rec.debit_notes_open, "vb-rec-debit")}
        {" "}<span>=</span>{" "}{rp(rec.expected_gl, "vb-rec-expected")}
        {" "}<span aria-hidden="true">·</span>{" "}<span>Saldo akun hutang</span>{" "}{rp(rec.gl_balance, "vb-rec-gl")}
      </p>
      <p className={`mt-0.5 ${beda ? "text-kn-danger-text" : "text-kn-success-text"}`} data-testid="vb-rec-unexplained">
        {beda
          ? <>Selisih belum dijelaskan <b className="whitespace-nowrap tabular-nums">{formatCurrency(rec.unexplained)}</b> — telusuri jurnal ke akun hutang di luar tagihan, biaya masuk, dan retur beli.</>
          : "Cocok dengan saldo akun hutang."}
      </p>
    </div>
  );
}

// KP-T4 — parameter pertanyaan "boleh memutus?" untuk tagihan yang menunggu persetujuan.
const vbDecideParams = (b) => (b.status === "pending_approval"
  ? { docKind: b.bill_type === "campaign_expense" ? "vendor_bill.kampanye" : b.bill_type === "expense" ? "vendor_bill.biaya"
    : "vendor_bill", entityId: b.entity_id, amount: b.grand_total ?? b.total_amount ?? 0 } : null);

/** G4-C T10 — rekonsiliasi Hutang Biaya: sisa tagihan biaya ↔ saldo akun Hutang Biaya (server `reconciliation_by_ledger`). */
function ApReconciliationBiaya({ rec }) {
  const beda = Math.abs(Number(rec.unexplained || 0)) >= 0.005;
  return (
    <div className="mt-4 border-t border-kn-divider pt-4 text-fs-13 text-kn-text-2" data-testid="vb-ap-reconciliation-biaya">
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span>Tagihan biaya belum lunas</span>{" "}
        <b className="whitespace-nowrap tabular-nums text-kn-text" data-testid="vb-rec-biaya-bills">{formatCurrency(rec.bills_outstanding || 0)}</b>
        {" "}<span aria-hidden="true">·</span>{" "}<span>Saldo akun Hutang Biaya</span>{" "}
        <b className="whitespace-nowrap tabular-nums text-kn-text" data-testid="vb-rec-biaya-gl">{formatCurrency(rec.gl_balance || 0)}</b>
      </p>
      <p className={`mt-0.5 ${beda ? "text-kn-danger-text" : "text-kn-success-text"}`} data-testid="vb-rec-biaya-unexplained">
        {beda ? <>Selisih belum dijelaskan <b className="whitespace-nowrap tabular-nums">{formatCurrency(rec.unexplained)}</b> — telusuri jurnal ke akun Hutang Biaya di luar tagihan biaya.</>
          : "Cocok dengan saldo akun Hutang Biaya."}
      </p>
    </div>
  );
}

/** Pesan halaman sesudah aksi dari rincian tagihan. S4 (pelatihan 18 Nov) — `payment_void` dulu tampil mentah:
 *  "VB-00012: payment_void." */
export const PESAN_AKSI_TAGIHAN = { jatuh_tempo: "jatuh tempo diganti", ubah: "draf diperbarui", submit: "dikirim", approve: "disetujui & terposting", reject: "ditolak", cancel: "dibatalkan",
  attachment: "lampiran diunggah",
  pay: "pembayaran dicatat", payment_void: "pembayaran dibatalkan, jurnalnya dibalik — hutang terbuka kembali" };

const AP_STATUS = ["posted", "paid"];   // status tagihan yang sudah menjadi hutang

export default function VendorBillsView({ currentUser, selectedEntity, focusDoc, onClearFocus, onOpenDocument }) {
  const { entities } = useEntityScope();
  const [pos, setPos] = useState([]);
  const [summary, setSummary] = useState(null);
  const [counts, setCounts] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("all");
  // Tinjauan akhir G6 M-1 (INV-HOME-01) — baris papan "Tagihan supplier menunggu ACC" membawa preset tab
  // (`QUEUE_PRESETS["vendor_bill"]`); tab "Menunggu Persetujuan" = definisi antrean yang sama di server.
  useViewPreset("vendor-bills", (p) => { if (p.status !== undefined) { setTab(p.status || "all"); } });
  // Pola UI 16 Nov — kartu umur hutang = saringan cepat ("" = daftar biasa; "open" = semua hutang terbuka; selain itu
  // "lewat" = semua yang lewat jatuh tempo; atau kunci kelompok umur `not_due`/`1-30`/…). Barisnya = `bills` ringkasan hutang, sumber yang sama dengan angka kartu.
  const [aging, setAging] = useState("");
  const [cocokkan, setCocokkan] = useState(false);   // jendela "Cocokkan buku besar"
  const [search, setSearch] = useState("");
  // PG-543 — "Catat tagihan" di Barang belum ditagih membawa PO-nya (`?view=vendor-bills&po=<id>`): formnya terbuka dengan PO itu terpilih.
  const [poAwal] = useState(() => new URLSearchParams(window.location.search).get("po") || "");
  const [showCreate, setShowCreate] = useState(false);
  const [showBiaya, setShowBiaya] = useState(false);   // G4-C T10 — pop-up Buat tagihan biaya
  const [ledger, setLedger] = useState("");            // G4-C T10 — saringan Jenis ("" = semua jenis terlihat)
  const [detail, setDetail] = useState(null);
  // PK-12 — aksi cepat baris (Kirim / Setujui): satu niat per aksi = satu Idempotency-Key; tombol mati selama menunggu.
  const [quickBusy, setQuickBusy] = useState("");
  const quickIntents = { submit: useIntentKey("vbsub"), approve: useIntentKey("vbapv") };

  const perms = currentUser?.permissions;
  const canCreate = can(perms, "vendor_bill", "create");   // POST /vendor-bills
  useEffect(() => {
    if (!poAwal || !canCreate) return;
    setShowCreate(true);
    const url = new URL(window.location.href);
    url.searchParams.delete("po");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }, [poAwal, canCreate]);
  const canCreateBiaya = can(perms, "expense_bill", "create");   // G4-C T10 — POST /expense-bills
  // G4-C T10 — izin per JENIS tagihan (server `_izin_jenis`): tagihan biaya = `expense_bill.*`, lainnya `vendor_bill.*`.
  const boleh = (b, aksi) => can(perms, biayaBill(b) ? "expense_bill" : "vendor_bill", aksi);
  const canPay = (b) => boleh(b, "pay");   // MN-T3 — = POST /vendor-bills/{id}/pay
  const canUpdate = (b) => boleh(b, "update");   // Kirim cepat = POST …/submit (temuan F11)
  const duaJenis = can(perms, "vendor_bill", "view") && can(perms, "expense_bill", "view");
  const [payBill, setPayBill] = useState(null);

  // P2 — paginasi server-side; tab status jadi filter server, search q server-side.
  const params = useMemo(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    if (tab !== "all") p.status = tab;
    if (ledger) p.ledger = ledger;
    return p;
  }, [selectedEntity, tab, ledger]);
  const paged = usePagedList("/vendor-bills", { pageSize: 20, params, search });
  const filtered = paged.items;   // sudah difilter status di server
  const loading = paged.loading;
  // KP-T4 — boleh setujui/tolak = jawaban server (izin + Aturan Persetujuan), bukan peringkat peran di layar.
  const decide = useCanDecideMap(detail ? [...filtered, detail] : filtered, vbDecideParams);
  // S2 (pelatihan 18 Nov) — kontrol dua orang (`kontrol.tagihan_pemasok`): pembuat tagihan tidak menyetujui tagihannya
  // sendiri (server 403). Dulu Manajer pembuat melihat [Setujui & Posting] lalu ditolak; kini petunjuknya tampil — pola
  // yang sama dengan "PO Anda — disetujui orang lain". Tanpa nama peran (INV-ROLE-02): pembuat siapa pun diarahkan ke orang lain.
  // G4-C T10 — tagihan biaya: pengaju & pengubah draf juga bukan pemutusnya (kontrol `tagihan_biaya`, T6).
  const milikSendiri = (b) => !!(b && currentUser?.id && (b.created_by_id === currentUser.id
    || (biayaBill(b) && (b.submitted_by_id === currentUser.id || (b.editors || []).includes(currentUser.id)))));
  const canApproveDoc = (b) => !!(b && decide[b.id]?.allowed) && !milikSendiri(b);

  useEffect(() => { loadMeta(); }, [selectedEntity, ledger]); // eslint-disable-line

  async function loadMeta() {
    try {
      const mp = (selectedEntity && selectedEntity !== "all") ? { entity_id: selectedEntity } : {};
      if (ledger) mp.ledger = ledger;
      const [poRes, sRes, cRes] = await Promise.all([
        axios.get(`${API}/purchase-orders`, { params: { ...mp, ledger: undefined, ringkas: 1 } }).catch(() => ({ data: [] })),
        axios.get(`${API}/vendor-bills/payables/summary`, { params: mp }).catch(() => ({ data: null })),
        axios.get(`${API}/vendor-bills/status-counts`, { params: mp }).catch(() => ({ data: {} })),
      ]);
      const poData = Array.isArray(poRes.data) ? poRes.data : (poRes.data?.items || []);
      // PO yang bisa ditagih: sudah disetujui/diterima (bukan draft/menunggu/batal/ditolak)
      const billable = poData.filter(
        (p) => !["waiting_approval", "rejected", "cancelled", "draft"].includes(p.status));
      setPos(billable);
      setSummary(sRes.data);
      setCounts(cRes.data || {});
    } catch { /* tidak menghalangi daftar */ }
  }

  const reload = () => { paged.refresh(); loadMeta(); };

  // Kartu umur aktif → tagihan berhutang terbuka di kelompok itu (cari = kolom yang sama dengan cari server).
  const agingRows = useMemo(() => {
    if (!aging) return null;
    const term = search.trim().toLowerCase();
    return (summary?.bills || []).filter((r) => aging === "open" || r.aging_bucket === aging || (aging === "lewat" && LEWAT.includes(r.aging_bucket)))
      .filter((r) => !term || [r.bill_number, r.supplier_name, r.po_number, r.supplier_invoice_no]
        .some((v) => String(v || "").toLowerCase().includes(term)))
      .map((r) => ({ ...r, id: r.bill_id }));
  }, [aging, summary, search]);
  const h = useHalaman(agingRows || []);
  const rows = agingRows ? h.pageRows : filtered;
  const jumlah = agingRows ? `${agingRows.length} tagihan berhutang` : `${paged.total ?? 0} tagihan`;

  // Baris ringkasan hutang tidak membawa isi tagihan (item, linimasa) — rinciannya diambil dulu.
  async function openBill(b) {
    if (b.jenis === "biaya_masuk") {   // PP-22 — biaya masuk ikut daftar hutang; rincian dan bayarnya di Biaya Masuk
      onOpenDocument?.({ view: "landed-cost", nav_id: "accounts-payable", focus_type: "landed_cost", focus_id: b.id, number: b.bill_number });
      return;
    }
    if (!b.aging_bucket) { setDetail(b); return; }
    try {
      const r = await axios.get(`${API}/vendor-bills/${b.id}`);
      setDetail(r.data);
    } catch (e) { setError(e.response?.data?.detail || "Gagal memuat rincian tagihan."); }
  }

  async function refreshDetail(id) {
    try {
      const r = await axios.get(`${API}/vendor-bills/${id}`);
      setDetail(r.data);
    } catch { /* ignore */ }
  }

  // PK-44 (IA-04) — tautan dokumen (Jejak / Dokumen Terkait) membuka rincian tagihan ber-id itu.
  const fokus = useFocusDoc(focusDoc, "vendor_bill", async (id) => {
    const r = await axios.get(`${API}/vendor-bills/${id}`);
    setDetail(r.data);
  }, onClearFocus);

  function onCreated(bill, submitted) {
    setShowCreate(false);
    const msg = bill.status === "posted" ? "langsung terposting (cocok bersih)"
      : bill.status === "pending_approval" ? "menunggu persetujuan (ada selisih)" : "disimpan sebagai draf";
    setNotice(`Tagihan ${bill.bill_number} dibuat — ${msg}.`);
    reload();
  }

  async function onAction(action, data) {
    setNotice(`${data.bill_number}: ${PESAN_AKSI_TAGIHAN[action] || action}.`);
    if (action === "attachment") { refreshDetail(data.id); return; }   // G4-C T10 — muat ulang rincian (lampiran baru)
    setDetail(data);
    reload();
  }

  function onCreatedBiaya(bill, msg) {
    setShowBiaya(false);
    setNotice(msg);
    reload();
    if (bill?.id) refreshDetail(bill.id);   // langsung ke rincian: unggah lampiran lalu Ajukan
  }

  async function quickAct(bill, action, body) {
    if (quickBusy) return;
    // PK-13 (UX-03) — Setujui memposting hutang: tanya dulu (Kirim tetap langsung).
    if (action === "approve" && !(await confirmBillApprove(bill, entities))) return;
    setQuickBusy(`${bill.id}:${action}`);
    try {
      const payload = body || {};
      const r = await quickIntents[action].send({ id: bill.id, aksi: action, ...payload },
        (k) => aksiTagihan(action, bill.id, payload, k));
      const labels = { submit: "dikirim", approve: "disetujui & terposting" };
      setNotice(`${r.data.bill_number}: ${labels[action] || action}.`);
      reload();
    } catch (e) {
      setError(e.response?.data?.detail || `Gagal ${action}.`);
      if (action === "approve") reload();   // PP-12 — isinya bisa berubah sejak diajukan
    } finally { setQuickBusy(""); }
  }

  const sisa = (b) => b.financials?.outstanding ?? b.outstanding;
  const hariIni = todayWib();
  const lewat = (b) => (b.aging_bucket ? b.days_past_due > 0 : b.status === "posted" && !!b.due_date && String(b.due_date) < hariIni);
  // Satu susunan kolom untuk daftar server dan daftar kartu umur hutang. Kolom Sisa: hanya tagihan terposting yang menjadi
  // hutang (S2, pelatihan 18 Nov); draf/menunggu/dibatalkan = "—".
  const kolom = [
    { key: "bill_number", header: "Nomor", mobile: "subtitle", render: (b) => (
      <button type="button" className="kn-tautan" data-testid={`vb-open-${b.id}`}
        title={b.supplier_invoice_no ? `No. faktur pemasok ${b.supplier_invoice_no}` : undefined}
        onClick={(e) => { e.stopPropagation(); openBill(b); }}>{b.bill_number}</button>) },
    { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 210, render: (b) => (
      <SupplierCardLink id={b.supplier_id} name={b.supplier_name} perms={perms} testId={`vb-supplier-card-${b.id}`} />) },
    (!selectedEntity || selectedEntity === "all") && { key: "entity", header: "PT", priority: 3, render: (b) => <EntityBadge entityId={b.entity_id} /> },
    { key: "po_number", header: "No. PO", priority: 2, lebar: 130, render: (b) => (labelBerulang(b)
      ? <span data-testid={`vb-berulang-${b.id}`}>{labelBerulang(b)}{b.nominal_mode === "perkiraan" ? " · sesuaikan nominal" : ""}</span>
      : biayaBill(b) ? "Tagihan biaya" : b.jenis === "biaya_masuk" ? "Biaya masuk" : b.po_number) },
    { key: "due_date", header: "Jatuh tempo", render: (b) => (b.due_date || b.aging_bucket ? (
      <span className={lewat(b) ? "font-semibold text-kn-danger-text" : ""} data-testid={`vb-due-${b.id}`}>
        {formatDate(b.due_date) || ""}{b.days_past_due > 0 ? `${b.due_date ? ", " : ""}lewat ${b.days_past_due} hari` : ""}</span>) : null) },
    { key: "match_status", header: "Pencocokan", priority: 1, render: (b) => (COCOK[b.match_status]
      ? <StatusBadge status={b.match_status} label={labelDitahan(b)} {...COCOK[b.match_status]} /> : null) },
    { key: "status", header: "Status", mobile: "badge",
      render: (b) => <StatusBadge status={b.status} domain="vendor_bill" label={STATUS_LABEL[b.status] || undefined} /> },
    { key: "grand_total", header: "Total (Rp)", align: "right", priority: 1, render: (b) => <Angka v={b.grand_total} /> },
    { key: "sisa", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (b) => (AP_STATUS.includes(b.status)
      ? <Angka v={sisa(b)} tebal testId={`vb-sisa-${b.id}`} /> : <span data-testid={`vb-sisa-${b.id}`}>—</span>) },
  ];
  // Satu tombol per baris: langkah berikutnya tagihan itu.
  const aksi = (b) => {
    if (b.status === "draft" && canUpdate(b)) {
      return <Button kecil testId={`vb-quick-submit-${b.id}`} disabled={!!quickBusy} onClick={() => quickAct(b, "submit")}>Kirim</Button>;
    }
    if (b.status === "pending_approval" && canApproveDoc(b)) {
      return <Button kecil testId={`vb-quick-approve-${b.id}`} disabled={!!quickBusy} onClick={() => quickAct(b, "approve")}>Setujui</Button>;
    }
    // M-1 — selisih faktur jasa makloon menunggu putusan: diputus di Order Makloon (tautan dari server)
    if (b.makloon_order_link && onOpenDocument) {
      return <Button kecil testId={`vb-open-mko-${b.id}`} title="Selisih faktur menunggu keputusan di Order Makloon"
        onClick={() => onOpenDocument(b.makloon_order_link)}>Putuskan selisih</Button>;
    }
    if (b.repair_order_link && b.status === "awaiting_invoice" && onOpenDocument) {   // P1-A — ongkos perbaikan di mitra
      return <Button kecil testId={`vb-open-rpr-${b.id}`} title={`Faktur mitranya dicocokkan di ${b.repair_number || "Perbaikan"}`}
        onClick={() => onOpenDocument(b.repair_order_link)}>Buka perbaikan</Button>;
    }
    if (b.jenis === "biaya_masuk") return <Button kecil testId={`vb-open-lcv-${b.id}`} onClick={() => openBill(b)}>Buka</Button>;
    const cb = b.contra_bon || (summary?.bills || []).find((x) => x.bill_id === b.id)?.contra_bon;
    if (cb) {   // PG-535 — dibayar lewat kontrabonnya
      return cb.id && onOpenDocument
        ? <Button kecil testId={`vb-open-cb-${b.id}`} onClick={() => onOpenDocument({ view: "contra-bons", nav_id: "accounts-payable", focus_type: "contra_bon", focus_id: cb.id, number: cb.number })}>Buka kontrabon</Button>
        : <span className="text-fs-13 text-kn-text-2">Lewat kontrabon</span>;
    }
    if (b.status === "posted" && canPay(b) && sisa(b) > 0.01) {
      return <Button kecil testId={`vb-quick-pay-${b.id}`} onClick={() => setPayBill(b)}>Bayar</Button>;
    }
    return null;
  };
  const biayaMasuk = sumMoney((summary?.bills || []).filter((b) => b.jenis === "biaya_masuk").map((b) => b.outstanding));
  const rec = summary?.reconciliation;
  const recBiaya = summary?.reconciliation_by_ledger?.biaya;
  const bersihkan = () => { setSearch(""); setTab("all"); setAging(""); setLedger(""); };
  const kartu = (k, label, value, testId, extra = {}) => ({ label, value: formatCurrency(value), testId, active: aging === k,
    onClick: () => { setTab("all"); setAging(aging === k ? "" : k); }, ...extra });

  return (
    <div data-testid="vendor-bills-view" className="view-container">
      {notice && <div className="notice-bar success" data-testid="vb-notice"><span>{notice}</span><button onClick={() => setNotice("")}>×</button></div>}
      <ErrorNotice message={error || paged.error} onRetry={reload} onDismiss={() => setError("")} testId="vb-error" />
      <FocusNotice {...fokus} testId="vb-focus-notice" />

      {/* Pola UI (04_POLA_UI §2.A — gelombang Pembelian): kepala SATU baris (keterangan di ?), kartu umur hutang =
          saringan cepat (klik → tagihan berhutang di kelompok itu; klik lagi → daftar biasa), satu bilah daftar (cari ·
          status · jumlah · + Buat Tagihan) tepat di atas tabel. Dulu: subjudul, kartu pajangan, deret tab status, dan
          tombol buat di kepala halaman. */}
      <PageHeader icon={Receipt} title={<span data-testid="vendor-bills-title">Tagihan Pemasok</span>}
        help="Tagihan dicocokkan dengan pesanan dan penerimaan barangnya; yang terposting menjadi hutang usaha sampai dibayar." />

      {/* PK-41 (RP-07) — kelompok umur = hari LEWAT jatuh tempo; judulnya dari server. G7-L4: empat kartu, kelompok umur
          lengkap di saringan "Umur", pencocokan ke buku besar di jendela sendiri supaya daftar naik ke atas. */}
      {summary && (
        <MetricRow testId="vb-summary" items={[
          kartu("open", "Total hutang", summary.total_outstanding, "vb-summary-total", { hint: biayaMasuk > 0 ? `termasuk biaya masuk ${formatCurrency(biayaMasuk)}` : "belum dibayar" }),
          kartu("not_due", apLabel(summary, "not_due"), summary.aging?.not_due, "vb-summary-not-due"),
          kartu("lewat", "Sudah lewat jatuh tempo", sumMoney(LEWAT.map((k) => summary.aging?.[k])), "vb-summary-overdue", { tone: "var(--kn-danger-text)" }),
          kartu(">90", `Lewat ${apLabel(summary, ">90")}`, summary.aging?.[">90"], "vb-summary-over-90", { tone: "var(--kn-danger-text)" }),
        ]} />
      )}

      <ListToolbar testId="vb-toolbar" count={jumlah} actions={(<>
        <IconButton icon={RefreshCw} label="Muat ulang" testId="vb-refresh" onClick={reload} />
        {(rec || recBiaya) && <Button icon={Scale} testId="vb-reconcile" onClick={() => setCocokkan(true)}>Cocokkan buku besar</Button>}
        {canCreateBiaya && (
          <EntityGatedButton selectedEntity={selectedEntity} what="membuat tagihan biaya"
            data-testid="create-expense-bill-button" onClick={() => setShowBiaya(true)} className="secondary-button">
            <Plus size={14} /> Tagihan biaya
          </EntityGatedButton>
        )}
        {canCreate && (
          <EntityGatedButton selectedEntity={selectedEntity} what="membuat tagihan pemasok"
            data-testid="create-vendor-bill-button" onClick={() => setShowCreate(true)} className="primary-button">
            <Plus size={14} /> Tagihan
          </EntityGatedButton>
        )}
      </>)}>
        <SearchInput testId="vb-search" placeholder="Cari nomor tagihan, pemasok, PO, atau faktur" value={search} onChange={setSearch} />
        <FilterSelect testId="vb-status-filter" ariaLabel="Status" value={tab} onChange={(v) => { setAging(""); setTab(v || "all"); }}
          options={TABS.map((t) => ({ key: t.key, label: t.key === "all" ? "Semua status" : t.label, count: counts[t.key] || 0 }))} />
        {summary && (
          <FilterSelect testId="vb-aging-filter" ariaLabel="Umur hutang" value={aging} onChange={(k) => { setTab("all"); setAging(k); }}
            options={[{ key: "", label: "Semua umur" }, { key: "open", label: "Semua yang belum lunas" }, { key: "not_due", label: apLabel(summary, "not_due") },
              { key: "lewat", label: "Sudah lewat jatuh tempo" }, ...LEWAT.map((k) => ({ key: k, label: `Lewat ${apLabel(summary, k)}` }))]} />
        )}
        {duaJenis && (
          <FilterSelect testId="vb-ledger-filter" ariaLabel="Jenis" value={ledger} onChange={(v) => { setAging(""); setLedger(v || ""); }} options={JENIS} />
        )}
      </ListToolbar>

      <ResponsiveTable testId="vb-table" rows={rows} rowTestId={(b) => `vb-row-${b.id}`} columns={kolom} actions={aksi} onRowClick={openBill}
        activeKey={detail?.id} loading={loading && !agingRows} what="tagihan pemasok" cardFields={2}
        filtered={!!search || tab !== "all" || !!aging || !!ledger} onReset={bersihkan}
        empty={search || tab !== "all" || aging || ledger ? "Tidak ada tagihan yang cocok dengan saringan ini."
          : canCreate ? "Belum ada tagihan pemasok. Buat dari pesanan pembelian yang barangnya sudah diterima." : "Belum ada tagihan pemasok."}
        footer={agingRows ? (agingRows.length > 0 && (
          <PaginationBar {...h.bar} testId="vb-aging-pager" label="tagihan" exportConfig={{ columns: CSV_COLUMNS, ...h.unduh, filename: "hutang-belum-lunas" }} />
        )) : (
          <PaginationBar testId="vb-pager" label="tagihan" page={paged.page} pageSize={paged.pageSize} total={paged.total}
            hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
            exportConfig={{ columns: CSV_COLUMNS, rows: filtered, fetchAll: paged.fetchAll, filename: "tagihan-supplier" }} />
        )} />

      {cocokkan && (
        <DetailPopup open onClose={() => setCocokkan(false)} title="Cocokkan buku besar" subtitle="Sisa tagihan dibanding saldo akun hutang" testId="vb-reconcile-modal">
          {rec && <ApReconciliation rec={rec} />}
          {recBiaya && <ApReconciliationBiaya rec={recBiaya} />}
        </DetailPopup>
      )}

      <VendorBillCreateModal
        open={showCreate}
        pos={pos}
        poAwal={poAwal}
        selectedEntity={selectedEntity}
        onClose={() => setShowCreate(false)}
        onCreated={onCreated}
        onError={(m) => setError(m)}
      />
      <ExpenseBillModal open={showBiaya} selectedEntity={selectedEntity} onClose={() => setShowBiaya(false)}
        onCreated={onCreatedBiaya} />

      {detail && (
        <DetailModal onClose={() => setDetail(null)}
          label="Rincian tagihan pemasok" testId="vb-detail-modal">
          <VendorBillDetailPanel
            bill={detail}
            canApprove={canApproveDoc(detail)}
            decideHint={milikSendiri(detail) ? "Tagihan Anda — disetujui orang lain (kontrol dua orang)." : (decide[detail.id]?.message || "")}
            currentUser={currentUser}
            onClose={() => setDetail(null)}
            onBasi={(id) => { refreshDetail(id); reload(); }}
            onAction={onAction}
            onError={(m) => setError(m)}
            onOpenDocument={onOpenDocument}
          />
        </DetailModal>
      )}
      {payBill && (
        <PaySupplierModal target={{ type: "vendor_bill", id: payBill.id }} onClose={() => setPayBill(null)}
          onPaid={(data, msg) => { setPayBill(null); setNotice(msg || `${payBill.bill_number}: pembayaran dicatat.`); if (data?.id) reload(); }} />
      )}
    </div>
  );
}
