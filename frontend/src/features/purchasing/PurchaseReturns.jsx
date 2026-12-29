import { useEffect, useState, useCallback, useMemo } from "react";
import MoneyInput from "@/components/MoneyInput";
import { teksBaku } from "@/utils/decimalInput";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { RotateCcw, Plus, CheckCircle, Send, FileText, Layers, Trash2, Clock } from "lucide-react";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";   // pola UI 16 Nov
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import KNSelect from "../../components/KNSelect";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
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
  { header: "Harga", get: (r) => (r.harga_belum_diisi ? HARGA_BELUM : "") },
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
import { dilihatRetur, HARGA_BELUM, nilaiRetur, teksHargaBelum } from "./hargaRetur";
import { angkaBerubah } from "../finance/amendments/amendmentApi";
import ProductSelect from "../../components/ProductSelect";
import DecimalInput from "../../components/DecimalInput";
import { ambilBarang, useBarangDikenal } from "../../hooks/useKatalog";
import { PickedRollClaims, claimDetails, pickedClaimErrors } from "../sales/ReturnRollClaims";
import { useEntityScope } from "../../context/EntityScopeContext";
import { kalimatPecahan } from "../../utils/pecahanPt";
import { tutupBilaBerhasil } from "../../utils/tutupBilaBerhasil";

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
const STATUS_RETUR = {
  draft: ["neutral", "Draf"], pending_approval: ["warning", "Menunggu Persetujuan"],
  approved: ["success", "Disetujui"], rejected: ["danger", "Ditolak"],
};
// R4 — sesudah disetujui, yang perlu diketahui adalah sampai di mana barangnya di pemasok: satu lencana, bukan dua.
const STATUS_PEMASOK = {
  requested_supplier: ["info", "Diajukan ke pemasok"], shipped_supplier: ["info", "Dikirim ke pemasok"],
  accepted_supplier: ["success", "Diterima pemasok"], rejected_supplier: ["danger", "Ditolak pemasok"],
  goods_back: ["neutral", "Barang kembali"],
};
function StatusRetur({ r }) {
  const pemasok = r.status === "approved" && r.supplier_flow ? STATUS_PEMASOK[r.supplier_status] : null;
  const [tone, label] = pemasok || STATUS_RETUR[r.status] || ["neutral", r.status];
  const oleh = r.status === "approved" ? (r.approved_by || r.rejected_by) : r.status === "rejected" ? (r.rejected_by || r.approved_by) : "";
  return <StatusBadge status={pemasok ? r.supplier_status : r.status} tone={tone} label={label} title={oleh ? `${STATUS_RETUR[r.status][1]} oleh ${actorLabel(oleh)}` : undefined}
    testId={`pret-status-${r.id}`} />;
}
const jumlahRoll = (r) => (r.items || []).reduce((a, it) => a + ((it.roll_ids || it.rolls || []).length), 0);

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
  // PP-07 — mencatat barangnya berangkat = pekerjaan yang membuat returnya di gudang itu; menyetujui tetap izinnya sendiri.
  const bolehKirim = canApprove || can(currentUser?.permissions, "purchase_return", "create");
  const bolehIsiHarga = can(currentUser?.permissions, "purchase_return", "update") && !lingkupGudang;   // PP-07 — orang gudang tidak melihat harga beli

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
        axios.get(`${API}/purchase-orders`, { params: { ringkas: 1 } }).catch(() => ({ data: [] })),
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
  // PP-07, PP-12 — harga per satuan stok, tanpa PPN, dari hitungan yang sama dengan saat returnya disimpan: tagihannya, PO bila belum ditagih,
  // biaya beli roll, atau harga beli terakhir. Hanya ketikan yang dikirim (pemasok menyetujui harga yang lebih rendah). Yang diketik orang tidak ditimpa; yang belum diketahui dibiarkan kosong dan disebut siapa yang mengisinya.
  const kunciHarga = JSON.stringify([form.supplier_id, form.po_id, ...form.items.map((it) => [it.product_id, (it.roll_ids || []).join(","), !!it.hargaDiketik])]);
  useEffect(() => {
    if (!showForm || !(form.supplier_id || form.po_id)) return undefined;
    let hidup = true;
    form.items.forEach((it, i) => {
      if (!it.product_id || it.hargaDiketik) return;
      axios.get(`${API}/purchase-returns/price`, { params: { product_id: it.product_id, supplier_id: form.supplier_id, po_id: form.po_id, roll_ids: (it.roll_ids || []).join(","),
        ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}) } }).then(({ data }) => {
        const nilai = Number(data?.price || data?.unit_cost) || 0;
        if (hidup) setForm((f) => ({ ...f, items: f.items.map((x, idx) => (idx === i && x.product_id === it.product_id && !x.hargaDiketik ? { ...x, price: nilai ? teksBaku(nilai) : "", hargaAsal: data?.source || "", hargaNote: data?.note || "" } : x)) }));
      }).catch(() => {});   // server tetap mencarinya saat disimpan
    });
    return () => { hidup = false; };
  }, [kunciHarga, showForm]);   // eslint-disable-line react-hooks/exhaustive-deps
  async function onSelectPO(poId) {
    let po = pos.find((p) => p.id === poId);
    if (po) {
      // PP-05 — daftar pilihannya memuat SEMUA PO tanpa isi barangnya; isinya dibaca saat dipilih.
      try { po = { ...po, ...(await axios.get(`${API}/purchase-orders/${poId}`)).data }; } catch { setPoGagal({ id: poId, nomor: po.po_number }); return; }
      // Satuan stok barang harus diketahui DULU: jumlah dan harganya per satuan itu. Gagal dibaca → PO tidak diisikan.
      let daftar = [];
      try { daftar = await ambilBarang((po.items || []).map((it) => it.product_id), { jalur: "/products" }); } catch {
        setPoGagal({ id: poId, nomor: po.po_number }); return;
      }
      setPoGagal(null);
      daftar.forEach(ingatBarang);
      setForm((f) => ({
        ...f, po_id: poId, warehouse_id: po.warehouse_id || f.warehouse_id,
        supplier_id: po.supplier_id || f.supplier_id,
        items: (po.items || []).map((it) => ({ product_id: it.product_id, quantity: "", price: "", reason: "cacat", condition: "damaged", roll_ids: [], rolls: [], claims: {} })) || [blankItem],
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
  // Nilai roll tidak diketik ulang; roll yang belum punya harga beli diisi yang boleh mengisi harga.
  const hargaTerkunci = (it) => lingkupGudang || ((it.roll_ids || []).length > 0 && !it.hargaDiketik && Boolean(it.hargaAsal || Number(it.price) > 0));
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
        return { product_id: it.product_id, quantity: Number(it.quantity), unit, price: it.hargaDiketik ? Number(it.price) || 0 : 0, reason: it.reason, condition: it.condition,   // 0 = dicari server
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
      setNotice(`Retur ${res.data.number} dibuat (${res.data.status === "pending_approval" ? "menunggu persetujuan" : "draf"})${uploads.length ? ` · ${uploads.length} foto roll` : ""}. ${res.data.harga_belum_diisi ? `${teksHargaBelum(res.data, lingkupGudang)}. ` : ""}${kalimatPecahan(res.data, "retur")}`.trim());
      setShowForm(false);
      setForm({ supplier_id: "", po_id: "", warehouse_id: "", reason: "", notes: "", items: [blankItem], submit_now: true });
      await loadAll();
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal membuat retur.");
    }
  }

  /** Kalimat penolakannya. PP-12 — nilai returnya berubah sejak dibuka: nilai barunya dimuat dulu, lalu nilai lama dan barunya disebut, supaya
   *  terbaca sebelum ditekan lagi. */
  async function galatAksi(e, id, dilihat) {
    const teks = apiErrorText(e, "Retur belum berubah. Coba lagi.");
    if (!angkaBerubah(e)) return teks;
    const baru = await axios.get(`${API}/purchase-returns/${id}`).then((r) => r.data).catch(() => null);
    await loadAll(); if (baru) setDetail((d) => (d?.id === id ? baru : d));
    const [lama, kini] = [dilihat, baru?.grand_total].map((n) => (Number.isFinite(n) ? formatCurrency(n) : ""));
    return lama && kini && lama !== kini ? `${teks} Nilai dengan PPN sebelumnya ${lama}, sekarang ${kini}.` : teks;
  }

  async function act(id, action, body, lewatPemasok = false) {
    // UAT 24 Okt (audit UI tahap 2) — P-01: Setujui retur (stok keluar + nota debit) dulu sekali klik.
    if (action === "approve") {
      // P2-A — lewat pemasok: rollnya ditahan sejak disetujui, jadi pesanan yang terdampak diberi tahu di sini juga.
      const janji = kalimatTerdampak(await pesananTerdampak(`/purchase-returns/${id}/janji-terdampak`));
      const ok = await askConfirm({
        title: "Setujui retur ke supplier?",
        message: [lewatPemasok ? "Rollnya ditahan untuk retur ini sampai pemasok menjawab. Nota debit dibuat sesudah pemasok menerima."
          : "Barang retur dikeluarkan dari stok dan nota debit ke supplier dibuat.", janji].filter(Boolean).join(" "),
        confirmLabel: "Setujui retur",
      });
      if (!ok) return;
    }
    setError("");   // penolakan tekanan sebelumnya tidak tertinggal di jendelanya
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
      return { ok: true };
    } catch (e) {
      const error = await galatAksi(e, id, body?.nilai_dilihat);
      if (action !== "reject") setError(error);   // tolak: galatnya tampil di jendela alasannya
      return { ok: false, error };
    }
  }

  async function handleDelete(id) {
    try {
      const res = await axios.delete(`${API}/purchase-returns/${id}`);
      setNotice(`Retur ${res.data?.number || ""} dihapus.`);
      setDetail(null);
      await loadAll();
      return { ok: true };
    } catch (e) {
      return { ok: false, error: apiErrorText(e, "Gagal menghapus retur.") };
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
    setError("");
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
      setError(await galatAksi(e, ret.id, body?.nilai_dilihat));
    }
  }

  // R5.4b — panel memanggil endpoint reverse sendiri; parent hanya refresh + notifikasi.
  const onReversed = (doc) => {
    const sum = doc?._reversal_summary || {};
    setNotice(`Retur ${doc.number} dibatalkan (reversal). Barang dikembalikan ke stok (${sum.rolls_restored || 0} roll), jurnal dibalik.`);
    setDetail(doc);
    loadAll();
  };

  const hapusBarang = (i) => setForm((f) => ({ ...f, items: f.items.filter((_, idx) => idx !== i) }));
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
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="pret-notice" />
      <ErrorNotice message={detail ? "" : error} onRetry={loadAll} onDismiss={() => setError("")} testId="pret-error" />
      <FocusNotice {...fokus} testId="pret-focus-notice" />

      {/* Pola UI (04_POLA_UI §2.A — gelombang Pembelian): kepala SATU baris (keterangan di ?), kartu angka = saringan
          cepat ke status yang sama dengan dropdown, satu bilah daftar (cari · lini · status · jumlah · + Buat Retur) tepat
          di atas tabel. Dulu: subjudul, kartu pajangan, deret tab status, dan tombol buat di kepala halaman. */}
      <PageHeader icon={RotateCcw} title={<span data-testid="purchase-returns-title">Retur ke Supplier (Nota Debit)</span>}
        help="Kembalikan barang ke pemasok. Sesudah disetujui terbit Nota Debit yang memotong tagihan pemasok." />
      <MetricRow testId="pret-stats" items={[
        { k: "all", label: "Total retur", value: counts.all ?? 0, icon: RotateCcw, hint: "semua status" },
        { k: "draft", label: "Draf", value: counts.draft ?? 0, icon: FileText },
        { k: "pending_approval", label: "Menunggu persetujuan", value: counts.pending_approval ?? 0, icon: Clock },
        { k: "approved", label: "Disetujui", value: counts.approved ?? 0, icon: CheckCircle },
      ].map(({ k, ...card }) => ({
        ...card, testId: `pret-stat-${k}`, active: k !== "all" && tab === k,
        onClick: () => setTab(k !== "all" && tab !== k ? k : "all"),
      }))} />
      <ListToolbar testId="pret-toolbar" count={`${paged.total ?? 0} retur`}
        actions={<Button jenis="utama" icon={Plus} testId="create-return-button" onClick={() => { setError(""); setPoGagal(null); setTertahan(false); setShowForm(!showForm); }}>Buat retur</Button>}>
        <SearchInput testId="pret-search" placeholder="Cari nomor, supplier, PO, atau nota debit" value={search}
          onChange={setSearch} />
        <LineFilter value={lineFilter} onChange={setLineFilter} storageKey="purchase-returns"
                    allowed={currentUser?.allowed_line_codes} testId="pret-line-filter" />
        <FilterSelect testId="pret-position-filter" ariaLabel="Posisi barang" value={posisi} onChange={setPosisi} options={PILIHAN_POSISI.beli} />
        <KNSelect data-testid="pret-status-filter" aria-label="Status"
          className="field w-auto"
          value={tab} onValueChange={(v) => setTab(v || "all")}
          options={TABS.map((t) => ({ value: t.key, label: `${t.key === "all" ? "Semua status" : t.label} (${counts[t.key]})` }))} />
      </ListToolbar>

      {/* Create form */}
      {/* FASE P4 — form retur beli menjadi POP-UP (dulu menyelip di atas daftar retur;
          pada layar 13" tabelnya terdorong keluar layar). Logika form tidak diubah. */}
      <FormModal
        open={showForm}
        onClose={() => setShowForm(false)}
        title="Buat retur ke supplier"
        subtitle="Pilih PO dan roll yang dikembalikan"
        icon={RotateCcw}
        size="lg"
        testId="purchase-return-form"
        onSubmit={handleSubmit}
        submitLabel="Buat retur"
        submitTestId="submit-return-button"
        error={error}
      >
        <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field label="Supplier" req>
                <KNSelect data-testid="return-supplier-select" value={form.supplier_id} onValueChange={(v) => { setPoGagal(null); setForm({ ...form, supplier_id: v, po_id: "" }); }} className="field" placeholder="Pilih supplier"
                  options={suppliers.filter((s) => s.status !== "inactive").map((s) => ({ value: s.id, label: `${s.code} · ${s.name}` }))} />
              </Field>
              <Field label="PO asalnya (opsional)">
                <KNSelect data-testid="return-po-select" value={form.po_id} onValueChange={onSelectPO} className="field" placeholder="Tanpa PO"
                  options={[{ value: "", label: "Tanpa PO" }, ...supplierPOs.map((p) => ({ value: p.id, label: `${p.po_number} · ${formatCurrency(p.total_amount)}` }))]} />
              </Field>
              <Field label="Gudang" req>
                <KNSelect data-testid="return-warehouse-select" value={form.warehouse_id} onValueChange={(v) => setForm({ ...form, warehouse_id: v })} className="field" placeholder="Pilih gudang"
                  options={warehouses.map((w) => ({ value: w.id, label: `${w.name} (${w.code})` }))} />
              </Field>
            </div>

            {/* Items */}
            <ErrorNotice message={pesanBarang} onRetry={cobaLagiBarang} testId="return-barang-error" />
            {/* HP: tiap barang = isian bertumpuk dengan labelnya sendiri; layar lebar = satu baris di bawah satu kepala kolom. */}
            <div className="border-y border-kn-divider">
              <div className="hidden gap-1.5 border-b border-kn-divider py-1.5 text-fs-12 text-kn-text-2 sm:grid sm:grid-cols-[1.6fr_84px_120px_1fr_100px_36px]">
                <span>Barang</span><span>Jumlah</span><span>Harga per satuan</span><span>Alasan</span><span>Kondisi</span><span />
              </div>
              {form.items.map((it, i) => {
                const picked = it.roll_ids?.length || 0;
                return (
                  <div key={i} className="border-b border-kn-divider py-3 last:border-0 sm:py-2" data-testid={`return-item-${i}`}>
                    <div className="grid grid-cols-2 gap-x-2 gap-y-2.5 sm:items-center sm:gap-1.5 sm:grid-cols-[1.6fr_84px_120px_1fr_100px_36px]">
                      <div className="col-span-2 min-w-0 sm:col-span-1"><LabelHp>Barang {i + 1}</LabelHp>
                        <ProductSelect compact triggerTestId={`return-item-product-${i}`} value={it.product_id} label="Pilih barang"
                          valueName={namaBarang(products.find((p) => p.id === it.product_id))} onSelect={(p) => updateItemProduct(i, p)} /></div>
                      <div className="min-w-0"><LabelHp>Jumlah</LabelHp>
                        <DecimalInput data-testid={`return-item-qty-${i}`} aria-label={`Jumlah barang ${i + 1}, dalam satuan stok`} value={it.quantity} onChange={(v) => updateItem(i, { quantity: v })}
                          disabled={picked > 0} title={picked > 0 ? "Jumlah dihitung dari roll yang dipilih" : "Dalam satuan stok"}
                          className={`field w-full ${picked > 0 ? "cursor-not-allowed opacity-70" : ""}`}
                          placeholder={products.find((p) => p.id === it.product_id)?.base_unit || "0"} /></div>
                      <div className="min-w-0"><LabelHp>Harga per satuan</LabelHp>
                        <MoneyInput testId={`return-item-price-${i}`} aria-label={`Harga per satuan barang ${i + 1}`} value={it.price} onChange={(v) => updateItem(i, { price: v, hargaDiketik: Number(v) > 0 })}
                          disabled={hargaTerkunci(it)} title={hargaTerkunci(it) ? "Harga otomatis dari tagihan, PO, atau roll asalnya" : form.po_id && it.hargaAsal ? "Ganti hanya bila pemasok menyetujui harga yang lebih rendah" : ""}
                          className={`field w-full ${hargaTerkunci(it) ? "cursor-not-allowed opacity-70" : ""}`} placeholder={lingkupGudang ? "otomatis" : "harga"} /></div>
                      <div className="min-w-0"><LabelHp>Alasan</LabelHp>
                        <KNSelect aria-label={`Alasan barang ${i + 1}`} value={it.reason} onValueChange={(v) => updateItem(i, { reason: v })} className="field w-full" options={ALASAN_RETUR_BELI} /></div>
                      <div className="min-w-0"><LabelHp>Kondisi</LabelHp>
                        {picked > 0 ? (
                          <span className="text-fs-12 text-kn-text-2">Diisi per roll</span>
                        ) : (
                          <KNSelect aria-label={`Kondisi barang ${i + 1}`} value={it.condition} onValueChange={(v) => updateItem(i, { condition: v })} className="field w-full"
                            options={[{ value: "damaged", label: "Rusak" }, { value: "ok", label: "Baik" }]} />
                        )}</div>
                      <div className="hidden sm:block"><IconButton icon={Trash2} label={`Hapus barang ${i + 1}`} className="text-kn-danger-text" onClick={() => hapusBarang(i)} /></div>
                    </div>

                    {it.product_id && !it.hargaDiketik && it.hargaNote && <p data-testid={`return-item-price-note-${i}`} className={`mt-1 text-fs-12 ${it.hargaAsal ? "text-kn-text-2" : "text-kn-warning-text"}`}>{it.hargaNote}</p>}
                    {/* Retur presisi: pilih roll/lot spesifik */}
                    <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1.5">
                      <Button kecil icon={Layers} testId={`return-pick-rolls-${i}`} disabled={!it.product_id} onClick={() => it.product_id && setRollPicker({ itemIndex: i })}>
                        {picked ? `${picked} roll dipilih` : "Pilih roll"}</Button>
                      {picked > 0 && <Button jenis="teks" kecil testId={`return-clear-rolls-${i}`} onClick={() => clearRolls(i)}>Kosongkan roll</Button>}
                      <div className="ml-auto sm:hidden"><Button jenis="teks" kecil onClick={() => hapusBarang(i)}>Hapus barang</Button></div>
                      {picked > 0 && (
                        <p className="w-full text-fs-12 text-kn-text-2">
                          {it.rolls.slice(0, 6).map((r, n) => (
                            <span key={r.roll_id} data-testid={`return-item-${i}-roll-${r.roll_id}`}>{n > 0 && ", "}
                              <span className="text-kn-text">{r.roll_no || r.roll_id}</span>{r.lot ? ` lot ${r.lot}` : ""} ({formatQty(r.qty_remaining)})
                            </span>
                          ))}
                          {it.rolls.length > 6 && ` dan ${it.rolls.length - 6} roll lagi`}
                        </p>
                      )}
                    </div>
                    {picked > 0 && (
                      <div className="mt-2">
                        <PickedRollClaims rolls={pickedRolls(it)} claims={it.claims || {}} testId={`return-item-${i}-claims`}
                          onChange={(claims) => updateItem(i, { claims })} />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
            <Button jenis="teks" icon={Plus} testId="return-add-item" onClick={() => setForm((f) => ({ ...f, items: [...f.items, blankItem] }))}>Tambah barang</Button>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {/* Audit UI 24 Okt (036) — alasan sudah dipilih PER BARIS; isian ini hanya ringkasan untuk supplier. */}
              <Field label="Ringkasan untuk supplier (opsional)">
                <input data-testid="return-reason-input" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} className="field" placeholder="Contoh: 4 roll cacat warna dari kiriman 12 Okt" />
              </Field>
              <Field label="Catatan">
                <input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="field" />
              </Field>
            </div>
            <label className="flex min-h-touch items-center gap-2 text-fs-13 text-kn-text sm:min-h-0">
              <input data-testid="return-submit-now" type="checkbox" checked={form.submit_now} onChange={(e) => setForm({ ...form, submit_now: e.target.checked })} />
              Langsung ajukan persetujuan. Bila tidak dicentang, disimpan sebagai draf.
            </label>
        </div>
      </FormModal>

      <ResponsiveTable stickyActions testId="pret-table" rows={filtered} loading={loading} error={paged.error} onRetry={paged.refresh} what="retur" onRowClick={setDetail} activeKey={detail?.id}
        rowTestId={(r) => `return-row-${r.id}`} filtered={!!(search.trim() || posisi || tab !== "all" || lineFilter)}
        onReset={() => { setSearch(""); setPosisi(""); setTab("all"); setLineFilter(""); }}
        empty={<EmptyState title="Belum ada retur ke supplier" text="Retur diajukan, lalu disetujui, dan Nota Debit terbit." testId="pret-empty" />}
        columns={[
          { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => <span className="font-semibold text-kn-action">{r.number}</span> },
          { key: "supplier", header: "Supplier", mobile: "title", lebar: 200, render: (r) => r.supplier_name || supName(r.supplier_id) },
          { key: "tanggal", header: "Tanggal", render: (r) => formatDate(r.created_at) },
          { key: "po", header: "PO dan isi", priority: 3, render: (r) => (<>
            <span className="block">{[r.po_number, r.origin_sales_return_number && `dari ${r.origin_sales_return_number}`].filter(Boolean).join(", ") || "Tanpa PO"}</span>
            <span className="block text-fs-12 text-kn-text-2">{`${r.items?.length || 0} barang${jumlahRoll(r) ? `, ${jumlahRoll(r)} roll` : ""}`}</span></>) },
          { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => (<>
            <span className={`block ${r.harga_belum_diisi ? "text-fs-12 text-kn-warning-text" : ""}`} data-testid={`pret-value-${r.id}`}>{nilaiRetur(r, lingkupGudang)}</span>
            {r.debit_note_number && <span className="block text-fs-12 text-kn-text-2">nota {r.debit_note_number}</span>}</>) },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusRetur r={r} /> },
          { key: "posisi", header: "Posisi", lebar: 240, className: "min-w-[180px]", mobileWrap: true, render: (r) => <PosisiSel posisi={r.posisi} testId={`pret-position-${r.id}`} /> },
        ]}
        actions={(r) => (<>
          {r.status === "draft" && <Button kecil icon={Send} testId={`return-submit-${r.id}`} onClick={() => act(r.id, "submit")}>Ajukan</Button>}
          {r.status === "draft" && canDelete && <IconButton kecil icon={Trash2} label="Hapus retur draf" className="text-kn-danger-text" testId={`return-delete-${r.id}`} onClick={() => setDeleteTarget(r)} />}
          {r.harga_belum_diisi && bolehIsiHarga && ["draft", "pending_approval"].includes(r.status) && <Button kecil testId={`return-fill-price-${r.id}`} onClick={() => setDetail(r)}>Isi harga</Button>}
          {r.status === "pending_approval" && canApprove && !r.harga_belum_diisi && <Button kecil testId={`return-approve-${r.id}`} onClick={() => act(r.id, "approve", { notes: "", ...dilihatRetur(r) }, r.supplier_flow)}>Setujui</Button>}
          {r.status === "pending_approval" && canReject && <Button kecil testId={`return-reject-${r.id}`} onClick={() => setRejectTarget(r)}>Tolak</Button>}
        </>)}
        footer={<PaginationBar
          page={paged.page} pageSize={paged.pageSize} total={paged.total}
          hasMore={paged.hasMore} loading={paged.loading}
          onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
          testId="pret-pager" label="retur"
          exportConfig={{ columns: CSV_COLUMNS, rows: filtered,
            fetchAll: paged.fetchAll, filename: "retur-beli" }}
          exportSpec={{ dataset: "purchase_returns", label: "retur-beli", search,
            screenFilter: posisi ? `posisi:${posisi}` : "",
            filters: [tab !== "all" && ["status", "eq", tab], lineFilter && ["line_codes", "eq", lineFilter]], sort: [{ key: "created_at", dir: "desc" }] }}
        />} />

      <ReturnDetailPanel
        ret={detail}
        supName={supName}
        currentUser={currentUser}
        canApprove={canApprove}
        canDelete={canDelete}
        canDecideRolls={canDecideRolls}
        bolehIsiHarga={bolehIsiHarga}
        bolehKirim={bolehKirim}
        onChanged={async () => {
          try { const r = await axios.get(`${API}/purchase-returns/${detail.id}`); setDetail(r.data); } catch { /* panel tetap */ }
          loadAll();
        }}
        onClose={() => { setDetail(null); setError(""); }} error={error} onDismissError={() => setError("")}
        onSubmit={(r) => act(r.id, "submit")}
        onApprove={(r) => act(r.id, "approve", { notes: "", ...dilihatRetur(r) }, r.supplier_flow)}
        onReject={(r) => { setDetail(null); setRejectTarget(r); }}
        onDelete={(r) => { setDetail(null); setDeleteTarget(r); }}
        onShip={setShipTarget}
        onSupplierAccept={(r, outcome, refundAccount, rejectedRolls, refundAccountId) => lifecycleAct(r, "accept", {
          outcome, refund_account_code: refundAccount || "", rejected_rolls: rejectedRolls || [], ...dilihatRetur(r),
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
        onConfirm={(reason) => tutupBilaBerhasil(() => act(rejectTarget.id, "reject", { notes: reason }), () => setRejectTarget(null))}
        onCancel={() => setRejectTarget(null)}
        testId="return-reject-modal"
      />

      <ConfirmModal
        open={!!deleteTarget}
        title={`Hapus ${deleteTarget?.number || "Retur"}`}
        message="Retur draf ini akan dihapus permanen. Tindakan tidak dapat dibatalkan."
        confirmLabel="Hapus Retur"
        danger
        onConfirm={() => tutupBilaBerhasil(() => handleDelete(deleteTarget.id), () => setDeleteTarget(null))}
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

/** Label isian per barang; di layar lebar labelnya ada di kepala kolom. */
function LabelHp({ children }) {
  return <div className="sm:hidden"><span className="field-label">{children}</span></div>;
}

function Field({ label, req, children }) {
  return (
    <div>
      <label className="field-label">{label} {req && <span className="req">*</span>}</label>
      {children}
    </div>
  );
}
