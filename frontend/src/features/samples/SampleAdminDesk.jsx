/**
 * SampleAdminDesk — MEJA SAMPLE, susunan Meja Peran (`desks/meja/MejaKerja`, T-08/U12/U13).
 * Antreannya: setujui pembayaran (sample berbayar) dan teruskan ke gudang; tahap sesudahnya (dipotong, dikirim atau diambil, selesai)
 * dikerjakan pihak lain dan ada di tab Pantau bersama Pelacak SO (bila berizin `order.view`).
 * Form kerjanya dialog yang sama dengan layar Pesanan Sample, digambar di panel kanan.
 */
import { useCallback, useState } from "react";
import { ClipboardCheck, Palette, Scissors } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import DeskQueueCard, { inPlaceOf } from "../sales_admin/DeskQueueCard";
import SoTrackerCard from "../sales_admin/SoTrackerCard";
import { splitPantau } from "../sales_admin/deskQueueOrder";
import ReleaseToWarehouseDialog from "../sales_admin/ReleaseToWarehouseDialog";
import { soTrackerLink } from "../sales_admin/workDeskApi";
import DeskFrame from "../desks/DeskFrame";
import DeskQueueGrid from "../desks/DeskQueueGrid";
import { markDeskReturn } from "../desks/deskSession";
import MejaKerja from "../desks/meja/MejaKerja";
import MejaMemuat from "../desks/meja/MejaMemuat";
import { susunAksi } from "../desks/meja/aksiMeja";
import useMeja from "../desks/meja/useMeja";
import SamplePaymentApproveDialog from "./SamplePaymentApproveDialog";
import { askReason } from "../../services/confirmService";
import { sampleDesk, confirmSampleOrder, cancelSampleOrder } from "./sampleApi";

const DESK_KEY = "sample_admin";
const P = "sample-desk";
const IN_PLACE = inPlaceOf(["approve_payment", "confirm", "cancel_sample"]);
const TOPIK = ["sample-orders", "sales-orders", "approvals"];
const HELP = (
  <>
    Pesanan sample dari sales (SOS-): <b>sample berbayar</b> disetujui pembayarannya dulu (Finance/Admin Sample),
    <b> sample gratis</b> langsung siap. Lalu <b>teruskan ke gudang</b>: gudang memotong dari roll (pindai RFID, catat
    panjang aktual), kemudian dikirim atau diambil pelanggan.
  </>
);

// "Batalkan" di tempat: `POST /sample-orders/{id}/cancel` (`sample_order.cancel`) hanya untuk pesanan `waiting_approval`/`approved` (server
// menolak sisanya dengan 409). Tanpa izin `sample_order.cancel` baris tidak diubah.
// Izin pekerjaan utamanya: `POST …/approve-payment` = `sample_order.approve_payment`, `POST …/confirm` = `sample_order.confirm`. Tanpa izin itu
// pekerjaannya tetap tampil dan meja menyebut siapa yang berhak (`_butuh`).
const BATAL_STATUS = ["waiting_approval", "approved"];
const KERJA = {
  bayar_sampel: { nama: "Setujui pembayaran", izin: ["sample_order", "approve_payment"] },
  siap_gudang: { nama: "Teruskan ke gudang", izin: ["sample_order", "confirm"] },
};
export function barisSample(queues, perms) {
  const batal = can(perms, "sample_order", "cancel");
  return (Array.isArray(queues) ? queues : []).map((q) => (!KERJA[q.id] ? q : {
    ...q, rows: (Array.isArray(q.rows) ? q.rows : []).map((r) => ({
      ...r,
      ...(can(perms, ...KERJA[q.id].izin) ? {} : { action_kind: "open", _butuh: { izin: [KERJA[q.id].izin], nama: KERJA[q.id].nama, mati: true } }),
      ...(batal && BATAL_STATUS.includes(r.status) ? { _moreActions: [...(r._moreActions || []), { label: "Batalkan", row: { ...r, action: "Batalkan", action_kind: "cancel_sample" } }] } : {}),
    })),
  }));
}

const sampleLink = (row) => ({ view: "sample-orders", nav_id: "sample-orders", focus_type: "sample_order",
  focus_id: row.ref_id, number: row.number });

export default function SampleAdminDesk({ currentUser, selectedEntity = "all", onOpenDocument }) {
  const perms = currentUser?.permissions || {};
  const nav = useAppNav();
  const { data, loading, error, setError, muat, muatDiam, selesai, proses, pakai, onAktif, tick } = useMeja({ ambil: sampleDesk, selectedEntity, galatMuat: "Gagal memuat Meja Sample.", topik: TOPIK });
  const [busyRef, setBusyRef] = useState("");
  const open = (link) => { markDeskReturn(DESK_KEY); onOpenDocument?.(link); };

  async function jalankan(row, queue) {
    if (row.action_kind !== "cancel_sample") { open(sampleLink(row)); return; }
    const alasan = await askReason({ title: `Batalkan pesanan sample ${row.number}?`, reasonLabel: "Alasan pembatalan", reasonMinLength: 5, confirmLabel: "Batalkan pesanan" });
    if (alasan === null) return;   // dialog ditutup → tanpa panggilan
    setBusyRef(row.ref_id);
    try {
      await cancelSampleOrder(row.ref_id, alasan);
      await selesai(`${row.number} dibatalkan.`, row, queue);
    } catch (e) {   // mis. sudah diputuskan orang lain (409): meja dimuat ulang dulu (sukses memuat mengosongkan galat), baru pesan server
      await muatDiam();
      setError(apiErrorText(e, "Gagal membatalkan pesanan sample."));
    } finally { setBusyRef(""); }
  }

  const isiKerja = useCallback((row, queue) => {
    if (row.action_kind === "confirm") {
      return <ReleaseToWarehouseDialog key={row.ref_id} mode="forward" onClose={() => {}} onGagal={muatDiam} run={() => confirmSampleOrder(row.ref_id)}
        order={{ id: row.ref_id, number: row.number, title: row.title, entity_id: row.entity_id || "", order_lines: row.order_lines || [] }}
        onDone={(r) => selesai(`${row.number} diteruskan ke gudang, ${r?.tasks_created ?? ""} tugas potong dibuat.`.replace(",  ", ", "), row, queue)} />;
    }
    if (row.action_kind === "approve_payment") {
      const ulang = row.sample_payment_status === "reapproval_required" || row.badge === "persetujuan ulang";
      return <SamplePaymentApproveDialog key={row.ref_id} onClose={() => {}} onStale={muatDiam}
        order={{ id: row.ref_id, number: row.number, title: row.title, sample_billing: row.sample_billing, grand_total: row.grand_total, paid_total: row.paid_total,
          sample_payment_status: row.sample_payment_status || (ulang ? "reapproval_required" : "") }}
        // F-15 — persetujuan ULANG (tagihan berubah lebih dari toleransi sesudah dipotong): kiriman sample dilepas
        onDone={() => selesai(ulang ? `${row.number}: tagihan baru disetujui. Kiriman sample dilepas.` : `${row.number}: pembayaran sample disetujui. Kini siap diteruskan ke gudang.`, row, queue)} />;
    }
    return null;
  }, [selesai, muatDiam]);

  const split = splitPantau(barisSample(data?.queues, perms));
  const jumlah = split.antrean.reduce((n, q) => n + (Number(q.count) || 0), 0);
  const aksiBaris = (row, queue) => susunAksi({ row, queue, inPlace: IN_PLACE, sibukRef: busyRef, pemegang: data?.pemegang, jalankan });
  const lanjut = [
    { id: "pesanan", view: "sample-orders", ikon: Scissors, nama: "Pesanan sample", ket: "Lihat semua tahap, juga yang sedang dipotong" },
    { id: "rnd", view: "rnd-samples", ikon: Palette, nama: "Sample R&D", ket: "Putaran sample dan labdip untuk barang baru" },
    { id: "kotak", view: "my-desk", ikon: ClipboardCheck, nama: "Kotak Kerja", ket: "Tugas dan titipan dari rekan kerja" },
  ].filter((x) => nav.canOpen(x.view)).map((x) => ({ ...x, onClick: () => nav.go(x.view) }));

  const antrean = loading && !data ? <MejaMemuat testId={`${P}-loading`} />
    : !data ? null
      : split.antrean.length === 0 ? <EmptyState testId={`${P}-empty`} title="Belum ada antrean untuk akun Anda." text="Peran Anda belum diberi izin untuk pekerjaan di meja ini. Minta Admin menambahkannya." />
        : (
          <MejaKerja key={selectedEntity} pt={selectedEntity} deskKey={DESK_KEY} testPrefix={P} queues={split.antrean} kelompok={data.kelompok} proses={proses} onPakai={pakai} isiKerja={isiKerja} aksiBaris={aksiBaris} currentUser={currentUser}
            onAction={jalankan} onOpenFull={(row) => open(sampleLink(row))} onAktif={onAktif}
            kosong={{ teks: "Tidak ada sample yang menunggu disetujui atau diteruskan ke gudang. Pekerjaan baru muncul di sini sendiri.", lanjut }} />
        );
  const tracker = can(perms, "order", "view") && (
    <SoTrackerCard desk="sample_admin" selectedEntity={selectedEntity} testPrefix={P} refreshKey={tick} currentUser={currentUser}
      showRefresh={false} onOpen={(r) => open(soTrackerLink(r))} onOpenFull={(r) => open(soTrackerLink(r))} />
  );
  const pantau = tracker || split.pantau.length > 0 ? (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      {tracker}
      {split.pantau.length > 0 && <DeskQueueGrid queues={split.pantau} testPrefix={P} kartu={(q) => (
        <DeskQueueCard key={q.id} queue={q} loading={loading} testPrefix={P} stateKey={`${DESK_KEY}:${q.id}`} inPlace={IN_PLACE} currentUser={currentUser}
          onAction={jalankan} onOpenFull={(row) => open(sampleLink(row))} />)} />}
    </div>
  ) : null;

  return (
    <div data-testid="sample-desk" className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <ErrorNotice message={error} onRetry={() => muat()} onDismiss={() => setError("")} testId={`${P}-error`} />
      <DeskFrame deskKey={DESK_KEY} testPrefix={P} help={HELP} notMine={data?.not_my_desk || []} jumlah={jumlah}
        antrean={antrean} pantau={pantau} ready={!loading} onReload={muatDiam} />
    </div>
  );
}
