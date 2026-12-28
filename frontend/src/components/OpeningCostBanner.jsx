/** Pengingat di beranda: jumlah roll stok awal / Barang Masuk Manual yang belum punya harga pokok, untuk yang boleh melihat harga pokok
 *  (GUDANG-1, U08). Hilang sendiri begitu semuanya terisi. Isinya dikerjakan di Buku Besar › Harga Pokok Stok, bukan di layar gudang. */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { canCurrent } from "../config/roles";
import { formatQty } from "../utils/formatters";
import Button from "./Button";

export default function OpeningCostBanner({ onNavigate, selectedEntity }) {
  const [total, setTotal] = useState(0);
  const boleh = canCurrent("costing", "view");
  useEffect(() => {
    if (!boleh) return;
    axios.get(`${API}/finance/harga-pokok/ringkas`).then((r) => setTotal(r.data?.total || 0)).catch(() => setTotal(0));
  }, [selectedEntity, boleh]);
  if (!total) return null;
  return (
    <div data-testid="opening-cost-banner" className="notice-bar warning flex-wrap !items-center">
      <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
      <span className="min-w-[200px] flex-1">
        <b data-testid="opening-cost-banner-count">{formatQty(total)}</b> roll belum punya harga pokok. Laba dan nilai persediaan belum benar sampai semuanya diisi.
      </span>
      <span className="kn-notice-actions ml-auto">
        <Button jenis="teks" testId="opening-cost-banner-goto" onClick={() => onNavigate?.("stock-cost")}>Isi harga pokok</Button>
      </span>
    </div>
  );
}
