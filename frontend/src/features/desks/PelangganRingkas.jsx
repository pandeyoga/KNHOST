/**
 * PelangganRingkas — siapa pelanggan ini dan seberapa aktif, sebelum sales-nya ditetapkan (Meja Admin Sales). Data dari kartu pelanggan
 * (`GET /customers/{id}/360`, izin `customer.view`); nilai belanja mengikuti izin yang sama dengan kartunya. Pembaca yang tidak boleh membuka
 * kartunya hanya melihat keterangan barisnya.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { formatCurrency, formatDate, isMasked } from "../../utils/formatters";
import { CustomerCardLink } from "../finance/cards/partyCards";
import { Pasangan } from "./meja/bagianKerja";

const alamatUtama = (c) => { const a = (c.addresses || []).find((x) => x.is_primary) || (c.addresses || [])[0]; return a ? [a.address, a.city].filter(Boolean).join(", ") : c.city; };

export default function PelangganRingkas({ id, nama, kota, perms, testPrefix = "desk" }) {
  const boleh = can(perms, "customer", "view");
  const [c, setC] = useState(null);
  useEffect(() => {
    let hidup = true;
    setC(null);
    if (boleh && id) axios.get(`${API}/customers/${id}/360`).then((r) => { if (hidup) setC(r.data && typeof r.data === "object" ? r.data : null); }).catch(() => {});
    return () => { hidup = false; };
  }, [id, boleh]);
  const s = c?.stats || {};
  const terakhir = (c?.order_history || [])[0];
  return (
    <div data-testid={`${testPrefix}-customer-panel`}>
      <Pasangan isi={[
        { nama: "Pelanggan", nilai: <CustomerCardLink id={id} name={nama} perms={perms} testId={`${testPrefix}-customer-card-link`} /> },
        { nama: "Kontak", nilai: c && [c.pic_name, c.phone].filter(Boolean).join(", ") },
        { nama: "Alamat", nilai: (c && alamatUtama(c)) || kota },
        { nama: "Pesanan", nilai: c && (s.total_orders > 0 ? `${s.total_orders} pesanan${s.lifetime_value || isMasked(s.lifetime_value) ? `, ${formatCurrency(s.lifetime_value)}` : ""}` : "Belum pernah pesan") },
        { nama: "Terakhir pesan", nilai: s.last_order_date && [formatDate(s.last_order_date), s.last_order_number].filter(Boolean).join(", ") },
        { nama: "Dilayani", nilai: terakhir?.sales_name && `${terakhir.sales_name}, di pesanan terakhirnya` },
      ]} />
    </div>
  );
}
