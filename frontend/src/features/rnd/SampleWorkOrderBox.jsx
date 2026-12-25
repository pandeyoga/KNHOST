/**
 * UAT 24 Okt — P3.2 cetak SURAT PERINTAH KERJA sampel per supplier peserta (PDF memuat warna + Pantone /
 * konstruksi / gambar pattern PNG cetak), dan P4.3 kelompok labdip multi-warna (saudara per warna + kirim semua).
 */
import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import Button from "../../components/Button";
import axios, { API } from "../../services/apiClient";
import { renderErrorText } from "../documents/docTypesAccess";
import { Bagian } from "../purchasing/daftarBagian";
import { sampleStatusMeta } from "./rndMeta";

export async function openWorkOrder(sampleId, supplierId) {
  const r = await axios.get(`${API}/pdf/render/md_sample_work_order/${sampleId}`,
    { params: { supplier_id: supplierId, download: false }, responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export default function SampleWorkOrderBox({ sample, onOpenSample, onSendBatch, canSubmit, onError }) {
  const parts = sample.participants || [];
  const [siblings, setSiblings] = useState([]);
  useEffect(() => {
    if (!sample.color_batch_id) { setSiblings([]); return; }
    axios.get(`${API}/rnd/samples`, { params: { color_batch_id: sample.color_batch_id, limit: 50 } })
      .then((r) => setSiblings((r.data?.items || []).sort((a, b) => (a.color_batch_index || 0) - (b.color_batch_index || 0))))
      .catch(() => setSiblings([]));
  }, [sample.color_batch_id, sample.id, sample.status]);
  const print = async (sid) => {
    try { await openWorkOrder(sample.id, sid); } catch (e) { onError?.(await renderErrorText(e, "Surat perintah belum bisa dibuat.")); }
  };
  const HASIL = (s) => (s.status === "decided" ? `Pemenang ${s.decision?.supplier_name || "dipilih"}` : sampleStatusMeta(s).label);
  return (
    <>
      {parts.length > 0 && (
        <Bagian judul="Surat perintah kerja" testId="sample-work-orders">
          <div className="flex flex-wrap gap-2">
            {parts.map((p) => <Button key={p.supplier_id} icon={Printer} testId={`sample-wo-print-${p.supplier_id}`} onClick={() => print(p.supplier_id)}>{p.supplier_name ? `Cetak untuk ${p.supplier_name}` : "Cetak surat"}</Button>)}
          </div>
        </Bagian>
      )}
      {sample.color_batch_id && (
        <Bagian judul={`Warna ${sample.color_batch_index} dari ${sample.color_batch_size}`} testId="sample-color-batch"
          kanan={canSubmit && onSendBatch && siblings.some((s) => ["draft", "sent", "in_progress"].includes(s.status)) && (
            <Button kecil testId="sample-batch-send" onClick={onSendBatch}>Kirim semua warna</Button>)}>
          <ul className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
            {siblings.map((s) => (
              <li key={s.id}>
                <button type="button" disabled={s.id === sample.id} data-testid={`sample-batch-${s.id}`} onClick={() => onOpenSample?.(s.id)}
                  className={`flex w-full items-center gap-2 py-2 text-left ${s.id === sample.id ? "font-semibold" : "hover:bg-kn-neutral-soft"}`}>
                  <span className="inline-block h-3 w-3 shrink-0 rounded-full border border-kn-divider" style={{ background: s.color_target?.hex || "#fff" }} />
                  <span className="min-w-0 flex-1 truncate">{s.number}, {s.color_target?.name || "tanpa nama warna"}</span>
                  <span className="shrink-0 text-kn-text-2">{HASIL(s)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Bagian>
      )}
    </>
  );
}
