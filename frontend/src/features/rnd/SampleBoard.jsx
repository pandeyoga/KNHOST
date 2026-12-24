/**
 * SampleBoard — mode **Papan** layar Sample R&D: satu kolom per tahap yang masih berjalan.
 * G7-L2 — lebar kolom dibagi rata (kartu tidak lagi keluar dari kolomnya); di HP kolom bersusun ke bawah dan yang kosong
 * tidak ditampilkan, jadi tidak ada gulir ke samping.
 */
import { SAMPLE_BOARD_ACTIVE, SAMPLE_BOARD_ORDER, SAMPLE_STATUS_META } from "./rndMeta";
import SampleBoardCard from "./SampleBoardCard";

export default function SampleBoard({ rows, types, statusFilter, onOpen, onShowList }) {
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
      <div data-testid="rnd-samples-board" style={{ "--kolom": cols.length }}
        className="grid grid-cols-[minmax(0,1fr)] gap-2 lg:[grid-template-columns:repeat(var(--kolom),minmax(0,1fr))]">
        {cols.map((s) => {
          const list = grouped[s] || [];
          return (
            <section key={s} data-testid={`rnd-samples-col-${s}`}
              className={`min-w-0 rounded-lg bg-kn-neutral-soft p-2 ${list.length ? "" : "hidden lg:block"}`}>
              <h3 className="mb-2 flex items-center justify-between gap-2 text-fs-14 font-semibold">
                <span className="min-w-0 truncate">{(SAMPLE_STATUS_META[s] || { label: s }).label}</span>
                <span data-testid={`rnd-samples-col-count-${s}`} className="shrink-0 tabular-nums text-kn-text-2">{list.length}</span>
              </h3>
              <div className="grid grid-cols-[minmax(0,1fr)] gap-2">
                {list.map((r) => <SampleBoardCard key={r.id} s={r} types={types} onOpen={() => onOpen(r.id)} />)}
                {list.length === 0 && <p className="text-fs-14 text-kn-text-2">Kosong</p>}
              </div>
            </section>
          );
        })}
      </div>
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
