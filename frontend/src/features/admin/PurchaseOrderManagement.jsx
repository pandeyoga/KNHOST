import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { parseDecimal } from "../../utils/decimalInput";
import { apiErrorText } from "../../utils/apiError";
import { bentrokDari } from "../../utils/simpanUsang";
import { askConfirm, askReason } from "../../services/confirmService";
import useViewPreset from "../../hooks/useViewPreset";
import { AskKnButton } from "../../components/AskKnButton";
import Button from "../../components/Button";
import { getStatusBadge } from "./po/poUtils";
import POCreateForm from "./po/POCreateForm";
import { POBuyerEntitySwitch, takePODraft } from "./po/POBuyerEntitySwitch";
import PODetailPanel from "./po/PODetailPanel";
import POCompactPanel from "./po/POCompactPanel";
import POListTable from "./po/POListTable";
import POCreateMenu from "./po/POCreateMenu";
import POListToolbar, { PAYMENT_KEYS, PO_TABS } from "./po/POListToolbar";   // pola UI 16 Nov — kartu + bilah daftar
import DetailPopup from "../../components/DetailPopup";
import POAmendModal from "./po/POAmendModal";
import { kabarPoBahan } from "../purchasing/makloon/MkoPoBahan";
import MakloonWizard from "../purchasing/makloon/MakloonWizard";   // MP-T2 (K-59) — satu wizard untuk dua pintu
import FormModal from "../../components/FormModal";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import { PageHeader } from "../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import { can, roleLabel } from "../../config/roles";

import { KOLOM_UNDUH_PO } from "../purchasing/kolomUnduh";
import { useBarangDikenal } from "../../hooks/useKatalog";
import { AlasanPO, useAlasanPO } from "../purchasing/AlasanLebih";


/**
 * PurchaseOrderManagement
 *
 * Manage Purchase Orders untuk inbound receiving workflow.
 * Create PO → Auto-create inbound tasks → Staff scan & receive.
 *
 * Sub-komponen (colocated di po/):
 *   - POCreateForm    — form buat PO baru
 *   - PODetailPanel   — panel detail PO dipilih
 *   - poUtils         — getStatusBadge helper
 *   - POListToolbar   — kartu angka + bilah daftar (cari · status · status bayar · terlambat · lini · + Buat)
 */
// G4-30 — PO mati tidak dihitung/ditampilkan di saringan status bayar.
const DEAD_PO_STATUSES = ["rejected", "cancelled"];
const kalimatKhusus = (po) => (po.warnings || []).map((w) => ` ${w}`).join("");   // G7-T3 — peringatan barang pesanan khusus
const TELAT = "late";
const LIVE_PO_STATUSES = PO_TABS.filter((t) => t.statuses && t.key !== "closed").map((t) => t.statuses).join(",");

export default function PurchaseOrderManagement({ user, selectedEntity, onApprovePO, focusDoc, onClearFocus, onOpenDocument, onSwitchEntity, buyerEntities = [] }) {
  const [warehouses, setWarehouses] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [search, setSearch] = useState("");
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [makloonMode, setMakloonMode] = useState(null);  // null | "buy_process" | "process_only"
  const [selectedPO, setSelectedPO] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [amendPO, setAmendPO] = useState(null);  // Phase 7.2 — PO yang sedang direvisi
  const [amending, setAmending] = useState(false);
  const [amendUsang, setAmendUsang] = useState(null);   // P1-C — PO direvisi orang lain sejak formulirnya dibuka
  const alasan = useAlasanPO();   // G7-T3 — barang pesanan khusus: melebihi kebutuhan, atau pemasoknya bukan pemenang

  // P2 — paginasi server-side + pencarian (po_number / supplier).
  // FASE L — chip lini disaring di SERVER (daftar berhalaman).
  const [lineFilter, setLineFilter] = useState("");
  const preset = useViewPreset("purchasing");   // alamat lama Papan PO per Lini membuka PO yang masih menunggu barang
  const [statusTab, setStatusTab] = useState("");
  const [tahap, setTahap] = useState("");           // tahap pengerjaan per lini, disaring server
  useEffect(() => { if (preset?.status) setStatusTab(preset.status); }, [preset]);
  const [paymentFilter, setPaymentFilter] = useState("");   // dropdown status bayar — disaring SERVER
  const [counts, setCounts] = useState({});
  const [telat, setTelat] = useState(0);
  const [payCounts, setPayCounts] = useState({});
  const poParams = useMemo(() => ({
    ...(lineFilter ? { line: lineFilter } : {}),
    ...(tahap ? { tahap } : {}),
    ...(statusTab === TELAT ? { late: 1 } : statusTab ? { status: PO_TABS.find((t) => t.key === statusTab)?.statuses }
      // UAT 24 Okt (audit UI tahap 2) — G4-30: chip status bayar hanya untuk PO HIDUP (PO Ditolak/Batal
      // bukan "Belum Bayar"); tab "Ditolak / Batal" tetap bisa dipilih bersama chip.
      : paymentFilter ? { status: LIVE_PO_STATUSES } : {}),
    ...(paymentFilter ? { payment: paymentFilter } : {}),
  }), [lineFilter, statusTab, paymentFilter, tahap]);
  const paged = usePagedList("/purchase-orders", { pageSize: 20, search, params: poParams });
  const pos = paged.items;
  const loading = paged.loading;
  const fetchPOs = paged.refresh;
  useEffect(() => {
    const params = { ...(lineFilter ? { line: lineFilter } : {}), ...(search ? { q: search } : {}),
      ...(paymentFilter ? { payment: paymentFilter } : {}) };
    axios.get(`${API}/purchase-orders/status-counts`, { params })
      .then((r) => { setCounts(r.data?.by_status || {}); setTelat(r.data?.telat || 0); }).catch(() => {});
    // G4-30 — hitungan chip bayar dari PO hidup saja: `by_payment` server ikut menghitung PO Ditolak/Batal
    // (data acuan: "Belum Bayar 30" = 24 selesai + 2 menunggu + 4 BATAL). Per chip diambil `by_status`
    // lalu status mati dikurangkan (sampai endpoint menyediakan hitungan ini — lihat laporan G4).
    const base = { ...params }; delete base.payment;
    Promise.all(["", ...PAYMENT_KEYS].map((k) => axios.get(`${API}/purchase-orders/status-counts`, { params: k ? { ...base, payment: k } : base })
      .then((r) => [k || "__all", k ? Object.entries(r.data?.by_status || {}).reduce((a, [s, n]) => a + (DEAD_PO_STATUSES.includes(s) ? 0 : n || 0), 0) : (r.data?.total || 0)])
      .catch(() => [k || "__all", 0])))
      .then((pairs) => setPayCounts(Object.fromEntries(pairs)));
  }, [lineFilter, search, pos, selectedEntity, paymentFilter]);

  const emptyForm = {
    supplier_id: "", supplier_name: "", supplier_contact: "", warehouse_id: "", ship_to_site_id: "",
    items: [], expected_delivery_date: "", notes: "",
    order_discount_percent: 0, tax_mode: "",   // P0-1 — diskon order + mode PPN Masukan
    budget_dimension: "account", budget_key: "",  // R6.3 — tag anggaran (opsional)
    created_by: user?.name || "Admin",
  };
  const [formData, setFormData] = useState(emptyForm);
  // W2-REQ-05 — pulihkan draft PO setelah ganti entitas pembeli dari form (gudang/supplier dipilih ulang per entitas).
  useEffect(() => {
    const d = takePODraft();
    if (d?.formData && d.to === selectedEntity) {
      setFormData({ ...emptyForm, ...d.formData, warehouse_id: "", ship_to_site_id: "" });
      setShowCreateForm(true);
      setNotice("PT pembelinya sudah diganti. Pilih lagi lokasi kirim dan pemasoknya.");
    }
  }, []); // eslint-disable-line
  // Fase A · PS-09/D-19 — `expected_grade` WAJIB dipilih user (tidak ada default).
  // FASE U — dua satuan: `qty_rolls` (jumlah gulungan yang DIPESAN — rencana) dan
  // `unit_factor` (panjang 1 panel PADA PESANAN INI; hanya untuk satuan bertanda
  // "faktor per dokumen" di master satuan — server menolak yang lain).
  const [newItem, setNewItem] = useState({ product_id: "", quantity: 0, unit: "meter", price: 0, discount_percent: 0, expected_grade: "", qty_rolls: "", unit_factor: "" });
  // G5-D — barang dicari di server; yang disimpan hanya barang yang dipakai baris pesanan.
  const [products, ingatBarang] = useBarangDikenal([newItem.product_id, ...(formData.items || []).map((i) => i.product_id)]);

  // Master data (produk/gudang/supplier) hanya untuk form Buat PO/makloon — peran finance
  // tidak punya menu Buat, jadi tidak perlu memanggil endpoint yang memang 403 baginya.
  const canCreateFull = can(user?.permissions, "purchase_order", "create");   // Sisir gerbang peran (2026-10-20) — POST /purchase-orders
  // MP-T5c (K-77) — izin terbatas "Buat PO bahan" (bawaan MD): hanya PO barang bertahap bahan; server menegakkan tahap
  // dari pengaturan `purchasing.material_purchase_stages`, layar hanya menawarkan barang bahan.
  const canCreateBahan = !canCreateFull && can(user?.permissions, "purchase_order", "create_bahan");
  const canCreate = canCreateFull || canCreateBahan;
  useEffect(() => { if (canCreate) fetchMasterData(); }, [canCreate]); // eslint-disable-line

  const fetchMasterData = async () => {
    try {
      const [wRes, sRes] = await Promise.all([
        axios.get(`${API}/warehouses`).catch(() => ({ data: [] })),
        axios.get(`${API}/suppliers`).catch(() => ({ data: [] })),
      ]);
      setWarehouses(Array.isArray(wRes.data) ? wRes.data : []);
      setSuppliers(Array.isArray(sRes.data) ? sRes.data : []);
    } catch (e) { /* non-blocking */ }
  };

  const handleAddItem = () => {
    if (!newItem.product_id || !(parseDecimal(newItem.quantity) > 0)) {
      setError("Pilih barangnya dan isi jumlahnya."); return;
    }
    // Fase A · D-19 — grade yang diharapkan WAJIB dipilih (server juga menolak).
    if (!newItem.expected_grade) {
      setError("Pilih grade yang dipesan."); return;
    }
    setError("");
    const product = products.find((p) => p.id === newItem.product_id);
    setFormData({
      ...formData,
      items: [...formData.items, {
        ...newItem,
        price: parseDecimal(newItem.price) > 0 ? newItem.price : product?.price || 0,
        discount_percent: Number(newItem.discount_percent) || 0,
        // FASE U — kosong berarti "tidak menyebut jumlah roll" (null), BUKAN 0 roll.
        qty_rolls: newItem.qty_rolls === "" || newItem.qty_rolls === null
          ? null : Math.max(0, parseInt(newItem.qty_rolls, 10) || 0),
        unit_factor: newItem.unit_factor === "" ? null : parseDecimal(newItem.unit_factor),
        unit_factor_to: newItem.unit_factor ? (product?.base_unit || "yard") : "",
      }],
    });
    setNewItem({ product_id: "", quantity: 0, unit: "meter", price: 0, discount_percent: 0, expected_grade: "" });
  };

  const handleRemoveItem = (index) => {
    setFormData({ ...formData, items: formData.items.filter((_, i) => i !== index) });
  };

  const handleCreatePO = async () => {
    // UAT 24 Okt (P9) — PO dikirim ke LOKASI; gudang penerimaan diturunkan server.
    if (!formData.supplier_name || !formData.ship_to_site_id) {
      setError("Pilih pemasok dan lokasi kirimnya dulu."); return;
    }
    if (formData.items.length === 0) {
      setError("Tambahkan paling sedikit satu barang."); return;
    }
    setError("");
    setCreating(true);
    try {
      const res = await axios.post(`${API}/purchase-orders`, { ...formData, ...alasan.kirim });
      const po = res.data;
      // R6.3 — tampilkan peringatan anggaran (mode WARN) bila ada.
      const bWarn = (po.budget_check?.warnings || []).join(" · ");
      setNotice(`${po.approval_required
        ? `${po.po_number} dibuat, menunggu persetujuan ${roleLabel(po.required_approval_role)}.`
        : `${po.po_number} dibuat. Tugas barang masuknya sudah ada di gudang.`}${bWarn ? ` Anggaran: ${bWarn}` : ""}${kalimatKhusus(po)}`);
      setShowCreateForm(false);
      setFormData(emptyForm);
      alasan.kosongkan();
      fetchPOs();
    } catch (e) {
      setError(alasan.galat(e, "PO belum tersimpan. Coba lagi."));
    } finally {
      setCreating(false);
    }
  };

  const handleViewDetail = async (poId) => {
    try {
      const res = await axios.get(`${API}/purchase-orders/${poId}`);
      setSelectedPO(res.data);
    } catch {
      setError("Rincian PO belum bisa dimuat.");
    }
  };

  // EPIC6 — deep-link: auto-buka detail PO saat dinavigasi dari Document Hub.
  useEffect(() => {
    if (focusDoc?.focus_type === "purchase_order" && focusDoc?.focus_id) {
      handleViewDetail(focusDoc.focus_id);
      onClearFocus?.();
    }
  }, [focusDoc]); // eslint-disable-line

  // Yang dibuka jendelanya bisa datang dari tautan dokumen, jadi belum tentu ada di halaman daftar yang tampil.
  const nomorPO = (id) => pos.find((p) => p.id === id)?.po_number || (selectedPO?.id === id && selectedPO.po_number) || "PO ini";

  const handleCancelPO = async (poId) => {
    const nomor = nomorPO(poId);
    const ok = await askConfirm({ title: `Batalkan ${nomor}?`, message: "PO yang dibatalkan tidak bisa dihidupkan lagi. Tugas barang masuknya ikut dibatalkan.",
      confirmLabel: "Batalkan PO", danger: true });
    if (!ok) return;
    try {
      await axios.post(`${API}/purchase-orders/${poId}/cancel`);
      setNotice(`${nomor} dibatalkan.`);
      setSelectedPO(null);
      await fetchPOs();
    } catch (e) { setError(apiErrorText(e, "Gagal membatalkan PO.")); }
  };

  const handleApprovePO = async (poId) => {
    if (!onApprovePO) return;
    const result = await onApprovePO(poId);
    if (result) {
      // Rantai approval bisa bertingkat — jangan bilang "inbound task dibuat"
      // sebelum SELURUH tingkat setuju (dulu tingkat 1 dari 2 pun dilaporkan selesai).
      const po = result?.data || result;
      const stillWaiting = (po?.status || "") === "waiting_approval";
      const chain = Array.isArray(po?.approval_chain) ? po.approval_chain : [];
      const approvedLv = chain.filter((l) => l.status === "approved").length;
      setNotice(stillWaiting
        ? `Disetujui tingkat ${approvedLv || 1} dari ${chain.length || "?"} — masih menunggu ${roleLabel(po?.required_approval_role) || "tingkat berikutnya"}.`
        : "PO disetujui. Tugas barang masuk dibuat.");
      await fetchPOs(); await handleViewDetail(poId);
    }
  };

  const handleLanjutkan = async (po) => {   // G1-H — ditolak padahal barangnya sudah diterima
    const ok = await askConfirm({ title: `Lanjutkan ${po.po_number || "PO ini"}?`, confirmLabel: "Lanjutkan PO",
      message: "PO kembali ke isi yang terakhir disetujui. Bila belum pernah disetujui, atau sisanya sudah dibeli lewat PO lain, PO ditutup sebatas barang yang sudah diterima." });
    if (!ok) return;
    try {
      const { data } = await axios.post(`${API}/purchase-orders/${po.id}/lanjutkan-ditolak`);
      setNotice(data.hasil_penolakan === "dikembalikan" ? `${data.po_number} kembali ke isi yang terakhir disetujui.`
        : `${data.po_number} ditutup sebatas barang yang sudah diterima. Barang itu bisa ditagih atau diretur.`);
      await fetchPOs();
      await handleViewDetail(po.id);
    } catch (e) { setError(apiErrorText(e, "PO belum bisa dilanjutkan.")); }
  };

  const handleCloseShort = async (poId) => {
    const nomor = nomorPO(poId);
    const reason = await askReason({ title: `Tutup ${nomor}?`,   // FIX-3a (K-14) — server menuntut alasan ≥ 5 huruf
      message: "Sisa barang tidak ditunggu lagi. Tugas barang masuk yang masih terbuka dibatalkan.",
      reasonLabel: "Alasan ditutup", confirmLabel: "Tutup PO" });
    if (reason === null) return;
    try {
      await axios.post(`${API}/purchase-orders/${poId}/close`, { reason });
      setNotice(`${nomor} ditutup dengan barang kurang.`);
      await fetchPOs();
      await handleViewDetail(poId);
    } catch (e) { setError(apiErrorText(e, "Gagal menutup PO.")); }
  };

  const mulaiRevisi = (po) => { setError(""); setSelectedPO(null); setAmendUsang(null); setAmendPO(po); };

  const handleCloseForm = () => {
    setShowCreateForm(false);
    setFormData(emptyForm);
    alasan.kosongkan();
  };

  // Phase 7.2 — submit amandemen PO (re-approval penuh di backend).
  const handleSubmitAmend = async (payload) => {
    if (!amendPO) return;
    setAmending(true); setError("");
    try {
      const res = await axios.post(`${API}/purchase-orders/${amendPO.id}/amend`, { ...payload, over_reason: alasan.kirim.over_reason });
      const po = res.data;
      setNotice(po.approval_required
        ? `${po.po_number} direvisi, menunggu persetujuan ulang ${roleLabel(po.required_approval_role)}.${kalimatKhusus(po)}`
        : `${po.po_number} direvisi dan langsung berlaku. Tugas barang masuknya ikut diperbarui.${kalimatKhusus(po)}`);
      setAmendPO(null);
      alasan.kosongkan();
      await fetchPOs();
      await handleViewDetail(po.id);
    } catch (e) {
      const usang = bentrokDari(e);   // muat isi terbarunya; formulir menggabungnya dengan ketikan yang sudah ada
      const terbaru = usang && await axios.get(`${API}/purchase-orders/${amendPO.id}`).then((r) => r.data).catch(() => null);
      if (terbaru) { setAmendUsang(usang); setAmendPO(terbaru); }
      else setError(alasan.galat(e, "Revisi belum tersimpan. Coba lagi."));
    } finally {
      setAmending(false);
    }
  };

  const tutupRincian = () => { setSelectedPO(null); setError(""); };
  const adaSaringan = !!(search || statusTab || paymentFilter || lineFilter || tahap);
  const kosongkanSaringan = () => { setSearch(""); setStatusTab(""); setPaymentFilter(""); setLineFilter(""); setTahap(""); };
  const buatBarang = () => { setMakloonMode(null); setShowCreateForm(true); };

  return (
    <div data-testid="po-management-panel" className="view-container">
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="po-mgmt-notice" />
      {error && !showCreateForm && !selectedPO && !amendPO && <ErrorNotice message={error} onRetry={fetchPOs} onDismiss={() => setError("")} testId="po-mgmt-error" />}
      <PageHeader title={<span data-testid="panel-title">Pesanan Pembelian (PO)</span>}
        help="Pesanan ke pemasok, dari persetujuan, tahap pengerjaan per lini, kedatangan barang, sampai ditagih." />

      <POListToolbar counts={counts} telat={telat} payCounts={payCounts} total={paged.total}
        statusTab={statusTab} onStatusTab={setStatusTab} paymentFilter={paymentFilter} onPaymentFilter={setPaymentFilter}
        tahap={tahap} onTahap={setTahap} search={search} onSearch={setSearch}
        lineFilter={lineFilter} onLineFilter={setLineFilter} allowedLines={user?.allowed_line_codes} onReset={kosongkanSaringan}
        actions={canCreateBahan ? (
          <Button jenis="utama" icon={Plus} testId="create-po-bahan-button" onClick={buatBarang}>Buat PO bahan</Button>
        ) : canCreate ? (
          <POCreateMenu onPick={(mode) => { if (mode === "finished") buatBarang(); else { setShowCreateForm(false); setMakloonMode(mode); } }} />
        ) : null} />

      <POListTable rows={pos} loading={loading} error={paged.error} onRetry={fetchPOs} selectedId={selectedPO?.id} onOpen={handleViewDetail}
        filtered={adaSaringan} onReset={kosongkanSaringan}
        footer={(
          <PaginationBar testId="po-pager" label="PO" {...propHalaman(paged)}
            exportConfig={{ columns: KOLOM_UNDUH_PO, rows: pos, fetchAll: paged.fetchAll, filename: "pesanan-pembelian" }} />
        )} />

      <FormModal open={showCreateForm} onClose={handleCloseForm} title="Buat pesanan pembelian" size="xl" testId="po-create-modal">
        <POCreateForm
          formData={formData} setFormData={setFormData}
          newItem={newItem} setNewItem={setNewItem}
          products={products} onProductPicked={ingatBarang} stage={canCreateBahan ? "yarn,grey,pfd,pfp" : ""}
          warehouses={warehouses} suppliers={suppliers}
          submitting={creating} error={showCreateForm ? error : ""} alasan={<AlasanPO alasan={alasan} testId="po" />}
          onSubmit={handleCreatePO} onCancel={handleCloseForm}
          onAddItem={handleAddItem} onRemoveItem={handleRemoveItem}
          buyerSlot={<POBuyerEntitySwitch selectedEntity={selectedEntity} entities={buyerEntities}
            formData={formData} onSwitch={onSwitchEntity} />}
        />
      </FormModal>

      {selectedPO && (
        <DetailPopup open onClose={tutupRincian} testId="po-detail-popup" maxWidth="max-w-5xl" title={selectedPO.po_number || "Pesanan pembelian"}
          subtitle={selectedPO.supplier_name}
          badges={<>{getStatusBadge(selectedPO.status)}{Number(selectedPO.version || 1) > 1 && (
            <span data-testid="po-version-badge" className="text-fs-12 font-normal text-kn-text-2">revisi ke-{Number(selectedPO.version) - 1}</span>)}</>}
          actions={<AskKnButton type="purchase_order" id={selectedPO.id} label={selectedPO.po_number} />}
          footer={<POCompactPanel po={selectedPO} currentUser={user} onApprove={handleApprovePO} onCancel={handleCancelPO}
            onCloseShort={handleCloseShort} onAmend={mulaiRevisi} onLanjutkan={handleLanjutkan} onOpenDocument={onOpenDocument} />}>
          {/* Galat tindakan tampil di jendela: bilah halaman tertutup lapisan ini. */}
          {error && <div className="mb-3"><ErrorNotice message={error} onDismiss={() => setError("")} testId="po-detail-error" /></div>}
          <PODetailPanel po={selectedPO} currentUser={user} onAmend={mulaiRevisi} onOpenDocument={onOpenDocument}
            onChanged={() => { fetchPOs(); handleViewDetail(selectedPO.id); }} />
        </DetailPopup>
      )}

      {makloonMode && (
        <MakloonWizard
          selectedEntity={selectedEntity}
          prefill={{ payload: { mode: makloonMode } }}
          onClose={() => setMakloonMode(null)}
          onSaved={(o) => { setMakloonMode(null); fetchPOs();
            if (kabarPoBahan(o)) setError(kabarPoBahan(o)); else setNotice("Order makloon dibuat. Lihat di tab Order Makloon."); }}
          onError={setError}
        />
      )}

      {amendPO && (
        <POAmendModal
          po={amendPO}
          warehouses={warehouses}
          suppliers={suppliers}
          submitting={amending} error={error} usang={amendUsang} alasan={<AlasanPO alasan={alasan} testId="po-amend" />}
          onSubmit={handleSubmitAmend}
          onClose={() => { const id = amendPO?.id; setAmendPO(null); setError(""); alasan.kosongkan(); if (id) handleViewDetail(id); }}
        />
      )}
    </div>
  );
}
