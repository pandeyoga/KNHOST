/**
 * PerjalananRinci — satu pengiriman: surat jalan yang dibawa, isi rollnya, foto muat, dan SATU langkah berikutnya yang ditentukan server
 * (`berangkat.jsx`). Yang menghalangi disebut beserta jalan keluarnya: kiriman yang ditahan bisa dikeluarkan, muatan yang kurang disebut rollnya,
 * dan yang gagal kirim bisa dibawa truk lain atau dikembalikan ke gudang.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, PackageCheck, Printer, ScanLine } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import LoadingLine from "../../../components/LoadingLine";
import { PosisiSel } from "../../../components/PosisiRetur";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { can, canCurrent, categoryOf } from "../../../config/roles";
import { useLive } from "../../../hooks/useLiveList";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { API } from "../../../services/apiClient";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import { cetakPdf } from "../../documents/cetakDokumen";
import Obrolan from "../../kerja/Obrolan";
import { TOPIK_JALAN, perBarang, ukuran } from "../../wms/alur/alurKirim";
import LoadingCheckPanel from "../../wms/LoadingCheckPanel";
import { CekBerjalan, Ditahan, TanpaTag } from "../../wms/muat/PenahanMuat";
import DeliveryPhoto from "../DeliveryPhoto";
import PickupHandoverPanel from "../PickupHandoverPanel";
import { TandaKirim } from "../../orders/kiriman/PosisiPesanan";
import OngkirForm from "./OngkirForm";
import { namaPenanggung } from "../../../utils/rencanaKirim";
import PerjalananForm, { kurirKini } from "./PerjalananForm";
import { LangkahEkspedisi, ResiSurat, SampaiForm } from "./ekspedisiKirim";
import useLangkah, { belumDimuat, isiPengiriman, kalimatCatat, KurangMuat, suratMuatan } from "./berangkat";
import { barangTeks, batalkanSJ, rollTampil, satuPerjalanan, serahkanAmbil, tanggal } from "./rencanaApi";

/** Gagal di truk ini dan belum diteruskan: barangnya masih di sopir atau sudah dibawa kembali. */
const menungguUlang = (m) => m.hasil?.keadaan === "gagal" && !m.hasil.lanjutan;
const sebutSurat = (s) => (s.pindah ? "Surat jalan ini sekarang dibawa truk lain." : s.dikirim_ulang ? "Gagal kirim sebelumnya, dibawa lagi dengan surat jalan yang sama." : "");

/** Surat jalan yang sudah disiapkan: bisa dicetak dan dibawa sopir, berlaku saat Berangkat. `tanda` = pembedanya dari surat yang dikirim ulang. */
function SuratSiap({ m, tahap, tanda, onGalat }) {
  const [sibuk, setSibuk] = useState(false);
  const [buka, setBuka] = useState(false);
  const s = m.surat;
  const cetak = async () => { setSibuk(true); try { await cetakPdf({ doc_type: "surat_jalan_siap", source_id: m.id, number: s.nomor }); } catch (e) { onGalat(apiErrorText(e, "Surat jalannya belum bisa dicetak. Coba lagi.")); } setSibuk(false); };
  const rolls = m.rolls || [];
  const naik = rolls.filter((r) => r.dipindai).length;
  return (
    <div className="grid gap-1.5 rounded-lg bg-kn-neutral-soft p-2.5 text-fs-13" data-testid={`rinci-surat-${m.urut}`}>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1"><b>{s.nomor}</b>{tanda && <StatusBadge tone="info" label={tanda} />}{s.cetakan > 1 && <span className="text-kn-text-2">cetakan ke-{s.cetakan}</span>}<StatusBadge tone={s.berlaku ? "success" : "neutral"} label={s.berlaku ? "Berlaku" : s.lama ? "Surat lama, sudah tercatat" : tahap === "surat_jalan" ? "Berlaku sesudah diterbitkan" : tahap === "serahkan" ? "Berlaku saat diserahkan" : "Berlaku saat berangkat"} /></p>
      <p className="tabular-nums"><b>{s.roll} roll</b>{s.jumlah?.length ? `, ${ukuran(s.jumlah)}` : ""}{naik > 0 && tahap ? `. ${naik} dari ${rolls.length} roll sudah dicek naik truk` : ""}</p>
      {buka && <ul className="grid gap-0.5" data-testid={`rinci-roll-${m.urut}`}>{perBarang(rolls, new Set()).map((k) => <li key={k.pid}><span className="font-medium">{k.nama}:</span> {k.rolls.map((r) => `${r.roll_no} (${formatQty(r.panjang)} ${r.satuan})`).join(", ")}</li>)}</ul>}
      {!s.berlaku && rolls.some((r) => r.dimuat === false) && <p className="text-kn-warning-text">{rolls.filter((r) => r.dimuat === false).map((r) => r.roll_no).join(", ")} dipilih tetapi tidak naik truk.</p>}
      <div className="flex flex-wrap items-center gap-2">
        {s.cetak && canCurrent("document", "print") && <Button kecil icon={Printer} sibuk={sibuk} onClick={cetak} testId={`rinci-cetak-${m.urut}`}>Cetak surat jalan</Button>}
        {rolls.length > 0 && <Button kecil jenis="teks" aria-expanded={buka} onClick={() => setBuka((x) => !x)} testId={`rinci-lihat-roll-${m.urut}`}>{buka ? "Tutup daftar roll" : "Lihat roll"}</Button>}
      </div>
    </div>
  );
}

function KirimanBaris({ m, p, currentUser, canManage, bolehCek, onCek, onBatal, onKeluarkan, onUlang, onGalat, onResi, onBerubah, sibuk }) {
  const disusun = p.status === "disusun";
  const { ada, siap, tanda } = suratMuatan(m);
  const kurang = belumDimuat(m);
  return (
    <li className="grid gap-1.5 border-t border-kn-divider py-3 first:border-t-0 first:pt-0" data-testid={`rinci-muatan-${m.urut}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-fs-14 font-medium text-kn-text">{m.urut}. {m.customer_name}</span>
        {!disusun && <StatusBadge domain="kiriman" status={m.keadaan || "batal"} />}
        <span className="ml-auto flex items-center gap-1">
          {bolehCek && disusun && m.surat && !m.surat.lama && !m.cek && <Button kecil icon={ScanLine} testId={`rinci-cek-${m.urut}`} onClick={() => onCek(m)}>Cek muat</Button>}
          {canManage && disusun && !m.surat?.berlaku && p.muatan.length + (p.jemput || []).length > 1 && <Button kecil jenis="teks" disabled={sibuk} testId={`rinci-keluarkan-${m.urut}`} onClick={() => onKeluarkan(m)}>Keluarkan</Button>}
        </span>
      </div>
      <p className="text-fs-12 text-kn-text-2">{[m.order_number, m.dari > 1 ? `kiriman ${m.ke} dari ${m.dari}` : "", m.entity_name, m.alamat_ringkas || m.tujuan].filter(Boolean).join(", ")}</p>
      {p.mode === "expedition" && <p className="text-fs-12 text-kn-text-2" data-testid={`rinci-layanan-${m.urut}`}>{[m.layanan ? `Layanan ${m.layanan}` : "Layanan belum dipilih", `ongkir ${namaPenanggung(m.ditanggung).toLowerCase()}`].join(", ")}</p>}
      <TandaKirim selalu posisi={m.posisi} sebut="Pesanannya: " testId={`rinci-posisi-${m.urut}`} />
      {m.ada === false && <p className="text-fs-13 text-kn-warning-text">Kiriman ini sudah diubah sales. Keluarkan dari pengiriman ini.</p>}
      {m.tahan && <p className="notice-bar danger" data-testid={`rinci-tahan-${m.urut}`}><span><b>Ditahan.</b> {m.tahan.kalimat}</span></p>}
      {disusun && bolehCek && <CekBerjalan cek={m.cek} onLanjut={() => onCek(m)} onBerubah={onBerubah} testId={`rinci-cek-berjalan-${m.urut}`} />}
      {disusun && <TanpaTag isi={m.tanpa_tag} onBerubah={onBerubah} testId={`rinci-tanpa-tag-${m.urut}`} />}
      {m.hasil?.keadaan === "gagal" && <p className="text-fs-13 text-kn-danger-text" data-testid={`rinci-gagal-${m.urut}`}>{[`Gagal kirim: ${m.hasil.alasan || "tanpa alasan"}`, m.hasil.lanjutan].filter(Boolean).join(". ").replace(/\.\.$/, ".")}</p>}
      {!ada.length && !siap && <p className="text-fs-13 text-kn-text">{barangTeks(m.barang)}{disusun && <span className="block text-kn-warning-text">Rollnya belum dipilih. Tekan Ubah pengiriman sesudah barangnya tiba.</span>}</p>}
      {ada.map((s) => (
        <div key={s.id} className="grid gap-1.5 rounded-lg bg-kn-neutral-soft p-2.5" data-testid={`rinci-sj-${s.id}`}>
          <p className="text-fs-13 text-kn-text"><b>{s.shipment_no}</b>, {s.qty_text}{s.qty_rolls ? `, ${formatQty(s.qty_rolls)} roll` : ""}{tanda(s) && <StatusBadge className="ml-2" tone={s.dikirim_ulang ? "warning" : "info"} label={tanda(s)} />}</p>
          {(s.barang || []).length > 1 && <p className="text-fs-12 text-kn-text-2">{barangTeks(s.barang)}</p>}
          {sebutSurat(s) && <p className="text-fs-12 text-kn-text-2">{sebutSurat(s)}</p>}
          {s.kirim && !s.pindah && <ResiSurat kirim={s.kirim} bolehIsi={canManage} onSelesai={onResi} testId={`rinci-resi-${s.id}`} />}
          <div className="flex flex-wrap items-center gap-2">
            <DocumentActionsBar docType="shipment" sourceId={s.id} entityId={m.entity_id} number={s.shipment_no} label="Surat Jalan" esignable compact currentUser={currentUser} />
            {canManage && s.bisa_dibatalkan && <Button kecil jenis="teks" disabled={sibuk} testId={`rinci-sj-batal-${s.id}`} onClick={() => onBatal(s)}>Batalkan surat jalan</Button>}
          </div>
        </div>))}
      {siap && <SuratSiap m={m} tahap={p.tombol?.aksi} tanda={tanda(siap)} onGalat={onGalat} />}
      {kurang.length > 0 && (
        <div className="grid gap-1 text-fs-13" data-testid={`rinci-kurang-${m.urut}`}>
          <p className="font-medium text-kn-text">{disusun ? "Belum dimuat" : "Tidak ikut, kembali ke Siap dimuat"}</p><KurangMuat rows={kurang} testId={`rinci-kurang-isi-${m.urut}`} /></div>)}
      {canManage && menungguUlang(m) && (
        <div className="flex flex-wrap items-center gap-2" data-testid={`rinci-ulang-${m.urut}`}>
          <Button kecil jenis="utama" disabled={sibuk} testId={`rinci-ulang-tombol-${m.urut}`} onClick={() => onUlang(m)}>Kirim ulang dengan truk lain</Button>
          <span className="text-fs-12 text-kn-text-2">Barangnya kembali ke gudang? Batalkan surat jalannya.</span></div>)}
    </li>
  );
}

/** Pengiriman yang diambil pelanggan → bentuk yang dibaca panel serah terimanya. */
export const keAmbil = (p) => ({ status: p.status === "disusun" ? "prepared" : p.status, pickup_code: p.kode_ambil || "", customer_name: p.muatan[0]?.customer_name, order_number: p.muatan[0]?.order_number, pickup_date: p.tanggal, receiver_phone: p.muatan[0]?.telepon || "" });

export function SerahDenganKode({ p, l, canUpdate, canManage, onSelesai }) {
  const surat = l.aksi === "surat_jalan";
  return <PickupHandoverPanel d={keAmbil(p)} canUpdate={canUpdate} canManage={canManage} mati={!l.boleh} tombol={l.label || "Serahkan"} onDone={onSelesai}
    kabar={surat ? "Surat jalan terbit. Barangnya boleh lewat gerbang, lalu tekan Serahkan." : "Barang diserahkan. Kodenya cocok."}
    kirim={(f) => serahkanAmbil(p.id, { kode: f.pickup_code.trim(), nama_pengambil: f.picker_name.trim(), no_identitas: f.picker_id_no.trim(), catatan: f.note.trim(), tahap: surat ? "surat_jalan" : "serahkan", ...(rollTampil(p) ? { roll_ids: rollTampil(p) } : {}) })}
    tanya={(f) => ({ title: surat ? "Terbitkan surat jalannya?" : "Serahkan barang ke pengambil?", confirmLabel: l.label || "Serahkan",
      message: `Diambil ${f.picker_name}${f.picker_id_no ? ` (identitas ${f.picker_id_no})` : ""}. ${kalimatCatat(p)}` })} />;
}

export default function PerjalananRinci({ id, currentUser, canManage = false, canUpdate = false, onClose, onChanged }) {
  const [p, setP] = useState(null);
  const [galatMuat, setGalatMuat] = useState("");
  const [ubah, setUbah] = useState(false);
  const [ongkir, setOngkir] = useState(false);
  const [ulang, setUlang] = useState(null);
  const [sampai, setSampai] = useState(null);     // [{ id, surat_jalan, nama }] yang akan ditandai sampai
  const [cek, setCek] = useState(null);           // muatan yang sedang dicek muat
  const foto = useRef(null);
  const muat = useCallback(async () => {
    try { setP(await satuPerjalanan(id)); setGalatMuat(""); } catch (e) { setGalatMuat(apiErrorText(e, "Pengiriman ini belum bisa dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  useLive(TOPIK_JALAN, muat, { anyEntity: true });
  const l = useLangkah(p, { segar: muat, onChanged });
  const batalSJ = async (s) => {
    const alasan = await askReason({ title: `Batalkan surat jalan ${s.shipment_no}?`, message: "Barangnya kembali ke gudang untuk pesanan yang sama. Surat jalan pengganti memakai nomor baru.", confirmLabel: "Batalkan surat jalan", danger: true });
    if (alasan) await l.jalankan("sj", () => batalkanSJ(s.id, alasan), `Surat jalan ${s.shipment_no} dibatalkan.`);
  };
  const disusun = p?.status === "disusun";
  const ambil = p?.mode === "diambil";
  const ekspedisi = p?.mode === "expedition";
  // Surat jalan yang masih dibawa kurir ini; yang gagal lalu diteruskan truk lain tidak ikut dihitung.
  const suratKurir = ekspedisi ? p.muatan.flatMap((m) => (m.surat_jalan || []).filter((s) => s.kirim && !s.pindah).map((s) => ({ ...s.kirim, surat_jalan: s.shipment_no, nama: m.customer_name, berangkat: p.berangkat_pada }))) : [];
  const penyerah = (p?.timeline || []).filter((x) => x.aksi === "berangkat").pop()?.oleh;
  const belumSampai = suratKurir.filter((k) => k.status === "in_transit");
  const petugas = canUpdate && categoryOf(currentUser?.role) !== "sopir";      // Berangkat ditekan Transit atau logistik, bukan sopir
  const bolehCek = Boolean(p?.warehouse_id) && can(currentUser?.permissions || {}, "wms", "update");
  const berlaku = (p?.muatan || []).some((m) => m.surat?.berlaku);
  const adaSJ = (p?.muatan || []).some((m) => (m.surat_jalan || []).length > 0);
  const menu = [
    disusun && canManage && !ambil && { key: "ubah", label: "Ubah pengiriman", disabled: berlaku, title: berlaku ? "Surat jalannya sudah berlaku." : "", onClick: () => setUbah(true), testId: "perjalanan-ubah" },
    p?.bisa_catat_ongkir && canManage && !ekspedisi && { key: "ongkir", label: "Catat ongkir", onClick: () => setOngkir(true), testId: "perjalanan-ongkir" },
    disusun && canManage && { key: "batal", label: "Batalkan pengiriman", bahaya: true, disabled: berlaku, title: berlaku ? "Surat jalannya sudah berlaku. Batalkan surat jalannya dulu." : "", onClick: l.batal, testId: "perjalanan-batal" },
  ].filter(Boolean);
  const pilihFoto = () => foto.current?.click();
  const langkah = Boolean(p && l.aksi && !ambil && petugas && (disusun || l.lanjut));
  return (
    <DetailPopup open onClose={onClose} title={p?.number || "Pengiriman"} testId="perjalanan-rinci" maxWidth="max-w-3xl" subtitle={p ? [...new Set([p.mode_label, tanggal(p.tanggal), p.armada])].filter(Boolean).join(", ") : ""} busy={l.sibuk === "utama"}
      badges={p && <StatusBadge domain="perjalanan" status={p.status} label={p.status_label} testId="perjalanan-rinci-status" />}
      actions={menu.length ? <RowMenu label="Aksi lain pengiriman" testId="perjalanan-menu" items={menu} /> : null}
      footer={canManage && belumSampai.length > 0 && !langkah ? <Button jenis="utama" icon={PackageCheck} onClick={() => setSampai(belumSampai)} testId="perjalanan-sampai">{belumSampai.length > 1 ? `Tandai ${belumSampai.length} surat jalan sampai` : "Tandai sampai"}</Button> : langkah ? (<>
        {l.sebab && !l.perluFoto && <span className="mr-auto min-w-0 text-fs-13 text-kn-warning-text" role="status" data-testid="perjalanan-sebab">{l.sebab}</span>}
        {l.perluFoto && <Button jenis="utama" icon={Camera} sibuk={l.sibuk === "foto"} onClick={pilihFoto} testId="perjalanan-foto">Foto muat</Button>}
        <Button jenis={l.perluFoto ? "biasa" : "utama"} sibuk={l.sibuk === "utama"} disabled={!l.boleh || l.perluFoto || Boolean(l.sibuk)} title={l.perluFoto ? "Ambil foto muatnya dulu" : l.sebab || undefined} onClick={l.utama} testId="perjalanan-berangkat">{l.label}</Button>
      </>) : null}>
      {galatMuat && <ErrorNotice message={galatMuat} onRetry={muat} testId="perjalanan-rinci-galat-muat" />}
      <ErrorNotice message={l.galat} onDismiss={() => l.setGalat("")} testId="perjalanan-rinci-galat" />
      {!p && !galatMuat && <LoadingLine />}
      {p && (
        <div className="grid grid-cols-1 gap-4">
          {l.ditahan.length > 0 && <ul className="grid gap-2" data-testid="perjalanan-ditahan">{l.ditahan.map((x) => { const m = p.muatan.find((y) => y.id === x.muatan_id); return (
            <li key={x.muatan_id}><Ditahan x={x} m={m} l={l} bolehCek={bolehCek} bolehKeluar={canManage} onCek={setCek} onBerubah={muat} testId={`perjalanan-ditahan-${m?.urut || x.muatan_id}`} keluarTestId={`perjalanan-keluarkan-${m?.urut}`} /></li>); })}</ul>}
          {ekspedisi && p.status !== "batal" && <LangkahEkspedisi diserahkan={p.berangkat_pada} surat={suratKurir} testId="perjalanan-langkah" />}
          <p className="text-fs-13 text-kn-text" data-testid="perjalanan-gudang">{[p.gudang_asal && `Dimuat di ${p.gudang_asal}`, isiPengiriman(p), ekspedisi && penyerah && `Diserahkan ${penyerah}`].filter(Boolean).join(". ")}</p>
          {disusun && p.peringatan_gerbang && <p className="notice-bar warning" data-testid="perjalanan-peringatan-gerbang"><span>{p.peringatan_gerbang}</span></p>}
          {p.catatan && <p className="text-fs-13 text-kn-text">Catatan: {p.catatan}</p>}
          {ambil && disusun && <SerahDenganKode p={p} l={l} canUpdate={petugas} canManage={canManage} onSelesai={async (pesan) => { notifySuccess(pesan); await muat(); onChanged?.(); }} />}
          {ambil && disusun && l.sebab && <p className="text-fs-13 text-kn-warning-text" role="status" data-testid="perjalanan-sebab">{l.sebab}</p>}
          <ol className="grid grid-cols-1">
            {p.muatan.map((m) => <KirimanBaris key={m.id} m={m} p={p} currentUser={currentUser} canManage={canManage} bolehCek={bolehCek} onCek={setCek} onBerubah={muat} onBatal={batalSJ} onKeluarkan={l.keluarkan} onUlang={setUlang} onGalat={l.setGalat} onResi={async () => { await muat(); onChanged?.(); }} sibuk={Boolean(l.sibuk)} />)}
          </ol>
          {ekspedisi && p.bisa_catat_ongkir && canManage && (
            <section className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-kn-neutral-soft px-3 py-2.5 text-fs-13" aria-label="Biaya kirim" data-testid="perjalanan-biaya">
              <span><span className="block text-fs-12 text-kn-text-2">Biaya kirim</span><b className="font-semibold">{{ tercatat: "Sudah dicatat", langsung: "Dibayar pelanggan langsung ke ekspedisi" }[p.ongkir] || "Belum diisi, menunggu tagihan ekspedisi"}</b></span>
              {p.ongkir !== "tercatat" && <Button kecil jenis={p.ongkir === "langsung" ? "teks" : "biasa"} onClick={() => setOngkir(true)} testId="perjalanan-ongkir">{p.ongkir === "langsung" ? "Ternyata kita yang membayar" : "Isi biaya"}</Button>}
            </section>)}
          {p.jumlah_lain > 0 && <p className="text-fs-13 text-kn-text-2" data-testid="rinci-lain">{p.jumlah_lain} tujuan lain di kendaraan ini milik PT atau sales lain.</p>}
          {p.surat_batal?.length > 0 && (
            <section className="grid gap-1 border-t border-kn-divider pt-3 text-fs-13" aria-label="Nomor surat yang batal" data-testid="rinci-surat-batal">
              <h4 className="font-semibold text-kn-text">Nomor surat yang batal</h4>
              {p.surat_batal.map((s) => <p key={s.nomor} className="text-kn-text-2">{[s.nomor, s.order_number, s.sebab, s.oleh, formatDateTime(s.pada)].filter(Boolean).join(", ")}</p>)}
            </section>)}
          {(p.jemput || []).length > 0 && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Jemput barang retur" data-testid="rinci-jemput">
              <h4 className="text-fs-13 font-semibold text-kn-text">Jemput barang retur</h4>
              {p.jemput.map((j) => (
                <div key={j.return_id} className="flex flex-wrap items-start justify-between gap-2 text-fs-13" data-testid={`rinci-jemput-${j.return_id}`}>
                  <span className="min-w-0"><span className="block font-medium text-kn-text">{j.customer_name}</span>
                    <span className="block text-fs-12 text-kn-text-2">{[j.return_number, j.alamat, barangTeks(j.barang), j.catatan].filter(Boolean).join(", ")}</span>
                    {j.posisi && <span className="block text-fs-13"><PosisiSel posisi={j.posisi} testId={`rinci-jemput-posisi-${j.return_id}`} /></span>}</span>
                  <StatusBadge domain="jemput_retur" status={j.status} /></div>))}
            </section>)}
          {adaSJ && !ambil && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Surat rekap">
              <h4 className="text-fs-13 font-semibold text-kn-text">Surat rekap semua surat jalan</h4>
              <DocumentActionsBar docType="trip_recap" sourceId={p.id} number={p.number} entityId={p.entity_ids?.length === 1 ? p.entity_ids[0] : undefined} label="Surat Rekap Perjalanan" esignable currentUser={currentUser} />
            </section>)}
          {!ambil && ((p.photos || []).length > 0 || (disusun && petugas)) && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Foto muat">
              <h4 className="text-fs-13 font-semibold text-kn-text">Foto muat{ekspedisi ? ", boleh kosong" : ""}</h4>
              <div className="flex flex-wrap items-center gap-2">
                {p.photos.map((f) => <div key={f.id} className="h-20 w-20 overflow-hidden rounded-lg"><DeliveryPhoto url={`${API}/logistics/perjalanan/${p.id}/foto/${f.id}`} alt={`Foto ${f.kind === "jemput" ? "jemput retur" : "muat"} ${p.number}`} /></div>)}
                {disusun && petugas && !l.perluFoto && <Button kecil icon={Camera} sibuk={l.sibuk === "foto"} onClick={pilihFoto} testId="perjalanan-tambah-foto">{p.photos.length ? "Tambah foto" : "Ambil foto"}</Button>}
              </div>
            </section>)}
          <Obrolan tipe="perjalanan_kirim" id={p.id} judul="Obrolan pengiriman ini" />
          <input ref={foto} type="file" accept="image/*" capture="environment" className="hidden" data-testid="perjalanan-foto-berkas" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) l.foto(f); }} />
        </div>)}
      {cek && <DetailPopup open onClose={() => { setCek(null); muat(); }} title={`Cek muat ${cek.order_number}`} subtitle={[p.number, cek.customer_name].join(", ")} testId="rinci-cek-muat" maxWidth="max-w-3xl">
        <LoadingCheckPanel orderId={cek.order_id} warehouseId={p.warehouse_id} rencanaId={cek.rencana_id} perjalananId={p.id} onStatus={() => {}} /></DetailPopup>}
      {ongkir && <OngkirForm sumber={{ jenis: "perjalanan", id: p.id, number: p.number }} onClose={() => setOngkir(false)} onSaved={() => { setOngkir(false); muat(); onChanged?.(); }} />}
      {sampai && <SampaiForm kiriman={sampai} onClose={() => setSampai(null)} onSaved={async () => { await muat(); onChanged?.(); }} />}
      {ulang && <PerjalananForm kiriman={[{ ...ulang, kurir: kurirKini(p, ulang), keadaan: "gagal", baris: ulang.semua_barang || ulang.barang }]} gudangId={p.warehouse_id} alasanAwal={`Kirim ulang: ${ulang.hasil.alasan || "gagal kirim"}`}
        onClose={() => setUlang(null)} onSaved={() => { setUlang(null); muat(); onChanged?.(); }} />}
      {ubah && <PerjalananForm perjalanan={p} onClose={() => setUbah(false)} onSaved={() => { setUbah(false); muat(); onChanged?.(); }} />}
    </DetailPopup>
  );
}
