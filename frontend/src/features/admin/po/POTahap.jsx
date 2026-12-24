/**
 * POTahap — tahap pengerjaan satu PO (dulu Papan PO per Lini, digabung ke jendela PO di G7-L2).
 * Urutannya dari master lini. Tahap yang dihitung sendiri dari bukti (mis. inspeksi) tidak bisa ditandai: tombolnya mati dan
 * menyebut sebabnya.
 */
import { useState } from "react";
import StatusBadge from "../../../components/StatusBadge";
import { STAGE_STATUS_LABEL, longDateTime } from "../../purchasing/poBoardApi";
import PoStageModal from "../../purchasing/PoStageModal";

const NADA = { pending: "neutral", in_progress: "info", done: "success" };

export default function POTahap({ papan, bolehUbah = false, onSaved }) {
  const [pilih, setPilih] = useState(null);
  const tahap = papan?.stages || [];
  return (
    <section data-testid="po-tahap">
      <h4 className="mb-1.5 text-fs-14 font-semibold">Tahap pengerjaan</h4>
      {!tahap.length && <p className="text-fs-14 text-kn-text-2">Belum ada: barang di PO ini belum digolongkan ke lini mana pun.</p>}
      <ol className="divide-y divide-kn-row">
        {tahap.map((st) => (
          <li key={st.code} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-fs-14" data-testid={`po-tahap-baris-${st.code}`}>
            <span className="min-w-[130px] font-semibold sm:w-56">{st.label}</span>
            <StatusBadge tone={NADA[st.status] || "neutral"} label={STAGE_STATUS_LABEL[st.status] || st.status} />
            <span className="min-w-0 flex-1 truncate text-fs-12 text-kn-text-2">
              {[st.by, st.at && longDateTime(st.at), st.note && `“${st.note}”`].filter(Boolean).join(" · ") || (st.locked ? st.locked_reason : "")}
            </span>
            {bolehUbah && (
              <button type="button" className="secondary-button btn-xs" data-testid={`po-board-stage-${papan.po_id}-${st.code}`}
                disabled={st.locked} title={st.locked ? st.locked_reason : `Ubah tahap ${st.label}`} onClick={() => setPilih(st)}>Ubah tahap</button>
            )}
          </li>
        ))}
      </ol>
      <PoStageModal open={!!pilih} row={papan} stage={pilih} onClose={() => setPilih(null)} onSaved={onSaved} />
    </section>
  );
}
