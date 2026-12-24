/**
 * GrafikPenjualan — satu garis periode ini + garis pembanding abu putus-putus, satu sumbu. Klik titik = pesanan tanggal
 * itu. "Lihat tabel" menampilkan angka yang sama sebagai tabel (juga untuk pembaca layar).
 */
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarChart3, Table2 } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import useIsMobile from "../../../hooks/useIsMobile";
import { formatCompactIDR, formatQty } from "../../../utils/formatters";
import Perubahan from "./Perubahan";
import { BUTIR, UKURAN, angka, kueri, useAmbil } from "./penjualanApi";

const GARIS = "var(--kn-action)";
const GARIS_BANDING = "var(--kn-text-2)";
const pctDari = (a, b) => (b ? ((a - b) / Math.abs(b)) * 100 : null);

function Keterangan({ d }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-12 text-kn-text-2" data-testid="penjualan-grafik-keterangan">
      <span className="inline-flex items-center gap-1.5">
        <svg width="20" height="4" aria-hidden="true"><line x1="0" x2="20" y1="2" y2="2" stroke={GARIS} strokeWidth="2" /></svg>
        {d.label} {d.periode.teks}
      </span>
      {d.pembanding && (
        <span className="inline-flex items-center gap-1.5">
          <svg width="20" height="4" aria-hidden="true"><line x1="0" x2="20" y1="2" y2="2" stroke={GARIS_BANDING} strokeWidth="2" strokeDasharray="5 4" /></svg>
          Pembanding {d.pembanding.teks}
        </span>
      )}
    </div>
  );
}

export function IsiTooltip({ active, payload, d }) {
  const t = active && payload?.[0]?.payload;
  if (!t) return null;
  const baris = (nilai, label, putus) => (
    <p className="flex items-center gap-2">
      <svg width="14" height="4" aria-hidden="true"><line x1="0" x2="14" y1="2" y2="2" stroke={putus ? GARIS_BANDING : GARIS} strokeWidth="2" strokeDasharray={putus ? "4 3" : undefined} /></svg>
      <b className="text-kn-text">{nilai === null || nilai === undefined ? "–" : angka(nilai, d.satuan)}</b>
      <span className="text-kn-text-2">{label}</span>
    </p>
  );
  return (
    <div className="rounded-lg border border-kn-divider bg-white px-3 py-2 text-fs-12 shadow-md" data-testid="penjualan-grafik-tooltip">
      {baris(t.kini, t.label_panjang, false)}
      {d.pembanding && t.label_banding ? baris(t.dulu, t.label_banding, true) : null}
      {d.pembanding && t.kini !== null && t.dulu ? <p className="mt-1"><Perubahan pct={pctDari(t.kini, t.dulu)} /></p> : null}
    </div>
  );
}

export default function GrafikPenjualan({ saringan, ukuran, onUkuran, butir, onButir, nominalTampil, onBukaTanggal }) {
  const [tabel, setTabel] = useState(false);
  const hp = useIsMobile();
  const pakai = nominalTampil ? ukuran : "jumlah_pesanan";
  const { data: d, loading, error, muatUlang } = useAmbil(`tren?${kueri(saringan, { ukuran: pakai, butir })}`);
  const [kv, kb] = d?.satuan === "rupiah" ? ["nilai", "banding"] : ["angka", "angka_banding"];
  const titik = (d?.titik || []).map((t) => ({ ...t, kini: t[kv] ?? null, dulu: t[kb] ?? null }));
  const akhir = titik.reduce((n, t, i) => (t.kini === null ? n : i), -1);
  const bukaTitik = (i) => { const t = titik[i]; if (t?.dari && t.kini !== null) onBukaTanggal(t, d.ukuran === "terkirim" ? "terkirim" : "pesanan"); };
  const kosong = d && !titik.some((t) => t.kini || t.dulu);

  return (
    <section className="flex flex-col gap-2" aria-label="Grafik penjualan" data-testid="penjualan-grafik">
      <div className="flex flex-wrap items-center gap-2">
        <FilterSelect ariaLabel="Angka pada grafik" testId="penjualan-ukuran" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={pakai} onChange={onUkuran}
          options={UKURAN.filter((u) => nominalTampil || u.key === "jumlah_pesanan")} />
        <FilterSelect ariaLabel="Jarak titik grafik" testId="penjualan-butir" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={butir} onChange={onButir}
          options={[{ key: "", label: d && !butir ? `Otomatis (${BUTIR[d.butir].toLowerCase()})` : "Otomatis" },
            ...Object.entries(BUTIR).map(([key, label]) => ({ key, label, disabled: d ? !d.butir_bisa.includes(key) : false }))]} />
        <Button jenis="teks" icon={tabel ? BarChart3 : Table2} onClick={() => setTabel(!tabel)} testId="penjualan-grafik-tabel">
          {tabel ? "Lihat grafik" : "Lihat tabel"}
        </Button>
      </div>
      {error && <ErrorNotice message={error} onRetry={muatUlang} />}
      {!d && loading && <div className="h-[220px] animate-pulse rounded-lg bg-kn-neutral-soft" aria-label="Memuat grafik" />}
      {d && (
        <div className={loading ? "opacity-60 transition-opacity" : ""} aria-busy={loading}>
          <Keterangan d={d} />
          {tabel ? (
            <ResponsiveTable testId="penjualan-tren" rows={titik.filter((t) => t.dari)} rowKey="i" empty="Belum ada penjualan."
              onRowClick={(t) => bukaTitik(t.i)}
              columns={[
                { key: "label_panjang", header: "Tanggal", mobile: "title" },
                { key: "kini", header: d.label, align: "right", mobile: "amount", render: (t) => (t.kini === null ? "–" : angka(t.kini, d.satuan)) },
                ...(d.pembanding ? [
                  { key: "label_banding", header: "Tanggal pembanding", mobile: "field" },
                  { key: "dulu", header: "Pembanding", align: "right", render: (t) => (t.dulu === null ? "–" : angka(t.dulu, d.satuan)) },
                ] : []),
              ]} />
          ) : kosong ? (
            <p className="py-16 text-center text-fs-13 text-kn-text-2" data-testid="penjualan-grafik-kosong">Belum ada penjualan pada tanggal dan saringan ini.</p>
          ) : (
            <figure className="m-0 mt-1" aria-label={`Grafik ${d.label} ${d.periode.teks}. Angkanya ada di "Lihat tabel".`}>
              <ResponsiveContainer width="100%" height={hp ? 210 : 260}>
                <LineChart data={titik} margin={{ top: 8, right: 12, left: 0, bottom: 0 }} style={{ cursor: "pointer" }}
                  onClick={(e) => { if (e && e.activeTooltipIndex !== undefined) bukaTitik(Number(e.activeTooltipIndex)); }}>
                  <CartesianGrid vertical={false} stroke="var(--kn-divider)" />
                  <XAxis dataKey="i" tick={{ fontSize: 12, fill: "var(--kn-text-2)" }} tickLine={false} axisLine={{ stroke: "var(--kn-divider)" }}
                    minTickGap={hp ? 28 : 20} tickFormatter={(i) => titik[i]?.label || ""} />
                  <YAxis tick={{ fontSize: 12, fill: "var(--kn-text-2)" }} tickLine={false} axisLine={false} width={hp ? 50 : 62}
                    allowDecimals={d.satuan === "rupiah"} tickFormatter={(v) => (d.satuan === "rupiah" ? formatCompactIDR(v) : formatQty(v))} />
                  <Tooltip content={<IsiTooltip d={d} />} cursor={{ stroke: "var(--kn-text-2)", strokeWidth: 1 }} />
                  {d.pembanding && <Line dataKey="dulu" type="linear" stroke={GARIS_BANDING} strokeWidth={2} strokeDasharray="5 4" dot={false}
                    activeDot={{ r: 4, fill: GARIS_BANDING, stroke: "var(--kn-surface)", strokeWidth: 2 }} isAnimationActive={false} />}
                  <Line dataKey="kini" type="linear" stroke={GARIS} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" isAnimationActive={false}
                    activeDot={{ r: 5, fill: GARIS, stroke: "var(--kn-surface)", strokeWidth: 2 }}
                    dot={(p) => (p.index === akhir
                      ? <circle key={p.index} cx={p.cx} cy={p.cy} r={4} fill={GARIS} stroke="var(--kn-surface)" strokeWidth={2} />
                      : <g key={p.index} />)} />
                </LineChart>
              </ResponsiveContainer>
            </figure>
          )}
        </div>
      )}
    </section>
  );
}
