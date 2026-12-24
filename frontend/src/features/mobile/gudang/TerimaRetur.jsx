/**
 * TerimaRetur — barang yang kembali dari pelanggan: satu kartu per retur, pindai rollnya di gudang, selesai. Roll yang tiba dari
 * kiriman dicatat "tiba"; yang langsung dari pelanggan atau pembawanya dicatat "diterima".
 */
import { useEffect, useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import Button from "../../../components/Button";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, Rinci, Subhalaman, cocokCari, useMuat } from "./bagian";

const BERJALAN = ["pending_approval", "approved", "inspecting", "inspected"];
const DI_GUDANG = ["received", "arrived"];
const LEWAT = ["returned_to_customer", "lost", "not_returning"];
const TUNTAS = ["qc_done", "done", "returned_to_customer", "not_returning", "lost"];
/** Barangnya masih dikerjakan gudang; pada retur dua tahap, uang pelanggan bisa selesai lebih dulu daripada barangnya. */
const berjalanDiGudang = (r) => BERJALAN.includes(r.status) || (r.flow === "qc2" && !TUNTAS.includes(r.goods_stage));

/** Roll satu retur dan di mana sekarang: `[{ id, no, produk, qty, unit, tahap, tempat }]`. */
export function rollRetur(r) {
  const lokasi = r?.roll_locations || {};
  return (r?.items || []).flatMap((it) => (it.roll_ids || []).map((id) => ({ id, no: (it.roll_nos || {})[id] || "", produk: it.product_name,
    qty: (it.roll_qtys || {})[id], unit: it.unit, tahap: lokasi[id]?.stage || "", tempat: lokasi[id]?.warehouse_name || lokasi[id]?.holder?.name || "" })));
}
export const sudahDiGudang = (x) => DI_GUDANG.includes(x.tahap);
const ditunggu = (r) => rollRetur(r).some((x) => !sudahDiGudang(x) && !LEWAT.includes(x.tahap));

function Rincian({ awal, buka, onTutup }) {
  const m = useMuat(`/sales-returns/${awal.id}`, { topik: ["sales-returns"] });
  const kerja = useGudangKerja();
  const r = m.data || awal;
  const rolls = rollRetur(r).filter((x) => !LEWAT.includes(x.tahap));
  const sampai = rolls.filter(sudahDiGudang);
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).includes(`/sales-returns/${awal.id}/journey/scan`) ? it.data?.nomor : ""),
    sudah: (kode) => (sampai.some((x) => samaKode(x.no, kode)) ? `${kode} sudah diterima` : ""),
    kirim: (kode) => {
      const x = rolls.find((y) => samaKode(y.no, kode) || y.id === kode);
      return { url: `${API}/sales-returns/${awal.id}/journey/scan`, label: `Terima retur ${awal.number}: ${kode}`,
        data: { stage: x?.tahap === "dispatched" ? "arrived" : "received", codes: [x?.id || kode], warehouse_id: kerja.id, nomor: kode } };
    },
    berhasil: (_d, kode) => { m.muat({ quiet: true }); return { teks: `${kode} diterima`, rinci: `Di ${kerja.nama(kerja.id)}` }; },
  });
  const tanpaPindai = async (x) => {
    if (sudahDiGudang(x)) { if (x.no) buka("scan", { kode: x.no }); return; }
    if (await askConfirm({ title: `Terima ${x.no || "roll ini"} tanpa dipindai?`, message: "Pakai ini hanya bila labelnya hilang atau rusak.", confirmLabel: "Terima roll" })) pindai.terima(x.no || x.id);
  };
  return (
    <Subhalaman judul="Terima retur" onTutup={onTutup} testId="hp-retur-rinci">
      {sampai.length < rolls.length && kerja.id && <KotakPindai testId="hp-retur-pindai" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />}
      <KartuKerja judul={r.customer_name} pt={r.entity_id} lencana={<StatusBadge status={r.status} domain="sales_return" />}>
        <Rinci isi={[["Retur", r.number], ["Pesanan", r.order_number], ["Alasan", r.items?.[0]?.reason]]} />
        <div className="mt-2"><Kemajuan sudah={sampai.length} total={rolls.length} satuan="roll" testId="hp-retur-kemajuan" /></div>
      </KartuKerja>
      {sampai.length < rolls.length && kerja.gudang.length > 1 && <PilihGudang label="Diterima di gudang" nilai={kerja.id} onPilih={kerja.pilih} gudang={kerja.gudang} testId="hp-retur-gudang" />}
      <Keadaan muat={m} apa="roll retur" jumlah={rolls.length} kosong="Retur ini tidak menyebut nomor roll. Terima lewat Tampilan lengkap." testId="hp-retur-roll">
        <div className="m-card px-3" data-testid="hp-retur-rolls">
          {rolls.map((x) => {
            const ada = sudahDiGudang(x); const antre = pindai.belumTerkirim(x.no);
            const Ikon = ada ? CheckCircle2 : Circle;
            return (
              <button key={x.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => tanpaPindai(x)} data-testid={`hp-retur-roll-${x.no || x.id}`} data-tanda={ada ? "sudah" : antre ? "antre" : "belum"}>
                <Ikon size={22} className={`shrink-0 ${ada ? "text-kn-success-text" : antre ? "text-kn-warning-text" : "text-kn-text-2"}`} aria-hidden="true" />
                <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{x.no || "Roll tanpa nomor"}</span>
                  <span className="block kn-hp-support">{ada ? `Di ${x.tempat || "gudang"}` : antre ? "Belum terkirim dari HP ini" : x.tahap === "with_holder" ? `Dibawa ${x.tempat}` : x.tahap === "dispatched" ? "Dalam kiriman" : x.produk}</span></span>
                {x.qty ? <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(x.qty)} {x.unit}</span> : null}
              </button>);
          })}
        </div>
      </Keadaan>
      {rolls.length > 0 && sampai.length === rolls.length && <p className="notice-bar success" data-testid="hp-retur-lengkap">Semua roll sudah di gudang. Berikutnya petugas mutu yang memeriksa.</p>}
    </Subhalaman>
  );
}

export default function TerimaRetur({ buka, muatan, selesaiMuatan }) {
  const daftar = useMuat("/sales-returns", { topik: ["sales-returns"] });
  const [q, setQ] = useState("");
  const [bagian, setBagian] = useState("tunggu");
  const [pilih, setPilih] = useState(null);
  useEffect(() => { if (muatan?.ref?.id) { setPilih(muatan.ref); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (pilih) return <Rincian awal={pilih} buka={buka} onTutup={() => { setPilih(null); daftar.muat({ quiet: true }); }} />;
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
                keterangan={[`${rolls.length} roll ${r.items?.[0]?.product_name || ""}`, [r.number, r.order_number].filter(Boolean).join(" · "), r.items?.[0]?.reason]}
                aksi={ada < rolls.length ? <Button jenis="utama" className="btn-touch" onClick={() => setPilih(r)} testId={`hp-retur-terima-${r.id}`}>Terima</Button> : null}
                onBuka={ada < rolls.length ? undefined : () => setPilih(r)}>
                {ada > 0 && <Kemajuan sudah={ada} total={rolls.length} satuan="roll" />}
              </KartuKerja>);
          })}
        </div>
      </Keadaan>
    </div>
  );
}
