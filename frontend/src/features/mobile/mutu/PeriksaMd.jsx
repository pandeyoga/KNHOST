/**
 * PeriksaMd — MD Quality: kain yang datang dibandingkan dengan contoh yang disetujui. Fotonya berdampingan, lalu warna dan
 * handfeel dijawab dengan satu ketukan. Pilihan dan akibatnya (ditahan atau hanya dicatat) dari server.
 */
import { useState } from "react";
import { ImageOff } from "lucide-react";
import { API } from "../../../services/apiClient";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import MediaLightbox from "../../../components/MediaLightbox";
import { apiErrorText } from "../../../utils/apiError";
import { BelumDiisi } from "../../inspections/DuaHasil";
import IkutTersimpan from "../../inspections/IkutTersimpan";
import MdqCutBox from "../../inspections/MdqCutBox";
import { ChipSaring, Subhalaman, useMuat } from "../bersama/bagian";
import { DeretFoto, Foto, PilihanBesar } from "./bagianMutu";
import { BawahIsian, CatatanIsian, KepalaRoll } from "./PeriksaRoll";
import { kirimanMd, TITIPAN } from "./isiRoll";
import useIsianRoll from "./useIsianRoll";

const SKOR = [1, 2, 3, 4, 5].map((n) => ({ key: n, label: String(n) }));
const Kotak = ({ judul, children, testId }) => (
  <figure className="min-w-0" data-testid={testId}><figcaption className="kn-hp-support mb-1">{judul}</figcaption>
    <div className="aspect-square overflow-hidden rounded-xl border border-kn-divider bg-kn-side">{children}</div></figure>
);
const Kosong = ({ children }) => <span className="grid h-full place-items-center p-3 text-center kn-hp-support"><span><ImageOff size={24} className="mx-auto mb-1" aria-hidden="true" />{children}</span></span>;

export default function PeriksaMd({ user, doc, line, meta, urut, tombol, antre, onTersimpan, onTutup, pemilih = null }) {
  const f = useIsianRoll({ user, doc, line, bagian: "md_quality", antre });
  const { isi, ubah } = f;
  const { data: acuan, galat: tanpaAcuan } = useMuat(`/inspections/${doc.id}/acuan`);
  const [ke, setKe] = useState(0);
  const [besar, setBesar] = useState(false);
  const [galat, setGalat] = useState("");
  const [minta, setMinta] = useState(0);
  const [sibuk, setSibuk] = useState(false);
  const contoh = (acuan?.foto || []).map((x) => ({ ...x, url: `${API}/inspections/${doc.id}/acuan/${x.id}` }));
  const kain = isi.foto[isi.foto.length - 1];
  const beda = (nilai, aksi) => nilai && nilai !== "sesuai" && meta?.policy?.[aksi] === "tahan";
  const ditahan = beda(isi.warna, "color_mismatch_action") || beda(isi.handfeel, "handfeel_mismatch_action");

  const belum = !isi.warna ? { di: "warna", pesan: "Pilih hasil warna dulu." } : !isi.handfeel ? { di: "handfeel", pesan: "Pilih hasil handfeel dulu." } : null;
  const simpan = async (timpa = false) => {
    setGalat("");
    if (belum) { setMinta((n) => n + 1); return; }
    setSibuk(true);
    try { onTersimpan(await f.simpan(kirimanMd, timpa)); }
    catch (e) { if (!e.beda) setGalat(apiErrorText(e, e.message || "Hasil roll ini belum tersimpan. Coba lagi.")); setSibuk(false); }
  };

  return (
    <Subhalaman judul={line.roll_no || "Warna dan handfeel"} onTutup={onTutup} testId="hp-periksa-md">
      <KepalaRoll line={line} urut={urut} />
      {pemilih}
      <CatatanIsian f={f} antre={antre} doc={doc} line={line} meta={meta} kiriman={f.lain ? kirimanMd(isi) : null} sibuk={sibuk} onSimpan={simpan} onTersimpan={onTersimpan} />
      <div className="grid grid-cols-2 gap-3" data-testid="hp-md-banding">
        <Kotak judul={contoh[ke]?.asal || "Contoh yang disetujui"} testId="hp-md-contoh">
          {contoh[ke] ? <AttachmentThumb item={contoh[ke]} fill onOpen={() => setBesar(true)} testId="hp-md-contoh-foto" />
            : <Kosong>{tanpaAcuan ? "Contohnya belum bisa dimuat" : !acuan ? "Memuat contoh" : acuan.nomor ? "Contoh ini tidak punya foto" : "Belum ada contoh yang disetujui untuk barang ini"}</Kosong>}
        </Kotak>
        <Kotak judul="Kain yang datang" testId="hp-md-kain">
          {kain ? <Foto doc={doc} line={line} foto={kain} testId="hp-md-kain-foto" /> : <Kosong>Foto kainnya untuk dibandingkan</Kosong>}
        </Kotak>
      </div>
      {acuan?.nomor && <p className="kn-hp-support" data-testid="hp-md-acuan">{[acuan.nomor, acuan.warna, acuan.putaran && `putaran ${acuan.putaran}`, acuan.pemasok].filter(Boolean).join(" · ")}</p>}
      {contoh.length > 1 && <ChipSaring label="Foto contoh" testId="hp-md-contoh-pilih" nilai={ke} onPilih={setKe} pilihan={contoh.map((_, i) => ({ key: i, label: `Contoh ${i + 1}` }))} />}
      <DeretFoto judul="Foto kain" doc={doc} line={line} foto={isi.foto} maks={meta?.max_photos || 0} onTambah={f.tambahFoto} onHapus={f.hapusFoto} onGalat={setGalat} testId="hp-md-foto" />
      <div><PilihanBesar judul="Warna" pilihan={meta?.color_results || []} nilai={isi.warna} onPilih={(v) => ubah({ warna: v })} testId="hp-md-warna" />
        <BelumDiisi belum={belum} ke={minta} di="warna" testId="hp-md-galat" /></div>
      <div><PilihanBesar judul="Handfeel" pilihan={meta?.handfeel_results || []} nilai={isi.handfeel} onPilih={(v) => ubah({ handfeel: v })} testId="hp-md-handfeel" />
        <BelumDiisi belum={belum} ke={minta} di="handfeel" testId="hp-md-galat" /></div>
      {ditahan && !line.hold && <p className="notice-bar warning" data-testid="hp-md-ditahan"><span>Roll ini akan ditahan dan belum boleh masuk rak sampai tahanannya dilepas.</span></p>}
      <div><p className="field-label">Skor handfeel, boleh kosong</p>
        <ChipSaring label="Skor handfeel" testId="hp-md-skor" pilihan={SKOR} nilai={isi.skor} onPilih={(v) => ubah((x) => ({ skor: x.skor === v ? 0 : v }))} /></div>
      <label className="block"><span className="field-label">Catatan</span>
        <textarea className="kn-input-touch" rows={2} value={isi.catatan} onChange={(e) => ubah({ catatan: e.target.value })} placeholder="Contoh: lebih tua di 2 meter awal" data-testid="hp-md-catatan" /></label>
      {line.roll_id && <div className="m-card p-3"><MdqCutBox doc={doc} line={line} /></div>}
      <IkutTersimpan part="md_quality" isi={isi.titipan || {}} kunci={TITIPAN.md_quality} onKosongkan={() => ubah({ titipan: {} })} testId="hp-md-ikut" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-md-galat" />
      {besar && <MediaLightbox items={contoh} index={ke} onClose={() => setBesar(false)} testId="hp-md-contoh-besar" />}
      <BawahIsian f={f} tombol={tombol} sibuk={sibuk} onSimpan={simpan} testId="hp-md" />
    </Subhalaman>
  );
}
