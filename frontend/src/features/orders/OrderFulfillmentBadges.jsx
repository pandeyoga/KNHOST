// OrderFulfillmentBadges — ringkas: metode pemenuhan (Ambil/Kirim + tanggal)
// dan tim sales per order (PIC + co-sales + split insentif). Dipisah dari
// OrderDetailPanel agar file utama tetap di bawah batas guardrail.
import { MapPin, PackageCheck, Truck, Users } from "lucide-react";
import { useTempatPesanan } from "../../components/KotaSelect";
import { formatDecimal } from "../../utils/formatters";

export default function OrderFulfillmentBadges({ order: sel }) {
  const team = Array.isArray(sel?.sales_team) ? sel.sales_team : [];
  const dipecah = (sel?.rencana_kirim || []).length > 1;   // G4-A — cara & tanggal tiap kiriman ada di kartu Kiriman
  const tempat = useTempatPesanan()(sel);   // G1-D — kota pilihan sales; lokasi hanya disebut untuk ambil sendiri
  return (
    <>
      {tempat.kota && (
        <p data-testid="order-city" className="flex items-center gap-1.5 text-fs-12 text-kn-text-2"><MapPin size={13} aria-hidden="true" /> Lokasi: <b className="text-kn-text">{tempat.kota}</b></p>
      )}
      {dipecah ? null : sel?.fulfillment_method === "ambil" ? (
        <div data-testid="order-pickup-badge" className="flex items-center gap-2 rounded-md bg-kn-action-soft px-2.5 py-1.5 text-fs-12 text-kn-action">
          <PackageCheck size={13} />
          <span>Ambil di {tempat.lokasi || "Gudang"}{sel.pickup_date ? ` · ${sel.pickup_date}` : ""}, pengambilan ditahan sampai tanggal ambil</span>
        </div>
      ) : sel?.delivery_date ? (
        <div data-testid="order-delivery-badge" className="flex items-center gap-2 rounded-md bg-kn-action-soft px-2.5 py-1.5 text-fs-12 text-kn-action">
          <Truck size={13} />
          <span>Dikirim · request tanggal pengiriman {sel.delivery_date}</span>
        </div>
      ) : null}

      {team.length > 0 && (
        <div data-testid="order-sales-team" className="flex items-start gap-2 rounded-md border border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-12 text-kn-neutral">
          <Users size={13} className="mt-0.5 shrink-0 text-kn-action" />
          <span>
            <span className="font-semibold text-kn-text-2">Tim Sales (pesanan ini): </span>
            {team.map((m, i) => (
              <span key={i} data-testid={`order-sales-team-member-${i}`}>
                {i > 0 ? " · " : ""}{m.name || m.sales_id}{m.role === "pic" ? " (PIC)" : ""} {formatDecimal(m.split_pct || 0)}%
              </span>
            ))}
          </span>
        </div>
      )}
    </>
  );
}
