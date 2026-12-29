/**
 * PanelAmbilKirim — isi jendela satu tugas Barang Keluar: roll yang harus diambil, pindai roll, cek muat, lalu kirim
 * (satu muatan, sebagian, atau semua). Data dan aksinya milik `OutboundScanInterface`; komponen ini tampilannya.
 */
import { useState } from "react";
import { AlertTriangle, Camera, CameraOff, CheckCircle, Send } from "lucide-react";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import MetricRow from "../../../components/MetricRow";
import { dualLen } from "../../../components/RollPicker";
import { formatQty } from "../../../utils/formatters";
import DispatchPaymentGatePanel from "../../orders/DispatchPaymentGatePanel";
import { openLogistics } from "../../logistics/logisticsDeepLink";
import SuratJalanMuatanList from "../../logistics/SuratJalanMuatanList";   // G1-E (SJ-1/SJ-2) — surat jalan per muatan
import LoadingCheckPanel from "../LoadingCheckPanel";
import PickListPanel from "../PickListPanel";
import SampleCutPanel from "../SampleCutPanel";
import { KeteranganKerja, kirimanTugas, rincianKirim } from "../SaringanKerja";
import { TaskTakeoverButton } from "../TaskTakeoverButton";
import { sebabBelumBolehKirim } from "./sebabKirim";
import { TahanKirimNote } from "./TahanKirim";
import { TahanUbahNote } from "../OutboundScanBadges";

const DIAM = ["dispatched", "escalated", "scheduled"];
const Judul = ({ children }) => <h4 className="text-fs-14 font-bold">{children}</h4>;

export default function PanelAmbilKirim({ task, user, locScope, submitting, siblingsReady, lastShipment, scan, shipQty, setShipQty,
  onReload, onPick, onDispatch, onDispatchBatch, onRelease, onEscalate, onSampleCut, onGate }) {
  const [cekMuat, setCekMuat] = useState(null);
  const contoh = task.task_subtype === "sample_cut";
  const picked = Number(task.picked_qty || 0);
  const shipped = Number(task.shipped_qty || 0);
  const diminta = Number(task.quantity || 0);
  const maxShip = Math.round((Math.min(picked, diminta) - shipped) * 100) / 100;
  const satuan = task.unit || "";
  const kerja = !DIAM.includes(task.status);
  const hold = task.payment_hold;          // F-10 — termin bayar dulu / uang muka
  const sebab = kerja && maxShip > 0 ? sebabBelumBolehKirim({ task, cekMuat }) : "";
  const sebabSatu = kerja && maxShip > 0 ? sebabBelumBolehKirim({ task, cekMuat, satuTugas: true }) : "";   // barang ini saja
  const terkunci = submitting || Boolean(sebab);
  const satuTerkunci = submitting || Boolean(sebabSatu);
  const banyak = siblingsReady.length > 1;
  return (
    <>
      <div>
        <p className="font-semibold" title={task.sku}>{task.product_name || task.sku}</p>
        <p className="text-fs-13 text-kn-text-2"><KeteranganKerja task={task} /></p>
        <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-fs-13" data-testid={`outbound-tujuan-${task.id}`}>
          {rincianKirim(task).map(([k, v]) => <div key={k}><dt className="text-fs-12 text-kn-text-2">{k}</dt><dd>{v}</dd></div>)}
        </dl>
      </div>
      <MetricRow testId="outbound-angka" items={[
        { label: "Dipesan", value: `${formatQty(diminta)} ${satuan}` },
        { label: "Sudah diambil", value: `${formatQty(picked)} ${satuan}`, ...(picked > diminta + 0.001 ? { tone: "var(--kn-warning-text)", hint: `Lebih ${formatQty(picked - diminta)} ${satuan} dari pesanan` } : {}) },
        { label: "Sudah dikirim", value: `${formatQty(shipped)} ${satuan}` },
      ]} />
      <TahanUbahNote task={task} />
      {!DIAM.includes(task.status) && <TahanKirimNote task={task} testId={`outbound-tahan-${task.id}`} />}
      {!["dispatched", "cancelled", "completed"].includes(task.status) && <TaskTakeoverButton task={task} scope={locScope} onDone={onReload} />}

      {task.status === "escalated" && task.escalation && (
        <div className="text-kn-danger-text" data-testid="outbound-kendala">
          <p>Kendala dari {task.escalation.escalated_by}: {task.escalation.reason}</p>
          {task.escalation.status === "resolved" && <p>Keputusan: {task.escalation.resolution_notes}</p>}
        </div>
      )}
      {task.status === "scheduled" && (
        <div data-testid="outbound-scheduled-hold" className="grid justify-items-start gap-2">
          <p>Barang disiapkan mulai tanggal ambil{task.hold_until ? ` ${task.hold_until}` : ""}. Bisa disiapkan lebih awal bila perlu.</p>
          <Button testId="release-scheduled-btn" sibuk={submitting} onClick={onRelease}>Siapkan sekarang</Button>
        </div>
      )}

      {kerja && contoh && picked <= 0 && <SampleCutPanel task={task} onCut={onSampleCut} />}
      {kerja && !contoh && (
        <>
          <PickListPanel task={task} currentUser={user} onPick={(no) => { scan.setCode(no); scan.resolve(no); }} />
          <section className="grid gap-2">
            <Judul>Pindai roll yang diambil</Judul>
            <div className="flex flex-wrap items-center gap-2">
              <input type="text" data-testid="outbound-roll-code" className="field min-w-[200px] flex-1" aria-label="Kode roll" placeholder="Pindai label atau ketik nomor roll, lalu Enter"
                value={scan.code} onChange={(e) => scan.setCode(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") scan.resolve(scan.code); }}
                onBlur={() => scan.code && scan.resolve(scan.code)} />
              <Button icon={scan.camera ? CameraOff : Camera} onClick={scan.camera ? scan.stopCamera : scan.startCamera}>{scan.camera ? "Tutup kamera" : "Kamera"}</Button>
            </div>
            <video id="outbound-video-compact" className={`max-h-40 w-full rounded-lg border border-kn-divider ${scan.camera ? "block" : "hidden"}`} />
            {scan.info ? (
              <p data-testid="outbound-roll-info" className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <b>Roll {scan.info.roll_no}</b>
                <span data-testid="outbound-roll-dual" className="font-semibold tabular-nums">{dualLen(scan.info.length_remaining, satuan || "meter")}</span>
                <span>Lot {scan.info.lot || "belum diisi"}</span>
                {scan.info.dye_lot && scan.info.dye_lot !== scan.info.lot && <span>Dye {scan.info.dye_lot}</span>}
                <span>Rak {scan.info.bin_id || scan.info.location_code || "belum diisi"}</span>
                {scan.info.grade && <span>Grade {scan.info.grade}</span>}
              </p>
            ) : <p className="text-fs-13 text-kn-text-2" data-testid="outbound-roll-hint">Jumlah, lot, dan rak terisi dari roll yang dipindai. Untuk mengambil sebagian roll, potong dulu.</p>}
            <div className="flex flex-wrap gap-2">
              <Button jenis={maxShip > 0 ? "biasa" : "utama"} icon={CheckCircle} sibuk={submitting} testId={`scan-task-${task.id}`} onClick={onPick}>Catat pengambilan</Button>
              <Button icon={AlertTriangle} testId="outbound-kendala-btn" onClick={onEscalate}>Laporkan kendala</Button>
            </div>
          </section>
        </>
      )}
      {kerja && contoh && picked > 0 && (
        <p data-testid={`outbound-sample-cut-info-${task.id}`}>
          Contoh {formatQty(picked)} {satuan} dipotong dari <b>{task.parent_roll_no}</b> menjadi <b>{task.child_roll_no}</b>.{" "}
          {task.cutting_handoff?.received_at ? `Sudah diterima Admin Cutting (${task.cutting_handoff.received_by}), siap dikirim.`
            : <b className="text-kn-warning-text">Belum diterima Admin Cutting. Serahkan dulu di Pesanan Sample, Meja Cutting.</b>}
        </p>
      )}
      {kerja && Number(task.so_backorder_qty || 0) > 0 && (
        <p data-testid={`outbound-backorder-info-${task.id}`} className="text-fs-13 text-kn-text-2">
          Pesanan ini masih kurang <b>{formatQty(task.so_backorder_qty)} {satuan}</b> dan menunggu barang masuk. Sisanya menjadi tugas baru sesudah stoknya tiba.
        </p>
      )}

      {kerja && maxShip > 0 && !(contoh && picked <= 0) && (
        <>
          {hold && (
            <DispatchPaymentGatePanel key={`${task.order_id}:${hold.paid || 0}:${hold.released?.at || ""}`} orderId={task.order_id} currentUser={user} initial={hold} testPrefix="outbound-gate" onChanged={onGate} />
          )}
          <LoadingCheckPanel orderId={task.order_id} warehouseId={task.warehouse_id} rencanaId={kirimanTugas(task)} soNumber={task.so_number || task.order_number} onStatus={setCekMuat} />
          <section data-testid="dispatch-panel" className="grid gap-2 border-t border-kn-divider pt-4">
            <Judul>Kirim {formatQty(maxShip)} {satuan} yang sudah diambil</Judul>
            {(banyak ? sebab : sebabSatu) && <p data-testid="dispatch-sebab" className="text-kn-warning-text">Belum bisa dikirim. {banyak ? sebab : sebabSatu}</p>}
            {banyak && (
              <>
                <div><Button jenis="utama" icon={Send} disabled={terkunci} title={sebab || undefined} testId={`dispatch-batch-${task.id}`} onClick={onDispatchBatch}>Kirim satu muatan, {siblingsReady.length} barang</Button></div>
                <p data-testid={`dispatch-batch-hint-${task.id}`} className="text-fs-13 text-kn-text-2">Semua barang {task.kiriman_ke ? `kiriman ${task.kiriman_ke}` : "pesanan ini"} naik satu kendaraan dengan satu surat jalan. Pakai tombol di bawah bila barang ini naik kendaraan lain.</p>
              </>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button jenis={banyak ? "biasa" : "utama"} icon={Send} disabled={satuTerkunci} title={sebabSatu || undefined} testId={`dispatch-all-${task.id}`} onClick={() => onDispatch(false)}>Kirim semua ({formatQty(maxShip)})</Button>
              <DecimalInput data-testid="dispatch-qty-input" className="field !w-32" suffix={satuan} aria-label="Jumlah kirim sebagian" placeholder={formatQty(maxShip)} value={shipQty} onChange={setShipQty} />
              <Button disabled={satuTerkunci} title={sebabSatu || undefined} testId={`dispatch-partial-${task.id}`} onClick={() => onDispatch(true)}>Kirim sebagian</Button>
            </div>
            <p data-testid="dispatch-whole-roll-hint" className="text-fs-13 text-kn-text-2">Kirim sebagian memakai roll utuh yang sudah diambil. Roll tidak dipotong saat dikirim.</p>
          </section>
        </>
      )}

      {["dispatched", "partially_shipped"].includes(task.status) && (
        <section className="grid gap-2 border-t border-kn-divider pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p><b>{task.status === "dispatched" ? "Terkirim semua" : "Terkirim sebagian"}</b>, {formatQty(shipped)} dari {formatQty(diminta)} {satuan}{lastShipment?.shipment_no ? `, surat jalan ${lastShipment.shipment_no}` : ""}.</p>
            {lastShipment?.id && !lastShipment?.logistics_id && (
              <Button testId={`create-delivery-${task.id}`} onClick={() => openLogistics({ createFromShipmentId: lastShipment.id })}>Buat pengiriman</Button>
            )}
          </div>
          <SuratJalanMuatanList orderId={task.order_id} warehouseId={task.warehouse_id} currentUser={user} testId={`outbound-sj-${task.id}`}
            refreshKey={`${shipped}:${lastShipment?.id || ""}`} emptyText="Belum ada surat jalan dari gudang ini." />
        </section>
      )}
    </>
  );
}
