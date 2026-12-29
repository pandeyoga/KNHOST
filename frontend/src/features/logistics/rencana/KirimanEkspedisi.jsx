/**
 * Kiriman lewat ekspedisi — semua surat jalan yang sedang dibawa kurir, di satu daftar: nomor resi diisi beberapa sekaligus, yang sudah tiba dicentang
 * lalu ditandai sampai bersama. Yang menunggu lebih lama dari batasnya (Pusat Pengaturan, per PT) diberi tanda dan diingatkan lewat lonceng.
 *
 *   <EkspedisiMenunggu onBukaPengiriman={…} segarKunci={n} />   baris ringkas di atas daftar pengiriman; hilang bila tidak ada yang dibawa kurir
 */
import { useEffect, useMemo, useState } from "react";
import { PackageCheck, Package } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterChips from "../../../components/FilterChips";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SaringanPt from "../../../components/SaringanPt";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { useLive } from "../../../hooks/useLiveList";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatDate } from "../../../utils/formatters";
import { useMuat } from "../../mobile/bersama/bagian";
import { TOPIK_JALAN } from "../../wms/alur/alurKirim";
import { SampaiForm, useResi } from "./ekspedisiKirim";
import OngkirForm from "./OngkirForm";

const ALAMAT = "/logistics/kiriman-ekspedisi";
const KELOMPOK = [["", "Dibawa kurir", "semua"], ["resi", "Resi belum diisi", "resi"], ["telat", "Lewat perkiraan sampai", "telat"], ["biaya", "Biaya belum dicatat", "biaya"]];
/** Unduhan seluruh yang dibawa kurir; pilahan lain dihitung layar ini, jadi tidak ditawarkan supaya isi berkasnya tidak berbeda dari yang tampil. */
const UNDUH = (cari) => ({ dataset: "logistics_deliveries", label: "kiriman-ekspedisi", scope: "work", search: cari, filters: [["mode", "eq", "expedition"], ["status", "eq", "in_transit"]], sort: [{ key: "created_at", dir: "asc" }] });
const nomorSurat = (r) => (r.shipment_nos || []).join(", ") || r.number;

export function DaftarKirimanEkspedisi({ awal = "", onClose, onBuka, onBerubah }) {
  const [kelompok, setKelompok] = useState(awal);
  const [cari, setCari] = useState("");
  const [pilih, setPilih] = useState([]);           // id yang dicentang sampai
  const [isian, setIsian] = useState({});           // { id: resi yang diketik }
  const [sampai, setSampai] = useState(null);
  const [ongkir, setOngkir] = useState(null);
  const h = usePagedList(ALAMAT, { params: useMemo(() => (kelompok ? { kelompok } : {}), [kelompok]), search: cari, pageSize: 50 });
  const segar = async () => { await h.refresh({ quiet: true }); onBerubah?.(); };
  useLive(TOPIK_JALAN, () => h.refresh({ quiet: true }), { anyEntity: true });
  const resi = useResi(async (r) => { setIsian((x) => Object.fromEntries(Object.entries(x).filter(([id]) => !r.tersimpan.includes(id)))); await segar(); });
  const terisi = h.items.filter((r) => !r.tracking_no && isian[r.id]?.trim());
  const dicentang = h.items.filter((r) => pilih.includes(r.id) && r.status === "in_transit");
  const c = h.raw?.counts || {};
  const kolom = [
    { key: "pilih", header: <span className="sr-only">Sampai</span>, mobileLabel: "Sudah sampai", mobile: "badge", className: "w-10", tetap: true, render: (r) => (r.status !== "in_transit" ? null : <input type="checkbox" checked={pilih.includes(r.id)} aria-label={`${nomorSurat(r)} sudah sampai`} data-testid={`ekspedisi-pilih-${r.id}`}
      onClick={(e) => e.stopPropagation()} onChange={(e) => setPilih((x) => (e.target.checked ? [...x, r.id] : x.filter((i) => i !== r.id)))} />) },
    { key: "surat", header: "Surat jalan", mobile: "title", tetap: true, lebar: 230, render: (r) => <span><b>{nomorSurat(r)}</b><span className="block text-fs-12 text-kn-text-2">{r.customer_name}</span></span> },
    { key: "ekspedisi", header: "Ekspedisi", mobile: "subtitle", lebar: 180, render: (r) => <span>{r.courier_name || "Ekspedisi"}<span className="block text-fs-12 text-kn-text-2">{r.service_level || "Layanan belum dipilih"}</span></span> },
    { key: "diserahkan", header: "Diserahkan", priority: 2, render: (r) => formatDate(r.departed_at) },
    { key: "perkiraan", header: "Perkiraan sampai", priority: 1, render: (r) => (r.status !== "in_transit" ? <StatusBadge tone="success" label="Sudah sampai" /> : r.ingat.includes("sampai") ? <StatusBadge tone="warning" icon="alert" label={`Lewat, ${formatDate(r.perkiraan_sampai)}`} /> : r.perkiraan_sampai ? formatDate(r.perkiraan_sampai) : "Tanpa perkiraan") },
    { key: "resi", header: "Nomor resi", mobileWrap: true, tetap: true, lebar: 240, render: (r) => (r.tracking_no ? <b className="break-all">{r.tracking_no}</b> : r.status !== "in_transit" ? <span className="text-kn-text-2">Tidak diisi</span>
      : <input className="field min-w-[180px]" aria-label={`Nomor resi ${nomorSurat(r)}`} maxLength={60} placeholder="Isi nanti juga bisa" autoComplete="off" value={isian[r.id] || ""} onClick={(e) => e.stopPropagation()} onChange={(e) => setIsian((x) => ({ ...x, [r.id]: e.target.value }))} data-testid={`ekspedisi-resi-${r.id}`} />) },
    { key: "biaya", header: "Biaya kirim", priority: 3, mobileWrap: true, render: (r) => (r.dibayar_langsung ? "Dibayar pelanggan langsung" : !r.tanpa_biaya ? "Sudah dicatat" : <Button kecil onClick={(e) => { e.stopPropagation(); setOngkir(r); }} testId={`ekspedisi-biaya-${r.id}`}>Isi biaya</Button>) },
  ];
  return (
    <DetailPopup open onClose={onClose} title="Kiriman lewat ekspedisi" subtitle="Isi resi dan tandai yang sudah sampai, satu atau beberapa sekaligus" testId="kiriman-ekspedisi" maxWidth="max-w-6xl"
      footer={<>
        <span className="mr-auto text-fs-13 text-kn-text-2" role="status">{[terisi.length && `${terisi.length} resi belum disimpan`, dicentang.length && `${dicentang.length} dicentang`].filter(Boolean).join(", ")}</span>
        <Button sibuk={resi.sibuk} disabled={!terisi.length} onClick={() => resi.simpan(terisi.map((r) => ({ id: r.id, resi: isian[r.id].trim(), dilihat: "" })))} testId="ekspedisi-simpan-resi">{terisi.length > 1 ? `Simpan ${terisi.length} resi` : "Simpan resi"}</Button>
        <Button jenis="utama" icon={PackageCheck} disabled={!dicentang.length} onClick={() => setSampai(dicentang.map((r) => ({ id: r.id, surat_jalan: nomorSurat(r), nama: r.customer_name, berangkat: r.departed_at })))} testId="ekspedisi-tandai">{dicentang.length > 1 ? `Tandai ${dicentang.length} sampai` : "Tandai sampai"}</Button></>}>
      <div className="grid gap-3">
        <ListToolbar testId="ekspedisi-kiriman-bilah" count={`${h.total} surat jalan`}>
          <SearchInput value={cari} onChange={setCari} placeholder="Cari surat jalan, resi, toko, atau ekspedisi" testId="ekspedisi-kiriman-cari" />
          <SaringanPt />
          <FilterChips testId="ekspedisi-kelompok" ariaLabel="Yang ditampilkan" value={kelompok} onChange={setKelompok} options={KELOMPOK.map(([key, label, n]) => ({ key, label, count: c[n] || 0, testId: `ekspedisi-kelompok-${key || "semua"}` }))} />
        </ListToolbar>
        <ErrorNotice message={resi.galat} onDismiss={() => resi.setGalat("")} testId="ekspedisi-galat" />
        <ResponsiveTable testId="ekspedisi-kiriman-tabel" columns={kolom} rows={h.items} loading={h.loading} error={h.error} onRetry={h.refresh} what="kiriman ekspedisi" terpilih={(r) => pilih.includes(r.id)}
          filtered={Boolean(cari || kelompok)} onReset={() => { setCari(""); setKelompok(""); }} empty="Tidak ada kiriman yang sedang dibawa ekspedisi." onRowClick={onBuka ? (r) => onBuka(r) : undefined}
          footer={<PaginationBar {...propHalaman(h)} label="surat jalan" testId="ekspedisi-kiriman-halaman" exportSpec={kelompok ? undefined : UNDUH(cari)} />} />
      </div>
      {sampai && <SampaiForm kiriman={sampai} onClose={() => setSampai(null)} onSaved={async (r) => { setPilih((x) => x.filter((i) => !r.tersimpan.includes(i))); await segar(); }} />}
      {ongkir && <OngkirForm sumber={ongkir.perjalanan_id ? { jenis: "perjalanan", id: ongkir.perjalanan_id, number: ongkir.perjalanan } : { jenis: "pengiriman", id: ongkir.id, number: ongkir.number }} onClose={() => setOngkir(null)} onSaved={async () => { setOngkir(null); await segar(); }} />}
    </DetailPopup>
  );
}

export default function EkspedisiMenunggu({ hp = false, onBuka, segarKunci = 0, onBerubah }) {
  const [buka, setBuka] = useState(null);           // kelompok yang dibuka; null = tertutup
  const m = useMuat(ALAMAT, { params: { page_size: 1 }, topik: TOPIK_JALAN });
  useEffect(() => { if (segarKunci) m.muat({ quiet: true }); }, [segarKunci]);   // eslint-disable-line react-hooks/exhaustive-deps
  const c = m.data?.counts;
  if (!c || !(c.semua || c.biaya)) return null;
  const isi = [`${c.semua} surat jalan dibawa kurir`, c.resi && `${c.resi} belum ada resinya`, c.telat && `${c.telat} lewat perkiraan sampainya`, c.biaya && `${c.biaya} belum dicatat biayanya`].filter(Boolean).join(", ");
  return (
    <section className="flex flex-wrap items-center gap-3 rounded-md border border-kn-divider bg-white px-3 py-2.5" aria-label="Kiriman lewat ekspedisi" data-testid="ekspedisi-menunggu">
      <Package size={18} className="shrink-0 text-kn-action" aria-hidden="true" />
      <p className="min-w-0 flex-1 text-fs-14 text-kn-text" data-testid="ekspedisi-menunggu-isi">{isi}.</p>
      <Button kecil={!hp} className={hp ? "btn-touch w-full" : ""} onClick={() => setBuka(c.semua ? "" : "biaya")} testId="ekspedisi-buka">Isi resi dan tandai sampai</Button>
      {buka !== null && <DaftarKirimanEkspedisi awal={buka} onClose={() => { setBuka(null); m.muat({ quiet: true }); }} onBuka={onBuka && ((r) => { if (r.perjalanan_id) { setBuka(null); onBuka(r.perjalanan_id); } })} onBerubah={() => { m.muat({ quiet: true }); onBerubah?.(); }} />}
    </section>
  );
}
