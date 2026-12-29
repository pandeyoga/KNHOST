/**
 * LayarStok (STOK-1, W10) — satu layar Stok: tujuh kartu, lalu satu baris per barang. Tekan kartu = menyaring daftarnya; tekan barang = rollnya
 * (`JendelaStok`). Semua angka dari `GET /inventory/status-board` (`backend/services/papan_stok.py`); layar tidak menjumlah stok.
 * Gudang dan PT mengikuti pilihan di bilah atas; orang gudang melihat gudang tugasnya, sales melihat kotanya.
 */
import { useEffect, useRef, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import LencanaStok from "../../components/LencanaStok";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringanPt from "../../components/SaringanPt";
import SearchInput from "../../components/SearchInput";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import useIsMobile from "../../hooks/useIsMobile";
import { usePagedList } from "../../hooks/usePagedList";
import { useRingkas } from "../../hooks/useRingkas";
import useViewPreset from "../../hooks/useViewPreset";
import { useLive } from "../../hooks/useLive";
import { notifySuccess } from "../../utils/feedback";
import { formatCurrency, formatQty } from "../../utils/formatters";
import InternalRequestCreateModal from "../internal_requests/InternalRequestCreateModal";
import { LIVE_TOPICS_WMS } from "../wms/liveWmsTopics";
import JendelaStok from "./JendelaStok";
import KartuStok from "./KartuStok";
import { banyakPanjang, banyakRoll, barangDariRoll, berisi, BELUM_BISA, janjiDulu, kakiSiap, KARTU } from "./kartuStok";
import StokHp from "./StokHp";

const RUMUS = "Siap dijanjikan = Tersedia + Di jalan yang belum dipesan + Akan datang dalam batas hari − pesanan yang menunggu. "
  + "Tiap roll hanya dihitung di satu kartu. Roll yang sebagian dipesan untuk dipotong dihitung di Tersedia selama masih ada sisanya.";
const RUMUS_PENDEK = "Tekan satu barang untuk melihat rollnya. Tekan satu kartu untuk menyaring daftarnya.";

/** Saringan selain kartu. `gudang` = hanya di menu gudang, `lain` = hanya di luar menu gudang. */
const SARINGAN = [
  { key: "ada", label: "Ada di gudang atau akan datang", gudang: true },
  { key: "", label: "Semua barang" },
  ...KARTU.map((k) => ({ key: k.key, label: k.label, kartu: true })),
  { key: "belum_bisa", label: BELUM_BISA.label, kartu: true },
  { key: "menipis", label: "Menipis" },
  { key: "empty", label: "Habis" },
  { key: "empty_global", label: "Habis di semua PT" },
  { key: "short", label: "Ditunggu pesanan" },
  { key: "interco", label: "Ada di PT lain", lain: true },
];

function Sel({ isi, satuan, tebal = false, kaki = null, testId }) {
  if (!berisi(isi) && ![kaki].flat().filter(Boolean).length) return <span className="text-kn-text-2" data-testid={testId}>0</span>;
  const roll = banyakRoll(isi);
  return (
    <span className="inline-block" data-testid={testId}>
      <span className={tebal ? "font-semibold" : ""}>{roll || banyakPanjang(isi, satuan)}</span>
      {roll && <span className="block text-fs-12 text-kn-text-2">{banyakPanjang(isi, satuan)}</span>}
      {[kaki].flat().filter(Boolean).map((k) => <span key={k} className="block whitespace-normal text-fs-12 text-kn-warning-text">{k}</span>)}
    </span>
  );
}

function kolomStok(janjiDepan) {
  const janji = { key: "siap", header: "Siap dijanjikan", align: "right", mobile: janjiDepan ? "amount" : "field", priority: 1, tetap: true, render: (r) => (
    <span className={r.siap.qty < 0 ? "text-kn-danger-text" : ""}>
      <Sel isi={r.siap} satuan={r.unit} tebal testId={`stok-siap-${r.product_id}`}
        kaki={kakiSiap(r.siap, r.unit)} />
    </span>) };
  const kartu = KARTU.map((k, i) => ({ key: k.key, header: k.label, align: "right", mobile: k.key === "tersedia" && !janjiDepan ? "amount" : "field", priority: i + 2, tetap: k.key === "tersedia",
    render: (r) => <Sel isi={r.kartu[k.key]} satuan={r.unit} tebal={k.key === "tersedia"} testId={`stok-${k.key}-${r.product_id}`}
      kaki={k.key === "tersedia" && !berisi(r.kartu.tersedia) && r.other_entities_available > 0 ? `${formatQty(r.other_entities_available)} ${r.unit} di PT lain` : null} /> }));
  return [
    { key: "product_name", header: "Barang", mobile: "title", lebar: 250, render: (r) => (
      <span className="inline-block max-w-full">
        <span className="flex items-center gap-1.5"><b className="truncate" title={r.product_name}>{r.product_name}</b>{["habis", "rendah"].includes(r.state) && <LencanaStok keadaan={r.state} testId="stok-lencana" />}</span>
        <span className="block truncate text-fs-12 text-kn-text-2">{[r.sku, r.versi > 1 && `${r.versi} versi warna`].filter(Boolean).join(", ")}</span>
      </span>) },
    ...(janjiDepan ? [janji, ...kartu] : [...kartu, janji]),
  ];
}

function NilaiStok({ nilai, onTanpaHarga }) {
  return (
    <p className="text-fs-13 text-kn-text-2" data-testid="stok-nilai">
      Nilai di gudang <b className="text-fs-20 tabular-nums text-kn-text" data-testid="stok-nilai-gudang">{formatCurrency(nilai.di_gudang)}</b>
      <span className="ml-4">Di jalan dan Transit <b className="tabular-nums text-kn-text">{formatCurrency(nilai.di_jalan)}</b></span>
      <span className="ml-4">Harganya belum diisi {onTanpaHarga && nilai.tanpa_harga > 0
        ? <button type="button" className="font-semibold text-kn-action underline" onClick={onTanpaHarga} data-testid="stok-nilai-kosong">{formatQty(nilai.tanpa_harga)} roll</button>
        : <b className="text-kn-text" data-testid="stok-nilai-kosong">{formatQty(nilai.tanpa_harga)} roll</b>}</span>
    </p>
  );
}

const jumlahSisa = (r, k) => Math.round(Object.values(r.sisa || {}).reduce((n, s) => n + (Number(s[k]) || 0), 0) * 100) / 100;
/** Unduhan = baris yang sama dengan tabelnya, mengikuti kartu dan pencarian yang sedang dipakai. Rincian per gudang ada di Pusat Export, Saldo Stok per Gudang. */
export const KOLOM_UNDUH = [
  { key: "sku", header: "Kode" }, { key: "product_name", header: "Barang" }, { key: "unit", header: "Satuan" },
  ...KARTU.flatMap((k) => [{ header: `${k.label} (roll)`, type: "num", get: (r) => r.kartu[k.key].rolls ?? "" }, { header: k.label, type: "num", get: (r) => r.kartu[k.key].qty }]),
  { header: "Belum bisa dipakai (roll)", type: "num", get: (r) => jumlahSisa(r, "rolls") }, { header: "Belum bisa dipakai", type: "num", get: (r) => jumlahSisa(r, "qty") },
  { header: "Ada di gudang (roll)", type: "num", get: (r) => r.di_gudang.rolls }, { header: "Ada di gudang", type: "num", get: (r) => r.di_gudang.qty },
  { header: "Siap dijanjikan (roll)", type: "num", get: (r) => r.siap.rolls ?? "" }, { header: "Siap dijanjikan", type: "num", get: (r) => r.siap.qty },
  { header: "Ditunggu pesanan", type: "num", get: (r) => r.siap.menunggu.qty },
  { header: "Ditunggu pesanan, gudangnya belum ditentukan", type: "num", get: (r) => r.siap.tanpa_gudang?.menunggu.qty || 0 },
];

/** Di HP isinya layar Stok HP yang sama dengan aplikasi gudang dan sales; tombol pesannya membuka Kasir dengan barang itu sudah dicari. */
export default function LayarStok(props) {
  const { pesanLagi } = useAppNav();
  const pesan = pesanLagi && can(props.currentUser?.permissions || {}, "order", "create") ? (barang) => pesanLagi(null, barang) : undefined;
  return useIsMobile() ? <StokHp user={props.currentUser} selectedEntity={props.selectedEntity} onPesan={pesan} /> : <LayarStokLebar {...props} />;
}

function LayarStokLebar({ currentUser, selectedEntity = "all" }) {
  const { menuGudang, lingkupGudang } = useEntityScope() || {};
  const { go, canOpen } = useAppNav();
  const diGudang = Boolean(menuGudang || lingkupGudang);
  const bawaan = diGudang ? "ada" : "";
  const [cari, setCari] = useState("");
  const [saring, setSaring] = useState(bawaan);
  const [terbuka, setTerbuka] = useState(null);
  const [minta, setMinta] = useState(null);
  // Tautan lama (Stok per Keadaan, Saldo Stok, kabar stok menipis, kartu Beranda) mendarat di sini beserta saringannya.
  useViewPreset("inventory-board", (p) => {
    if (p.saring !== undefined && SARINGAN.some((s) => s.key === p.saring)) setSaring(p.saring);
    if (p.cari !== undefined) setCari(p.cari || "");
  });
  const perms = currentUser?.permissions || {};
  const pt = selectedEntity && selectedEntity !== "all" ? { owner_entity_id: selectedEntity } : {};
  const bolehMinta = can(perms, "internal_request", "create") && Boolean(pt.owner_entity_id);
  // Yang membeli barang menjawab "perlu pesan lagi?", jadi Siap dijanjikan di depan (gambar `d`).
  const janji = janjiDulu(perms, can);
  const daftar = usePagedList("/inventory/status-board", { pageSize: 25, search: cari, params: { ...pt, ...(saring ? { tab: saring } : {}) }, live: LIVE_TOPICS_WMS.stock, liveAnyEntity: true });
  // Nomor roll yang lengkap (diketik atau dipindai) langsung membuka barangnya; sekali untuk tiap nomor, jadi jendela yang ditutup tidak terbuka lagi.
  const dariRoll = useRef("");
  const barisRoll = barangDariRoll(daftar.raw, cari);
  useEffect(() => {
    if (!cari.trim()) dariRoll.current = "";
    if (!barisRoll || dariRoll.current === barisRoll.cariRoll) return;
    dariRoll.current = barisRoll.cariRoll;
    setTerbuka(barisRoll);
  }, [barisRoll?.cariRoll, cari]);   // eslint-disable-line react-hooks/exhaustive-deps
  const semua = useRingkas("/inventory/status-board", pt, "Jumlah di kartu tidak bisa dimuat.");
  useLive(LIVE_TOPICS_WMS.stock, () => semua.muat(), { anyEntity: true, minIntervalMs: 60000 });
  const jumlah = semua.ringkas;
  const pilihan = SARINGAN.filter((s) => (diGudang ? !s.lain : !s.gudang)).map((s) => ({ key: s.key, label: s.label, count: jumlah ? jumlah.tab?.[s.key] || 0 : undefined }));
  return (
    <div data-testid="layar-stok" className="space-y-3">
      <ErrorNotice message={semua.galat} onRetry={() => semua.muat(true)} onDismiss={semua.tutupGalat} testId="stok-ringkas-galat" />
      {jumlah?.nilai && <NilaiStok nilai={jumlah.nilai} onTanpaHarga={canOpen("stock-cost") ? () => go("stock-cost") : null} />}
      <KartuStok testId="stok-kartu" data={jumlah} aktif={saring} onPilih={(k) => setSaring(k || bawaan)}
        onSisa={canOpen("stock-rolls") ? () => go("stock-rolls", { preset: { keadaan: "belum_bisa" } }) : () => setSaring("belum_bisa")} />

      <ListToolbar testId="stok-bilah" count={daftar.loading && !daftar.total ? "Memuat…" : `${formatQty(daftar.total || 0)} barang`}
        actions={<HelpTip testId="stok-rumus" text={RUMUS} />}>
        <SearchInput value={cari} onChange={setCari} testId="stok-cari" placeholder="Cari barang, kode, atau nomor roll" />
        <SaringanPt />
        <FilterSelect testId="stok-saring" ariaLabel="Keadaan stok" value={saring} onChange={setSaring} options={pilihan} />
      </ListToolbar>

      <ResponsiveTable testId="stok-tabel" columns={kolomStok(janji)} rows={daftar.items} rowKey="product_id" what="barang" cardFields={4} kolomPemilik={false}
        rowTestId={(r) => `stok-baris-${r.product_id}`} loading={daftar.loading} error={daftar.error || null} onRetry={daftar.refresh}
        filtered={Boolean(cari.trim() || saring !== bawaan)} onReset={() => { setCari(""); setSaring(bawaan); }}
        empty={diGudang ? "Belum ada barang di gudang ini." : "Belum ada barang."} onRowClick={setTerbuka} activeKey={terbuka?.product_id}
        footer={<PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="barang" testId="stok-halaman"
          exportSpec={{ tabel: true }} exportConfig={{ columns: KOLOM_UNDUH, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "stok" }} />} />
      <p className="text-fs-12 text-kn-text-2">{RUMUS_PENDEK}</p>

      {terbuka && <JendelaStok barang={terbuka} entityId={selectedEntity} onClose={() => setTerbuka(null)}
        onMinta={bolehMinta ? (x) => { setTerbuka(null); setMinta(x); } : undefined} />}
      <InternalRequestCreateModal open={Boolean(minta)} prefillProductId={minta?.product_id || ""} prefillQty={minta?.qty || ""} onClose={() => setMinta(null)}
        onCreated={(doc) => { setMinta(null); notifySuccess(`${doc.number} diajukan`, "Menunggu ditindak. Lihat di Penjualan, Permintaan Internal."); }} />
    </div>
  );
}
