/**
 * Denah gudang (pemilik, 28 Des 2026): tiap rak di tempatnya, dikelompokkan per baris. Warna dan angkanya menunjukkan isinya; menekan rak atau nama baris
 * membuka rinciannya. Letaknya dari `denah.js`: otomatis menurut nomor, lalu Admin Gudang menggesernya (`AturDenah`).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MoveHorizontal, RotateCcw, RotateCw, Signpost, Trash2 } from "lucide-react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import { formatQty } from "../../../utils/formatters";
import { daftarPenjaga, tanyaBuang } from "../../../utils/penjagaIsian";
import { adaPos, geser, KOLOM_DENAH, lebarTanda, namaPendek, pasangDenah, persenIsi, petak, putar, susunDenah, warnaIsi } from "./denah";
import { uid } from "./locUtils";
import { bagianDi } from "./susunan";

const LEBAR_RAK = 58, TINGGI_PETAK = 27;
const PANAH = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

/** Banyak rak yang muat sebaris selama denahnya masih otomatis. */
function useKolomMuat(ref, aktif) {
  const [n, setN] = useState(10);
  useEffect(() => {
    if (!aktif || !ref.current || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(([e]) => setN(Math.min(KOLOM_DENAH, Math.max(4, Math.floor(e.contentRect.width / LEBAR_RAK)))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref, aktif]);
  return n;
}

/** Denah yang lebih lebar dari tempatnya: di sisi mana masih ada rak yang belum terlihat. */
function useTepi(ref, isi) {
  const [tepi, setTepi] = useState({ kiri: false, kanan: false });
  const ukur = useCallback(() => {
    const e = ref.current;
    if (!e) return;
    const kiri = e.scrollLeft > 2, kanan = e.scrollWidth - e.clientWidth - e.scrollLeft > 2;
    setTepi((s) => (s.kiri === kiri && s.kanan === kanan ? s : { kiri, kanan }));
  }, [ref]);
  useEffect(() => { ukur(); }, [ukur, isi]);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(ukur);
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref, ukur]);
  return { ...tepi, ukur };
}

function isiRak(r, sorot) {
  const j = r.jumlah;
  if (sorot) return j.milik ? formatQty(j.milik) : j.roll ? "" : "0";
  const p = persenIsi(j);
  return p == null || !j.roll ? formatQty(j.roll) : `${p}%`;
}
const ketRak = (r, sorot) => bagianDi([r.nama, `${formatQty(r.jumlah.roll)} roll`, r.jumlah.batas > 0 && !r.jumlah.tanpaBatas && `batas ${formatQty(r.jumlah.batas)}`, r.jumlah.bin > 1 && `${formatQty(r.jumlah.terisi)} dari ${formatQty(r.jumlah.bin)} kotak terisi`,
  sorot && `${formatQty(r.jumlah.milik)} ${sorot}`]);

/** `atur` = { terpilih: [id], onGeser(ids, dx, dy), onPegang(ids) } selama denahnya sedang diatur. */
export default function Denah({ pohon, tanda = [], pos = null, pilih = {}, sorot, onPilih, atur = null }) {
  const wadah = useRef(null), grid = useRef(null), tarik = useRef(null);
  const [seret, setSeret] = useState(null);
  const muat = useKolomMuat(wadah, !atur);
  const d = useMemo(() => susunDenah(pohon, { kolom: atur ? KOLOM_DENAH : muat, pos, tanda }), [pohon, muat, pos, tanda, atur]);
  const letak = useMemo(() => Object.fromEntries(d.rak.map((o) => [o.id, o])), [d]);
  // Mengatur: satu kolom lebih, tempat menggeser ke kanan. Melihat: selebar isinya saja, supaya muat di samping rinciannya.
  const kolom = atur ? d.kolom + 1 : Math.max(6, ...d.rak.map((o) => o.x + 1), ...tanda.map((t) => t.x + lebarTanda(t)));

  const tepi = useTepi(wadah, `${kolom}|${d.tinggi}`);

  const pegang = (ids) => (!atur ? {} : {
    "data-ditarik": seret?.ids.some((id) => ids.includes(id)) ? "" : undefined,
    onPointerDown: (e) => {
      if (e.button) return;
      e.currentTarget.setPointerCapture?.(e.pointerId);
      tarik.current = { ids, x: e.clientX, y: e.clientY };
      atur.onPegang(ids);
    },
    onPointerMove: (e) => { const t = tarik.current; if (t) setSeret({ ids: t.ids, dx: e.clientX - t.x, dy: e.clientY - t.y }); },
    onPointerUp: (e) => {
      const t = tarik.current; tarik.current = null; setSeret(null);
      if (!t) return;
      const lebar = (grid.current?.clientWidth - 28 || kolom * LEBAR_RAK) / kolom;
      atur.onGeser(t.ids, Math.round((e.clientX - t.x) / lebar), Math.round((e.clientY - t.y) / TINGGI_PETAK));
    },
    onPointerCancel: () => { tarik.current = null; setSeret(null); },
    onKeyDown: (e) => { const g = PANAH[e.key]; if (g) { e.preventDefault(); atur.onPegang(ids); atur.onGeser(ids, ...g); } },
  });
  const gaya = (ids, kotak) => ({ ...kotak, ...(seret && ids.some((id) => seret.ids.includes(id)) ? { transform: `translate(${seret.dx}px, ${seret.dy}px)` } : {}) });
  return (
    <div className="kn-denah-bingkai" data-kiri={tepi.kiri ? "" : undefined} data-kanan={tepi.kanan ? "" : undefined}>
    <div ref={wadah} className="min-w-0 overflow-x-auto" data-testid="lp-denah" onScroll={tepi.ukur}>
      <div ref={grid} className="kn-denah" data-atur={atur ? "" : undefined}
        style={{ gridTemplateColumns: `repeat(${kolom}, minmax(${atur ? 46 : 42}px, ${atur ? "1fr" : "96px"}))`, gridTemplateRows: `repeat(${d.tinggi + (atur ? 4 : 0)}, ${TINGGI_PETAK}px)` }}>
        {d.baris.map((b) => {
          const z = pohon.find((x) => x.id === b.id), ids = z.lemari.map((r) => r.id);
          return [
            !b.kosong && <span key={`${b.id}-pagar`} className="kn-denah-pagar" aria-hidden="true" style={gaya(ids.length && seret?.ids.length > 1 ? ids : [], { gridColumn: `${b.x + 1} / ${b.x2 + 1}`, gridRow: `${b.y + 1} / ${b.y2 + 1}` })} />,
            <button key={b.id} type="button" className="kn-denah-baris" data-testid={`lp-zona-${b.id}`} aria-pressed={atur ? ids.length > 1 && ids.every((id) => atur.terpilih.includes(id)) : pilih.zona === b.id && !pilih.lemari}
              style={gaya(ids, { gridColumn: `${b.x + 1} / span ${Math.max(3, b.x2 - b.x)}`, gridRow: b.y })} title={`${b.nama}, ${formatQty(z.jumlah.roll)} roll`} onClick={() => !atur && onPilih({ zona: b.id })} {...(ids.length ? pegang(ids) : {})}>
              {b.nama || "Baris tanpa nama"}{b.kosong ? " (belum ada rak)" : ""}
            </button>,
            ...z.lemari.map((r) => {
              const o = letak[r.id];
              return (
                <button key={r.id} type="button" className="kn-denah-rak" data-testid={`lp-rak-${r.id}`} data-isi={warnaIsi(r.jumlah)} title={ketRak(r, sorot)}
                  data-cocok={sorot && r.jumlah.milik > 0 ? "" : undefined} data-redup={sorot && !r.jumlah.milik ? "" : undefined}
                  aria-pressed={atur ? atur.terpilih.includes(r.id) : pilih.lemari === r.id} aria-label={ketRak(r, sorot)}
                  style={gaya([r.id], { gridColumn: o.x + 1, gridRow: `${o.y + 1} / span 2` })} onClick={() => !atur && onPilih({ zona: z.id, lemari: r.id })} {...pegang([r.id])}>
                  <b>{namaPendek(r.nama)}</b><span className="tabular-nums">{isiRak(r, sorot)}</span>
                </button>);
            }),
          ];
        })}
        {tanda.map((t) => (
          <button key={t.id} type="button" className="kn-denah-rak kn-denah-tanda" data-testid={`lp-tanda-${t.id}`} disabled={!atur} aria-pressed={atur ? atur.terpilih.includes(t.id) : undefined}
            style={gaya([t.id], { gridColumn: `${t.x + 1} / span ${lebarTanda(t)}`, gridRow: `${t.y + 1} / span 2` })} {...pegang([t.id])}>{t.nama}</button>
        ))}
      </div>
    </div>
      {(tepi.kiri || tepi.kanan) && (
        <button type="button" className="kn-denah-petunjuk" data-testid="lp-denah-geser" onClick={() => wadah.current?.scrollBy?.({ left: (tepi.kanan ? 1 : -1) * wadah.current.clientWidth * 0.8, behavior: "smooth" })}>
          <MoveHorizontal size={14} aria-hidden="true" />{tepi.kanan ? "Masih ada rak di sebelah kanan. Geser denahnya." : "Geser kembali ke kiri"}
        </button>)}
    </div>
  );
}

const NAMA_TANDA = ["Pintu masuk barang", "Area muat truk", "Meja periksa"];
function TambahTanda({ onClose, onTambah }) {
  const [nama, setNama] = useState("");
  return (
    <FormModal open onClose={onClose} testId="lp-tanda-form" size="sm" title="Tambah tanda" subtitle="Penunjuk arah di denah, bukan tempat menaruh roll." onSubmit={() => onTambah(nama.trim())} submitLabel="Tambah" submitDisabled={!nama.trim()}>
      <div className="space-y-3 text-fs-13">
        <label className="block"><span className="field-label">Nama</span><input className="field w-full" maxLength={40} value={nama} data-testid="lp-tanda-nama" onChange={(e) => setNama(e.target.value)} /></label>
        <div className="flex flex-wrap gap-2">{NAMA_TANDA.map((n) => <Button key={n} kecil onClick={() => setNama(n)}>{n}</Button>)}</div>
      </div>
    </FormModal>
  );
}

/**
 * Menggeser rak, satu baris, atau tanda; disimpan sekali. Denah yang sedang diatur dibekukan dulu, jadi yang terlihat = yang tersimpan. Yang dikirim hanya yang
 * digeser sendiri (`denah.pasangDenah`), supaya dua Admin yang mengatur bersamaan tidak saling menghapus.
 */
export function AturDenah({ pohon, tanda: awalTanda, susunan, onSelesai }) {
  const [buka] = useState(() => ({
    tampil: Object.fromEntries(susunDenah(pohon, { tanda: awalTanda }).rak.map((o) => [o.id, { x: o.x, y: o.y }])),
    simpanan: Object.fromEntries(pohon.flatMap((z) => z.lemari.map((r) => [r.id, r.node.pos || null]))), tanda: awalTanda }));
  const awal = buka.tampil;
  const [pos, setPos] = useState(awal);
  const [tanda, setTanda] = useState(awalTanda);
  const [terpilih, setTerpilih] = useState([]);
  const [pesan, setPesan] = useState("");
  const [tambah, setTambah] = useState(false);
  const berubah = pos !== awal || tanda !== buka.tanda;
  const jaga = useRef({}); jaga.current = { berubah, sibuk: susunan.sibuk };
  useEffect(() => daftarPenjaga({ berisi: () => jaga.current.berubah, sibuk: () => jaga.current.sibuk }), []);

  const semua = useCallback(() => [...susunDenah(pohon, { pos, tanda }).rak, ...tanda.map((t) => ({ id: t.id, x: t.x, y: t.y, w: lebarTanda(t) }))], [pohon, pos, tanda]);
  const pasang = (baru) => {
    if (!baru) { setPesan("Tempat itu sudah terisi atau di luar denah."); return; }
    setPesan("");
    if (!Object.keys(baru).length) return;
    if (tanda.some((t) => baru[t.id])) setTanda((s) => s.map((t) => (baru[t.id] ? { ...t, ...baru[t.id] } : t)));
    const rak = Object.entries(baru).filter(([id]) => !tanda.some((t) => t.id === id));
    if (rak.length) setPos((s) => ({ ...s, ...Object.fromEntries(rak) }));
  };
  const simpan = async () => {
    let dilewati = [];
    const ok = await susunan.simpan((zones, isi, dasar) => {
      const h = pasangDenah(zones, dasar.tanda, buka, { pos, tanda });
      dilewati = h.dilewati;
      if (h.tanda) isi.tanda = h.tanda;
    }, { kabar: () => (dilewati.length ? `Denah tersimpan. ${dilewati.slice(0, 3).join(", ")}${dilewati.length > 3 ? `, dan ${dilewati.length - 3} rak lagi` : ""} memakai letak yang baru diatur orang lain` : "Denah tersimpan") });
    if (ok) { jaga.current.berubah = false; onSelesai(); }
  };
  const batal = async () => { if (!berubah || await tanyaBuang()) { susunan.setGalat(""); onSelesai(); } };
  const letakTanda = (nama) => {
    const bawah = Math.max(1, ...semua().map((o) => o.y + 3));
    const t = { id: uid("tanda"), nama, ...petak(0, bawah) };
    setTanda((s) => [...s, t]); setTerpilih([t.id]); setTambah(false);
  };
  const satuTanda = terpilih.length === 1 && tanda.find((t) => t.id === terpilih[0]);
  const otomatis = Object.values(pos).every((p) => p === null);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 border-b border-kn-divider bg-[var(--kn-side)] px-3.5 py-2.5" data-testid="lp-atur-bilah">
        <p className="min-w-0 flex-1 text-fs-13 text-kn-text-2" role="status">{susunan.galat || pesan || "Geser rak, nama baris, atau tanda ke tempatnya. Bisa juga dengan tombol panah."}</p>
        {terpilih.length > 1 && <Button kecil icon={RotateCw} testId="lp-atur-putar" onClick={() => pasang(putar(semua(), terpilih))}>Putar baris</Button>}
        {satuTanda && <Button kecil icon={Trash2} testId="lp-atur-hapus-tanda" onClick={() => { setTanda((s) => s.filter((t) => t.id !== satuTanda.id)); setTerpilih([]); }}>Hapus tanda</Button>}
        <Button kecil icon={Signpost} testId="lp-atur-tanda" onClick={() => setTambah(true)}>Tambah tanda</Button>
        {adaPos(pohon) && !otomatis && <Button kecil icon={RotateCcw} testId="lp-atur-otomatis" onClick={() => { setPos(Object.fromEntries(Object.keys(pos).map((id) => [id, null]))); setTerpilih([]); setPesan("Raknya kembali berurutan menurut nomornya. Simpan bila sudah cocok."); }}>Atur otomatis lagi</Button>}
        <Button kecil testId="lp-atur-batal" disabled={susunan.sibuk} onClick={batal}>Batal</Button>
        <Button kecil jenis="utama" testId="lp-atur-simpan" sibuk={susunan.sibuk} disabled={!berubah} onClick={simpan}>Simpan denah</Button>
      </div>
      <Denah pohon={pohon} tanda={tanda} pos={pos} atur={{ terpilih, onPegang: setTerpilih, onGeser: (ids, dx, dy) => pasang(geser(semua(), ids, dx, dy)) }} />
      {tambah && <TambahTanda onClose={() => setTambah(false)} onTambah={letakTanda} />}
    </>
  );
}
