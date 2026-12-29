import { useState } from "react";
import { CalendarPlus, ExternalLink, PackageCheck, PackageOpen, PackagePlus, Send } from "lucide-react";
import Button from "../../components/Button";
import RowMenu from "../../components/RowMenu";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime } from "../../utils/formatters";
import { sisaWaktu } from "../../utils/keepPending";
import { SYARAT_PERIKSA } from "../../utils/periksaPesanan";
import { canCurrent } from "../../config/roles";
import { kirimTahan, lepasSemuaRoll, pesanUlang } from "../orders/lepasRoll";
import { releaseMessage, reviewRelease, submitOrderForApproval } from "./workDeskApi";
import ReleaseToWarehouseDialog from "./ReleaseToWarehouseDialog";

/**
 * Aksi atas barang yang ditahan: Perpanjang, Jadikan pesanan jalan, Pesan ulang, dan Lepas semua roll. Semuanya lewat pintu pesanan yang sudah ada dan
 * ditolak server dengan kalimat jelas bila orang lain lebih dulu (batas atau status pesanannya sudah berubah).
 */
export function useAksiKeep({ onSelesai, setGagal, wewenang }) {
  const [sibuk, setSibuk] = useState("");
  const [lepasGudang, setLepasGudang] = useState(null);
  // `jalan` = syarat "Periksa & lepas ke gudang" di server (PP-02); tanpa itu, yang boleh mengubah pesanan mengajukannya.
  const lepasBoleh = canCurrent("inventory", "pegging");   // PP-28 — izin yang sama dengan Lepas roll di rincian pesanan
  const ubah = canCurrent("order", "update"), jalan = SYARAT_PERIKSA.every(([r, a]) => canCurrent(r, a)) && wewenang?.boleh !== false;

  const kerjakan = async (r, fn, gagal) => {
    if (sibuk) return;
    setSibuk(r.order_id); setGagal("");
    try { await fn(); } catch (e) { setGagal(apiErrorText(e, gagal)); }
    // Dimuat ulang juga sesudah ditolak: penolakan berarti keadaan di layar sudah lama.
    finally { setSibuk(""); onSelesai(); }
  };

  const perpanjang = (r) => kerjakan(r, async () => {
    const { data } = await kirimTahan(r.order_id, { batas_lama: r.sampai || "" });
    notifySuccess(`${r.number} diperpanjang`, `Barangnya ditahan sampai ${formatDateTime(data.sampai)}.`);
  }, "Batas tahan belum diperpanjang.");

  const lepas = (r) => kerjakan(r, () => lepasSemuaRoll({ ...r, id: r.order_id }), "Rollnya belum dilepas.");
  const tahanLagi = (r) => kerjakan(r, () => pesanUlang({ id: r.order_id, number: r.number }), "Barangnya belum dipesan ulang.");

  const ajukan = async (r) => {
    const ok = await askConfirm({ title: `Jadikan ${r.number} pesanan jalan?`, confirmLabel: "Ajukan",
      message: "Pesanannya diajukan untuk disetujui. Sesudah itu masih diperiksa Admin Sales sebelum masuk gudang." });
    if (!ok) return;
    await kerjakan(r, async () => {
      const so = await submitOrderForApproval(r.order_id);
      notifySuccess(`${r.number} diajukan`, so?.status === "approved" ? "Sudah disetujui. Berikutnya diperiksa dan dilepas ke gudang oleh Admin Sales."
        : "Menunggu persetujuan. Sesudah disetujui, Admin Sales memeriksa dan melepasnya ke gudang.");
    }, "Pesanannya belum diajukan.");
  };

  const jalankan = (r) => {
    if (jalan && r.bisa?.lepas_gudang) return () => setLepasGudang(r);
    if (ubah && r.bisa?.ajukan) return () => ajukan(r);
    return null;
  };

  const dialog = lepasGudang && (
    <ReleaseToWarehouseDialog testId="keep-lepas-gudang"
      order={{ id: lepasGudang.order_id, number: lepasGudang.number, title: lepasGudang.customer_name, entity_id: lepasGudang.entity_id }}
      run={() => reviewRelease(lepasGudang.order_id)} onClose={() => setLepasGudang(null)}
      onDone={(hasil) => { notifySuccess(releaseMessage(hasil, lepasGudang.number)); setLepasGudang(null); onSelesai(); }} />
  );

  /** Tombol satu baris: aksi yang paling mungkin dipakai di luar, sisanya di menu. */
  const tombol = (r, { tp, onBuka }) => {
    const mulai = jalankan(r), boleh = ubah && r.bisa?.perpanjang, ulang = ubah && r.pesan_ulang;
    const mendesak = boleh && sisaWaktu(r).nada;
    const utama = mendesak || (boleh && !mulai) ? "perpanjang" : mulai ? "jalan" : "";
    return (
      <span className="inline-flex items-center justify-end gap-1.5">
        {utama === "perpanjang" && <Button kecil icon={CalendarPlus} sibuk={sibuk === r.order_id} testId={`${tp}-perpanjang-${r.order_id}`} onClick={() => perpanjang(r)}>Perpanjang</Button>}
        {utama === "jalan" && <Button kecil icon={jalan ? PackageCheck : Send} sibuk={sibuk === r.order_id} testId={`${tp}-jalankan-${r.order_id}`} onClick={mulai}>Jadikan pesanan jalan</Button>}
        <RowMenu label={`Aksi lain ${r.number}`} testId={`${tp}-menu-${r.order_id}`} items={[
          boleh && utama !== "perpanjang" && { key: "perpanjang", label: "Perpanjang", icon: CalendarPlus, testId: `${tp}-perpanjang-${r.order_id}`, onClick: () => perpanjang(r) },
          mulai && utama !== "jalan" && { key: "jalan", label: "Jadikan pesanan jalan", icon: jalan ? PackageCheck : Send, testId: `${tp}-jalankan-${r.order_id}`, onClick: mulai },
          onBuka && { key: "buka", label: "Buka pesanan", icon: ExternalLink, testId: `${tp}-buka-${r.order_id}`, onClick: () => onBuka(r.order_id, r.number) },
          ulang && { key: "ulang", label: "Pesan ulang barangnya", icon: PackagePlus, testId: `${tp}-ulang-${r.order_id}`, onClick: () => tahanLagi(r) },
          lepasBoleh && r.bisa?.lepas && { key: "lepas", label: "Lepas semua roll", icon: PackageOpen, bahaya: true, testId: `${tp}-lepas-${r.order_id}`, onClick: () => lepas(r) },
        ]} />
      </span>
    );
  };
  return { tombol, dialog, jalan };
}
