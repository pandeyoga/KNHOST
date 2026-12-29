/**
 * Perkiraan Hasil Jadi (G5-D N12-01; dibangun ulang GUDANG-2, T-37): Pembelian › Pengadaan. Terbuka berisi order makloon yang sedang berjalan, dengan alat
 * hitung bahan dua arah di sampingnya. Semua angka dari server, satu mesin dengan SPK. Izin layar `makloon_estimate.view`; daftar ordernya `makloon_order.view`.
 */
import { useMemo, useState } from "react";
import { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import { PageHeader } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import HitungBahan from "./perkiraan/HitungBahan";
import OrderBerjalan, { AngkaOrder, useOrderBerjalan } from "./perkiraan/OrderBerjalan";
import RincianSumber from "./perkiraan/RincianSumber";

export default function MakloonEstimateView({ currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const lihatOrder = can(perms, "makloon_order", "view");
  const semuaPt = usePtBelumDipilih(selectedEntity || "all");   // akun gudang: PT utamanya
  const [rinci, setRinci] = useState("");
  const o = useOrderBerjalan({ entityId: selectedEntity, aktif: lihatOrder });
  const pertama = o.daftar.items[0];
  const awal = useMemo(() => (pertama?.akhir_id ? { id: pertama.akhir_id, name: pertama.akhir, base_unit: pertama.satuan_akhir } : null), [pertama?.akhir_id, pertama?.akhir, pertama?.satuan_akhir]);
  return (
    <div data-testid="makloon-estimate-view" className="view-container">
      <PageHeader title={<span data-testid="estimate-title">Perkiraan Hasil Jadi</span>}
        help={"Berapa kain yang akan kembali dari mitra makloon, dan berapa bahan yang perlu disiapkan. Perkiraan hasil memakai susut di kontrak, aturan hasil, "
          + "atau standar PT, dengan rumus yang sama dengan SPK. Benang dan kain kiloan dalam kg, kain meteran dalam satuan barangnya."} />
      {lihatOrder && <AngkaOrder o={o} />}
      <div className={`grid items-start gap-3 ${lihatOrder ? "min-[1340px]:grid-cols-[minmax(0,1fr)_372px]" : ""}`}>
        {lihatOrder && <OrderBerjalan o={o} perms={perms} semuaPt={semuaPt} />}
        <HitungBahan key={selectedEntity || "all"} awal={awal} dikunci={semuaPt} rinciId={rinci} onRinci={setRinci} className={lihatOrder ? "max-[1339px]:order-first" : ""} />
      </div>
      {rinci && !semuaPt && <RincianSumber productId={rinci} perms={perms} />}
    </div>
  );
}
