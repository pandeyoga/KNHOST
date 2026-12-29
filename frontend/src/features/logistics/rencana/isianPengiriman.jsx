/**
 * isianPengiriman — isian satu pengiriman (satu truk atau satu serahan ke ekspedisi) dan kiriman di dalamnya, boleh dari beberapa PT. Dipakai panel
 * "Pengiriman baru" di Siap dimuat dan jendela Ubah di rinciannya, jadi keduanya selalu sama.
 *
 *   const s = usePengiriman({ muatan, setMuatan, tempat, perjalanan, onSaved });
 *   <IsianPengiriman s={s} />   s.kurang (yang belum diisi), s.simpan(), s.sibuk, s.galat
 *
 * `muatan` = [keMuatan(kiriman siap dimuat | muatan yang sudah ada)]. `rolls` = roll yang bisa ikut, `dipilih` = id yang ikut (null = semua).
 * Surat jalan versi lama dan kiriman yang gagal dibawa utuh dengan surat yang sudah ada.
 *
 * Lewat ekspedisi: ekspedisinya satu untuk semua, layanannya per surat jalan. Keduanya sudah terisi dari pilihan sales; berbeda = alasan. Nomor resi
 * tidak diminta di sini: diisi per surat jalan sesudah barangnya diserahkan ke kurir.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { todayWib } from "../../../utils/formatters";
import { kurirDiganti, LANGSUNG } from "../../../utils/rencanaKirim";
import { GAGAL_EKSPEDISI, pilihanLayanan, useEkspedisi } from "../../pos/kiriman/KurirOngkir";
import { kodeGalat, perBarang, ukuranRoll } from "../../wms/alur/alurKirim";
import DaftarRollMuat from "../../wms/muat/DaftarRollMuat";
import { TanpaTag } from "../../wms/muat/PenahanMuat";
import ArmadaIsian from "../ArmadaIsian";
import { barangTeks, daftarKendaraan, daftarSopir, MODE_PERJALANAN, returJemput, simpanPerjalanan, tanggal } from "./rencanaApi";

export const kunciMuatan = (r) => { const lama = r.surat_lama?.shipment_no || r.surat_lama; return lama ? `sj:${lama}` : `${r.order_id}:${r.rencana_id || ""}`; };
/** Kiriman siap dimuat, atau muatan yang sudah ada di pengiriman → bentuk isian. */
export const keMuatan = (r, rolls = r.rolls || []) => ({ kunci: kunciMuatan(r), id: r.muatan_id || "", order_id: r.order_id, rencana_id: r.rencana_id || "", versi: r.versi, order_number: r.order_number, customer_name: r.customer_name,
  entity_name: r.entity_name, kota: r.kota || r.tujuan || "", tanggal: r.tanggal, kurir: r.kurir || {}, rolls, dipilih: null, tanpa_tag: r.tanpa_tag || null, surat_lama: r.surat_lama?.shipment_no || r.surat_lama || "", barang: r.baris || r.barang || [],
  utuh: r.keadaan === "gagal", gagal: r.gagal || null, layanan: r.layanan, langsung: (r.ditanggung || r.kurir?.ongkir?.ditanggung) === LANGSUNG });
export const rollIkut = (m) => (m.dipilih ? m.rolls.filter((r) => m.dipilih.includes(r.roll_id)) : m.rolls);
/** Layanan surat jalan ini: yang dipilih di layar, lalu pilihan salesnya selama ekspedisinya sama. */
const layananMuatan = (m, ekspedisiId) => m.layanan ?? (m.kurir?.ekspedisi_id === ekspedisiId ? m.kurir?.layanan || "" : "");
const isiMuatan = (m, f) => ({ ...(f.mode === "expedition" ? { layanan: layananMuatan(m, f.ekspedisi_id) } : {}), ...(m.id ? { id: m.id } : {}), order_id: m.order_id, rencana_id: m.rencana_id, versi: m.versi,
  ...(m.surat_lama ? { surat_lama: m.surat_lama } : m.rolls.length ? { roll_ids: rollIkut(m).map((r) => r.roll_id) } : {}) });

/** Yang direncanakan sales untuk kiriman pertama: cara, ekspedisi, dan tanggalnya. */
const awalDari = (m) => ({ mode: m?.kurir?.jenis === "ekspedisi" ? "expedition" : "own_fleet", ekspedisi_id: m?.kurir?.ekspedisi_id || "" });

export function usePengiriman({ muatan, setMuatan, gudangId = "", perjalanan: p = null, alasanAwal = "", onSaved }) {
  const [f, setF] = useState(() => ({ ...(p ? { mode: p.mode, ekspedisi_id: p.ekspedisi_id || "" } : awalDari(muatan[0])),
    tanggal: p?.tanggal || muatan.map((k) => k.tanggal).filter((x) => x >= todayWib()).sort()[0] || todayWib(), vehicle_id: p?.vehicle_id || "", driver_user_id: p?.driver_user_id || "",
    vehicle_plate: p?.vehicle_plate || "", driver_name: p?.driver_name || "", catatan: p?.catatan || "", alasan: alasanAwal }));
  const [armada, setArmada] = useState({ vehicles: [], drivers: [] });
  const [titik, setTitik] = useState(p?.jemput || []);
  const [jemput, setJemput] = useState(() => (p?.jemput || []).map((j) => j.return_id));
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [mintaAlasan, setMintaAlasan] = useState(Boolean(alasanAwal));   // server menilai tanggal atau kurirnya beda dari permintaan sales
  const ekspedisi = useEkspedisi();
  useEffect(() => {
    let hidup = true;
    Promise.all([daftarKendaraan().catch(() => []), daftarSopir().catch(() => []), returJemput(p?.id || "").catch(() => [])]).then(([vehicles, sopir, retur]) => {
      if (!hidup) return;
      setArmada({ vehicles, drivers: Array.isArray(sopir) ? sopir : sopir?.items || [] });
      setTitik([...(p?.jemput || []), ...(Array.isArray(retur) ? retur : []).filter((j) => !(p?.jemput || []).some((x) => x.return_id === j.return_id))]);
    });
    return () => { hidup = false; };
  }, [p?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Panel di Siap dimuat mulai kosong: kiriman pertama yang dicentang mengisi cara, ekspedisi, dan tanggalnya.
  const banyak = useRef(muatan.length);
  useEffect(() => {
    if (!p && banyak.current === 0 && muatan.length === 1) setF((x) => ({ ...x, ...awalDari(muatan[0]), tanggal: muatan[0].tanggal >= todayWib() ? muatan[0].tanggal : todayWib() }));
    banyak.current = muatan.length;
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const beda = useMemo(() => muatan.filter((m) => m.tanggal && m.tanggal !== f.tanggal), [muatan, f.tanggal]);
  // `m.kurir` = yang diminta salesnya, atau isi pengirimannya yang sekarang bila sedang diubah
  const dipilih = (m) => (f.mode === "expedition" ? { jenis: "ekspedisi", ekspedisi_id: f.ekspedisi_id, layanan: layananMuatan(m, f.ekspedisi_id) } : { jenis: "armada" });
  const bedaKurir = muatan.filter((m) => !m.surat_lama && kurirDiganti(m.kurir, dipilih(m)));
  const perluAlasan = mintaAlasan || beda.length > 0 || bedaKurir.length > 0;
  const tanpaRoll = muatan.find((m) => m.rolls.length > 0 && !rollIkut(m).length);
  const adaIsi = muatan.length > 0 || (jemput.length > 0 && f.mode === "own_fleet");
  const kurang = !adaIsi ? "" : f.mode === "expedition" && !f.ekspedisi_id ? "Pilih ekspedisinya." : tanpaRoll ? `${tanpaRoll.order_number}: pilih roll yang ikut.`
    : perluAlasan && f.alasan.trim().length < 5 ? "Tanggal atau kurirnya berbeda dari permintaan sales. Isi alasannya." : "";
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const jadi = await simpanPerjalanan(p?.id, { ...f, warehouse_id: p?.warehouse_id || gudangId, alasan: f.alasan.trim(), jemput: f.mode === "own_fleet" ? jemput : [], ...(p ? { versi: p.versi || 0 } : {}), muatan: muatan.map((m) => isiMuatan(m, f)) });
      notifySuccess(p ? `Pengiriman ${jadi.number} tersimpan.` : `Pengiriman ${jadi.number} dibuat.`);
      setSibuk(false);
      onSaved?.(jadi);
    } catch (e) { if (kodeGalat(e) === "ALASAN_WAJIB") setMintaAlasan(true); setGalat(apiErrorText(e, "Pengiriman belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  const kosongkan = () => { setF((x) => ({ ...x, vehicle_id: "", vehicle_plate: "", driver_user_id: "", driver_name: "", catatan: "", alasan: "" })); setJemput([]); setMintaAlasan(false); setGalat(""); };
  return { p, f, setF, muatan, setMuatan, armada, ekspedisi, titik, jemput, setJemput, beda, bedaKurir, perluAlasan, kurang, adaIsi, galat, setGalat, sibuk, simpan, kosongkan };
}

/** Roll yang ikut dari satu kiriman. Yang tidak dicentang tetap Siap dimuat. */
function PilihRoll({ m, onClose, onSimpan }) {
  const [ids, setIds] = useState(() => rollIkut(m).map((r) => r.roll_id));
  const ikut = m.rolls.filter((r) => ids.includes(r.roll_id));
  return (
    <DetailPopup open onClose={onClose} title={`Roll ${m.order_number}`} subtitle={m.customer_name} testId="pilih-roll" maxWidth="max-w-2xl"
      footer={<><span className="mr-auto text-fs-13 text-kn-text-2" data-testid="pilih-roll-jumlah">{ikut.length} dari {m.rolls.length} roll, {ukuranRoll(ikut) || "0"}</span>
        <Button jenis="utama" disabled={!ikut.length} onClick={() => onSimpan(ikut.length === m.rolls.length ? null : ids)} testId="pilih-roll-simpan">Pakai {ikut.length} roll</Button></>}>
      <DaftarRollMuat kelompok={perBarang(m.rolls, new Set(ids))} onUbah={(x, ya) => setIds((l) => (ya ? [...new Set([...l, ...x])] : l.filter((i) => !x.includes(i))))} testId="pilih-roll-daftar" />
    </DetailPopup>
  );
}

function BarisMuatan({ m, i, n, geser, hapus, onRoll, ekspedisi, onLayanan }) {
  const t = `perjalanan-muatan-${i + 1}`;
  const ikut = rollIkut(m);
  return (
    <li className="flex items-start gap-2.5 border-t border-kn-divider py-2.5 first:border-t-0" data-testid={t}>
      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-kn-neutral-soft text-fs-12 font-semibold" aria-hidden="true">{i + 1}</span>
      <div className="min-w-0 flex-1 text-fs-13">
        <p className="break-words font-medium text-kn-text">{m.customer_name}</p>
        <p className="break-words text-fs-12 text-kn-text-2">{[m.order_number, m.kota, m.entity_name].filter(Boolean).join(", ")}</p>
        <p className="tabular-nums">{m.surat_lama ? `Surat jalan lama ${m.surat_lama}${ikut.length ? `, ${ikut.length} roll` : ""}` : m.rolls.length ? <><b>{ikut.length} roll</b>, {ukuranRoll(ikut)}{ikut.length < m.rolls.length ? `. ${m.rolls.length - ikut.length} roll lain tetap Siap dimuat` : ""}</> : m.utuh ? "" : `${barangTeks(m.barang)}${m.barang.length ? ". " : ""}Rollnya belum dipilih`}</p>
        {m.utuh && <p className="text-fs-12 text-kn-text-2">{m.gagal ? `${barangTeks(m.gagal.baris)} yang gagal` : "Barang yang gagal dikirim"} dibawa lagi dengan surat jalan yang sama.{m.gagal?.lain?.length > 0 && ` ${barangTeks(m.gagal.lain)} sisanya ikut dengan surat jalan baru.`}</p>}
        {!m.surat_lama && m.rolls.length > 1 && <Button jenis="teks" kecil className="!px-0" testId={`${t}-roll`} onClick={() => onRoll(m)}>{m.dipilih ? "Ubah roll" : "Kirim sebagian roll"}</Button>}
        <TanpaTag isi={m.tanpa_tag} ikut={ikut.map((r) => r.roll_id)} testId={`${t}-tanpa-tag`} />
        {ekspedisi && ((ekspedisi.layanan || []).length > 0
          ? <label className="mt-1 block"><span className="field-label">Layanan</span>
            <KNSelect className="field" value={layananMuatan(m, ekspedisi.id)} onValueChange={onLayanan} options={[{ value: "", label: "Belum dipilih" }, ...pilihanLayanan(ekspedisi)]} data-testid={`${t}-layanan`} /></label> : null)}
        {ekspedisi && m.langsung && <p className="text-fs-12 text-kn-text-2">Ongkirnya dibayar penerima ke kurir.</p>}
      </div>
      <div className="flex shrink-0 gap-0.5">
        {n > 1 && !ekspedisi && <><IconButton kecil icon={ArrowUp} label="Lebih dulu" disabled={i === 0} onClick={() => geser(i, -1)} /><IconButton kecil icon={ArrowDown} label="Belakangan" disabled={i === n - 1} onClick={() => geser(i, 1)} /></>}
        <IconButton kecil icon={Trash2} label={`Keluarkan ${m.order_number}`} onClick={() => hapus(m)} testId={`${t}-hapus`} />
      </div>
    </li>
  );
}

/** `rapat` = satu kolom, untuk panel di samping tabel. */
export function IsianPengiriman({ s, rapat = false }) {
  const { p, f, setF, muatan, setMuatan, titik, jemput, setJemput } = s;
  const [roll, setRoll] = useState(null);
  const ubah = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const kurir = f.mode === "expedition" ? s.ekspedisi.find((e) => e.id === f.ekspedisi_id) || null : null;
  const layanan = (m) => (v) => setMuatan((x) => x.map((y) => (y.kunci === m.kunci ? { ...y, layanan: v } : y)));
  const geser = (i, d) => setMuatan((x) => { const n = [...x]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n; });
  const kolom = rapat ? "" : "sm:grid-cols-2";
  const lebar = rapat ? "" : "sm:col-span-2";
  return (
    <div className="grid grid-cols-1 gap-3">
      <div className={`grid grid-cols-1 gap-3 ${kolom}`}>
        <label className="block"><span className="field-label">Kirim lewat</span>
          <KNSelect className="field" value={f.mode} options={MODE_PERJALANAN} onValueChange={ubah("mode")} data-testid="perjalanan-mode" /></label>
        <label className="block"><span className="field-label">Tanggal berangkat</span>
          <KNDatePicker value={f.tanggal} min={p?.tanggal && p.tanggal < todayWib() ? p.tanggal : todayWib()} clearable={false} onChange={ubah("tanggal")} data-testid="perjalanan-tanggal" /></label>
        {f.mode === "own_fleet" ? (
          <ArmadaIsian nilai={f} ubah={(x) => setF((y) => ({ ...y, ...x }))} armada={s.armada} tanggal={f.tanggal} semula={p && p.tanggal === f.tanggal ? p : {}}
            namaTes={{ kendaraan: "perjalanan-kendaraan", plat: "perjalanan-plat", sopir: "perjalanan-sopir", nama: "perjalanan-nama-sopir" }} />
        ) : (<>
          <label className={`block ${lebar}`}><span className="field-label">Ekspedisi *</span>
            <KNSelect className="field" value={f.ekspedisi_id} placeholder="Pilih ekspedisi" onValueChange={(v) => { ubah("ekspedisi_id")(v); setMuatan((x) => x.map((y) => ({ ...y, layanan: undefined }))); }} data-testid="perjalanan-ekspedisi"
              emptyText={s.ekspedisi.gagal ? GAGAL_EKSPEDISI : "Belum ada ekspedisi. Tambah di tab Armada dan ekspedisi."} options={s.ekspedisi.map((e) => ({ value: e.id, label: e.nama }))} /></label>
        </>)}
      </div>
      {muatan.length > 0 && <section aria-label="Kiriman yang dibawa" data-testid="perjalanan-muatan">
        <h4 className="text-fs-14 font-semibold text-kn-text">{muatan.length} surat jalan{muatan.length > 1 && f.mode !== "expedition" ? ", urut sesuai rute" : ""}</h4>
        <ol className="mt-1">{muatan.map((m, i) => <BarisMuatan key={m.kunci} m={m} i={i} n={muatan.length} geser={geser} onRoll={setRoll} ekspedisi={kurir} onLayanan={layanan(m)} hapus={(y) => setMuatan((x) => x.filter((z) => z.kunci !== y.kunci))} />)}</ol>
      </section>}
      {f.mode === "own_fleet" && titik.length > 0 && (
        <fieldset data-testid="perjalanan-jemput">
          <legend className="text-fs-14 font-semibold text-kn-text">{muatan.length ? "Sekalian jemput barang retur" : "Barang retur yang dijemput"}</legend>
          <div className="mt-1 grid max-h-56 overflow-y-auto">
            {titik.map((j) => (
              <label key={j.return_id} className="flex min-h-11 items-start gap-2 border-t border-kn-divider py-2 text-fs-13 first:border-t-0">
                <input type="checkbox" className="mt-0.5" checked={jemput.includes(j.return_id)} disabled={j.status && j.status !== "rencana"} data-testid={`perjalanan-jemput-${j.return_id}`}
                  onChange={(e) => setJemput(e.target.checked ? [...jemput, j.return_id] : jemput.filter((x) => x !== j.return_id))} />
                <span className="min-w-0"><span className="block font-medium text-kn-text">{j.customer_name}</span>
                  <span className="block text-fs-12 text-kn-text-2">{[j.return_number, j.kota, j.tanggal ? `dijanjikan ${tanggal(j.tanggal)}` : "", barangTeks(j.barang)].filter(Boolean).join(", ")}</span></span>
              </label>))}
          </div>
        </fieldset>)}
      {s.perluAlasan && s.adaIsi && (
        <label className={`block ${lebar}`}><span className="field-label">Alasan perubahan *</span>
          <textarea className="textarea" rows={2} maxLength={300} value={f.alasan} onChange={(e) => ubah("alasan")(e.target.value)} data-testid="perjalanan-alasan" />
          <span className="text-fs-12 text-kn-text-2">{s.beda.length ? `${s.beda.length} kiriman direncanakan di tanggal lain. ` : ""}{s.bedaKurir.length ? `Kurir atau layanan ${s.bedaKurir.map((m) => m.order_number).join(", ")} berbeda dari permintaannya. ` : ""}Alasan ini dikirim ke salesnya.</span></label>)}
      <label className="block"><span className="field-label">{f.mode === "expedition" ? "Catatan" : "Catatan untuk sopir"}</span>
        <input className="field" value={f.catatan} maxLength={300} onChange={(e) => ubah("catatan")(e.target.value)} data-testid="perjalanan-catatan" /></label>
      {roll && <PilihRoll m={roll} onClose={() => setRoll(null)} onSimpan={(ids) => { setMuatan((x) => x.map((y) => (y.kunci === roll.kunci ? { ...y, dipilih: ids } : y))); setRoll(null); }} />}
    </div>
  );
}
