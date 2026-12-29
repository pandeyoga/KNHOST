/**
 * Susunan gudang (T-40, pemilik 28 Des 2026): denah rak di kiri, isi yang ditekan di kanan. Alamatnya baris dan nomor rak; rak yang bertingkat menampilkan
 * tampak depannya dulu. Dari sini roll dicari, ditaruh, dan dipindah, label dicetak, denah diatur, dan susunan diubah lewat jendela (`UbahSusunan`). Raknya
 * dipakai bersama, jadi isinya semua PT; saringan PT dan kata cari menyorot raknya di denah.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronRight, LayoutGrid, MapPin, MapPinOff, PackageOpen, Pencil, Plus, Printer } from "lucide-react";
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
import Denah, { AturDenah } from "./Denah";
import { namaPendek, persenIsi, warnaIsi } from "./denah";
import GambarRak, { ArtiWarna } from "./GambarRak";
import HasilCari from "./HasilCari";
import IsiBin from "./IsiBin";
import NodeRulesEditor from "./NodeRulesEditor";
import OrphanPanel from "./OrphanPanel";
import TaruhKeBin from "./TaruhKeBin";
import { IsiBatas, TambahRak, UbahBin, UbahLemari, UbahZona } from "./UbahSusunan";
import { bagianDi, bertingkat, cariBin, kunciKode, lemariBin, semuaBin, susun, teksSisa } from "./susunan";
import useSusunan from "./useSusunan";

const BATAS_LABEL = 400;   // satu berkas cetak; lebih dari ini peramban HP kewalahan
const MIN_CARI = 2;
const BELUM = "belum", YATIM = "yatim";   // pilihan "belum punya rak" dan "alamat tak terdaftar"
const kalimat = (daftar) => daftar.filter(Boolean).join(" ");

/** Baris di atas denah: roll di luar rak. `angka` = { rolls, ket }. */
function BarisLuar({ testId, ikon: Ikon, nama, angka, aktif, onPilih }) {
  return (
    <button type="button" data-testid={testId} data-luar="" aria-current={aktif || undefined} onClick={onPilih} className={`kn-baris-peta ${aktif ? "row-focus" : ""}`}>
      <Ikon size={15} className={`shrink-0 ${angka.rolls ? "text-kn-warning-text" : "text-kn-text-2"}`} aria-hidden="true" />
      <span className="min-w-0 flex-1"><b className={`block leading-snug ${aktif ? "text-kn-action" : ""}`}>{nama}</b>{angka.ket && <span className="block text-fs-12 text-kn-text-2">{angka.ket}</span>}</span>
      <span className="shrink-0 font-semibold tabular-nums">{formatQty(angka.rolls)} roll</span>
      <ChevronRight size={15} className="shrink-0 text-kn-text-2" aria-hidden="true" />
    </button>
  );
}

function Kepala({ judul, ket, children }) {
  return (
    <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-kn-divider px-3.5 py-2.5" data-testid="lp-kepala">
      <div className="min-w-0 flex-1">
        <h2 className="truncate text-fs-16 font-bold text-kn-text" title={typeof judul === "string" ? judul : undefined}>{judul}</h2>
        <p className="text-fs-13 text-kn-text-2">{ket}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export default function SusunanGudang({ whId, namaGudang, loc, zones, milikPt, namaPt, memuat, binOptions, bolehUbah, bolehTaruh, bolehLewatBatas, bolehRiwayat, belum, yatim, diRak, muat, segar }) {
  const [pilih, setPilih] = useState({});            // { zona, lemari, bin }
  const [lihat, setLihat] = useState(false);         // layar sempit: rinciannya sedang dibuka
  const [cari, setCari] = useState("");
  const [teks, setTeks] = useState("");
  const [hasil, setHasil] = useState(null);
  const [galatCari, setGalatCari] = useState(null);
  const [jendela, setJendela] = useState("");        // "" | tambah | zona | lemari | bin | batas | batas-gudang | taruh
  const [atur, setAtur] = useState(false);           // denahnya sedang diatur
  const [galatCetak, setGalatCetak] = useState("");
  const [cariIsi, setCariIsi] = useState("");        // kata cari yang dibawa ke daftar roll rak itu
  const susunan = useSusunan({ whId, loc, muat });

  useEffect(() => { const t = setTimeout(() => setTeks(cari.trim().length >= MIN_CARI ? cari.trim() : ""), 350); return () => clearTimeout(t); }, [cari]);
  useEffect(() => { setPilih({}); setLihat(false); setCari(""); setTeks(""); setAtur(false); }, [whId]);
  const cariLetak = useCallback(async () => {
    if (!teks) { setHasil(null); return; }
    setGalatCari(null);
    try { setHasil((await axios.get(`${API}/inventory/roll-groups`, { params: { level: "address", warehouse_id: whId, q: teks, page_size: 200 } })).data); }
    catch (e) { setHasil(null); setGalatCari(e); }
  }, [teks, whId]);
  useEffect(() => { setHasil(null); cariLetak(); }, [cariLetak]);
  useEffect(() => { if (segar && teks) cariLetak(); }, [segar]);   // eslint-disable-line react-hooks/exhaustive-deps

  const isi = useMemo(() => Object.fromEntries((loc?.bins || []).map((b) => [b.bin_id, b])), [loc]);
  const milikCari = useMemo(() => (teks && hasil ? Object.fromEntries(hasil.groups.filter((g) => g.bin_id).map((g) => [g.bin_id, g.roll_count])) : null), [teks, hasil]);
  const sorot = milikCari ? "cocok" : milikPt ? `milik ${namaPt}` : "";
  const pohon = useMemo(() => susun(zones, isi, milikCari || milikPt), [zones, isi, milikCari, milikPt]);
  const jumlah = useMemo(() => pohon.reduce((t, z) => Object.fromEntries(Object.entries(z.jumlah).map(([k, v]) => [k, (t[k] || 0) + v])), {}), [pohon]);
  const binKode = useMemo(() => (teks ? semuaBin(pohon).filter((b) => b.kode.toLowerCase().includes(teks.toLowerCase())) : []), [pohon, teks]);
  const warna = useMemo(() => new Set(pohon.flatMap((z) => z.lemari.map((r) => warnaIsi(r.jumlah)))), [pohon]);
  const adaKotak = pohon.some((z) => z.lemari.some(bertingkat));

  const diLuar = pilih.zona === BELUM || pilih.zona === YATIM;   // roll yang tidak di rak mana pun
  const zona = diLuar ? null : pohon.find((z) => z.id === pilih.zona) || null;
  const lemari = zona?.lemari.find((r) => r.id === pilih.lemari) || null;
  const dibagi = Boolean(lemari) && bertingkat(lemari);
  const satuBin = lemari && !dibagi ? semuaBin([{ lemari: [lemari] }])[0] : null;
  const bin = satuBin || (lemari && pilih.bin ? cariBin([zona], pilih.bin) : null);
  const diCari = Boolean(teks) && !pilih.dariCari;
  // Belum ada yang ditekan: di komputer kanannya menampilkan kerja pertama orang gudang, roll yang belum punya rak.
  const tampilBelum = pilih.zona === BELUM || (!pilih.zona && !zona);
  const buka = (p, bawaCari = "") => { setPilih(p); setCariIsi(bawaCari); setLihat(true); };
  const kosongkanCari = () => { setCari(""); setTeks(""); };

  const bukaHasil = (r) => {
    if (r.bin_id && !r.bin) { buka({ zona: YATIM, dariCari: true }); return; }
    const kata = r.isiBin ? "" : teks;
    if (!r.bin_id) { buka({ zona: BELUM, dariCari: true }, kata); return; }
    const l = lemariBin(pohon, r.bin_id);
    buka({ zona: l.zona, lemari: l.id, bin: r.bin_id, dariCari: true }, kata);
  };
  // Pindai kode rak lalu Enter = raknya terbuka, tinggal Taruh roll di sini.
  const bukaKode = () => {
    const t = cari.trim().toLowerCase(), b = t && semuaBin(pohon).find((x) => kunciKode(x.kode) === kunciKode(t));
    if (b) { const l = lemariBin(pohon, b.id); kosongkanCari(); buka({ zona: l.zona, lemari: l.id, bin: b.id }); }
  };
  const cetak = async (bins) => {
    setGalatCetak("");
    if (bins.length > BATAS_LABEL) { setGalatCetak(`${formatQty(bins.length)} label terlalu banyak untuk sekali cetak. Cetak per baris atau per rak.`); return; }
    if (!await printRackLabels(bins, { gudang: namaGudang })) setGalatCetak("Jendela cetaknya ditahan peramban. Izinkan jendela baru untuk alamat ini, lalu tekan Cetak label lagi.");
  };
  // Bagian yang sedang diubah ternyata sudah dihapus orang lain: jendelanya tidak hilang begitu saja. (Menghapus sendiri menutup jendelanya lebih dulu.)
  const lenyap = (jendela === "zona" && !zona) || (jendela === "lemari" && !lemari) || (["bin", "taruh"].includes(jendela) && !bin) || (jendela === "batas" && !zona);
  useEffect(() => {
    if (!lenyap || susunan.sibuk) return undefined;
    const t = setTimeout(() => { setJendela(""); setGalatCetak("Bagian yang sedang Anda ubah baru saja dihapus orang lain, jadi isiannya tidak tersimpan."); }, 60);
    return () => clearTimeout(t);
  }, [lenyap, susunan.sibuk]);
  // Petugas tanpa izin susunan tetap bisa membaca aturannya: ia yang menaruh rollnya.
  const aturan = (node, id, judul) => !bolehUbah && <NodeRulesEditor node={node} testId={id} judul={judul} canEdit={false} />;
  const tutupJendela = () => { setJendela(""); susunan.setGalat(""); };

  const ringkas = (j, kata) => bagianDi([j.batas > 0 && !j.tanpaBatas ? `${formatQty(j.roll)} dari ${formatQty(j.batas)} roll` : `${formatQty(j.roll)} roll`, kata && `${formatQty(j.terisi)} dari ${formatQty(j.bin)} ${kata} terisi`,
    j.batas > 0 && `sisa ${formatQty(j.sisa)} tempat`, sorot && `${formatQty(j.milik)} ${sorot}`]);
  const isiBin = (b, tambahan = {}) => (
    <IsiBin whId={whId} bin={b} awalCari={cariIsi} segar={segar} binOptions={binOptions} bolehTaruh={bolehTaruh} canOverride={bolehLewatBatas} bolehRiwayat={bolehRiwayat} onChanged={muat} {...tambahan} />
  );
  // Tiga keadaan yang berbeda: gudangnya kosong, semua rollnya sudah di rak, atau raknya memang belum dibuat.
  const adaRak = jumlah.bin > 0, isiGudang = loc?.total_rolls || 0;
  const kosongBelum = !isiGudang ? { title: "Gudang ini belum berisi roll.", text: "Roll yang diterima akan muncul di sini sampai ditaruh di rak." }
    : { title: "Semua roll di gudang ini sudah punya rak.", text: `${formatQty(isiGudang)} roll sudah tercatat letaknya. Tekan satu rak di denah untuk melihat isinya.` };
  const ketBelum = !belum.rolls ? "Tidak ada roll yang menunggu ditaruh." : !adaRak ? `${formatQty(belum.rolls)} roll menunggu, tetapi raknya belum dibuat.`
    : `${formatQty(belum.rolls)} roll menunggu ditaruh. Pilih kedatangannya, atau centang rollnya.`;
  const tombolTaruh = (b) => bolehTaruh && <Button kecil jenis="utama" icon={MapPin} testId="lp-taruh-bin" onClick={() => { setPilih((p) => ({ ...p, bin: b.id })); setJendela("taruh"); }}>Taruh roll di sini</Button>;

  let rincian;
  if (diCari) {
    rincian = <HasilCari teks={teks} hasil={hasil} galat={galatCari} onUlang={cariLetak} binKode={binKode} onBuka={bukaHasil} binOf={(id) => cariBin(pohon, id)} />;
  } else if (pilih.zona === YATIM) {
    rincian = <><Kepala judul="Alamat tak terdaftar" ket="Raknya sudah tidak ada di susunan gudang. Cek letaknya di gudang, lalu betulkan alamatnya." /><OrphanPanel whId={whId} binOptions={binOptions} segar={segar} onChanged={muat} /></>;
  } else if (lemari) {
    const j = lemari.jumlah;
    rincian = (
      <>
        <Kepala judul={lemari.nama || "Rak tanpa nama"} ket={kalimat([`${zona.nama}.`, ringkas(j, dibagi && "kotak"), satuBin?.fungsi && `${satuBin.fungsi}.`])}>
          <Button kecil icon={Printer} testId="lp-cetak-lemari" disabled={!j.bin} onClick={() => cetak(semuaBin([{ lemari: [lemari] }]))}>Cetak label</Button>
          {aturan(lemari.node, "lp-aturan-rak", lemari.nama)}
          {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-lemari" onClick={() => setJendela("lemari")}>Ubah rak</Button>}
          {satuBin && tombolTaruh(satuBin)}
        </Kepala>
        {j.tanpaBatas > 0 && <p className="border-b border-kn-divider px-3.5 py-2 text-fs-12 text-kn-text-2" data-testid="lp-tanpa-batas">Batas isinya belum diatur, jadi yang tampil jumlah rollnya saja.
          {bolehUbah && <button type="button" className="link-button ml-1.5" data-testid="lp-isi-batas-rak" onClick={() => setJendela("batas")}>Isi batasnya</button>}</p>}
        {dibagi && <GambarRak lemari={lemari} sorot={sorot} binAktif={bin?.id} onPilih={(b) => { setPilih({ zona: zona.id, lemari: lemari.id, bin: b.id, dariCari: pilih.dariCari }); setCariIsi(diCari ? teks : ""); }} />}
        {!j.bin ? <EmptyState title="Rak ini belum punya alamat." text="Tambahkan tingkat dan kotaknya lewat Ubah rak." testId="lp-rak-kosong" />
          : dibagi && bin ? (
            <section className="border-t border-[color:var(--kn-line)]" data-testid="lp-bin" aria-label={`Isi kotak ${bin.kode}`}>
              <Kepala judul={<>Kotak <span className="font-mono">{bin.kode}</span></>} ket={bagianDi([bin.path[2], `${formatQty(bin.roll)} roll`, teksSisa(bin) || "batas isi belum diatur", bin.fungsi])}>
                <Button kecil icon={Printer} testId="lp-cetak-bin" onClick={() => cetak([bin])}>Cetak label</Button>
                {aturan(bin.node, "lp-aturan-kotak", bin.kode)}
                {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-bin" onClick={() => setJendela("bin")}>Ubah kotak</Button>}
                {tombolTaruh(bin)}
              </Kepala>
              {isiBin(bin)}
            </section>
          ) : dibagi ? <p className="border-t border-kn-divider px-3.5 py-3 text-fs-13 text-kn-text-2">Tekan satu kotak untuk melihat roll di dalamnya, menaruh, atau memindahkannya.</p>
            : <section data-testid="lp-bin" aria-label={`Isi rak ${bin.kode}`}>{isiBin(bin)}</section>}
      </>
    );
  } else if (zona) {
    rincian = (
      <>
        <Kepala judul={zona.nama || "Baris tanpa nama"} ket={bagianDi([`${formatQty(zona.lemari.length)} rak`, ringkas(zona.jumlah)])}>
          <Button kecil icon={Printer} testId="lp-cetak-zona" disabled={!zona.jumlah.bin} onClick={() => cetak(semuaBin([zona]))}>Cetak label</Button>
          {aturan(zona.node, "lp-aturan-baris", zona.nama)}
          {bolehUbah && zona.jumlah.bin > 0 && <Button kecil testId="lp-batas-zona" onClick={() => setJendela("batas")}>Batas isi</Button>}
          {bolehUbah && <Button kecil icon={Pencil} testId="lp-ubah-zona" onClick={() => setJendela("zona")}>Ubah baris</Button>}
        </Kepala>
        {zona.lemari.length ? zona.lemari.map((r) => {
          const p = persenIsi(r.jumlah);
          return (
            <button key={r.id} type="button" className="kn-baris-peta" data-testid={`lp-baris-${r.id}`} onClick={() => buka({ zona: zona.id, lemari: r.id })}>
              <span className="kn-contoh-warna" data-isi={warnaIsi(r.jumlah)} aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate font-semibold">{r.nama || namaPendek(r.nama)}</span>
              {sorot && <span className="shrink-0 text-fs-12 text-kn-text-2">{formatQty(r.jumlah.milik)} {sorot}</span>}
              <span className="shrink-0 tabular-nums">{formatQty(r.jumlah.roll)} roll{p != null ? `, ${p}%` : ""}</span>
              <ChevronRight size={15} className="shrink-0 text-kn-text-2" aria-hidden="true" />
            </button>);
        }) : <EmptyState title={`Belum ada rak di ${zona.nama}.`} testId="lp-zona-kosong" {...(bolehUbah ? { actionLabel: "Tambah rak", onAction: () => setJendela("tambah") } : {})} />}
      </>
    );
  } else {
    rincian = <><Kepala judul="Belum punya rak" ket={ketBelum} />{isiBin(null, { kosong: kosongBelum })}</>;
  }

  const kosong = !memuat && !zones.length;
  const luas = bagianDi([`${formatQty(jumlah.terisi || 0)} dari ${formatQty(jumlah.bin || 0)} ${adaKotak ? "kotak" : "rak"} terisi`, `${formatQty(diRak.rolls)} roll di rak`, jumlah.batas > 0 && `sisa ${formatQty(jumlah.sisa)} tempat`]);
  const denah = (
    <section className="section-card flex-1" data-testid="lp-kartu-denah" aria-label="Denah gudang">
      <Kepala judul={namaGudang || "Denah gudang"} ket={<span data-testid="lp-seluruh">{luas}</span>}>
        {bolehUbah && !atur && adaRak && <span className="max-lg:hidden"><Button kecil icon={LayoutGrid} testId="lp-atur" onClick={() => { kosongkanCari(); setAtur(true); }}>Atur denah</Button></span>}
      </Kepala>
      {atur ? <AturDenah pohon={pohon} tanda={loc?.tanda || []} susunan={susunan} onSelesai={() => setAtur(false)} /> : (
        <>
          <BarisLuar testId="lp-pilih-belum" ikon={PackageOpen} nama="Belum punya rak" angka={belum} aktif={!diCari && tampilBelum} onPilih={() => { kosongkanCari(); buka({ zona: BELUM }); }} />
          {yatim.rolls > 0 && <BarisLuar testId="lp-pilih-yatim" ikon={MapPinOff} nama="Alamat tak terdaftar" angka={yatim} aktif={!diCari && pilih.zona === YATIM} onPilih={() => { kosongkanCari(); buka({ zona: YATIM }); }} />}
          <Denah pohon={pohon} tanda={loc?.tanda} pilih={diCari || diLuar ? {} : pilih} sorot={sorot} onPilih={(p) => buka({ ...p, dariCari: Boolean(teks) }, teks)} />
          <div className="border-t border-kn-divider px-3.5 py-2.5"><ArtiWarna ada={warna} tanpaBatas={jumlah.tanpaBatas} onIsiBatas={bolehUbah ? () => setJendela("batas-gudang") : undefined} /></div>
        </>
      )}
    </section>
  );
  return (
    <div className="space-y-3" data-testid="lp-susunan">
      {!atur && <ListToolbar testId="lp-susunan-bilah" actions={bolehUbah && !kosong && <Button jenis="utama" icon={Plus} testId="lp-tambah-lemari" onClick={() => setJendela("tambah")}>Tambah rak</Button>}>
        <SearchInput value={cari} onChange={(v) => { setCari(v); setPilih((p) => ({ ...p, dariCari: false })); setCariIsi(""); if (v.trim().length >= MIN_CARI) setLihat(true); }}
          placeholder="Cari letak roll, barang, atau rak" testId="lp-cari" onKeyDown={(e) => { if (e.key === "Enter") bukaKode(); }} />
        <SaringanPt />
      </ListToolbar>}
      {galatCetak && <ErrorNotice message={galatCetak} onDismiss={() => setGalatCetak("")} testId="lp-cetak-galat" />}
      {memuat ? <EmptyState kind="loading" what="denah gudang" testId="lp-susunan-memuat" />
        : kosong ? (
          <>
            <EmptyState title="Rak di gudang ini belum dibuat." testId="lp-susunan-kosong"
              text={kalimat([belum.rolls > 0 && `${formatQty(belum.rolls)} roll di gudang ini belum bisa dicatat letaknya.`, bolehUbah ? "Buat barisnya beserta nomor raknya sekaligus, lalu cetak labelnya." : "Minta Admin Gudang membuat susunannya."])}
              {...(bolehUbah ? { actionLabel: "Buat rak", onAction: () => setJendela("tambah") } : {})} />
            {belum.rolls > 0 && <section className="section-card" data-testid="lp-tanpa-rak"><Kepala judul="Belum punya rak" ket={ketBelum} />{isiBin(null, { bolehTaruh: false })}</section>}
          </>
        ) : atur ? denah : (
          <DaftarRincian testId="lp-dua" buka={lihat} judul={lemari?.nama || zona?.nama || (pilih.zona === YATIM ? "Alamat tak terdaftar" : diCari ? "Hasil cari" : "Belum punya rak")} labelKembali="Denah gudang"
            onTutup={() => { if (diCari) kosongkanCari(); setLihat(false); }} daftar={denah} rincian={rincian} />
        )}
      {jendela === "tambah" && <TambahRak zones={zones} zonaAwal={zona?.id} susunan={susunan} onClose={tutupJendela} onJadi={(p) => { setJendela(""); buka(p); }} />}
      {jendela === "zona" && zona && <UbahZona zona={zona} susunan={susunan} onClose={tutupJendela} onHapus={() => { setJendela(""); setPilih({}); setLihat(false); }} />}
      {jendela === "lemari" && lemari && <UbahLemari lemari={lemari} zones={zones} susunan={susunan} onClose={tutupJendela}
        onHapus={() => { setJendela(""); setPilih({ zona: zona.id }); }} onPindah={(z) => setPilih({ zona: z, lemari: lemari.id })} />}
      {jendela === "bin" && bin && <UbahBin bin={bin} zones={zones} susunan={susunan} onClose={tutupJendela}
        onHapus={() => { setJendela(""); setPilih({ zona: zona.id, lemari: lemari.id }); }} onPindah={(p) => setPilih({ ...p, bin: bin.id })} />}
      {jendela === "batas" && zona && <IsiBatas tujuan={{ id: (lemari || zona).id, nama: (lemari || zona).nama, jumlah: (lemari || zona).jumlah, kotak: dibagi || (!lemari && zona.lemari.some(bertingkat)) }} zones={zones} susunan={susunan} onClose={tutupJendela} />}
      {jendela === "batas-gudang" && <IsiBatas tujuan={{ id: "", nama: `semua rak ${namaGudang || ""}`.trim(), jumlah, kotak: adaKotak }} zones={zones} susunan={susunan} onClose={tutupJendela} />}
      {jendela === "taruh" && bin && <TaruhKeBin whId={whId} bin={bin} canOverride={bolehLewatBatas} onClose={() => setJendela("")} onDone={() => { setJendela(""); muat(); }} />}
    </div>
  );
}
