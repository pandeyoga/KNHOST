/**
 * Obrolan — satu bentuk percakapan untuk dokumen, tugas, dan kanal tim (G8-B).
 *
 *   <Obrolan tipe="tugas" id={t.id} />            di jendela tugas dan Jejak Dokumen (tipe = jenis dokumennya)
 *   <Obrolan tipe="kanal" id={k.id} penuh />      `penuh` = daftar pesannya bergulir sendiri (halaman kanal)
 *
 * Mengetik "@" menawarkan orang yang boleh membuka ruang ini; hanya mereka yang bisa disebut. Berkas: gambar atau PDF, paling
 * banyak 5 per pesan, 10 MB per berkas. Pesan baru orang lain masuk sendiri (data seketika). Pagar isinya di server.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AtSign, Paperclip, Send, Trash2, X } from "lucide-react";
import AttachmentGallery from "../../components/AttachmentThumb";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import useIsMobile from "../../hooks/useIsMobile";
import { useLive } from "../../hooks/useLive";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import AsistenObrolan from "./AsistenObrolan";
import { alamatBerkas, bacaObrolan, hapusPesan, kirimPesan, orangObrolan } from "./kerjaApi";
import { kataSebut, pecahSebut, sebutTertulis, sisipSebut } from "./obrolanTeks";

const BATAS_BERKAS = 5;
const BATAS_UKURAN = 10 * 1024 * 1024;

/** Gabungkan halaman terbaru dengan yang lebih lama yang sudah dimuat. */
const gabung = (lama, baru) => {
  const awal = baru[0]?.at || "";
  return [...lama.filter((p) => p.at < awal && !baru.some((b) => b.id === p.id)), ...baru];
};

function Pesan({ p, onHapus }) {
  return (
    <li className="py-2" data-testid={`obrolan-pesan-${p.id}`}>
      <div className="flex items-center gap-2 text-fs-12 text-kn-text-2">
        <span className="font-semibold text-kn-text">{p.milik_saya ? "Anda" : p.by_name}</span>
        <span>{formatDateTime(p.at)}</span>
        {p.milik_saya && !p.dihapus && (
          <IconButton kecil icon={Trash2} label="Hapus pesan" className="ml-auto" testId={`obrolan-hapus-${p.id}`} onClick={() => onHapus(p)} />
        )}
      </div>
      {p.dihapus ? <p className="text-fs-13 italic text-kn-text-2">Pesan dihapus.</p> : (
        <>
          {p.teks && (
            <p className="whitespace-pre-wrap break-words text-fs-14">
              {pecahSebut(p.teks, p.sebut).map((x, i) => (x.sebut ? <span key={i} className="font-semibold text-kn-action">{x.teks}</span> : x.teks))}
            </p>
          )}
          {p.berkas.length > 0 && (
            <div className="mt-1"><AttachmentGallery size={72} testId={`obrolan-berkas-${p.id}`}
              items={p.berkas.map((b) => ({ ...b, url: alamatBerkas(p.id, b.id) }))} /></div>
          )}
        </>
      )}
    </li>
  );
}

export default function Obrolan({ tipe, id, penuh = false, bolehTulis = true, judul = "Obrolan", onTerkirim }) {
  const [items, setItems] = useState(null);
  const [masihAda, setMasihAda] = useState(false);
  const [judulRuang, setJudulRuang] = useState("");
  const [asisten, setAsisten] = useState(null);
  const [err, setErr] = useState("");
  const [teks, setTeks] = useState("");
  const [disebut, setDisebut] = useState([]);
  const [berkas, setBerkas] = useState([]);
  const [saran, setSaran] = useState(null);      // null = tidak sedang menyebut orang
  const [sibuk, setSibuk] = useState(false);
  const hp = useIsMobile();
  const isian = useRef(null);
  const pilihBerkas = useRef(null);
  const gulungan = useRef(null);

  // Dokumen yang tidak boleh dibuka pemakai: obrolannya tidak ditampilkan sama sekali (jejaknya sendiri tetap terbaca).
  const [tertutup, setTertutup] = useState(false);
  const dokumen = tipe !== "tugas" && tipe !== "kanal";
  const sudahAda = useRef(false);
  const muat = useCallback(async () => {
    try {
      const j = await bacaObrolan(tipe, id);
      setItems((lama) => gabung(lama || [], j.items || []));
      if (!sudahAda.current) setMasihAda(j.masih_ada);   // sesudahnya hanya "Pesan sebelumnya" yang mengubahnya
      sudahAda.current = true; setAsisten(j.asisten || null); setJudulRuang(j.judul || ""); setErr("");
    } catch (e) {
      if (dokumen && [403, 404].includes(e?.response?.status)) setTertutup(true);
      else setErr(apiErrorText(e, "Obrolan belum bisa dimuat."));
    }
  }, [tipe, id, dokumen]);
  useEffect(() => { sudahAda.current = false; setTertutup(false); setItems(null); setMasihAda(false); muat(); }, [muat]);
  useLive(["kerja"], muat, { ids: [id], anyEntity: true });

  // Halaman kanal: tetap di pesan terbaru.
  const terakhir = items?.length ? items[items.length - 1].id : "";
  useEffect(() => {
    if (penuh && gulungan.current) gulungan.current.scrollTop = gulungan.current.scrollHeight;
  }, [penuh, terakhir]);

  async function lebihLama() {
    try {
      const j = await bacaObrolan(tipe, id, items[0].at);
      setItems((x) => [...j.items, ...x]); setMasihAda(j.masih_ada);
    } catch (e) { setErr(apiErrorText(e, "Pesan sebelumnya belum bisa dimuat.")); }
  }

  // Saran orang dimuat selagi "@nama" diketik.
  const [kata, setKata] = useState(null);
  const baca = (el) => setKata(kataSebut(el.value, el.selectionStart ?? el.value.length));
  useEffect(() => {
    if (kata === null) { setSaran(null); return undefined; }
    let hidup = true;
    const t = setTimeout(() => orangObrolan(tipe, id, kata).then((x) => { if (hidup) setSaran(x.slice(0, 6)); })
      .catch(() => { if (hidup) setSaran(null); }), 200);
    return () => { hidup = false; clearTimeout(t); };
  }, [kata, tipe, id]);
  function pilih(o) {
    const el = isian.current;
    const hasil = sisipSebut(teks, el?.selectionStart ?? teks.length, o.name);
    setTeks(hasil.teks); setKata(null);
    setDisebut((d) => (d.some((x) => x.id === o.id) ? d : [...d, o]));
    setTimeout(() => { el?.focus(); el?.setSelectionRange?.(hasil.kursor, hasil.kursor); }, 0);
  }
  function mulaiSebut() {
    const baru = `${teks}${teks && !/\s$/.test(teks) ? " " : ""}@`;
    setTeks(baru); setKata("");
    setTimeout(() => isian.current?.focus(), 0);
  }

  function tambahBerkas(e) {
    const baru = [...e.target.files];
    e.target.value = "";
    const besar = baru.find((b) => b.size > BATAS_UKURAN);
    if (besar) { setErr(`${besar.name} lebih dari 10 MB.`); return; }
    if (berkas.length + baru.length > BATAS_BERKAS) { setErr(`Paling banyak ${BATAS_BERKAS} berkas per pesan.`); return; }
    setErr(""); setBerkas([...berkas, ...baru]);
  }

  async function kirim() {
    if (sibuk || (!teks.trim() && !berkas.length)) return;
    setSibuk(true); setErr("");
    try {
      const p = await kirimPesan(tipe, id, { teks: teks.trim(), sebut: sebutTertulis(teks, disebut).map((o) => o.id), berkas });
      setItems((x) => [...(x || []).filter((y) => y.id !== p.id), p]);
      setTeks(""); setDisebut([]); setBerkas([]); setKata(null);
      onTerkirim?.();
    } catch (e) { setErr(apiErrorText(e, "Pesan belum terkirim.")); } finally { setSibuk(false); }
  }
  async function hapus(p) {
    if (!(await askConfirm({ title: "Hapus pesan ini?", message: "Isi dan berkasnya tidak bisa dikembalikan.", confirmLabel: "Hapus", danger: true }))) return;
    try { const j = await hapusPesan(p.id); setItems((x) => x.map((y) => (y.id === p.id ? j : y))); }
    catch (e) { setErr(apiErrorText(e, "Pesan belum bisa dihapus.")); }
  }

  const memuat = items === null;
  if (tertutup) return null;
  return (
    <section data-testid="obrolan" className={penuh ? "flex min-h-0 flex-1 flex-col" : "border-t border-kn-divider pt-3"}>
      {!penuh && <h4 className="text-fs-14 font-semibold">{judul}{items?.length ? ` (${items.length}${masihAda ? "+" : ""})` : ""}</h4>}
      {asisten && items?.length > 0 && (
        <div className="my-2"><AsistenObrolan key={`${tipe}:${id}`} tipe={tipe} id={id} bolehMenugaskan={asisten.boleh_menugaskan}
          dokumen={dokumen ? { type: tipe, id, number: judulRuang } : undefined} /></div>
      )}
      <div ref={gulungan} className={penuh ? "min-h-0 flex-1 overflow-y-auto" : ""}>
        {masihAda && <Button jenis="teks" kecil onClick={lebihLama} testId="obrolan-lama">Pesan sebelumnya</Button>}
        {memuat && !err && <p className="py-3 text-fs-13 text-kn-text-2" role="status">Memuat obrolan…</p>}
        {!err && !memuat && items.length === 0 && <p className="py-3 text-fs-13 text-kn-text-2" data-testid="obrolan-kosong">Belum ada pesan.</p>}
        <ul className="divide-y divide-kn-divider">{(items || []).map((p) => <Pesan key={p.id} p={p} onHapus={hapus} />)}</ul>
      </div>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="obrolan-error" />
      {bolehTulis && items !== null && (
        <div className="relative mt-2 grid gap-2">
          {saran !== null && (   // di atas kotak tulis, menutupi pesan; kotak tulisnya tidak terdorong
            <ul className="absolute bottom-full left-0 right-0 z-10 mb-1 max-h-48 overflow-y-auto rounded-lg border border-kn-divider bg-white shadow-md" role="listbox" aria-label="Orang yang bisa disebut" data-testid="obrolan-saran">
              {saran.length === 0 && <li className="px-3 py-2 text-fs-13 text-kn-text-2">Nama itu tidak ditemukan di antara orang yang bisa membuka obrolan ini.</li>}
              {saran.map((o) => (
                <li key={o.id} role="option" aria-selected="false">
                  <button type="button" data-testid={`obrolan-saran-${o.id}`} className="kn-menu-item"
                    onMouseDown={(e) => e.preventDefault()} onClick={() => pilih(o)}>{o.name}</button>
                </li>
              ))}
            </ul>
          )}
          {berkas.length > 0 && (
            <ul className="flex flex-wrap gap-2" data-testid="obrolan-berkas-baru">
              {berkas.map((b, i) => (
                <li key={`${b.name}-${i}`} className="flex max-w-full items-center gap-1 rounded-md bg-kn-neutral-soft px-2 py-1 text-fs-12">
                  <span className="truncate">{b.name}</span>
                  <button type="button" aria-label={`Lepas ${b.name}`} onClick={() => setBerkas(berkas.filter((_, k) => k !== i))}><X size={14} /></button>
                </li>
              ))}
            </ul>
          )}
          <textarea ref={isian} className="textarea" rows={2} maxLength={2000} value={teks} data-testid="obrolan-isi" aria-label="Tulis pesan"
            placeholder="Tulis pesan. Ketik @ untuk menyebut orang." onChange={(e) => { setTeks(e.target.value); baca(e.target); }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !hp && !e.nativeEvent.isComposing) {
                e.preventDefault();
                if (saran?.length) pilih(saran[0]); else kirim();
              }
            }} />
          <div className="flex items-center gap-2">
            <input ref={pilihBerkas} type="file" multiple hidden accept="image/*,application/pdf" onChange={tambahBerkas} data-testid="obrolan-file" />
            <IconButton icon={Paperclip} label="Lampirkan gambar atau PDF" onClick={() => pilihBerkas.current?.click()} />
            <IconButton icon={AtSign} label="Sebut orang" onClick={mulaiSebut} />
            <span className="ml-auto"><Button icon={Send} sibuk={sibuk} disabled={!teks.trim() && !berkas.length} onClick={kirim} testId="obrolan-kirim">Kirim</Button></span>
          </div>
        </div>
      )}
    </section>
  );
}
