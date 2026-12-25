/**
 * DeskQueueGrid — susunan kartu antrean setiap meja: antrean berisi dulu (paling mendesak di depan, `splitDeskQueues`), lalu
 * antrean kosong DILIPAT menjadi satu kotak kecil berisi namanya saja, supaya tidak memakan layar sebesar kartu berisi.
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
        <section data-testid={`${testPrefix}-kosong`} className="border-t border-kn-divider pt-3">
          <h3 className="flex items-center gap-1.5 text-fs-13 font-semibold text-kn-text">
            <CheckCircle2 size={16} className="shrink-0 text-kn-success-text" aria-hidden="true" />
            {filled.length > 0 ? `Sudah bersih (${empty.length})` : "Semua antrean bersih, tidak ada yang perlu dikerjakan."}
          </h3>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            {empty.map((q) => (
              <li key={q.id} data-testid={`${testPrefix}-queue-${q.id}`} title={q.hint || undefined} className="text-fs-13 text-kn-text-2">{q.label}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
