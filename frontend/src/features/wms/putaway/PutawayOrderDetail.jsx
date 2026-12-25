/**
 * Rincian satu perintah simpan: roll dan keadaannya, catat barang tiba, sisa yang belum tiba, dan roll bermasalah.
 * `aksi` dari PutawayOrdersPanel (dispatch, trip, confirm, closeRest, resolve); semua aturannya di server.
 */
import { useState } from "react";
import { CheckCircle2, PackageCheck, Send, Zap } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import HelpTip from "../../../components/HelpTip";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { formatQty } from "../../../utils/formatters";
import { ARRIVAL_STATUSES, parseCodes, pendingCount, statusOf } from "../putawayUtils";

const ROLL = { pending: ["neutral", "Menunggu"], arrived: ["success", "Sudah tiba"], exception: ["warning", "Bermasalah"], returned_transit: ["neutral", "Dikembalikan"] };

export default function PutawayOrderDetail({ order: o, qty, busy, error, aksi, onClose }) {
  const [kode, setKode] = useState("");
  const [tone, label] = statusOf(o);
  const waiting = pendingCount(o);
  const menungguTiba = ARRIVAL_STATUSES.includes(o.status);
  const manual = async () => {
    const why = await askReason({
      title: "Catat semua roll tiba tanpa dipindai?", message: "Perlu izin menyetujui. Roll dianggap tiba tanpa hasil pindai.",
      confirmLabel: "Catat semua tiba", reasonMinLength: 10,   // server: MIN_OVERRIDE_REASON = 10
      testId: "pa-confirm-manual-dialog",
    });
    if (why && why.trim()) aksi.confirm(o, null, why.trim());
  };
  return (
    <DetailPopup open onClose={onClose} testId="pa-detail" title={o.pa_number || "Perintah simpan"}
      badges={<StatusBadge status={o.status} tone={tone} label={label} />}
      subtitle={`Dari ${o.from_warehouse_name || "gudang asal"} ke ${o.to_warehouse_name || "gudang tujuan"}, ${o.item_count} roll, ${qty}`}
      footer={(
        <>
          <Button onClick={onClose}>Tutup</Button>
          {o.status === "open" && <Button jenis="utama" icon={Send} testId={`pa-detail-dispatch-${o.id}`} sibuk={busy} onClick={() => aksi.dispatch(o.id)}>Kirim</Button>}
        </>
      )}>
      <div className="space-y-4 text-fs-13">
        {error && <ErrorNotice message={error} testId="pa-detail-error" />}
        {o.btg_number && <p>Bukti barang tiba: <b className="font-mono">{o.btg_number}</b></p>}
        {menungguTiba && (
          <section data-testid={`pa-confirm-box-${o.id}`} className="space-y-2">
            <h4 className="flex items-center gap-1 font-bold">Catat barang tiba
              <HelpTip testId="pa-tiba-help" text="Catat muatan ini: hanya roll yang terbaca yang tiba, sisanya tetap menunggu muatan berikutnya. Selesaikan: roll yang tidak terbaca ditandai bermasalah dan perintah ditutup." />
            </h4>
            <textarea data-testid={`pa-epc-input-${o.id}`} className="field h-20 w-full font-mono" value={kode} onChange={(e) => setKode(e.target.value)}
              aria-label="Kode tag atau nomor roll yang tiba" placeholder="Pindai atau tempel kode tag / nomor roll" />
            <div className="flex flex-wrap gap-2">
              <Button jenis={o.status === "open" ? "biasa" : "utama"} icon={PackageCheck} testId={`pa-trip-submit-${o.id}`} disabled={busy} onClick={async () => { if (await aksi.trip(o, parseCodes(kode))) setKode(""); }}>Catat muatan ini</Button>
              <Button icon={CheckCircle2} testId={`pa-confirm-submit-${o.id}`} disabled={busy} onClick={() => aksi.confirm(o, parseCodes(kode))}>Selesaikan</Button>
              {/* FIX-3a (FRM-10): hanya saat mode simulasi RFID PT aktif */}
              {o.rfid_simulation && <Button icon={Zap} testId={`pa-confirm-sim-${o.id}`} disabled={busy} onClick={() => aksi.confirm(o, null, "", true)}>Simulasikan semua terbaca</Button>}
              <Button jenis="teks" testId={`pa-confirm-manual-${o.id}`} disabled={busy} onClick={manual}>Tanpa dipindai</Button>
            </div>
            {o.status === "partially_received" && waiting > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-t border-kn-divider pt-2" data-testid={`pa-close-box-${o.id}`}>
                <span className="text-kn-text-2">{waiting} roll belum tiba.</span>
                <Button kecil testId={`pa-close-return-${o.id}`} disabled={busy} onClick={() => aksi.closeRest(o, "return_transit")}>Kembalikan ke gudang asal</Button>
                <Button kecil jenis="bahaya" testId={`pa-close-exception-${o.id}`} disabled={busy} onClick={() => aksi.closeRest(o, "exception")}>Tandai bermasalah</Button>
              </div>
            )}
          </section>
        )}
        <ResponsiveTable testId="pa-items" rows={o.items || []} rowKey="roll_id" what="roll" empty="Tidak ada roll."
          actions={(o.items || []).some((i) => i.status === "exception") ? (i) => (i.status === "exception" ? (
            <span className="inline-flex flex-wrap gap-1.5" data-testid={`pa-exceptions-${i.roll_id}`}>
              <Button kecil testId={`pa-exc-accept-${i.roll_id}`} disabled={busy} onClick={() => aksi.resolve(o, [i.roll_id], "accept")}>Terima</Button>
              <Button kecil testId={`pa-exc-return-${i.roll_id}`} disabled={busy} onClick={() => aksi.resolve(o, [i.roll_id], "return_transit")}>Kembalikan</Button>
            </span>
          ) : null) : undefined}
          columns={[
            { key: "roll_no", header: "Roll", render: (i) => <b>{i.roll_no}</b> },
            { key: "sku", header: "Barang", mobile: "subtitle", lebar: 260, render: (i) => i.product_name || i.sku },
            { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (i) => `${formatQty(i.qty)} ${i.unit || "meter"}` },
            { key: "epc", header: "Kode tag", lebar: 230, render: (i) => i.epc && <span className="font-mono">{i.epc}</span> },
            { key: "status", header: "Keadaan", mobile: "badge", render: (i) => {
              const [t, l] = ROLL[i.status || "pending"] || ["neutral", "Lainnya"];
              return <StatusBadge tone={t}>{l}</StatusBadge>;
            } },
            { key: "exception_reason", header: "Sebab", wrap: true, mobileWrap: true },
          ].filter((c) => c.key !== "exception_reason" || (o.items || []).some((i) => i.exception_reason))} />
      </div>
    </DetailPopup>
  );
}
