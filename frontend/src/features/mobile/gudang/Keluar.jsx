/**
 * Keluar — barang yang harus keluar dari gudang (tab Keluar): Perlu diambil → Siap dimuat, dan Potong (sample dan roll pesanan).
 * Satu barang = `Ambil`; satu muatan (satu kiriman di satu gudang) = `Muat`; satu potongan = `Potong`.
 */
import { useEffect, useMemo, useState } from "react";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { QcTugas } from "../../../components/QcStatusBadge";
import { HeldMark } from "../../wms/OutboundScanBadges";
import { BarisBelumTurun, useBelumTurun } from "../../wms/outbound/TahanKirim";   // C5
import { KeteranganKerja, kirimanTugas, useSaringanKerja } from "../../wms/SaringanKerja";
import { namaTruk, trukTugas } from "../../wms/muat/muatTruk";
import { LIVE_TOPICS_MOBILE_TASKS, LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, cocokCari, useMuat } from "./bagian";
import { LipatSaringan } from "./Masuk";
import Ambil from "./Ambil";
import { jumlahMuat } from "./jumlahMuat";
import Muat from "./Muat";
import { PotongRoll, PotongSample } from "./Potong";

const angka = (v) => Number(v) || 0;
export const sisaAmbil = (t) => angka(t.quantity) - angka(t.picked_qty);
export const siapMuat = (t) => t.status !== "escalated" && angka(t.picked_qty) - angka(t.shipped_qty) > 0.001;
/** Contoh yang sudah dipotong tetapi belum diserahkan ke Admin Cutting: belum boleh berangkat (PG-947). */
const belumSerah = (t) => t.task_subtype === "sample_cut" && Boolean(t.roll_id) && !t.cutting_handoff?.received_at;
const urutKirim = (a, b) => (b.terlambat ? 1 : 0) - (a.terlambat ? 1 : 0) || String(a.tanggal_kirim || "9").localeCompare(String(b.tanggal_kirim || "9"));

/** Barang yang baru sebagian diambil: siapa yang terakhir mengambil, supaya tidak dikerjakan dua orang. */
export const pengambilTerakhir = (t) => {
  const x = angka(t.picked_qty) > 0 && sisaAmbil(t) > 0.001 ? (t.scan_log || []).filter((e) => e.scan_type === "pick" && e.actor).pop() : null;
  return x ? `Terakhir diambil ${x.actor}, ${formatDateTime(x.timestamp)}` : "";
};

const kunciMuatan = (t, truk) => [t.order_id, t.warehouse_id, kirimanTugas(t), truk?.perjalanan_id || ""].join("|");

/** Tugas yang sudah diambil dikelompokkan per truk (PP-03): satu kiriman di satu gudang di satu truk = satu surat jalan. Barang yang
 * dibagi ke tiga truk tampil di ketiganya; yang belum masuk perjalanan berdiri sendiri. */
export function muatanDari(tugas) {
  const m = new Map();
  tugas.filter(siapMuat).forEach((t) => {
    const semua = trukTugas(t);
    (semua.length ? semua : [null]).forEach((truk) => {
      const k = kunciMuatan(t, truk);
      if (!m.has(k)) m.set(k, { kunci: k, tugas: [], truk });
      m.get(k).tugas.push(t);
    });
  });
  return [...m.values()];
}

const TOPIK = [...new Set([...LIVE_TOPICS_MOBILE_TASKS.outbound, ...LIVE_TOPICS_MOBILE_TASKS.sample_cut])];

export default function Keluar({ user, buka, muatan, selesaiMuatan }) {
  const kerja = useSaringanKerja("keluar");
  const keluar = useMuat("/wms/tasks", { params: { jenis: "keluar", ...kerja.param }, topik: TOPIK });
  const semua = useMemo(() => keluar.baris.filter((t) => (t.flow_type || t.type) === "outbound"), [keluar.baris]);
  const sample = useMemo(() => semua.filter((t) => t.task_subtype === "sample_cut"), [semua]);
  const antrePotong = useMuat("/inventory/pending-cuts", { topik: LIVE_TOPICS_WMS.pickList });
  const belumTurun = useBelumTurun({});
  const [bagian, setBagian] = useState("");
  const [q, setQ] = useState("");
  const [pilih, setPilih] = useState(null);   // { jenis: "ambil"|"muat"|"sample"|"potong", isi }
  const tugas = useMemo(() => semua.filter((t) => t.task_subtype !== "sample_cut").sort(urutKirim), [semua]);
  const ambil = tugas.filter((t) => t.status !== "escalated" && sisaAmbil(t) > 0.001);
  const tunggu = tugas.filter((t) => t.status === "escalated");
  // Potongan sample yang sudah dipotong ikut dimuat bersama pesanannya.
  const muat = muatanDari([...tugas, ...sample]);
  const potongSample = sample.filter((t) => !siapMuat(t));
  const nPotong = potongSample.length + antrePotong.baris.length;
  const aktif = bagian || (ambil.length || !muat.length ? "ambil" : "muat");
  useEffect(() => {
    if (!muatan) return;
    const id = muatan.ref?.id;
    if (muatan.bagian) setBagian(muatan.bagian);
    if (muatan.cari) setQ(muatan.cari);
    if (id) {
      if (!keluar.data) return;
      const s = sample.find((t) => t.id === id); const t = tugas.find((x) => x.id === id);
      if (s) { setBagian("potong"); setPilih({ jenis: "sample", isi: s }); }
      else if (t) setPilih({ jenis: "ambil", isi: t, kode: muatan.roll?.roll_no });
      else if (muatan.tindakan === "potong") { setBagian("potong"); setQ(""); }
    } else if (muatan.tindakan === "potong") setBagian("potong");
    selesaiMuatan?.();
  }, [muatan, keluar.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const segarkan = () => { keluar.muat({ quiet: true }); antrePotong.muat({ quiet: true }); };
  const tutup = () => { setPilih(null); segarkan(); };

  if (pilih?.jenis === "ambil") {
    const t = tugas.find((x) => x.id === pilih.isi.id) || pilih.isi;
    return <Ambil task={t} user={user} kodeAwal={pilih.kode} onTutup={tutup} onBerubah={segarkan} onPotong={() => { setQ(t.order_number || ""); setBagian("potong"); setPilih(null); }}
      onMuat={() => { const truk = trukTugas(t)[0] || null; setPilih({ jenis: "muat", kunci: kunciMuatan(t, truk), isi: { tugas: [t], truk } }); }} />;
  }
  if (pilih?.jenis === "muat") {
    return <Muat muatan={muat.find((m) => m.kunci === pilih.kunci) || pilih.isi} user={user} buka={buka} onTutup={tutup} onBerubah={segarkan} />;
  }
  if (pilih?.jenis === "sample") return <PotongSample task={pilih.isi} onTutup={tutup} onBerubah={segarkan} />;
  if (pilih?.jenis === "potong") return <PotongRoll baris={pilih.isi} onTutup={tutup} onBerubah={segarkan} />;

  const cocok = (t) => cocokCari(q, t.product_name, t.sku, t.order_number, t.customer_name, t.warehouse_name, t.work_entity_name);
  const ambilTampil = ambil.filter(cocok); const tungguTampil = tunggu.filter(cocok);
  const muatTampil = muat.filter((m) => m.tugas.some(cocok));
  const potongTampil = potongSample.filter(cocok);
  const antreTampil = antrePotong.baris.filter((c) => cocokCari(q, c.roll_no, c.order_number, c.product_name));
  const turunTampil = belumTurun.filter((r) => cocokCari(q, r.order_number, r.customer_name, ...(r.barang || []).map((b) => b.nama)));
  const jumlah = { ambil: ambilTampil.length, muat: muatTampil.length, potong: potongTampil.length + antreTampil.length, tunggu: tungguTampil.length, bayar: turunTampil.length }[aktif];
  const kosong = { ambil: "Tidak ada barang yang perlu diambil.", muat: "Belum ada barang yang siap dimuat.", potong: "Tidak ada yang perlu dipotong.", tunggu: "Tidak ada yang menunggu keputusan.", bayar: "Tidak ada yang menunggu syarat bayar." }[aktif];
  return (
    <div className="space-y-3" data-testid="hp-keluar">
      <SearchInput value={q} onChange={setQ} placeholder="Cari barang, pesanan, atau pelanggan" ariaLabel="Cari barang keluar" testId="hp-keluar-cari" className="kn-search-touch" />
      <ChipSaring testId="mw-keluar-tabs" nilai={aktif} onPilih={setBagian} pilihan={[
        { key: "ambil", label: "Perlu diambil", n: ambil.length }, { key: "muat", label: "Siap dimuat", n: muat.length },
        { key: "potong", label: "Potong", n: nPotong }, tunggu.length > 0 && { key: "tunggu", label: "Menunggu keputusan", n: tunggu.length },
        belumTurun.length > 0 && { key: "bayar", label: "Menunggu bayar", n: belumTurun.length }]} />
      <LipatSaringan kerja={kerja} testId="hp-keluar" />
      <Keadaan muat={keluar} apa="barang keluar" jumlah={jumlah} saring={Boolean(q.trim() || kerja.aktif)}
        onReset={() => { setQ(""); kerja.kosongkan(); }} kosong={kosong} testId="mw-task">
        <div className="space-y-2" data-testid={`mw-task-list-${aktif === "potong" ? "sample_cut" : "outbound"}`}>
          {(aktif === "ambil" ? ambilTampil : aktif === "tunggu" ? tungguTampil : []).map((t) => (
            <KartuKerja key={t.id} testId={`mw-task-${t.id}`} className={keluar.segar(t.id)} onBuka={() => setPilih({ jenis: "ambil", isi: t })} pt={t.work_entity_id}
              judul={t.product_name || t.sku || "Barang tanpa nama"} lencana={<StatusBadge status={t.status} domain="task_hp" testId={`mw-task-status-${t.id}`} />}
              keterangan={[[t.order_number, t.customer_name].filter(Boolean).join(" · "), t.warehouse_name, <KeteranganKerja key="k" task={t} arah="keluar" />, pengambilTerakhir(t), t.held_reason && <HeldMark key="h" task={t} />, t.qc && t.qc.status !== "passed" && <QcTugas key="q" task={t} />]}>
              <Kemajuan sudah={t.picked_qty} total={t.quantity} satuan={t.unit} testId={`mw-task-kemajuan-${t.id}`} />
            </KartuKerja>
          ))}
          {aktif === "bayar" && turunTampil.map((r) => <BarisBelumTurun key={r.order_id} row={r} hp />)}
          {aktif === "muat" && muatTampil.map((m) => { const t = m.tugas[0]; return (
            <KartuKerja key={m.kunci} testId={`hp-muatan-${t.order_id}${t.kiriman_ke ? `-${t.kiriman_ke}` : ""}${m.truk ? `-${m.truk.number}` : ""}`} onBuka={() => setPilih({ jenis: "muat", kunci: m.kunci, isi: m })} pt={t.work_entity_id}
              judul={t.customer_name || t.order_number || "Muatan"}
              keterangan={[[t.order_number, t.warehouse_name].filter(Boolean).join(" · "), m.truk && `Truk ${namaTruk(m.truk)}`, m.tugas.some(belumSerah) && <span key="s" className="font-semibold text-kn-warning-text">Contohnya belum diterima Admin Cutting</span>, <KeteranganKerja key="k" task={m.truk ? { ...t, pengantar: "", kurir_rencana: "" } : t} arah="keluar" />, t.held_reason && <HeldMark key="h" task={t} />, t.qc && t.qc.status !== "passed" && <QcTugas key="q" task={t} />]}>
              {m.tugas.map((x) => <span key={x.id} className="flex justify-between gap-2 kn-hp-info"><span className="min-w-0 break-words">{x.product_name}</span>
                <b className="shrink-0 tabular-nums">{formatQty(jumlahMuat(x, m.truk))} {x.unit}</b></span>)}
            </KartuKerja>); })}
          {aktif === "potong" && potongTampil.map((t) => (
            <KartuKerja key={t.id} testId={`mw-task-${t.id}`} className={keluar.segar(t.id)} onBuka={() => setPilih({ jenis: "sample", isi: t })} pt={t.work_entity_id}
              judul={t.product_name || t.sku || "Barang tanpa nama"} lencana={<span className="kn-hp-tag">Sample</span>}
              keterangan={[[t.order_number, t.customer_name].filter(Boolean).join(" · "), `Potong ${formatQty(t.quantity)} ${t.unit || ""}${t.suggested_roll_no ? ` dari ${t.suggested_roll_no}` : ""}`]} />
          ))}
          {aktif === "potong" && antreTampil.map((c) => (
            <KartuKerja key={c.reservation_id} testId={`hp-potong-${c.reservation_id}`} onBuka={() => setPilih({ jenis: "potong", isi: c })}
              judul={c.product_name || c.roll_no} lencana={<span className="kn-hp-tag">Pesanan</span>}
              keterangan={[c.order_number, `Potong ${formatQty(c.qty)} ${c.unit || ""} dari ${c.roll_no} (${formatQty(c.parent_length)} ${c.unit || ""})`]} />
          ))}
        </div>
      </Keadaan>
    </div>
  );
}
