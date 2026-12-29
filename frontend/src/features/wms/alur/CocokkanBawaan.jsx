/**
 * CocokkanBawaan — jumlah yang datang beda dari catatannya: roll yang ada dipindai atau dicentang, sisanya dinyatakan masih di jalan atau tidak
 * ada. Dipakai Transit saat barang tiba dan gudang asal saat barangnya dibawa pulang (`pulang`), di komputer dan HP.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import useKirim from "../../../hooks/useKirim";
import { formatQty } from "../../../utils/formatters";
import KotakPindai from "../../mobile/pindai/KotakPindai";
import { tandaPindai } from "../../mobile/pindai/tanda";
import { samaKode } from "../../mobile/pindai/usePindai";
import { bawaanKembali, sebutRoll, tibaBawaan } from "./alurKirim";

export default function CocokkanBawaan({ b, pulang = false, hp = false, onClose, onSelesai }) {
  const rolls = (b.rolls || []).filter((r) => ["di_jalan", "kendala"].includes(r.keadaan));
  const [ada, setAda] = useState([]);
  const [sisa, setSisa] = useState("menyusul");
  const [catatan, setCatatan] = useState("");
  const [hasil, setHasil] = useState(null);
  const { busy, error, setError, kirim } = useKirim();
  const kurang = rolls.filter((r) => !ada.includes(r.roll_id));
  const kabar = (jenis, teks) => { tandaPindai(jenis === "cocok"); setHasil({ jenis, teks }); };
  const terima = (kode) => {
    const r = rolls.find((x) => samaKode(x.roll_no, kode) || samaKode(x.epc, kode) || x.roll_id === kode);
    if (!r) return kabar("gagal", `${kode} tidak ada di bawaan ini`);
    if (ada.includes(r.roll_id)) return kabar("ganda", `${r.roll_no} sudah dihitung`);
    setAda((x) => [...x, r.roll_id]);
    return kabar("cocok", `${r.roll_no} ada`);
  };
  const tidakAda = kurang.length > 0 && sisa === "tidak_ada";
  const simpan = async () => {
    const pesan = `${ada.length} roll ${pulang ? "sudah kembali" : "sudah tiba"}${kurang.length ? `, ${kurang.length} ${tidakAda ? "dicatat tidak ada" : "masih ditunggu"}` : ""}.`;
    const isi = { roll_ids: ada, ...(tidakAda ? { sisanya_tidak_ada: true, catatan: catatan.trim() } : {}) };
    const r = await kirim(() => (pulang ? bawaanKembali : tibaBawaan)(b.id, isi), onClose, "Belum tersimpan. Coba lagi.");
    if (r.ok) onSelesai(pesan);
  };
  return (
    // Bukan FormModal: kotak pindainya formulir sendiri, dan Enter dari pembaca label tidak boleh ikut menyimpan.
    <DetailPopup open onClose={onClose} title={`Cocokkan ${b.kode}`} subtitle={`Tercatat ${rolls.length} roll dari ${pulang ? b.tujuan.nama : b.asal.nama}`} testId="cocokkan-bawaan" maxWidth="max-w-2xl" busy={busy} dirty={ada.length > 0}
      footer={({ tutup }) => (<><Button className={hp ? "btn-touch" : ""} disabled={busy} onClick={tutup}>Batal</Button>
        <Button jenis="utama" className={hp ? "btn-touch" : ""} sibuk={busy} disabled={(!ada.length && !tidakAda) || (tidakAda && catatan.trim().length < 5)} onClick={simpan} testId="cocokkan-simpan">{ada.length ? `${ada.length} roll ${pulang ? "sudah kembali" : "sudah tiba"}` : "Pindai yang ada dulu"}</Button></>)}>
      <div className="grid gap-3">
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="cocokkan-galat" />
        <KotakPindai testId="cocokkan-pindai" terus lengket={false} komputer={!hp} onKode={terima} hasil={hasil} />
        <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider" data-testid="cocokkan-roll">
          {rolls.map((r) => (
            <li key={r.roll_id}><label className={`flex items-center gap-3 px-3 py-2 ${hp ? "min-h-touch kn-hp-info" : "text-fs-13"}`} data-testid={`cocokkan-roll-${r.roll_no}`}>
              <input type="checkbox" className={hp ? "h-5 w-5 shrink-0" : ""} checked={ada.includes(r.roll_id)} onChange={(e) => setAda((x) => (e.target.checked ? [...x, r.roll_id] : x.filter((i) => i !== r.roll_id)))} />
              <span className="min-w-0 flex-1"><b>{r.roll_no}</b><span className="block text-kn-text-2">{[r.product_name, r.lot && `lot ${r.lot}`, r.keadaan === "kendala" && "sebelumnya dicatat tidak ada"].filter(Boolean).join(", ")}</span></span>
              <span className="shrink-0 tabular-nums">{formatQty(r.panjang)} {r.satuan}</span></label></li>))}
        </ul>
        {ada.length > 0 && kurang.length > 0 && (
          <fieldset className="grid gap-1 text-fs-14" data-testid="cocokkan-sisa">
            <legend className="mb-1 font-semibold">{kurang.length} roll lagi: {sebutRoll(kurang)}</legend>
            {[["menyusul", "Masih di jalan, menyusul"], ["tidak_ada", "Tidak ada"]].map(([k, label]) => (
              <label key={k} className={`flex items-center gap-2 ${hp ? "min-h-touch" : "py-1"}`}><input type="radio" name="cocokkan-sisa" checked={sisa === k} onChange={() => setSisa(k)} data-testid={`cocokkan-sisa-${k}`} />{label}</label>))}
            {tidakAda && <input className={hp ? "kn-input-touch" : "field"} aria-label="Keterangan" placeholder="Contoh: sopir bilang tertinggal di pintu gudang" value={catatan} maxLength={200} onChange={(e) => setCatatan(e.target.value)} data-testid="cocokkan-catatan" />}
          </fieldset>)}
      </div>
    </DetailPopup>
  );
}
