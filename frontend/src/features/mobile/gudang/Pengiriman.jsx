/**
 * Pengiriman — surat jalan yang barangnya sudah keluar tetapi belum ada pengantarnya tampil lebih dulu; tiap barisnya punya
 * tombol "Buat pengiriman". Yang sudah dibuat ada di saringan sebelahnya.
 */
import { useEffect, useState } from "react";
import { MapPin, Truck } from "lucide-react";
import Button from "../../../components/Button";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate, formatQty } from "../../../utils/formatters";
import DeliveryCreateModal from "../../logistics/DeliveryCreateModal";
import DeliveryDetailModal from "../../logistics/DeliveryDetailModal";
import { carrierText, statusLabelOf } from "../../logistics/logisticsApi";
import { ChipSaring, KartuKerja, Keadaan, cocokCari, useMuat } from "./bagian";

const BAGIAN = { prepared: "siap", loaded: "siap", in_transit: "jalan", failed: "jalan" };
const banyak = (s) => (s.products || []).map((p) => `${p.product_name} ${formatQty(p.qty)} ${p.unit}`).slice(0, 2).join(", ") + ((s.products || []).length > 2 ? `, dan ${s.products.length - 2} lagi` : "");

export default function Pengiriman({ user, muatan, selesaiMuatan }) {
  const [bagian, setBagian] = useState("tunggu");
  const [q, setQ] = useState("");
  const [buat, setBuat] = useState("");
  const [pilih, setPilih] = useState("");
  const tunggu = useMuat("/logistics/shipments/unassigned", { topik: ["logistics", "wms"] });
  const kiriman = useMuat("/logistics/deliveries", { topik: ["logistics"] });
  const izin = (a) => can(user?.permissions, "logistics", a);
  useEffect(() => {
    if (!muatan) return;
    if (muatan.shipment_id) setBuat(muatan.shipment_id);
    if (muatan.ref?.id) { setBagian(""); setPilih(muatan.ref.id); }
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const segarkan = () => { tunggu.muat({ quiet: true }); kiriman.muat({ quiet: true }); };
  const per = (k) => kiriman.baris.filter((d) => (BAGIAN[d.status] || "selesai") === k);
  const sumber = bagian === "tunggu" ? tunggu : kiriman;
  const isi = (bagian === "tunggu" ? tunggu.baris : per(bagian))
    .filter((s) => cocokCari(q, s.shipment_no, ...(s.shipment_nos || []), s.order_number, s.customer_name, s.warehouse_name, s.number, s.courier_name, s.driver_name));
  return (
    <div className="space-y-3" data-testid="hp-pengiriman">
      <SearchInput value={q} onChange={setQ} placeholder="Cari pelanggan atau surat jalan" ariaLabel="Cari pengiriman" testId="hp-pengiriman-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-pengiriman-bagian" nilai={bagian} onPilih={setBagian} pilihan={[
        { key: "tunggu", label: "Belum dikirim", n: tunggu.baris.length }, { key: "siap", label: "Disiapkan", n: per("siap").length },
        { key: "jalan", label: "Sedang diantar", n: per("jalan").length }, { key: "selesai", label: "Sudah sampai" }]} />
      <Keadaan muat={sumber} apa={bagian === "tunggu" ? "surat jalan" : "pengiriman"} jumlah={isi.length} saring={Boolean(q.trim())} onReset={() => setQ("")}
        kosong={{ tunggu: "Semua surat jalan sudah punya pengiriman.", siap: "Tidak ada yang sedang disiapkan.", jalan: "Tidak ada yang sedang diantar.", selesai: "Belum ada yang sampai." }[bagian]} testId="hp-pengiriman-daftar">
        <div className="space-y-2">
          {isi.map((s) => (bagian === "tunggu" ? (
            <KartuKerja key={s.id} testId={`hp-kirim-${s.id}`} className={tunggu.segar(s.id)} judul={s.customer_name} pt={s.entity_id}
              lencana={s.fulfillment_method === "ambil" ? <StatusBadge tone="info" label="Diambil sendiri" /> : null}
              keterangan={[banyak(s) || s.qty_text, [s.shipment_no, s.order_number].filter(Boolean).join(" · "), s.warehouse_name,
                s.shipping_address && <span key="a" className="flex items-start gap-1"><MapPin size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{s.shipping_address}</span>,
                s.delivery_date && `Diminta tanggal ${formatDate(s.delivery_date)}`]}
              aksi={izin("manage") ? <Button jenis="utama" className="btn-touch" icon={Truck} onClick={() => setBuat(s.id)} testId={`hp-kirim-buat-${s.id}`}>Buat pengiriman</Button> : null} />
          ) : (
            <KartuKerja key={s.id} testId={`hp-antar-${s.id}`} className={kiriman.segar(s.id)} judul={s.customer_name || s.number} pt={s.entity_id} onBuka={() => setPilih(s.id)}
              lencana={<StatusBadge status={s.status} domain="delivery" label={statusLabelOf(s)} />} keterangan={[carrierText(s), [...new Set(s.shipment_nos || [])].join(", "), s.eta && `Perkiraan sampai ${formatDate(s.eta)}`, s.number]} />
          )))}
        </div>
      </Keadaan>
      {buat && <DeliveryCreateModal params={{}} preselectShipmentId={buat} onClose={() => setBuat("")} onCreated={() => { setBuat(""); notifySuccess("Pengiriman dibuat"); segarkan(); }} />}
      {pilih && <DeliveryDetailModal id={pilih} canManage={izin("manage")} canUpdate={izin("update")} canOpenOrder={false} currentUser={user} onClose={() => setPilih("")} onChanged={segarkan} />}
    </div>
  );
}
