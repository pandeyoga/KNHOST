/** Kendaraan — catatan perjalanan: kilometer, tujuan, dan pengeluaran di jalan. Tombol "Catat perjalanan" menempel di bawah. */
import { useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import PemilikBarang, { usePemilikBarang } from "../../../components/PemilikBarang";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { KartuKerja, Keadaan, Subhalaman, TombolBawah, useMuat } from "./bagian";

const BIAYA = [["bbm", "Bensin"], ["tol", "Tol"], ["parkir", "Parkir"], ["lain_lain", "Lainnya"]];
const hariIni = () => new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 10);

function Catat({ user, terakhir, onTutup, onJadi }) {
  const mobil = useMuat("/vehicles");
  const pemilik = usePemilikBarang();
  const [f, setF] = useState({ vehicle_id: "", no_polisi: "", tanggal: hariIni(), km_awal: "", km_akhir: "", tujuan: "", driver: user?.name || "", bbm: 0, tol: 0, parkir: 0, lain_lain: 0 });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const ubah = (p) => setF((x) => ({ ...x, ...p }));
  const kmLalu = (no) => terakhir.find((l) => l.no_polisi === no)?.km_akhir;
  const pilihMobil = (id) => { const v = mobil.baris.find((x) => x.id === id); const km = kmLalu(v?.no_polisi); ubah({ vehicle_id: id, no_polisi: v?.no_polisi || "", ...(km ? { km_awal: String(km).replace(".", ",") } : {}) }); };
  const awal = parseDecimal(f.km_awal) || 0; const akhir = parseDecimal(f.km_akhir) || 0;
  const simpan = async () => {
    if (akhir < awal) { setGalat("Kilometer pulang lebih kecil daripada kilometer berangkat."); return; }
    setSibuk(true); setGalat("");
    try {
      const { data } = await axios.post(`${API}/vehicle-usage-logs`, { ...f, ...pemilik.isian("entity_id"), km_awal: awal, km_akhir: akhir, pemakai: user?.name || "" });
      notifySuccess("Perjalanan tercatat", `${data.no_polisi}, ${formatQty(data.jarak_tempuh)} km`); onJadi();
    } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Catat perjalanan" onTutup={onTutup} testId="hp-kendaraan-form">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-kendaraan-galat" />
      {mobil.baris.length > 0 && <label className="block"><span className="field-label">Kendaraan</span>
        <KNSelect className="kn-input-touch text-left" value={f.vehicle_id} onValueChange={pilihMobil} placeholder="Pilih kendaraan" data-testid="hp-kendaraan-pilih"
          options={mobil.baris.map((v) => ({ value: v.id, label: [v.no_polisi, v.nama].filter(Boolean).join(", ") }))} /></label>}
      {!f.vehicle_id && <label className="block"><span className="field-label">Nomor polisi</span><input className="kn-input-touch" autoCapitalize="characters" value={f.no_polisi} onChange={(e) => ubah({ no_polisi: e.target.value })} data-testid="hp-kendaraan-nopol" /></label>}
      <PemilikBarang pemilik={pemilik} label="Dibebankan ke PT" testId="hp-kendaraan-pt" selectClassName="kn-input-touch text-left" />
      <label className="block"><span className="field-label">Tanggal</span><div className="hp-layar-bersama"><KNDatePicker value={f.tanggal} onChange={(tanggal) => ubah({ tanggal: tanggal || hariIni() })} data-testid="hp-kendaraan-tanggal" /></div></label>
      <label className="block"><span className="field-label">Tujuan</span><input className="kn-input-touch" value={f.tujuan} onChange={(e) => ubah({ tujuan: e.target.value })} data-testid="hp-kendaraan-tujuan" /></label>
      <div className="grid grid-cols-2 gap-2">
        <label><span className="field-label">Km berangkat</span><DecimalInput className="kn-input-touch" value={f.km_awal} onChange={(km_awal) => ubah({ km_awal })} data-testid="hp-kendaraan-km-awal" /></label>
        <label><span className="field-label">Km pulang</span><DecimalInput className="kn-input-touch" value={f.km_akhir} onChange={(km_akhir) => ubah({ km_akhir })} data-testid="hp-kendaraan-km-akhir" /></label>
        {BIAYA.map(([k, label]) => <label key={k}><span className="field-label">{label} (Rp)</span><MoneyInput className="kn-input-touch" value={f[k]} onChange={(v) => ubah({ [k]: v || 0 })} testId={`hp-kendaraan-${k}`} /></label>)}
      </div>
      <label className="block"><span className="field-label">Sopir</span><input className="kn-input-touch" value={f.driver} onChange={(e) => ubah({ driver: e.target.value })} data-testid="hp-kendaraan-sopir" /></label>
      <TombolBawah><Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} disabled={!(f.vehicle_id || f.no_polisi.trim()) || Boolean(pemilik.kurang)} onClick={simpan} testId="hp-kendaraan-simpan">Simpan perjalanan</Button></TombolBawah>
    </Subhalaman>
  );
}

export default function Kendaraan({ user }) {
  const daftar = useMuat("/vehicle-usage-logs", { topik: ["vehicle-usage-logs"] });
  const [catat, setCatat] = useState(false);
  if (catat) return <Catat user={user} terakhir={daftar.baris} onTutup={() => setCatat(false)} onJadi={() => { setCatat(false); daftar.muat({ quiet: true }); }} />;
  return (
    <div className="space-y-3" data-testid="hp-kendaraan">
      <Keadaan muat={daftar} apa="perjalanan" jumlah={daftar.baris.length} kosong="Belum ada perjalanan yang dicatat." testId="hp-kendaraan-daftar">
        <div className="space-y-2">
          {daftar.baris.map((l) => <KartuKerja key={l.id} testId={`hp-perjalanan-${l.id}`} judul={l.tujuan || "Tanpa tujuan"} pt={l.entity_id} lencana={<span className="kn-hp-info tabular-nums">{formatQty(l.jarak_tempuh)} km</span>}
            keterangan={[[l.no_polisi, formatDate(l.tanggal)].filter(Boolean).join(", "), l.driver && `Sopir ${l.driver}`, l.total > 0 && `Pengeluaran ${formatCurrency(l.total)}`]} />)}
        </div>
      </Keadaan>
      {can(user?.permissions, "vehicle_log", "create") && <TombolBawah testId="hp-kendaraan-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Plus} onClick={() => setCatat(true)} testId="hp-kendaraan-catat">Catat perjalanan</Button></TombolBawah>}
    </div>
  );
}
