/**
 * IsiAntrean — antrean yang dipilih di Meja Peran: daftar pekerjaannya (cari, saring, urut, berhalaman) dan rincian pekerjaan yang dipilih.
 *
 *  · Yang paling lama menunggu di atas (urutan server). Panjang halamannya mengikuti tinggi layar supaya daftarnya tidak digulir.
 *  · Sesudah satu pekerjaan selesai barisnya hilang dan yang berikutnya langsung terbuka. Pekerjaan yang barisnya memang tetap ada
 *    (cetak ulang, sudah diingatkan) dilewati ke baris sesudahnya. Baris yang hilang tanpa kita kerjakan = dikerjakan rekan.
 *  · Panah atas/bawah memindahkan pilihan. Enter pertama menuju tombol kerjanya, Enter kedua menekannya: tidak ada pesanan yang lepas
 *    karena satu tekan yang tidak sengaja.
 *  · Isian yang sudah diketik tidak dibuang tanpa bertanya.
 * Dipasang dengan `key` = id antrean, jadi pilihan dan saringannya milik satu antrean.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import FilterSelect from "../../../components/FilterSelect";
import HelpTip from "../../../components/HelpTip";
import KNSelect from "../../../components/KNSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { useTableFilter } from "../../../components/TableFilter";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { askConfirm } from "../../../services/confirmService";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { entityShortById } from "../../../utils/entityLabel";
import { ageClass } from "../../sales_admin/DeskQueueCard";
import { ageText, badgeLabel, queueMeta } from "../../sales_admin/workDeskApi";
import { tanggalBiasa } from "../deskText";
import { cardStateKey, readDeskState, writeDeskState } from "../deskSession";
import { kepalaNilai, kunciBaris, namaPekerjaan, nilaiAntrean, nilaiBaris, berjumlahUang, umurAntrean } from "./mejaTeks";
import PanelPekerjaan, { LencanaBaris } from "./PanelPekerjaan";
import { useTinggiWadah } from "./useUkuran";

const TINGGI_BARIS = 57;
const HP_PER_HALAMAN = 20;
const angka = (v) => Number(v) || 0;
const rk = (r) => r.row_key || r.ref_id;
const URUT = {
  tua: { label: "Tertua dulu" },
  baru: { label: "Terbaru dulu", cmp: (a, b) => angka(a.age_days) - angka(b.age_days) },
  nilai: { label: "Nilai terbesar", cmp: (a, b) => angka(b.value) - angka(a.value) },
};
/** Panah dan Enter milik isian, daftar pilihan, atau jendela yang sedang terbuka: tidak diambil meja. */
const milikIsian = (el) => !!el?.closest?.('input, textarea, select, [contenteditable="true"], [role="listbox"], [role="combobox"], [role="radiogroup"], [role="tablist"], [role="menu"]');
const adaJendela = () => !!document.querySelector('[role="dialog"], [role="alertdialog"], [data-radix-popper-content-wrapper]');

export default function IsiAntrean({
  deskKey, queue, kabar, awal, isiKerja, aksiBaris, currentUser, onAction, onOpenFull, canOpenFull, sempit, langkah, onLangkah, onKembali, kembali, testPrefix: p,
  pesanAwal,
}) {
  const rows = queue.rows || [];
  const { selectedEntity, entities } = useEntityScope();
  const simpan = cardStateKey(`${deskKey}:${queue.id}`);
  const [saved] = useState(() => (awal ? readDeskState(simpan) : {}));
  const bernilai = berjumlahUang(queue) && !queue.value_masked;   // urut menurut nilai yang disamarkan = membuka peringkatnya
  const f = useTableFilter(rows, {
    text: (r) => `${r.number || ""} ${r.title || ""} ${r.subtitle || ""} ${badgeLabel(r.badge || "")}`,
    status: (r) => r.badge || "", statusLabel: badgeLabel, sorts: bernilai ? URUT : { tua: URUT.tua, baru: URUT.baru }, initial: saved,
  });
  const [pilih, setPilih] = useState({ kunci: saved.baris || "", i: 0 });
  const [hal, setHal] = useState(1);
  const [catatan, setCatatan] = useState(pesanAwal || null);
  const [isi, setIsi] = useState(null);       // baris yang isinya sudah dimuat di panel (ditunda sebentar selama panah ditahan)
  const jaga = useRef(null);
  const wadah = useRef(null);
  const [setDaftar, tinggi] = useTinggiWadah(!sempit);
  const per = sempit ? HP_PER_HALAMAN : tinggi ? Math.max(4, Math.floor((tinggi - 39) / TINGGI_BARIS)) : 10;

  const d = f.shown;
  const semuaKe = (k) => rows.findIndex((r) => kunciBaris(r) === k);
  let i = d.findIndex((r) => kunciBaris(r) === pilih.kunci);
  // Tersaring keluar tetapi formnya sudah diisi: isinya tetap di kanan sampai orangnya sendiri yang pindah.
  const tertahan = i < 0 && semuaKe(pilih.kunci) >= 0 && jaga.current?.berisi?.();
  if (i < 0 && !tertahan && d.length) i = d[pilih.i] ? pilih.i : 0;
  const baris = tertahan ? rows[semuaKe(pilih.kunci)] : d[i] || null;
  const kunciKini = baris ? kunciBaris(baris) : "";
  // Mode "Semua PT": rincian dan simpannya dikirim atas nama PT dokumennya. Dicatat saat menggambar, sebelum form di panel mulai memuat.
  useMemo(() => { if (selectedEntity === "all" && baris?.entity_id) rememberDocEntities([{ id: baris.ref_id, entity_id: baris.entity_id }]); }, [selectedEntity, baris]);
  const halaman = Math.max(1, Math.ceil(d.length / per));
  const halKini = Math.min(hal, halaman);

  const keBaris = useCallback((r, ke, opsi = {}) => {
    if (!r) return;
    setPilih({ kunci: kunciBaris(r), i: ke, tunda: !!opsi.tunda, fokus: !!opsi.fokus });
    setHal(Math.floor(ke / per) + 1);
    if (!opsi.kabar) setCatatan(null);
  }, [per]);

  /** Meninggalkan form yang sudah diisi → tanya dulu. */
  const pindah = useCallback(async (jalan) => {
    if (jaga.current?.sibuk?.()) return;
    if (jaga.current?.berisi?.() && !(await askConfirm({ title: "Buang isian?", message: "Isian di pekerjaan ini belum disimpan.", confirmLabel: "Buang isian",
      cancelLabel: "Lanjut mengisi", danger: true, testId: "buang-isian" }))) return;
    jaga.current = null;
    jalan();
  }, []);
  const geser = (n, opsi) => { const ke = i + n; if (d[ke]) pindah(() => keBaris(d[ke], ke, opsi)); };

  // Baris yang dipilih hilang dari antrean (selesai, atau dikerjakan rekan), atau pekerjaannya selesai tetapi barisnya tetap ada.
  const nomorPilih = useRef("");
  const barusan = useRef("");   // baris yang baru saja hilang: muat ulang seketika bisa mendahului kabar simpanan kita sendiri
  useLayoutEffect(() => {
    if (kabar && kabar.kunci === barusan.current) { barusan.current = ""; setCatatan({ teks: `${kabar.teks} Ini berikutnya.` }); return; }
    if (!pilih.kunci || !rows.length) return;
    const hilang = semuaKe(pilih.kunci) < 0;
    const punyaKita = kabar?.kunci === pilih.kunci;
    if (hilang) {
      const ke = d[pilih.i] ? pilih.i : 0;
      const teks = punyaKita ? kabar.teks : `${nomorPilih.current || "Pekerjaan tadi"} sudah dikerjakan orang lain.`;
      const tersimpan = jaga.current?.sibuk?.();
      if (!punyaKita) barusan.current = pilih.kunci;
      jaga.current = null;
      setCatatan(tersimpan && !punyaKita ? null : d[ke] ? { teks: `${teks} Ini berikutnya.`, nada: punyaKita ? "success" : "info" } : { teks });
      if (d[ke]) keBaris(d[ke], ke, { kabar: true, fokus: true });
      else { f.reset(); setPilih({ kunci: "", i: 0 }); }
    } else if (punyaKita && kabar.selesai && kabar.id !== pilih.kabarId) {
      const ke = i + 1;
      jaga.current = null;
      if (i >= 0 && d[ke]) { keBaris(d[ke], ke, { kabar: true, fokus: true }); setCatatan({ teks: `${kabar.teks} Ini berikutnya.` }); }
      else { setPilih((x) => ({ ...x, kabarId: kabar.id })); setCatatan({ teks: kabar.teks }); }
    }
  }, [rows, kabar]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (baris) nomorPilih.current = baris.number || baris.title || ""; }, [baris]);

  // Pilihan pertama (atau sesudah saringan berubah) dicatat supaya baris berikutnya diketahui saat ia hilang.
  useEffect(() => {
    if (baris && !tertahan && kunciKini !== pilih.kunci) { setPilih((x) => ({ ...x, kunci: kunciKini, i: Math.max(0, i) })); setHal(Math.floor(Math.max(0, i) / per) + 1); }
  }, [kunciKini]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (i >= 0) setHal(Math.floor(i / per) + 1); }, [per]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { writeDeskState(simpan, { q: f.q, st: f.st, sort: f.sort, baris: kunciKini }); }, [simpan, f.q, f.st, f.sort, kunciKini]);
  useEffect(() => {
    if (f.st && !f.statuses.some((s) => s.key === f.st)) f.setSt("");   // status yang disaring sudah tidak ada barisnya
  }, [f.statuses]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!pilih.tunda) { setIsi(kunciKini); return undefined; }
    const t = setTimeout(() => setIsi(kunciKini), 180);
    return () => clearTimeout(t);
  }, [kunciKini, pilih.tunda]);

  // Fokus kembali ke barisnya sesudah pindah lewat papan tombol atau selesai: panah berikutnya langsung berlaku.
  useEffect(() => {
    if (!pilih.fokus || sempit) return;
    wadah.current?.querySelector("tr.row-focus")?.focus({ preventScroll: true });
  }, [pilih, sempit]);

  useEffect(() => {
    if (sempit) return undefined;
    const tekan = (e) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || adaJendela()) return;
      const panah = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
      if (panah) {
        if (milikIsian(e.target)) return;
        e.preventDefault();
        geser(panah, { fokus: true, tunda: e.repeat });
      } else if (e.key === "Enter" && !e.repeat && (e.target === document.body || e.target.closest?.("tr.rt-clickable"))) {
        const tombol = wadah.current?.querySelector("[data-kerja-utama]:not(:disabled)");
        if (tombol && e.target.closest?.("tr:not(.row-focus)") === null) { e.preventDefault(); e.stopPropagation(); tombol.focus(); }
      }
    };
    document.addEventListener("keydown", tekan, true);
    return () => document.removeEventListener("keydown", tekan, true);
  });

  const semuaPt = selectedEntity === "all";
  const { icon: Ikon } = queueMeta(queue.id);
  const kepala = kepalaNilai(queue);
  const kolom = [
    { key: "kerja", header: namaPekerjaan(queue), mobile: "title", tetap: true, headerClassName: "!px-3 min-[1400px]:!px-3.5", className: "!h-14 w-full !max-w-0 !px-3 min-[1400px]:!px-3.5",
      render: (r) => (
        <span className="block min-w-0">
          <span className="flex min-w-0 items-center gap-2">
            <span data-testid={`${p}-number-${rk(r)}`} className="shrink-0 font-bold text-kn-action">{r.number || r.title || "Rincian"}</span>
            {r.badge && <span className="min-w-0 overflow-hidden max-[1399px]:hidden max-lg:!block"><LencanaBaris badge={r.badge} testId={`${p}-badge-${rk(r)}`} /></span>}
          </span>
          <span data-testid={`${p}-title-${rk(r)}`} className="block truncate font-normal text-kn-text" title={r.number ? (r._judulUtuh || r.title) : r.subtitle}>
            {semuaPt && r.entity_id ? `${entityShortById(entities, r.entity_id, "")} · ` : ""}{tanggalBiasa(r.number ? r.title : r.subtitle)}
          </span>
        </span>
      ) },
    { key: "nilai", header: kepala, align: "right", mobile: "amount", tetap: true, headerClassName: "!px-3 min-[1400px]:!px-3.5", className: "!h-14 !px-3 min-[1400px]:!px-3.5", render: (r) => {
      const nilai = nilaiBaris(r, queue);
      return (
        <span className="block">
          {nilai && <b data-testid={`${p}-value-${rk(r)}`} className="block font-semibold text-kn-text">{nilai}</b>}
          <span data-testid={`${p}-age-${rk(r)}`} className={`block text-fs-12 ${ageClass(r)}`}>{ageText(r)}</span>
        </span>
      );
    } },
  ];
  const nilaiSemua = nilaiAntrean(queue);
  const halBaris = d.slice((halKini - 1) * per, halKini * per);
  const keHalaman = (n) => pindah(() => { setHal(n); if (!sempit) keBaris(d[(n - 1) * per], (n - 1) * per); });

  const kerja = baris && (sempit ? langkah === 2 : true) && (() => {
    const a = aksiBaris(baris, queue);
    const jalan = isi === kunciKini;
    return (
      <PanelPekerjaan row={baris} queue={queue} ke={Math.max(0, i) + 1} dari={d.length} onGeser={(n) => geser(n)} kabar={catatan}
        form={a.berhak && a.mati ? null : jalan ? isiKerja?.(baris, queue) : <span />} rapat={a.rapat} aksi={a.utama} lain={a.lain} berhak={a.berhak}
        onBukaPenuh={onOpenFull && (!canOpenFull || canOpenFull(baris, queue)) ? () => onOpenFull(baris, queue) : null} labelPenuh={baris._openFullLabel}
        jagaRef={jaga} currentUser={currentUser} onAction={onAction} onOpenFull={onOpenFull} hp={sempit} onKembali={sempit && kembali ? onKembali : undefined} testPrefix={p} />
    );
  })();

  return (
    <section ref={wadah} data-testid={`${p}-isi`} data-antrean={queue.id} aria-label={queue.label}
      className="section-card flex min-h-0 min-w-0 flex-col max-lg:!overflow-visible">
      {!(sempit && langkah === 2) && (
        <>
          <div className="section-head min-h-12 shrink-0 !py-1.5 max-sm:flex-wrap max-sm:!gap-y-1">
            <h2 className="flex min-w-0 items-center gap-2">
              {sempit && kembali && <button type="button" className="icon-button btn-sm" aria-label="Kembali ke daftar antrean" data-testid={`${p}-kembali`} onClick={onKembali}><ArrowLeft size={16} aria-hidden="true" /></button>}
              <Ikon size={16} className="shrink-0 text-kn-action" aria-hidden="true" />
              <span className="min-w-0">{queue.label}</span>
              <span className="tab-badge shrink-0" data-testid={`${p}-isi-jumlah`}>{queue.count}</span>
              {queue.hint && <HelpTip text={queue.hint} testId={`${p}-hint-${queue.id}`} label={`Tentang antrean ${queue.label}`} />}
            </h2>
            <p className="flex shrink-0 items-baseline gap-3 text-fs-12 text-kn-text-2">
              {nilaiSemua && <b className="text-fs-16 font-bold tabular-nums text-kn-text" title={queue.value_label || "Nilai"} data-testid={`${p}-isi-nilai`}>{nilaiSemua}</b>}
              <span className="tabular-nums">tertua {umurAntrean(queue)}</span>
            </p>
          </div>
          <div className="kn-toolbar shrink-0 !bg-[var(--kn-surface)] sm:!flex-nowrap" data-testid={`${p}-saring`}>
            <SearchInput testId={`${p}-search-${queue.id}`} value={f.q} onChange={(v) => { f.setQ(v); setHal(1); }} placeholder="Cari nomor atau nama" className="lg:!max-w-[340px]" />
            {f.statuses.length > 1 && (
              <FilterSelect testId={`${p}-q-${queue.id}-status`} ariaLabel="Saring status" value={f.st} onChange={(v) => { f.setSt(v || ""); setHal(1); }}
                options={[{ key: "", label: "Semua status", count: rows.length }, ...f.statuses.map((s) => ({ key: s.key, label: s.label, count: s.n }))]} />
            )}
            <KNSelect data-testid={`${p}-q-${queue.id}-sort`} aria-label="Urutan" className="field !w-auto" value={f.sort} onValueChange={(v) => { f.setSort(v); setHal(1); }}
              options={Object.entries(f.sorts).map(([k, v]) => ({ value: k, label: v.label }))} />
          </div>
        </>
      )}
      <div className={sempit ? "min-w-0" : "grid min-h-0 flex-1 gap-0 grid-cols-[minmax(0,5fr)_minmax(0,7fr)] min-[1560px]:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]"}>
        {!(sempit && langkah === 2) && (
          <div className="flex min-h-0 min-w-0 flex-col">
            <div ref={setDaftar} className="min-h-0 flex-1 overflow-y-auto" data-testid={`${p}-list-${queue.id}`}>
              <ResponsiveTable testId={`${p}-tabel`} mode="table" what="pekerjaan" columns={kolom} rows={halBaris} rowKey={kunciBaris} rowTestId={(r) => `${p}-row-${rk(r)}`}
                rowClassName={(r) => (!sempit && kunciBaris(r) === kunciKini ? "row-focus" : "")} halaman={false} footer={<span hidden />} aksiKosong={false}
                filtered={f.active} onReset={() => { f.reset(); setHal(1); }} className="!rounded-none !border-0"
                onRowClick={(r) => pindah(() => { keBaris(r, d.indexOf(r)); onLangkah(2); })} />
            </div>
            <div className="rt-foot shrink-0 [&_.kn-pager-tools]:flex-nowrap [&_.kn-pager]:flex-nowrap" data-testid={`${p}-foot-${queue.id}`}>
              <PaginationBar page={halKini} pageSize={per} total={d.length} hasMore={halKini < halaman} onPrev={() => keHalaman(halKini - 1)} onNext={() => keHalaman(halKini + 1)}
                testId={`${p}-pager-${queue.id}`} label="" />
            </div>
          </div>
        )}
        {kerja}
      </div>
    </section>
  );
}
