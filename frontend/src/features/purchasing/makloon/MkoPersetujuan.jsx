/**
 * G1-H — persetujuan order makloon: siapa yang ditunggu, kenapa, dan tombol putusannya. Batas dan jenjangnya sama dengan
 * permintaan pembelian; `approval` dinilai server untuk pengguna ini (GET /makloon-orders/{id}).
 */
import { useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency } from "../../../utils/formatters";
import Button from "../../../components/Button";
import { approveMakloonOrder, kabarOrder, rejectMakloonOrder } from "../../approvals/approvalsMatrixApi";

const DITOLAK = { mitra: "mitra dan ongkos langkah kembali seperti sebelumnya", ongkos: "ongkos yang diketik tidak dipakai",
  jumlah_bahan: "bahan dikirim sebanyak rencana semula", ongkos_kontrak: "ongkos menurut kontraknya tidak dipakai, jadi mitra, kontrak, atau ongkosnya perlu dibetulkan dulu" };
/** Pengajuan dari nilai yang diketik di satu langkah: langkah itu boleh diulang dengan nilai yang benar. */
export const bolehDiulang = (order, seq) => ["ongkos", "jumlah_bahan", "ongkos_kontrak"].includes(order?.approval?.kind) && order.approval.seq === seq;

export default function MkoPersetujuan({ order, onDone, onError }) {
  const [sibuk, setSibuk] = useState(false);
  const p = order.approval;
  if (!p) return null;
  const baru = p.kind === "order_baru";
  const putuskan = async (fn) => {
    setSibuk(true);
    try { onDone(kabarOrder(await fn())); } catch (e) { onError(apiErrorText(e, "Keputusan gagal disimpan.")); } finally { setSibuk(false); }
  };
  const setujui = async () => {
    const ok = await askConfirm({ title: `Setujui ${order.mko_number}?`, confirmLabel: "Setujui",
      message: `Nilainya ${formatCurrency(p.amount)}. ${baru ? "Sesudah disetujui, bahannya dicadangkan dan bisa dikirim ke mitra." : "Sesudah disetujui, ordernya bisa dilanjutkan."}` });
    if (ok) putuskan(() => approveMakloonOrder(order.id, {}));
  };
  const tolak = async () => {
    const notes = await askReason({ title: `Tolak ${order.mko_number}?`, reasonLabel: "Alasan penolakan", confirmLabel: "Tolak", danger: true,
      message: baru ? "Order ini dibatalkan. Bahannya belum dicadangkan atau dikirim." : `Order tetap berjalan: ${DITOLAK[p.kind]}.` });
    if (notes !== null) putuskan(() => rejectMakloonOrder(order.id, { notes }));
  };
  return (
    <section data-testid="mko-persetujuan">
      <div className="notice-bar warning">
        <div className="min-w-0 flex-1">
          <p><b>Menunggu persetujuan {p.waiting_for}.</b> {p.note}.</p>
          <p className="tabular-nums" data-testid="mko-persetujuan-nilai">Nilai order {formatCurrency(p.amount)}{Number(p.from_amount) > 0 ? `, sebelumnya ${formatCurrency(p.from_amount)}` : ""} (bahan dan jasa). Diajukan {p.by || "sistem"}.</p>
          <p>Bahan belum bisa dikirim dan hasil belum bisa diterima sampai disetujui.{p.message ? ` ${p.message}` : ""}</p>
        </div>
      </div>
      {(p.can_approve || p.can_reject) && (
        <div className="mt-2 flex flex-wrap gap-2">
          {p.can_reject && <Button kecil jenis="bahaya" icon={XCircle} disabled={sibuk} testId="mko-tolak" onClick={tolak}>Tolak</Button>}
          {p.can_approve && <Button kecil jenis="utama" icon={CheckCircle2} disabled={sibuk} testId="mko-setujui" onClick={setujui}>Setujui</Button>}
        </div>
      )}
    </section>
  );
}
