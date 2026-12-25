/**
 * DuaHasil — satu roll diperiksa dua petugas: hasil yang ada di HP ini dan hasil yang sudah tercatat, berdampingan, supaya petugas
 * memilih dengan sadar. Dipakai layar periksa roll dan daftar antrean kirim.
 *   saya = isi kiriman · tercatat = hasil dari server · jalur = alamat barisnya (untuk membuka foto yang tercatat)
 */
import { useEffect, useState } from "react";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import { ambilFoto } from "../../../utils/fotoTitipan";
import { askConfirm } from "../../../services/confirmService";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { INS_COLOR_LABEL, INS_HANDFEEL_LABEL } from "../../inspections/inspectionsApi";

/** Hasil sendiri baru dilepas sesudah petugasnya menyatakan ya. */
export const yakinLepas = (oleh) => askConfirm({ title: "Pakai hasil yang tercatat?", message: `Hasil Anda untuk roll ini dilepas, termasuk fotonya. Yang dipakai hasil ${oleh || "petugas lain"}.`, confirmLabel: "Pakai yang tercatat" });

const PUTUSAN = { terima: "Lolos", tolak: "Tidak lolos, ditahan" };
const jumlah = (cacat, kali = () => 1) => (cacat || []).reduce((n, d) => n + (Number(d.count) || 0) * kali(d), 0);
const hitung = (cacat, poin) => `${jumlah(cacat)} cacat, ${formatQty(poin ?? jumlah(cacat, (d) => Number(d.point_value) || 0))} poin`;
const baris = (saya, t) => [
  ["Grade", saya.grade, t.grade],
  ["Cacat", t.part === "qc" && hitung(saya.defects), t.part === "qc" && hitung(t.defects, t.points)],
  ["Hasil", PUTUSAN[saya.decision], PUTUSAN[t.decision]],
  ["Warna", INS_COLOR_LABEL[saya.color_result] || saya.color_result, INS_COLOR_LABEL[t.color_result] || t.color_result],
  ["Handfeel", INS_HANDFEEL_LABEL[saya.handfeel_result] || saya.handfeel_result, INS_HANDFEEL_LABEL[t.handfeel_result] || t.handfeel_result],
  ["Catatan", saya.remark, t.remark],
].filter(([, a, b]) => a || b);

const Foto = ({ children }) => <span className="block aspect-square overflow-hidden rounded-lg border border-kn-divider bg-kn-side">{children}</span>;
const Deret = ({ foto, apa }) => (foto.length ? <span className="grid grid-cols-2 gap-1">{foto}</span> : <span className="kn-hp-support">{apa}</span>);

export default function DuaHasil({ saya, tercatat, jalur }) {
  const [diHp, setDiHp] = useState({});
  const dicari = (saya.photos || []).filter((f) => !f.data && !f.server).map((f) => f.id).join();
  useEffect(() => {   // foto yang menunggu di HP hanya disebut tandanya; isinya diambil untuk ditampilkan
    let hidup = true;
    if (dicari) Promise.all(dicari.split(",").map((id) => ambilFoto(id))).then((ada) => { if (hidup) setDiHp(Object.fromEntries(ada.filter(Boolean).map((f) => [f.id, f.data]))); }).catch(() => {});
    return () => { hidup = false; };
  }, [dicari]);
  const foto = (saya.photos || []).map((f) => (f.data || f.server ? f : { ...f, data: diHp[f.id] }));
  const lain = tercatat.photos || [];
  const server = (id, i, asal) => <Foto key={id}><AttachmentThumb item={{ url: `${jalur}/photos/${id}`, filename: "foto.jpg", content_type: "image/jpeg" }} fill testId={`hp-dua-hasil-foto-${asal}-${i}`} /></Foto>;
  const milikSaya = foto.map((f, i) => (f.data ? <Foto key={f.id}><img src={`data:${f.type || "image/jpeg"};base64,${f.data}`} alt="Foto Anda" className="h-full w-full object-cover" data-testid={`hp-dua-hasil-foto-saya-${i}`} /></Foto>
    : f.server ? server(f.server, i, "saya") : <Foto key={f.id}><span className="grid h-full place-items-center kn-hp-support">Foto {i + 1}</span></Foto>));
  return (
    <div className="m-card overflow-hidden" data-testid="hp-dua-hasil">
      <div className="grid grid-cols-[auto_1fr_1fr] gap-x-3 gap-y-2 p-3">
        <span /><b className="kn-hp-info">Hasil Anda</b>
        <span><b className="block kn-hp-info">Sudah tercatat</b><span className="block kn-hp-support">{[tercatat.by, tercatat.at && formatDateTime(tercatat.at)].filter(Boolean).join(", ")}</span></span>
        {baris(saya, tercatat).map(([nama, a, b]) => (
          <div key={nama} className="contents"><span className="kn-hp-support">{nama}</span>
            {[a, b].map((v, i) => <span key={i} className={`min-w-0 break-words kn-hp-info ${a !== b ? "font-semibold" : ""}`}>{v || "Kosong"}</span>)}</div>))}
        {(foto.length > 0 || lain.length > 0) && <><span className="kn-hp-support">Foto</span><Deret foto={milikSaya} apa="Tidak ada" /><Deret foto={lain.map((f, i) => server(f.id, i, "lain"))} apa="Tidak ada" /></>}
      </div>
    </div>
  );
}
