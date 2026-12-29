/**
 * PeriksaRoll — periksa satu roll: cacat 4 poin dengan tombol tambah dan kurang, foto cacat, ukuran, grade. Disimpan per roll lalu
 * langsung ke roll berikutnya. Total poin dan usulan grade dari server; petugas yang menetapkan gradenya.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import { GradeLoadNote } from "../../../hooks/useGrades";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import DuaHasil, { BelumDiisi, bawaKeLayar, useJeda } from "../../inspections/DuaHasil";
import IkutTersimpan from "../../inspections/IkutTersimpan";
import { alasanKurang, PUTUSAN_PESANAN } from "../../inspections/hasilPesanan";   // GQ-1
import { KEADAAN as NAMA_KEADAAN, kalimatTahanan } from "../../inspections/isianHasil";
import Qc2FateFields, { qc2Problem, useQc2Spk } from "../../inspections/Qc2FateFields";
import { ChipSaring, Subhalaman, TombolBawah } from "../bersama/bagian";
import RincianCacat from "./RincianCacat";
import { DeretFoto, Penghitung } from "./bagianMutu";
import { cacatPerPoin, jalurPeriksa, kirimanQc, polos, TITIPAN, ubahCacat } from "./isiRoll";
import useIsianRoll from "./useIsianRoll";
import { teksBaku } from "../../../utils/decimalInput";

const KEADAAN = Object.entries(NAMA_KEADAAN).map(([key, label]) => ({ key, label }));
const PUTUSAN = [{ key: "terima", label: "Lolos" }, { key: "tolak", label: "Tidak lolos, tahan" }];
const PUTUSAN_SALES = PUTUSAN_PESANAN.map((p) => ({ key: p.value, label: p.label }));

/** Total poin dan grade usulan menurut server. `null` = belum terbaca (memuat atau tanpa sinyal). */
export function useUsulan(doc, line, cacat) {
  const [usulan, setUsulan] = useState(null);
  const [putus, setPutus] = useState(false);
  const [ulang, setUlang] = useState(0);
  const jumlah = [1, 2, 3, 4].map((p) => cacatPerPoin(cacat, p)).join(",");
  useEffect(() => {   // tersambung lagi: dibaca ulang sendiri, tanpa menunggu petugas menyentuh isiannya
    if (!putus) return undefined;
    const lagi = () => setUlang((n) => n + 1);
    window.addEventListener("online", lagi);
    const t = setInterval(lagi, 10000);
    return () => { window.removeEventListener("online", lagi); clearInterval(t); };
  }, [putus]);
  useEffect(() => {
    let kini = true;
    const [p1, p2, p3, p4] = jumlah.split(",").map(Number);
    const t = setTimeout(() => {
      axios.get(`${API}/inspections/${doc.id}/lines/${line.id}/usulan-grade`, { params: { p1, p2, p3, p4 } })
        .then((r) => { if (kini) { setUsulan(r.data); setPutus(false); } })
        .catch(() => { if (kini) { setUsulan(null); setPutus(true); } });
    }, 250);
    return () => { kini = false; clearTimeout(t); };
  }, [doc.id, line.id, jumlah, ulang]);
  return { usulan, putus };
}

/** Barang apa ini, dan roll ke berapa. */
export function KepalaRoll({ line, urut }) {
  return (
    <div data-testid="hp-periksa-kepala">
      <p className="flex items-baseline justify-between gap-3"><span className="kn-hp-title min-w-0 break-words">{line.article || line.sku || "Barang retur"}</span>
        <span className="kn-hp-support shrink-0" data-testid="hp-periksa-urut">{urut}</span></p>
      <p className="kn-hp-support">{[`${formatQty(line.quantity)} ${line.unit || ""}`.trim(), line.lot && `lot ${line.lot}`, line.dye_lot && `lot celup ${line.dye_lot}`,
        line.gsm_standard && `standar ${formatQty(line.gsm_standard)} g/m²`].filter(Boolean).join(" · ")}</p>
    </div>
  );
}

/** Hasil petugas lain yang belum dipilih, isian yang tertinggal di HP, atau hasil yang masih menunggu sinyal. */
export function CatatanIsian({ f, antre, doc, line, meta, kiriman, sibuk, onSimpan, onTersimpan }) {
  const tahanan = line.hold && doc.kind !== "random_check" ? kalimatTahanan(meta, doc) : "";
  if (f.lain) return (
    <section data-testid="hp-periksa-beda" aria-label="Perlu diperiksa ulang">
      <DuaHasil saya={{ ...kiriman, photos: f.isi.foto }} tercatat={f.lain} jalur={`${API}${jalurPeriksa(doc.id, line.id).replace(/\/inspect$/, "")}`} sibuk={sibuk}
        tahanan={tahanan || (f.lain.ditahan ? kalimatTahanan(meta, doc) : "")} onPakaiSaya={() => onSimpan(true)} onPakaiTercatat={() => { f.pakaiTercatat(); onTersimpan({ tercatat: true }); }}>
        <b>Perlu diperiksa ulang.</b> {f.lain.sendiri ? "Anda sudah memeriksa roll ini dari layar lain." : `${f.lain.by || "Petugas lain"} juga memeriksa roll ini.`} Bandingkan, lalu pilih hasil yang dipakai.</DuaHasil>
    </section>);
  const kabar = f.baruOleh ? <p className="notice-bar info" data-testid="hp-periksa-baru-oleh"><span>{f.baruOleh} baru saja memeriksa roll ini. Ini hasilnya.</span></p>
    : f.fotoHilang > 0 ? <p className="notice-bar warning" data-testid="hp-periksa-foto-hilang"><span>{f.fotoHilang} foto yang belum terkirim sudah tidak ada di HP ini. Ambil ulang fotonya.</span></p>
      : f.lanjutan ? <p className="notice-bar info justify-between gap-2" data-testid="hp-periksa-lanjutan"><span>Isian Anda tadi belum disimpan, jadi dibuka lagi.</span>
        <Button jenis="teks" className="btn-touch shrink-0" onClick={f.mulaiLagi} testId="hp-periksa-mulai-lagi">Buang</Button></p>
        : antre ? <p className={`notice-bar ${antre.galat ? "danger" : "warning"}`} data-testid="hp-periksa-antre"><span>{antre.galat ? `Hasil roll ini belum diterima: ${antre.galat.detail}` : "Hasil roll ini tersimpan di HP dan dikirim begitu ada sinyal. Masih bisa diperbaiki di sini."}</span></p> : null;
  return kabar || tahanan ? <>{kabar}{tahanan && <p className="notice-bar warning" data-testid="hp-periksa-tahanan"><span>{tahanan}</span></p>}</> : null;
}

/** Tombol simpan. Selama ada hasil lain yang belum dipilih, tombol ini hanya membawa ke pilihannya: yang bisa menggantikan hasil itu
 *  cuma tombol di dalam pembanding, jadi ketukan yang sudah terlanjur jatuh di sini tidak menimpa apa pun. */
export function BawahIsian({ f, tombol, sibuk, onSimpan, testId }) {
  const siap = useJeda(f.lain?.at);
  return (
    <TombolBawah testId={`${testId}-bawah`}>
      {f.lain ? <Button className="btn-touch btn-primary-cta" disabled={!siap} onClick={() => bawaKeLayar(document.querySelector('[data-testid="hp-dua-hasil-pilihan"]'), true)} testId="hp-periksa-lihat-beda">Bandingkan dan pilih hasilnya</Button>
        : <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} onClick={() => onSimpan()} testId={`${testId}-simpan`}>{tombol}</Button>}
    </TombolBawah>
  );
}

const Ukuran = ({ label, akhir, nilai, onUbah, contoh, testId }) => (
  <label className="block"><span className="field-label">{label}</span>
    <DecimalInput className="kn-input-touch" value={nilai} onChange={onUbah} placeholder={contoh} suffix={akhir} data-testid={testId} /></label>
);

export default function PeriksaRoll({ user, doc, line, meta, grade, aturan, urut, tombol, antre, onTersimpan, onTutup, pemilih = null }) {
  const f = useIsianRoll({ user, doc, line, bagian: "qc", antre });
  const [rinci, setRinci] = useState(false);
  const { isi, ubah } = f;
  const { usulan, putus } = useUsulan(doc, line, isi.cacat);
  const dua = useQc2Spk(doc, true, line);
  const [galat, setGalat] = useState("");
  const [minta, setMinta] = useState(0);
  const [sibuk, setSibuk] = useState(false);
  const berputusan = aturan.perRoll;
  const gagalPesanan = aturan.isPesanan && isi.putusan === "tolak";      // sales dan gudang membaca alasannya, jadi wajib diisi
  const retur = aturan.isReturnCustomer;
  const banyak = isi.cacat.reduce((n, d) => n + (Number(d.count) || 0), 0);
  const dirinci = isi.cacat.filter((d) => !polos(d)).reduce((n, d) => n + (Number(d.count) || 0), 0);
  const susun = (x) => kirimanQc(x, { berputusan, retur, dua });
  const titipan = [...TITIPAN.qc, ...(berputusan ? [] : ["decision"])];
  const klaim = retur && line.claim ? [line.claim.reason, line.claim.condition === "damaged" && "dilaporkan rusak", line.claim.hangtag_missing && "hangtag hilang", line.claim.cut_by_customer && "sudah dipotong"].filter(Boolean).join(", ") : "";
  const pilihanGrade = grade.grades.map((g) => ({ key: g.code, label: usulan?.grade === g.code ? `${g.code}, usulan` : g.code }));

  const nasibKurang = dua ? qc2Problem(isi.nasib, teksBaku(isi.jumlah)) : "";
  const belum = !meta?.grade_auto && !isi.grade ? { di: "grade", pesan: "Pilih grade roll dulu." } : nasibKurang ? { di: "nasib", pesan: nasibKurang }
    : gagalPesanan && alasanKurang(isi.putusan, isi.catatan, aturan.minAlasan) ? { di: "catatan", pesan: alasanKurang(isi.putusan, isi.catatan, aturan.minAlasan) } : null;
  const simpan = async (timpa = false) => {
    setGalat("");
    if (belum) { setMinta((n) => n + 1); return; }
    setSibuk(true);
    try { onTersimpan(await f.simpan(susun, timpa)); }
    catch (e) { if (!e.beda) setGalat(apiErrorText(e, e.message || "Hasil roll ini belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  if (rinci) return <RincianCacat cacat={isi.cacat} meta={meta} onUbah={(cacat) => ubah({ cacat })} onTutup={() => setRinci(false)} />;

  return (
    <Subhalaman judul={line.roll_no || "Barang retur"} onTutup={onTutup} testId="hp-periksa">
      <KepalaRoll line={line} urut={urut} />
      {pemilih}
      {klaim && <p className="notice-bar warning" data-testid="hp-periksa-klaim"><span>Kata pelanggan: {klaim}</span></p>}
      <CatatanIsian f={f} antre={antre} doc={doc} line={line} meta={meta} kiriman={f.lain ? susun(isi) : null} sibuk={sibuk} onSimpan={simpan} onTersimpan={onTersimpan} />
      <section className="space-y-2" aria-label="Cacat ditemukan">
        <p className="flex items-baseline justify-between"><span className="m-section-title">Cacat ditemukan</span>
          <span className="kn-hp-info" data-testid="hp-periksa-total">{usulan ? <>Total <b className="tabular-nums">{formatQty(usulan.points)}</b> poin</> : putus ? "" : "Menghitung"}</span></p>
        {(meta?.defect_points || []).map((p) => (
          <Penghitung key={p.point} judul={`${p.point} poin`} rinci={p.label} nilai={cacatPerPoin(isi.cacat, p.point)} testId={`hp-poin-${p.point}`}
            onUbah={(d) => ubah((x) => ({ cacat: ubahCacat(x.cacat, p.point, d) }))} />))}
        {putus && <p className="kn-hp-support" data-testid="hp-periksa-tanpa-sinyal">Belum ada sinyal. Cacat tetap tercatat; total poin dan usulan grade tampil begitu tersambung.</p>}
        {banyak > 0 && <Button jenis="teks" className="btn-touch -ml-4" onClick={() => setRinci(true)} testId="hp-cacat-rinci">{dirinci ? `Jenis dan letak cacat, ${dirinci} dari ${banyak} dirinci` : "Catat jenis dan letak cacat"}</Button>}
      </section>
      <DeretFoto judul="Foto cacat" doc={doc} line={line} foto={isi.foto} maks={meta?.max_photos || 0} onTambah={f.tambahFoto} onHapus={f.hapusFoto} onGalat={setGalat} />
      <div className="grid grid-cols-2 gap-3">
        {retur && <Ukuran label="Jumlah sebenarnya" akhir={line.unit} nilai={isi.jumlah} onUbah={(v) => ubah({ jumlah: v })} testId="hp-periksa-jumlah" />}
        <Ukuran label="Panjang diukur" akhir="yard" nilai={isi.panjang} onUbah={(v) => ubah({ panjang: v })} testId="hp-periksa-panjang" />
        <Ukuran label="Lebar" akhir="cm" nilai={isi.lebar} onUbah={(v) => ubah({ lebar: v })} testId="hp-periksa-lebar" />
        <Ukuran label="Gramasi" akhir="g/m²" nilai={isi.gramasi} onUbah={(v) => ubah({ gramasi: v })} contoh={line.gsm_standard ? formatQty(line.gsm_standard) : ""} testId="hp-periksa-gramasi" />
      </div>
      {retur && <div><p className="field-label">Keadaan barang</p><ChipSaring label="Keadaan barang" testId="hp-periksa-keadaan" pilihan={KEADAAN} nilai={isi.kondisi} onPilih={(v) => ubah({ kondisi: v })} /></div>}
      <div><p className="field-label" data-testid="hp-periksa-grade-label">Grade{line.grade_before ? `, tercatat ${line.grade_before}` : ""}{meta?.grade_auto ? ", kosong berarti mengikuti usulan" : ""}</p>
        <ChipSaring label="Grade" testId="hp-periksa-grade" pilihan={pilihanGrade} nilai={isi.grade} onPilih={(v) => ubah((x) => ({ grade: x.grade === v && meta?.grade_auto ? "" : v }))} />
        <GradeLoadNote error={grade.error} testId="hp-periksa-grade-galat" />
        <BelumDiisi belum={belum} ke={minta} di="grade" testId="hp-periksa-galat" /></div>
      {berputusan && <div><p className="field-label">Hasil roll ini</p><ChipSaring label="Hasil roll ini" testId="hp-periksa-putusan" pilihan={aturan.isPesanan ? PUTUSAN_SALES : PUTUSAN} nilai={isi.putusan || "terima"} onPilih={(v) => ubah({ putusan: v })} /></div>}
      {dua && <div className="m-card p-3"><Qc2FateFields value={isi.nasib} onChange={(v) => ubah({ nasib: v })} actualQty={teksBaku(isi.jumlah)} minta={minta} belum={belum} /></div>}
      <label className="block"><span className="field-label">{gagalPesanan ? "Kenapa tidak lolos" : "Catatan"}</span>
        <textarea className="kn-input-touch" rows={2} value={isi.catatan} onChange={(e) => ubah({ catatan: e.target.value })} placeholder={gagalPesanan ? "Contoh: garis lusi putus sepanjang dua meter" : "Boleh kosong"} data-testid="hp-periksa-catatan" /></label>
      <BelumDiisi belum={belum} ke={minta} di="catatan" testId="hp-periksa-alasan-kurang" />
      <IkutTersimpan part="qc" isi={{ ...isi.titipan, decision: isi.putusan }} kunci={titipan} onKosongkan={() => ubah({ titipan: {}, ...(berputusan ? {} : { putusan: "" }) })} testId="hp-periksa-ikut" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-periksa-galat" />
      <BawahIsian f={f} tombol={tombol} sibuk={sibuk} onSimpan={simpan} testId="hp-periksa" />
    </Subhalaman>
  );
}
