// Kanal tim (G8-B): obrolan tetap per PT untuk satu lokasi, peran, atau orang tertentu. Hanya anggotanya yang melihat; membuat dan
// mengubah kanal = izin `task.template_manage` (`boleh_kelola` dari server).
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Pencil, Plus } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNMultiSelect from "../../components/KNMultiSelect";
import KNSelect from "../../components/KNSelect";
import useIsMobile from "../../hooks/useIsMobile";
import { useLive } from "../../hooks/useLive";
import { apiErrorText } from "../../utils/apiError";
import { daftarKanal, pilihanKanal, simpanKanal } from "./kerjaApi";
import Obrolan from "./Obrolan";

const ISIAN = { lokasi: ["lokasi_ids", "Lokasi", "lokasi"], peran: ["peran_ids", "Peran", "peran"], orang: ["anggota_ids", "Orang", "orang"] };

function KanalForm({ kanal, onClose, onDone }) {
  const [pilihan, setPilihan] = useState(null);
  const [f, setF] = useState({ nama: kanal?.nama || "", keterangan: kanal?.keterangan || "", cakupan: kanal?.cakupan || "semua" });
  const [isi, setIsi] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [bidang, label, sumber] = ISIAN[f.cakupan] || [];
  const opsi = (nama) => (nama === "orang" ? (pilihan?.orang || []).map((o) => ({ value: o.id, label: o.name })) : pilihan?.[nama] || []);

  useEffect(() => { pilihanKanal().then(setPilihan).catch((e) => setErr(apiErrorText(e, "Pilihan anggota gagal dimuat."))); }, []);
  useEffect(() => {
    if (pilihan && bidang) setIsi(opsi(sumber).filter((o) => (kanal?.[bidang] || []).includes(o.value)));
  }, [pilihan, bidang]); // eslint-disable-line react-hooks/exhaustive-deps

  async function kirim(tambahan = {}) {
    setBusy(true); setErr("");
    try { onDone(await simpanKanal(kanal?.id, { ...f, ...(bidang ? { [bidang]: isi.map((x) => x.value) } : {}), ...tambahan })); }
    catch (e) { setErr(apiErrorText(e, "Kanal belum bisa disimpan.")); } finally { setBusy(false); }
  }
  return (
    <FormModal open onClose={onClose} size="md" testId="kanal-form" title={kanal ? "Ubah kanal" : "Kanal baru"} busy={busy} error={err}
      onSubmit={() => kirim()} submitLabel="Simpan kanal" submitTestId="kanal-form-simpan">
      <div className="grid gap-3">
        <label className="text-fs-12 font-semibold">Nama kanal
          <input className="field mt-1" maxLength={60} value={f.nama} data-testid="kanal-form-nama" placeholder="mis. Gudang Rancamalang"
            onChange={(e) => setF({ ...f, nama: e.target.value })} /></label>
        <label className="text-fs-12 font-semibold">Untuk membahas apa
          <input className="field mt-1" maxLength={300} value={f.keterangan} data-testid="kanal-form-keterangan" onChange={(e) => setF({ ...f, keterangan: e.target.value })} /></label>
        <div className="text-fs-12 font-semibold">Anggota
          <KNSelect className="field mt-1" aria-label="Anggota kanal" data-testid="kanal-form-cakupan" value={f.cakupan}
            options={pilihan?.cakupan || [{ value: f.cakupan, label: kanal?.cakupan_label || "Semua orang di PT ini" }]} onValueChange={(v) => setF({ ...f, cakupan: v })} />
        </div>
        {bidang && (
          <div className="text-fs-12 font-semibold">{label}
            <KNMultiSelect className="mt-1" label={label} semua={`Pilih ${label.toLowerCase()}`} value={isi} onChange={setIsi} options={opsi(sumber)} testId="kanal-form-anggota" />
          </div>
        )}
        {kanal && <div><Button jenis="teks" disabled={busy} testId="kanal-form-arsip" onClick={() => kirim({ arsip: true })}>Arsipkan kanal ini</Button></div>}
      </div>
    </FormModal>
  );
}

export default function KanalPanel({ selectedEntity, fokus = "" }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [pilih, setPilih] = useState(fokus);
  const [form, setForm] = useState(null);   // null | {} (baru) | kanal
  const hp = useIsMobile();
  const muat = useCallback(async () => {
    try {
      const j = await daftarKanal(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {});
      setData(j); setErr("");
    } catch (e) { setErr(apiErrorText(e, "Daftar kanal gagal dimuat.")); }
  }, [selectedEntity]);
  useEffect(() => { muat(); }, [muat]);
  useEffect(() => { if (fokus) setPilih(fokus); }, [fokus]);
  useLive(["kerja"], muat);

  const items = data?.items || [];
  const kanal = items.find((k) => k.id === pilih) || (hp ? null : items[0]) || null;
  const terbuka = kanal?.id || "";
  // Kanal yang sedang atau baru saja dibuka sudah dibaca; daftarnya tidak menunggu dimuat ulang.
  useEffect(() => {
    if (!terbuka) return undefined;
    const dibaca = () => setData((d) => d && { ...d, items: d.items.map((k) => (k.id === terbuka ? { ...k, belum_dibaca: false } : k)) });
    dibaca();
    return dibaca;
  }, [terbuka]);
  const buatBaru = data?.boleh_kelola ? <Button jenis="utama" icon={Plus} testId="kanal-buat" onClick={() => setForm({})}>Kanal baru</Button> : null;

  return (
    <div data-testid="kotak-kanal" className="grid gap-3">
      <ErrorNotice message={err} onRetry={muat} testId="kanal-error" />
      {data && items.length === 0 && (
        <EmptyState testId="kanal-kosong" title="Belum ada kanal" text={data.boleh_kelola
          ? "Buat kanal untuk satu gudang, satu bagian, atau satu tim." : "Kanal tim yang Anda ikuti akan tampil di sini."}>{buatBaru}</EmptyState>
      )}
      {items.length > 0 && (
        <div className="grid gap-3 md:grid-cols-[260px_minmax(0,1fr)]">
          {(!hp || !kanal) && (
            <div className="self-start md:border-r md:border-kn-divider md:pr-3">
              <div className="flex items-center justify-between gap-2 pb-2"><h3 className="text-fs-14 font-semibold">Kanal saya</h3>{buatBaru}</div>
              <ul className="divide-y divide-kn-divider border-t border-kn-divider">
                {items.map((x) => (x.id === terbuka ? { ...x, belum_dibaca: false } : x)).map((k) => (
                  <li key={k.id}>
                    <button type="button" data-testid={`kanal-${k.id}`} aria-current={k.id === terbuka ? "true" : undefined} onClick={() => setPilih(k.id)}
                      className={`kn-menu-item ${k.id === terbuka ? "bg-kn-neutral-soft" : ""}`}>
                      <span className="min-w-0 flex-1 text-left">
                        <span className={`block truncate text-fs-14 ${k.belum_dibaca ? "font-semibold" : ""}`}>{k.nama}</span>
                        <span className="block truncate text-fs-12 text-kn-text-2">{k.belum_dibaca ? "Ada pesan baru" : k.keterangan || k.cakupan_label}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {kanal && (
            <div className="flex h-[calc(100dvh-14rem)] min-h-[360px] flex-col" data-testid="kanal-isi">
              <div className="flex items-center gap-2 border-b border-kn-divider pb-2">
                {hp && <IconButton icon={ArrowLeft} label="Kembali ke daftar kanal" onClick={() => setPilih("")} />}
                <div className="min-w-0 flex-1">
                  <h3 className="truncate text-fs-16 font-semibold">{kanal.nama}</h3>
                  <p className="truncate text-fs-12 text-kn-text-2">{[kanal.keterangan, kanal.cakupan_label].filter(Boolean).join(", ")}</p>
                </div>
                {data.boleh_kelola && <IconButton icon={Pencil} label="Ubah kanal" testId="kanal-ubah" onClick={() => setForm(kanal)} />}
              </div>
              <Obrolan key={kanal.id} tipe="kanal" id={kanal.id} penuh />
            </div>
          )}
        </div>
      )}
      {form && <KanalForm kanal={form.id ? form : null} onClose={() => setForm(null)}
        onDone={(k) => { setForm(null); setPilih(k.arsip ? "" : k.id); muat(); }} />}
    </div>
  );
}
