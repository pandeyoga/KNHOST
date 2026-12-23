import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";

/**
 * DormancyBadge — lencana kartu 360: "Tanpa belanja {hari} hari — menunggu keputusan" bila toko punya kasus terbuka
 * (`GET /customers/{id}/dormancy-case`, terbaca juga oleh sales pemegang). Tanpa kasus / galat → tidak tampil.
 */
export default function DormancyBadge({ customerId }) {
  const [kasus, setKasus] = useState(null);
  useEffect(() => {
    let aktif = true;
    setKasus(null);
    if (customerId) {
      Promise.resolve(axios.get(`${API}/customers/${customerId}/dormancy-case`))
        .then((r) => { if (aktif) setKasus(r?.data || null); })
        .catch(() => { if (aktif) setKasus(null); });
    }
    return () => { aktif = false; };
  }, [customerId]);
  if (!kasus) return null;
  return (
    <span data-testid="dormancy-badge" className="status-pill status-pending whitespace-nowrap">
      Tanpa belanja {kasus.days_without_order} hari — menunggu keputusan
    </span>
  );
}
