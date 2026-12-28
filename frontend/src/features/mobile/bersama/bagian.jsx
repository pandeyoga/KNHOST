/**
 * bagian — potongan layar yang dipakai aplikasi HP gudang dan mutu: muat data, daftar, kartu pekerjaan, garis kemajuan, saringan,
 * subhalaman, dan tombol bawah. Bentuknya mengikuti rancangan HP Des 2026.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import EmptyState, { isForbidden } from "../../../components/EmptyState";
import EntityBadge from "../../../components/EntityBadge";
import { freshClass, useFreshIds, useLive, useLoadTurn } from "../../../hooks/useLiveList";
import { formatQty } from "../../../utils/formatters";
import { useSubpageBack } from "../../sales/mobile/subpageBack";

const barisDari = (d) => (Array.isArray(d) ? d : d?.items || d?.rolls || d?.orders || d?.tasks || []);

/**
 * Muat satu daftar/rincian dari server dan ikuti perubahannya. `url` kosong = belum dimuat.
 * → `{ data, baris, galat, memuat, muat, tersimpan, segar(id) }`; `tersimpan` = data terakhir di HP (sedang tanpa sinyal).
 */
export function useMuat(url, { params, topik = null, saring = null } = {}) {
  const [isi, setIsi] = useState({ data: null, galat: null, tersimpan: false });
  const giliran = useLoadTurn();
  const { freshIds, markFrom } = useFreshIds();
  const kunci = JSON.stringify(params || {});
  const lalu = useRef([]);
  const saringRef = useRef(saring); saringRef.current = saring;
  const muat = useCallback(async (opts) => {
    if (!url) return null;
    const turn = giliran(opts);
    try {
      const r = await axios.get(`${API}${url}`, { params: JSON.parse(kunci) });
      if (!turn.current()) return null;
      const data = saringRef.current ? saringRef.current(r.data) : r.data;
      const baris = barisDari(data);
      rememberDocEntities(baris.length ? baris : [data]);
      if (turn.quiet) markFrom(lalu.current, baris);
      lalu.current = baris;
      setIsi({ data, galat: null, tersimpan: r.headers?.["x-from-cache"] === "true" });
      return data;
    } catch (galat) {
      if (turn.current() && !turn.quiet) setIsi((x) => ({ ...x, galat }));
      return null;
    } finally { turn.end(); }
  }, [url, kunci]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setIsi((x) => ({ ...x, data: null, galat: null })); lalu.current = []; muat(); }, [muat]);
  useLive(topik || [], (o) => muat(o), { anyEntity: true });
  useEffect(() => {   // yang tampil data simpanan HP: diambil lagi begitu tersambung, supaya "Belum ada sinyal" tidak tertinggal
    if (!isi.tersimpan) return undefined;
    const lagi = () => muat({ quiet: true });
    window.addEventListener("online", lagi);
    const t = setInterval(lagi, 10000);
    return () => { window.removeEventListener("online", lagi); clearInterval(t); };
  }, [isi.tersimpan, muat]);
  return { ...isi, baris: barisDari(isi.data), memuat: Boolean(url) && !isi.data && !isi.galat, muat, segar: (id) => freshClass(freshIds, id) };
}

/** Isi layar atau keadaannya (memuat / galat / tanpa akses / kosong). */
export function Keadaan({ muat, apa, kosong, kosongAksi, jumlah, saring = false, onReset, testId, children }) {
  if (muat.galat && !muat.data) {
    return <EmptyState kind={isForbidden(muat.galat) ? "forbidden" : "error"} what={apa} error={muat.galat} onRetry={() => muat.muat()} testId={`${testId}-error`} />;
  }
  if (muat.memuat) return <EmptyState kind="loading" what={apa} testId={`${testId}-memuat`} />;
  if (jumlah === 0) {
    return saring ? <EmptyState kind="filtered" what={apa} text="" onReset={onReset} testId={`${testId}-tidak-cocok`} />
      : <EmptyState title={kosong || `Belum ada ${apa}.`} {...(kosongAksi || {})} testId={`${testId}-kosong`} />;
  }
  return (
    <>
      {muat.tersimpan && <p className="notice-bar warning" data-testid={`${testId}-tersimpan`}>Belum ada sinyal. Ini daftar terakhir yang tersimpan di HP; yang Anda kerjakan dikirim nanti.</p>}
      {children}
    </>
  );
}

/** "0 dari 240 yard" + garis kemajuan. `rinci` = kalimat kecil di kanan (mis. "3 dari 5 roll"). */
export function Kemajuan({ sudah, total, satuan = "", rinci = "", testId = "kemajuan" }) {
  const s = Number(sudah) || 0; const t = Number(total) || 0;
  const persen = t > 0 ? Math.min(100, Math.round((s / t) * 100)) : 0;
  const teks = t > 0 ? `${formatQty(s)} dari ${formatQty(t)} ${satuan}`.trim() : `${formatQty(s)} ${satuan}`.trim();
  return (
    <div data-testid={testId}>
      <p className="flex items-baseline justify-between gap-2"><span className="kn-hp-info font-semibold tabular-nums">{teks}</span>
        {rinci && <span className="kn-hp-support tabular-nums">{rinci}</span>}</p>
      {t > 0 && (
        <div className="mt-1 h-2 overflow-hidden rounded-full bg-kn-neutral-soft" role="progressbar" aria-valuenow={persen} aria-valuemin={0} aria-valuemax={100} aria-label={teks}>
          <div className={`h-full rounded-full ${persen >= 100 ? "bg-kn-success-solid" : "bg-kn-action"}`} style={{ width: `${persen}%` }} />
        </div>
      )}
    </div>
  );
}

/** Kartu satu pekerjaan. `onBuka` = seluruh kartu bisa ditekan; `aksi` = tombol di dalamnya. `namaPt` dari server, untuk PT di luar penugasan akun. */
export function KartuKerja({ judul, lencana, pt, namaPt, keterangan = [], onBuka, aksi, children, className = "", testId }) {
  const isi = (
    <>
      <span className="flex items-start justify-between gap-2"><span className="kn-hp-title min-w-0 break-words">{judul}</span>
        <span className="flex shrink-0 items-center gap-1">{lencana}{onBuka && <ChevronRight size={18} className="text-kn-text-2" aria-hidden="true" />}</span></span>
      {keterangan.filter(Boolean).map((k, i) => <span key={i} className="block kn-hp-support">{k}</span>)}
      {pt && <span className="mt-1 flex"><EntityBadge entityId={pt} entities={namaPt ? [{ id: pt, short_name: namaPt }] : undefined} /></span>}
      {children && <span className="mt-2 block">{children}</span>}
    </>
  );
  return (
    <article className={`m-card p-3 ${className}`} data-testid={testId}>
      {onBuka ? <button type="button" className="m-press block min-h-touch w-full text-left" onClick={onBuka} data-testid={testId ? `${testId}-buka` : undefined}>{isi}</button> : isi}
      {aksi && <div className="mt-3 flex flex-wrap gap-2 [&>button]:flex-1">{aksi}</div>}
    </article>
  );
}

/** Saringan atau pilihan chip: `[{ key, label, n? }]`. `label` = nama kelompoknya untuk pembaca layar. */
export function ChipSaring({ pilihan, nilai, onPilih, testId = "saring", label = "Saring daftar" }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={label} data-testid={testId}>
      {pilihan.filter(Boolean).map((p) => (
        <button key={p.key} type="button" className="kn-chip-touch min-w-touch" aria-pressed={nilai === p.key} onClick={() => onPilih(p.key)} data-testid={`${testId}-${p.key}`}>
          {p.label}{p.n !== undefined ? ` ${p.n}` : ""}</button>
      ))}
    </div>
  );
}

/** Tombol utama layar, menempel di atas tab bawah. */
export function TombolBawah({ children, testId = "tombol-bawah" }) {
  return (
    <>
      <div className="h-20" aria-hidden="true" />
      <div className="m-cta-bar flex gap-2 [&>button]:flex-1 [&>label]:flex-1" data-testid={testId}>{children}</div>
    </>
  );
}

/** Rincian di atas daftar: judulnya di kepala layar, Kembali HP menutupnya, dan daftar kembali ke tempat semula. */
let rincianTerakhir = 0;
export function Subhalaman({ judul, onTutup, children, testId }) {
  const ditutup = useRef(false);
  useSubpageBack(() => { ditutup.current = true; onTutup(); }, true, judul);
  useEffect(() => {
    const layar = document.querySelector(".m-main");
    const semula = layar?.scrollTop || 0;
    rincianTerakhir += 1;
    const ini = rincianTerakhir;
    layar?.scrollTo?.(0, 0);
    // Rincian lain langsung menggantikannya (SPK → roll): layar baru itu mulai dari atas, bukan dari tempat gulir layar sebelumnya.
    return () => { requestAnimationFrame(() => { if (ditutup.current || rincianTerakhir === ini) layar?.scrollTo?.(0, semula); }); };
  }, []);
  return <div className="space-y-3" data-testid={testId}>{children}</div>;
}

export const Judul = ({ children }) => <h2 className="m-section-title">{children}</h2>;

/** Baris "nama: nilai" di kartu rincian. */
export const Rinci = ({ isi }) => (
  <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
    {isi.filter(([, v]) => v !== "" && v !== null && v !== undefined && v !== false).map(([k, v]) => (
      <div key={k} className="contents"><dt className="kn-hp-support">{k}</dt><dd className="kn-hp-info break-words text-right">{v}</dd></div>))}
  </dl>
);

/** Nama gudang (bukan id) + daftar gudangnya. */
export function useGudang() {
  const [daftar, setDaftar] = useState([]);
  const [siap, setSiap] = useState(false);          // sudah dijawab server; sebelum itu kosong bukan berarti tidak ada gudang
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/warehouses`).then((r) => { if (hidup) setDaftar(barisDari(r.data)); }).catch(() => {}).finally(() => { if (hidup) setSiap(true); });
    return () => { hidup = false; };
  }, []);
  return { gudang: daftar, siap, nama: (id, cadangan = "") => daftar.find((g) => g.id === id)?.name || cadangan || "Gudang" };
}

export const cocokCari = (q, ...isi) => { const k = q.trim().toLowerCase(); return !k || isi.some((v) => String(v || "").toLowerCase().includes(k)); };
