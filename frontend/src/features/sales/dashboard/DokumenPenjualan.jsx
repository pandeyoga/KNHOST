/**
 * DokumenPenjualan — jendela daftar pembentuk angka: pesanan (Pesanan), surat jalan + retur + koreksi (Terkirim), atau
 * pesanan yang tidak dihitung (`sebab`). Jumlah di kepalanya = angka yang diklik.
 */
import { useState } from "react";
import DetailPopup from "../../../components/DetailPopup";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import PageTabs from "../../../components/PageTabs";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { formatDate, formatQty } from "../../../utils/formatters";
import { useHalaman } from "./RincianPenjualan";
import { kueri, rupiah, unduhDaftar, useAmbil, useTunda } from "./penjualanApi";

export default function DokumenPenjualan({ buka, saringan, nominalTampil, bisaUnduh, onTutup, onPesanan, onSaring }) {
  const [ukuran, setUkuran] = useState(buka.ukuran || "pesanan");
  const [cari, setCari] = useState("");
  const q = useTunda(cari);
  const s = { ...saringan, banding: "tidak", ...(buka.dari ? { periode: "bebas", dari: buka.dari, sampai: buka.sampai } : {}) };
  const ganti = buka.belah && buka.belah !== "pt" ? { [buka.belah]: [{ value: buka.kunci, label: buka.nama }] } : {};
  if (buka.belah === "pt") s.pt = buka.kunci;
  const isi = { ukuran, sebab: buka.sebab, q };
  const dasar = kueri({ ...s, ...ganti }, isi);
  const h = useHalaman(dasar);
  const { data: d, loading, error, muatUlang } = useAmbil(`dokumen?${dasar}&page=${h.page}&page_size=${h.ukuran}`);
  const kirim = ukuran === "terkirim";
  const cocok = d?.ukuran === ukuran;
  const kolom = [
    { key: "nomor", header: kirim ? "Nomor dokumen" : "Nomor pesanan", mobile: "subtitle", render: (r) => <b className="text-kn-action">{r.nomor}</b> },
    ...(kirim ? [{ key: "jenis_label", header: "Jenis", mobile: "badge" }] : []),
    { key: "tanggal", header: "Tanggal", render: (r) => formatDate(r.tanggal), priority: 1 },
    { key: "pelanggan", header: "Pelanggan", mobile: "title" },
    ...(d?.items?.[0]?.pt !== undefined ? [{ key: "pt", header: "PT", priority: 3 }] : []),
    ...(kirim ? [{ key: "nomor_pesanan", header: "Nomor pesanan", priority: 2 }] : [{ key: "status_label", header: "Status", mobile: "badge" }]),
    ...(nominalTampil ? [{ key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => rupiah(r.nilai) }] : []),
  ];
  return (
    <DetailPopup open onClose={onTutup} title={typeof buka.judul === "function" ? buka.judul(ukuran) : buka.judul} subtitle={buka.keterangan} testId="penjualan-dokumen" maxWidth="max-w-4xl"
      footer={onSaring && buka.belah ? <Button onClick={() => onSaring(buka)} testId="penjualan-dokumen-saring">Lihat dasbor hanya {buka.nama}</Button> : null}>
      <div className="flex flex-col gap-3">
        {!buka.sebab && (
          <PageTabs testId="penjualan-dokumen-tab" value={ukuran} onChange={setUkuran} ariaLabel="Isi daftar"
            tabs={[{ key: "pesanan", label: "Pesanan" }, { key: "terkirim", label: "Terkirim" }]} />
        )}
        <ListToolbar testId="penjualan-dokumen-bilah" count={cocok ? `${formatQty(d.total)} dokumen${nominalTampil ? `, ${rupiah(d.jumlah_nilai)}` : ""}` : ""}>
          <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor, pelanggan, atau barang" testId="penjualan-dokumen-cari" />
        </ListToolbar>
        {error ? <ErrorNotice message={error} onRetry={muatUlang} /> : (
          <ResponsiveTable testId="penjualan-dokumen-tabel" rows={cocok ? d.items : []} rowKey="id" columns={kolom} loading={loading && !cocok}
            filtered={Boolean(q)} onReset={() => setCari("")} what="dokumen" empty={kirim ? "Belum ada pengiriman pada tanggal ini." : "Belum ada pesanan pada tanggal ini."}
            onRowClick={onPesanan ? (r) => onPesanan(r) : undefined}
            footer={<PaginationBar {...h.prop(cocok ? d : null, loading)} label="dokumen" testId="penjualan-dokumen-halaman"
              exportSpec={bisaUnduh ? unduhDaftar({ ...s, ...ganti }, "daftar dokumen", { hanya: "dokumen", ...isi }) : null} />} />
        )}
      </div>
    </DetailPopup>
  );
}
