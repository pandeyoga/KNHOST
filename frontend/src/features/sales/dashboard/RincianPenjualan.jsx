/** RincianPenjualan — penjualan dibelah menurut pelanggan, barang, kota, sales, …; klik baris = pesanan pembentuknya. */
import { useState } from "react";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { formatPct, formatQty } from "../../../utils/formatters";
import Perubahan from "./Perubahan";
import { BELAH, kueri, rupiah, unduhDaftar, useAmbil, useTunda } from "./penjualanApi";

const URUT = [
  { key: "-pesanan", label: "Pesanan terbesar", uang: true }, { key: "-terkirim", label: "Terkirim terbesar", uang: true },
  { key: "-jumlah_pesanan", label: "Pesanan terbanyak" }, { key: "-pct", label: "Paling naik", uang: true, banding: true },
  { key: "pct", label: "Paling turun", uang: true, banding: true }, { key: "nama", label: "Nama A–Z" },
];

/** Halaman yang kembali ke 1 begitu saringan, belahan, atau pencarian berubah (tanpa memuat dua kali). */
export function useHalaman(kunci, awal = 20) {
  const [h, setH] = useState({ kunci, page: 1 });
  const [ukuran, setUkuran] = useState(awal);
  const penuh = `${kunci}|${ukuran}`;
  const page = h.kunci === penuh ? h.page : 1;
  const ke = (p) => setH({ kunci: penuh, page: Math.max(1, p) });
  return { page, ukuran, prop: (d, loading) => ({ page, pageSize: ukuran, total: d?.total || 0, hasMore: Boolean(d?.has_more), loading,
    onPrev: () => ke(page - 1), onNext: () => ke(page + 1), onPageSize: setUkuran }) };
}

export default function RincianPenjualan({ saringan, belah, onBelah, nominalTampil, bisaUnduh, banyakPt, tanpaSales, onBuka }) {
  const [cari, setCari] = useState("");
  const [pilihUrut, setUrut] = useState("-pesanan");
  const banding = saringan.banding !== "tidak";
  const pilihanUrut = URUT.filter((u) => (nominalTampil || !u.uang) && (banding || !u.banding));
  const urut = pilihanUrut.some((u) => u.key === pilihUrut) ? pilihUrut : pilihanUrut[0].key;
  const q = useTunda(cari);
  const dasar = kueri(saringan, { belah, q, sort: urut });
  const h = useHalaman(dasar);
  const { data: d, loading, error, muatUlang } = useAmbil(`rincian?${dasar}&page=${h.page}&page_size=${h.ukuran}`);
  const label = BELAH.find((b) => b.key === belah)?.label || "";
  const berkode = belah === "pelanggan" || belah === "barang";
  const kolom = [
    { key: "nama", header: label, mobile: "title", render: (r) => <span title={r.kode ? `${r.nama} (${r.kode})` : r.nama}>{r.nama}</span> },
    ...(berkode ? [{ key: "ket", header: belah === "pelanggan" ? "Kota" : "Warna", mobile: "subtitle" }] : []),
    ...(nominalTampil ? [
      { key: "pesanan", header: "Pesanan", align: "right", mobile: "amount", render: (r) => <b>{rupiah(r.pesanan)}</b> },
      ...(banding ? [
        { key: "banding", header: "Pembanding", align: "right", priority: 4, render: (r) => rupiah(r.banding) },
        { key: "pct", header: "Naik/turun", align: "right", mobile: "badge", render: (r) => <Perubahan pct={r.pct} ringkas /> },
      ] : []),
      { key: "porsi_pct", header: "Porsi", align: "right", priority: 3, render: (r) => (r.porsi_pct === null ? "–" : formatPct(r.porsi_pct, 1)) },
      { key: "terkirim", header: "Terkirim", align: "right", priority: 1, render: (r) => rupiah(r.terkirim) },
    ] : []),
    { key: "jumlah_pesanan", header: "Jumlah pesanan", align: "right", priority: 2, render: (r) => formatQty(r.jumlah_pesanan) },
    ...(belah === "barang" ? [{ key: "qty", header: "Banyaknya", align: "right", priority: 2, render: (r) => `${formatQty(r.qty)} ${r.satuan_qty}`.trim() }] : []),
  ];
  return (
    <section className="flex flex-col gap-2" aria-label="Rincian penjualan" data-testid="penjualan-rincian">
      <ListToolbar testId="penjualan-rincian-bilah" count={d ? `${formatQty(d.total)} baris${nominalTampil ? `, ${rupiah(d.jumlah.pesanan)}` : ""}` : ""}>
        <FilterSelect ariaLabel="Rincian menurut" testId="penjualan-belah" value={belah} onChange={onBelah}
          options={BELAH.filter((b) => (b.key !== "pt" || banyakPt) && (b.key !== "sales" || !tanpaSales)).map((b) => ({ key: b.key, label: `Menurut ${b.key === "pt" ? "PT" : b.label.toLowerCase()}` }))} />
        <SearchInput value={cari} onChange={setCari} placeholder={`Cari ${belah === "pt" ? "PT" : label.toLowerCase()}`} testId="penjualan-rincian-cari" />
        <FilterSelect ariaLabel="Urutan" testId="penjualan-urut" value={urut} onChange={setUrut} options={pilihanUrut} />
      </ListToolbar>
      {error ? <ErrorNotice message={error} onRetry={muatUlang} /> : (
        <div className={d && loading ? "opacity-60 transition-opacity" : ""}>
          <ResponsiveTable className="[--rt-cell-max:230px]" testId="penjualan-rincian-tabel" rows={d?.belah === belah ? d.items : []} rowKey="kunci" columns={kolom} what="penjualan"
            loading={loading && d?.belah !== belah} filtered={Boolean(q)} onReset={() => setCari("")}
            empty="Belum ada penjualan pada tanggal dan saringan ini." onRowClick={(r) => onBuka({ belah, kunci: r.kunci, nama: r.nama })}
            footer={<PaginationBar {...h.prop(d, loading)} label={belah === "pt" ? "PT" : label.toLowerCase()} testId="penjualan-rincian-halaman"
              exportSpec={bisaUnduh ? unduhDaftar(saringan, "rincian penjualan", { hanya: "rincian", belah, q, sort: urut }) : null} />} />
        </div>
      )}
    </section>
  );
}
