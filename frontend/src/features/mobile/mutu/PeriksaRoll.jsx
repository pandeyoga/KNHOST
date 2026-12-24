/**
 * PeriksaRoll — periksa satu roll: cacat 4 poin dengan tombol tambah dan kurang, foto cacat, ukuran, grade. Disimpan per roll lalu
 * langsung ke roll berikutnya. Total poin dan usulan grade dari server; petugas yang menetapkan gradenya.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import useGrades, { GradeLoadNote } from "../../../hooks/useGrades";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import Qc2FateFields, { qc2Problem, useQc2Spk } from "../../inspections/Qc2FateFields";
import { ChipSaring, Subhalaman, TombolBawah } from "../bersama/bagian";
import { DeretFoto, Penghitung } from "./bagianMutu";
import { cacatPerPoin, kirimanQc, ubahCacat } from "./isiRoll";
import useIsianRoll from "./useIsianRoll";

const KEADAAN = [{ key: "ok", label: "Baik" }, { key: "minor", label: "Cacat ringan" }, { key: "damaged", label: "Rusak" }];
const PUTUSAN = [{ key: "terima", label: "Lolos" }, { key: "tolak", label: "Tidak lolos, tahan" }];

/** Total poin dan grade usulan menurut server. `null` = belum terbaca (memuat atau tanpa sinyal). */
export function useUsulan(doc, line, cacat) {
  const [usulan, setUsulan] = useState(null);
  const [putus, setPutus] = useState(false);
  const jumlah = [1, 2, 3, 4].map((p) => cacatPerPoin(cacat, p)).join(",");
  useEffect(() => {
    let kini = true;
    const [p1, p2, p3, p4] = jumlah.split(",").map(Number);
    const t = setTimeout(() => {
      axios.get(`${API}/inspections/${doc.id}/lines/${line.id}/usulan-grade`, { params: { p1, p2, p3, p4 } })
        .then((r) => { if (kini) { setUsulan(r.data); setPutus(false); } })
        .catch(() => { if (kini) { setUsulan(null); setPutus(true); } });
    }, 250);
    return () => { kini = false; clearTimeout(t); };
  }, [doc.id, line.id, jumlah]);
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

/** Isian yang tertinggal di HP, atau hasil yang masih menunggu sinyal. */
export function CatatanIsian({ f, antre }) {
  if (f.fotoHilang > 0) return <p className="notice-bar warning" data-testid="hp-periksa-foto-hilang"><span>{f.fotoHilang} foto yang belum terkirim sudah tidak ada di HP ini. Ambil ulang fotonya.</span></p>;
  if (f.lanjutan) return <p className="notice-bar info justify-between gap-2" data-testid="hp-periksa-lanjutan"><span>Isian Anda tadi belum disimpan, jadi dibuka lagi.</span>
    <Button jenis="teks" className="btn-touch shrink-0" onClick={f.mulaiLagi} testId="hp-periksa-mulai-lagi">Buang</Button></p>;
  return antre ? <p className={`notice-bar ${antre.galat ? "danger" : "warning"}`} data-testid="hp-periksa-antre"><span>{antre.galat ? `Hasil roll ini belum diterima: ${antre.galat.detail}` : "Hasil roll ini tersimpan di HP dan dikirim begitu ada sinyal. Masih bisa diperbaiki di sini."}</span></p> : null;
}

const Ukuran = ({ label, akhir, nilai, onUbah, contoh, testId }) => (
  <label className="block"><span className="field-label">{label}</span>
    <DecimalInput className="kn-input-touch" value={nilai} onChange={onUbah} placeholder={contoh} suffix={akhir} data-testid={testId} /></label>
);

export default function PeriksaRoll({ user, doc, line, meta, aturan, urut, tombol, antre, onTersimpan, onTutup, pemilih = null }) {
  const f = useIsianRoll({ user, doc, line, bagian: "qc" });
  const { isi, ubah } = f;
  const { usulan, putus } = useUsulan(doc, line, isi.cacat);
  const { grades, error: galatGrade } = useGrades();
  const dua = useQc2Spk(doc, true, line);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const berputusan = aturan.isQc4 || aturan.isRandom;
  const retur = aturan.isReturnCustomer;
  const berposisi = isi.cacat.filter((d) => d.interval !== undefined || d.code).length;
  const klaim = retur && line.claim ? [line.claim.reason, line.claim.condition === "damaged" && "dilaporkan rusak", line.claim.hangtag_missing && "hangtag hilang", line.claim.cut_by_customer && "sudah dipotong"].filter(Boolean).join(", ") : "";
  const pilihanGrade = grades.map((g) => ({ key: g.code, label: usulan?.grade === g.code ? `${g.code}, usulan` : g.code }));

  const simpan = async () => {
    setGalat("");
    if (!meta?.grade_auto && !isi.grade) { setGalat("Pilih grade roll dulu."); return; }
    const kurang = dua ? qc2Problem(isi.nasib, String(isi.jumlah).replace(",", ".")) : "";
    if (kurang) { setGalat(kurang); return; }
    setSibuk(true);
    try { onTersimpan(await f.simpan((x, o) => kirimanQc(x, { berputusan, retur, dua, ...o }))); }
    catch (e) { setGalat(apiErrorText(e, e.message || "Hasil roll ini belum tersimpan. Coba lagi.")); setSibuk(false); }
  };

  return (
    <Subhalaman judul={line.roll_no || "Barang retur"} onTutup={onTutup} testId="hp-periksa">
      <KepalaRoll line={line} urut={urut} />
      {pemilih}
      {klaim && <p className="notice-bar warning" data-testid="hp-periksa-klaim"><span>Kata pelanggan: {klaim}</span></p>}
      <CatatanIsian f={f} antre={antre} />
      <section className="space-y-2" aria-label="Cacat ditemukan">
        <p className="flex items-baseline justify-between"><span className="m-section-title">Cacat ditemukan</span>
          <span className="kn-hp-info" data-testid="hp-periksa-total">{usulan ? <>Total <b className="tabular-nums">{formatQty(usulan.points)}</b> poin</> : putus ? "" : "Menghitung"}</span></p>
        {(meta?.defect_points || []).map((p) => (
          <Penghitung key={p.point} judul={`${p.point} poin`} rinci={p.label} nilai={cacatPerPoin(isi.cacat, p.point)} testId={`hp-poin-${p.point}`}
            onUbah={(d) => ubah((x) => ({ cacat: ubahCacat(x.cacat, p.point, d) }))} />))}
        {putus && <p className="kn-hp-support" data-testid="hp-periksa-tanpa-sinyal">Belum ada sinyal. Cacat tetap tercatat; total poin dan usulan grade tampil begitu tersambung.</p>}
        {berposisi > 0 && <p className="kn-hp-support">Termasuk {berposisi} catatan yang letaknya sudah ditulis di komputer.</p>}
      </section>
      <DeretFoto judul="Foto cacat" doc={doc} line={line} foto={isi.foto} maks={meta?.max_photos || 0} onTambah={f.tambahFoto} onHapus={f.hapusFoto} onGalat={setGalat} />
      <div className="grid grid-cols-2 gap-3">
        {retur && <Ukuran label="Jumlah sebenarnya" akhir={line.unit} nilai={isi.jumlah} onUbah={(v) => ubah({ jumlah: v })} testId="hp-periksa-jumlah" />}
        <Ukuran label="Panjang diukur" akhir="yard" nilai={isi.panjang} onUbah={(v) => ubah({ panjang: v })} testId="hp-periksa-panjang" />
        <Ukuran label="Lebar" akhir="cm" nilai={isi.lebar} onUbah={(v) => ubah({ lebar: v })} testId="hp-periksa-lebar" />
        <Ukuran label="Gramasi" akhir="g/m²" nilai={isi.gramasi} onUbah={(v) => ubah({ gramasi: v })} contoh={line.gsm_standard ? formatQty(line.gsm_standard) : ""} testId="hp-periksa-gramasi" />
      </div>
      {retur && <div><p className="field-label">Keadaan barang</p><ChipSaring label="Keadaan barang" testId="hp-periksa-keadaan" pilihan={KEADAAN} nilai={isi.kondisi} onPilih={(v) => ubah({ kondisi: v })} /></div>}
      <div><p className="field-label">Grade{meta?.grade_auto ? ", kosong berarti mengikuti usulan" : ""}</p>
        <ChipSaring label="Grade" testId="hp-periksa-grade" pilihan={pilihanGrade} nilai={isi.grade} onPilih={(v) => ubah((x) => ({ grade: x.grade === v && meta?.grade_auto ? "" : v }))} />
        <GradeLoadNote error={galatGrade} testId="hp-periksa-grade-galat" /></div>
      {berputusan && <div><p className="field-label">Hasil roll ini</p><ChipSaring label="Hasil roll ini" testId="hp-periksa-putusan" pilihan={PUTUSAN} nilai={isi.putusan} onPilih={(v) => ubah({ putusan: v })} /></div>}
      {dua && <div className="m-card p-3"><Qc2FateFields value={isi.nasib} onChange={(v) => ubah({ nasib: v })} actualQty={String(isi.jumlah).replace(",", ".")} /></div>}
      <label className="block"><span className="field-label">Catatan</span>
        <textarea className="kn-input-touch" rows={2} value={isi.catatan} onChange={(e) => ubah({ catatan: e.target.value })} placeholder="Boleh kosong" data-testid="hp-periksa-catatan" /></label>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-periksa-galat" />
      <TombolBawah testId="hp-periksa-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} onClick={simpan} testId="hp-periksa-simpan">{tombol}</Button></TombolBawah>
    </Subhalaman>
  );
}
