/**
 * Grafik — SATU perangkat grafik aplikasi (U-18, pemilik 27 Des: "komponen untuk visualisasi data masih sangat basic").
 *
 * Dulu 15 berkas menggambar sendiri dengan recharts: garis bantu putus-putus, kotak tooltip, ukuran huruf, dan warna berbeda.
 * Layar kini hanya memberi angka dan nama; rupa, tooltip, keterangan, tabel, dan keadaan kosong datang dari sini.
 *
 *   <Grafik data={bulan} x="label" seri={[
 *     { key: "revenue", nama: "Pendapatan", warna: WARNA_UANG.masuk, ringkas: "jumlah" },
 *     { key: "net_income", nama: "Laba bersih", jenis: "garis", warna: WARNA_UANG.hasil }]} />
 *
 *  · `jenis` seri: "batang" (bawaan) · "garis" · "luas" (garis berisi tipis, untuk satu tren). `putus` = garis pembanding.
 *  · `bentuk`: "tegak" (waktu) · "datar" (nama panjang; tinggi mengikuti jumlah baris).
 *  · `ringkas` seri: "jumlah" | "akhir" → angkanya tampil di keterangan, jadi grafik terbaca tanpa menyentuhnya.
 *  · `warnaButir(row)` = warna per batang (untung/rugi, umur). `nilaiDiUjung` = angka di ujung batang (satu seri).
 *  · `onKlik(row)` = titik/batang bisa dibuka. `isiTip(row)` = isi tooltip khusus.
 *  · `rentang` [bawah, atas] + `titik` = sumbu tetap (nilai 0–100); `batas` { nilai, nama } = garis target putus-putus;
 *    `semuaTitik` = tiap nilai bertitik dan bulan kosong disambung. `ket` seri = teks pengganti angka di keterangan.
 *  · "Lihat tabel" selalu ada (`tabel={false}` bila tabel yang sama sudah tampil di bawahnya).
 * Nominal tersamar ("••••") tidak digambar sebagai nol: tampil keterangannya. Penjaga: `verify_ui_satu_bentuk.py`.
 */
import { useId, useMemo, useState } from "react";
import {
  Area, Bar, CartesianGrid, Cell, ComposedChart, LabelList, Line, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip,
  XAxis, YAxis,
} from "recharts";
import { BarChart3, Table2 } from "lucide-react";
import Button from "./Button";
import ResponsiveTable from "./ResponsiveTable";
import useIsMobile from "../hooks/useIsMobile";
import { formatCompactIDR, formatCurrency, formatPct, isMasked, sumMoney } from "../utils/formatters";
import { GARIS_BANTU, warnaSeri } from "../utils/warnaGrafik";

const HURUF = { fontSize: 12, fill: "var(--kn-text-2)" };
const DASAR = { stroke: "var(--kn-seri-pembanding)" };
const angka = (v) => (v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? null : Number(v));
const tenang = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

/** Kotak keterangan saat menunjuk satu titik: judul, lalu warna · nama · angka per seri. */
export function KotakTip({ active, payload, seri, format, judul, isi }) {
  const row = payload?.[0]?.payload;
  if (!active || !row) return null;
  return (
    <div className="kn-grafik-tip" role="status">
      {isi ? isi(row) : (<>
        <b className="block">{judul(row)}</b>
        {seri.filter((s) => angka(row[s.key]) !== null).map((s) => (
          <span key={s.key} className="kn-grafik-tip-baris">
            <i style={{ background: s.warna }} aria-hidden="true" /><span>{s.nama}</span><b>{format(row[s.key], s)}</b>
          </span>
        ))}
      </>)}
    </div>
  );
}

/** Keterangan seri di atas grafik; dengan `ringkas` ikut membawa angkanya. */
function Keterangan({ data, seri, format, testId }) {
  const nilai = (s) => {
    if (s.ringkas === "jumlah") return sumMoney(data.map((r) => r[s.key]));
    const isi = data.map((r) => r[s.key]).filter((v) => angka(v) !== null);
    return isi.length ? isi[isi.length - 1] : null;
  };
  return (
    <ul className="kn-grafik-ket" data-testid={testId}>
      {seri.map((s) => (
        <li key={s.key}>
          <i className={s.jenis === "garis" || s.jenis === "luas" ? "garis" : ""} data-putus={s.putus ? "ya" : undefined}
            style={{ "--w": s.warna }} aria-hidden="true" />
          <span>{s.nama}</span>
          {(s.ket || s.ringkas) && <b>{s.ket || format(nilai(s), s)}</b>}
        </li>
      ))}
    </ul>
  );
}

export function GrafikKosong({ teks, tinggi = 180, testId }) {
  return <div className="kn-grafik-kosong" style={{ minHeight: tinggi }} data-testid={testId}><p>{teks}</p></div>;
}

export default function Grafik({
  data, x = "label", seri: seriMasuk, bentuk = "tegak", tinggi = 260, format = formatCurrency, sumbu = formatCompactIDR,
  judulTip, isiTip, warnaButir, tumpuk = false, nilaiDiUjung = false, onKlik, tabel = true, judulKolom = "Keterangan",
  kosong = "Belum ada angka pada rentang ini.", label = "Grafik", lebarNama = 120, sumbuBulat = false, kanan, namaX, rentang, titik,
  batas, semuaTitik = false, testId = "grafik",
}) {
  const [lihatTabel, setLihatTabel] = useState(false);
  const [lebar, setLebar] = useState(0);
  const hp = useIsMobile(640);
  const id = useId().replace(/:/g, "");
  const seri = useMemo(() => seriMasuk.map((s, i) => ({ jenis: "batang", ...s, warna: s.warna || warnaSeri(i),
    putus: s.putus ?? (i > 5 && s.jenis === "garis") })), [seriMasuk]);
  const asal = useMemo(() => (Array.isArray(data) ? data : []), [data]);
  const tersamar = asal.some((r) => seri.some((s) => isMasked(r[s.key])));
  const rows = useMemo(() => asal.map((r, i) => ({ ...r, _i: i, ...Object.fromEntries(seri.map((s) => [s.key, angka(r[s.key])])) })), [asal, seri]);
  const adaAngka = rows.some((r) => seri.some((s) => r[s.key]));
  const datar = bentuk === "datar";
  const nama = namaX || ((r) => String(r?.[x] ?? ""));
  const judul = judulTip || nama;
  const negatif = rows.some((r) => seri.some((s) => r[s.key] < 0));
  const satuBatang = seri.length === 1 && seri[0].jenis === "batang";
  const ujung = nilaiDiUjung && satuBatang;
  const gerak = { isAnimationActive: !tenang(), animationDuration: 450, animationEasing: "ease-out" };

  if (tersamar) return <GrafikKosong testId={`${testId}-tersamar`} teks="Nominal grafik ini tersembunyi untuk akun Anda." />;
  if (!adaAngka) return <GrafikKosong testId={`${testId}-kosong`} teks={kosong} />;

  // Sumbu nama memakai nomor baris, jadi dua baris bernama sama tidak bertumpuk; nama berisi titik aman sebagai kunci.
  const sumbuNama = { dataKey: "_i", type: "category", tick: HURUF, tickLine: false, axisLine: DASAR, tickFormatter: (i) => nama(rows[i]) };
  const kunci = (s) => (s.key.includes(".") ? (r) => r[s.key] : s.key);
  const sumbuNilai = { tick: HURUF, tickLine: false, axisLine: false, tickFormatter: (v) => sumbu(v), allowDecimals: !sumbuBulat,
    domain: rentang, ticks: titik };
  const klik = onKlik ? (e) => {
    const i = Number(e?.activeTooltipIndex ?? e?.activeIndex);
    if (Number.isInteger(i) && rows[i]) onKlik(asal[i], i);
  } : undefined;
  // Seri yang semuanya nol tidak mengambil tempat di antara batang lain (namanya tetap ada di keterangan).
  const berisi = seri.filter((s) => s.jenis === "batang" && rows.some((r) => r[s.key]));
  const batang = berisi.length ? berisi : seri.filter((s) => s.jenis === "batang");
  // Tebal batang dihitung dari lebar grafik supaya batang sepasang selalu berdampingan, juga saat titiknya sedikit.
  const sejajar = tumpuk ? 1 : Math.max(1, batang.length);
  const tebal = datar ? 14 : lebar ? Math.max(3, Math.min(26, Math.floor(((lebar - 70) / rows.length) * 0.72 / sejajar) - 2)) : undefined;
  const t = datar ? Math.max(120, rows.length * (sejajar * 17 + 20) + (ujung ? 8 : 32)) : (hp ? Math.min(tinggi, 220) : tinggi);
  const lain = seri.filter((s) => s.jenis !== "batang");   // garis digambar di atas batang
  const akhir = (s) => rows.reduce((n, r, i) => (r[s.key] === null ? n : i), -1);

  return (
    <figure className="kn-grafik" data-testid={testId} aria-label={`${label}. Angkanya ada di tabel.`}>
      {(seri.length > 1 || seri.some((s) => s.ringkas || s.ket) || tabel || kanan) && (
        <div className="kn-grafik-kepala">
          {(seri.length > 1 || seri.some((s) => s.ringkas || s.ket)) && <Keterangan data={asal} seri={seri} format={format} testId={`${testId}-keterangan`} />}
          <span className="kn-grafik-aksi">
            {kanan}
            {tabel && <Button jenis="teks" kecil icon={lihatTabel ? BarChart3 : Table2} testId={`${testId}-tabel`}
              onClick={() => setLihatTabel(!lihatTabel)}>{lihatTabel ? "Lihat grafik" : "Lihat tabel"}</Button>}
          </span>
        </div>
      )}
      {lihatTabel ? (
        <ResponsiveTable testId={`${testId}-isi-tabel`} rows={rows} rowKey="_i"
          columns={[{ key: x, header: judulKolom, mobile: "title", render: (r) => judul(r) },
            ...seri.map((s, i) => ({ key: s.key, header: s.nama, align: "right", mobile: i ? "field" : "amount",
              render: (r) => (angka(r[s.key]) === null ? "–" : format(r[s.key], s)) }))]} />
      ) : (
        <ResponsiveContainer width="100%" height={t} onResize={(w) => setLebar(w)}>
          <ComposedChart data={rows} layout={datar ? "vertical" : "horizontal"} barGap={2} barCategoryGap="24%"
            margin={{ top: ujung && !datar ? 20 : 8, right: datar ? (ujung ? 64 : 16) : 12, left: 0, bottom: 0 }}
            onClick={klik} style={onKlik ? { cursor: "pointer" } : undefined}>
            <defs>
              {seri.filter((s) => s.jenis === "luas").map((s) => (
                <linearGradient key={s.key} id={`${id}-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={s.warna} stopOpacity={0.24} /><stop offset="100%" stopColor={s.warna} stopOpacity={0.02} />
                </linearGradient>
              ))}
            </defs>
            {!(ujung && datar) && <CartesianGrid stroke={GARIS_BANTU} vertical={datar} horizontal={!datar} />}
            {datar ? (<>
              {/* Angka minus ditulis di kiri batangnya: beri tempat supaya tidak menimpa nama baris. */}
              <XAxis type="number" {...sumbuNilai} hide={ujung} padding={{ left: ujung && negatif ? 64 : 0 }} />
              <YAxis {...sumbuNama} axisLine={negatif ? false : DASAR} width={hp ? Math.min(lebarNama, 96) : lebarNama} interval={0} />
            </>) : (<>
              <XAxis {...sumbuNama} axisLine={negatif ? false : DASAR} interval="equidistantPreserveStart" minTickGap={hp ? 24 : 14} />
              <YAxis {...sumbuNilai} hide={ujung} width={hp ? 48 : 58} />
            </>)}
            <Tooltip cursor={batang.length ? { fill: "var(--kn-side)" } : { stroke: "var(--kn-text-2)", strokeWidth: 1 }}
              content={<KotakTip seri={seri} format={format} judul={judul} isi={isiTip} />} />
            {negatif && (datar ? <ReferenceLine x={0} {...DASAR} /> : <ReferenceLine y={0} {...DASAR} />)}
            {batas && <ReferenceLine y={batas.nilai} stroke="var(--kn-text-2)" strokeWidth={1.5} strokeDasharray="6 4"
              label={{ value: `${batas.nama} ${format(batas.nilai)}`, position: "insideTopRight", fontSize: 12, fill: "var(--kn-text-2)" }} />}
            {batang.map((s, i) => (
              <Bar key={s.key} dataKey={kunci(s)} name={s.nama} fill={s.warna} barSize={tebal} maxBarSize={28} stackId={tumpuk ? "t" : undefined}
                radius={tumpuk && i < batang.length - 1 ? 0 : (datar ? [0, 4, 4, 0] : [4, 4, 0, 0])}
                stroke={tumpuk ? "var(--kn-surface)" : undefined} strokeWidth={tumpuk ? 1 : undefined} {...gerak}>
                {warnaButir && rows.map((r, n) => <Cell key={r._i} fill={warnaButir(asal[n], n)} />)}
                {ujung && <LabelList dataKey={kunci(s)} position={datar ? "right" : "top"} formatter={(v) => sumbu(v)}
                  style={{ fontSize: 12, fontWeight: 700, fill: "var(--kn-text)" }} />}
              </Bar>
            ))}
            {lain.map((s) => {
              const titikAkhir = akhir(s);
              const bulatan = (p) => ((semuaTitik ? angka(rows[p.index]?.[s.key]) !== null : p.index === titikAkhir && !s.putus)
                ? <circle key={p.index} cx={p.cx} cy={p.cy} r={4} fill={s.warna} stroke="var(--kn-surface)" strokeWidth={2} />
                : <g key={p.index} />);
              const umum = { dataKey: kunci(s), connectNulls: semuaTitik, name: s.nama, type: "linear", stroke: s.warna, strokeWidth: 2, dot: bulatan,
                strokeLinecap: "round", strokeLinejoin: "round", strokeDasharray: s.putus ? "5 4" : undefined,
                activeDot: { r: 5, fill: s.warna, stroke: "var(--kn-surface)", strokeWidth: 2 }, ...gerak };
              return s.jenis === "luas"
                ? <Area key={s.key} {...umum} fill={`url(#${id}-${s.key})`} fillOpacity={1} />
                : <Line key={s.key} {...umum} />;
            })}
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </figure>
  );
}

/** Porsi satu keseluruhan (≤ 6 bagian): cincin dengan daftar nama, angka, dan persennya di samping. */
export function GrafikPorsi({ data, x = "label", y = "value", format = formatCurrency, testId = "grafik-porsi", label = "Porsi" }) {
  const rows = (data || []).map((r, i) => ({ nama: String(r[x] ?? ""), nilai: angka(r[y]) || 0, warna: r.warna || warnaSeri(i) }));
  const total = rows.reduce((n, r) => n + r.nilai, 0);
  if ((data || []).some((r) => isMasked(r[y]))) return <GrafikKosong testId={`${testId}-tersamar`} teks="Nominal grafik ini tersembunyi untuk akun Anda." />;
  if (!(total > 0)) return <GrafikKosong testId={`${testId}-kosong`} teks="Belum ada angka pada rentang ini." />;
  return (
    <figure className="kn-grafik kn-grafik-porsi" data-testid={testId} aria-label={label}>
      <ResponsiveContainer width={180} height={180}>
        <PieChart>
          <Pie data={rows} dataKey="nilai" nameKey="nama" innerRadius={54} outerRadius={84} paddingAngle={2} stroke="none" isAnimationActive={!tenang()}
            animationDuration={450}>{rows.map((r) => <Cell key={r.nama} fill={r.warna} />)}</Pie>
          <Tooltip content={<KotakTip seri={[{ key: "nilai", nama: "Nilai", warna: "var(--kn-seri-1)" }]} format={format} judul={(r) => r.nama} />} />
        </PieChart>
      </ResponsiveContainer>
      <ul>{rows.map((r) => (
        <li key={r.nama}><i style={{ background: r.warna }} aria-hidden="true" /><span>{r.nama}</span><b>{format(r.nilai)}</b><em>{formatPct((r.nilai / total) * 100, 1)}</em></li>
      ))}</ul>
    </figure>
  );
}
