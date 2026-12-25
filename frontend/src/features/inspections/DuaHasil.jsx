/**
 * DuaHasil — satu roll diperiksa dua kali: hasil yang ada di layar ini dan hasil yang sudah tercatat, berdampingan, supaya petugas
 * memilih dengan sadar. Isinya seluruh isian hasil (`isianHasil.js`), jadi yang terlihat di sini = yang tersimpan. Dipakai HP
 * (periksa roll, antrean kirim) dan komputer (isian satu roll, lembar).
 *   saya = isi kiriman · tercatat = hasil dari server · jalur = alamat barisnya (untuk membuka foto yang tercatat)
 *   children = kalimat pembukanya, mis. siapa yang juga memeriksa
 *   onPakaiSaya, onPakaiTercatat = pilihannya; tombolnya ada di sini saja, tepat di bawah isi yang dibandingkan
 */
import { useEffect, useRef, useState } from "react";
import { AttachmentThumb } from "../../components/AttachmentThumb";
import Button from "../../components/Button";
import { ambilFoto } from "../../utils/fotoTitipan";
import { askConfirm } from "../../services/confirmService";
import { formatDateTime } from "../../utils/formatters";
import { barisBanding } from "./isianHasil";

const pemilik = (t) => (t.sendiri ? "Anda dari layar lain" : t.by || "petugas lain");
/** Hasil sendiri baru dilepas sesudah petugasnya menyatakan ya. */
const yakinLepas = (t) => askConfirm({ title: "Pakai hasil yang tercatat?", message: `Isian di layar ini dilepas, termasuk fotonya. Yang dipakai hasil ${pemilik(t)}.`, confirmLabel: "Pakai yang tercatat" });
/** Pembanding bisa muncul tepat di bawah jari yang sedang mengetuk hal lain: pilihannya baru bisa ditekan sesudah terlihat. */
const JEDA_MS = 600;
export function useJeda(kunci) {
  const [siap, setSiap] = useState(false);
  useEffect(() => { setSiap(false); const t = setTimeout(() => setSiap(true), JEDA_MS); return () => clearTimeout(t); }, [kunci]);
  return siap;
}

/** Bawa `el` ke layar dengan menggulir wadah terdekatnya saja: `scrollIntoView` ikut menggeser jendela dan kepala layar di atasnya. */
export function bawaKeLayar(el, tengah = false) {
  let s = el?.parentElement;   // lembar lebar: isiannya bisa berada di luar tepi kiri atau kanan
  while (s && !(s.scrollWidth > s.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(s).overflowX))) s = s.parentElement;
  if (s && s !== document.documentElement && s !== document.body) {
    const [a, b] = [el.getBoundingClientRect(), s.getBoundingClientRect()];
    if (a.left < b.left || a.right > b.right) s.scrollLeft += (a.left + a.right - b.left - b.right) / 2;
  }
  let w = el?.parentElement;
  while (w && !(w.scrollHeight > w.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(w).overflowY))) w = w.parentElement;
  if (!w || w === document.documentElement || w === document.body) { el?.scrollIntoView?.({ block: tengah ? "center" : "start" }); return; }
  const [a, b] = [el.getBoundingClientRect(), w.getBoundingClientRect()];
  w.scrollTop += tengah ? (a.top + a.bottom - b.top - b.bottom) / 2 : a.top - b.top - 12;
}

/** Isian wajib yang masih kosong waktu disimpan: pesannya tampil di isian itu, dan tiap kali Simpan ditekan (`ke` bertambah) isiannya
 *  dibawa ke layar. `belum` = `{ di, pesan }` atau null; hilang sendiri begitu isiannya terisi. Tanpa `pesan`: hanya dibawa ke layar. */
export function BelumDiisi({ belum, ke, di, testId }) {
  const tempat = useRef(null);
  const ini = ke > 0 && belum?.di === di;
  useEffect(() => { if (tempat.current) bawaKeLayar(tempat.current, true); }, [ke]);
  return ini ? <p ref={tempat} role="alert" className="mt-1 text-fs-14 font-semibold text-kn-danger-text" data-testid={testId}>{belum.pesan}</p> : null;
}

const Foto = ({ children }) => <span className="block aspect-square max-w-32 overflow-hidden rounded-lg border border-kn-divider bg-kn-side">{children}</span>;
const Deret = ({ foto, apa }) => (foto.length ? <span className="grid grid-cols-2 gap-1">{foto}</span> : <span className="kn-hp-support">{apa}</span>);

export default function DuaHasil({ saya, tercatat, jalur, tahanan = "", sibuk = false, onPakaiSaya, onPakaiTercatat, labelSaya = "Pakai hasil saya", labelTercatat = "Pakai yang tercatat", testId = "hp-periksa", children }) {
  const [diHp, setDiHp] = useState({});
  const siap = useJeda(tercatat.at);
  const kotak = useRef(null);
  useEffect(() => { bawaKeLayar(kotak.current); }, [tercatat.at]);   // hasil lain bisa masuk selagi layar tergulir: bawa petugas ke pembandingnya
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
    <div ref={kotak} className="m-card overflow-hidden" data-testid="hp-dua-hasil">
      <p className="notice-bar warning rounded-none"><span>{children}</span></p>
      <div className="grid grid-cols-[minmax(0,5.5rem)_minmax(0,1fr)_minmax(0,1fr)] gap-x-3 gap-y-2 p-3">
        <span /><b className="kn-hp-info">{tercatat.sendiri ? "Isian di layar ini" : "Hasil Anda"}</b>
        <span><b className="block kn-hp-info">Sudah tercatat</b><span className="block kn-hp-support">{[tercatat.sendiri ? "Anda, dari layar lain" : tercatat.by, tercatat.at && formatDateTime(tercatat.at)].filter(Boolean).join(", ")}</span></span>
        {barisBanding(saya, tercatat).map(([nama, a, b]) => (
          <div key={nama} className="contents"><span className="kn-hp-support break-words">{nama}</span>
            {[a, b].map((v, i) => <span key={i} className={`min-w-0 break-words kn-hp-info ${a !== b ? "font-semibold" : ""}`}>{v || "Kosong"}</span>)}</div>))}
        {(foto.length > 0 || lain.length > 0) && <><span className="kn-hp-support">Foto</span><Deret foto={milikSaya} apa="Tidak ada" /><Deret foto={lain.map((f, i) => server(f.id, i, "lain"))} apa="Tidak ada" /></>}
      </div>
      <div className="space-y-2 border-t border-kn-divider p-3" data-testid="hp-dua-hasil-pilihan">
        <p className="kn-hp-support">Yang tersimpan persis seperti kolom yang Anda pilih.</p>
        {tahanan && <p className="kn-hp-support text-kn-warning-text" data-testid="hp-dua-hasil-tahanan">{tahanan}</p>}
        <div className="flex flex-wrap gap-2 [&>button]:flex-1">
          <Button className="btn-touch" disabled={!siap || sibuk} onClick={async () => { if (await yakinLepas(tercatat)) onPakaiTercatat(); }} testId={`${testId}-pakai-tercatat`}>{labelTercatat}</Button>
          <Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!siap} sibuk={sibuk} onClick={onPakaiSaya} testId={`${testId}-pakai-saya`}>{labelSaya}</Button>
        </div>
      </div>
    </div>
  );
}
