/**
 * Cek UI UAT v3 (2026-10-21) — "Roll yang harus diambil" di panel Ambil & Kirim (Barang Keluar).
 * Dulu panel hanya punya kolom scan: staf harus mencetak Surat Pengambilan Barang di layar lain untuk tahu roll mana.
 * Kini roll teralokasi tampil (nomor, LOT, lokasi, panjang, sudah diambil/belum) + reservasi potong yang belum dipotong;
 * [Ambil] mengisi kolom scan dengan roll itu. Surat Pengambilan Barang tetap bisa dicetak dari sini.
 */
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Scissors } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import ErrorNotice from "../../components/ErrorNotice";
import { useLive, useLoadTurn } from "../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_WMS } from "./liveWmsTopics";
import RollDitolak, { TandaDitolak, dariDaftar } from "./RollDitolak";   // G3-C

// G3-A — `currentUser` diteruskan ke bar Surat Pengambilan Barang (tombol menurut izin).
export default function PickListPanel({ task, onPick, currentUser }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [nonce, setNonce] = useState(0);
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
    <div className="rounded-lg border border-[#EFF0F2] p-2" data-testid="outbound-pick-list">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <span className="text-[10.5px] font-bold uppercase tracking-wide text-[#6B6B73]">Roll yang harus diambil</span>
        {task.order_id && (
          <DocumentActionsBar docType="picking_list" sourceId={task.order_id} number={task.order_number}
                              label="Surat Pengambilan Barang" currentUser={currentUser} compact autoCheckSignature={false} />
        )}
      </div>
      {cuts.length > 0 && (
        <p className="mb-1 flex items-center gap-1 rounded bg-[#FFF7EC] px-2 py-1 text-[10.5px] text-[#8C4A00]" data-testid="outbound-pick-cuts">
          <Scissors size={11} /> Potong dulu: {cuts.map((c) => `${c.roll_no} (${formatQty(c.qty)} ${data.unit})`).join(", ")} —
          di <b>Lokasi Rak › Antrean Potong</b>: potong, cetak label roll anak, lalu scan/ketik label untuk verifikasi (tanpa RFID).
        </p>
      )}
      <div className="mb-2 empty:hidden"><RollDitolak rolls={dariDaftar(rolls)} orderId={task.order_id} onBerubah={() => load({ quiet: true })} testId="outbound-pick-ditolak" /></div>
      {rolls.length === 0 ? (
        <p className="text-[10.5px] text-[#8E8E93]">Belum ada roll teralokasi di gudang ini.</p>
      ) : (
        <ul className="divide-y divide-[#F2F3F5]">
          {rolls.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-2 py-1 text-[11px]" data-testid={`outbound-pick-roll-${r.roll_no}`}>
              <span>
                <b>{r.roll_no}</b> · LOT {r.lot || "—"} · lokasi {r.bin_code || r.location_code || "—"} · {formatQty(r.length_remaining)} {r.unit || data.unit}{" "}
                <TandaDitolak ditolak={r.ditolak} testId={`outbound-pick-ditolak-${r.roll_no}`} />
              </span>
              {r.ditolak && !r.ditolak.izin && !r.picked ? null : r.picked ? (
                <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[#1B7F4B]"><CheckCircle2 size={11} /> sudah diambil</span>
              ) : (
                <button type="button" className="secondary-button !py-0.5 !text-[10.5px]" data-testid={`outbound-pick-take-${r.roll_no}`}
                        onClick={() => onPick?.(r.roll_no)}>Ambil</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
