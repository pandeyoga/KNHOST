/**
 * KembalikanRetur (G4-B) — barang retur yang ditolak dan masih kita pegang diserahkan lagi ke pelanggan. Satu tombol untuk komputer,
 * HP gudang, dan HP sales; surat jalan kembalinya terbit saat dicatat. Hanya tampil bila barangnya memang harus kembali
 * (`posisi.kunci`) dan akunnya boleh mencatat barang retur.
 */
import { useState } from "react";
import { RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { can } from "../../../config/roles";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";

export const harusKembali = (ret) => ret?.posisi?.kunci === "kembalikan";

export default function KembalikanRetur({ ret, user, onSelesai, hp = false, testId = "return-send-back" }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const boleh = can(user?.permissions, "sales_return", "update") || can(user?.permissions, "wms", "scan");
  if (!harusKembali(ret) || !boleh) return null;
  const kembalikan = async () => {
    const note = await askReason({ title: `Barang retur ${ret.number} sudah diserahkan ke pelanggan?`,
      description: `Dicatat sebagai diserahkan lagi ke ${ret.customer_name || "pelanggan"}. Surat jalan kembalinya terbit otomatis.`,
      confirmLabel: "Catat dikembalikan", reasonLabel: "Catatan serah terima", reasonPlaceholder: "Contoh: diambil Pak Dadang di gudang" });
    if (note === null) return;
    setSibuk(true); setGalat("");
    try {
      const r = await axios.post(`${API}/sales-returns/${ret.id}/kembalikan`, { note });
      notifySuccess("Barang dicatat kembali ke pelanggan", `Surat jalan ${r.data.shipment_no}`); await onSelesai?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum tercatat. Coba lagi.")); } finally { setSibuk(false); }
  };
  return (
    <div className="mb-3 space-y-2">
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-error`} />
      <Button icon={RotateCcw} className={hp ? "btn-touch w-full" : ""} sibuk={sibuk} onClick={kembalikan} testId={testId}>Kembalikan ke pelanggan</Button>
    </div>
  );
}
