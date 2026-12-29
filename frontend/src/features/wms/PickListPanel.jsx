/**
 * Cek UI UAT v3 (2026-10-21) — "Roll yang harus diambil" di panel Ambil & Kirim (Barang Keluar).
 * Dulu panel hanya punya kolom scan: staf harus mencetak Surat Pengambilan Barang di layar lain untuk tahu roll mana.
 * Kini roll teralokasi tampil (nomor, LOT, lokasi, panjang, sudah diambil/belum) + reservasi potong yang belum dipotong;
 * [Ambil] mengisi kolom scan dengan roll itu. Surat Pengambilan Barang tetap bisa dicetak dari sini.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { TandaQcRoll } from "../../components/QcStatusBadge";
import StatusBadge from "../../components/StatusBadge";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import RollDitolak, { TandaDitolak, dariDaftar } from "./RollDitolak";   // G3-C
import KabarQc, { KabarVersi } from "./outbound/KabarQc";   // GQ-1
import AksiRollAmbil from "./muat/AksiRollAmbil";   // PP-03 — batalkan pindaian, roll rusak

// G3-A — `currentUser` diteruskan ke bar Surat Pengambilan Barang (tombol menurut izin).
export default function PickListPanel({ task, onPick, currentUser }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [nonce, setNonce] = useState(0);
  const [galat, setGalat] = useState("");
  // DS-T9 — `{quiet}` (sinyal seketika: ambil di handheld, alokasi SO, potong reservasi): daftar diganti tanpa kedip,
  // gagal diam tidak menghapus daftar yang tampil. Giliran muat membuang jawaban tugas sebelumnya / yang sudah basi.
  const loadTurn = useLoadTurn();
  const taskId = task?.id;
  const load = useCallback(async (opts) => {
    if (!taskId) return;
    const turn = loadTurn(opts);
    if (!turn.quiet) setErr(null);
    try {
      const r = await axios.get(`${API}/outbound/tasks/${taskId}/pick-list`);
      if (turn.current()) { setData(r.data); setErr(null); }
    } catch (e) {
      if (turn.current() && !turn.quiet) { setData(null); setErr(e); }
    } finally { turn.end(); }
  }, [taskId, loadTurn]);
  useEffect(() => { load(); }, [load, task?.picked_qty, nonce]);
  useLive(LIVE_TOPICS_WMS.pickList, (o) => load(o), { enabled: Boolean(taskId), anyEntity: true });
  // 23 Okt — dulu galat muat membuat panel "Roll yang harus diambil" hilang tanpa jejak di tangan petugas pick.
  if (err) return <ErrorNotice message={err} onRetry={() => setNonce((n) => n + 1)} testId="outbound-pick-list-error" />;
  if (!data) return null;
  const rolls = data.rolls || [];
  const cuts = data.pending_cuts || [];
  return (
    <section className="grid gap-2" data-testid="outbound-pick-list">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-fs-14 font-bold">Roll yang harus diambil</h4>
        {task.order_id && (
          <DocumentActionsBar docType="picking_list" sourceId={task.order_id} number={task.order_number}
                              label="Surat Pengambilan Barang" currentUser={currentUser} compact autoCheckSignature={false} />
        )}
      </div>
      {cuts.length > 0 && (
        <p className="text-fs-14 text-kn-warning-text" data-testid="outbound-pick-cuts">
          Potong dulu {cuts.map((c) => `${c.roll_no} (${formatQty(c.qty)} ${data.unit})`).join(", ")} di tab Cutting, lalu cek labelnya.
        </p>
      )}
      <KabarVersi versi={data.tugas?.versi_warna} testId="outbound-pick-versi" />
      <KabarQc qc={data.qc} testId="outbound-pick-qc" />
      <div className="empty:hidden"><RollDitolak rolls={dariDaftar(rolls)} orderId={task.order_id} onBerubah={() => load({ quiet: true })} testId="outbound-pick-ditolak" /></div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="outbound-pick-galat" />
      <ResponsiveTable testId="outbound-pick" rows={rolls} rowKey="id" rowTestId={(r) => `outbound-pick-roll-${r.roll_no}`} empty="Belum ada roll yang disisihkan di gudang ini."
        actions={(r) => (
          <span className="inline-flex items-center gap-1.5">
            {r.ditolak && !r.ditolak.izin && !r.picked ? null
              : r.picked ? <StatusBadge tone="success" icon="check">Sudah diambil</StatusBadge>
                : <Button kecil testId={`outbound-pick-take-${r.roll_no}`} onClick={() => onPick?.(r.roll_no)}>Ambil</Button>}
            <AksiRollAmbil r={r} task={task} satuan={data.unit} onGalat={setGalat} onBerubah={() => load({ quiet: true })} testId="outbound-pick-aksi" />
          </span>)}
        columns={[
          { key: "roll_no", header: "Roll", mobile: "title", render: (r) => <span className="inline-flex items-center gap-1.5"><b>{r.roll_no}</b><TandaDitolak ditolak={r.ditolak} testId={`outbound-pick-ditolak-${r.roll_no}`} />{!r.ditolak && <TandaQcRoll qc={r.qc} testId={`outbound-pick-qc-${r.roll_no}`} />}</span> },
          { key: "lot", header: "Lot", mobile: "subtitle", render: (r) => r.lot || "Belum diisi" },
          { key: "rak", header: "Rak", mobile: "badge", render: (r) => r.bin_code || r.location_code || "Belum diisi" },
          { key: "panjang", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length_remaining)} ${r.unit || data.unit || ""}` },
        ]} />
    </section>
  );
}
