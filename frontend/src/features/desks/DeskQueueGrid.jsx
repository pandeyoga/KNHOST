/**
 * DeskQueueGrid — susunan kartu antrean setiap meja: antrean berisi dulu (paling mendesak di depan, `splitDeskQueues`), lalu
 * antrean kosong sebagai kotak ringkas (nama, 0), supaya orang tetap melihat semua antrean mejanya tanpa memakan layar sebesar kartu berisi.
 *   <DeskQueueGrid queues={antrean} testPrefix="desk" kartu={(q) => <DeskQueueCard … />} />
 */
import { CheckCircle2 } from "lucide-react";
import { splitDeskQueues } from "../sales_admin/deskQueueOrder";
import { DESK_GRID_CLASS } from "./DeskFrame";

export default function DeskQueueGrid({ queues, testPrefix, kartu }) {
  const { filled, empty } = splitDeskQueues(queues);
  return (
    <div className="grid gap-3">
      {filled.length > 0 && <div className={DESK_GRID_CLASS}>{filled.map(kartu)}</div>}
      {empty.length > 0 && (
        <section data-testid={`${testPrefix}-kosong`} aria-label="Antrean tanpa pekerjaan">
          <h3 className="mb-2 text-fs-13 font-semibold text-kn-text-2">
            {filled.length > 0 ? `Sudah bersih (${empty.length})` : "Semua antrean bersih, tidak ada yang perlu dikerjakan."}
          </h3>
          <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {empty.map((q) => (
              <li key={q.id} data-testid={`${testPrefix}-queue-${q.id}`} title={q.hint || undefined} className="kn-antrean-nol">
                <CheckCircle2 size={18} className="text-kn-success-text" aria-hidden="true" />
                <span className="min-w-0 flex-1"><b className="truncate">{q.label}</b><small>Tidak ada yang menunggu</small></span>
                <span className="text-fs-14 font-bold tabular-nums text-kn-text-2">0</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
