/**
 * PerjalananForm (G4-A) — satu truk (atau satu serahan ke ekspedisi) membawa beberapa kiriman, boleh dari beberapa PT.
 * "Bawa sebagian" mengisi jumlah per barang: sisanya dibawa perjalanan lain. Jumlahnya diperiksa ulang server.
 */
import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Trash2, Truck } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import { useEkspedisi } from "../../pos/kiriman/KurirOngkir";
import { apiErrorText } from "../../../utils/apiError";
import { toDecimalText } from "../../../utils/decimalInput";
import { formatQty, todayWib } from "../../../utils/formatters";
import { notifySuccess } from "../../../utils/feedback";
import { angka } from "../../../utils/rencanaKirim";
import { bentrokJalan, pilihanKendaraan, pilihanSopir } from "../ArmadaIsian";
import { barangTeks, daftarKendaraan, daftarSopir, MODE_PERJALANAN, returJemput, simpanPerjalanan, tanggal } from "./rencanaApi";

/** Baris papan / muatan lama → bentuk isian. `bagian` null = seluruh sisa kiriman. */
const keMuatan = (r) => ({ kunci: `${r.order_id}:${r.rencana_id}`, id: r.muatan_id || "", order_id: r.order_id, rencana_id: r.rencana_id, versi: r.versi, order_number: r.order_number,
  customer_name: r.customer_name, kota: r.kota, tanggal: r.tanggal, barang: r.baris || [], bagian: r.bagian || null,
  utuh: r.keadaan === "gagal", gagal: r.gagal || null });

function Muatan({ m, i, n, ubah, geser, hapus }) {
  const t = `perjalanan-muatan-${i + 1}`;
  return (
    <li className="grid gap-2 border-t border-kn-divider py-2.5 first:border-t-0" data-testid={t}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 text-fs-13">
          <p className="font-medium text-kn-text">{i + 1}. {m.customer_name}</p>
          <p className="text-fs-12 text-kn-text-2">{[m.order_number, m.kota, m.tanggal ? tanggal(m.tanggal) : ""].filter(Boolean).join(" · ")}</p>
          {!m.bagian && <p className="text-fs-12 text-kn-text-2">{barangTeks(m.barang)}</p>}
        </div>
        <div className="flex shrink-0 gap-1">
          <IconButton kecil icon={ArrowUp} label="Lebih dulu" disabled={i === 0} onClick={() => geser(i, -1)} />
          <IconButton kecil icon={ArrowDown} label="Belakangan" disabled={i === n - 1} onClick={() => geser(i, 1)} />
          <IconButton kecil icon={Trash2} label={`Keluarkan ${m.order_number}`} onClick={() => hapus(i)} testId={`${t}-hapus`} />
        </div>
      </div>
      {m.bagian ? (
        <div className="grid gap-1.5">
          {m.barang.map((b) => (
            <label key={b.line_id} className="grid grid-cols-[minmax(0,1fr)_132px] items-center gap-2 text-fs-13">
              <span className="min-w-0 truncate">{b.product_name} <span className="text-fs-12 text-kn-text-2">dari {formatQty(b.qty)} {b.unit}</span></span>
              <DecimalInput value={m.bagian[b.line_id] ?? ""} suffix={b.unit} placeholder="0" data-testid={`${t}-qty-${b.line_id}`}
                invalid={angka(m.bagian[b.line_id]) > Number(b.qty) + 0.005} onChange={(v) => ubah(i, { bagian: { ...m.bagian, [b.line_id]: v } })} />
            </label>))}
          <Button jenis="teks" kecil className="justify-self-start" onClick={() => ubah(i, { bagian: null })}>Bawa semuanya</Button>
        </div>
      ) : m.utuh ? <p className="text-fs-12 text-kn-text-2">{m.gagal ? `${barangTeks(m.gagal.baris)} yang gagal` : "Barang yang gagal dikirim"} dibawa lagi dengan surat jalan yang sama.
        {m.gagal?.lain?.length > 0 && ` ${barangTeks(m.gagal.lain)} sisanya ikut dengan surat jalan baru.`}</p> : (
        <Button jenis="teks" kecil className="justify-self-start" testId={`${t}-sebagian`}
          onClick={() => ubah(i, { bagian: Object.fromEntries(m.barang.map((b) => [b.line_id, toDecimalText(b.qty, 4)])) })}>Bawa sebagian saja</Button>)}
    </li>
  );
}

export default function PerjalananForm({ kiriman = [], perjalanan = null, alasanAwal = "", onClose, onSaved }) {
  const p = perjalanan;
  const [f, setF] = useState(() => ({ mode: p?.mode || (kiriman[0]?.kurir?.jenis === "ekspedisi" ? "expedition" : "own_fleet"),
    tanggal: p?.tanggal || kiriman.map((k) => k.tanggal).filter((x) => x >= todayWib()).sort()[0] || todayWib(), vehicle_id: p?.vehicle_id || "", driver_user_id: p?.driver_user_id || "",
    vehicle_plate: p?.vehicle_plate || "", driver_name: p?.driver_name || "",
    ekspedisi_id: p?.ekspedisi_id || kiriman[0]?.kurir?.ekspedisi_id || "", service_level: p?.service_level || kiriman[0]?.kurir?.layanan || "", tracking_no: p?.tracking_no || "",
    catatan: p?.catatan || "", alasan: alasanAwal }));
  const [muatan, setMuatan] = useState(() => (p ? p.muatan.map((m) => keMuatan({ ...m, muatan_id: m.id, baris: m.semua_barang || m.barang,
    bagian: m.baris?.length ? Object.fromEntries(m.baris.map((b) => [b.line_id, toDecimalText(b.qty, 4)])) : null })) : kiriman.map(keMuatan)));
  const [armada, setArmada] = useState({ kendaraan: [], sopir: [] });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [siapJemput, setSiapJemput] = useState([]);
  const [jemput, setJemput] = useState(() => (p?.jemput || []).map((j) => j.return_id));
  useEffect(() => { let hidup = true; returJemput(p?.id || "").then((r) => { if (hidup) setSiapJemput(Array.isArray(r) ? r : []); }).catch(() => {}); return () => { hidup = false; }; }, [p?.id]);
  const ekspedisi = useEkspedisi();
  useEffect(() => {
    let hidup = true;
    Promise.all([daftarKendaraan().catch(() => []), daftarSopir().catch(() => [])])
      .then(([kendaraan, sopir]) => { if (hidup) setArmada({ kendaraan, sopir: Array.isArray(sopir) ? sopir : sopir?.items || [] }); });
    return () => { hidup = false; };
  }, []);
  const cek = (kolom, daftar) => (p && p[kolom] === f[kolom] && p.tanggal === f.tanggal ? "" : bentrokJalan(daftar.find((x) => x.id === f[kolom]), f.tanggal));
  const bentrok = f.mode === "own_fleet" ? cek("vehicle_id", armada.kendaraan) || cek("driver_user_id", armada.sopir) : "";
  const titik = [...(p?.jemput || []), ...siapJemput.filter((j) => !(p?.jemput || []).some((x) => x.return_id === j.return_id))];
  const ubah = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const layanan = ekspedisi.find((e) => e.id === f.ekspedisi_id)?.layanan || [];
  // Tanggal truk ini mengubah tanggal yang sudah direncanakan sales → server meminta alasan dan memberi tahu sales.
  const beda = useMemo(() => muatan.filter((m) => m.tanggal && m.tanggal !== f.tanggal), [muatan, f.tanggal]);
  const bedaKurir = kiriman.some((k) => k.kurir?.jenis && (k.kurir.jenis === "ekspedisi") !== (f.mode === "expedition"));
  const perluAlasan = beda.length > 0 || bedaKurir;
  const kosong = muatan.find((m) => m.bagian && !m.barang.some((b) => angka(m.bagian[b.line_id]) > 0));
  const kurang = f.mode === "expedition" && !f.ekspedisi_id ? "Pilih ekspedisinya." : kosong ? `${kosong.order_number}: isi jumlah yang dibawa.`
    : perluAlasan && f.alasan.trim().length < 5 ? "Tanggal atau kurirnya berbeda dari rencana sales. Isi alasannya." : "";
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const jadi = await simpanPerjalanan(p?.id, { ...f, jemput: f.mode === "own_fleet" ? jemput : [], versi: p?.versi || 0, alasan: f.alasan.trim(), muatan: muatan.map((m) => ({ id: m.id, order_id: m.order_id, rencana_id: m.rencana_id,
        versi: m.versi, baris: m.bagian ? m.barang.map((b) => ({ line_id: b.line_id, qty: angka(m.bagian[b.line_id]) })).filter((b) => b.qty > 0) : [] })) });
      notifySuccess(`Perjalanan ${jadi.number} tersimpan.`);
      onSaved?.(jadi);
    } catch (e) { setGalat(apiErrorText(e, "Perjalanan belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  const geser = (i, d) => setMuatan((x) => { const n = [...x]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n; });
  return (
    <FormModal open onClose={onClose} icon={Truck} title={p ? `Ubah ${p.number}` : kiriman.length ? "Susun perjalanan" : "Jemput barang retur"} testId="perjalanan-form" busy={sibuk} error={galat}
      onSubmit={simpan} submitLabel={p ? "Simpan perjalanan" : "Buat perjalanan"} submitDisabled={Boolean(kurang) || !(muatan.length || (jemput.length && f.mode === "own_fleet"))} dirty={!p}>
      <div className="grid grid-cols-1 gap-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block"><span className="field-label">Diangkut oleh</span>
            <KNSelect className="field" value={f.mode} options={MODE_PERJALANAN} onValueChange={ubah("mode")} data-testid="perjalanan-mode" /></label>
          <label className="block"><span className="field-label">Tanggal berangkat</span>
            <KNDatePicker value={f.tanggal} min={p?.tanggal && p.tanggal < todayWib() ? p.tanggal : todayWib()} clearable={false} onChange={ubah("tanggal")} data-testid="perjalanan-tanggal" /></label>
          {f.mode === "own_fleet" ? (<>
            <label className="block"><span className="field-label">Kendaraan</span>
              <KNSelect className="field" value={f.vehicle_id} onValueChange={(v) => setF((x) => ({ ...x, vehicle_id: v, vehicle_plate: "" }))} data-testid="perjalanan-kendaraan" unknownLabel={() => p?.vehicle_plate || "Kendaraan lama"}
                options={[{ value: "", label: "Tentukan nanti, atau ketik platnya" }, ...pilihanKendaraan(armada.kendaraan)]} />
              {!f.vehicle_id && <input className="field mt-1" value={f.vehicle_plate} maxLength={20} aria-label="Plat truk sewaan" placeholder="Plat, bila truknya sewaan" data-testid="perjalanan-plat" onChange={(e) => ubah("vehicle_plate")(e.target.value)} />}</label>
            <label className="block"><span className="field-label">Sopir</span>
              <KNSelect className="field" value={f.driver_user_id} onValueChange={(v) => setF((x) => ({ ...x, driver_user_id: v, driver_name: "" }))} data-testid="perjalanan-sopir" unknownLabel={() => p?.driver_name || "Sopir lama"}
                options={[{ value: "", label: "Tentukan nanti, atau ketik namanya" }, ...pilihanSopir(armada.sopir)]} />
              {!f.driver_user_id && <input className="field mt-1" value={f.driver_name} maxLength={80} aria-label="Nama sopir tanpa akun" placeholder="Nama sopir, bila tidak punya akun" data-testid="perjalanan-nama-sopir" onChange={(e) => ubah("driver_name")(e.target.value)} />}</label>
            {!f.driver_user_id && f.driver_name.trim() && <p className="text-fs-13 text-kn-text-2 sm:col-span-2" data-testid="perjalanan-tanpa-akun">Tanpa akun, perjalanan ini tidak muncul di HP sopirnya. Gudang atau logistik yang menekan Berangkat.</p>}
            {bentrok && <p className="text-fs-13 text-kn-warning-text sm:col-span-2" role="status" data-testid="perjalanan-bentrok">{bentrok}</p>}
          </>) : (<>
            <label className="block"><span className="field-label">Ekspedisi *</span>
              <KNSelect className="field" value={f.ekspedisi_id} placeholder="Pilih ekspedisi" onValueChange={(v) => setF((x) => ({ ...x, ekspedisi_id: v, service_level: "" }))} data-testid="perjalanan-ekspedisi"
                emptyText="Belum ada ekspedisi. Tambah di tab Ekspedisi." options={ekspedisi.map((e) => ({ value: e.id, label: e.nama }))} /></label>
            {layanan.length > 0 && <label className="block"><span className="field-label">Layanan</span>
              <KNSelect className="field" value={f.service_level} onValueChange={ubah("service_level")} options={[{ value: "", label: "Belum dipilih" }, ...layanan.map((l) => ({ value: l.nama, label: l.nama }))]} /></label>}
            <label className="block"><span className="field-label">Nomor resi</span>
              <input className="field" value={f.tracking_no} maxLength={60} onChange={(e) => ubah("tracking_no")(e.target.value)} data-testid="perjalanan-resi" placeholder="Bisa diisi sebelum berangkat" /></label>
          </>)}
        </div>
        {muatan.length > 0 && <section aria-label="Kiriman yang dibawa">
          <h4 className="text-fs-14 font-semibold text-kn-text">{muatan.length} kiriman, urut tujuan</h4>
          <ol className="mt-1">
            {muatan.map((m, i) => (
              <Muatan key={m.kunci} m={m} i={i} n={muatan.length} geser={geser} hapus={(x) => setMuatan(muatan.filter((_, k) => k !== x))}
                ubah={(x, isi) => setMuatan(muatan.map((y, k) => (k === x ? { ...y, ...isi } : y)))} />))}
          </ol>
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
                    <span className="block text-fs-12 text-kn-text-2">{[j.return_number, j.kota, j.tanggal ? `dijanjikan ${tanggal(j.tanggal)}` : "", barangTeks(j.barang)].filter(Boolean).join(" · ")}</span></span>
                </label>))}
            </div>
          </fieldset>)}
        {perluAlasan && (
          <label className="block"><span className="field-label">Alasan perubahan *</span>
            <textarea className="textarea" rows={2} maxLength={300} value={f.alasan} onChange={(e) => ubah("alasan")(e.target.value)} data-testid="perjalanan-alasan" />
            <span className="text-fs-12 text-kn-text-2">{beda.length ? `${beda.length} kiriman direncanakan di tanggal lain. ` : ""}Alasan ini dikirim ke salesnya.</span></label>)}
        <label className="block"><span className="field-label">Catatan untuk sopir</span>
          <input className="field" value={f.catatan} maxLength={300} onChange={(e) => ubah("catatan")(e.target.value)} data-testid="perjalanan-catatan" /></label>
        {!muatan.length && !titik.length && <p className="text-fs-13 text-kn-text-2" data-testid="perjalanan-tanpa-jemput">Tidak ada barang retur yang menunggu dijemput.</p>}
        {kurang && <p className="text-fs-13 text-kn-warning-text" role="alert" data-testid="perjalanan-kurang">{kurang}</p>}
      </div>
    </FormModal>
  );
}
