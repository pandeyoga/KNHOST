/**
 * GrafikPenjualan — satu garis periode ini + garis pembanding abu putus-putus, satu sumbu. Klik titik = pesanan tanggal
 * itu. "Lihat tabel" menampilkan angka yang sama sebagai tabel (juga untuk pembaca layar).
 */
import { useState } from "react";
import { BarChart3, Table2 } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import Grafik from "../../../components/Grafik";
import { Kotak } from "../../../components/Kotak";
import { WARNA_UANG } from "../../../utils/warnaGrafik";
import { formatCompactIDR, formatQty } from "../../../utils/formatters";
import Perubahan from "./Perubahan";
import { BUTIR, UKURAN, angka, kueri, useAmbil } from "./penjualanApi";

const pctDari = (a, b) => (b ? ((a - b) / Math.abs(b)) * 100 : null);

/** Isi kotak saat menunjuk satu tanggal: periode ini, pembanding, lalu selisihnya. */
export function IsiTooltip({ t, d }) {
  const baris = (nilai, label, warna) => (
    <span className="kn-grafik-tip-baris"><i style={{ background: warna }} aria-hidden="true" /><span>{label}</span>
      <b>{nilai === null || nilai === undefined ? "–" : angka(nilai, d.satuan)}</b></span>
  );
  return (
    <div data-testid="penjualan-grafik-tooltip">
      {baris(t.kini, t.label_panjang, WARNA_UANG.masuk)}
      {d.pembanding && t.label_banding ? baris(t.dulu, t.label_banding, WARNA_UANG.pembanding) : null}
      {d.pembanding && t.kini !== null && t.dulu ? <p className="m-0 mt-1"><Perubahan pct={pctDari(t.kini, t.dulu)} /></p> : null}
    </div>
  );
}

export default function GrafikPenjualan({ saringan, ukuran, onUkuran, butir, onButir, nominalTampil, onBukaTanggal }) {
  const [tabel, setTabel] = useState(false);
  const pakai = nominalTampil ? ukuran : "jumlah_pesanan";
  const { data: d, loading, error, muatUlang } = useAmbil(`tren?${kueri(saringan, { ukuran: pakai, butir })}`);
  const [kv, kb] = d?.satuan === "rupiah" ? ["nilai", "banding"] : ["angka", "angka_banding"];
  const titik = (d?.titik || []).map((t) => ({ ...t, kini: t[kv] ?? null, dulu: t[kb] ?? null }));
  const bukaTitik = (i) => { const t = titik[i]; if (t?.dari && t.kini !== null) onBukaTanggal(t, d.ukuran === "terkirim" ? "terkirim" : "pesanan"); };
  const kosong = d && !titik.some((t) => t.kini || t.dulu);

  return (
    <Kotak judul="Grafik penjualan" testId="penjualan-grafik" kelasIsi="flex flex-col gap-2" kanan={(
      <div className="flex min-w-0 flex-wrap items-center gap-2 max-sm:w-full">
        <FilterSelect ariaLabel="Angka pada grafik" testId="penjualan-ukuran" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={pakai} onChange={onUkuran}
          options={UKURAN.filter((u) => nominalTampil || u.key === "jumlah_pesanan")} />
        <FilterSelect ariaLabel="Jarak titik grafik" testId="penjualan-butir" className="max-sm:!w-[calc(50%-4px)] max-sm:!min-w-0" value={butir} onChange={onButir}
          options={[{ key: "", label: d && !butir ? `Otomatis (${BUTIR[d.butir].toLowerCase()})` : "Otomatis" },
            ...Object.entries(BUTIR).map(([key, label]) => ({ key, label, disabled: d ? !d.butir_bisa.includes(key) : false }))]} />
        <Button jenis="teks" icon={tabel ? BarChart3 : Table2} onClick={() => setTabel(!tabel)} testId="penjualan-grafik-tabel">
          {tabel ? "Lihat grafik" : "Lihat tabel"}
        </Button>
      </div>
    )}>
      {error && <ErrorNotice message={error} onRetry={muatUlang} />}
      {!d && loading && <div className="h-[220px] animate-pulse rounded-lg bg-kn-neutral-soft" aria-label="Memuat grafik" />}
      {d && (
        <div className={loading ? "opacity-60 transition-opacity" : ""} aria-busy={loading}>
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
            <Grafik testId="penjualan-grafik-isi" label={`Grafik ${d.label} ${d.periode.teks}`} data={titik} x="label" tinggi={260} tabel={false}
              sumbuBulat={d.satuan !== "rupiah"} format={(v) => angka(v, d.satuan)} onKlik={(t) => bukaTitik(t.i)}
              sumbu={(v) => (d.satuan === "rupiah" ? formatCompactIDR(v) : formatQty(v))} isiTip={(t) => <IsiTooltip t={t} d={d} />}
              seri={[{ key: "kini", nama: `${d.label} ${d.periode.teks}`, jenis: d.pembanding ? "garis" : "luas", warna: WARNA_UANG.masuk },
                ...(d.pembanding ? [{ key: "dulu", nama: `Pembanding ${d.pembanding.teks}`, jenis: "garis", putus: true, warna: WARNA_UANG.pembanding }] : [])]} />
          )}
        </div>
      )}
    </Kotak>
  );
}
