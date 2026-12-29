/**
 * Barang Keluar — pekerjaan gudang penyimpanan: mengambil roll menurut picking list, lalu membawanya ke Transit. Satu picking list = satu gudang
 * untuk satu kiriman pesanan. Yang memegang beberapa gudang melihatnya terpisah per gudang, disaring pemilih gudang yang sama dengan layar lain.
 * Surat jalan dan pengiriman tidak dibuat di sini, melainkan di Pengiriman.
 */
import { useEffect, useMemo, useState } from "react";
import { MousePointerClick } from "lucide-react";
import Button from "../../../components/Button";
import DaftarRincian from "../../../components/DaftarRincian";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import ExportMenu from "../../../components/ExportMenu";
import FilterSelect from "../../../components/FilterSelect";
import HelpTip from "../../../components/HelpTip";
import { formatDateId } from "../../../components/KNDatePicker";
import { BilahMaju } from "../../../components/Kotak";
import ListToolbar from "../../../components/ListToolbar";
import PageTabs from "../../../components/PageTabs";
import SaringanGudang from "../../../components/SaringanGudang";
import SaringanPt from "../../../components/SaringanPt";
import SavedViewsMenu from "../../../components/SavedViewsMenu";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { ROLE_OPTIONS } from "../../../config/roles";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";
import useSavedViews from "../../../hooks/useSavedViews";
import useViewPreset from "../../../hooks/useViewPreset";
import { useMuat, useTunda } from "../../mobile/bersama/bagian";
import SaringanKerja, { useSaringanKerja } from "../SaringanKerja";
import DaftarBawaan, { useBawaan } from "../alur/Bawaan";
import { TOPIK_PL, barisPl, kunciPl, nadaPl, sudahRoll } from "../alur/alurKirim";
import PickingListRinci from "./PickingListRinci";
import { PitaBelumTurun } from "./TahanKirim";

const BANTUAN = "Pilih satu picking list, ambil rollnya di rak, dan pindai. Sesudah itu tekan Bawa ke Transit sebelum barangnya lewat gerbang. Di Soreang dan Jakarta barangnya langsung tampil di Pengiriman.";
const STATUS = [["", "Semua keadaan"], ["belum_diambil", "Belum diambil"], ["diambil", "Siap dibawa atau dimuat"]];
const SEKALI = 40;
const BAWAAN_TAMPILAN = { filters: {}, sort: null, columns: [], mode: "" };

/** Satu picking list di daftar kiri. */
function BarisPl({ p, aktif, segar, onPilih }) {
  const sudah = sudahRoll(p.roll);
  return (
    <button type="button" aria-current={aktif || undefined} onClick={onPilih} data-testid={`pl-${p.warehouse_id}-${p.order_id}${p.kiriman_ke ? `-${p.kiriman_ke}` : ""}`}
      className={`kn-baris-peta !block !py-2.5 ${aktif ? "row-focus" : ""} ${segar}`}>
      <span className="flex items-start justify-between gap-2"><b className="min-w-0 break-words text-fs-14">{p.customer_name || p.order_number}</b><StatusBadge tone={nadaPl(p)} label={p.terhenti ? "Menunggu keputusan" : p.tahan ? "Ditahan" : p.status_label} /></span>
      <span className="block text-fs-13 text-kn-text-2">{[p.order_number, p.kiriman_ke ? `kiriman ${p.kiriman_ke}` : "", p.entity_name].filter(Boolean).join(", ")}</span>
      <span className={`block text-fs-13 ${p.terlambat ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}`}>{[p.tanggal ? `${p.cara === "ambil" ? "Diambil" : "Kirim"} ${formatDateId(p.tanggal, "EEE, d MMM")}` : "Tanggal belum ditentukan", p.terlambat && "terlambat", p.cara === "ambil" ? "ambil sendiri" : p.kurir].filter(Boolean).join(", ")}</span>
      {p.tahan?.kalimat && <span className="line-clamp-2 text-fs-13 text-kn-danger-text" title={p.tahan.kalimat}>{p.tahan.kalimat}</span>}
      {p.menunggu_potong ? <span className="block text-fs-13 text-kn-warning-text">Menunggu dipotong</span> : (
        <span className="mt-1.5 flex items-center gap-3"><BilahMaju jalan persen={p.roll.total ? (sudah / p.roll.total) * 100 : 0} className="h-1.5 flex-1" /><span className="shrink-0 text-fs-13 tabular-nums">{sudah} dari {p.roll.total} roll</span></span>)}
    </button>
  );
}

/** Kelompok satu gudang. Tidak pernah dicampur dengan gudang lain. */
function KelompokGudang({ g, pilih, segar, onPilih }) {
  const [tampil, setTampil] = useState(SEKALI);
  return (
    <section className="section-card !overflow-clip" data-testid={`pl-gudang-${g.warehouse_id}`} aria-label={g.gudang}>
      <div className="section-head"><h2 className="min-w-0">{g.gudang}{g.jalur?.cara === "transit" && <span className="block text-fs-12 font-normal text-kn-text-2">Dibawa ke {gudangDekat(g.jalur.transit_nama, g.gudang)}</span>}</h2><span className="shrink-0 text-fs-13 font-normal text-kn-text-2">{g.picking_list.length} picking list</span></div>
      {g.picking_list.slice(0, tampil).map((p) => <BarisPl key={kunciPl(p)} p={p} aktif={kunciPl(p) === pilih} segar={segar(kunciPl(p))} onPilih={() => onPilih(p)} />)}
      {g.picking_list.length > tampil && <div className="p-2 text-center"><Button jenis="teks" kecil onClick={() => setTampil((n) => n + SEKALI)}>Tampilkan lagi, masih ada {g.picking_list.length - tampil}</Button></div>}
    </section>
  );
}

export default function BarangKeluar({ user, focusTaskId = "", onFocusConsumed }) {
  const [tab, setTab] = useState("ambil");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [gudang, setGudang] = useState("");
  const [pilih, setPilih] = useState(null);
  const kerja = useSaringanKerja("keluar", { warehouseId: gudang });
  const cari = useTunda(q.trim());
  const selesai = tab === "selesai";
  const params = useMemo(() => Object.fromEntries(Object.entries({ status: selesai ? "selesai" : status, cari, gudang, ...(selesai ? {} : kerja.param) }).filter(([, v]) => v)), [selesai, status, cari, gudang, kerja.param]);
  const daftar = useMuat("/picking-list", { params, topik: TOPIK_PL, saring: barisPl });
  const bawaan = useBawaan("keluar", { cari: tab === "bawaan" ? cari : "", gudang });
  // Yang rollnya sudah dibawa semua pindah ke tab Dibawa ke Transit.
  const kelompok = useMemo(() => (daftar.data?.gudang || []).map((g) => ({ ...g, picking_list: g.picking_list.filter((p) => p.status !== "dibawa") })), [daftar.data]);
  const semua = kelompok.flatMap((g) => g.picking_list);
  const jumlah = semua.length;
  useViewPreset("wms-outbound", (p) => { if (p.tab) setTab(p.tab); if (p.cari !== undefined) setQ(p.cari); });
  // Tautan dari meja dan notifikasi membawa nomor tugasnya; yang dibuka picking list tempat tugas itu berada.
  useEffect(() => {
    if (!focusTaskId || !daftar.data) return;
    const p = semua.find((x) => (x.task_ids || []).includes(focusTaskId));
    if (p) { setTab("ambil"); setPilih(p); }
    onFocusConsumed?.();
  }, [focusTaskId, daftar.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const tampilan = useSavedViews("wms.outbound_tasks", { state: { filters: { status, warehouse_id: gudang, ...kerja.nilai }, sort: null, columns: [], mode: "" }, base: BAWAAN_TAMPILAN,
    apply: (st) => { setStatus(STATUS.some(([k]) => k === st.filters.status) ? st.filters.status : ""); setGudang(st.filters.warehouse_id || ""); kerja.ubah(Object.fromEntries(Object.keys(kerja.nilai).map((k) => [k, st.filters[k] || ""]))); } });
  const kunci = kunciPl(pilih);
  const kini = semua.find((p) => kunciPl(p) === kunci) || pilih;
  const saring = Boolean(cari || status || gudang || kerja.aktif);
  const kosongkan = () => { setQ(""); setStatus(""); setGudang(""); kerja.kosongkan(); };
  const pindah = (k) => { setTab(k); setPilih(null); setStatus(""); };
  const segar = () => { daftar.muat({ quiet: true }); bawaan.muat.muat({ quiet: true }); };
  const opsiGudang = kelompok.map((g) => ({ value: g.warehouse_id, label: g.gudang }));
  const bilah = (
    <ListToolbar testId="pl-bilah" count={tab === "bawaan" ? `${bawaan.baris.length} bawaan, ${bawaan.roll} roll di jalan` : daftar.data ? `${jumlah} picking list` : ""} actions={<>
      <HelpTip testId="pl-bantuan" text={BANTUAN} />
      {tab === "ambil" && <><SavedViewsMenu sv={tampilan} testId="pl-tampilan" shareRoles={ROLE_OPTIONS} />
        <ExportMenu dataset="wms_tasks" label="tugas-barang-keluar" scope="work" testId="pl-unduh" search={q} unsupported={kerja.aktif || status ? "Saringan keadaan, tanggal kirim, kota, dan pengantar belum diikuti berkas Excel. Kosongkan dulu saringan itu." : ""}
          filters={[["flow_type", "eq", "outbound"], ["status", "in", ["scheduled", "created", "pending", "picking", "packing", "staging", "partially_shipped", "escalated"]], gudang && ["warehouse_id", "eq", gudang]]} sort={[{ key: "created_at", dir: "desc" }]} /></>}</>}>
      <SearchInput testId="pl-cari" value={q} onChange={setQ} placeholder="Cari pesanan, pelanggan, atau barang" />
      <SaringanPt />
      {tab === "ambil" && <FilterSelect testId="pl-status" ariaLabel="Keadaan" value={status} onChange={(v) => setStatus(v || "")} options={STATUS.map(([key, label]) => ({ key, label }))} />}
      <SaringanGudang testId="pl-gudang" value={gudang} onChange={setGudang} options={opsiGudang} />
      {tab === "ambil" && <SaringanKerja kerja={kerja} testId="pl-kerja" />}
    </ListToolbar>);
  return (
    <div className="grid gap-3" data-testid="barang-keluar">
      <PageTabs testId="pl-tab" value={tab} onChange={pindah} ariaLabel="Tab barang keluar" tabs={[
        { key: "ambil", label: "Picking list", count: tab === "ambil" && !saring ? jumlah : undefined }, { key: "bawaan", label: "Dibawa ke Transit", count: bawaan.baris.length }, { key: "selesai", label: "Selesai" }]} />
      {tab === "bawaan" ? <>{bilah}<DaftarBawaan bawaan={bawaan} onBerubah={() => daftar.muat({ quiet: true })} saring={saring} onReset={kosongkan} /></> : (
        <>
          {bilah}
          {tab === "ambil" && <PitaBelumTurun warehouseId={gudang} cari={q} />}
          <DaftarRincian testId="pl-layar" ramping buka={Boolean(pilih)} onTutup={() => setPilih(null)} judul={kini?.order_number || ""} labelKembali="Semua picking list"
            daftar={daftar.memuat || (daftar.galat && !daftar.data) || !jumlah ? (
              <section className="section-card p-3.5"><EmptyState kind={listStateKind({ loading: daftar.memuat, error: daftar.data ? null : daftar.galat, filtered: saring })} what="picking list" error={daftar.galat} onRetry={() => daftar.muat()} onReset={kosongkan}
                {...(!daftar.memuat && !daftar.galat && !saring ? { title: selesai ? "Belum ada picking list yang selesai." : "Tidak ada barang yang perlu diambil." } : {})} testId="pl-kosong" /></section>
            ) : <div className="grid gap-3">{kelompok.filter((g) => g.picking_list.length).map((g) => <KelompokGudang key={g.warehouse_id} g={g} pilih={kunci} segar={daftar.segar} onPilih={setPilih} />)}</div>}
            rincian={kini ? <PickingListRinci key={kunci} baris={kini} user={user} onBerubah={segar} onLihatBawaan={() => pindah("bawaan")} />
              : <div className="p-3.5"><EmptyState compact icon={MousePointerClick} title="Pilih picking list di sebelah kiri." testId="pl-belum-pilih" /></div>} />
        </>)}
    </div>
  );
}
