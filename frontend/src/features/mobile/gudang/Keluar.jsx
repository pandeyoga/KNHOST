/**
 * Keluar — pekerjaan gudang penyimpanan di HP: picking list (ambil roll, lalu bawa ke Transit), yang sedang dibawa, dan potong. Tugasnya terpisah
 * per gudang, tidak pernah dicampur. Memuat ke truk dan berangkat ada di Pengiriman, sesudah barangnya di Transit.
 */
import { useEffect, useState } from "react";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateId } from "../../../components/KNDatePicker";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import DaftarBawaan, { useBawaan } from "../../wms/alur/Bawaan";
import { TOPIK_PL, barisPl, kunciPl, nadaPl, sudahRoll } from "../../wms/alur/alurKirim";
import { BarisBelumTurun, useBelumTurun } from "../../wms/outbound/TahanKirim";   // C5
import { useSaringanKerja } from "../../wms/SaringanKerja";
import { LIVE_TOPICS_MOBILE_TASKS, LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { ChipSaring, Judul, KartuKerja, Keadaan, Kemajuan, cocokCari, useMuat, useTunda } from "./bagian";
import { LipatSaringan } from "./Masuk";
import Ambil from "./Ambil";
import { PotongRoll, PotongSample } from "./Potong";

const angka = (v) => Number(v) || 0;
const sudahDipotong = (t) => angka(t.picked_qty) - angka(t.shipped_qty) > 0.001;

/** Picking list yang baru sebagian diambil menyebut siapa yang terakhir mengerjakannya, supaya tidak dikerjakan dua orang. */
export const pengambilTerakhir = (p) => (p.status === "sebagian" && p.terakhir?.oleh ? `Terakhir diambil ${p.terakhir.oleh}, ${formatDateTime(p.terakhir.pada)}` : "");

export default function Keluar({ user, buka, muatan, selesaiMuatan }) {
  const kerja = useSaringanKerja("keluar");
  const [bagian, setBagian] = useState("");
  const [q, setQ] = useState("");
  const [pilih, setPilih] = useState(null);   // { jenis: "ambil"|"sample"|"potong", isi, kode? }
  const cari = useTunda(q.trim());
  const daftar = useMuat("/picking-list", { params: { ...kerja.param, ...(cari ? { cari } : {}) }, topik: TOPIK_PL, saring: barisPl });
  const contoh = useMuat("/wms/tasks", { params: { jenis: "sample_cut" }, topik: LIVE_TOPICS_MOBILE_TASKS.sample_cut });
  const antrePotong = useMuat("/inventory/pending-cuts", { topik: LIVE_TOPICS_WMS.pickList });
  const bawaan = useBawaan("keluar", { cari });
  const belumTurun = useBelumTurun({});
  const kelompok = daftar.data?.gudang || [];
  const semua = kelompok.flatMap((g) => g.picking_list.map((p) => ({ ...p, gudang: g.gudang, jalur: p.jalur || g.jalur })));
  const tunggu = semua.filter((p) => p.terhenti);
  const ambil = semua.filter((p) => !p.terhenti && !["dibawa", "selesai"].includes(p.status));
  const potongSample = contoh.baris.filter((t) => !sudahDipotong(t));
  const aktif = bagian || (ambil.length || !bawaan.baris.length ? "ambil" : "bawaan");
  useEffect(() => {
    if (!muatan) return;
    if (muatan.bagian) setBagian(muatan.bagian);
    if (muatan.cari) setQ(muatan.cari);
    const id = muatan.ref?.id;
    if (id) {
      if (!daftar.data || (muatan.cari && cari !== muatan.cari.trim())) return;
      const p = semua.find((x) => (x.task_ids || []).includes(id));
      const s = contoh.baris.find((t) => t.id === id);
      if (p) setPilih({ jenis: "ambil", isi: p, kode: muatan.roll?.roll_no });
      else if (s) { setBagian("potong"); setPilih({ jenis: "sample", isi: s }); }
      else if (muatan.tindakan === "potong") { setBagian("potong"); setQ(""); }
    } else if (muatan.tindakan === "potong") setBagian("potong");
    selesaiMuatan?.();
  }, [muatan, daftar.data, contoh.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const segarkan = () => { daftar.muat({ quiet: true }); bawaan.muat.muat({ quiet: true }); contoh.muat({ quiet: true }); antrePotong.muat({ quiet: true }); };
  const tutup = () => { setPilih(null); segarkan(); };

  if (pilih?.jenis === "ambil") {
    const p = semua.find((x) => kunciPl(x) === kunciPl(pilih.isi)) || pilih.isi;
    return <Ambil baris={p} user={user} kodeAwal={pilih.kode} onTutup={tutup} onBerubah={segarkan} onSiapMuat={() => buka("pengiriman", { bagian: "siap", cari: p.order_number })}
      onPotong={() => { setQ(p.order_number || ""); setBagian("potong"); setPilih(null); }} />;
  }
  if (pilih?.jenis === "sample") return <PotongSample task={pilih.isi} onTutup={tutup} onBerubah={segarkan} />;
  if (pilih?.jenis === "potong") return <PotongRoll baris={pilih.isi} onTutup={tutup} onBerubah={segarkan} />;

  const potongTampil = potongSample.filter((t) => cocokCari(q, t.product_name, t.sku, t.order_number, t.customer_name, t.sample_potong?.label));
  const antreTampil = antrePotong.baris.filter((c) => cocokCari(q, c.roll_no, c.order_number, c.product_name));
  const turunTampil = belumTurun.filter((r) => cocokCari(q, r.order_number, r.customer_name, ...(r.barang || []).map((b) => b.nama)));
  const isi = aktif === "tunggu" ? tunggu : ambil;
  const perGudang = kelompok.map((g) => ({ ...g, baris: isi.filter((p) => p.warehouse_id === g.warehouse_id) })).filter((g) => g.baris.length);
  const jumlah = { ambil: ambil.length, tunggu: tunggu.length, potong: potongTampil.length + antreTampil.length, bayar: turunTampil.length }[aktif];
  const kosong = { ambil: "Tidak ada barang yang perlu diambil.", potong: "Tidak ada yang perlu dipotong.", tunggu: "Tidak ada yang menunggu keputusan.", bayar: "Tidak ada yang menunggu syarat bayar." }[aktif];
  const saring = Boolean(q.trim() || kerja.aktif);
  const reset = () => { setQ(""); kerja.kosongkan(); };
  return (
    <div className="space-y-3" data-testid="hp-keluar">
      <SearchInput value={q} onChange={setQ} placeholder="Cari pesanan atau toko" ariaLabel="Cari barang keluar" testId="hp-keluar-cari" className="kn-search-touch" />
      <ChipSaring testId="mw-keluar-tabs" nilai={aktif} onPilih={setBagian} pilihan={[
        { key: "ambil", label: "Picking list", n: ambil.length }, { key: "bawaan", label: "Dibawa", n: bawaan.baris.length },
        { key: "potong", label: "Potong", n: potongSample.length + antrePotong.baris.length }, tunggu.length > 0 && { key: "tunggu", label: "Menunggu keputusan", n: tunggu.length },
        belumTurun.length > 0 && { key: "bayar", label: "Menunggu bayar", n: belumTurun.length }]} />
      {aktif === "ambil" && <LipatSaringan kerja={kerja} testId="hp-keluar" />}
      {aktif === "bawaan" ? <DaftarBawaan hp bawaan={bawaan} onBerubah={() => daftar.muat({ quiet: true })} saring={Boolean(cari)} onReset={reset} testId="hp-bawaan" /> : (
        <Keadaan muat={aktif === "potong" ? contoh : daftar} apa={aktif === "potong" ? "yang dipotong" : "picking list"} jumlah={jumlah} saring={saring} onReset={reset} kosong={kosong} testId="mw-task">
          <div className="space-y-2" data-testid={`mw-task-list-${aktif}`}>
            {["ambil", "tunggu"].includes(aktif) && perGudang.map((g) => (
              <section key={g.warehouse_id} className="space-y-2" aria-label={g.gudang} data-testid={`hp-pl-gudang-${g.warehouse_id}`}>
                {kelompok.length > 1 && <Judul>{g.gudang}</Judul>}
                {g.baris.map((p) => (
                  <KartuKerja key={kunciPl(p)} className={daftar.segar(kunciPl(p))} testId={`hp-pl-${p.warehouse_id}-${p.order_id}${p.kiriman_ke ? `-${p.kiriman_ke}` : ""}`} onBuka={() => setPilih({ jenis: "ambil", isi: p })} pt={p.entity_id}
                    judul={p.customer_name || p.order_number} lencana={<StatusBadge tone={nadaPl(p)} label={p.terhenti ? "Menunggu keputusan" : p.tahan ? "Ditahan" : p.status_label} />}
                    keterangan={[[p.order_number, p.kiriman_ke ? `kiriman ${p.kiriman_ke}` : "", kelompok.length > 1 ? "" : p.gudang].filter(Boolean).join(", "),
                      <span key="t" className={p.terlambat ? "font-semibold text-kn-danger-text" : undefined}>{[p.tanggal ? `${p.cara === "ambil" ? "Diambil" : "Kirim"} ${formatDateId(p.tanggal, "EEE, d MMM")}` : "Tanggal belum ditentukan", p.terlambat && "terlambat", p.cara === "ambil" ? "ambil sendiri" : p.kurir].filter(Boolean).join(", ")}</span>,
                      p.menunggu_potong && "Menunggu dipotong", pengambilTerakhir(p), p.tahan?.kalimat]}>
                    {!p.menunggu_potong && <Kemajuan sudah={sudahRoll(p.roll)} total={p.roll.total} satuan="roll" testId={`hp-pl-kemajuan-${p.order_id}`} />}
                  </KartuKerja>))}
              </section>))}
            {aktif === "bayar" && turunTampil.map((r) => <BarisBelumTurun key={r.order_id} row={r} hp />)}
            {aktif === "potong" && potongTampil.map((t) => (
              <KartuKerja key={t.id} testId={`mw-task-${t.id}`} className={contoh.segar(t.id)} onBuka={() => setPilih({ jenis: "sample", isi: t })} pt={t.work_entity_id}
                judul={t.product_name || t.sku || "Barang tanpa nama"} lencana={<span className="kn-hp-tag">{t.sample_potong?.label || "Contoh"}</span>}
                keterangan={[[t.order_number, t.customer_name].filter(Boolean).join(", "), `${t.sample_potong?.teks || `Potong ${formatQty(t.quantity)} ${t.unit || ""}`}${t.suggested_roll_no ? ` dari ${t.suggested_roll_no}` : ""}`]} />))}
            {aktif === "potong" && antreTampil.map((c) => (
              <KartuKerja key={c.reservation_id} testId={`hp-potong-${c.reservation_id}`} onBuka={() => setPilih({ jenis: "potong", isi: c })}
                judul={c.product_name || c.roll_no} lencana={<span className="kn-hp-tag">Pesanan</span>}
                keterangan={[c.order_number, `Potong ${formatQty(c.qty)} ${c.unit || ""} dari ${c.roll_no} (${formatQty(c.parent_length)} ${c.unit || ""})`]} />))}
          </div>
        </Keadaan>)}
    </div>
  );
}
