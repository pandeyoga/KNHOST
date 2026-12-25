/**
 * RencanaTambah: susun kunjungan satu hari dari usulan (tagihan, janji, belanja turun, lama tak dikunjungi) dan toko/prospek
 * lain. RencanaUbah: pindah hari, ganti tujuan/catatan, atau hapus dari rencana.
 */
import { useEffect, useState } from "react";
import { CalendarPlus, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import SearchInput from "../../components/SearchInput";
import useDomainEnums from "../../hooks/useDomainEnums";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";
import { PilihTujuan, TUJUAN_KOSONG } from "./MulaiKunjungan";
import { ambilUsulan, hapusRencana, hariIni, namaHari, seninDari, tambahRencana, ubahRencana } from "./kunjunganApi";

const kunci = (x) => x.customer_id || x.lead_id;

function TujuanCatatan({ value, onChange, testId }) {
  const { options } = useDomainEnums();
  return (
    <>
      <label className="grid gap-1">
        <span className="field-label">Tujuan kunjungan</span>
        <KNSelect className="field" value={value.purpose} aria-label="Tujuan kunjungan" placeholder="Pilih tujuan" data-testid={`${testId}-tujuan`}
          onValueChange={(purpose) => onChange({ purpose })} options={options("visit_purpose", [{ value: "", label: "Tidak disebutkan" }])} />
      </label>
      <label className="grid gap-1">
        <span className="field-label">Catatan</span>
        <input className="field" value={value.note} maxLength={500} data-testid={`${testId}-catatan`} onChange={(e) => onChange({ note: e.target.value })} />
      </label>
    </>
  );
}

export function RencanaTambah({ tanggal, salesId, salesName, entityId, onClose, onSaved }) {
  const [f, setF] = useState({ date: tanggal || hariIni(), purpose: "", note: "" });
  const [usulan, setUsulan] = useState(null);
  const [errorUsulan, setErrorUsulan] = useState("");
  const [cari, setCari] = useState("");
  const [pilih, setPilih] = useState([]);        // [{customer_id|lead_id, nama, reason}]
  const [lain, setLain] = useState(null);        // pemilih toko/prospek di luar usulan
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [ulang, setUlang] = useState(0);
  const week = seninDari(f.date || hariIni());
  useEffect(() => {
    let hidup = true;
    setUsulan(null); setErrorUsulan("");
    ambilUsulan(week, salesId).then((d) => { if (hidup) setUsulan(d?.rows || []); })
      .catch((e) => { if (hidup) { setUsulan([]); setErrorUsulan(apiErrorText(e, "Usulan toko gagal dimuat.")); } });
    return () => { hidup = false; };
  }, [week, salesId, ulang]);

  const ada = (x) => pilih.some((p) => kunci(p) === kunci(x));
  const ganti = (x) => setPilih((s) => (ada(x) ? s.filter((p) => kunci(p) !== kunci(x)) : [...s, x]));
  const tambahLain = (t) => {
    const x = t.toko ? { customer_id: t.toko.id, nama: t.toko.name } : t.lead_id ? { lead_id: t.lead_id, nama: t.nama } : null;
    if (!x) { setLain(t); return; }
    if (!ada(x)) ganti(x);
    setLain(null);
  };
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      await tambahRencana({ ...f, note: f.note.trim(), ...(salesId ? { sales_id: salesId } : {}),
        items: pilih.map(({ customer_id = "", lead_id = "", reason = "" }) => ({ customer_id, lead_id, reason })) });
      onSaved(pilih.length, f.date);
    } catch (e) { setGalat(apiErrorText(e, "Rencana belum tersimpan.")); setSibuk(false); }
  };
  const teks = cari.trim().toLowerCase();
  const tampil = (usulan || []).filter((u) => !teks || `${u.customer_name} ${u.city} ${u.code}`.toLowerCase().includes(teks));
  const diUsulan = new Set((usulan || []).map((u) => u.customer_id));
  const luar = pilih.filter((p) => !diUsulan.has(p.customer_id));
  return (
    <FormModal open icon={CalendarPlus} title="Tambah rencana kunjungan" subtitle={salesId ? `Untuk ${salesName}` : ""} testId="rencana-form" onClose={onClose} onSubmit={simpan}
      busy={sibuk} error={galat} dirty={pilih.length > 0 || Boolean(f.purpose || f.note)} submitDisabled={!pilih.length || !f.date}
      submitLabel={pilih.length ? `Simpan ${pilih.length} kunjungan` : "Simpan"} submitTestId="rencana-form-simpan">
      <div className="grid gap-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="grid gap-1">
            <span className="field-label">Hari</span>
            <KNDatePicker value={f.date} min={hariIni()} clearable={false} onChange={(date) => setF((s) => ({ ...s, date }))} data-testid="rencana-form-tanggal" />
          </div>
          <TujuanCatatan value={f} onChange={(p) => setF((s) => ({ ...s, ...p }))} testId="rencana-form" />
        </div>
        <section className="border-t border-kn-divider pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-fs-14 font-semibold">Usulan toko</h4>
            {(usulan || []).length > 6 && <SearchInput value={cari} onChange={setCari} placeholder="Cari di usulan" testId="rencana-form-cari" />}
          </div>
          <ErrorNotice message={errorUsulan} onRetry={() => setUlang((n) => n + 1)} testId="rencana-form-usulan-galat" />
          {usulan === null && <p className="py-3 text-fs-13 text-kn-text-2">Memuat usulan…</p>}
          {usulan && !errorUsulan && tampil.length === 0 && (
            <p className="py-3 text-fs-13 text-kn-text-2" data-testid="rencana-form-usulan-kosong">{teks ? "Tidak ada usulan yang cocok." : "Tidak ada toko yang mendesak minggu ini. Tambahkan toko lain di bawah."}</p>
          )}
          <ul className="mt-1 max-h-72 divide-y divide-kn-divider overflow-y-auto">
            {tampil.map((u) => (
              <li key={u.customer_id}>
                <label className="flex min-h-[44px] items-start gap-2.5 py-2">
                  <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0 sm:h-4 sm:w-4" checked={ada(u)} data-testid={`rencana-usulan-${u.customer_id}`}
                    onChange={() => ganti({ customer_id: u.customer_id, nama: u.customer_name, reason: u.alasan[0]?.teks || "" })} />
                  <span className="min-w-0">
                    <span className="block text-fs-13 font-semibold">{u.customer_name}{u.city ? `, ${u.city}` : ""}</span>
                    <span className="block text-fs-12 text-kn-text-2">{u.alasan.map((a) => a.teks).join(" · ")}</span>
                    {u.last_visit && <span className="block text-fs-12 text-kn-text-2">Terakhir dikunjungi {formatDate(u.last_visit)}</span>}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </section>
        <section className="grid gap-2 border-t border-kn-divider pt-3">
          <h4 className="text-fs-14 font-semibold">Toko atau prospek lain</h4>
          {luar.map((p) => (
            <div key={kunci(p)} className="flex min-h-[44px] items-center justify-between gap-2 text-fs-13 sm:min-h-[32px]">
              <span className="min-w-0 truncate">{p.nama}</span>
              <IconButton kecil icon={X} label={`Keluarkan ${p.nama}`} onClick={() => ganti(p)} />
            </div>
          ))}
          {lain ? <PilihTujuan value={lain} onChange={tambahLain} entityId={entityId} testId="rencana-lain" />
            : <div><Button onClick={() => setLain(TUJUAN_KOSONG)} testId="rencana-lain-buka">Pilih toko atau prospek</Button></div>}
        </section>
      </div>
    </FormModal>
  );
}

export function RencanaUbah({ rencana, onClose, onSaved }) {
  const awal = { date: rencana.date, purpose: rencana.purpose || "", note: rencana.note || "" };
  const [f, setF] = useState(awal);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const jalankan = async (nama, kerja, pesan) => {
    setSibuk(nama); setGalat("");
    try { await kerja(); onSaved(pesan); }
    catch (e) { setGalat(apiErrorText(e, "Rencana belum tersimpan.")); setSibuk(""); }
  };
  const berubah = JSON.stringify(f) !== JSON.stringify(awal);
  const simpan = () => jalankan("simpan", () => ubahRencana(rencana.id, f), f.date === awal.date ? "Rencana disimpan." : `Dipindah ke ${namaHari(f.date)}.`);
  return (
    <FormModal open size="sm" title={rencana.customer_name} subtitle={rencana.city || ""} testId="rencana-ubah" onClose={onClose} dirty={berubah} busy={Boolean(sibuk)} error={galat}
      footer={(
        <div className="kn-modal-actions">
          <Button jenis="bahaya" sibuk={sibuk === "hapus"} disabled={Boolean(sibuk)} testId="rencana-ubah-hapus"
            onClick={() => jalankan("hapus", () => hapusRencana(rencana.id), `${rencana.customer_name} dihapus dari rencana.`)}>Hapus dari rencana</Button>
          <Button jenis="utama" sibuk={sibuk === "simpan"} disabled={Boolean(sibuk) || !berubah} onClick={simpan} testId="rencana-ubah-simpan">Simpan</Button>
        </div>
      )}>
      <div className="grid gap-3">
        {rencana.reason && <p className="text-fs-13 text-kn-text-2">Alasan diusulkan: {rencana.reason}</p>}
        <div className="grid gap-1">
          <span className="field-label">Hari</span>
          <KNDatePicker value={f.date} min={hariIni()} clearable={false} onChange={(date) => setF((s) => ({ ...s, date }))} data-testid="rencana-ubah-tanggal" />
        </div>
        <TujuanCatatan value={f} onChange={(p) => setF((s) => ({ ...s, ...p }))} testId="rencana-ubah" />
      </div>
    </FormModal>
  );
}
