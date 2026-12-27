/**
 * SampleBoard — mode **Papan** layar Sample R&D: satu kolom per tahap yang masih berjalan.
 * Bentuknya `components/Papan` (kolom tetap tampil walau kosong; `kosong` = pesan di bawahnya).
 */
import Papan from "../../components/Papan";
import { SAMPLE_BOARD_ACTIVE, SAMPLE_BOARD_ORDER, SAMPLE_STATUS_META } from "./rndMeta";
import SampleBoardCard from "./SampleBoardCard";

export default function SampleBoard({ rows, types, statusFilter, onOpen, onShowList, kosong = null }) {
  const grouped = {};
  SAMPLE_BOARD_ORDER.forEach((s) => { grouped[s] = []; });
  (rows || []).forEach((r) => { (grouped[r.status] = grouped[r.status] || []).push(r); });
  // 23 Okt — saringan status di luar kolom aktif (mis. "Pemenang dipilih") → kolom status itu ikut tampil saat disaring.
  const tambahan = SAMPLE_STATUS_META[statusFilter] && !SAMPLE_BOARD_ACTIVE.includes(statusFilter);
  const cols = tambahan ? [...SAMPLE_BOARD_ACTIVE, statusFilter] : SAMPLE_BOARD_ACTIVE;
  const offBoard = (rows || []).filter((r) => !SAMPLE_BOARD_ACTIVE.includes(r.status) && r.status !== statusFilter);
  const offBoardText = Object.entries(offBoard.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {}))
    .map(([st, n]) => `${(SAMPLE_STATUS_META[st] || { label: st }).label}: ${n}`).join(", ");

  return (
    <>
      <Papan testId="rnd-samples-board" kolomTestId={(s) => `rnd-samples-col-${s}`} jumlahTestId={(s) => `rnd-samples-col-count-${s}`} kosong={kosong}
        kolom={cols.map((s) => ({ key: s, label: (SAMPLE_STATUS_META[s] || { label: s }).label,
          isi: (grouped[s] || []).map((r) => <SampleBoardCard key={r.id} s={r} types={types} onOpen={() => onOpen(r.id)} />) }))} />
      {/* Audit UI 24 Okt — papan hanya memuat kolom yang masih berjalan; sample selesai dulu "hilang" tanpa keterangan. */}
      {offBoard.length > 0 && (
        <p data-testid="rnd-samples-offboard-note" className="text-fs-14 text-kn-text-2">
          {offBoard.length} permintaan sudah selesai ({offBoardText}) dan tidak tampil di papan.{" "}
          <button type="button" className="link-button" data-testid="rnd-samples-offboard-open" onClick={onShowList}>Lihat di Daftar</button>
        </p>
      )}
    </>
  );
}
