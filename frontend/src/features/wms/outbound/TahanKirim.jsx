/**
 * TahanKirim (C5) — barang yang ditahan syarat bayar, di Barang Keluar komputer dan HP: sebab dan jalannya, tanpa angka uang.
 * `TahanKirimNote` = tugas yang sudah di gudang tetapi surat jalannya ditahan (`task.tahan_kirim`). `useBelumTurun` + `BarisBelumTurun` =
 * barang yang sudah dipesan tetapi tugas ambilnya belum turun (`GET /api/outbound/tertahan`); turun sendiri begitu dibayar atau diizinkan.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EntityBadge from "../../../components/EntityBadge";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { KartuKerja, useMuat } from "../../mobile/bersama/bagian";
import { LIVE_TOPICS_MOBILE_TASKS } from "../liveWmsTopics";

export function TahanKirimNote({ task, testId = "tahan-kirim" }) {
  const t = task?.tahan_kirim;
  if (!t) return null;
  return (
    <p className="notice-bar warning" data-testid={testId}>
      <span><b>{t.judul}.</b> {t.kalimat} Barangnya boleh disiapkan, surat jalannya menunggu.{t.sebagian ? " Sisa barang pesanan ini turun sesudah itu." : ""}</span>
    </p>
  );
}

export function useBelumTurun(params) {
  const d = useMuat("/outbound/tertahan", { params, topik: LIVE_TOPICS_MOBILE_TASKS.outbound });
  return d.data?.rows || [];
}

const barangnya = (r) => (r.barang || []).map((b) => `${b.nama} ${formatQty(b.jumlah)} ${b.satuan}`.trim()).join(", ");
const gudangnya = (r) => [...new Set((r.barang || []).map((b) => b.gudang).filter(Boolean))].join(", ");

export function BarisBelumTurun({ row, hp = false }) {
  const lencana = <StatusBadge tone="warning" icon="lock" testId={`belum-turun-sebab-${row.order_id}`}>{row.judul}</StatusBadge>;
  if (hp) {
    return (
      <KartuKerja testId={`belum-turun-${row.order_id}`} judul={row.customer_name || row.order_number} lencana={lencana} pt={row.work_entity_id}
        keterangan={[[row.order_number, row.khusus && "pesanan khusus"].filter(Boolean).join(" · "), barangnya(row), gudangnya(row), row.kalimat]} />
    );
  }
  return (
    <li className="grid gap-0.5 border-b border-kn-divider py-3 last:border-b-0" data-testid={`belum-turun-${row.order_id}`}>
      <span className="flex flex-wrap items-center gap-2"><b>{row.order_number}</b><span>{row.customer_name}</span>
        {row.khusus && <StatusBadge tone="special" icon="tag">Pesanan khusus</StatusBadge>}{lencana}<EntityBadge entityId={row.work_entity_id} /></span>
      <span>{barangnya(row)}{gudangnya(row) ? `, ${gudangnya(row)}` : ""}</span>
      <span className="text-kn-text-2">{row.kalimat}</span>
    </li>
  );
}

/** Pita di atas daftar Barang Keluar (komputer). Tidak tampil bila tidak ada yang tertahan. */
export function PitaBelumTurun({ warehouseId = "", cari = "" }) {
  const [buka, setBuka] = useState(false);
  const q = cari.trim().toLowerCase();
  const rows = useBelumTurun(warehouseId ? { warehouse_id: warehouseId } : {})
    .filter((r) => !q || [r.order_number, r.customer_name, barangnya(r)].join(" ").toLowerCase().includes(q));
  if (!rows.length) return null;
  return (
    <>
      <div className="notice-bar warning flex-wrap" data-testid="belum-turun">
        <span className="min-w-0 flex-1"><b>{formatQty(rows.length)} pesanan</b> barangnya sudah dipesan, tugas ambilnya menunggu syarat bayar. Turun sendiri begitu dibayar atau diizinkan Finance.</span>
        <Button kecil testId="belum-turun-lihat" onClick={() => setBuka(true)}>Lihat</Button>
      </div>
      <DetailPopup open={buka} onClose={() => setBuka(false)} testId="belum-turun-jendela" maxWidth="max-w-2xl" title="Menunggu syarat bayar"
        subtitle="Jangan disiapkan dulu. Tidak ada yang perlu ditekan di sini.">
        <ul className="text-fs-14">{rows.map((r) => <BarisBelumTurun key={r.order_id} row={r} />)}</ul>
      </DetailPopup>
    </>
  );
}
