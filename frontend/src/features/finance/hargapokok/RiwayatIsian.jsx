/** RiwayatIsian (GUDANG-1) — harga pokok yang sudah diisi: siapa, kapan, berapa, dan pembatalannya. */
import { useState } from "react";
import { Undo2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import useIntentKey from "../../../hooks/useIntentKey";
import { usePagedList } from "../../../hooks/usePagedList";
import { askReason } from "../../../services/confirmService";
import apiErrorText from "../../../utils/apiError";
import { formatCurrency, formatDateTime, formatQty } from "../../../utils/formatters";
import { uang } from "./kelompok";

const STATUS = {
  selesai: ["success", "Tersimpan"], batal: ["neutral", "Dibatalkan"], proses: ["warning", "Jurnal belum terbit"],
  membatalkan: ["warning", "Pembatalan belum selesai"],
};

/** Yang kembali kosong, dan yang tidak bisa kembali beserta sebabnya. */
export const hasilBatal = (d, b) => [`${formatQty(b.jumlah_roll)} roll ${d.nama} kembali tanpa harga pokok.`,
  b.keluar > 0 && `${formatQty(b.keluar)} ${d.satuan} sudah keluar dan tetap memakai harga ini.`,
  b.berubah > 0 && `${formatQty(b.berubah)} roll lain tetap, karena nilainya sudah berubah lewat dokumen lain.`].filter(Boolean).join(" ");

export default function RiwayatIsian({ bolehBatal, onBerubah }) {
  const [ok, setOk] = useState("");
  const [err, setErr] = useState("");
  const niat = useIntentKey("hpkb");
  const paged = usePagedList("/finance/harga-pokok/riwayat", { pageSize: 25 });

  async function batalkan(d) {
    const alasan = await askReason({ title: `Batalkan harga pokok ${d.nama}?`, confirmLabel: "Batalkan isian", danger: true,
      message: `Harga ${formatQty(d.jumlah_roll)} roll ini dan potongannya kembali kosong, dan nilainya keluar lagi dari buku. Bagian yang sudah keluar tetap memakai harga ini.`,
      testId: "stock-cost-batal-confirm" });
    if (!alasan) return;
    setErr(""); setOk("");
    try {
      const { data } = await niat.send({ id: d.id, alasan }, (kunci) => axios.post(`${API}/finance/harga-pokok/${d.id}/batal`, { alasan },
        { headers: { "Idempotency-Key": kunci } }));
      const b = data.batal || {};
      setOk(hasilBatal(d, b));
      paged.refresh(); onBerubah?.();
    } catch (e) { setErr(apiErrorText(e, "Isian belum dibatalkan.")); }
  }

  return (
    <>
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="stock-cost-riwayat-ok" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="stock-cost-riwayat-error" />
      <ResponsiveTable testId="stock-cost-riwayat" rows={paged.items} loading={paged.loading && !paged.items.length} error={paged.error}
        onRetry={paged.refresh} what="riwayat isian" empty="Belum ada harga pokok yang diisi dari sini."
        columns={[
          { key: "nama", header: "Barang", mobile: "title", lebar: 280, render: (d) => <b>{d.nama}</b> },
          { key: "harga", header: "Harga pokok", align: "right", render: (d) => `${uang(d.harga)} per ${d.satuan}` },
          { key: "jumlah_roll", header: "Roll", align: "right", render: (d) => formatQty(d.jumlah_roll) },
          { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (d) => formatCurrency(d.nilai) },
          { key: "dijurnal", header: "Buku besar", priority: 3, render: (d) => (d.dijurnal ? "Dijurnal" : "Ikut saldo awal") },
          { key: "oleh", header: "Diisi oleh", priority: 1, render: (d) => d.oleh || "—" },
          { key: "pada", header: "Waktu", priority: 2, render: (d) => formatDateTime(d.pada) },
          { key: "status", header: "Status", mobile: "badge",
            render: (d) => <StatusBadge tone={(STATUS[d.status] || STATUS.proses)[0]} label={(STATUS[d.status] || STATUS.proses)[1]}
              title={d.batal ? `${d.batal.oleh}: ${d.batal.alasan}. ${hasilBatal(d, d.batal)}` : d.galat || undefined} /> },
        ]}
        actions={bolehBatal ? (d) => (d.status === "selesai" ? (
          <RowMenu label={`Aksi ${d.nama}`} testId={`stock-cost-menu-${d.id}`} items={[
            { key: "batal", label: "Batalkan isian", icon: Undo2, bahaya: true, onClick: () => batalkan(d), testId: `stock-cost-batal-${d.id}` }]} />
        ) : null) : undefined}
        footer={<PaginationBar {...propHalaman(paged)} pageSizeOptions={[25, 50, 100]} testId="stock-cost-riwayat-pager" label="isian"
          exportConfig={{ rows: paged.items, fetchAll: paged.fetchAll, filename: "riwayat-harga-pokok", columns: [
            { key: "nama", header: "Barang" }, { key: "harga", header: "Harga pokok", type: "num" }, { key: "satuan", header: "Satuan" },
            { key: "jumlah_roll", header: "Roll", type: "num" }, { key: "nilai", header: "Nilai", type: "num" },
            { header: "Buku besar", get: (d) => (d.dijurnal ? "Dijurnal" : "Ikut saldo awal") }, { key: "oleh", header: "Diisi oleh" },
            { header: "Waktu", get: (d) => formatDateTime(d.pada) }, { header: "Status", get: (d) => (STATUS[d.status] || STATUS.proses)[1] },
            { header: "Alasan batal", get: (d) => d.batal?.alasan || "" }] }} exportSpec={{ tabel: true }} />} />
    </>
  );
}
