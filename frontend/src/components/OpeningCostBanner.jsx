/** Pengingat: jumlah roll stok awal / Barang Masuk Manual yang belum ber-HPP (hilang sendiri saat semua terisi).
 *  ADAPTASI (B-5) — `GET /inventory/rolls-without-cost` kini juga memuat roll `acquired.via = manual_receipt`. */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../services/apiClient";

export default function OpeningCostBanner({ onNavigate, selectedEntity }) {
  const [total, setTotal] = useState(0);
  useEffect(() => {
    axios.get(`${API}/inventory/rolls-without-cost`, { params: { limit: 1 } })
      .then((r) => setTotal(r.data?.total || 0)).catch(() => setTotal(0));
  }, [selectedEntity]);
  if (!total) return null;
  return (
    <div data-testid="opening-cost-banner" className="notice-bar warning flex-wrap !items-center">
      <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
      <span className="min-w-[200px] flex-1">
        <b data-testid="opening-cost-banner-count">{total}</b> roll dari stok awal atau barang masuk manual belum punya HPP. Laba dan nilai persediaan belum benar sampai semuanya diisi.
      </span>
      <span className="kn-notice-actions ml-auto">
        <button type="button" data-testid="opening-cost-banner-goto" className="underline" onClick={() => onNavigate && onNavigate("operations")}>Lengkapi HPP</button>
      </span>
    </div>
  );
}
