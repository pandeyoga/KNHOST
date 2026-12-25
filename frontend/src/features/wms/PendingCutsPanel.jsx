/**
 * PendingCutsPanel (WM-02) — tab Potong di Lokasi Rak: roll pesanan yang belum dipotong, dan roll hasil potong yang labelnya
 * belum dicek. Data dan langkahnya satu dengan layar Cutting (`cutting/usePotongRoll`).
 */
import { useState } from "react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { formatQty } from "../../utils/formatters";
import { CetakUlangButton } from "../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang
import usePotongRoll from "./cutting/usePotongRoll";
import { CekLabelRoll, CetakRollAnak, CetakSemuaAnak, FormPotong, LabelRollTerakhir } from "./cutting/PotongRollParts";

export default function PendingCutsPanel({ whId }) {
  const potong = usePotongRoll(whId);
  const [buka, setBuka] = useState(null);
  const { items, kids } = potong;
  return (
    <section data-testid="pending-cuts-panel">
      <ErrorNotice message={potong.error} onRetry={() => potong.muat()} onDismiss={() => potong.setError("")} testId="pending-cuts-error" />
      <LabelRollTerakhir potong={potong} />
      <ResponsiveTable testId="pending-cuts" rows={items} rowKey="reservation_id" rowTestId={(it) => `pending-cut-row-${it.reservation_id}`}
        loading={!potong.loaded} what="roll yang dipotong" empty="Tidak ada roll yang menunggu dipotong." onRowClick={setBuka}
        actions={(it) => <Button kecil testId={`pending-cut-open-${it.reservation_id}`} onClick={() => setBuka(it)}>Potong</Button>}
        columns={[
          { key: "roll_no", header: "Roll", mobile: "subtitle", render: (it) => <b>{it.roll_no}</b> },
          { key: "product_name", header: "Barang", mobile: "title", lebar: 260 },
          { key: "order_number", header: "Pesanan" },
          { key: "qty", header: "Dipotong", align: "right", mobile: "amount", render: (it) => `${formatQty(it.qty)} ${it.unit || ""}` },
          { key: "parent_length", header: "Panjang roll", align: "right", render: (it) => `${formatQty(it.parent_length)} ${it.unit || ""}` },
        ]} />
      <ListToolbar className="mt-4" testId="unverified-kids-bilah"
        actions={<><CetakSemuaAnak potong={potong} /><CetakUlangButton rolls={kids.map((k) => ({ ...k, qty: k.length_remaining }))} judulDokumen="Roll hasil potong" testId="cut-cetak-ulang" ikon={12} /></>}>
        <h3 className="text-fs-14 font-bold" data-testid="unverified-kids-title">Roll hasil potong, label belum dicek ({kids.length})</h3>
      </ListToolbar>
      <ResponsiveTable testId="unverified-kids" rows={kids} rowKey="id" rowTestId={(k) => `unverified-kid-${k.id}`} empty="Semua roll hasil potong sudah dicek."
        actions={(k) => <span className="inline-flex flex-wrap items-center gap-2"><CetakRollAnak k={k} potong={potong} /><CekLabelRoll k={k} potong={potong} /></span>}
        columns={[
          { key: "roll_no", header: "Roll", mobile: "subtitle", render: (k) => <b title={k.parent_roll_no ? `Dari roll ${k.parent_roll_no}` : undefined}>{k.roll_no}</b> },
          { key: "product_name", header: "Barang", mobile: "title", lebar: 200 },
          { key: "length_remaining", header: "Panjang", align: "right", mobile: "amount", render: (k) => `${formatQty(k.length_remaining)} ${k.unit || ""}` },
        ]} />
      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} title={buka.product_name || buka.roll_no} subtitle={[`Roll ${buka.roll_no}`, buka.order_number].filter(Boolean).join(" · ")}
          testId="pending-cut-rinci" maxWidth="max-w-xl">
          <FormPotong it={buka} potong={potong} onSelesai={() => setBuka(null)} />
        </DetailPopup>
      )}
    </section>
  );
}
