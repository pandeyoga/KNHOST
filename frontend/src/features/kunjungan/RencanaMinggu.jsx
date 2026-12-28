/**
 * RencanaMinggu — tab "Minggu ini": pencapaian target, kunjungan yang sedang berjalan, lalu rencana per hari. Klik satu rencana
 * = ubah / pindah hari / hapus; klik kunjungan yang selesai = rinciannya. Rencana sales lain (cakupan tim) hanya disusun, tidak
 * dimulai dari sini.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowDown, ArrowUp, CalendarPlus, ChevronLeft, ChevronRight, MapPin } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import MetricRow from "../../components/MetricRow";
import StatusBadge from "../../components/StatusBadge";
import ListToolbar from "../../components/ListToolbar";
import useDomainEnums from "../../hooks/useDomainEnums";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { offlinePost } from "../../utils/offlineQueue";
import { VisitOutcomePill } from "../hr/VisitResultFields";
import KunjunganBerjalan from "./KunjunganBerjalan";
import MulaiKunjungan from "./MulaiKunjungan";
import { RencanaTambah, RencanaUbah } from "./RencanaForm";
import { ambilMinggu, ambilSaya, geserHari, hariIni, jam, lama, lokasiSekarang, namaHari, namaMinggu, seninDari, tujuhHari, urutkanRencana } from "./kunjunganApi";
import { formatDecimal } from "../../utils/formatters";

const ANTRE = "Sinyal terputus. Kunjungan tersimpan di HP dan terkirim sendiri saat sinyal kembali.";

export function PilihMinggu({ week, onUbah, testId }) {
  const kini = seninDari(hariIni());
  return (
    <div className="flex items-center gap-1" data-testid={testId}>
      <IconButton icon={ChevronLeft} label="Minggu sebelumnya" onClick={() => onUbah(geserHari(week, -7))} testId={`${testId}-mundur`} />
      <span className="min-w-[130px] text-center text-fs-13 font-semibold">{namaMinggu(week)}</span>
      <IconButton icon={ChevronRight} label="Minggu berikutnya" onClick={() => onUbah(geserHari(week, 7))} testId={`${testId}-maju`} />
      {week !== kini && <Button jenis="teks" onClick={() => onUbah(kini)} testId={`${testId}-kini`}>Minggu ini</Button>}
    </div>
  );
}

export const targetHint = (d) => (d.target > 0 ? `Target ${d.target} seminggu, tercapai ${formatDecimal(d.percent ?? 0)}%` : "Target belum diatur");

function BarisRencana({ r, kunjungan, bolehMulai, urut, onMulai, onBuka, onGeser, awalan }) {
  const { labelOf } = useDomainEnums();
  const lewat = r.date < hariIni() && !kunjungan;
  const rinci = [r.city, r.purpose && labelOf("visit_purpose", r.purpose), r.note || r.reason].filter(Boolean).join(" · ");
  return (
    <li className="flex min-h-[52px] items-center gap-2 py-1.5" data-testid={`${awalan}-rencana-${r.id}`}>
      <span className="w-5 shrink-0 text-right text-fs-13 tabular-nums text-kn-text-2">{r.urutan}</span>
      <button type="button" className="kn-row-button flex-1" onClick={onBuka} data-testid={`${awalan}-rencana-buka-${r.id}`}>
        <span className="block text-fs-14 font-semibold">{r.customer_name}</span>
        {rinci && <span className="block text-fs-12 text-kn-text-2">{rinci}</span>}
        {kunjungan && <RingkasKunjungan v={kunjungan} />}
      </button>
      {lewat && <StatusBadge tone="warning" label="Terlewat" />}
      {!kunjungan && urut.banyak > 1 && (
        <span className="flex shrink-0">
          <IconButton icon={ArrowUp} label={`Naikkan ${r.customer_name}`} disabled={urut.ke === 0} onClick={() => onGeser(-1)} testId={`${awalan}-naik-${r.id}`} />
          <IconButton icon={ArrowDown} label={`Turunkan ${r.customer_name}`} disabled={urut.ke === urut.banyak - 1} onClick={() => onGeser(1)} testId={`${awalan}-turun-${r.id}`} />
        </span>
      )}
      {!kunjungan && bolehMulai && r.date === hariIni() && <Button onClick={onMulai} testId={`${awalan}-mulai-${r.id}`}>Mulai</Button>}
    </li>
  );
}

function RingkasKunjungan({ v }) {
  return (
    <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-fs-12 text-kn-text-2">
      {v.status === "done" ? <><VisitOutcomePill visit={v} /> {jam(v.check_in?.ts)}, {lama(v.duration_min)}</> : <StatusBadge tone="info" label="Sedang berjalan" />}
      {v.check_in?.far && <StatusBadge tone="warning" label="Jauh dari toko" />}
    </span>
  );
}

export default function RencanaMinggu({ sales, week, onWeek, entityId, bolehTulis = true, penyelia = false, hp, awalan, onBuka, versi, pilihSales = null }) {
  const [d, setD] = useState(null);
  const [me, setMe] = useState(null);
  const [galat, setGalat] = useState("");
  const [pesan, setPesan] = useState(null);      // hasil tindakan kunjungan; isian & layar tetap tampil
  const [mulai, setMulai] = useState(null);      // null | {} | {rencana}
  const [form, setForm] = useState(null);        // null | {tambah: tanggal} | {ubah: rencana}
  const [sibuk, setSibuk] = useState(false);
  const sendiri = !sales?.id;
  const salesId = sales?.id || "";

  const muat = useCallback(async () => {
    const [m, s] = await Promise.allSettled([ambilMinggu(week, salesId), sendiri ? ambilSaya() : Promise.resolve(null)]);
    if (s.status === "fulfilled") setMe(s.value);
    if (m.status === "fulfilled") setD(m.value || {});
    const e = m.status === "rejected" ? m.reason : s.status === "rejected" ? s.reason : null;
    const tanpaKaryawan = m.status === "fulfilled" && e?.response?.status === 404;
    if (tanpaKaryawan && penyelia) setGalat("");      // penyelia yang tidak berkunjung sendiri: cukup tanpa tombol mulai
    else setGalat(!e ? "" : tanpaKaryawan ? "Akun Anda belum terhubung ke data karyawan, jadi kunjungan belum bisa dimulai. Minta admin SDM menghubungkannya."
      : apiErrorText(e, "Kunjungan gagal dimuat."));
  }, [week, salesId, sendiri, penyelia]);
  useEffect(() => { muat(); }, [muat, versi]);

  const kirim = async (url, isi, label, gagal, berhasil, sesudah) => {
    setSibuk(true); setPesan(null);
    try {
      const r = await offlinePost(url, isi, { label });
      sesudah(r.queued);
      setPesan({ ok: true, teks: r.queued ? ANTRE : berhasil });
      if (!r.queued) await muat();
    } catch (e) { setPesan({ ok: false, teks: apiErrorText(e, gagal) }); }
    finally { setSibuk(false); }
  };
  const masuk = (isi) => kirim(`${API}/hr/visits/check-in`, isi, `Masuk ${isi.customer_name}`, "Kunjungan belum dimulai.", `Kunjungan ke ${isi.customer_name} dimulai.`, (antre) => {
    setMulai(null);
    // Peta posisi petugas (SDM) memakai titik yang sama; hanya dari komputer, seperti sebelumnya.
    if (!hp && !antre && isi.lat != null) axios.post(`${API}/hr/field-tracks`, { lat: isi.lat, lon: isi.lon, accuracy: isi.accuracy || 0 }).catch(() => {});
  });
  const keluar = async (v, isi) => {
    setSibuk(true);
    const lokasi = await lokasiSekarang(4000);
    await kirim(`${API}/hr/visits/${v.id}/check-out`, { ...isi, ...lokasi }, `Selesai ${v.customer_name || ""}`, "Kunjungan belum diselesaikan.",
      `Kunjungan ke ${v.customer_name || "toko"} selesai dan hasilnya tercatat.`, (antre) => { if (antre) setMe((m) => ({ ...m, ongoing: null })); });
  };
  const geser = async (rows, i, arah) => {
    const ids = rows.map((r) => r.id);
    [ids[i], ids[i + arah]] = [ids[i + arah], ids[i]];
    setPesan(null);
    try { await urutkanRencana({ date: rows[i].date, ids, ...(salesId ? { sales_id: salesId } : {}) }); }
    catch (e) { setPesan({ ok: false, teks: apiErrorText(e, "Urutan belum tersimpan.") }); }
    muat();
  };

  const hi = hariIni();
  const rows = d?.rows || [];
  const visits = d?.visits || [];
  const dariRencana = new Map(visits.filter((v) => v.plan_id).map((v) => [v.plan_id, v]));
  const berjalan = sendiri ? me?.ongoing : null;
  const berpesanan = visits.filter((v) => v.status === "done" && (v.outcome === "order" || v.linked_so_id)).length;
  const hari = tujuhHari(week).map((t) => ({ t, rows: rows.filter((r) => r.date === t), luar: visits.filter((v) => v.date === t && !rows.some((r) => r.id === v.plan_id)) }))
    .filter((h, i) => i < 6 || h.t === hi || h.rows.length || h.luar.length);     // Minggu hanya bila ada isinya
  const bisaMulai = sendiri && me && !berjalan;
  return (
    <>
      <div className="space-y-3">
        <ErrorNotice message={galat} onRetry={muat} testId={`${awalan}s-error`} />
        {pesan && <div className={`notice-bar ${pesan.ok ? "success" : "danger"}`} role="status" data-testid={`${awalan}s-msg`}>{pesan.teks}</div>}
        <ListToolbar className="!mb-0" actions={(
          <>
            {bolehTulis && geserHari(week, 6) >= hi && <Button icon={CalendarPlus} onClick={() => setForm({ tambah: week > hi ? week : hi })} testId={`${awalan}-tambah`}>Tambah rencana</Button>}
            {bisaMulai && <Button jenis="utama" icon={MapPin} onClick={() => { setPesan(null); setMulai({}); }} testId={`${awalan}-mulai`}>Mulai kunjungan</Button>}
          </>
        )}>
          {pilihSales}
          <PilihMinggu week={week} onUbah={onWeek} testId={`${awalan}-minggu`} />
        </ListToolbar>
        {berjalan && <KunjunganBerjalan visit={berjalan} touch={hp} sibuk={sibuk} onSelesai={keluar} awalan={awalan}
          onUbah={(v) => setMe((m) => ({ ...m, ongoing: v }))} onPesan={(teks) => { setPesan({ ok: true, teks }); muat(); }} />}
        {d && (
          <MetricRow testId={`${awalan}-angka`} items={[
            { label: "Kunjungan selesai", value: d.done ?? 0, hint: targetHint(d) },
            { label: "Direncanakan", value: rows.length, hint: `${rows.filter((r) => r.status === "selesai").length} sudah dikunjungi` },
            { label: "Berbuah pesanan", value: berpesanan },
          ]} />
        )}
        {!d && !galat && <p className="py-6 text-center text-fs-13 text-kn-text-2">Memuat rencana…</p>}
        {d && (
          <Kotak tepi kelasIsi="divide-y divide-kn-divider px-3 sm:px-4" testId={`${awalan}-hari`}>
            {hari.map((h) => (
              <section key={h.t} className="py-2" data-testid={`${awalan}-hari-${h.t}`}>
                <div className="flex min-h-[36px] items-center justify-between gap-2">
                  <h3 className={`text-fs-13 font-semibold ${h.t === hi ? "text-kn-action" : ""}`}>{namaHari(h.t)}{h.t === hi ? " (hari ini)" : ""}</h3>
                  {!h.rows.length && !h.luar.length && <span className="text-fs-12 text-kn-text-2">Belum ada rencana</span>}
                </div>
                <ol>
                  {h.rows.map((r, i) => (
                    <BarisRencana key={r.id} r={r} kunjungan={dariRencana.get(r.id)} awalan={awalan} bolehMulai={bisaMulai} urut={{ ke: i, banyak: bolehTulis ? h.rows.length : 0 }}
                      onMulai={() => { setPesan(null); setMulai({ rencana: r }); }} onGeser={(arah) => geser(h.rows, i, arah)}
                      onBuka={() => { const v = dariRencana.get(r.id); if (v) onBuka(v.id); else if (bolehTulis && r.status === "rencana") setForm({ ubah: r }); }} />
                  ))}
                  {h.luar.map((v) => (
                    <li key={v.id} className="flex min-h-[52px] items-center gap-2 py-1.5">
                      <span className="w-5 shrink-0" />
                      <button type="button" className="kn-row-button flex-1" onClick={() => onBuka(v.id)} data-testid={`${awalan}-luar-${v.id}`}>
                        <span className="block text-fs-14 font-semibold">{v.customer_name}</span>
                        <span className="block text-fs-12 text-kn-text-2">Di luar rencana</span>
                        <RingkasKunjungan v={v} />
                      </button>
                    </li>
                  ))}
                </ol>
              </section>
            ))}
          </Kotak>
        )}
      </div>
      {mulai && <MulaiKunjungan rencana={mulai.rencana} entityId={entityId} sibuk={sibuk} galat={pesan && !pesan.ok ? pesan.teks : ""} onClose={() => { setMulai(null); setPesan(null); }} onMulai={masuk} />}
      {form?.tambah && <RencanaTambah tanggal={form.tambah} salesId={salesId} salesName={sales?.name} entityId={entityId} onClose={() => setForm(null)}
        onSaved={(n, tgl) => { setForm(null); setPesan({ ok: true, teks: `${n} kunjungan ditambahkan ke ${namaHari(tgl)}.` }); if (seninDari(tgl) !== week) onWeek(seninDari(tgl)); else muat(); }} />}
      {form?.ubah && <RencanaUbah rencana={form.ubah} onClose={() => setForm(null)} onSaved={(teks) => { setForm(null); setPesan({ ok: true, teks }); muat(); }} />}
    </>
  );
}
