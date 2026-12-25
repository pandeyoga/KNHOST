import { useEffect, useState, useCallback, useMemo } from "react";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { RotateCcw, Plus, X, CheckCircle, XCircle, Send, FileText, Layers, Trash2, Clock, Loader2 } from "lucide-react";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";   // pola UI 16 Nov
import { formatCurrency, formatQty } from "../../utils/formatters";
import { convFactor } from "../../utils/uom";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import FocusNotice from "../../components/FocusNotice";
import useFocusDoc from "../../hooks/useFocusDoc";
import LineFilter from "../../components/LineFilter";   // FASE L
import PaginationBar from "../../components/PaginationBar";
import { usePagedList } from "../../hooks/usePagedList";
import useIntentKey from "../../hooks/useIntentKey";

// FASE P6 — kolom Unduh CSV (mengikuti kolom tabel retur beli, termasuk jumlah roll
// presisi yang di layar hanya tampil sebagai keterangan kecil di bawah nama supplier).
import { qtyDualCsvColumns } from "../../utils/qtyDualCsv";   // FASE U — dua satuan di CSV

const CSV_COLUMNS = [
  { key: "number", header: "Nomor Retur" },
  { key: "supplier_name", header: "Supplier" },
  { key: "po_number", header: "No. PO" },
  { header: "Jumlah Item", type: "int", get: (r) => r.items?.length || 0 },
  // FASE U — jumlah roll dibaca dari `items[].qty_rolls` (field resminya), BUKAN lagi
  // dihitung ulang dari `roll_ids.length`. Dua cara menghitung satu fakta = dua angka
  // yang bisa berbeda (retur disetujui sebagian / roll dibatalkan) tanpa ada yang tahu
  // mana yang benar. Satu sumber, satu helper — dijaga gate INV-QTY-01.
  ...qtyDualCsvColumns({ rollHeader: "Roll Retur", measureHeader: "Jumlah Retur" }),
  { key: "total_amount", header: "Total", type: "num" },
  { key: "debit_note_number", header: "Nota Debit" },
  { key: "status", header: "Status" },
  { key: "supplier_status", header: "Status Supplier" },
  { header: "Posisi", get: (r) => r.posisi?.teks || "" },
  { header: "Pemegang", get: (r) => r.posisi?.pemegang || "" },
  { header: "Kira-kira tiba", type: "date", get: (r) => r.posisi?.tiba?.tanggal || "" },
  { header: "Cara Kirim", get: (r) => shipMethodLabel(r.ship_method) },
  { key: "carrier", header: "Kurir" },
  { key: "tracking_no", header: "No. Resi" },
  { key: "ship_date", header: "Tanggal Kirim" },
  { key: "origin_sales_return_number", header: "Dari Retur Jual" },
  { key: "created_at", header: "Dibuat", type: "date" },
];
import FormModal from "../../components/FormModal";
import ConfirmModal from "../../components/ConfirmModal";
import ReturnDetailPanel, { ALASAN_RETUR_BELI } from "./ReturnDetailPanel";
import ShipToSupplierModal from "./ShipToSupplierModal";
import { shipMethodLabel } from "./shipToSupplier";
import FilterSelect from "../../components/FilterSelect";
import { PILIHAN_POSISI, PosisiSel } from "../../components/PosisiRetur";   // G4-B — barangnya sekarang di mana
import RollPickerModal from "./RollPickerModal";
import { can } from "../../config/roles";
import { actorLabel } from "../../utils/actorLabel";
import { kalimatTerdampak, pesananTerdampak } from "../../utils/janjiRoll";
import { askConfirm } from "../../services/confirmService";
// 23 Okt — alasan, kondisi, checklist & foto PER ROLL (bentuk sama dengan retur pelanggan).
import { pakaiRoll } from "./returPerProduk";
import ProductSelect from "../../components/ProductSelect";
import { ambilBarang, useBarangDikenal } from "../../hooks/useKatalog";
import { PickedRollClaims, claimDetails, pickedClaimErrors } from "../sales/ReturnRollClaims";
import { useEntityScope } from "../../context/EntityScopeContext";
import { kalimatPecahan } from "../../utils/pecahanPt";

/**
 * PurchaseReturns (Depth #1B) — Retur Beli / Nota Debit.
 * Kembalikan barang ke supplier → kurangi roll + terbitkan nota debit.
 * S#2026-07-21: retur PRESISI — pilih roll/lot spesifik (RollPickerModal); qty & harga
 * otomatis dari roll asal, `roll_ids` dikirim ke backend untuk konsumsi roll tepat sasaran.
 */
const TABS = [
  { key: "all", label: "Semua" },
  { key: "draft", label: "Draf" },
  { key: "pending_approval", label: "Menunggu Persetujuan" },
  { key: "approved", label: "Disetujui" },
  { key: "rejected", label: "Ditolak" },
];
function StatusPill({ status }) {
  const map = {
    draft: ["pill-muted", "Draf"], pending_approval: ["pill-warning", "Menunggu Persetujuan"],
    approved: ["pill-success", "Disetujui"], rejected: ["pill-danger", "Ditolak"],
  };
  const [cls, label] = map[status] || ["pill-muted", status];
  return <span className={`status-pill ${cls}`}>{label}</span>;
}

// R4 — label ringkas supplier RMA lifecycle untuk baris list
const SUP_LABEL = {
  requested_supplier: "RMA: Diajukan",
  shipped_supplier: "RMA: Dikirim",
  accepted_supplier: "RMA: Diterima",
  rejected_supplier: "RMA: Ditolak",
  goods_back: "RMA: Barang Kembali",
};

export default function PurchaseReturns({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [suppliers, setSuppliers] = useState([]);
  const intentBuat = useIntentKey("retur-beli");
  const [warehouses, setWarehouses] = useState([]);
  const [pos, setPos] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("all");
  const [showForm, setShowForm] = useState(false);
  const [detail, setDetail] = useState(null);
  const [rejectTarget, setRejectTarget] = useState(null);
  const [shipTarget, setShipTarget] = useState(null);
  const [rollPicker, setRollPicker] = useState(null); // { itemIndex } saat picker roll terbuka
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [search, setSearch] = useState("");
  // P2 — lencana tab dari AGREGAT server. Kalau dihitung dari isi halaman, angkanya
  // diam-diam menyusut mengikuti halaman yang sedang dibuka.
  const [statusCounts, setStatusCounts] = useState({});

  const { lingkupGudang } = useEntityScope() || {};   // G3-A — orang gudang tidak mengisi harga; server memakai harga asal barangnya
  const blankItem = { product_id: "", quantity: "", price: "", reason: "cacat", condition: "damaged", roll_ids: [], rolls: [], claims: {} };
  const [form, setForm] = useState({ supplier_id: "", po_id: "", warehouse_id: "", reason: "", notes: "", items: [blankItem], submit_now: true });
  // G5-D — barang dicari di server; yang disimpan hanya barang pada baris retur ini (satuan stok & harga per satuan stok).
  const [products, ingatBarang, muatBarang] = useBarangDikenal(form.items.map((i) => i.product_id));
  const [poGagal, setPoGagal] = useState(null);         // PO yang barangnya gagal dibaca: { id, nomor }
  const [tertahan, setTertahan] = useState(false);      // simpan ditahan karena satuan salah satu barang belum terbaca

  // Sisir gerbang peran (2026-10-20): ACC = purchase_return.approve, tolak = purchase_return.reject, hapus draf = purchase_return.update.
  const canApprove = can(currentUser?.permissions, "purchase_return", "approve");
  const canReject = can(currentUser?.permissions, "purchase_return", "reject");
  const canDelete = can(currentUser?.permissions, "purchase_return", "update");
  const canDecideRolls = can(currentUser?.permissions, "purchase_return", "decide_rolls");

  // P2 — daftar retur beli dipaginasi di server (?page/?page_size/?q/?status).
  const [lineFilter, setLineFilter] = useState("");   // FASE L
  const [posisi, setPosisi] = useState("");           // G4-B
  const listParams = useMemo(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    if (tab !== "all") p.status = tab;
    if (lineFilter) p.line = lineFilter;              // FASE L — disaring di server
    if (posisi) p.posisi = posisi;
    return p;
  }, [selectedEntity, tab, lineFilter, posisi]);
  const paged = usePagedList("/purchase-returns", { params: listParams, search, pageSize: 20 });
  const returns = paged.items;
  const loading = paged.loading;

  const loadCounts = useCallback(async () => {
    try {
      const params = (selectedEntity && selectedEntity !== "all") ? { entity_id: selectedEntity } : {};
      const res = await axios.get(`${API}/purchase-returns/status-counts`, { params });
      setStatusCounts(res.data || {});
    } catch { /* lencana bukan alasan menggagalkan layar */ }
  }, [selectedEntity]);

  useEffect(() => { loadMasters(); }, [selectedEntity]); // eslint-disable-line
  useEffect(() => { loadCounts(); }, [loadCounts]);

  /** Muat ulang daftar + lencana (dipakai sesudah aksi yang mengubah status). */
  function loadAll() {
    paged.refresh();
    loadCounts();
  }

  async function loadMasters() {
    try {
      const [sRes, wRes, poRes] = await Promise.all([
        axios.get(`${API}/suppliers`).catch(() => ({ data: [] })),
        axios.get(`${API}/warehouses`).catch(() => ({ data: [] })),
        axios.get(`${API}/purchase-orders`).catch(() => ({ data: [] })),
      ]);
      const asList = (d) => (Array.isArray(d) ? d : (Array.isArray(d?.items) ? d.items : []));
      setSuppliers(asList(sRes.data));
      setWarehouses(asList(wRes.data));
      setPos(asList(poRes.data));
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat data master retur.");
    }
  }

  function updateItem(i, patch) {
    setForm((f) => ({ ...f, items: f.items.map((it, idx) => idx === i ? { ...it, ...patch } : it) }));
  }
  // Ganti produk → reset pilihan roll (roll lama tak valid untuk produk berbeda).
  function updateItemProduct(i, barang) {
    ingatBarang(barang);
    setForm((f) => ({ ...f, items: f.items.map((it, idx) => idx === i ? { ...it, product_id: barang.id, roll_ids: [], rolls: [], claims: {} } : it) }));
  }
  // Audit pola Lurik (22 Okt) — qty retur dikirim dalam SATUAN DASAR produk, jadi harga baris PO (per satuan PO, mis.
  // per meter) dikonversi ke per satuan dasar (mis. per yard). Dulu harga per meter dipakai untuk qty yard.
  const poPriceBase = (it, daftar) => {
    const p = Number(it.price || 0);
    if (!p) return "";
    const q = Number(it.quantity || 0), qb = Number(it.quantity_base || 0);
    if (q > 0 && qb > 0) return String(Math.round((p * q / qb) * 100) / 100);
    const prod = daftar.find((x) => x.id === it.product_id);
    const f = prod && it.unit ? Number(convFactor(prod, it.unit)) || 1 : 1;
    return String(Math.round((p / f) * 100) / 100);
  };
  async function onSelectPO(poId) {
    const po = pos.find((p) => p.id === poId);
    if (po) {
      // Satuan stok barang harus diketahui DULU: harga baris PO dibagi faktor satuannya. Gagal dibaca → PO tidak diisikan.
      let daftar = [];
      try { daftar = await ambilBarang((po.items || []).map((it) => it.product_id), { jalur: "/products" }); } catch {
        setPoGagal({ id: poId, nomor: po.po_number }); return;
      }
      setPoGagal(null);
      daftar.forEach(ingatBarang);
      setForm((f) => ({
        ...f, po_id: poId, warehouse_id: po.warehouse_id || f.warehouse_id,
        supplier_id: po.supplier_id || f.supplier_id,
        items: (po.items || []).map((it) => ({ product_id: it.product_id, quantity: "", price: poPriceBase(it, daftar), reason: "cacat", condition: "damaged", roll_ids: [], rolls: [], claims: {} })) || [blankItem],
      }));
    } else {
      setPoGagal(null);
      setForm((f) => ({ ...f, po_id: "" }));
    }
  }

  // === Retur presisi: konfirmasi pilihan roll dari RollPickerModal ===========
  function confirmRolls(selectedRolls) {
    if (rollPicker == null) return;
    const i = rollPicker.itemIndex;
    setForm((f) => ({ ...f, items: pakaiRoll(f.items, i, selectedRolls) }));
    setRollPicker(null);
  }
  function clearRolls(i) {
    setForm((f) => ({ ...f, items: f.items.map((it, idx) => idx === i ? { ...it, roll_ids: [], rolls: [], claims: {} } : it) }));
  }
  const namaBarang = (p) => (p ? `${p.sku} · ${p.name}` : "");
  const unitOf = (pid) => products.find((p) => p.id === pid)?.base_unit || "";
  // Data barang yang belum terbaca cukup dicoba lagi: PO dan barangnya tidak dipilih ulang, isiannya tidak hilang.
  const adaBelumTerbaca = form.items.some((it) => it.product_id && !unitOf(it.product_id));
  const pesanBarang = poGagal ? `Barang pada ${poGagal.nomor} gagal dibaca.`
    : adaBelumTerbaca && (muatBarang.gagal || tertahan) ? "Data salah satu barang belum terbaca. Isian Anda tetap ada." : "";
  const cobaLagiBarang = () => {
    setError("");
    if (poGagal) onSelectPO(poGagal.id); else { setTertahan(false); muatBarang.cobaLagi(); }
  };
  const pickedRolls = (it) => (it.rolls || []).map((r) => ({ roll_id: r.roll_id, roll_no: r.roll_no, lot: r.lot,
    remaining: Number(r.qty_remaining || 0), unit: unitOf(it.product_id) }));

  async function handleSubmit() {
    // Tanpa satuan stok, jumlah tidak boleh dikirim dengan satuan tebakan (dulu "meter" untuk barang di luar 500 pertama).
    if (form.items.some((it) => it.product_id && Number(it.quantity) > 0 && !unitOf(it.product_id))) {
      setTertahan(true);
      setError("Satuan salah satu barang belum terbaca. Tekan Coba lagi di atas daftar barang."); return;
    }
    const items = form.items.filter((it) => it.product_id && Number(it.quantity) > 0)
      .map((it) => {
        const prod = products.find((p) => p.id === it.product_id);
        const unit = prod?.base_unit || "meter";
        return { product_id: it.product_id, quantity: Number(it.quantity), unit, price: Number(it.price) || 0, reason: it.reason, condition: it.condition,
          roll_ids: it.roll_ids || [], roll_details: claimDetails(it.claims) };
      });
    if (!form.supplier_id) { setError("Supplier wajib dipilih."); return; }
    if (items.length === 0) { setError("Minimal satu item dengan qty > 0."); return; }
    const rollErrs = form.items.filter((it) => (it.roll_ids || []).length).flatMap((it) => pickedClaimErrors(pickedRolls(it), it.claims || {}));
    if (rollErrs.length) { setError(`Periksa isian roll: ${rollErrs.join("; ")}`); return; }
    try {
      const isi = { ...form, items };
      const res = await intentBuat.send(isi, (kunci) => axios.post(`${API}/purchase-returns`, isi, { headers: { "Idempotency-Key": kunci } }));
      // Foto bukti per roll diunggah sesudah dokumen ada (membawa roll_id).
      const uploads = form.items.flatMap((it) => Object.entries(it.claims || {}).flatMap(([rid, c]) => (c.files || []).map((f) => [f, rid])));
      for (const [f, rid] of uploads) {
        const fd = new FormData(); fd.append("file", f); fd.append("roll_id", rid);
        const milik = (res.data.pecahan || []).find((d) => (d.roll_ids || []).includes(rid)) || res.data;   // G3-A — retur PT pemilik rollnya
        await axios.post(`${API}/purchase-returns/${milik.id}/attachments`, fd, { headers: { "Content-Type": "multipart/form-data" } });
      }
      setError("");   // galat validasi form tadi jangan tertinggal sebagai galat halaman
      setNotice(`Retur ${res.data.number} dibuat (${res.data.status === "pending_approval" ? "menunggu persetujuan" : "draf"})${uploads.length ? ` · ${uploads.length} foto roll` : ""}. ${kalimatPecahan(res.data, "retur")}`.trim());
      setShowForm(false);
      setForm({ supplier_id: "", po_id: "", warehouse_id: "", reason: "", notes: "", items: [blankItem], submit_now: true });
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal membuat retur.");
    }
  }

  async function act(id, action, body, lewatPemasok = false) {
    // UAT 24 Okt (audit UI tahap 2) — P-01: Setujui retur (stok keluar + nota debit) dulu sekali klik.
    if (action === "approve") {
      // Alur RMA: barangnya baru keluar saat dikirim (pop-up kirim yang memberi tahu pesanan terdampaknya).
      const janji = lewatPemasok ? "" : kalimatTerdampak(await pesananTerdampak(`/purchase-returns/${id}/janji-terdampak`));
      const ok = await askConfirm({
        title: "Setujui retur ke supplier?",
        message: ["Barang retur dikeluarkan dari stok dan nota debit ke supplier dibuat.", janji].filter(Boolean).join(" "),
        confirmLabel: "Setujui retur",
      });
      if (!ok) return;
    }
    try {
      const urls = {
        submit: `${API}/purchase-returns/${id}/submit`,
        approve: `${API}/purchase-returns/${id}/approve`,
        reject: `${API}/purchase-returns/${id}/reject`,
      };
      const res = await axios.post(urls[action], body || {});
      const labels = { submit: "disubmit", approve: "disetujui", reject: "ditolak" };
      setNotice(`Retur ${res.data.number} ${labels[action]}.${res.data.debit_note_number ? ` Nota debit: ${res.data.debit_note_number}` : ""}`);
      setDetail(null);
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || `Gagal ${action}.`);
    }
  }

  async function handleDelete(id) {
    try {
      const res = await axios.delete(`${API}/purchase-returns/${id}`);
      setNotice(`Retur ${res.data?.number || ""} dihapus.`);
      setDetail(null);
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal menghapus retur.");
    }
  }

  // Pop-up "Kirim retur ke pemasok" (G1-G): galat sengaja diteruskan supaya tampil di dalam pop-upnya.
  async function shipToSupplier(isian) {
    const res = await axios.post(`${API}/purchase-returns/${shipTarget.id}/ship-to-supplier`, isian);
    setNotice(`Retur ${res.data.number} dikirim ke pemasok.`);
    setDetail(res.data);
    await loadAll();
  }

  // R4 — aksi supplier RMA lifecycle (panel tetap terbuka & refresh dgn dokumen terbaru).
  async function lifecycleAct(ret, action, body) {
    try {
      const urls = {
        accept: `${API}/purchase-returns/${ret.id}/supplier-accept`,
        supplier_reject: `${API}/purchase-returns/${ret.id}/supplier-reject`,
        goods_back: `${API}/purchase-returns/${ret.id}/goods-back`,
        partial_goods_back: `${API}/purchase-returns/${ret.id}/supplier-rejected-goods-back`,
      };
      const labels = {
        accept: "diterima supplier",
        supplier_reject: "ditolak supplier", goods_back: "barang dikembalikan ke gudang",
        partial_goods_back: "— roll tolakan supplier kembali ke gudang",
      };
      const res = await axios.post(urls[action], body || {});
      setNotice(`Retur ${res.data.number} ${labels[action]}.${res.data.debit_note_number && action === "accept" ? ` Nota debit: ${res.data.debit_note_number}` : ""}`);
      setDetail(res.data);   // keep panel open with refreshed doc
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || `Gagal ${action}.`);
    }
  }

  // R5.4b — panel memanggil endpoint reverse sendiri; parent hanya refresh + notifikasi.
  const onReversed = (doc) => {
    const sum = doc?._reversal_summary || {};
    setNotice(`Retur ${doc.number} dibatalkan (reversal). Barang dikembalikan ke stok (${sum.rolls_restored || 0} roll), jurnal dibalik.`);
    setDetail(doc);
    loadAll();
  };

  const supName = (id) => suppliers.find((s) => s.id === id)?.name || "—";
  // Penyaringan tab & pencarian sudah dilakukan SERVER (?status & ?q).
  const filtered = returns;
  const counts = TABS.reduce((acc, t) => ({ ...acc, [t.key]: Number(statusCounts[t.key] || 0) }), {});
  const supplierPOs = pos.filter((p) => !form.supplier_id || p.supplier_id === form.supplier_id);

  // Data untuk RollPickerModal (item aktif)
  const pickerItem = rollPicker != null ? form.items[rollPicker.itemIndex] : null;
  const pickerProduct = pickerItem ? products.find((p) => p.id === pickerItem.product_id) : null;
  // PK-44 (IA-04) — tautan dokumen membuka rincian retur beli ber-id itu.
  const fokus = useFocusDoc(focusDoc, "purchase_return", async (id) => {
    setDetail((await axios.get(`${API}/purchase-returns/${id}`)).data);
  }, onClearFocus);

  return (
    <div data-testid="purchase-returns-view" className="view-container">
      {notice && <div className="notice-bar success" data-testid="pret-notice"><span>{notice}</span><button onClick={() => setNotice("")}><X size={13} /></button></div>}
      <ErrorNotice message={error} onRetry={loadAll} onDismiss={() => setError("")} testId="pret-error" />
      <FocusNotice {...fokus} testId="pret-focus-notice" />
      <ErrorNotice message={paged.error} onRetry={paged.refresh} testId="pret-list-error" />

      {/* Pola UI (04_POLA_UI §2.A — gelombang Pembelian): kepala SATU baris (keterangan di ?), kartu angka = saringan
          cepat ke status yang sama dengan dropdown, satu bilah daftar (cari · lini · status · jumlah · + Buat Retur) tepat
          di atas tabel. Dulu: subjudul, kartu pajangan, deret tab status, dan tombol buat di kepala halaman. */}
      <PageHeader icon={RotateCcw} title={<span data-testid="purchase-returns-title">Retur ke Supplier (Nota Debit)</span>}
        help="Kembalikan barang ke pemasok — setelah disetujui terbit Nota Debit yang memotong tagihan pemasok." />
      <MetricRow testId="pret-stats" items={[
        { k: "all", label: "Total retur", value: counts.all ?? 0, icon: RotateCcw, hint: "semua status" },
        { k: "draft", label: "Draf", value: counts.draft ?? 0, icon: FileText },
        { k: "pending_approval", label: "Menunggu persetujuan", value: counts.pending_approval ?? 0, icon: Clock },
        { k: "approved", label: "Disetujui", value: counts.approved ?? 0, icon: CheckCircle },
      ].map(({ k, ...card }) => ({
        ...card, testId: `pret-stat-${k}`, active: k !== "all" && tab === k,
        onClick: () => setTab(k !== "all" && tab !== k ? k : "all"),
      }))} />
      <div className="mt-3">
        <ListToolbar testId="pret-toolbar" count={`${paged.total ?? 0} retur`}
          actions={<button data-testid="create-return-button" onClick={() => { setError(""); setPoGagal(null); setTertahan(false); setShowForm(!showForm); }} className="primary-button"><Plus size={14} /> Buat Retur</button>}>
          <SearchInput testId="pret-search" placeholder="Cari nomor, supplier, PO, atau no. nota debit…" value={search}
            onChange={setSearch} className="min-w-[220px] flex-1 sm:max-w-[340px]" />
          <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="purchase-returns"
                      allowed={currentUser?.allowed_line_codes} testId="pret-line-filter" />
          <FilterSelect testId="pret-position-filter" ariaLabel="Posisi barang" value={posisi} onChange={setPosisi} options={PILIHAN_POSISI.beli} />
          <KNSelect data-testid="pret-status-filter" aria-label="Status"
            className="!h-auto !w-auto min-w-[200px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
            value={tab} onValueChange={(v) => setTab(v || "all")}
            options={TABS.map((t) => ({ value: t.key, label: `${t.key === "all" ? "Semua status" : t.label} (${counts[t.key]})` }))} />
        </ListToolbar>
      </div>

      {/* Create form */}
      {/* FASE P4 — form retur beli menjadi POP-UP (dulu menyelip di atas daftar retur;
          pada layar 13" tabelnya terdorong keluar layar). Logika form tidak diubah. */}
      <FormModal
        open={showForm}
        onClose={() => setShowForm(false)}
        title="Buat Retur ke Supplier"
        subtitle="Pilih PO & roll yang dikembalikan ke supplier"
        icon={RotateCcw}
        size="lg"
        testId="purchase-return-form"
        onSubmit={handleSubmit}
        submitLabel="Buat Retur"
        submitTestId="submit-return-button"
        error={error}
      >
        <div className="space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <Field label="Supplier" req>
                <KNSelect data-testid="return-supplier-select" value={form.supplier_id} onValueChange={(v) => { setPoGagal(null); setForm({ ...form, supplier_id: v, po_id: "" }); }} className="field" placeholder="Pilih Supplier"
                  options={suppliers.filter((s) => s.status !== "inactive").map((s) => ({ value: s.id, label: `${s.code} · ${s.name}` }))} />
              </Field>
              <Field label="PO Referensi (opsional)">
                <KNSelect data-testid="return-po-select" value={form.po_id} onValueChange={onSelectPO} className="field" placeholder="Tanpa PO"
                  options={[{ value: "", label: "— Tanpa PO —" }, ...supplierPOs.map((p) => ({ value: p.id, label: `${p.po_number} · ${formatCurrency(p.total_amount)}` }))]} />
              </Field>
              <Field label="Gudang" req>
                <KNSelect data-testid="return-warehouse-select" value={form.warehouse_id} onValueChange={(v) => setForm({ ...form, warehouse_id: v })} className="field" placeholder="Pilih Gudang"
                  options={warehouses.map((w) => ({ value: w.id, label: `${w.name} (${w.code})` }))} />
              </Field>
            </div>

            {/* Items */}
            <ErrorNotice message={pesanBarang} onRetry={cobaLagiBarang} testId="return-barang-error" />
            <div className="rounded-md border border-[#EFF0F2] overflow-hidden">
              <div className="grid grid-cols-[1.6fr_80px_110px_1fr_110px_36px] px-2.5 py-1.5 bg-[#FAFBFC] text-[10px] font-bold uppercase text-[#6B6B73] border-b border-[#EFF0F2]">
                <span>Produk</span><span>Qty (satuan stok)</span><span>Harga / satuan stok</span><span>Alasan</span><span>Kondisi</span><span></span>
              </div>
              {form.items.map((it, i) => {
                const picked = it.roll_ids?.length || 0;
                return (
                  <div key={i} className="border-b border-[#EFF0F2] last:border-0">
                    <div className="grid grid-cols-[1.6fr_80px_110px_1fr_110px_36px] gap-1.5 items-center px-2.5 py-1.5">
                      <ProductSelect compact triggerTestId={`return-item-product-${i}`} value={it.product_id} label="Produk"
                        valueName={namaBarang(products.find((p) => p.id === it.product_id))} onSelect={(p) => updateItemProduct(i, p)} />
                      <input data-testid={`return-item-qty-${i}`} type="number" value={it.quantity} onChange={(e) => updateItem(i, { quantity: e.target.value })}
                        disabled={picked > 0} title={picked > 0 ? "Qty otomatis dari roll terpilih" : ""}
                        className={`field !py-1 ${picked > 0 ? "opacity-70 cursor-not-allowed" : ""}`}
                        placeholder={products.find((p) => p.id === it.product_id)?.base_unit || "0"} />
                      <MoneyInput testId={`return-item-price-${i}`} value={it.price} onChange={(v) => updateItem(i, { price: v })}
                        disabled={picked > 0 || lingkupGudang} title={picked > 0 || lingkupGudang ? "Harga otomatis dari roll atau PO asalnya" : ""}
                        className={`field !py-1 ${picked > 0 || lingkupGudang ? "opacity-70 cursor-not-allowed" : ""}`} placeholder={lingkupGudang ? "otomatis" : "harga"} />
                      <KNSelect value={it.reason} onValueChange={(v) => updateItem(i, { reason: v })} className="field !py-1" options={ALASAN_RETUR_BELI} />
                      {picked > 0 ? (
                        <span className="text-[10.5px] text-[#6B6B73]" title="Kondisi diisi per roll di bawah">per roll ↓</span>
                      ) : (
                        <KNSelect value={it.condition} onValueChange={(v) => updateItem(i, { condition: v })} className="field !py-1"
                          options={[{ value: "damaged", label: "Rusak" }, { value: "ok", label: "Baik" }]} />
                      )}
                      <button className="icon-button text-red-400" onClick={() => setForm((f) => ({ ...f, items: f.items.filter((_, idx) => idx !== i) }))}><X size={13} /></button>
                    </div>

                    {/* Retur presisi: pilih roll/lot spesifik */}
                    <div className="flex flex-wrap items-center gap-1.5 px-2.5 pb-2">
                      <button
                        type="button"
                        data-testid={`return-pick-rolls-${i}`}
                        disabled={!it.product_id}
                        onClick={() => it.product_id && setRollPicker({ itemIndex: i })}
                        className="inline-flex items-center gap-1 rounded border border-[#E4D4F0] bg-[#FBF5FF] px-2 py-0.5 text-[10.5px] font-semibold text-[#6B219A] hover:bg-[#F3E7FB] disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        <Layers size={11} /> {picked ? `${picked} roll dipilih` : "Pilih Roll (retur presisi)"}
                      </button>
                      {picked > 0 && (
                        <>
                          {it.rolls.slice(0, 6).map((r) => (
                            <span key={r.roll_id} data-testid={`return-item-${i}-roll-${r.roll_id}`}
                              className="inline-flex items-center gap-1 rounded border border-[#EFF0F2] bg-white px-1.5 py-0.5 text-[10px] text-[#6B6B73]">
                              <span className="font-mono text-[#6B219A]">{r.roll_no || r.roll_id}</span>
                              {r.lot && <span className="text-[#B0B0B8]">·{r.lot}</span>}
                              <span className="tabular-nums">· {formatQty(r.qty_remaining)}</span>
                            </span>
                          ))}
                          {it.rolls.length > 6 && <span className="text-[10px] text-[#8E8E93]">+{it.rolls.length - 6} lagi</span>}
                          <button type="button" data-testid={`return-clear-rolls-${i}`} onClick={() => clearRolls(i)}
                            className="text-[10px] text-[#C0392B] underline hover:no-underline">hapus roll</button>
                        </>
                      )}
                    </div>
                    {picked > 0 && (
                      <div className="px-2.5 pb-2">
                        <PickedRollClaims rolls={pickedRolls(it)} claims={it.claims || {}} testId={`return-item-${i}-claims`}
                          onChange={(claims) => updateItem(i, { claims })} />
                      </div>
                    )}
                  </div>
                );
              })}
              <button data-testid="return-add-item" onClick={() => setForm((f) => ({ ...f, items: [...f.items, blankItem] }))} className="w-full py-1.5 text-[11px] text-[#0058CC] font-semibold hover:bg-[#F5F9FF]">+ Tambah Item</button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              {/* Audit UI 24 Okt (036) — alasan sudah dipilih PER BARIS; isian ini hanya ringkasan untuk supplier. */}
              <Field label="Ringkasan untuk supplier (opsional)">
                <input data-testid="return-reason-input" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} className="field" placeholder="mis. 4 roll cacat warna dari kiriman 12 Okt" />
              </Field>
              <Field label="Catatan">
                <input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="field" placeholder="Catatan tambahan" />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-[11.5px] text-[#3C3C43]">
              <input data-testid="return-submit-now" type="checkbox" checked={form.submit_now} onChange={(e) => setForm({ ...form, submit_now: e.target.checked })} />
              Langsung ajukan persetujuan (jika tidak dicentang, disimpan sebagai draf)
            </label>
        </div>
      </FormModal>

      {/* List */}
      {loading ? (
        <div className="loading-state"><Loader2 size={22} className="spin" /><p>Memuat retur ke supplier…</p></div>
      ) : filtered.length === 0 ? (
        <div className="empty-state" data-testid="pret-empty">
          <RotateCcw size={30} style={{ opacity: 0.3 }} />
          <p className="font-semibold">{search.trim() ? `Tidak ada retur yang cocok dengan “${search.trim()}”.` : posisi ? "Tidak ada retur di posisi ini." : "Belum ada retur ke supplier."}</p>
          <p className="text-sm text-muted" style={{ maxWidth: 460 }}>Retur ke supplier mencatat barang yang dikembalikan ke supplier; alurnya draf → ajukan → disetujui (Nota Debit terbit).</p>
        </div>
      ) : (
        <div className="table-container">
          <table className="data-table" style={{ minWidth: 960 }}>
            <thead>
              <tr><th>Nomor</th><th>Supplier / PO</th><th className="text-right">Nilai</th><th>Nota Debit</th><th>Status</th><th>Posisi</th><th className="text-right">Aksi</th></tr>
            </thead>
            <tbody>
              {filtered.map((r) => (
                <tr key={r.id} data-testid={`return-row-${r.id}`} onClick={() => setDetail(r)} className="cursor-pointer">
                  <td><span className="font-mono font-semibold">{r.number}</span></td>
                  <td className="max-w-[200px]">
                    <p className="truncate font-medium">{r.supplier_name || supName(r.supplier_id)}</p>
                    <p className="truncate text-xs text-muted">
                      {r.po_number || "Tanpa PO"} · {r.items?.length || 0} item
                      {(() => { const rc = (r.items || []).reduce((a, it) => a + ((it.roll_ids || it.rolls || []).length), 0); return rc > 0 ? ` · ${rc} roll presisi` : ""; })()}
                    </p>
                  </td>
                  <td className="text-right font-semibold tabular-nums">{formatCurrency(r.total_amount)}</td>
                  <td>{r.debit_note_number ? <span className="feature-badge badge-green">{r.debit_note_number}</span> : <span className="text-muted">—</span>}</td>
                  <td>
                    <div className="flex flex-col items-start gap-0.5">
                    <StatusPill status={r.status} />
                    {r.supplier_flow && r.supplier_status && SUP_LABEL[r.supplier_status] && (
                      <span data-testid={`pret-supplier-status-${r.id}`}
                        className="inline-flex items-center rounded px-1.5 py-0.5 text-[10.5px] font-semibold bg-[#F1F5FF] text-[#1B4F9C] border border-[#DBE7FF]">
                        {SUP_LABEL[r.supplier_status]}
                      </span>
                    )}
                    {r.origin_sales_return_number && (
                      <span className="text-[10.5px] text-[#6B219A]" title="Dari retur jual">↩ {r.origin_sales_return_number}</span>
                    )}
                    {(r.status === "approved" || r.status === "rejected") && (r.approved_by || r.rejected_by) && (
                      <span className="text-[10.5px] text-[#8E8E93]" data-testid={`pret-decided-by-${r.id}`}>
                        oleh {actorLabel(r.status === "approved" ? (r.approved_by || r.rejected_by) : (r.rejected_by || r.approved_by))}
                      </span>
                    )}
                  </div>
                  </td>
                  <td className="min-w-[150px] max-w-[190px]"><PosisiSel posisi={r.posisi} testId={`pret-position-${r.id}`} /></td>
                  <td className="text-right" onClick={(e) => e.stopPropagation()}>
                  {/* UAT 24 Okt (audit UI tahap 2) — G4-27: kolom AKSI seragam di semua status — "Rincian" selalu
                      ada di posisi yang sama, aksi status berlabel (dulu ikon tanpa label & gaya berganti). */}
                  <div className="flex items-center justify-end gap-1.5" >
                    {r.status === "draft" && (
                      <>
                        <button data-testid={`return-submit-${r.id}`} onClick={() => act(r.id, "submit")} className="secondary-button !px-2 !py-1 text-[11px]"><Send size={11} /> Ajukan</button>
                        {canDelete && (
                          <button data-testid={`return-delete-${r.id}`} onClick={() => setDeleteTarget(r)} className="secondary-button !px-2 !py-1 text-[11px] !text-[#C0392B]" title="Hapus retur draf"><Trash2 size={11} /> Hapus</button>
                        )}
                      </>
                    )}
                    {r.status === "pending_approval" && (canApprove || canReject) && (
                      <>
                        {canApprove && <button data-testid={`return-approve-${r.id}`} onClick={() => act(r.id, "approve", { notes: "" }, r.supplier_flow)} className="secondary-button !px-2 !py-1 text-[11px] !text-[#1B7F4B]"><CheckCircle size={11} /> Setujui</button>}
                        {canReject && <button data-testid={`return-reject-${r.id}`} onClick={() => setRejectTarget(r)} className="secondary-button !px-2 !py-1 text-[11px] !text-[#C0392B]"><XCircle size={11} /> Tolak</button>}
                      </>
                    )}
                    {/* Audit UI 24 Okt (036) — kolom AKSI dulu berisi nama penyetuju; nama kini di kolom Status. */}
                    <button type="button" data-testid={`return-open-${r.id}`} onClick={() => setDetail(r)} className="secondary-button !px-2 !py-1 text-[11px]">
                      <FileText size={11} /> Rincian
                    </button>
                  </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* P2 — kontrol halaman retur beli */}
      {!loading && filtered.length > 0 && (
        <PaginationBar
          page={paged.page} pageSize={paged.pageSize} total={paged.total}
          hasMore={paged.hasMore} loading={paged.loading}
          onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
          testId="pret-pager" label="retur"
          exportConfig={{ columns: CSV_COLUMNS, rows: filtered,
            fetchAll: paged.fetchAll, filename: "retur-beli" }}
          exportSpec={{ dataset: "purchase_returns", label: "retur-beli", search,
            unsupported: posisi ? "Saringan posisi belum bisa diikuti berkas Excel. Kosongkan dulu atau pakai CSV." : "",
            filters: [tab !== "all" && ["status", "eq", tab], lineFilter && ["line_codes", "eq", lineFilter]], sort: [{ key: "created_at", dir: "desc" }] }}
        />
      )}

      <ReturnDetailPanel
        ret={detail}
        supName={supName}
        currentUser={currentUser}
        canApprove={canApprove}
        canDelete={canDelete}
        canDecideRolls={canDecideRolls}
        onChanged={async () => {
          try { const r = await axios.get(`${API}/purchase-returns/${detail.id}`); setDetail(r.data); } catch { /* panel tetap */ }
          loadAll();
        }}
        onClose={() => setDetail(null)}
        onSubmit={(r) => act(r.id, "submit")}
        onApprove={(r) => act(r.id, "approve", { notes: "" }, r.supplier_flow)}
        onReject={(r) => { setDetail(null); setRejectTarget(r); }}
        onDelete={(r) => { setDetail(null); setDeleteTarget(r); }}
        onShip={setShipTarget}
        onSupplierAccept={(r, outcome, refundAccount, rejectedRolls, refundAccountId) => lifecycleAct(r, "accept", {
          outcome, refund_account_code: refundAccount || "", rejected_rolls: rejectedRolls || [],
          ...(refundAccountId ? { refund_account_id: refundAccountId } : {}) })}
        onPartialGoodsBack={(r, regrade) => lifecycleAct(r, "partial_goods_back", { regrade })}
        onSupplierReject={(r, reason) => lifecycleAct(r, "supplier_reject", { reason })}
        onGoodsBack={(r, regrade) => lifecycleAct(r, "goods_back", { regrade })}
        onReverse={onReversed}
      />
      <ShipToSupplierModal ret={shipTarget} onClose={() => setShipTarget(null)} onSend={shipToSupplier} />

      <ConfirmModal
        open={!!rejectTarget}
        title={`Tolak ${rejectTarget?.number || "Retur"}`}
        message="Berikan alasan penolakan retur (tersimpan di riwayat)."
        confirmLabel="Tolak Retur"
        danger
        withReason
        reasonLabel="Alasan penolakan"
        reasonPlaceholder="Mis. barang tidak memenuhi syarat retur supplier."
        onConfirm={async (reason) => { await act(rejectTarget.id, "reject", { notes: reason }); setRejectTarget(null); }}
        onCancel={() => setRejectTarget(null)}
        testId="return-reject-modal"
      />

      <ConfirmModal
        open={!!deleteTarget}
        title={`Hapus ${deleteTarget?.number || "Retur"}`}
        message="Retur draf ini akan dihapus permanen. Tindakan tidak dapat dibatalkan."
        confirmLabel="Hapus Retur"
        danger
        onConfirm={async () => { await handleDelete(deleteTarget.id); setDeleteTarget(null); }}
        onCancel={() => setDeleteTarget(null)}
        testId="return-delete-modal"
      />

      <RollPickerModal
        open={rollPicker != null}
        productId={pickerItem?.product_id || null}
        productLabel={pickerProduct ? `${pickerProduct.sku} · ${pickerProduct.name}` : ""}
        supplierId={form.supplier_id || undefined}
        poId={form.po_id || undefined}
        warehouseId={form.warehouse_id || undefined}
        entityId={selectedEntity}
        initialSelected={pickerItem?.roll_ids || []}
        onClose={() => setRollPicker(null)}
        onConfirm={confirmRolls}
      />
    </div>
  );
}

function Field({ label, req, children }) {
  return (
    <div>
      <label className="block text-[10.5px] font-semibold text-[#6B6B73] mb-1">{label} {req && <span className="req">*</span>}</label>
      {children}
    </div>
  );
}
