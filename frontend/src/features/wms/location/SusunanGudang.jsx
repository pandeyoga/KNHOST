/**
 * Susunan gudang (T-40): kiri zona dan rak, kanan gambarnya. Zona = semua raknya sekilas; rak = tingkat dan kotaknya; kotak = roll di dalamnya. Dari sini
 * roll dicari, ditaruh, dan dipindah, label raknya dicetak, dan susunannya diubah lewat jendela (`UbahSusunan`). Raknya dipakai bersama, jadi isinya semua
 * PT; saringan PT dan kata cari hanya menyorot.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { MapPin, Pencil, Plus, Printer } from "lucide-react";
import Button from "../../../components/Button";
import DaftarRincian from "../../../components/DaftarRincian";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import SaringanPt from "../../../components/SaringanPt";
import SearchInput from "../../../components/SearchInput";
import axios, { API } from "../../../services/apiClient";
import { formatQty } from "../../../utils/formatters";
import { printRackLabels } from "../../../utils/rollLabels";
import DaftarZona, { BELUM, YATIM } from "./DaftarZona";
import { ArtiWarna, GambarLemari, GambarZona } from "./GambarRak";
import HasilCari from "./HasilCari";
import IsiBin from "./IsiBin";
import OrphanPanel from "./OrphanPanel";
import TaruhKeBin from "./TaruhKeBin";
import { IsiBatas, TambahLemari, UbahBin, UbahLemari, UbahZona } from "./UbahSusunan";
import { bagianDi, cariBin, KEADAAN_BIN, keadaanBin, lemariBin, semuaBin, susun, teksSisa } from "./susunan";
import useSusunan from "./useSusunan";

const BATAS_LABEL = 400;   // satu berkas cetak; lebih dari ini peramban HP kewalahan
const MIN_CARI = 2;
const bagianKalimat = (daftar) => daftar.filter(Boolean).join(" ");

export default function SusunanGudang({ whId, namaGudang, loc, zones, milikPt, namaPt, memuat, binOptions, bolehUbah, bolehTaruh, bolehLewatBatas, bolehRiwayat, belum, yatim, diRak, muat, segar }) {
  const [pilih, setPilih] = useState({});            // { zona, lemari, bin }
  const [lihat, setLihat] = useState(false);         // layar sempit: rinciannya sedang dibuka
  const [cari, setCari] = useState("");
  const [teks, setTeks] = useState("");
  const [hasil, setHasil] = useState(null);
  const [galatCari, setGalatCari] = useState(null);
  const [jendela, setJendela] = useState("");        // "" | tambah | zona | lemari | bin | batas | taruh
  const [galatCetak, setGalatCetak] = useState("");
  const [cariIsi, setCariIsi] = useState("");        // kata cari yang dibawa ke daftar roll bin itu
  const susunan = useSusunan({ whId, loc, muat });

  useEffect(() => { const t = setTimeout(() => setTeks(cari.trim().length >= MIN_CARI ? cari.trim() : ""), 350); return () => clearTimeout(t); }, [cari]);
  useEffect(() => { setPilih({}); setLihat(false); setCari(""); setTeks(""); }, [whId]);
  const cariLetak = useCallback(async () => {
    if (!teks) { setHasil(null); return; }
    setGalatCari(null);
    try { setHasil((await axios.get(`${API}/inventory/roll-groups`, { params: { level: "address", warehouse_id: whId, q: teks, page_size: 200 } })).data); }
    catch (e) { setHasil(null); setGalatCari(e); }
  }, [teks, whId]);
  useEffect(() => { setHasil(null); cariLetak(); }, [cariLetak]);
  useEffect(() => { if (segar && teks) cariLetak(); }, [segar]);

  const isi = useMemo(() => Object.fromEntries((loc?.bins || []).map((b) => [b.bin_id, b])), [loc]);
  const milikCari = useMemo(() => (teks && hasil ? Object.fromEntries(hasil.groups.filter((g) => g.bin_id).map((g) => [g.bin_id, g.roll_count])) : null), [teks, hasil]);
  const sorot = milikCari ? "cocok" : milikPt ? `milik ${namaPt}` : "";
  const pohon = useMemo(() => susun(zones, isi, milikCari || milikPt), [zones, isi, milikCari, milikPt]);
  const binKode = useMemo(() => (teks ? semuaBin(pohon).filter((b) => b.kode.toLowerCase().includes(teks.toLowerCase())) : []), [pohon, teks]);

  // Pertama dibuka: zona yang paling banyak isinya, supaya layarnya langsung bercerita.
  const awal = useMemo(() => [...pohon].sort((a, b) => b.jumlah.roll - a.jumlah.roll)[0]?.id, [pohon]);
  const diLuar = pilih.zona === BELUM || pilih.zona === YATIM;   // roll yang tidak di rak mana pun
  const zona = diLuar ? null : pohon.find((z) => z.id === pilih.zona) || pohon.find((z) => z.id === awal) || null;
  const lemari = zona?.lemari.find((r) => r.id === pilih.lemari) || null;
  const bin = lemari && pilih.bin ? cariBin([zona], pilih.bin) : null;
  const diCari = Boolean(teks) && !pilih.dariCari;
  const buka = (p, bawaCari = "") => { setPilih(p); setCariIsi(bawaCari); setLihat(true); };
  const kini = diLuar ? { zona: pilih.zona } : { zona: zona?.id, lemari: lemari?.id };

  const bukaHasil = (r) => {
    if (r.bin_id && !r.bin) return;
    const kata = r.isiBin ? "" : teks;
    if (!r.bin_id) { buka({ zona: BELUM, dariCari: true }, kata); return; }
    const l = lemariBin(pohon, r.bin_id);
    buka({ zona: l.zona, lemari: l.id, bin: r.bin_id, dariCari: true }, kata);
  };
  // Pindai kode kotak lalu Enter = kotaknya terbuka, tinggal Taruh roll di sini.
  const bukaKode = () => {
    const t = cari.trim().toLowerCase(), b = t && semuaBin(pohon).find((x) => x.kode.toLowerCase() === t);
    if (b) { const l = lemariBin(pohon, b.id); setCari(""); setTeks(""); buka({ zona: l.zona, lemari: l.id, bin: b.id }); }
  };
  const cetak = async (bins) => {
    setGalatCetak("");
    if (bins.length > BATAS_LABEL) { setGalatCetak(`${formatQty(bins.length)} label terlalu banyak untuk sekali cetak. Buka satu rak, lalu cetak dari sana.`); return; }
    if (!await printRackLabels(bins, { gudang: namaGudang })) setGalatCetak("Jendela cetaknya ditahan peramban. Izinkan jendela baru untuk alamat ini, lalu tekan Cetak label lagi.");
  };

  const kepala = (judul, ket, tombol) => (
    <header className="kn-kepala flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-kn-divider px-3.5 py-2.5" data-testid="lp-kepala">
      <div className="min-w-0 flex-1">
        <h2 className="truncate text-fs-16 font-bold text-kn-text" title={judul}>{judul}</h2>
        <p className="text-fs-13 text-kn-text-2">{ket}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">{tombol}</div>
    </header>
  );
  const ringkas = (j) => bagianDi([`${formatQty(j.roll)} roll`, `${formatQty(j.terisi)} dari ${formatQty(j.bin)} kotak terisi`, j.batas > 0 && `sisa ${formatQty(j.sisa)} tempat`,
    sorot && `${formatQty(j.milik)} ${sorot}`]);
  const isiBin = (b, tambahan = {}) => (
    <IsiBin whId={whId} bin={b} awalCari={cariIsi} segar={segar} binOptions={binOptions} bolehTaruh={bolehTaruh} canOverride={bolehLewatBatas} bolehRiwayat={bolehRiwayat} onChanged={muat} {...tambahan} />
  );

  // Tiga keadaan yang berbeda: gudangnya kosong, semua rollnya sudah di rak, atau raknya memang belum dibuat.
  const adaRak = pohon.some((z) => z.jumlah.bin > 0), isiGudang = loc?.total_rolls || 0;
  const kosongBelum = !isiGudang ? { title: "Gudang ini belum berisi roll.", text: "Roll yang diterima akan muncul di sini sampai ditaruh di rak." }
    : { title: "Semua roll di gudang ini sudah punya rak.", text: `${formatQty(isiGudang)} roll sudah tercatat letaknya.` };
  const ketBelum = !belum.rolls ? "Tidak ada roll yang menunggu ditaruh." : !adaRak ? `${formatQty(belum.rolls)} roll menunggu, tetapi raknya belum dibuat.`
    : `${formatQty(belum.rolls)} roll menunggu ditaruh. Centang rollnya, atau pilih satu kedatangan.`;

  let rincian;
  if (diCari) {
    rincian = <HasilCari teks={teks} hasil={hasil} galat={galatCari} onUlang={cariLetak} binKode={binKode} onBuka={bukaHasil} binOf={(id) => cariBin(pohon, id)} />;
  } else if (pilih.zona === BELUM) {
    rincian = <>{kepala("Belum punya rak", ketBelum)}{isiBin(null, { kosong: kosongBelum })}</>;
  } else if (pilih.zona === YATIM) {
    rincian = <>{kepala("Alamat tak terdaftar", "Kotaknya sudah tidak ada di susunan gudang. Cek letaknya di gudang, lalu betulkan alamatnya.")}<OrphanPanel whId={whId} binOptions={binOptions} segar={segar} onChanged={muat} /></>;
  } else if (lemari) {
    rincian = (
      <>
        {kepala(lemari.nama || "Rak tanpa nama", `${zona.nama}. ${ringkas(lemari.jumlah)}`, (
          <>
            <Button kecil icon={Printer} testId="lp-cetak-lemari" disabled={!lemari.jumlah.bin} onClick={() => cetak(semuaBin([{ lemari: [lemari] }]))}>Cetak label</Button>
            {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-lemari" onClick={() => setJendela("lemari")}>Ubah rak</Button>}
          </>
        ))}
        <div className="px-3.5 pt-2.5"><ArtiWarna jumlah={lemari.jumlah} onIsiBatas={bolehUbah ? () => setJendela("batas") : undefined} /></div>
        <GambarLemari lemari={lemari} sorot={sorot} binAktif={bin?.id} onPilih={(b) => buka({ ...kini, bin: b.id, dariCari: pilih.dariCari })} />
        {bin ? (
          <section className="border-t border-[color:var(--kn-line)]" data-testid="lp-bin" aria-label={`Isi kotak ${bin.kode}`}>
            {kepala(<>Kotak <span className="font-mono">{bin.kode}</span></>, bagianDi([bin.path[2], bin.roll ? `${formatQty(bin.roll)} roll` : KEADAAN_BIN[keadaanBin(bin)].label, teksSisa(bin) || "batas isi belum diatur", bin.fungsi]), (
              <>
                <Button kecil icon={Printer} testId="lp-cetak-bin" onClick={() => cetak([bin])}>Cetak label</Button>
                {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-bin" onClick={() => setJendela("bin")}>Ubah kotak</Button>}
                {bolehTaruh && <Button kecil jenis="utama" icon={MapPin} testId="lp-taruh-bin" onClick={() => setJendela("taruh")}>Taruh roll di sini</Button>}
              </>
            ))}
            {isiBin(bin)}
          </section>
        ) : <p className="border-t border-kn-divider px-3.5 py-3 text-fs-13 text-kn-text-2">Tekan satu kotak untuk melihat roll di dalamnya, menaruh, atau memindahkannya.</p>}
      </>
    );
  } else if (zona) {
    rincian = (
      <>
        {kepala(zona.nama || "Zona tanpa nama", ringkas(zona.jumlah), (
          <>
            <Button kecil icon={Printer} testId="lp-cetak-zona" disabled={!zona.jumlah.bin} onClick={() => cetak(semuaBin([zona]))}>Cetak label</Button>
            {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-zona" onClick={() => setJendela("zona")}>Ubah zona</Button>}
          </>
        ))}
        {zona.lemari.length ? (
          <>
            <div className="px-3.5 pt-2.5"><ArtiWarna jumlah={zona.jumlah} onIsiBatas={bolehUbah ? () => setJendela("batas") : undefined} /></div>
            <GambarZona zona={zona} sorot={sorot} onPilih={(r) => buka({ zona: zona.id, lemari: r.id })} />
          </>
        ) : <EmptyState title={`Belum ada rak di ${zona.nama}.`} text="Tambahkan rak beserta tingkat dan kotaknya sekaligus." testId="lp-zona-kosong"
          {...(bolehUbah ? { actionLabel: "Tambah rak", onAction: () => setJendela("tambah") } : {})} />}
      </>
    );
  }

  const kosong = !memuat && !zones.length;
  return (
    <div className="space-y-3" data-testid="lp-susunan">
      <ListToolbar testId="lp-susunan-bilah" actions={bolehUbah && !kosong && <Button jenis="utama" icon={Plus} testId="lp-tambah-lemari" onClick={() => setJendela("tambah")}>Tambah rak</Button>}>
        <SearchInput value={cari} onChange={(v) => { setCari(v); setPilih((p) => ({ ...p, dariCari: false })); setCariIsi(""); if (v.trim().length >= MIN_CARI) setLihat(true); }}
          placeholder="Cari letak roll, barang, atau kotak" testId="lp-cari" onKeyDown={(e) => { if (e.key === "Enter") bukaKode(); }} />
        <SaringanPt />
      </ListToolbar>
      {galatCetak && <ErrorNotice message={galatCetak} onDismiss={() => setGalatCetak("")} testId="lp-cetak-galat" />}
      {memuat ? <EmptyState kind="loading" what="susunan gudang" testId="lp-susunan-memuat" />
        : kosong ? (
          <>
            <EmptyState title="Rak di gudang ini belum dibuat." testId="lp-susunan-kosong"
              text={bagianKalimat([belum.rolls > 0 && `${formatQty(belum.rolls)} roll di gudang ini belum bisa dicatat letaknya.`, bolehUbah ? "Buat rak beserta tingkat dan kotaknya sekaligus, lalu cetak labelnya." : "Minta Admin Gudang membuat susunannya."])}
              {...(bolehUbah ? { actionLabel: "Buat rak", onAction: () => setJendela("tambah") } : {})} />
            {belum.rolls > 0 && <section className="section-card" data-testid="lp-tanpa-rak">{kepala("Belum punya rak", ketBelum)}{isiBin(null, { bolehTaruh: false })}</section>}
          </>
        ) : (
          <DaftarRincian testId="lp-dua" bentuk="peta" buka={lihat} judul={lemari?.nama || zona?.nama || (pilih.zona === YATIM ? "Alamat tak terdaftar" : "Belum punya rak")} labelKembali="Zona dan rak"
            onTutup={() => { if (diCari) { setCari(""); setTeks(""); } setLihat(false); }}
            daftar={<DaftarZona pohon={pohon} pilih={diCari ? {} : kini} sorot={sorot} belum={belum} yatim={yatim} diRak={diRak} onPilih={(p) => { setCari(""); setTeks(""); buka(p); }} />}
            rincian={rincian} />
        )}
      {jendela === "tambah" && <TambahLemari zones={zones} zonaAwal={zona?.id} susunan={susunan} onClose={() => { setJendela(""); susunan.setGalat(""); }} onJadi={(p) => { setJendela(""); buka(p); }} />}
      {jendela === "zona" && zona && <UbahZona zona={zona} susunan={susunan} onClose={() => { setJendela(""); susunan.setGalat(""); }} onHapus={() => { setJendela(""); setPilih({}); setLihat(false); }} />}
      {jendela === "lemari" && lemari && <UbahLemari lemari={lemari} zones={zones} susunan={susunan} onClose={() => { setJendela(""); susunan.setGalat(""); }}
        onHapus={() => { setJendela(""); setPilih({ zona: zona.id }); }} onPindah={(z) => setPilih({ zona: z, lemari: lemari.id })} />}
      {jendela === "bin" && bin && <UbahBin bin={bin} zones={zones} susunan={susunan} onClose={() => { setJendela(""); susunan.setGalat(""); }}
        onHapus={() => { setJendela(""); setPilih({ zona: zona.id, lemari: lemari.id }); }} onPindah={(p) => setPilih({ ...p, bin: bin.id })} />}
      {jendela === "batas" && zona && <IsiBatas tujuan={lemari || zona} susunan={susunan} onClose={() => { setJendela(""); susunan.setGalat(""); }} />}
      {jendela === "taruh" && bin && <TaruhKeBin whId={whId} bin={bin} canOverride={bolehLewatBatas} onClose={() => setJendela("")} onDone={() => { setJendela(""); muat(); }} />}
    </div>
  );
}
