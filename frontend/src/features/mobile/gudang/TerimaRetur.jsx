/**
 * TerimaRetur — barang yang kembali dari pelanggan: satu kartu per retur, pindai rollnya di gudang, selesai. Roll yang tiba dari
 * kiriman dicatat "tiba"; yang langsung dari pelanggan atau pembawanya dicatat "diterima".
 */
import { useEffect, useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import PosisiRetur, { kalimatTiba } from "../../../components/PosisiRetur";
import ReturnTimeline from "../../../components/ReturnTimeline";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import KembalikanRetur, { harusKembali } from "../../sales/returns/KembalikanRetur";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, Rinci, Subhalaman, cocokCari, useMuat } from "./bagian";

const BERJALAN = ["pending_approval", "approved", "inspecting", "inspected"];
const DI_GUDANG = ["received", "arrived"];
const LEWAT = ["returned_to_customer", "lost", "not_returning"];
const TUNTAS = ["qc_done", "done", "returned_to_customer", "not_returning", "lost"];
/** Barangnya masih dikerjakan gudang; pada retur dua tahap, uang pelanggan bisa selesai lebih dulu daripada barangnya. */
const berjalanDiGudang = (r) => BERJALAN.includes(r.status) || (r.flow === "qc2" && !TUNTAS.includes(r.goods_stage)) || harusKembali(r);

/** Roll satu retur dan di mana sekarang: `[{ id, no, produk, qty, unit, tahap, tempat }]`. */
export function rollRetur(r) {
  const lokasi = r?.roll_locations || {};
  return (r?.items || []).flatMap((it) => (it.roll_ids || []).map((id) => ({ id, no: (it.roll_nos || {})[id] || "", produk: it.product_name,
    qty: (it.roll_qtys || {})[id], unit: it.unit, tahap: lokasi[id]?.stage || "", tempat: lokasi[id]?.warehouse_name || lokasi[id]?.holder?.name || "" })));
}
export const sudahDiGudang = (x) => DI_GUDANG.includes(x.tahap);
/** Barang lama yang kirimannya tidak mencatat nomor roll: tidak ada yang bisa dipindai, kedatangannya dicatat sekaligus. */
const tanpaNomor = (r) => (r?.items || []).filter((it) => !(it.roll_ids || []).length);
const tanpaNomorDitunggu = (r) => tanpaNomor(r).length > 0 && !r.goods_arrived_at && !harusKembali(r);
const kalimatTanpaNomor = (r) => tanpaNomor(r).map((it) => `${formatQty(it.quantity_returned)} ${it.unit || ""} ${it.product_name || ""}, tanpa nomor roll`).join("; ");
const ditunggu = (r) => tanpaNomorDitunggu(r) || rollRetur(r).some((x) => !sudahDiGudang(x) && !LEWAT.includes(x.tahap));

function Rincian({ awal, user, buka, onTutup }) {
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const m = useMuat(`/sales-returns/${awal.id}`, { topik: ["sales-returns"] });
  const kerja = useGudangKerja();
  const r = m.data || awal;
  const rolls = rollRetur(r).filter((x) => !LEWAT.includes(x.tahap));
  const sampai = rolls.filter(sudahDiGudang);
  const cari = (kode) => rolls.find((y) => y.id === kode || samaKode(y.no, kode));
  const nama = (kode) => { const x = cari(kode); return x ? x.no || "Roll tanpa nomor" : kode; };
  const pindai = usePindai({
    nama,
    cocokAntre: (it) => (String(it.url).includes(`/sales-returns/${awal.id}/journey/scan`) ? it.data?.codes?.[0] : ""),
    sudah: (kode) => (sampai.some((x) => x.id === kode) ? `${nama(kode)} sudah diterima` : ""),
    kirim: (kode) => {
      const x = cari(kode);
      return { url: `${API}/sales-returns/${awal.id}/journey/scan`, label: `Terima retur ${awal.number}: ${nama(kode)}`,
        data: { stage: x?.tahap === "in_transit" ? "arrived" : "received", codes: [kode], warehouse_id: kerja.id } };
    },
    berhasil: (_d, kode) => { m.muat({ quiet: true }); return { teks: `${nama(kode)} diterima`, rinci: `Di ${kerja.nama(kerja.id)}` }; },
  });
  const terima = (kode) => { const x = cari(kode); return pindai.terima(x ? x.id : kode); };   // satu roll = satu kode, dipindai atau diketuk
  const tanpaPindai = async (x) => {
    if (sudahDiGudang(x)) { if (x.no) buka("scan", { kode: x.no }); return; }
    if (await askConfirm({ title: `Terima ${x.no || "roll ini"} tanpa dipindai?`, message: "Pakai ini hanya bila labelnya hilang atau rusak.", confirmLabel: "Terima roll" })) terima(x.id);
  };
  const barangSampai = async () => {
    if (!(await askConfirm({ title: "Barang ini sudah di gudang?", message: `${kalimatTanpaNomor(r)}. Sesudah dicatat, petugas mutu bisa memeriksanya.`, confirmLabel: "Sudah di gudang" }))) return;
    setSibuk(true); setGalat("");
    const catat = (milestone) => axios.post(`${API}/sales-returns/${awal.id}/milestone`, { milestone, note: "Dicatat gudang saat barang tiba" });
    try {
      if (!r.shipped_to_store_at && !(r.journey_events || []).length) await catat("shipped_to_store");   // barang yang tiba pasti sudah dikirim balik
      await catat("goods_arrived"); notifySuccess("Barang retur dicatat sampai", r.number); m.muat({ quiet: true });
    } catch (e) { setGalat(apiErrorText(e, "Belum tercatat. Coba lagi.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Terima retur" onTutup={onTutup} testId="hp-retur-rinci">
      {sampai.length < rolls.length && kerja.id && <KotakPindai testId="hp-retur-pindai" terus onKode={terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />}
      <KartuKerja judul={r.customer_name} pt={r.entity_id} lencana={<StatusBadge status={r.status} domain="sales_return" />}>
        <Rinci isi={[["Retur", r.number], ["Pesanan", r.order_number], ["Alasan", r.items?.[0]?.reason]]} />
        {rolls.length > 0 && <div className="mt-2"><Kemajuan sudah={sampai.length} total={rolls.length} satuan="roll" testId="hp-retur-kemajuan" /></div>}
      </KartuKerja>
      {sampai.length < rolls.length && kerja.gudang.length > 1 && <PilihGudang label="Diterima di gudang" nilai={kerja.id} onPilih={kerja.pilih} gudang={kerja.gudang} testId="hp-retur-gudang" />}
      <PosisiRetur posisi={r.posisi} />
      {(sampai.length > 0 || !rolls.length) && <KembalikanRetur hp ret={r} user={user} onSelesai={() => m.muat({ quiet: true })} testId="hp-retur-kembalikan" />}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-retur-galat" />
      {tanpaNomor(r).length > 0 && !harusKembali(r) && (
        <div className="m-card space-y-3 p-3" data-testid="hp-retur-tanpa-nomor"><p className="kn-hp-info">{kalimatTanpaNomor(r)}</p>
          {r.goods_arrived_at ? <p className="kn-hp-support">Sudah dicatat sampai di gudang.</p>
            : can(user?.permissions, "sales_return", "update") || (!rollRetur(r).length && can(user?.permissions, "wms", "scan")) ? <Button jenis="utama" className="btn-touch btn-primary-cta w-full" sibuk={sibuk} onClick={barangSampai} testId="hp-retur-sampai">Barang sudah sampai</Button>
              : <p className="kn-hp-support">{rolls.length ? "Pindai roll yang bernomor. Kedatangan retur ini ikut tercatat." : "Belum dicatat sampai. Minta Admin Gudang mencatatnya."}</p>}</div>)}
      <Keadaan muat={m} apa="roll retur" jumlah={rolls.length + tanpaNomor(r).length} kosong="Retur ini tidak punya barang yang harus diterima." testId="hp-retur-roll">
        {rolls.length > 0 && <div className="m-card px-3" data-testid="hp-retur-rolls">
          {rolls.map((x) => {
            const ada = sudahDiGudang(x); const antre = pindai.belumTerkirim(x.id);
            const Ikon = ada ? CheckCircle2 : Circle;
            return (
              <button key={x.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => tanpaPindai(x)} data-testid={`hp-retur-roll-${x.no || "tanpa-nomor"}`} data-tanda={ada ? "sudah" : antre ? "antre" : "belum"}>
                <Ikon size={22} className={`shrink-0 ${ada ? "text-kn-success-text" : antre ? "text-kn-warning-text" : "text-kn-text-2"}`} aria-hidden="true" />
                <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{x.no || "Roll tanpa nomor"}</span>
                  <span className="block kn-hp-support">{ada ? `Di ${x.tempat || "gudang"}` : antre ? "Belum terkirim dari HP ini" : x.tahap === "with_holder" ? `Dibawa ${x.tempat}` : x.tahap === "in_transit" ? "Dalam kiriman" : x.produk}</span></span>
                {x.qty ? <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(x.qty)} {x.unit}</span> : null}
              </button>);
          })}
        </div>}
      </Keadaan>
      {rolls.length > 0 && sampai.length === rolls.length && <p className="notice-bar success" data-testid="hp-retur-lengkap">Semua roll sudah di gudang. {harusKembali(r) ? "Returnya ditolak, jadi barangnya harus dikembalikan ke pelanggan." : "Berikutnya petugas mutu yang memeriksa."}</p>}
      {m.data && <ReturnTimeline ret={r} ringkas posisi={false} />}
    </Subhalaman>
  );
}

export default function TerimaRetur({ user, buka, muatan, selesaiMuatan }) {
  const daftar = useMuat("/sales-returns", { topik: ["sales-returns"] });
  const [q, setQ] = useState("");
  const [bagian, setBagian] = useState("tunggu");
  const [pilih, setPilih] = useState(null);
  useEffect(() => { if (muatan?.ref?.id) { setPilih(muatan.ref); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (pilih) return <Rincian awal={pilih} user={user} buka={buka} onTutup={() => { setPilih(null); daftar.muat({ quiet: true }); }} />;
  const berjalan = daftar.baris.filter(berjalanDiGudang);
  const tunggu = berjalan.filter(ditunggu);
  const tampil = (q.trim() ? berjalan : bagian === "tunggu" ? tunggu : berjalan.filter((r) => !ditunggu(r))).filter((r) => cocokCari(q, r.number, r.customer_name, r.order_number, r.items?.[0]?.product_name));
  return (
    <div className="space-y-3" data-testid="hp-terima-retur">
      <SearchInput value={q} onChange={setQ} placeholder="Cari pelanggan atau nomor retur" ariaLabel="Cari retur" testId="hp-retur-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-retur-bagian" nilai={q.trim() ? "" : bagian} onPilih={(k) => { setQ(""); setBagian(k); }} pilihan={[
        { key: "tunggu", label: "Harus diterima", n: tunggu.length }, { key: "gudang", label: "Sudah di gudang", n: berjalan.length - tunggu.length }]} />
      <Keadaan muat={daftar} apa="retur" jumlah={tampil.length} saring={Boolean(q.trim())} onReset={() => setQ("")} kosong={bagian === "tunggu" ? "Tidak ada retur yang harus diterima." : "Belum ada retur di gudang."} testId="hp-retur">
        <div className="space-y-2" data-testid="hp-retur-daftar">
          {tampil.map((r) => {
            const rolls = rollRetur(r).filter((x) => !LEWAT.includes(x.tahap)); const ada = rolls.filter(sudahDiGudang).length;
            return (
              <KartuKerja key={r.id} testId={`hp-retur-${r.id}`} className={daftar.segar(r.id)} judul={r.customer_name} pt={r.entity_id}
                keterangan={[rolls.length > 0 && `${rolls.length} roll ${r.items?.[0]?.product_name || ""}`, tanpaNomor(r).length > 0 && kalimatTanpaNomor(r), [r.number, r.order_number].filter(Boolean).join(" · "), r.items?.[0]?.reason, [r.posisi?.teks, kalimatTiba(r.posisi)].filter(Boolean).join(". ")]}
                aksi={ditunggu(r) ? <Button jenis="utama" className="btn-touch" onClick={() => setPilih(r)} testId={`hp-retur-terima-${r.id}`}>Terima</Button> : null}
                onBuka={ditunggu(r) ? undefined : () => setPilih(r)}>
                {ada > 0 && <Kemajuan sudah={ada} total={rolls.length} satuan="roll" />}
              </KartuKerja>);
          })}
        </div>
      </Keadaan>
    </div>
  );
}
