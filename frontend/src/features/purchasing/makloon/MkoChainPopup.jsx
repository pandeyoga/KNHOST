// G2-F (N10-05, O10-3) — satu tampilan rantai SPK terpisah per tahap (benang → greige → PFD/PFP → jadi) dengan posisi
// saat ini tiap SPK. Rantai ditelusuri server dari roll hasil SPK yang dikirim ke SPK berikutnya (bukan tebakan produk).
import { useEffect, useState } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import DetailPopup from "../../../components/DetailPopup";
import DocLink from "../../documents/preview/DocLink";
import StatusBadge from "../../../components/StatusBadge";
import { MKO_STATUS } from "../mkoStatus";
import { fetchChain } from "./makloonApi";
import { formatQty } from "../../../utils/formatters";

//: Nada lencana status SPK (kelas lama `MKO_STATUS.cls` → nada `StatusBadge`).
const NADA = { "pill-muted": "neutral", "pill-info": "info", "pill-warning": "warning", "pill-success": "success",
  "pill-danger": "danger" };
const LANGKAH_STATUS = { pending: "menunggu", issued: "di mitra", received: "diterima", cancelled: "batal" };

export default function MkoChainPopup({ mkoId, mkoNumber, perms, onClose }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let hidup = true;
    fetchChain(mkoId).then((j) => { if (hidup) setData(j); })
      .catch((e) => { if (hidup) setErr(e.response?.data?.detail || "Rantai SPK gagal dimuat."); });
    return () => { hidup = false; };
  }, [mkoId]);
  return (
    <DetailPopup open onClose={onClose} testId="mko-chain-popup" title={`Rantai proses — ${mkoNumber}`}
      subtitle="SPK yang hasilnya menjadi bahan SPK berikutnya, dari hulu ke hilir, dengan posisi saat ini.">
      {err ? <p className="text-fs-12 text-kn-danger-text" data-testid="mko-chain-error">{err}</p>
        : !data ? <p className="flex items-center gap-2 text-fs-12 text-kn-text-2"><Loader2 size={14} className="spin" /> Memuat rantai…</p>
        : (
          <ol className="grid gap-2" data-testid="mko-chain-nodes">
            {!data.tersambung && (
              <li className="text-fs-12 text-kn-text-2" data-testid="mko-chain-single">
                SPK ini belum tersambung ke SPK lain — bahan tidak berasal dari hasil SPK lain dan hasilnya belum dikirim
                ke SPK lain.
              </li>
            )}
            {data.nodes.map((n) => {
              const st = MKO_STATUS[n.status] || MKO_STATUS.draft;
              return (
                <li key={n.mko_id} data-testid={`mko-chain-node-${n.mko_id}`}
                  className={`rounded-lg border p-2.5 ${n.mko_id === mkoId ? "border-kn-action" : "border-kn-divider"}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="flex min-w-0 items-center gap-1.5 text-fs-13 font-semibold">
                      <StatusBadge tone="info" icon="tag" label={`Tahap ${n.tingkat + 1}`} />
                      <DocLink docType="makloon_order" docId={n.mko_id} number={n.mko_number} entityId={n.entity_id}
                        perms={perms} testId={`mko-chain-doc-${n.mko_id}`} className="font-mono" />
                    </p>
                    <StatusBadge status={n.status} label={st.label} tone={NADA[st.cls] || "neutral"}
                      testId={`mko-chain-status-${n.mko_id}`} />
                  </div>
                  <p className="mt-0.5 flex flex-wrap items-center gap-1 text-fs-12 text-kn-text-2">
                    {n.material_name} <ArrowRight size={11} /> {n.final_output_name || "—"}
                    {n.estimasi_akhir ? ` · est. hasil ${formatQty(n.estimasi_akhir)} ${n.final_output_unit || ""}` : ""}
                  </p>
                  <p className="mt-1 text-fs-12 font-semibold" data-testid={`mko-chain-pos-${n.mko_id}`}>{n.posisi}</p>
                  <p className="mt-0.5 text-fs-12 text-kn-text-2">
                    {n.langkah.map((s) => `${s.seq}. ${s.stage_label || "proses"} · ${s.makloon_name || "—"} (${LANGKAH_STATUS[s.status] || s.status})`).join("  →  ")}
                  </p>
                </li>
              );
            })}
            {data.tersembunyi > 0 && (
              <li className="text-fs-12 text-kn-text-2">{data.tersembunyi} SPK lain di rantai ini milik PT yang tidak bisa Anda buka.</li>
            )}
          </ol>
        )}
    </DetailPopup>
  );
}
