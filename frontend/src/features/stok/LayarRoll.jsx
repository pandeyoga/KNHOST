/**
 * LayarRoll (STOK-1) — daftar roll di Stok Barang, untuk mencari menurut nomor roll, warna, rak, atau keadaannya (dulu Operasi Gudang, bagian Roll).
 * Bawaannya roll yang dihitung di layar Stok (`scope=stok`), jadi jumlahnya sama dengan kartunya. Mencari nomor roll menemukan juga yang sudah keluar.
 */
import { useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import LineFilter from "../../components/LineFilter";   // FASE L
import ListToolbar from "../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import { PeggingModal } from "../../components/PeggingModal";
import { ROLL_CHECK_FILTERS } from "../../components/RollCheckChips";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import SavedViewsMenu from "../../components/SavedViewsMenu";   // FIX-8 (K-B4-12) — tampilan tersimpan
import SearchInput from "../../components/SearchInput";
import { can, ROLE_OPTIONS } from "../../config/roles";
import useFocusDoc from "../../hooks/useFocusDoc";
import { usePagedList } from "../../hooks/usePagedList";
import useSavedViews from "../../hooks/useSavedViews";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { entityOptions } from "../../utils/entityLabel";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import RollJourneyPopup from "../wms/RollJourneyPopup";
import RollGroupView from "../wms/inventory/RollGroupView";   // FIX-5 — roll dikelompokkan Produk › Lot › Lokasi
import RollsTable, { ROLL_KOLOM_TERSEMBUNYI, ROLL_OPTIONAL_COLUMNS } from "../wms/inventory/RollsTable";
import SaringanRoll, { useSaringanRoll } from "../wms/inventory/SaringanRoll";
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";   // DS-T9 — data seketika
import { KEADAAN_ROLL } from "./kartuStok";

const TAMPILAN_AWAL = { filters: {}, sort: null, columns: ROLL_KOLOM_TERSEMBUNYI, mode: "list" };
const SEMUA = "semua";   // juga yang sudah keluar, habis, atau di mitra
const PILIHAN_KEADAAN = [{ key: "", label: "Semua keadaan" }, ...KEADAAN_ROLL.map((k) => ({ key: k.key, label: k.label })), { key: SEMUA, label: "Juga yang sudah keluar" }];
const DIKENAL = new Set(PILIHAN_KEADAAN.map((k) => k.key));

// Kolom Unduh CSV mengikuti kolom RollsTable.
const KOLOM_CSV = [
  { key: "roll_no", header: "Roll No" }, { key: "sku", header: "SKU" }, { key: "product_name", header: "Produk" }, { key: "owner_entity_name", header: "Pemilik" },
  { key: "warehouse_name", header: "Gudang" }, { key: "warehouse_city", header: "Kota Gudang" }, { key: "bin_code", header: "Rak" }, { key: "lot", header: "Lot" },
  { key: "dye_lot", header: "Dye Lot" }, { key: "grade", header: "Grade" }, { key: "length_remaining", header: "Panjang Tersisa", type: "num" }, { key: "unit", header: "Satuan" },
  // FASE U — ukuran kedua roll dibaca dari `secondary_measures` (peta satuan → nilai), kg cadangannya `weight_kg`; sama dengan yang terlihat di tabel.
  { header: "Berat (kg)", type: "num", get: (r) => Number(r.secondary_measures?.kg ?? r.weight_kg) || null },
  { header: "Ukuran Kedua Lain", get: (r) => Object.entries(r.secondary_measures || {}).filter(([u, v]) => u !== "kg" && Number(v) > 0).map(([u, v]) => `${String(v).replace(".", ",")} ${u}`).join(" + ") },
  { header: "Keadaan", get: (r) => r.keadaan_label || r.status }, { key: "untuk", header: "Untuk" }, { key: "sebagian", header: "Sebagian dipesan" },
  { header: "Cacat", get: (r) => r.defects || [] },
];

function daftarPt() {
  try { return entityOptions(JSON.parse(localStorage.getItem("kn_entity_ctx") || "null")?.entities || [], { short: true }); } catch { return []; }
}

export default function LayarRoll({ warehouses = [], selectedEntity = "all", user, focusDoc = null, onClearFocus }) {
  // ADAPTASI (tinjauan akhir I2) — tautan Koreksi Data Roll (`focus_type` "inventory_roll") → Jejak Barang roll itu.
  const [rollFokus, setRollFokus] = useState("");
  useFocusDoc(focusDoc, "inventory_roll", (id) => { setRollFokus(id); }, onClearFocus);
  const [gudang, setGudang] = useState("all");
  const [lini, setLini] = useState("");   // FASE L — disaring di server
  const [cari, setCari] = useState("");
  const [cek, setCek] = useState("");     // UAT 24 Okt (P11.4) — belum dicek MD Quality / belum 4-point
  const [keadaan, setKeadaan] = useState("");
  const [rollPatok, setRollPatok] = useState(null);
  const [sibuk, setSibuk] = useState(null);
  const [galat, setGalat] = useState("");
  const saring = useSaringanRoll({ warehouseId: gudang === "all" ? "" : gudang });   // G3-A
  // FIX-5 — "Dikelompokkan per barang" atau daftar; pilihannya diingat per peramban.
  const [rupa, setRupa] = useState(() => { try { return window.localStorage.getItem("kn.inventory.rollView") || "list"; } catch { return "list"; } });
  const pilihRupa = (v) => { setRupa(v); try { window.localStorage.setItem("kn.inventory.rollView", v); } catch { /* penyimpanan ditolak — abaikan */ } };
  useViewPreset("stock-rolls", (p) => {
    if (p.keadaan !== undefined && DIKENAL.has(p.keadaan)) { setKeadaan(p.keadaan); setRupa("list"); }
    if (p.cari !== undefined) setCari(p.cari || "");
  });
  // FIX-8 (K-B4-12) — tampilan tersimpan di server. Cakupan PT dan gudang di bilah atas tidak ikut (FIX-1).
  const [sembunyi, setSembunyi] = useState(ROLL_KOLOM_TERSEMBUNYI);
  const tampilan = useSavedViews("wms.inventory_rolls", {
    state: { filters: { warehouse_id: gudang === "all" ? "" : gudang, line: lini, check: cek, keadaan, ...saring.nilai }, sort: null, columns: sembunyi, mode: rupa }, base: TAMPILAN_AWAL,
    apply: (st) => {
      const wh = st.filters.warehouse_id;
      // Gudang di luar daftar gudang pengguna (tampilan bersama dari lokasi lain) diabaikan: tidak memperluas cakupan.
      setGudang(wh && warehouses.some((w) => w.id === wh) ? wh : "all");
      setLini(st.filters.line || ""); setCek(st.filters.check || "");
      setKeadaan(st.filters.peg_only ? "disisihkan" : DIKENAL.has(st.filters.keadaan) ? st.filters.keadaan : "");   // tampilan lama "Hanya yang dipatok"
      saring.ubah(Object.fromEntries(Object.keys(saring.nilai).map((k) => [k, st.filters[k] || ""])));
      setSembunyi(st.columns || []); if (st.mode) pilihRupa(st.mode);
    },
  });
  const perms = user?.permissions || {};
  // FASE E-8 (E8.2) — menyisihkan = keputusan pemenuhan: satu izin dipakai layar dan server. PP-06 (PG-958): jendelanya memilih pelanggan.
  const bolehPatok = can(perms, "inventory", "pegging") && can(perms, "customer", "view");
  const seluruhnya = keadaan === SEMUA || (Boolean(cari.trim()) && !keadaan);
  const params = useMemo(() => ({
    location_view: 1, ...(selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {}), ...(gudang !== "all" ? { warehouse_id: gudang } : {}),
    ...(lini ? { line: lini } : {}), ...(cek ? { check: cek } : {}), ...(seluruhnya ? {} : { scope: "stok" }), ...(keadaan && keadaan !== SEMUA ? { keadaan } : {}), ...saring.param,
  }), [selectedEntity, gudang, lini, cek, keadaan, seluruhnya, saring.param]);
  const daftar = usePagedList("/inventory/rolls", { pageSize: 20, params, search: cari, live: LIVE_TOPICS_WMS.stock, liveAnyEntity: true, enabled: rupa === "list" });
  const kosongkan = () => { setGudang("all"); setLini(""); setCek(""); setCari(""); setKeadaan(""); saring.kosongkan(); };

  // Galatnya sengaja dilempar ke jendelanya (PeggingModal yang menampilkannya).
  const patok = async (customerId, note) => {
    if (!rollPatok) return;
    await axios.post(`${API}/inventory/rolls/${rollPatok.id}/earmark`, { ref_type: "customer", ref_id: customerId, note });
    setRollPatok(null);
    daftar.refresh();
  };
  const lepasPatokan = async (roll) => {
    setSibuk(roll.id);
    try {
      await axios.delete(`${API}/inventory/rolls/${roll.id}/earmark`);
      daftar.refresh();
      setGalat("");
      notifySuccess("Patokan dilepas", `Roll ${roll.roll_no || "ini"} kembali tersedia untuk semua pesanan.`);
    } catch (e) { setGalat(apiErrorText(e, "Patokan roll ini belum bisa dilepas.")); } finally { setSibuk(null); }
  };
  const disaring = gudang !== "all" || Boolean(lini || cek || keadaan || cari.trim()) || saring.aktif;
  return (
    <div data-testid="layar-roll" className="flex flex-col gap-3">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="roll-galat" />
      <ListToolbar testId="roll-bilah" count={rupa === "list" ? <span data-testid="roll-check-total">{daftar.loading && !daftar.total ? "Memuat…" : `${formatQty(daftar.total || 0)} roll`}</span> : ""}
        actions={(
          <>
            <HelpTip testId="roll-bantuan" text="Pemesanan mengunci roll, bukan angka total. Roll yang disisihkan untuk satu toko tidak ikut dibagikan ke toko lain." />
            <SavedViewsMenu sv={tampilan} testId="roll-views" columns={rupa === "list" ? ROLL_OPTIONAL_COLUMNS : []} hidden={sembunyi} onColumnsChange={setSembunyi} shareRoles={ROLE_OPTIONS} shareEntities={daftarPt()} />
          </>
        )}>
        <SearchInput testId="roll-cari" value={cari} onChange={setCari} placeholder="Cari nomor roll, barang, atau lot" />
        <SaringanGudang testId="roll-gudang" ariaLabel="Saring gudang" kosong="all" value={gudang} onChange={setGudang} warehouses={warehouses} />
        <SaringanPt />
        {rupa === "list" && <FilterSelect testId="roll-keadaan" ariaLabel="Keadaan roll" value={keadaan} onChange={setKeadaan} options={PILIHAN_KEADAAN} />}
        <LineFilter value={lini} onChange={setLini} storageKey="inventory-rolls" allowed={user?.allowed_line_codes} testId="rolls-line-filter" />
        <KNSelect data-testid="roll-check-filter" aria-label="Status cek" className="field w-auto" value={cek} onValueChange={setCek} options={ROLL_CHECK_FILTERS} placeholder="Semua status cek" />
        <SaringanRoll saring={saring} testId="roll-saring" />
        <FilterSelect testId="roll-tampilan" ariaLabel="Tampilan roll" value={rupa} onChange={pilihRupa}
          options={[{ key: "list", label: "Daftar roll" }, { key: "group", label: "Dikelompokkan per barang" }]} />
      </ListToolbar>

      {rupa === "group" ? <RollGroupView params={params} search={cari} /> : (
        <RollsTable loading={daftar.loading} rolls={daftar.items} hidden={sembunyi} error={daftar.error || null} onRetry={() => daftar.refresh()} filtered={disaring} onReset={kosongkan}
          canPeg={bolehPatok} onPeg={setRollPatok} onUnpeg={lepasPatokan} busyRollId={sibuk} freshIds={daftar.freshIds} onChanged={() => daftar.refresh()}
          footer={(
            <PaginationBar testId="rolls-pager" label="roll" {...propHalaman(daftar)} onFirst={() => daftar.setPage(1)} onLast={() => daftar.setPage(daftar.totalPages)}
              exportConfig={{ columns: KOLOM_CSV, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "roll-persediaan" }}
              exportSpec={{ dataset: "inventory_rolls", label: "roll-persediaan", locationView: true, search: cari,
                filters: [gudang !== "all" && ["warehouse_id", "eq", gudang], lini && ["line_code", "eq", lini]],
                unsupported: cek || keadaan || saring.aktif ? "Saringan keadaan, warna, grade, status, rak, dan status cek belum bisa diikuti berkas Excel. Kosongkan saringan itu atau pakai CSV." : "" }} />
          )} />
      )}
      {rollFokus && <RollJourneyPopup rollId={rollFokus} onClose={() => setRollFokus("")} />}
      {rollPatok && <PeggingModal roll={rollPatok} onCancel={() => setRollPatok(null)} onConfirm={patok} />}
    </div>
  );
}
