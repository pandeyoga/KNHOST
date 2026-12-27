/**
 * IsiTruk — truk mana yang dimuat dan roll mana yang naik ke truk itu (PP-03), sama di komputer dan HP.
 *
 *   <IsiTruk st={status} orderId={id} lingkup={lingkupMuat(gudang, kiriman, pj)} user={user} onTruk={setPj} onBerubah={muatUlang} hp />
 *
 * Satu truk: semua roll yang sudah diambil ikut, kecuali gudang memilihnya sendiri. Beberapa truk: gudang memilih roll tiap truk. Belum ada
 * truk: perjalanannya disusun dari sini. `st` = jawaban `GET …/loading-check`.
 */
import { useState } from "react";
import { Truck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import PerjalananForm from "../../logistics/rencana/PerjalananForm";
import { satuRencana } from "../../logistics/rencana/rencanaApi";
import { bolehPilihRoll, bolehSusunTruk, namaTruk, panjangRoll, trukIni, ubahMuat } from "./muatTruk";

const SEKALI = 60;

/** Tombol yang membuka formulir perjalanan untuk satu kiriman, lalu kembali ke layar ini dengan truknya terpilih. */
export function SusunTruk({ orderId, rencanaId, user, onJadi, label = "Susun perjalanan", hp = false, testId = "isi-truk-susun" }) {
  const [kiriman, setKiriman] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  if (!bolehSusunTruk(user)) return <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-minta`}>Minta bagian logistik menyusun perjalanannya di Pengiriman, bagian Rencana kirim.</p>;
  const buka = async () => {
    setSibuk(true); setGalat("");
    try { setKiriman(await satuRencana({ order_id: orderId, rencana_id: rencanaId })); } catch (e) { setGalat(apiErrorText(e, "Kirimannya belum bisa dimuat.")); }
    setSibuk(false);
  };
  return (
    <>
      <Button jenis="utama" icon={Truck} sibuk={sibuk} onClick={buka} testId={testId} className={hp ? "btn-touch w-full" : "justify-self-start"}>{label}</Button>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
      {kiriman && <PerjalananForm kiriman={[kiriman]} onClose={() => setKiriman(null)} onSaved={(p) => { setKiriman(null); onJadi?.(p); }} />}
    </>
  );
}

function BarisRoll({ r, naik, kunci, onUbah, hp, testId }) {
  return (
    <label className={hp ? "m-list-row min-h-touch" : "flex min-h-9 items-center gap-2 border-t border-kn-divider text-fs-13 first:border-t-0"} data-testid={`${testId}-roll-${r.roll_no}`} data-naik={naik}>
      <input type="checkbox" className={hp ? "h-5 w-5 shrink-0" : ""} checked={naik} disabled={kunci} onChange={(e) => onUbah(r, e.target.checked)} aria-label={`Roll ${r.roll_no} naik truk ini`} />
      <span className={`min-w-0 flex-1 ${hp ? "kn-hp-info" : ""}`}>{r.roll_no}{r.lot ? <span className="text-kn-text-2"> · lot {r.lot}</span> : null}</span>
      <span className="shrink-0 tabular-nums">{formatQty(r.panjang)} {r.satuan}</span>
    </label>
  );
}

export default function IsiTruk({ st, orderId, lingkup, user, onTruk, onBerubah, hp = false, sendiri = false, terkunci = false, namaBarang = {}, testId = "isi-truk" }) {
  const [buka, setBuka] = useState(sendiri);      // `sendiri` = satu-satunya isi sebuah jendela: daftarnya langsung terbuka
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [tampil, setTampil] = useState(SEKALI);
  if (!st) return null;
  const truk = trukIni(st);
  const terbit = st.sj_terbit?.length > 0;
  const belum = st.sumber === "belum_dipilih";
  const naik = belum ? [] : st.rolls || [];
  const calon = belum ? [...(st.rolls || []), ...(st.calon || [])] : st.calon || [];
  const boleh = bolehPilihRoll(user) && !terkunci && !terbit;
  const daftar = belum || st.sumber === "dipilih" || buka;
  const jalan = async (isi) => {
    setSibuk(true); setGalat("");
    try {
      const r = await ubahMuat(orderId, { ...lingkup, perjalanan_id: st.perjalanan_id || lingkup.perjalanan_id || "" }, isi);
      if (r.ditolak?.length) setGalat(r.ditolak.map((x) => x.sebab).slice(0, 3).join(" "));
      await onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Daftar roll belum tersimpan. Coba lagi.")); }
    setSibuk(false);
  };
  const jatah = Object.entries(st.jatah || {});
  const penuh = jatah.length > 0 && jatah.every(([pid, q]) => naik.reduce((n, r) => n + (r.product_id === pid ? Number(r.panjang || 0) : 0), 0) >= Number(q) - 0.01);
  const semua = [...naik.map((r) => [r, true]), ...calon.map((r) => [r, false])];
  const kelas = hp ? "m-card space-y-3 p-3" : `grid gap-3 text-fs-14 ${sendiri ? "" : "border-t border-kn-divider pt-4"}`;
  return (
    <section className={kelas} data-testid={testId} data-sumber={st.sumber}>
      {!sendiri && <h4 className={hp ? "kn-hp-title" : "font-bold"}>Isi truk</h4>}
      {st.perlu_truk && (
        <div className="grid gap-2" data-testid={`${testId}-perlu-truk`}>
          <p>Kiriman ini belum masuk perjalanan. Surat jalannya terbit dari truk yang membawanya.</p>
          <SusunTruk orderId={orderId} rencanaId={lingkup.rencana_id || st.rencana_id || ""} user={user} hp={hp} testId={`${testId}-susun`} onJadi={(p) => { onTruk?.(p.id); onBerubah?.(); }} />
        </div>)}
      {(st.truk || []).length > 1 && (
        <label className="block"><span className="field-label">Truk yang dimuat</span>
          <KNSelect className={hp ? "kn-input-touch text-left" : "field"} value={st.perjalanan_id || ""} placeholder="Pilih truk" onValueChange={(v) => onTruk?.(v)} data-testid={`${testId}-truk`}
            options={st.truk.map((t) => ({ value: t.perjalanan_id, label: namaTruk(t) }))} /></label>)}
      {(st.truk || []).length === 1 && truk && <p data-testid={`${testId}-satu`}>{namaTruk(truk)}</p>}
      {terbit && (
        <div className="grid gap-2" data-testid={`${testId}-terbit`}>
          <p>Surat jalan {st.sj_terbit.join(", ")} untuk truk ini sudah terbit, jadi isinya tidak berubah lagi.{calon.length + naik.length > 0 ? ` ${calon.length + naik.length} roll lain ikut truk berikutnya.` : ""}</p>
          {calon.length + naik.length > 0 && <SusunTruk orderId={orderId} rencanaId={lingkup.rencana_id || st.rencana_id || ""} user={user} hp={hp} label="Susun truk berikutnya" testId={`${testId}-berikutnya`} onJadi={(p) => { onTruk?.(p.id); onBerubah?.(); }} />}
        </div>)}
      {!st.perlu_truk && !st.pilih_truk && !terbit && (
        <>
          <p data-testid={`${testId}-ringkas`}>
            {belum ? `Kiriman ini dibagi ke beberapa truk. Pilih roll yang naik truk ini, dari ${calon.length} roll yang sudah diambil.`
              : naik.length ? <><b>{naik.length} roll naik {truk ? "truk ini" : "sekarang"}</b>, {panjangRoll(naik)}{calon.length ? `. ${calon.length} roll lain tetap di gudang.` : "."}</>
                : "Belum ada roll yang diambil untuk truk ini."}</p>
          {jatah.length > 0 && (
            <ul className="grid gap-0.5 text-fs-13" data-testid={`${testId}-jatah`}>
              {jatah.map(([pid, q]) => { const isi = naik.filter((r) => r.product_id === pid); const contoh = isi[0] || calon.find((r) => r.product_id === pid);
                return <li key={pid} className="flex justify-between gap-2"><span className="min-w-0 break-words text-kn-text-2">{namaBarang[pid] || "Barang"} di perjalanan ini</span>
                  <span className="shrink-0 tabular-nums">{formatQty(isi.reduce((n, r) => n + Number(r.panjang || 0), 0))} dari {formatQty(q)} {contoh?.satuan || ""}</span></li>; })}
            </ul>)}
          <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
          {!daftar && naik.length > 0 && boleh && <Button jenis="teks" kecil={!hp} className={hp ? "btn-touch" : "justify-self-start"} onClick={() => setBuka(true)} testId={`${testId}-buka`}>Pilih sendiri rollnya</Button>}
          {daftar && semua.length > 0 && (
            <div className="grid gap-2">
              <div className={hp ? "" : "max-h-72 overflow-y-auto rounded-lg border border-kn-divider px-3"} data-testid={`${testId}-daftar`}>
                {semua.slice(0, tampil).map(([r, ada]) => <BarisRoll key={r.id} r={r} naik={ada} kunci={!boleh || sibuk} hp={hp} testId={testId} onUbah={(x, v) => jalan(v ? { tambah: [x.id] } : { lepas: [x.id] })} />)}
              </div>
              <div className="flex flex-wrap gap-2">
                {semua.length > tampil && <Button kecil={!hp} className={hp ? "btn-touch" : ""} onClick={() => setTampil((n) => n + SEKALI * 4)} testId={`${testId}-lagi`}>Tampilkan {Math.min(semua.length - tampil, SEKALI * 4)} roll lagi</Button>}
                {boleh && calon.length > 0 && !penuh && <Button kecil={!hp} className={hp ? "btn-touch" : ""} sibuk={sibuk} onClick={() => jalan({ tambah: calon.map((r) => r.id) })} testId={`${testId}-semua`}>Naikkan semua, {calon.length} roll</Button>}
                {boleh && st.sumber === "dipilih" && naik.length > 0 && <Button jenis="teks" kecil={!hp} className={hp ? "btn-touch" : ""} disabled={sibuk} onClick={() => jalan({ kosongkan: true })} testId={`${testId}-kosongkan`}>Kosongkan daftar</Button>}
              </div>
            </div>)}
        </>)}
    </section>
  );
}
