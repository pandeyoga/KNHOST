/**
 * Keputusan — hasil tiap roll, lalu Terima atau Tahan di bawah layar. Pilihan keputusan dan tuntutannya sama dengan rincian SPK di
 * komputer (`aturanSpk`); yang belum lengkap disebut dengan kalimat, bukan tombol mati tanpa sebab.
 */
import { useState } from "react";
import { Square, SquareCheck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { finishInspection } from "../../inspections/inspectionsApi";
import { pilihanDisposisi, tahananSpk } from "../../inspections/aturanSpk";
import ReturnRemedyChoice, { remedyProblem } from "../../wms/ReturnRemedyChoice";
import { Judul, Subhalaman, TombolBawah } from "../bersama/bagian";
import { PilihanBesar, pihakSpk } from "./bagianMutu";
import BarisRoll from "./BarisRoll";

export default function Keputusan({ doc, meta, aturan, bagian, antrean, onTutup, onSelesai }) {
  const { isPoReceipt, isMakloonQc, isQc4, isRandom, minAlasan } = aturan;
  const lines = doc.lines || [];
  const gagal = lines.filter((ln) => ln.decision === "tolak");
  const menahan = isQc4 || isRandom;   // roll yang tidak lolos tetap di gudang, ditahan
  const [cara, setCara] = useState(gagal.length ? "terima_sebagian" : "terima");
  const [tolak, setTolak] = useState(false);
  const [rollTolak, setRollTolak] = useState(gagal.map((ln) => ln.roll_id).filter(Boolean));
  const [disposisi, setDisposisi] = useState("");
  const [ganti, setGanti] = useState("");
  const [alasanGanti, setAlasanGanti] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const tahanan = tahananSpk(doc, meta);
  const putusan = tolak ? "tolak" : cara;                // yang sedang ditampilkan; `tolak` = langkah kedua penerimaan (roll dikembalikan atau rusak)
  const berRollTolak = (k) => isPoReceipt && ["tolak", "terima_sebagian"].includes(k);
  const adaRollTolak = berRollTolak(putusan);
  const semuaGagal = menahan && lines.length > 0 && gagal.length === lines.length;
  const kataTolak = menahan ? "Tahan" : "Tolak";
  const caraTerima = (meta?.decisions || []).filter((d) => d.value !== "tolak" && !(d.value === "terima_sebagian" && menahan && !gagal.length));

  const kurang = (jadi) => {
    if (berRollTolak(jadi) && jadi === "terima_sebagian" && (!rollTolak.length || rollTolak.length >= lines.length)) return "Pilih roll yang ditolak, paling sedikit satu dan tidak semuanya.";
    if (berRollTolak(jadi) && !disposisi) return "Pilih dulu roll yang ditolak dikembalikan atau dicatat rusak.";
    if (berRollTolak(jadi) && disposisi === "return") return remedyProblem(ganti, alasanGanti);
    if (jadi === "terima" && tahanan.rolls.length && tahanan.blokir) return `${tahanan.rolls.length} roll masih ditahan (${tahanan.nomor}). Pilih diterima sebagian, atau putuskan roll itu dulu.`;
    return "";
  };
  const kirim = async (jadi) => {
    const k = kurang(jadi);
    if (k) { setGalat(k); return; }
    setGalat("");
    let alasan = "";
    if (jadi === "terima" && tahanan.rolls.length) {
      if (!(await askConfirm({ title: "Terima semua walau ada roll ditahan?", message: `${tahanan.rolls.length} roll masih ditahan: ${tahanan.nomor}. Roll itu tetap ditahan sampai dilepas atau ditolak satu per satu.`,
        confirmLabel: "Tetap terima semua", cancelLabel: "Kembali" }))) return;
    } else if (jadi === "tolak") {
      alasan = await askReason({ title: menahan ? "Tahan semua roll di SPK ini?" : "Tolak hasil pemeriksaan ini?", reasonMinLength: minAlasan, confirmLabel: `${kataTolak} dan tutup SPK`,
        message: menahan ? "Semua roll di SPK ini ditahan dan tidak bisa dijual. Tulis sebabnya." : "Alasannya dibaca pemasok, mitra, atau penjualan dan jadi dasar klaim." });
      if (!alasan) return;
    } else if (!(await askConfirm({ title: `Tutup ${doc.number}?`, message: `Keputusan: ${caraTerima.find((d) => d.value === jadi)?.label || jadi}.`, confirmLabel: "Terima dan tutup SPK" }))) return;
    setSibuk(true);
    try {
      await finishInspection(doc.id, jadi, alasan, isPoReceipt ? { reject_disposition: berRollTolak(jadi) ? disposisi : "", rejected_roll_ids: jadi === "terima_sebagian" ? rollTolak : [],
        ...(berRollTolak(jadi) && disposisi === "return" ? { return_remedy: ganti, return_remedy_reason: alasanGanti } : {}) } : {});
      notifySuccess(jadi === "tolak" ? (menahan ? "Semua roll ditahan" : "Hasil ditolak") : "SPK selesai", doc.number);
      onSelesai();
    } catch (e) { setGalat(apiErrorText(e, "Keputusan belum tersimpan. Coba lagi.")); setSibuk(false); }
  };

  return (
    <Subhalaman judul="Keputusan" onTutup={tolak ? () => { setTolak(false); setGalat(""); } : onTutup} testId="hp-putus">
      <div><p className="kn-hp-title">{pihakSpk(doc)}</p><p className="kn-hp-support">{doc.number}</p></div>
      <Judul>Hasil tiap roll</Judul>
      <div className="m-card px-3" data-testid="hp-putus-roll">{lines.map((ln) => <BarisRoll key={ln.id} doc={doc} line={ln} bagian={bagian} antrean={antrean} />)}</div>
      {!tolak && !semuaGagal && caraTerima.length > 1 && <PilihanBesar judul="Diterima bagaimana" testId="hp-putus-cara" pilihan={caraTerima} nilai={cara} onPilih={(v) => { setCara(v); setGalat(""); }} />}
      {!tolak && cara === "terima_sebagian" && menahan && gagal.length > 0 && !semuaGagal && <p className="notice-bar warning" data-testid="hp-putus-sebagian"><span>{gagal.map((g) => g.roll_no).join(", ")} ditahan, roll lainnya dilepas.</span></p>}
      {putusan === "terima" && tahanan.rolls.length > 0 && <p className={`notice-bar ${tahanan.blokir ? "danger" : "warning"}`} data-testid="hp-putus-tahanan"><span>{tahanan.rolls.length} roll masih ditahan ({tahanan.nomor}) dan tetap ditahan sesudah SPK ditutup.</span></p>}
      {adaRollTolak && putusan === "terima_sebagian" && (
        <div data-testid="hp-putus-pilih-roll"><p className="field-label">Roll yang ditolak</p>
          <div className="m-card px-3">
            {lines.filter((ln) => ln.roll_id).map((ln) => { const pilih = rollTolak.includes(ln.roll_id); const I = pilih ? SquareCheck : Square; return (
              <button key={ln.id} type="button" role="checkbox" aria-checked={pilih} className="m-list-row m-press min-h-touch w-full text-left" data-testid={`hp-putus-roll-${ln.roll_no}`}
                onClick={() => setRollTolak((x) => (pilih ? x.filter((r) => r !== ln.roll_id) : [...x, ln.roll_id]))}>
                <I size={24} className={pilih ? "shrink-0 text-kn-action" : "shrink-0 text-kn-text-2"} aria-hidden="true" /><span className="min-w-0 flex-1 kn-hp-info">{ln.roll_no}</span>
                <span className="kn-hp-support tabular-nums">{formatQty(ln.quantity)} {ln.unit}</span></button>); })}
          </div></div>
      )}
      {adaRollTolak && <PilihanBesar judul="Roll yang ditolak diapakan" testId="hp-putus-disposisi" pilihan={pilihanDisposisi(isMakloonQc)} nilai={disposisi} onPilih={setDisposisi} />}
      {adaRollTolak && disposisi === "return" && <div className="m-card p-3"><ReturnRemedyChoice testId="hp-putus-ganti" value={ganti} reason={alasanGanti} onChange={setGanti} onReason={setAlasanGanti} /></div>}
      {isPoReceipt && <p className="kn-hp-support" data-testid="hp-putus-karantina">Keputusan ini langsung berlaku: yang diterima jadi stok, yang ditolak dikembalikan atau dicatat rusak.</p>}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-putus-galat" />
      <TombolBawah testId="hp-putus-bawah">
        {tolak || semuaGagal ? <Button jenis="bahaya" className="btn-touch btn-primary-cta" sibuk={sibuk} testId="hp-putus-tolak-kirim" onClick={() => kirim("tolak")}>{`${kataTolak} semua roll`}</Button> : <>
          <Button className="btn-touch btn-primary-cta" disabled={sibuk} onClick={() => { setGalat(""); if (isPoReceipt) setTolak(true); else kirim("tolak"); }} testId="hp-putus-tolak">{kataTolak}</Button>
          <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} onClick={() => kirim(cara)} testId="hp-putus-terima">Terima</Button></>}
      </TombolBawah>
    </Subhalaman>
  );
}
