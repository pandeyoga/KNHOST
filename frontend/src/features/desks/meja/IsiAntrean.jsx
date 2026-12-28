/**
 * IsiAntrean — antrean yang dipilih di Meja Peran: daftar pekerjaannya (cari, saring, urut, berhalaman) dan rincian pekerjaan yang dipilih.
 *
 *  · Yang paling lama menunggu di atas (urutan server). Panjang halamannya mengikuti tinggi layar supaya daftarnya tidak digulir.
 *  · Pekerjaan yang dipilih hanya berpindah karena orangnya: ia memilih yang lain, atau simpanannya sendiri baru berhasil (`proses` dari
 *    `useMeja`, dipakai SEKALI). Muat ulang karena sebab lain tidak memindahkan apa pun dan tidak menyentuh isiannya. Bila barisnya hilang
 *    karena sebab lain, rinciannya tetap di layar dengan tombol mati, ditulis apa adanya, dan orangnya sendiri yang menekan Lanjut.
 *  · Sejak simpanan berhasil sampai data barunya tiba, form pekerjaan itu dilepas (satu tempat untuk semua form). Pekerjaan yang masih tersisa
 *    dibuka ulang dari awal: data baru, isian kosong.
 *  · Panah atas/bawah memindahkan pilihan. Enter pertama menuju tombol kerjanya, Enter kedua menekannya: tidak ada pesanan yang lepas
 *    karena satu tekan yang tidak sengaja.
 *  · Isian yang sudah diketik tidak dibuang tanpa bertanya (`utils/penjagaIsian`).
 * Dipasang dengan `key` = id antrean, jadi pilihan dan saringannya milik satu antrean.
 */
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import FilterSelect from "../../../components/FilterSelect";
import HelpTip from "../../../components/HelpTip";
import KNSelect from "../../../components/KNSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { useTableFilter } from "../../../components/TableFilter";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { entityShortById } from "../../../utils/entityLabel";
import { adaIsian, tinggalkan } from "../../../utils/penjagaIsian";
import { ageClass } from "../../sales_admin/DeskQueueCard";
import { ageText, badgeLabel, queueMeta } from "../../sales_admin/workDeskApi";
import { tanggalBiasa } from "../deskText";
import { cardStateKey, readDeskState, writeDeskState } from "../deskSession";
import { kepalaNilai, kunciBaris, namaPekerjaan, nilaiAntrean, nilaiBaris, berjumlahUang, umurAntrean } from "./mejaTeks";
import PanelPekerjaan, { LencanaBaris } from "./PanelPekerjaan";
import { useTinggiWadah } from "./useUkuran";

/** Nomor yang sudah memuat kode PT ("KSC/SJ-00043"): PT-nya tidak ditulis lagi di barisnya. */
const BERNOMOR_PT = /^[A-Z]{2,8}\//;

const TINGGI_BARIS = 57;
const HP_PER_HALAMAN = 20;
const angka = (v) => Number(v) || 0;
const rk = (r) => r.row_key || r.ref_id;
const URUT = {
  tua: { label: "Tertua dulu" },
  baru: { label: "Terbaru dulu", cmp: (a, b) => angka(a.age_days) - angka(b.age_days) },
  nilai: { label: "Nilai terbesar", cmp: (a, b) => angka(b.value) - angka(a.value) },
};
const HILANG = { teks: "Pekerjaan ini sudah tidak ada di antrean.", nada: "info" };
/** Panah dan Enter milik isian, daftar pilihan, atau jendela yang sedang terbuka: tidak diambil meja. */
// `role=tablist` ditulis tanpa kutip: berkas ini hanya mengenali bilah tab (panah kiri-kanan miliknya), tidak menggambarnya (INV-UI-14).
const milikIsian = (el) => !!el?.closest?.('input, textarea, select, [contenteditable="true"], [role="listbox"], [role="combobox"], [role="radiogroup"], [role=tablist], [role="menu"]');
const adaJendela = () => !!document.querySelector('[role="dialog"], [role="alertdialog"], [data-radix-popper-content-wrapper]');

export default function IsiAntrean({
  deskKey, pt = "all", queue, proses, onPakai, onHabis, awal, isiKerja, aksiBaris, currentUser, onAction, onOpenFull, canOpenFull, sempit, langkah, onLangkah, onKembali, kembali,
  testPrefix: p, pesanAwal,
}) {
  const rows = queue.rows || [];
  const { selectedEntity, entities } = useEntityScope();
  const simpan = cardStateKey(`${deskKey}:${queue.id}`);
  const [saved] = useState(() => { const x = awal ? readDeskState(simpan) : {}; return x.pt === pt ? x : {}; });
  const bernilai = berjumlahUang(queue) && !queue.value_masked;   // urut menurut nilai yang disamarkan = membuka peringkatnya
  const f = useTableFilter(rows, {
    text: (r) => `${r.number || ""} ${r.title || ""} ${r.subtitle || ""} ${r.order_number || ""} ${badgeLabel(r.badge || "")}`,
    status: (r) => r.badge || "", statusLabel: badgeLabel, sorts: bernilai ? URUT : { tua: URUT.tua, baru: URUT.baru }, initial: saved,
  });
  const d = f.shown;
  const semuaKe = (k) => rows.findIndex((r) => kunciBaris(r) === k);
  // Pekerjaan yang dibuka terakhir kali sudah tidak ada (mis. diselesaikan di layar penuh): mulai dari yang kini ada di tempatnya.
  const [pilih, setPilih] = useState(() => {
    const ke = saved.baris && semuaKe(saved.baris) < 0 && d[saved.i] ? saved.i : Math.max(0, d.findIndex((r) => kunciBaris(r) === saved.baris));
    return { kunci: d[ke] ? kunciBaris(d[ke]) : "", i: ke, versi: 0, jeda: !!pesanAwal };
  });
  const [catatan, setCatatan] = useState(() => pesanAwal || (saved.baris && saved.nomor && semuaKe(saved.baris) < 0 && d.length
    ? { teks: `${saved.nomor} sudah tidak ada di antrean. Ini berikutnya.`, nada: "info" } : null));
  const [isi, setIsi] = useState(null);       // baris yang isinya sudah dimuat di panel (ditunda sebentar selama panah ditahan)
  const [setDaftar, tinggi] = useTinggiWadah(!sempit);
  const wadah = useRef(null);
  const per = sempit ? HP_PER_HALAMAN : tinggi ? Math.max(4, Math.floor((tinggi - 39) / TINGGI_BARIS)) : 10;
  const [hal, setHal] = useState(() => Math.floor(pilih.i / 10) + 1);

  const i = d.findIndex((r) => kunciBaris(r) === pilih.kunci);
  const iR = pilih.kunci ? semuaKe(pilih.kunci) : -1;
  const terlihat = useRef(null);              // isi terakhir baris yang dipilih, untuk saat ia hilang dari antrean
  if (iR >= 0) terlihat.current = { kunci: pilih.kunci, row: rows[iR] };
  const beku = iR < 0 && pilih.kunci && terlihat.current?.kunci === pilih.kunci ? terlihat.current.row : null;
  const baris = iR >= 0 ? rows[iR] : beku;
  const kunciKini = baris ? pilih.kunci : "";
  const terkunci = !!proses && !!baris && proses.antrean === queue.id && proses.kunci === pilih.kunci;   // tersimpan, data barunya belum tiba
  const hilang = !!beku && !terkunci;
  const bukaan = `${kunciKini}|${pilih.versi}`;
  // Mode "Semua PT", dan gudang yang berisi barang PT lain: rincian dan simpannya dikirim atas nama PT dokumennya. Dicatat saat menggambar, sebelum form di panel mulai memuat.
  useMemo(() => { if (baris?.entity_id && baris.entity_id !== selectedEntity) rememberDocEntities([{ id: baris.ref_id, entity_id: baris.entity_id }]); }, [selectedEntity, baris]);
  const halaman = Math.max(1, Math.ceil(d.length / per));
  const halKini = Math.min(hal, halaman);

  const keBaris = (r, ke, opsi = {}) => {
    setPilih((x) => ({ kunci: r ? kunciBaris(r) : "", i: Math.max(0, ke), versi: x.versi + 1, tunda: !!opsi.tunda, fokus: !!opsi.fokus, jeda: !!opsi.jeda }));
    setHal(Math.floor(Math.max(0, ke) / per) + 1);
    setCatatan(opsi.kabar || null);
  };
  /** Pindah atas kehendak orangnya. Baris yang sudah hilang: berikutnya = yang kini di tempatnya. */
  const tujuan = (n) => (hilang ? (n > 0 ? Math.min(pilih.i, d.length - 1) : pilih.i - 1) : i >= 0 ? i + n : n > 0 && d.length ? 0 : -1);
  const geser = (n, opsi) => { const ke = tujuan(n); if (d[ke] && !(ke === i)) tinggalkan(() => keBaris(d[ke], ke, opsi)); };
  /** Baris yang hilang ditinggalkan: berikutnya di antrean ini, atau antrean berikutnya bila sudah habis. */
  const lanjut = () => tinggalkan(() => {
    const ke = tujuan(1);
    if (d[ke]) keBaris(d[ke], ke, { fokus: true, jeda: true });   // tombolnya di titik yang sama dengan "Lanjut"
    else if (rows.length) { f.reset(); keBaris(rows[0], 0, { fokus: true, jeda: true }); }
    else onHabis("", false);
  });

  // Simpanan orang ini berhasil DAN antrean terbarunya sudah tiba: satu-satunya perpindahan sendiri, dan hanya sekali.
  useLayoutEffect(() => {
    if (proses?.tahap !== "siap") return;
    onPakai(proses.id);
    if (!terkunci) { setCatatan({ teks: proses.teks }); return; }   // orangnya sudah pindah ke pekerjaan lain selama menunggu: cukup dikabari
    const berikut = (r, ke) => keBaris(r, ke, { fokus: true, jeda: true, kabar: { teks: `${proses.teks} Ini berikutnya.` } });
    if (iR >= 0) {
      if (!proses.tetap && i >= 0 && d[i + 1]) berikut(d[i + 1], i + 1);
      else keBaris(rows[iR], Math.max(0, i), { jeda: true, kabar: { teks: (proses.tetap && proses.teksTetap) || proses.teks } });   // masih tersisa: dibuka ulang dari awal
      return;
    }
    const ke = d[pilih.i] ? pilih.i : 0;
    if (d[ke]) berikut(d[ke], ke);
    else if (rows.length) { f.reset(); berikut(rows[0], 0); }
    else onHabis(proses.teks, true);
  }, [proses]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Orangnya mengubah pencarian atau saringan: pekerjaan yang tersaring keluar diganti yang pertama, kecuali isiannya sudah diketik.
  const saringanLama = useRef(`${f.q}|${f.st}`);
  useEffect(() => {
    const kini = `${f.q}|${f.st}`;
    if (saringanLama.current === kini) return;
    saringanLama.current = kini;
    if (i >= 0) { setHal(Math.floor(i / per) + 1); return; }
    if (!hilang && !terkunci && !adaIsian()) keBaris(d[0] || null, 0);
  }, [f.q, f.st]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Belum ada yang dipilih (antrean baru berisi, atau saringan tadinya kosong).
  useEffect(() => { if (!baris && d.length) keBaris(d[0], 0, { kabar: catatan }); }, [!baris && d.length]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Letak barisnya bisa bergeser saat rekan mengerjakan yang di atasnya; dicatat supaya "berikutnya" tetap benar bila ia hilang.
  useEffect(() => { if (i >= 0 && i !== pilih.i) setPilih((x) => ({ ...x, i })); }, [i]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (i >= 0) setHal(Math.floor(i / per) + 1); }, [per]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { writeDeskState(simpan, { q: f.q, st: f.st, sort: f.sort, baris: kunciKini, i: pilih.i, nomor: baris?.number || "", pt }); },
    [simpan, f.q, f.st, f.sort, kunciKini, pilih.i, baris?.number, pt]);
  useEffect(() => {
    if (f.st && !f.statuses.some((s) => s.key === f.st)) { saringanLama.current = `${f.q}|`; f.setSt(""); }   // status yang disaring sudah tidak ada barisnya
  }, [f.statuses]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!pilih.tunda) { setIsi(bukaan); return undefined; }
    const t = setTimeout(() => setIsi(bukaan), 180);
    return () => clearTimeout(t);
  }, [bukaan, pilih.tunda]);

  // Fokus kembali ke barisnya sesudah pindah lewat papan tombol atau selesai: panah berikutnya langsung berlaku.
  useEffect(() => {
    if (!pilih.fokus || sempit) return;
    wadah.current?.querySelector("tr.row-focus")?.focus({ preventScroll: true });
  }, [pilih.kunci, pilih.versi, pilih.fokus, sempit]);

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

  const semuaPt = selectedEntity === "all" || rows.some((r) => r.entity_id && r.entity_id !== selectedEntity);   // satu gudang bisa berisi barang beberapa PT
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
            {semuaPt && r.entity_id && !BERNOMOR_PT.test(r.number || "") ? `${entityShortById(entities, r.entity_id, "")} · ` : ""}{tanggalBiasa(r.number ? r.title : r.subtitle)}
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
  const keHalaman = (n) => { if (sempit) setHal(n); else tinggalkan(() => keBaris(d[(n - 1) * per], (n - 1) * per)); };

  const kerja = baris && (sempit ? langkah === 2 : true) && (() => {
    const a = aksiBaris(baris, queue);
    const form = terkunci || (a.berhak && a.mati) ? null : isi === bukaan ? isiKerja?.(baris, queue) : <span />;
    return (
      <PanelPekerjaan row={baris} queue={queue} kunci={bukaan} jeda={!!pilih.jeda} urutan={i >= 0 ? `${i + 1} dari ${d.length}` : ""} bisaMundur={!!d[tujuan(-1)]} bisaMaju={hilang || !!d[tujuan(1)]}
        onGeser={(n) => (hilang && n > 0 ? lanjut() : geser(n))} kabar={hilang ? HILANG : catatan} hilang={hilang} terkunci={terkunci ? proses.teks : ""}
        form={form && <Fragment key={bukaan}>{form}</Fragment>} rapat={a.rapat} aksi={a.utama} lain={a.lain} berhak={a.berhak}
        onBukaPenuh={onOpenFull && (!canOpenFull || canOpenFull(baris, queue)) ? () => tinggalkan(() => onOpenFull(baris, queue)) : null} labelPenuh={baris._openFullLabel}
        currentUser={currentUser} onAction={onAction} onOpenFull={onOpenFull} hp={sempit} onKembali={sempit && kembali ? onKembali : undefined} testPrefix={p} />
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
              <ResponsiveTable testId={`${p}-tabel`} mode="table" kolomPemilik={false} what="pekerjaan" columns={kolom} rows={halBaris} rowKey={kunciBaris} rowTestId={(r) => `${p}-row-${rk(r)}`}
                rowClassName={(r) => (!sempit && kunciBaris(r) === kunciKini ? "row-focus" : "")} halaman={false} footer={<span hidden />} aksiKosong={false}
                filtered={f.active} onReset={() => { f.reset(); setHal(1); }} className="!rounded-none !border-0"
                onRowClick={(r) => { if (kunciBaris(r) === kunciKini) { setPilih((x) => (x.jeda ? { ...x, jeda: false } : x)); onLangkah(2); } else tinggalkan(() => { keBaris(r, d.indexOf(r)); onLangkah(2); }); }} />
            </div>
            <div className="rt-foot shrink-0 [&_.kn-pager-tools]:flex-nowrap [&_.kn-pager]:flex-nowrap" data-testid={`${p}-foot-${queue.id}`}>
              <PaginationBar page={halKini} pageSize={per} total={d.length} hasMore={halKini < halaman} onPrev={() => keHalaman(halKini - 1)} onNext={() => keHalaman(halKini + 1)}
                testId={`${p}-pager-${queue.id}`} label="" />
            </div>
            {/* PP-05 (PG-354) — server mengirim yang tertua lebih dulu; jumlah di judul tetap jumlah seluruh antrean. */}
            {queue.count > rows.length && <p className="shrink-0 border-t border-kn-divider px-3 py-1.5 text-fs-12 text-kn-text-2" data-testid={`${p}-sisa-${queue.id}`}>
              Menampilkan {rows.length} pekerjaan tertua dari {queue.count}. Sisanya muncul begitu yang ini selesai.</p>}
          </div>
        )}
        {kerja}
      </div>
    </section>
  );
}
