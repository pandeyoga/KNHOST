/**
 * PerjalananSopir (G4-A) — perjalanan truk milik sopir yang masuk: muatan per surat jalan dan foto muatnya, lalu tujuan urut sampai semua barang
 * diserahkan dan retur dijemput. Berangkat ditekan petugas Transit atau logistik, karena saat itulah barangnya keluar dari stok. Truk yang hanya
 * menjemput retur tidak membawa stok, jadi sopirnya sendiri yang memberangkatkan.
 */
import { useState } from "react";
import { MapPin, RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate, todayWib, formatQty } from "../../../utils/formatters";
import Obrolan from "../../kerja/Obrolan";
import useLangkah, { KurangMuat, kalimatUlang } from "../../logistics/rencana/berangkat";
import { barangTeks, unggahFoto } from "../../logistics/rencana/rencanaApi";
import TombolFoto from "../gudang/TombolFoto";
import { Judul, KartuKerja, Keadaan, Kemajuan, Subhalaman, TombolBawah, useMuat } from "../gudang/bagian";
import JemputSopir, { keGudang, keToko } from "./JemputSopir";
import TujuanSopir, { TIBA } from "./TujuanSopir";

const SELESAI = ["delivered", "completed"];
const isiTruk = (p) => [p.jumlah_kiriman > 0 && `${p.jumlah_kiriman} kiriman`, p.jumlah_jemput > 0 && `${p.jumlah_jemput} jemput retur`].filter(Boolean).join(", ");

const diTruk = (j) => keGudang(j) || keToko(j);
/** "tinggal 1 dari 2 roll" bila gudang baru memindai sebagian. */
const tinggal = (j) => { const semua = (j.barang || []).reduce((n, b) => n + (b.rolls || 0), 0); const n = j.di_truk.gudang + j.di_truk.toko; return n < semua ? `, tinggal ${n} dari ${semua} roll` : ""; };

/** Perjalanan milik sopir ini yang belum selesai, yang paling dekat lebih dulu. Semua tujuan sudah didatangi tetapi barang
 * returnya masih di truk = tetap tampil sampai gudang memindai roll terakhirnya atau barangnya kembali ke pelanggan. */
export function usePerjalananSaya(user) {
  const muat = useMuat("/logistics/perjalanan", { params: { page_size: 50, saya: true }, topik: ["logistics"] });
  const milik = muat.baris.filter((p) => p.driver_user_id === user?.id);
  return { muat, jalan: milik.filter((p) => ["disusun", "berangkat"].includes(p.status) || (p.status === "selesai" && p.jemput.some(diTruk)))
    .sort((a, b) => (a.status === b.status ? String(a.tanggal).localeCompare(String(b.tanggal)) : a.status === "berangkat" ? -1 : 1)) };
}

export function DaftarPerjalanan({ muat, jalan, onBuka }) {
  if (!jalan.length && !muat.galat) return null;
  return (
    <section className="space-y-2" data-testid="sopir-perjalanan">
      <Judul>Perjalanan saya</Judul>
      <Keadaan muat={muat} apa="perjalanan" jumlah={jalan.length} testId="sopir-perjalanan-daftar">
        {jalan.map((p) => (
          <KartuKerja key={p.id} testId={`sopir-jalan-${p.id}`} className={muat.segar(p.id)} onBuka={() => onBuka(p.id)}
            judul={p.tanggal === todayWib() ? "Hari ini" : formatDate(p.tanggal) || "Tanggal belum ditentukan"} lencana={p.status === "selesai" ? <StatusBadge tone="warning" label={p.jemput.some(keToko) ? "Kembalikan ke pelanggan" : "Bawa ke gudang"} /> : <StatusBadge domain="perjalanan" status={p.status} />}
            keterangan={[isiTruk(p), (p.kota || []).join(", "), [p.vehicle_plate, p.number].filter(Boolean).join(" · ")]} />))}
      </Keadaan>
    </section>
  );
}

/** Tujuan sesudah berangkat: yang masih harus didatangi, urut rute. */
function Tujuan({ p, onKirim, onJemput }) {
  const alamat = Object.fromEntries(p.muatan.map((m) => [m.order_id, m]));
  const kiriman = [...p.pengiriman].sort((a, b) => (alamat[a.order_id]?.urut || 99) - (alamat[b.order_id]?.urut || 99));
  const nanti = kiriman.filter((d) => d.status === "in_transit"); const gagal = kiriman.filter((d) => d.status === "failed");
  const jemput = p.jemput.filter((j) => j.status === "rencana");
  const beres = kiriman.filter((d) => SELESAI.includes(d.status)); const dibawa = p.jemput.filter((j) => j.status !== "rencana");
  const lepas = dibawa.filter((j) => j.status === "dibawa" && !diTruk(j)); const dikembalikan = lepas.filter((j) => j.dikembalikan_pada); const diterima = lepas.filter((j) => !j.dikembalikan_pada);
  const kartu = (d, utama = false) => (
    <KartuKerja key={d.id} testId={`sopir-tujuan-${d.id}`} judul={d.customer_name} onBuka={() => onKirim(d.id)}
      lencana={(d.positions || []).some((x) => x.note === TIBA) && d.status === "in_transit" ? <StatusBadge tone="info" label="Sudah tiba" /> : <StatusBadge domain="delivery" status={d.status} />}
      keterangan={[d.destination && <span key="a" className="flex items-start gap-1"><MapPin size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{d.destination}</span>,
        [...new Set(d.shipment_nos || [])].join(", "), d.pod?.receiver_name && `Diterima ${d.pod.receiver_name}`, d.fail_reason]}
      aksi={utama ? <Button jenis="utama" className="btn-touch" onClick={() => onKirim(d.id)} testId="sopir-tujuan-berikut">Buka tujuan ini</Button> : null} />);
  return (
    <>
      <div className="m-card p-3"><Kemajuan sudah={beres.length + gagal.length + dibawa.length} total={kiriman.length + p.jemput.length} satuan="tujuan" testId="sopir-kemajuan" /></div>
      {nanti.length > 0 && <section className="space-y-2"><Judul>Diantar</Judul>{nanti.map((d, i) => kartu(d, i === 0))}</section>}
      {jemput.length > 0 && <section className="space-y-2"><Judul>Jemput barang retur</Judul>
        {jemput.map((j) => <KartuKerja key={j.return_id} testId={`sopir-jemput-${j.return_id}`} judul={j.customer_name} onBuka={() => onJemput(j.return_id)}
          lencana={<StatusBadge domain="jemput_retur" status={j.status} />} keterangan={[j.alamat, barangTeks(j.barang), j.return_number]} />)}</section>}
      {dibawa.some(keToko) && <section className="space-y-2" data-testid="sopir-kembalikan"><Judul>Kembalikan ke pelanggan</Judul>
        {dibawa.filter(keToko).map((j) => <KartuKerja key={j.return_id} testId={`sopir-kembali-${j.return_id}`} judul={j.customer_name} onBuka={() => onJemput(j.return_id)}
          lencana={<StatusBadge tone="warning" label="Retur ditolak" />} keterangan={[j.alamat, `${barangTeks(j.barang)}${tinggal(j)}`, j.return_number]} />)}</section>}
      {(gagal.some((d) => !d.digantikan) || dibawa.some(keGudang)) && (
        <section className="m-card space-y-1 p-3" data-testid="sopir-bawa-balik">
          <p className="kn-hp-title flex items-center gap-2"><RotateCcw size={18} aria-hidden="true" />Bawa ke gudang</p>
          {gagal.filter((d) => !d.digantikan).map((d) => <p key={d.id} className="kn-hp-info">{d.customer_name}: {[...new Set(d.shipment_nos || [])].join(", ")} (gagal kirim)</p>)}
          {dibawa.filter(keGudang).map((j) => <p key={j.return_id} className="kn-hp-info">{j.customer_name}: retur {j.return_number}, {barangTeks(j.barang)}{tinggal(j)}{j.posisi?.tujuan ? `. Antar ke ${j.posisi.tujuan}` : ""}</p>)}
        </section>)}
      {dikembalikan.length > 0 && (
        <section className="m-card space-y-1 p-3" data-testid="sopir-retur-dikembalikan">
          <p className="kn-hp-title">Retur sudah dikembalikan</p>
          {dikembalikan.map((j) => <p key={j.return_id} className="kn-hp-info">{j.return_number}, {j.customer_name}</p>)}
        </section>)}
      {diterima.length > 0 && (
        <section className="m-card space-y-1 p-3" data-testid="sopir-retur-diterima">
          <p className="kn-hp-title">Retur sudah diterima gudang</p>
          {diterima.map((j) => <p key={j.return_id} className="kn-hp-info">{j.return_number}, {j.customer_name}{j.posisi ? `: ${j.posisi.teks}` : ""}</p>)}
        </section>)}
      {beres.length + gagal.length > 0 && <section className="space-y-2"><Judul>Sudah didatangi</Judul>{[...beres, ...gagal].map((d) => kartu(d))}</section>}
    </>
  );
}

/** Sebelum berangkat: isi truk per tujuan dan per surat jalan. */
const IsiTruk = ({ p }) => (
  <section className="space-y-2"><Judul>Isi truk, urut tujuan</Judul>
    {p.muatan.map((m, i) => (
      <KartuKerja key={m.id} testId={`sopir-muatan-${m.id}`} judul={`${i + 1}. ${m.customer_name}`} pt={m.entity_id} namaPt={m.entity_name}
        lencana={m.surat || m.surat_jalan.length ? null : <StatusBadge tone="warning" label="Belum siap" />} keterangan={[m.alamat_ringkas || m.tujuan, kalimatUlang(m), !m.surat_jalan.length && (m.surat ? `${m.surat.nomor}, ${m.surat.roll} roll` : barangTeks(m.barang))]}>
        {m.surat_jalan.map((s) => <span key={s.id} className="mt-1 block border-t border-kn-divider pt-1" data-testid={`sopir-sj-${s.id}`}>
          <span className="block kn-hp-info font-semibold">{s.shipment_no}{s.qty_rolls ? `, ${formatQty(s.qty_rolls)} roll` : ""}</span>
          <span className="block kn-hp-support">{barangTeks(s.barang)}</span></span>)}
        {(m.kurang || []).length > 0 && <span className="mt-1 block border-t border-kn-divider pt-1 kn-hp-info" data-testid={`sopir-kurang-${m.id}`}><span className="block font-semibold">Belum dimuat</span><KurangMuat rows={m.kurang} /></span>}
      </KartuKerja>))}
    {p.jemput.map((j) => <KartuKerja key={j.return_id} judul={`Jemput retur: ${j.customer_name}`} keterangan={[j.alamat, barangTeks(j.barang), j.return_number]} />)}
  </section>
);

export default function PerjalananSopir({ id, user, onTutup, onBerubah }) {
  const muat = useMuat(`/logistics/perjalanan/${id}`, { topik: ["logistics"] });
  const [buka, setBuka] = useState(null);       // { kirim: id } | { jemput: id }
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const p = muat.data?.id ? muat.data : null;
  const segarkan = async () => { await muat.muat({ quiet: true }); onBerubah?.(); };
  const jalan = async (nama, fn, kabar) => {
    setSibuk(nama); setGalat("");
    try { const r = await fn(); if (r !== null) notifySuccess(kabar); await segarkan(); } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); }
    setSibuk("");
  };
  const l = useLangkah(p, { segar: () => muat.muat({ quiet: true }), onChanged: onBerubah });
  if (buka?.kirim) return <TujuanSopir id={buka.kirim} user={user} onTutup={() => setBuka(null)} onBerubah={segarkan} />;
  const j = p && buka?.jemput && p.jemput.find((x) => x.return_id === buka.jemput);
  if (j) return <JemputSopir perjalananId={p.id} j={j} onTutup={() => setBuka(null)} onBerubah={segarkan} />;
  const obrolan = p && <Obrolan tipe="perjalanan_kirim" id={p.id} judul="Obrolan perjalanan ini" />;
  const perluFoto = p?.mode === "own_fleet" && p.muatan.length > 0 && !p.photos.length;
  const hanyaJemput = Boolean(p && !p.muatan.length && p.jemput.length);
  return (
    <Subhalaman judul={p?.number || "Perjalanan"} onTutup={onTutup} testId="sopir-perjalanan-rinci">
      <Keadaan muat={muat} apa="perjalanan" testId="sopir-perjalanan-isi">
        {p && (<>
          <p className="kn-hp-support">{[formatDate(p.tanggal), p.vehicle_plate, isiTruk(p)].filter(Boolean).join(" · ")}</p>
          {p.gudang_asal && <p className="kn-hp-info">Ambil barang di {p.gudang_asal}</p>}
          {p.catatan && <p className="notice-bar" data-testid="sopir-catatan">{p.catatan}</p>}
          <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="sopir-perjalanan-galat" />
          <ErrorNotice message={l.galat} onDismiss={() => l.setGalat("")} testId="sopir-berangkat-galat" />
          {p.status === "disusun" ? (<>
            {hanyaJemput ? null : <p className="notice-bar warning" data-testid="sopir-tunggu">{p.muatan.length && p.muatan.every((m) => m.surat || m.surat_jalan.length) ? "Menunggu petugas gudang menekan Berangkat. Daftar tujuan terbuka sesudah itu." : "Menunggu gudang menyiapkan barangnya."}</p>}
            <IsiTruk p={p} />
            {obrolan}
            {perluFoto && <TombolBawah testId="sopir-bawah"><TombolFoto testId="sopir-foto-muat" onFoto={([f]) => jalan("foto", () => unggahFoto(id, f), "Foto muat tersimpan.")}>{sibuk === "foto" ? "Menyimpan foto…" : "Foto muatan"}</TombolFoto></TombolBawah>}
            {hanyaJemput && <TombolBawah testId="sopir-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={l.sibuk === "utama"} disabled={!l.boleh} onClick={l.utama} testId="sopir-berangkat">Berangkat</Button></TombolBawah>}
          </>) : (<>
            {p.belum_tuntas && <p className="notice-bar warning" data-testid="sopir-belum-tuntas">Keberangkatannya belum selesai dicatat. Minta petugas gudang menekan Lanjutkan.</p>}
            <Tujuan p={p} onKirim={(x) => setBuka({ kirim: x })} onJemput={(x) => setBuka({ jemput: x })} />
            {obrolan}
          </>)}
        </>)}
      </Keadaan>
    </Subhalaman>
  );
}
