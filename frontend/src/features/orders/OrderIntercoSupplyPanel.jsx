import { useCallback, useEffect, useState } from "react";
import { Building2 } from "lucide-react";
import { Kotak } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { formatQty } from "../../utils/formatters";
import axios, { API } from "../../services/apiClient";

/**
 * OrderIntercoSupplyPanel — FASE E-9 (E9.2 · US23/US24) · "kekurangannya diambil dari PT mana".
 *
 * MENGAPA PANEL INI MENGAMBIL DATANYA SENDIRI
 * ===========================================
 * `interco_supply` adalah field TURUNAN: ia dihitung saat `GET /sales-orders/{id}`
 * dipanggil (menelusuri `interco_transactions.source_order_id` + status tugas gudang),
 * dan sengaja TIDAK disertakan pada respons DAFTAR supaya daftar pesanan tidak
 * menembak N+1 query tiap kali dibuka.
 *
 * Bug yang ditutup berkas ini (ditemukan uji layar sesi 2026-08-15): panel detail
 * membaca `sel.interco_supply`, padahal `sel` berasal dari respons DAFTAR
 * (`GET /dashboard` → `orders[]`). Field itu tidak pernah ada di sana, jadi pita
 * "Dipenuhi dari Badan Usaha Lain" TIDAK PERNAH tampil — walau backend sudah benar
 * (POC E-9 hijau karena ia memeriksa endpoint DETAIL, bukan sumber data layar).
 * Akibatnya user story US24 tidak bisa dibuktikan di layar, dan risiko nyatanya:
 * ada yang menerbitkan permintaan beli KEDUA untuk barang yang sudah di jalan.
 *
 * Karena itu panel ini memanggil endpoint detail sendiri (pola yang sudah dipakai
 * `OrderJourneyPanel`), memakai data daftar sebagai nilai awal bila ada.
 */
export default function OrderIntercoSupplyPanel({ orderId, fallback }) {
  const [rows, setRows] = useState(Array.isArray(fallback) ? fallback : []);

  const load = useCallback(async (id) => {
    if (!id) return [];
    try {
      const res = await axios.get(`${API}/sales-orders/${id}`);
      return Array.isArray(res.data?.interco_supply) ? res.data.interco_supply : [];
    } catch {
      // Panel pelengkap tidak boleh menjatuhkan layar detail pesanan.
      return [];
    }
  }, []);

  useEffect(() => {
    let active = true;
    setRows(Array.isArray(fallback) ? fallback : []);
    load(orderId).then((r) => { if (active && r.length) setRows(r); });
    return () => { active = false; };
  }, [orderId, load]);

  if (!rows.length) return null;

  return (
    <Kotak testId="order-interco-supply-panel" ikon={Building2} judul="Dipenuhi dari PT lain" kelasIsi="divide-y divide-kn-divider">
      {rows.map((ic) => (
        <div key={ic.interco_id} data-testid={`order-interco-supply-${ic.interco_id}`} className="py-2 text-fs-13 first:pt-0 last:pb-0">
          <div className="flex items-start justify-between gap-2">
            <span className="min-w-0 font-semibold">
              {(ic.items || []).map((x) => `${formatQty(x.quantity)} ${x.unit || ""} ${x.product_name || x.sku}`).join(", ")}
            </span>
            <StatusBadge status={ic.status} tone={ic.goods_arrived ? "success" : "warning"} label={ic.goods_arrived ? "Barang sudah masuk" : ic.status_label || "Diproses"} />
          </div>
          <p className="text-fs-12 text-kn-text-2">
            Diambil dari {ic.from_entity_name || "PT lain"} lewat {ic.number}
            {ic.eta ? ` · janji ${ic.eta}` : ""}
            {ic.warehouse_transfer_code ? ` · tugas gudang ${ic.warehouse_transfer_code}` : ""}
            {ic.source_request_number ? ` · dari permintaan ${ic.source_request_number}` : ""}
          </p>
        </div>
      ))}
    </Kotak>
  );
}
