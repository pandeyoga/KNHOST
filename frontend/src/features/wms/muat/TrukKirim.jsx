/**
 * TrukKirim — pengangkut satu muatan di layar Kirim (PP-03, A08), sama di komputer dan HP.
 *
 * Sudah disusun logistik: truk itu yang dipakai. Beberapa truk: petugasnya memilih yang sedang dimuat. Belum ada: pilih Truk sendiri,
 * Ekspedisi, atau Diambil pelanggan (awalnya menurut rencana sales). Truk dan sopir yang terakhir dipakai gudang ini sudah terpilih; bila
 * perjalanannya hari ini belum berangkat, kiriman ini ikut ke sana dan layarnya mengatakannya sebelum ditekan. Tanpa wewenang menyusun
 * perjalanan: bagian logistik dikabari sendiri, dan kabarnya tampil.
 */
import { useEffect, useState } from "react";
import { Truck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { formatDateId } from "../../../components/KNDatePicker";
import { apiErrorText } from "../../../utils/apiError";
import { formatDateTime } from "../../../utils/formatters";
import ArmadaIsian from "../../logistics/ArmadaIsian";
import PerjalananForm from "../../logistics/rencana/PerjalananForm";
import { daftarKendaraan, daftarSopir, satuRencana } from "../../logistics/rencana/rencanaApi";
import { useEkspedisi } from "../../pos/kiriman/KurirOngkir";
import { CARA_KIRIM, bolehSusunTruk, caraRencana, kabariLogistik, kalimatIkut, namaTruk, perjalananTruk, trukIni, trukTerbuka } from "./muatTruk";
import { isianAwal } from "./useKirim";

const tgl = (v) => formatDateId(v, "dd MMM yyyy");

/** Isian lengkap perjalanan (beberapa kiriman, bagian tiap truk), dibuka dari layar Kirim untuk yang dibagi ke beberapa truk. */
function BagiTruk({ orderId, rencanaId, onJadi, hp, testId }) {
  const [kiriman, setKiriman] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const buka = async () => {
    setSibuk(true); setGalat("");
    try { const r = await satuRencana({ order_id: orderId, rencana_id: rencanaId }); setKiriman({ ...r, baris: r.belum_dimuat?.length ? r.belum_dimuat : r.baris }); } catch (e) { setGalat(apiErrorText(e, "Kirimannya belum bisa dimuat.")); }
    setSibuk(false);
  };
  return (
    <>
      <Button jenis="teks" kecil={!hp} sibuk={sibuk} onClick={buka} testId={testId} className={`!px-0 ${hp ? "btn-touch" : ""}`}>Bagi ke beberapa truk</Button>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
      {kiriman && <PerjalananForm kiriman={[kiriman]} onClose={() => setKiriman(null)} onSaved={(p) => { setKiriman(null); onJadi?.(p); }} />}
    </>
  );
}

/** Pengemudi di baris pertama; nomor polisi, perjalanan, dan tanggalnya di baris kedua, jadi tidak ada yang terpotong di HP. */
const DuaBaris = ({ atas, bawah, testId }) => (
  <span className="min-w-0 flex-1" data-testid={testId}><b className="block break-words">{atas}</b>{bawah && <span className="block break-words text-fs-13 text-kn-text-2">{bawah}</span>}</span>);

/** Kiriman ini ikut perjalanan truk yang sama, atau dibuatkan perjalanan sendiri. */
function IkutPerjalanan({ st, isian, ubah, hp, testId }) {
  const { sama, sopirLain } = perjalananTruk(st, isian);
  if (sopirLain) return <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-sopir-lain`}>Truk ini juga dipakai {sopirLain.number} dengan sopir {sopirLain.driver_name || "lain"} dan belum berangkat. Samakan sopirnya bila barangnya naik truk yang sama.</p>;
  if (!sama) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2" data-testid={`${testId}-ikut`}>
      <p className="min-w-0">{isian.baru ? `Perjalanan baru. Truknya baru bisa membawanya sesudah ${sama.number} pulang.` : kalimatIkut(sama)}</p>
      <Button jenis="teks" kecil={!hp} className={`!px-0 ${hp ? "btn-touch" : ""}`} onClick={() => ubah({ baru: !isian.baru })} testId={`${testId}-ikut-ganti`}>{isian.baru ? `Ikut ${sama.number}` : "Buat perjalanan baru"}</Button>
    </div>
  );
}

function PilihTruk({ st, isian, setIsian, orderId, rencanaId, onTruk, hp, testId }) {
  const s = st.susun || {};
  const eks = isian.mode === "expedition";
  const diambil = isian.mode === "diambil";
  const awal = isian.mode === "own_fleet" && s.terakhir && !s.terakhir.halangan ? s.terakhir : null;
  const [ganti, setGanti] = useState(!awal);
  const [armada, setArmada] = useState({ vehicles: [], drivers: [] });
  useEffect(() => {
    if (!ganti || eks || diambil) return undefined;
    let hidup = true;
    Promise.all([daftarKendaraan().catch(() => []), daftarSopir().catch(() => [])]).then(([v, d]) => { if (hidup) setArmada({ vehicles: Array.isArray(v) ? v : [], drivers: Array.isArray(d) ? d : d?.items || [] }); });
    return () => { hidup = false; };
  }, [ganti, eks, diambil]);
  const ekspedisi = useEkspedisi(eks);
  const layanan = ekspedisi.find((e) => e.id === isian.ekspedisi_id)?.layanan || [];
  const ubah = (x) => setIsian({ ...isian, ...("baru" in x ? {} : { baru: false }), ...x });
  const pilihCara = (mode) => { if (mode !== isian.mode) { setGanti(!(s.terakhir && !s.terakhir.halangan)); setIsian(isianAwal(s, mode)); } };
  const rencana = s.kurir?.jenis ? caraRencana(s) : "";
  const sudah = (st.truk || []).filter((t) => t.terbit);
  return (
    <div className="grid gap-3" data-testid={`${testId}-pilih`}>
      <div role="radiogroup" aria-label="Dikirim dengan" className={hp ? "grid grid-cols-3 gap-2" : "flex flex-wrap gap-x-6 gap-y-2"} data-testid={`${testId}-cara`}>
        {CARA_KIRIM.map((c) => (
          <label key={c.key} className={hp ? `flex min-h-touch cursor-pointer items-center justify-center rounded-lg border px-1 py-2 text-center focus-within:ring-2 focus-within:ring-kn-action ${isian.mode === c.key ? "border-kn-action bg-kn-action-soft font-semibold text-kn-action" : "border-kn-divider"}` : "flex cursor-pointer items-center gap-2"}>
            <input type="radio" name={`${testId}-cara`} className={hp ? "sr-only" : ""} checked={isian.mode === c.key} onChange={() => pilihCara(c.key)} data-testid={`${testId}-cara-${c.key}`} />
            <span>{c.label}</span>
          </label>))}
      </div>
      {sudah.length > 0 && <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-berikutnya`}>{sudah.map((t) => t.armada || t.number).join(", ")} sudah punya surat jalan. Ini untuk barang berikutnya.</p>}
      {diambil ? <p className="text-kn-text-2" data-testid={`${testId}-diambil`}>Barangnya diserahkan ke pelanggan atau kurirnya di gudang, tanpa truk kita. Surat jalannya tetap terbit.</p> : eks ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block"><span className="field-label">Ekspedisi</span>
            <KNSelect className={hp ? "kn-input-touch text-left" : "field"} value={isian.ekspedisi_id} placeholder="Pilih ekspedisi" onValueChange={(v) => ubah({ ekspedisi_id: v, service_level: "" })} options={ekspedisi.map((e) => ({ value: e.id, label: e.nama }))}
              unknownLabel={() => s.kurir?.ekspedisi_nama || "Ekspedisi"} data-testid={`${testId}-ekspedisi`} /></label>
          {layanan.length > 0 && <label className="block"><span className="field-label">Layanan</span>
            <KNSelect className={hp ? "kn-input-touch text-left" : "field"} value={isian.service_level} onValueChange={(v) => ubah({ service_level: v })} options={[{ value: "", label: "Belum dipilih" }, ...layanan.map((l) => ({ value: l.nama, label: l.nama }))]} /></label>}
          <label className="block"><span className="field-label">Nomor resi, boleh menyusul sebelum berangkat</span>
            <input className={hp ? "kn-input-touch" : "field"} value={isian.tracking_no} onChange={(e) => ubah({ tracking_no: e.target.value })} data-testid={`${testId}-resi`} /></label>
        </div>
      ) : !ganti ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex min-w-0 flex-1 items-center gap-2"><Truck size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
            {hp ? <DuaBaris atas={isian.driver_name || isian.vehicle_plate} bawah={isian.driver_name ? isian.vehicle_plate : ""} testId={`${testId}-terpilih`} />
              : <b className="min-w-0 break-words" data-testid={`${testId}-terpilih`}>{[isian.vehicle_plate, isian.driver_name].filter(Boolean).join(" · ")}</b>}</p>
          <Button kecil={!hp} className={hp ? "btn-touch" : ""} onClick={() => setGanti(true)} testId={`${testId}-ganti`}>{hp ? "Ganti" : "Ganti truk atau sopir"}</Button>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <ArmadaIsian nilai={isian} ubah={ubah} armada={armada} tanggal={s.hari_ini} semula={awal || {}} namaTes={{ kendaraan: `${testId}-kendaraan`, plat: `${testId}-plat`, sopir: `${testId}-sopir`, nama: `${testId}-nama-sopir` }} />
        </div>)}
      <IkutPerjalanan st={st} isian={isian} ubah={ubah} hp={hp} testId={testId} />
      {!eks && !diambil && s.terakhir?.halangan && <p className="text-fs-13 text-kn-warning-text" data-testid={`${testId}-halangan`}>{s.terakhir.halangan}</p>}
      {s.tanggal && s.tanggal !== s.hari_ini && <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-tanggal`}>Rencananya {tgl(s.tanggal)}. Bila dikirim hari ini, salesnya diberi tahu.</p>}
      {rencana && rencana !== isian.mode && <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-beda`}>Sales merencanakannya {CARA_KIRIM.find((c) => c.key === rencana).label.toLowerCase()}. Perubahannya dikabarkan ke salesnya.</p>}
      {!diambil && <div><BagiTruk orderId={orderId} rencanaId={rencanaId} hp={hp} onJadi={(p) => onTruk?.(p.id)} testId={`${testId}-bagi`} /></div>}
    </div>
  );
}

/** Tidak berwenang menyusun perjalanan: logistik dikabari begitu layarnya dibuka, dan lagi hanya bila roll yang siap bertambah. */
function KabarLogistik({ st, orderId, lingkup, testId }) {
  const [kabar, setKabar] = useState(st.susun?.kabar || null);
  const [galat, setGalat] = useState("");
  const n = (st.rolls || []).length + (st.calon || []).length;
  const cukup = kabar && kabar.roll >= n;
  const kabari = () => { setGalat(""); kabariLogistik(orderId, { ...lingkup, rencana_id: st.rencana_id || lingkup.rencana_id }).then(setKabar).catch((e) => setGalat(apiErrorText(e, "Logistik belum terkabari. Coba lagi."))); };
  useEffect(() => { if (n && !cukup) kabari(); }, [orderId, n]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (galat) return <ErrorNotice message={galat} onRetry={kabari} testId={`${testId}-kabar-galat`} />;
  if (!kabar) return <p data-testid={`${testId}-kabar`}>Mengabari bagian logistik bahwa barangnya siap…</p>;
  return <p className={`notice-bar ${kabar.penerima ? "success" : "warning"}`} data-testid={`${testId}-kabar`}><span>{kabar.penerima ? <><b>Logistik sudah dikabari</b> {formatDateTime(kabar.pada)}: {kabar.roll} roll siap dan belum ada truknya. Tombol Kirim menyala begitu perjalanannya disusun.</>
    : "Belum ada akun yang berwenang menyusun perjalanan. Minta Admin memberi akses Pengiriman & Kendaraan."}</span></p>;
}

export default function TrukKirim({ st, isian, setIsian, orderId, lingkup, user, onTruk, hp = false, testId = "kirim-truk" }) {
  const terbuka = trukTerbuka(st);
  const ini = trukIni(st);
  if (st.susun && !st.perlu_truk && !bolehSusunTruk(user)) return <p data-testid={`${testId}-diambil`}>Diambil pelanggan atau kurirnya di gudang.</p>;
  if (st.perlu_truk || st.susun) return bolehSusunTruk(user) ? <PilihTruk st={st} isian={isian} setIsian={setIsian} orderId={orderId} rencanaId={lingkup.rencana_id || st.rencana_id || ""} onTruk={onTruk} hp={hp} testId={testId} /> : <KabarLogistik st={st} orderId={orderId} lingkup={lingkup} testId={testId} />;
  if (terbuka.length > 1 && hp) {
    return (
      <div role="radiogroup" aria-label="Truk yang sedang dimuat" className="divide-y divide-kn-divider" data-testid={`${testId}-daftar`}>
        {terbuka.map((t) => (
          <label key={t.perjalanan_id} className="flex min-h-touch cursor-pointer items-center gap-3 py-2">
            <input type="radio" name={`${testId}-daftar`} className="h-5 w-5 shrink-0" checked={t.perjalanan_id === st.perjalanan_id} onChange={() => onTruk?.(t.perjalanan_id)} data-testid={`${testId}-daftar-${t.number}`} />
            <BarisTruk t={t} />
          </label>))}
      </div>
    );
  }
  if (terbuka.length > 1) {
    return <KNSelect className="field" aria-label="Truk yang sedang dimuat" value={st.perjalanan_id || ""} placeholder="Pilih truk yang sedang dimuat" onValueChange={(v) => onTruk?.(v)} data-testid={`${testId}-daftar`}
      options={terbuka.map((t) => ({ value: t.perjalanan_id, label: namaTruk(t) }))} />;
  }
  return ini ? <p className="flex items-center gap-2" data-testid={`${testId}-satu`}><Truck size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />{hp ? <BarisTruk t={ini} /> : <b className="min-w-0 break-words">{namaTruk(ini)}</b>}</p> : null;
}

const BarisTruk = ({ t }) => <DuaBaris atas={t.pengemudi || t.armada || t.number} bawah={[t.pengemudi ? t.plat : "", t.number, t.tanggal ? tgl(t.tanggal) : ""].filter(Boolean).join(", ")} />;
