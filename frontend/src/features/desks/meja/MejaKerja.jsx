/**
 * MejaKerja — satu susunan untuk keempat Meja Peran (T-08, U12, U13): kiri semua antrean, tengah isi antrean yang dipilih, kanan rincian
 * pekerjaan beserta tombolnya. Di layar sempit (HP, tablet) ketiganya bergantian: daftar antrean, isinya, lalu rinciannya, dengan Kembali.
 *
 * Tidak ada pintu baru di sini. `isiKerja(row, queue)` = dialog kerja yang sudah ada (digambar di panel), `aksiBaris(row, queue)` =
 * { utama, lain, berhak, mati, rapat } dari meja, dan simpannya tetap lewat dialog atau penangan aksi meja itu.
 * `proses`, `onPakai` = pekerjaan yang baru selesai (`useMeja`). `pt` = PT yang sedang dilihat: pilihan yang tersimpan milik PT lain tidak dipakai.
 * Antrean yang sedang dibuka tidak pernah ditinggalkan sendiri, kecuali pekerjaan terakhirnya baru diselesaikan orang ini. Pindah antrean dan
 * Kembali lewat `tinggalkan`: isian yang belum disimpan ditanya dulu.
 * `kosong` = { teks, utama, lanjut } untuk keadaan semua antrean kosong. `atas` = isi lain di atas daftar antrean di HP (Meja Gudang: yang
 * menunggu keputusan), hilang selama satu antrean dibuka.
 */
import { useEffect, useRef, useState } from "react";
import useIsMobile from "../../../hooks/useIsMobile";
import { useEscapeClose } from "../../../utils/escapeLayers";
import { tinggalkan } from "../../../utils/penjagaIsian";
import { useSubpageBack } from "../../sales/mobile/subpageBack";
import { pageStateKey, readDeskState, writeDeskState } from "../deskSession";
import DaftarAntrean from "./DaftarAntrean";
import IsiAntrean from "./IsiAntrean";
import SemuaKosong from "./SemuaKosong";
import { useTinggiSisa } from "./useUkuran";

/** Kelompok dari server; antrean yang kelompoknya tidak dikenal tetap tampil, di kelompok terakhir. */
const LAINNYA = { id: "lain", nama: "Lainnya" };
function susunKelompok(queues, kelompok) {
  const daftar = Array.isArray(kelompok) && kelompok.length ? kelompok : [LAINNYA];
  const kenal = new Set(daftar.map((k) => k.id));
  return [daftar, queues.map((q) => (kenal.has(q.kelompok) ? q : { ...q, kelompok: daftar[daftar.length - 1].id }))];
}

/** Di bawah lebar ini tiga lajur tidak muat (bilah menu 232 px sudah dihitung). */
export const BATAS_SEMPIT = 1099;

export default function MejaKerja({
  deskKey, pt = "all", queues: antrean, kelompok: daftarKelompok, proses = null, onPakai = () => {}, isiKerja, aksiBaris, currentUser, onAction, onOpenFull, canOpenFull,
  onAktif, kosong = {}, atas = null, testPrefix: p,
}) {
  const sempit = useIsMobile(BATAS_SEMPIT);
  const [kelompok, queues] = susunKelompok(antrean, daftarKelompok);
  const simpan = pageStateKey(deskKey);
  const [mula] = useState(() => { const s = readDeskState(simpan); return s.pt === pt ? s : { tab: s.tab, returnPending: s.returnPending }; });
  const [pilih, setPilih] = useState(mula.antrean || "");
  const [langkah, setLangkah] = useState(() => (mula.returnPending ? Number(mula.langkah) || 0 : 0));
  const [pernah, setPernah] = useState(false);   // sudah ada yang diselesaikan sejak meja ini dibuka
  const [setDua, tinggi] = useTinggiSisa(!sempit);
  const berisi = queues.filter((q) => Number(q.count) > 0);
  const nol = queues.filter((q) => !(Number(q.count) > 0));
  const tampil = useRef("");   // antrean yang sedang terbuka: tetap terbuka walau isinya habis dikerjakan orang lain
  const aktif = berisi.find((q) => q.id === pilih) || (tampil.current && tampil.current === pilih && queues.find((q) => q.id === pilih)) || berisi[0] || null;
  const id = aktif?.id || "";
  const [pesanAwal, setPesanAwal] = useState(null);

  useEffect(() => { tampil.current = id; if (id) { setPilih(id); onAktif?.(id); } }, [id]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { writeDeskState(simpan, { antrean: id, langkah, pt }); }, [simpan, id, langkah, pt]);
  // Semua antrean kosong: yang baru selesai tidak punya tempat lagi untuk dikabarkan selain judulnya.
  useEffect(() => { if (!aktif && proses?.tahap === "siap") { setPernah(true); onPakai(proses.id); } }, [aktif, proses, onPakai]);

  // Di HP langkah berikutnya dibaca dari atas: posisi gulir daftar sebelumnya tidak ikut terbawa.
  const kotak = useRef(null); const tadi = useRef(langkah);
  useEffect(() => { if (sempit && langkah > tadi.current) kotak.current?.scrollIntoView?.({ block: "start" }); tadi.current = langkah; }, [sempit, langkah]);

  const mundur = () => tinggalkan(() => setLangkah((n) => Math.max(0, n - 1)));
  const lapis = sempit && !!aktif && langkah > 0;
  const diKepala = useSubpageBack(mundur, lapis, langkah === 2 ? (aktif?.nama_pendek || aktif?.label || "") : "");
  useEscapeClose(lapis && !diKepala, mundur);

  if (!aktif) {
    const semua = <SemuaKosong testPrefix={p} queues={queues} judul={pernah ? "Semua antrean sudah selesai" : "Semua antrean kosong"} {...kosong} />;
    return sempit && atas ? <div className="grid grid-cols-[minmax(0,1fr)] gap-4">{atas}{semua}</div> : semua;
  }
  const pilihAntrean = (q) => {
    if (q === id && !sempit) return;
    tinggalkan(() => { setPesanAwal(null); setPilih(q); setLangkah(1); });
  };
  /** Antrean ini habis dan orangnya siap lanjut (pekerjaan terakhirnya baru selesai, atau ia menekan Lanjut). */
  const habis = (teks, selesai) => {
    const lanjut = berisi.find((q) => q.id !== id);
    if (selesai) setPernah(true);
    tampil.current = "";
    setPesanAwal(lanjut ? { untuk: lanjut.id, teks: `${teks ? `${teks} ` : ""}Antrean itu sudah kosong, lanjut ke antrean berikutnya.` } : null);
    setPilih(lanjut?.id || "");
  };
  const daftar = <DaftarAntrean berisi={berisi} kosong={nol} kelompok={kelompok} aktifId={sempit ? "" : id} onPilih={pilihAntrean} testPrefix={p} />;
  const isi = (
    <IsiAntrean key={id} deskKey={deskKey} pt={pt} queue={aktif} proses={proses} onPakai={onPakai} onHabis={habis} awal={mula.antrean === id}
      pesanAwal={pesanAwal?.untuk === id ? { teks: pesanAwal.teks } : null}
      isiKerja={isiKerja} aksiBaris={aksiBaris} currentUser={currentUser} onAction={onAction} onOpenFull={onOpenFull} canOpenFull={canOpenFull}
      sempit={sempit} langkah={langkah} onLangkah={setLangkah} onKembali={mundur} kembali={!diKepala} testPrefix={p} />
  );
  if (sempit) return <div ref={kotak} data-testid={`${p}-meja`} data-langkah={langkah} className="grid scroll-mt-16 grid-cols-[minmax(0,1fr)] gap-4">{langkah === 0 ? <>{atas}{daftar}</> : isi}</div>;
  return (
    <div ref={setDua} data-testid={`${p}-meja`} style={{ height: tinggi ? Math.max(480, tinggi) : 700 }}
      className="grid grid-cols-[296px_minmax(0,1fr)] gap-3 min-[1400px]:grid-cols-[312px_minmax(0,1fr)] min-[1560px]:grid-cols-[330px_minmax(0,1fr)]">
      {daftar}
      {isi}
    </div>
  );
}
