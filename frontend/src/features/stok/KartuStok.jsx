/**
 * KartuStok (STOK-1) — tujuh kartu stok: empat yang ada di gudang, tiga yang belum sampai. Tekan satu kartu = menyaring daftar di bawahnya; tekan lagi =
 * semua. Di bawahnya satu kalimat untuk roll yang ada tetapi belum bisa dipakai, dan jumlahnya, supaya bisa dicocokkan dengan hitungan di rak.
 */
import { AlertTriangle, Truck, Warehouse } from "lucide-react";
import Button from "../../components/Button";
import MetricRow from "../../components/MetricRow";
import { formatQty } from "../../utils/formatters";
import { banyakPanjang, banyakRoll, jumlahDiGudang, KARTU, sisaStok } from "./kartuStok";

function Kelompok({ judul, ikon: Ikon, children }) {
  return (
    <section className="min-w-0">
      <h2 className="mb-1.5 flex items-center gap-1.5 text-fs-13 font-semibold text-kn-text-2"><Ikon size={15} aria-hidden="true" />{judul}</h2>
      {children}
    </section>
  );
}

/** `data` = { kartu, sisa, di_gudang } dari server; null = sedang dihitung. */
export default function KartuStok({ data, satuan = "", aktif = "", onPilih, onSisa, testId = "kartu-stok" }) {
  const isi = (luar) => KARTU.filter((k) => Boolean(k.luar) === luar).map((k) => {
    const x = data?.kartu?.[k.key];
    return {
      label: k.label, testId: `${testId}-${k.key}`, active: aktif === k.key, onClick: onPilih && (() => onPilih(aktif === k.key ? "" : k.key)),
      value: !data ? "…" : banyakRoll(x) || banyakPanjang(x, satuan), hint: !data ? "Menghitung" : (banyakRoll(x) && banyakPanjang(x, satuan)) || k.arti,
    };
  });
  const sisa = sisaStok(data?.sisa, satuan);
  return (
    <div data-testid={testId}>
      <div className="grid gap-4 xl:grid-cols-[4fr_3fr]">
        <Kelompok ikon={Warehouse} judul={data ? `Ada di gudang, ${formatQty(data.di_gudang?.rolls || 0)} roll` : "Ada di gudang"}><MetricRow testId={`${testId}-gudang`} items={isi(false)} /></Kelompok>
        <Kelompok ikon={Truck} judul="Belum di gudang"><MetricRow testId={`${testId}-luar`} items={isi(true)} /></Kelompok>
      </div>
      {data && (sisa.rolls > 0 || sisa.tanpaRoll) && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-fs-13 text-kn-text-2" data-testid={`${testId}-sisa`}>
          <span className="flex min-w-0 flex-wrap items-center gap-x-1.5">
            <AlertTriangle size={15} className="shrink-0 text-kn-warning-text" aria-hidden="true" />
            {sisa.rolls > 0 && <span>{formatQty(sisa.rolls)} roll lagi ada di gudang tetapi belum bisa dipakai: {sisa.teks}.</span>}
            {sisa.tanpaRoll && <span>{sisa.tanpaRoll}, rollnya belum dipilih.</span>}
            {sisa.rolls > 0 && onSisa && <Button jenis="teks" kecil onClick={onSisa} testId={`${testId}-lihat-sisa`}>Lihat rollnya</Button>}
          </span>
          {sisa.rolls > 0 && <span className="tabular-nums" data-testid={`${testId}-jumlah`}>{jumlahDiGudang(data)}</span>}
        </div>
      )}
    </div>
  );
}
