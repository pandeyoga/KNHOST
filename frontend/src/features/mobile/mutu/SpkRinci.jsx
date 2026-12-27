/**
 * SpkRinci — satu SPK di HP: siapa petugasnya, contoh yang disetujui, roll mana yang belum, tahanan yang menunggu, lalu tombol
 * berikutnya di bawah. Dibuka dari Kedatangan, SPK, Pindai, dan Retur; menutupnya kembali ke layar asalnya.
 *
 * `lineId` = langsung buka roll itu. `langsung` = langsung ke roll pertama yang belum diperiksa (periksa acak).
 */
import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import ReturnTimeline from "../../../components/ReturnTimeline";
import StatusBadge from "../../../components/StatusBadge";
import useGrades from "../../../hooks/useGrades";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate } from "../../../utils/formatters";
import { aturanSpk } from "../../inspections/aturanSpk";
import { kalimatHasil, kirimHasilPesanan } from "../../inspections/hasilPesanan";   // GQ-1
import { kalimatTahanan } from "../../inspections/isianHasil";
import { assignInspection, rejectHold, releaseHold } from "../../inspections/inspectionsApi";
import { useAntrean } from "../antrean/DaftarAntrean";
import { ChipSaring, Judul, Keadaan, Kemajuan, Rinci, Subhalaman, TombolBawah, useMuat } from "../bersama/bagian";
import BarisRoll from "./BarisRoll";
import Keputusan from "./Keputusan";
import PeriksaMd from "./PeriksaMd";
import PeriksaRoll from "./PeriksaRoll";
import { jenisSpk, pihakSpk, useMeta } from "./bagianMutu";
import { adaAntreanSpk, antreanRoll, perluUlang, sudahDiperiksa } from "./isiRoll";

const namaBagian = (b) => (b === "qc" ? "Cacat 4 poin" : "Warna dan handfeel");

/** Bagian pemeriksaan yang boleh diisi akun ini di SPK ini, urut pengerjaannya. */
export const bagianBoleh = (a) => [!a.mdOnly && a.canQc && "qc", a.canMdq && "md_quality"].filter(Boolean);

function Penugasan({ doc, meta, aturan, boleh, jalan, sibuk }) {
  const [petugas, setPetugas] = useState("");
  const ambil = meta?.policy?.petugas_ambil_sendiri && boleh.length > 0;
  return (
    <section className="m-card space-y-2 p-3" data-testid="hp-spk-penugasan">
      <p className="kn-hp-info font-semibold">Belum ada petugasnya</p>
      {ambil && <Button jenis="utama" className="btn-touch w-full" sibuk={sibuk} testId="hp-spk-ambil" onClick={() => jalan(() => axios.post(`${API}/inspections/${doc.id}/ambil`).then((r) => r.data), "SPK ini sekarang tugas Anda")}>Ambil SPK ini</Button>}
      {aturan.canAssign && (
        <div className="space-y-2">
          <KNSelect className="kn-input-touch text-left" value={petugas} onValueChange={setPetugas} options={meta?.officers || []} placeholder="Pilih petugas" data-testid="hp-spk-petugas" />
          <Button className="btn-touch w-full" disabled={!petugas} sibuk={sibuk} testId="hp-spk-tugaskan" onClick={() => jalan(() => assignInspection(doc.id, petugas), "SPK ditugaskan")}>Tugaskan</Button>
        </div>)}
      {!ambil && !aturan.canAssign && <p className="kn-hp-support">Manajer memilih petugasnya dulu. Sesudah itu hasilnya bisa diisi di sini.</p>}
    </section>
  );
}

export default function SpkRinci({ id, lineId = "", langsung = false, user, onTutup, onSelesai = onTutup }) {
  const m = useMuat(`/inspections/${id}`, { topik: ["inspections"] });
  const [baru, setBaru] = useState(null);                 // jawaban server terbaru sesudah menyimpan, sampai muat ulang tiba
  const doc = baru && (!m.data || String(baru.updated_at) > String(m.data.updated_at)) ? baru : m.data;
  const muatMeta = useMeta(doc?.entity_id);
  const meta = muatMeta.data;
  const antrean = useAntrean();
  const grade = useGrades();                              // dimuat sekali di sini supaya roll berikutnya tetap bisa dinilai tanpa sinyal
  const [layar, setLayar] = useState(null);               // { roll: idBaris, bagian } | { putus: true }
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const siap = Boolean(doc && meta);
  const aturan = siap ? aturanSpk(doc, meta, user?.permissions) : null;
  const boleh = siap ? bagianBoleh(aturan) : [];
  const lines = doc?.lines || [];
  const bagianUtama = boleh.length ? boleh[0] : doc?.md_only ? "md_quality" : "qc";
  // Roll yang sudah disimpan di HP tetapi belum terkirim dihitung sudah dikerjakan; yang kirimannya ditolak belum.
  const beres = (ln, bagian) => { const it = antreanRoll(antrean, id, ln.id, bagian); return it ? !it.galat : sudahDiperiksa(ln, bagian); };
  const belum = (bagian, dari = lines) => dari.filter((ln) => !beres(ln, bagian));
  const bagianRoll = (ln) => boleh.find((b) => !beres(ln, b)) || boleh[0];
  const buka = (ln, bagian = bagianRoll(ln)) => { setGalat(""); setLayar({ roll: ln.id, bagian }); };

  const pertama = useRef(false);
  useEffect(() => {
    if (!siap || pertama.current) return;
    pertama.current = true;
    const ln = lineId ? lines.find((x) => x.id === lineId) : langsung ? belum(bagianUtama)[0] : null;
    if (ln && aturan.berjalan && boleh.length) buka(ln);
  }, [siap]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Hasil yang tadinya menunggu sinyal sudah sampai: angka dan daftar rollnya ikut diperbarui.
  const diHp = antrean.filter((it) => String(it.url).includes(`/inspections/${id}/`)).length;
  const diHpLalu = useRef(diHp);
  useEffect(() => { if (diHp < diHpLalu.current) m.muat({ quiet: true }); diHpLalu.current = diHp; }, [diHp]);   // eslint-disable-line react-hooks/exhaustive-deps

  const jalan = async (fn, kalimat) => {
    setSibuk(true); setGalat("");
    try { const d = await fn(); notifySuccess(kalimat, doc.number); if (d?.id === id) setBaru(d); m.muat({ quiet: true }); return d; }
    catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); return null; } finally { setSibuk(false); }
  };

  if (!siap) return <Subhalaman judul="SPK" onTutup={onTutup} testId="hp-spk-rinci"><Keadaan muat={doc ? muatMeta : m} apa="SPK" jumlah={1} testId="hp-spk-rinci-isi">{null}</Keadaan></Subhalaman>;

  const diperiksa = aturan.canDecide && aturan.berjalan;
  const kini = layar?.roll && lines.find((ln) => ln.id === layar.roll);
  if (kini) {
    const { bagian } = layar;
    const sesudah = [...lines.slice(lines.indexOf(kini) + 1), ...lines.slice(0, lines.indexOf(kini))];
    const berikut = belum(bagian, sesudah)[0];
    const Layar = bagian === "md_quality" ? PeriksaMd : PeriksaRoll;
    const tersimpan = ({ antre, doc: d, tercatat }) => {
      if (d) setBaru(d);
      m.muat({ quiet: true });
      const ln = d?.lines?.find((x) => x.id === kini.id);
      const nomor = kini.roll_no || "Barang";
      if (tercatat) notifySuccess(`${nomor} memakai hasil yang sudah tercatat`);
      else notifySuccess(antre ? `${nomor} tersimpan di HP` : `${nomor} tersimpan`, antre ? "Dikirim begitu ada sinyal." : ln?.hold && doc.kind !== "random_check" ? kalimatTahanan(meta, doc, true) : ln?.grade_after ? `Grade ${ln.grade_after}` : "");
      if (berikut) buka(berikut, bagian); else setLayar(diperiksa && !aturan.isPesanan && !antre && !adaAntreanSpk(antrean, id) ? { putus: true } : null);
    };
    return <Layar key={`${kini.id}:${bagian}`} user={user} doc={doc} line={kini} meta={meta} grade={grade} aturan={aturan} urut={`Roll ${lines.indexOf(kini) + 1} dari ${lines.length}`}
      tombol={berikut ? "Simpan, lanjut roll berikutnya" : "Simpan hasil"} antre={antreanRoll(antrean, id, kini.id, bagian)} onTersimpan={tersimpan} onTutup={() => setLayar(null)}
      pemilih={boleh.length > 1 ? <ChipSaring label="Bagian yang diisi" testId="hp-periksa-bagian" nilai={bagian} onPilih={(b) => buka(kini, b)} pilihan={boleh.map((b) => ({ key: b, label: namaBagian(b) }))} /> : null} />;
  }
  if (layar?.putus) return <Keputusan doc={doc} meta={meta} aturan={aturan} bagian={bagianUtama} antrean={antrean} onTutup={() => setLayar(null)} onSelesai={onSelesai} />;

  const sisa = boleh.flatMap((b) => belum(b).map((ln) => [ln, b]));
  const ambang = doc.sampling?.part ? doc.sampling : null;
  const dicek = ambang ? ambang.checked : lines.filter((ln) => ln.inspected_at).length;
  const bolehPutus = diperiksa && !aturan.isPesanan && dicek > 0 && (!ambang || ambang.checked >= ambang.required_rolls);
  const menungguKirim = adaAntreanSpk(antrean, id);
  const putuskan = bolehPutus && !menungguKirim;
  const semuaDicek = lines.length > 0 && lines.every((ln) => ln.qc_at);
  const kirimHasil = aturan.isPesanan && diperiksa && semuaDicek && !menungguKirim;   // GQ-1 — putusannya sudah ada di tiap roll
  const kirim = async () => {
    setSibuk(true); setGalat("");
    try {
      const d = await kirimHasilPesanan(doc);
      if (d) { notifySuccess("Hasil QC terkirim", "Sales dan gudang sudah dikabari."); onSelesai(); return; }
    } catch (e) { setGalat(apiErrorText(e, "Hasilnya belum terkirim. Coba lagi.")); }
    setSibuk(false);
  };
  const ditahan = aturan.canReleaseHold ? lines.filter((ln) => ln.hold && ln.md_quality_decision?.action !== "reject") : [];
  const alasanTahanan = async (ln, lepas) => {
    const alasan = await askReason({ title: `${lepas ? "Lepas tahanan" : "Tolak"} ${ln.roll_no || "barang ini"}?`, reasonMinLength: aturan.minAlasan, confirmLabel: lepas ? "Lepas tahanan" : "Tolak barang",
      message: lepas ? `Ditahan karena ${ln.hold_reason || "berbeda dari contoh"}. Tulis mengapa tetap boleh masuk gudang.` : "Barang tetap ditahan. Alasannya dibaca pemasok atau mitra dan jadi dasar klaim." });
    if (alasan) jalan(() => (lepas ? releaseHold : rejectHold)(doc.id, ln.id, alasan), lepas ? "Tahanan dilepas" : "Barang ditolak");
  };
  return (
    <Subhalaman judul={doc.number} onTutup={onTutup} testId="hp-spk-rinci">
      {m.tersimpan && <p className="notice-bar warning" data-testid="hp-spk-rinci-tersimpan">Belum ada sinyal. Ini data terakhir yang tersimpan di HP; hasil yang Anda isi dikirim nanti.</p>}
      <div className="m-card space-y-2 p-3" data-testid="hp-spk-kepala">
        <div className="flex items-start justify-between gap-2"><p className="kn-hp-title min-w-0 break-words">{pihakSpk(doc)}</p><StatusBadge status={doc.status} domain="inspection" testId="hp-spk-status" /></div>
        <Rinci isi={[["Jenis", jenisSpk(doc)], ["Dari", doc.ref_doc_number], ["Petugas", doc.assigned_name], ["Tanggal", doc.spk_date && formatDate(doc.spk_date)], ["Contoh", doc.baseline_sample_number && [doc.baseline_sample_number, doc.baseline_color].filter(Boolean).join(", ")], ["Keputusan", doc.decision_label]]} />
        <Kemajuan sudah={dicek} total={lines.length} satuan="roll diperiksa" rinci={ambang && ambang.required_rolls < ambang.total ? `wajib ${ambang.required_rolls}` : ""} testId="hp-spk-kemajuan" />
      </div>
      {doc.reject_reason && <p className="notice-bar warning"><span>Ditolak: {doc.reject_reason}</span></p>}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-spk-galat" />
      {doc.status === "draft" && <Penugasan doc={doc} meta={meta} aturan={aturan} boleh={boleh} jalan={jalan} sibuk={sibuk} />}
      {aturan.mdOnly && aturan.canQc && !aturan.canMdq && aturan.open && <p className="notice-bar info" data-testid="hp-spk-khusus-md"><span>SPK ini diisi MD Quality: warna dan handfeel. Pemeriksaan cacat 4 poin dimulai dari Kedatangan.</span></p>}
      {ditahan.length > 0 && (
        <section data-testid="hp-spk-tahanan"><Judul>Ditahan, menunggu keputusan</Judul>
          <div className="mt-2 space-y-2">{ditahan.map((ln) => (
            <div key={ln.id} className="m-card space-y-2 p-3" data-testid={`hp-tahanan-${ln.roll_no}`}><p className="kn-hp-info font-semibold">{ln.roll_no || ln.article}</p><p className="kn-hp-support">{ln.hold_reason}</p>
              <div className="flex gap-2 [&>button]:flex-1"><Button className="btn-touch" disabled={sibuk} onClick={() => alasanTahanan(ln, false)} testId={`hp-tahanan-tolak-${ln.roll_no}`}>Tolak</Button>
                <Button className="btn-touch" disabled={sibuk} onClick={() => alasanTahanan(ln, true)} testId={`hp-tahanan-lepas-${ln.roll_no}`}>Lepas tahanan</Button></div></div>))}</div>
        </section>
      )}
      <Judul>{lines.length ? "Roll di SPK ini" : "Belum ada rollnya"}</Judul>
      <div className="m-card px-3" data-testid="hp-spk-roll">{lines.map((ln) => <BarisRoll key={ln.id} doc={doc} line={ln} bagian={bagianUtama} antrean={antrean} onBuka={aturan.berjalan && boleh.length ? () => buka(ln) : null} />)}</div>
      {doc.kind === "return_customer" && doc.ref_doc_id && <ReturnTimeline ret={{ id: doc.ref_doc_id, updated_at: doc.updated_at }} ringkas />}
      {menungguKirim && diperiksa && <p className="kn-hp-support" data-testid="hp-spk-tunggu-kirim">{lines.some((ln) => boleh.some((b) => perluUlang(antreanRoll(antrean, id, ln.id, b)))) ? "Ada roll yang perlu diperiksa ulang. Buka rollnya dan pilih hasil yang dipakai; sesudah itu keputusan bisa diambil."
        : aturan.isPesanan ? "Hasilnya bisa dikirim ke sales sesudah semua roll di HP ini sampai ke server." : "Keputusan bisa diambil sesudah semua hasil di HP ini terkirim."}</p>}
      {aturan.isPesanan && diperiksa && semuaDicek && <p className={`notice-bar ${lines.some((ln) => ln.decision === "tolak") ? "warning" : "success"}`} data-testid="hp-spk-hasil"><span>{kalimatHasil(lines)}</span></p>}
      {kirimHasil && sisa.length === 0 && (
        <TombolBawah testId="hp-spk-bawah-kirim"><Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} onClick={kirim} testId="hp-spk-kirim">Kirim hasil</Button></TombolBawah>)}
      {aturan.berjalan && (sisa.length > 0 || putuskan) && (
        <TombolBawah testId="hp-spk-bawah">
          {putuskan && <Button jenis={sisa.length ? "biasa" : "utama"} className="btn-touch btn-primary-cta" onClick={() => setLayar({ putus: true })} testId="hp-spk-putuskan">Putuskan</Button>}
          {sisa.length > 0 && <Button jenis="utama" className="btn-touch btn-primary-cta" onClick={() => buka(...sisa[0])} testId="hp-spk-periksa">{dicek ? "Lanjut periksa" : "Mulai periksa"}</Button>}
        </TombolBawah>
      )}
    </Subhalaman>
  );
}
