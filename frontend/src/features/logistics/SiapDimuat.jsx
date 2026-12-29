/**
 * Siap dimuat — barang pesanan yang sudah di tempat muat: gedung Transit, atau gudang yang mengirim langsung (Soreang, Jakarta). Satu-satunya
 * tempat pengiriman dibuat: kiriman dicentang, panel "Pengiriman baru" di sampingnya memilih truk atau ekspedisinya.
 *
 * Transit melihat kelengkapan per gudang asal; yang belum lengkap menunggu, atau dikirim dulu yang sudah ada. Barang yang masih dibawa dari
 * gudang penyimpanan diterima di sini juga. Kiriman yang ditahan tidak bisa dicentang dan sebabnya tertulis.
 */
import { useEffect, useMemo, useState } from "react";
import { BellRing, KeyRound, Lock, Truck } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import FormModal from "../../components/FormModal";
import { formatDateId } from "../../components/KNDatePicker";
import { Kotak } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import DocNumber from "../../components/DocNumber";
import ResponsiveTable from "../../components/ResponsiveTable";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useIsMobile from "../../hooks/useIsMobile";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime, todayWib } from "../../utils/formatters";
import { useMuat, useTunda } from "../mobile/bersama/bagian";
import DaftarBawaan, { useBawaan } from "../wms/alur/Bawaan";
import KelengkapanAsal from "../wms/alur/KelengkapanAsal";
import { TanpaTag } from "../wms/muat/PenahanMuat";
import { TOPIK_SIAP, mintaIzinKirim, ukuran, ukuranRoll } from "../wms/alur/alurKirim";
import { IsianPengiriman, keMuatan, kunciMuatan, rollIkut, usePengiriman } from "./rencana/isianPengiriman";
import PerjalananForm from "./rencana/PerjalananForm";
import { satuPerjalanan, simpanPerjalanan } from "./rencana/rencanaApi";

const SARING = [["", "Semua"], ["armada", "Armada sendiri"], ["ekspedisi", "Ekspedisi"], ["ambil", "Diambil"], ["tahan", "Ditahan"]];
const jenis = (k) => (!k.boleh ? "tahan" : k.cara === "ambil" ? "ambil" : k.kurir?.jenis === "ekspedisi" ? "ekspedisi" : "armada");
export const kurirnya = (k) => k.kurir?.sebutan || (k.cara === "ambil" ? "Diambil pelanggan" : k.kurir?.jenis === "ekspedisi" ? [k.kurir.ekspedisi_nama || "Ekspedisi", k.kurir.layanan].filter(Boolean).join(", ") : k.kurir?.jenis === "kurir_pelanggan" ? "Kurir pelanggan" : "Armada sendiri");
/** Sudah lebih dari 3 hari di tempat muat. */
export const lamaDiam = (k) => { const h = k.sejak ? Math.floor((Date.now() - Date.parse(k.sejak)) / 86400000) : 0; return h > 3 ? h : 0; };
const nomorUji = kunciMuatan;

/** Kabar kiriman yang tidak boleh berangkat, dan tombol meminta izinnya. Sama di komputer dan HP. */
export function KirimanDitahan({ k, gudangId, onBerubah, hp = false, testId }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const t = k.tahan;
  if (!t) return null;
  const siapa = { keuangan: "Finance", kepala_gudang: "Kepala Gudang" }[t.minta_izin];
  const minta = async () => {
    setSibuk(true); setGalat("");
    try { const r = await mintaIzinKirim(k, gudangId); notifySuccess(r?.penerima === 0 ? "Belum ada yang bisa memberi izin" : `Izin diminta ke ${siapa}`, r?.penerima === 0 ? "Minta Admin memberi hak izin ini ke salah satu akun." : ""); await onBerubah?.(); }
    catch (e) { setGalat(apiErrorText(e, "Belum terkirim. Coba lagi.")); }
    setSibuk(false);
  };
  return (
    <div className={`grid justify-items-start gap-1.5 whitespace-normal ${hp ? "kn-hp-info" : "text-fs-13"}`} data-testid={testId}>
      <p className="text-kn-danger-text"><b>Ditahan.</b> {t.kalimat}</p>
      {t.diminta_pada && <p className={hp ? "kn-hp-support" : "text-fs-12 text-kn-text-2"}>Izin sudah diminta {formatDateTime(t.diminta_pada)}</p>}
      {siapa && <Button kecil={!hp} className={hp ? "btn-touch w-full" : ""} icon={BellRing} sibuk={sibuk} onClick={minta} testId={testId ? `${testId}-minta` : undefined}>{t.diminta_pada ? "Ingatkan lagi" : `Minta izin ${siapa}`}</Button>}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} />
    </div>
  );
}

/** Isian pengiriman baru: panel di samping tabel, atau jendela di layar sempit. */
function PengirimanBaru({ s, tempat, jendela, onClose }) {
  const n = s.muatan.length, roll = s.muatan.flatMap(rollIkut);
  const label = n ? `Buat pengiriman, ${n} surat jalan` : "Buat pengiriman";
  const kaki = <p className="text-fs-12 text-kn-text-2">Surat jalannya bisa langsung dicetak. Stok baru keluar saat tombol Berangkat ditekan.</p>;
  const jumlah = roll.length > 0 && <p className="flex justify-between gap-3 border-t border-kn-divider pt-2 text-fs-14" data-testid="siap-jumlah"><span>Jumlah</span><b className="tabular-nums">{roll.length} roll, {ukuranRoll(roll)}</b></p>;
  const kurang = s.kurang && <p className="text-fs-13 text-kn-warning-text" role="status" data-testid="perjalanan-kurang">{s.kurang}</p>;
  if (jendela) {
    return (
      <FormModal open onClose={onClose} icon={Truck} title="Pengiriman baru" subtitle={tempat} testId="siap-form" busy={s.sibuk} error={s.galat} onSubmit={s.simpan} submitLabel={label} submitTestId="siap-buat" submitDisabled={!n || Boolean(s.kurang)}>
        <div className="grid gap-3"><IsianPengiriman s={s} />{jumlah}{kurang}{kaki}</div></FormModal>
    );
  }
  return (
    <Kotak judul="Pengiriman baru" ikon={Truck} testId="siap-panel" className="kn-rincian-lekat">
      {!n ? <EmptyState compact icon={Truck} title="Centang kiriman yang naik satu truk atau satu ekspedisi." testId="siap-panel-kosong" /> : (
        <div className="grid gap-3"><IsianPengiriman s={s} rapat />{jumlah}{kurang}
          <ErrorNotice message={s.galat} onDismiss={() => s.setGalat("")} testId="siap-galat" />
          <Button jenis="utama" className="w-full" sibuk={s.sibuk} disabled={Boolean(s.kurang)} onClick={s.simpan} testId="siap-buat">{label}</Button>{kaki}</div>)}
    </Kotak>
  );
}

export default function SiapDimuat({ canManage = false, cariAwal = "", onBuka, onJumlah }) {
  const [q, setQ] = useState(cariAwal);
  const [saring, setSaring] = useState("");
  const [gudang, setGudang] = useState("");
  const [pilihan, setPilihan] = useState({ tempat: "", muatan: [] });      // satu pengiriman = satu tempat muat
  const [jendela, setJendela] = useState(false);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const [isi, setIsi] = useState(null);           // pengiriman yang sudah direncanakan tanpa roll, sedang diisi
  useEffect(() => { setQ(cariAwal); }, [cariAwal]);
  const cari = useTunda(q.trim());
  const sempit = useIsMobile(1279);
  const muat = useMuat("/logistics/siap-dimuat", { params: { ...(cari ? { cari } : {}), ...(gudang ? { gudang } : {}) }, topik: TOPIK_SIAP });
  const bawaan = useBawaan("masuk", { cari, gudang });
  const tempat = useMemo(() => muat.data?.tempat || [], [muat.data]);
  const semua = tempat.flatMap((t) => t.kiriman);
  useEffect(() => { if (muat.data && !cari && !gudang) onJumlah?.(semua.length); }, [muat.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const setMuatan = (f) => setPilihan((x) => { const m = typeof f === "function" ? f(x.muatan) : f; return { tempat: m.length ? x.tempat : "", muatan: m }; });
  const s = usePengiriman({ muatan: pilihan.muatan, setMuatan, gudangId: pilihan.tempat, onSaved: (p) => { setPilihan({ tempat: "", muatan: [] }); setJendela(false); s.kosongkan(); segar(); onBuka(p.id); } });
  const segar = async () => { await Promise.all([muat.muat({ quiet: true }), bawaan.muat.muat({ quiet: true })]); };
  // Barang yang baru tiba ikut di kiriman yang sudah dicentang utuh; yang sudah dibawa orang lain hilang dari pilihan.
  useEffect(() => {
    if (!muat.data || !pilihan.muatan.length) return;
    const kini = new Map((tempat.find((t) => t.warehouse_id === pilihan.tempat)?.kiriman || []).map((k) => [kunciMuatan(k), k]));
    setMuatan((x) => x.filter((m) => kini.get(m.kunci)?.boleh || (cari && !kini.has(m.kunci))).map((m) => { const k = kini.get(m.kunci); return k ? { ...m, versi: k.versi, rolls: k.rolls, tanpa_tag: k.tanpa_tag || null, dipilih: m.dipilih && m.dipilih.filter((i) => k.rolls.some((r) => r.roll_id === i)) } : m; }));
  }, [muat.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const dipilih = (k) => pilihan.muatan.some((m) => m.kunci === kunciMuatan(k));
  const ganti = (t, k) => setPilihan((x) => (x.muatan.some((m) => m.kunci === kunciMuatan(k)) ? { ...x, muatan: x.muatan.filter((m) => m.kunci !== kunciMuatan(k)) }
    : x.tempat && x.tempat !== t.warehouse_id && x.muatan.length ? x : { tempat: t.warehouse_id, muatan: [...x.muatan, keMuatan(k)] }));
  const lainTempat = (t) => Boolean(pilihan.muatan.length && pilihan.tempat !== t.warehouse_id);
  // Diambil pelanggan: pengirimannya dibuat dengan kode ambil, lalu rinciannya terbuka untuk serah terima.
  const serahkan = async (t, k) => {
    setSibuk(kunciMuatan(k)); setGalat("");
    try {
      const p = await simpanPerjalanan("", { warehouse_id: t.warehouse_id, mode: "diambil", tanggal: todayWib(), muatan: [{ order_id: k.order_id, rencana_id: k.rencana_id || "", versi: k.versi, ...(k.surat_lama ? { surat_lama: k.surat_lama.shipment_no } : { roll_ids: k.rolls.map((r) => r.roll_id) }) }], jemput: [], catatan: "", alasan: "" });
      await segar(); onBuka(p.id);
    } catch (e) { setGalat(apiErrorText(e, "Belum bisa disiapkan. Coba lagi.")); }
    setSibuk("");
  };
  const isiRencana = async (k) => { setSibuk(kunciMuatan(k)); setGalat(""); try { setIsi(await satuPerjalanan(k.direncanakan.id)); } catch (e) { setGalat(apiErrorText(e, "Pengirimannya belum bisa dibuka. Coba lagi.")); } setSibuk(""); };
  const bebas = (k) => k.boleh && k.cara !== "ambil" && !k.direncanakan;
  const keadaan = (t, k) => {
    const tid = nomorUji(k), diam = lamaDiam(k);
    if (!k.boleh) return <KirimanDitahan k={k} gudangId={t.warehouse_id} onBerubah={segar} testId={`siap-tahan-${tid}`} />;
    return (
      <span className="grid min-w-[190px] justify-items-start gap-1.5 whitespace-normal" onClick={(e) => e.stopPropagation()}>
        {k.surat_lama ? <StatusBadge tone="warning" label="Surat jalan lama" title="Sudah tercatat terjual di versi sebelumnya. Berangkat tidak mencatatnya dua kali." /> : k.lengkap && <StatusBadge tone="success" icon="check" label="Lengkap" />}
        {!k.surat_lama && (k.asal || []).length > 0 && (!k.lengkap || k.asal.length > 1) && <div className="w-full"><KelengkapanAsal di={t.gudang} asal={k.asal} ditunggu={k.lengkap ? "" : k.ditunggu} testId={`siap-asal-${tid}`} /></div>}
        {k.cara === "ambil" ? canManage && <Button kecil icon={KeyRound} sibuk={sibuk === kunciMuatan(k)} disabled={Boolean(sibuk)} onClick={() => serahkan(t, k)} testId={`siap-serah-${tid}`}>Serahkan dengan kode</Button>
          : k.direncanakan ? canManage && <><span className="text-fs-12 text-kn-text-2">Direncanakan naik {[k.direncanakan.number, k.direncanakan.armada].filter(Boolean).join(", ")}</span><Button kecil icon={Truck} sibuk={sibuk === kunciMuatan(k)} disabled={Boolean(sibuk)} onClick={() => isiRencana(k)} testId={`siap-isi-${tid}`}>Masukkan ke {k.direncanakan.number}</Button></>
          : !k.lengkap && !k.surat_lama && canManage && <Button kecil aria-pressed={dipilih(k)} jenis={dipilih(k) ? "utama" : "biasa"} disabled={lainTempat(t)} onClick={() => ganti(t, k)} testId={`siap-dulu-${tid}`}>{dipilih(k) ? "Dikirim dulu" : `Kirim ${k.siap.roll} roll dulu`}</Button>}
        <TanpaTag isi={k.tanpa_tag} onBerubah={segar} testId={`siap-tanpa-tag-${tid}`} />
        {diam > 0 && <span className="text-fs-12 text-kn-warning-text">Sudah {diam} hari di sini</span>}
      </span>
    );
  };
  const kolom = (t) => [
    ...(canManage ? [{ key: "pilih", header: <span className="sr-only">Pilih</span>, mobileLabel: "Pilih", className: "w-10", headerClassName: "w-10", tetap: true, mobile: "badge", render: (k) => (!k.boleh ? <Lock size={16} className="text-kn-danger-text" aria-label="Ditahan" />
      : !bebas(k) ? <span /> : <input type="checkbox" checked={dipilih(k)} disabled={lainTempat(t)} title={lainTempat(t) ? "Satu pengiriman dimuat di satu tempat" : undefined} aria-label={`Pilih ${k.customer_name}, ${k.order_number}`} onClick={(e) => e.stopPropagation()} onChange={() => ganti(t, k)} data-testid={`siap-pilih-${nomorUji(k)}`} />) }] : []),
    { key: "customer_name", header: "Toko", mobile: "title", wrap: true, lebar: 210, tetap: true, render: (k) => <span><b>{k.customer_name}</b><span className="flex flex-wrap items-center gap-x-1.5 text-fs-12 text-kn-text-2"><DocNumber number={k.order_number} entityId={k.entity_id} />{k.kiriman_ke ? `kiriman ${k.kiriman_ke}${k.kiriman_dari ? ` dari ${k.kiriman_dari}` : ""}` : ""}<EntityBadge entityId={k.entity_id} /></span></span> },
    { key: "kota", header: "Tujuan", lebar: 130, priority: 2, render: (k) => <span title={k.tujuan}>{k.cara === "ambil" ? "Diambil" : k.kota || k.tujuan || "Belum diisi"}<span className="block text-fs-12 text-kn-text-2">{k.tanggal ? formatDateId(k.tanggal, "d MMM yyyy") : "Tanpa tanggal"}</span></span> },
    { key: "isi", header: "Isi", align: "right", mobile: "amount", render: (k) => <span><b>{k.siap.roll} roll</b><span className="block text-fs-12 text-kn-text-2">{ukuran(k.siap.jumlah)}</span></span> },
    { key: "kurir", header: "Kirim lewat", lebar: 140, wrap: true, priority: 1, value: kurirnya },
    { key: "keadaan", header: "Keadaan", mobileWrap: true, wrap: true, lebar: 300, tetap: true, render: (k) => keadaan(t, k) },
  ];
  const hitung = Object.fromEntries(SARING.map(([k]) => [k, k ? semua.filter((x) => jenis(x) === k).length : semua.length]));
  const tampil = tempat.map((t) => ({ ...t, kiriman: t.kiriman.filter((k) => !saring || jenis(k) === saring) }));
  const n = pilihan.muatan.length;
  return (
    <div className="grid gap-3" data-testid="siap-dimuat">
      <ListToolbar testId="siap-bilah" count={muat.data ? `${semua.length} kiriman` : ""}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari toko, pesanan, atau tujuan" testId="siap-cari" />
        <SaringanPt />
        <SaringanGudang testId="siap-gudang" value={gudang} onChange={setGudang} options={tempat.map((t) => ({ value: t.warehouse_id, label: t.gudang }))} />
        <FilterChips testId="siap-saring" ariaLabel="Cara kirim" value={saring} onChange={setSaring} options={SARING.filter(([k]) => !k || hitung[k] || saring === k).map(([key, label]) => ({ key, label, count: hitung[key], testId: `siap-saring-${key || "semua"}` }))} />
      </ListToolbar>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="siap-serah-galat" />
      {bawaan.baris.length > 0 && (
        <section aria-label="Masih dibawa dari gudang penyimpanan" className="grid gap-2" data-testid="siap-bawaan">
          <p className="text-fs-14">Masih dibawa dari gudang penyimpanan: <b>{bawaan.baris.length} bawaan, {bawaan.roll} roll</b></p>
          <DaftarBawaan bawaan={bawaan} onBerubah={() => muat.muat({ quiet: true })} testId="bawaan-masuk" />
        </section>)}
      <div className={canManage && !sempit ? "grid grid-cols-[minmax(0,1fr)_336px] items-start gap-3" : "grid gap-3"}>
        <div className="grid min-w-0 gap-3">
          {muat.memuat || (muat.galat && !muat.data) || !tampil.some((t) => t.kiriman.length) ? (
            <ResponsiveTable testId="siap-tabel" rows={[]} columns={kolom({ warehouse_id: "" })} loading={muat.memuat} error={muat.data ? null : muat.galat} onRetry={() => muat.muat()} what="kiriman siap dimuat"
              filtered={Boolean(cari || saring || gudang)} onReset={() => { setQ(""); setSaring(""); setGudang(""); }} empty="Belum ada barang yang siap dimuat. Barang tampil di sini sesudah tiba di Transit, atau sesudah diambil di gudang yang mengirim langsung." />
          ) : tampil.filter((t) => t.kiriman.length).map((t) => (
            <section key={t.warehouse_id} className="min-w-0" aria-label={t.gudang} data-testid={`siap-tempat-${t.warehouse_id}`}>
              <ListToolbar judul={`Barang di ${t.gudang}`} count={`${t.kiriman.length} kiriman`} className="!mb-0" />
              <ResponsiveTable testId={`siap-tabel-${t.warehouse_id}`} rows={t.kiriman} rowKey={kunciMuatan} rowTestId={(k) => `siap-${nomorUji(k)}`} columns={kolom(t)} terpilih={dipilih} rowClassName={(k) => (k.boleh ? "" : "bg-kn-danger-soft")} kolomPemilik={false} />
            </section>))}
        </div>
        {canManage && !sempit && <PengirimanBaru s={s} tempat="" />}
      </div>
      {canManage && sempit && n > 0 && (
        <div className="sticky bottom-0 z-10 flex flex-wrap items-center gap-3 border-t border-kn-divider bg-white px-3.5 py-2.5" data-testid="siap-kaki">
          <span className="min-w-0 flex-1 text-fs-14"><b>{n} kiriman dipilih</b>, {pilihan.muatan.flatMap(rollIkut).length} roll</span>
          <Button jenis="utama" icon={Truck} onClick={() => setJendela(true)} testId="siap-buka-form">Buat pengiriman</Button></div>)}
      {isi && <PerjalananForm perjalanan={isi} onClose={() => setIsi(null)} onSaved={(p) => { setIsi(null); segar(); onBuka(p.id); }} />}
      {jendela && sempit && n > 0 && <PengirimanBaru s={s} jendela tempat={tempat.find((t) => t.warehouse_id === pilihan.tempat)?.gudang || ""} onClose={() => setJendela(false)} />}
    </div>
  );
}
