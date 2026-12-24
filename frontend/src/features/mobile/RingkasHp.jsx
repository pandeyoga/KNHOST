/**
 * RingkasHp — tab Ringkas di HP untuk manajer dan admin: penjualan hari ini, piutang lewat tempo, kas, dan barang tertahan;
 * di bawahnya angka stok dan data induk. Semua angka dari server yang sama dengan Beranda, Posisi Keuangan, dan Persetujuan.
 *
 * Kartu yang angkanya tidak boleh dilihat akun ini tidak digambar. Klik kartu membuka layar asalnya.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { AngkaPendukung, Kotak, Pesan, angka } from "../../components/Kotak";
import MetricRow from "../../components/MetricRow";
import { canCurrent } from "../../config/roles";
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import { apiErrorText, isForbiddenError } from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { formatUnitTotals } from "../../utils/qtyByUnit";

const DITAHAN = "inspection_hold";

export default function RingkasHp({ selectedEntity, role, ringkas = null, onOpen }) {
  const [d, setD] = useState({ memuat: true });
  const [gagal, setGagal] = useState("");
  const load = useCallback(async () => {
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    const galat = [];
    const ambil = (boleh, url, tambahan) => (boleh ? axios.get(`${API}${url}`, { params: { ...params, ...tambahan } }).then((r) => r.data || null)
      .catch((e) => { if (!isForbiddenError(e)) galat.push(apiErrorText(e, "Sebagian angka belum bisa dimuat.")); return null; }) : Promise.resolve(null));
    const [beranda, keuangan, data] = await Promise.all([
      ambil(canCurrent("manager_home", "view"), "/home/admin", { bagian: "utama" }), ambil(canCurrent("accounting", "view"), "/finance/tower"), ambil(true, "/dashboard"),
    ]);
    setD({ beranda, keuangan, m: data?.metrics || {}, dilepas: data?.expired_released, memuat: false });
    setGagal(galat[0] || "");
  }, [selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const { beranda, keuangan, m = {}, memuat } = d;
  const buka = (view, preset) => {
    const ke = resolveDeepLinkTarget(view, role);
    return ke ? () => onOpen?.(ke.navId, ke.view, ke.tab || preset ? { ...(ke.tab && { tab: ke.tab }), ...(preset && { preset }) } : undefined) : undefined;
  };
  const ditahan = ringkas ? ringkas.items.find((q) => q.key === DITAHAN)?.count || 0 : null;
  const kartu = [
    (memuat || beranda?.sales) && { testId: "mo-kpi-penjualan", label: "Penjualan hari ini", value: angka(memuat, formatCurrency(beranda?.sales?.today || 0)),
      hint: memuat ? "" : `${formatQty(beranda?.sales?.today_orders || 0)} pesanan`, onClick: buka("orders") },
    (memuat || beranda?.ar) && { testId: "mo-kpi-piutang", label: "Piutang lewat tempo", value: angka(memuat, formatCurrency(beranda?.ar?.overdue || 0)),
      hint: memuat ? "" : `${formatQty(beranda?.ar?.overdue_customers || 0)} pelanggan`, onClick: buka("ar-aging") },
    (memuat || keuangan?.cash) && { testId: "mo-kpi-kas", label: "Kas dan bank", value: angka(memuat, formatCurrency(keuangan?.cash?.total || 0)), hint: "Saldo di buku besar", onClick: buka("finance-tower") },
    (memuat || ditahan !== null) && { testId: "mo-kpi-ditahan", label: "Barang tertahan", value: angka(memuat && ditahan === null, ditahan === null ? "—" : `${formatQty(ditahan)} SPK`),
      hint: "Ditahan pemeriksa mutu", onClick: buka("inspections", { hold: true }) },
  ].filter(Boolean);
  const pendukung = [
    m.active_orders !== undefined && { nama: "Pesanan aktif", nilai: formatQty(m.active_orders) },
    m.available_by_unit && { nama: "Stok tersedia", nilai: formatUnitTotals(m.available_by_unit, m.available_qty) },
    m.reserved_by_unit && { nama: "Stok dipesan", nilai: formatUnitTotals(m.reserved_by_unit, m.reserved_qty) },
    m.available_rolls !== undefined && { nama: "Roll tersedia", nilai: formatQty(m.available_rolls) },
    m.products !== undefined && { nama: "Produk", nilai: `${formatQty(m.products)} SKU` },
    m.customers !== undefined && { nama: "Pelanggan", nilai: formatQty(m.customers) },
    m.warehouses !== undefined && { nama: "Gudang", nilai: formatQty(m.warehouses) },
    d.dilepas > 0 && { nama: "Booking lewat waktu yang baru dilepas", nilai: formatQty(d.dilepas) },
  ].filter(Boolean);

  return (
    <div className="grid gap-3 px-3 pb-6 pt-3" data-testid="mo-kpi">
      <ErrorNotice message={gagal} onRetry={load} testId="mo-kpi-error" />
      {kartu.length > 0 && <MetricRow testId="mo-kpi-kartu" items={kartu} />}
      <Kotak judul="Stok dan data" testId="mo-kpi-stok">
        {memuat ? <Pesan>Memuat angka…</Pesan> : pendukung.length ? <AngkaPendukung items={pendukung} /> : <Pesan testId="mo-kpi-empty">Belum ada angka untuk akun ini.</Pesan>}
      </Kotak>
    </div>
  );
}
