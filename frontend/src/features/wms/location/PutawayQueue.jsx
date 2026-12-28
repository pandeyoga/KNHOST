/**
 * Antrean "Belum ditempatkan": tabel baku. Tombol "Tempatkan" membuka satu jendela berisi saran bin, hasil cek, dan pengecualian.
 * Server tetap memeriksa ulang saat disimpan.
 */
import { useState } from "react";
import { MapPin } from "lucide-react";
import Button from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RollCheckChips from "../../../components/RollCheckChips";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";
import PutawayPopup from "./PutawayPopup";

export default function PutawayQueue({ rows, meta, loading, error, onRetry, onPage, binOptions, canOverride, onDone }) {
  const [roll, setRoll] = useState(null);
  const columns = [
    { key: "roll_no", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
    { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 280, render: (r) => r.product_name || r.sku },
    { key: "qty", header: "Panjang/berat", align: "right", mobile: "amount", render: (r) => `${q(r.length_remaining)} ${r.unit || ""}` },
    { key: "lot", header: "Lot", render: (r) => r.lot },
    { key: "grade", header: "Grade", render: (r) => r.grade || "A" },
    { key: "cek", header: "Pemeriksaan", render: (r) => <RollCheckChips roll={r} sebaris testId={`putaway-check-${r.id}`} /> },
    { key: "blocked", header: "Keterangan", mobileWrap: true, wrap: true, render: (r) => r.blocked_reason && (
      <StatusBadge tone={r.ready ? "info" : "warning"} testId={`lp-queue-blocked-${r.id}`}>
        {r.ready ? r.blocked_reason : `Terhambat: ${r.blocked_reason}`}
      </StatusBadge>
    ) },
  ];
  const paged = meta.skip > 0 || meta.truncated;
  return (
    <>
      <ResponsiveTable halaman={false} testId="lp-queue-table" rows={rows} columns={columns} rowTestId={(r) => `lp-queue-${r.id}`}
        what="antrean penempatan" loading={loading} error={error} onRetry={onRetry} activeKey={roll?.id}
        empty="Semua roll sudah ditempatkan ke bin."
        actions={(r) => (
          <Button kecil icon={MapPin} testId={`lp-open-${r.id}`} disabled={!r.ready} title={r.ready ? undefined : r.blocked_reason}
            onClick={() => setRoll(r)}>Tempatkan</Button>
        )}
        footer={paged && (
          <div className="flex items-center justify-between gap-2 px-3 py-2" data-testid="lp-queue-pager">
            <Button kecil disabled={meta.skip <= 0 || loading} onClick={() => onPage(Math.max(0, meta.skip - meta.limit))}>Sebelumnya</Button>
            <span className="text-fs-12 text-kn-text-2">
              Halaman {formatQty(Math.floor(meta.skip / meta.limit) + 1)} dari {formatQty(Math.max(1, Math.ceil(meta.total / meta.limit)))}
            </span>
            <Button kecil disabled={!meta.truncated || loading} onClick={() => onPage(meta.skip + meta.limit)}>Berikutnya</Button>
          </div>
        )} />
      {roll && (
        <PutawayPopup key={roll.id} roll={roll} binOptions={binOptions} canOverride={canOverride} onClose={() => setRoll(null)}
          onDone={() => { setRoll(null); onDone?.(); }} />
      )}
    </>
  );
}
