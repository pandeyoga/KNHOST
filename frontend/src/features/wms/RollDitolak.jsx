/**
 * RollDitolak — G3-C: roll pesanan yang ditolak MD Quality atau gagal QC sesudah disiapkan gudang. Dipakai di daftar ambil, cek
 * muat, dan sebelum surat jalan terbit, di HP dan di web. Dua jalan keluar: ganti rollnya (gudang), atau kirim dengan alasan
 * (orang yang berizin melepas tahanan). Yang boleh berangkat ditentukan server.
 */
import { useState } from "react";
import { RefreshCw, Send } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { askConfirm, askReason } from "../../services/confirmService";
import { canCurrent } from "../../config/roles";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";

/** Tanda kecil di baris roll. */
export function TandaDitolak({ ditolak, testId }) {
  if (!ditolak) return null;
  return <StatusBadge tone={ditolak.izin ? "warning" : "danger"} testId={testId}>{ditolak.izin ? `${ditolak.label}, boleh dikirim` : ditolak.label}</StatusBadge>;
}

/** Kalimat hasil mengganti roll. */
export function kalimatGanti(h) {
  const satuan = h.unit || "";
  const baru = (h.ganti || []).map((x) => x.roll_no).filter(Boolean).join(", ");
  const pending = Number(h.pending) > 0 ? `${formatQty(h.pending)} ${satuan} menjadi Pending karena belum ada roll lain.`.replace("  ", " ") : "";
  return [baru && `Gantinya ${baru}.`, pending, `Kembalikan ${h.roll_no} ke rak.`].filter(Boolean).join(" ");
}

/** Roll picking list atau daftar ambil yang ditolak → isi `rolls` di bawah. */
export const dariDaftar = (rolls = []) => rolls.filter((r) => r.ditolak).map((r) => ({ ...r.ditolak, roll_id: r.roll_id || r.id, roll_no: r.roll_no }));

/** `rolls` = [{ roll_id, roll_no, label, alasan, izin }] dari server. */
export default function RollDitolak({ rolls = [], orderId, onBerubah, hp = false, testId = "roll-ditolak" }) {
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  if (!rolls.length) return null;
  const jalan = async (r, aksi, isi, kabar) => {
    setSibuk(`${r.roll_id}-${aksi}`); setGalat("");
    try {
      const { data } = await axios.post(`${API}/outbound/so/${orderId}/roll/${r.roll_id}/${aksi}`, isi);
      kabar(data);
      await onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); } finally { setSibuk(""); }
  };
  const ganti = async (r) => {
    if (!(await askConfirm({ title: `Ganti roll ${r.roll_no}?`, message: "Roll ini keluar dari pesanan dan gantinya dicarikan. Bila tidak ada roll lain yang cocok, bagiannya menjadi Pending.", confirmLabel: "Ganti roll" }))) return;
    await jalan(r, "ganti", undefined, (d) => notifySuccess(`Roll ${r.roll_no} diganti`, kalimatGanti(d)));
  };
  const kirim = async (r) => {
    const reason = await askReason({ title: `Kirim roll ${r.roll_no}?`, message: `${r.label}${r.alasan ? `: ${r.alasan}` : ""}. Alasan Anda tercatat bersama nama Anda.`, reasonLabel: "Kenapa boleh dikirim?", confirmLabel: "Boleh dikirim" });
    if (reason) await jalan(r, "izin-kirim", { reason }, () => notifySuccess(`Roll ${r.roll_no} boleh dikirim`));
  };
  const bisaGanti = canCurrent("wms", "update");
  const bisaKirim = canCurrent("inspection", "release") || canCurrent("md_quality", "decide");
  const tombol = hp ? "btn-touch flex-1" : "";
  const teks = hp ? "kn-hp-support" : "text-fs-12 text-kn-text-2";
  return (
    <section className="space-y-3 rounded-lg border border-kn-divider bg-white p-3" aria-label="Roll yang ditolak" data-testid={testId}>
      {rolls.map((r) => (
        <div key={r.roll_id} className="space-y-2" data-testid={`${testId}-${r.roll_no}`}>
          <p className="flex flex-wrap items-center gap-2"><b className={hp ? "kn-hp-info font-semibold" : "text-fs-13 text-kn-text"}>{r.roll_no}</b><TandaDitolak ditolak={r} testId={`${testId}-tanda-${r.roll_no}`} /></p>
          {r.alasan && <p className={teks}>{r.alasan}</p>}
          {r.izin ? <p className={teks} data-testid={`${testId}-izin-${r.roll_no}`}>Boleh dikirim, kata {r.izin.by || "atasan"}: {r.izin.reason}</p>
            : <p className={teks}>{bisaKirim ? "Surat jalan menunggu roll ini diganti atau diizinkan." : "Ganti rollnya, atau minta MD Quality atau manajer mengizinkannya dikirim."}</p>}
          <div className="flex flex-wrap gap-2">
            {bisaGanti && <Button kecil={!hp} className={tombol} icon={RefreshCw} sibuk={sibuk === `${r.roll_id}-ganti`} disabled={Boolean(sibuk)} onClick={() => ganti(r)} testId={`${testId}-ganti-${r.roll_no}`}>Ganti roll</Button>}
            {bisaKirim && !r.izin && <Button kecil={!hp} className={tombol} icon={Send} sibuk={sibuk === `${r.roll_id}-izin-kirim`} disabled={Boolean(sibuk)} onClick={() => kirim(r)} testId={`${testId}-kirim-${r.roll_no}`}>Kirim dengan alasan</Button>}
          </div>
        </div>))}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
    </section>
  );
}
