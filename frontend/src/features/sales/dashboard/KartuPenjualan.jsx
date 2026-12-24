/** KartuPenjualan — enam angka utama; tiap kartu bisa diklik dan membuka daftar atau rincian pembentuknya. */
import MetricRow from "../../../components/MetricRow";
import { formatQty } from "../../../utils/formatters";
import Perubahan from "./Perubahan";
import { angkaPendek, rupiah } from "./penjualanApi";

const URUT = ["pesanan", "terkirim", "jumlah_pesanan", "rata_rata", "pelanggan_aktif"];

export default function KartuPenjualan({ data, onBuka, onBelah }) {
  const banding = Boolean(data.pembanding);
  const klik = {
    pesanan: () => onBuka("pesanan"), jumlah_pesanan: () => onBuka("pesanan"), rata_rata: () => onBuka("pesanan"),
    terkirim: () => onBuka("terkirim"), pelanggan_aktif: () => onBelah("pelanggan"),
  };
  const butir = URUT.map((k) => {
    const c = data.kartu[k];
    const uang = c.satuan === "rupiah";
    const [kini, dulu, pct] = uang ? [c.nilai, c.banding, c.pct] : [c.angka, c.angka_banding, c.angka_naik_pct];
    const tampil = !(uang && !data.nominal_tampil);
    return {
      label: c.label, value: uang ? rupiah(tampil ? kini : undefined) : formatQty(kini), onClick: klik[k], testId: `penjualan-kartu-${k}`,
      hint: banding && tampil
        ? <><Perubahan pct={pct} kini={kini} dulu={dulu} />{Number(dulu) ? <> dari {angkaPendek(dulu, c.satuan)}</> : null}</>
        : null,
    };
  });
  const b = data.kartu.barang_terlaris;
  butir.push({
    label: "Barang terlaris", value: b ? <span className="block truncate" title={b.nama}>{b.nama}</span> : "Belum ada",
    testId: "penjualan-kartu-barang_terlaris", onClick: () => onBelah("barang"),
    hint: b ? `${data.nominal_tampil ? angkaPendek(b.nilai, "rupiah") : `${formatQty(b.jumlah_pesanan)} pesanan`}, ${formatQty(b.qty)} ${b.satuan_qty}` : null,
  });
  return <MetricRow testId="penjualan-kartu" items={butir} />;
}
