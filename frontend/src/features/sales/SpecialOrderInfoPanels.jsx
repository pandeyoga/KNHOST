/** Rincian pesanan khusus — pelanggan dan kebutuhannya (kiri), riwayat status (kanan). Isi barangnya di `SpecialOrderItemsPanel`. */
import { Clock, User, History } from "lucide-react";
import { STATUS_STYLE, barisPesanan, fmtDate, fmtDay, nilaiPesanan } from "./SpecialOrderShared";
import { K, Panel, Timeline } from "../../components/DetailParts";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { teksAlamat } from "../../utils/alamatPelanggan";


export function SpecialOrderInfoPanels({ order }) {
  const ci = order.custom_item || {};
  const lama = !(order.items || []).length;   // pesanan lama: isinya hanya di `custom_item`; selebihnya tampil per barang di atas
  const isiLama = lama ? barisPesanan(order)[0] : null;   // G1-H — jumlah yang berlaku
  const specs = Object.entries(ci.specifications || {}).filter(([, v]) => v !== "" && v != null);
  const internal = order.notes !== order.reference_notes ? order.notes : "";   // pesanan ubah motif menyimpan alasannya di keduanya
  return (
    <div className="grid items-start gap-3 md:grid-cols-2" data-testid="special-order-info-panels">
      <Panel testId="od-customer-panel" icon={User} title="Pelanggan dan kebutuhan">
        <div className="grid gap-2 text-fs-13 sm:grid-cols-2">
          <div><K>Nama</K><p className="font-semibold">{order.customer_name || "—"}</p></div>
          {order.customer_phone && <div><K>Telepon</K><p>{order.customer_phone}</p></div>}
          {order.customer_email && <div><K>Email</K><p className="truncate" title={order.customer_email}>{order.customer_email}</p></div>}
          <div><K>Dibutuhkan</K><p data-testid="od-item-eta">{order.expected_delivery ? fmtDay(order.expected_delivery) : "—"}</p></div>
          {(nilaiPesanan(order) > 0 || order.nilai?.keterangan) && <div><K>Nilai pesanan</K><p className="font-semibold" data-testid="od-item-total">{formatCurrency(nilaiPesanan(order))}</p>
            {order.nilai?.keterangan && <p className="text-fs-12 text-kn-text-2" data-testid="od-item-total-note">{order.nilai.keterangan}</p>}</div>}
          <div className="sm:col-span-2"><K>Alamat kirim</K><p data-testid="od-address">{teksAlamat(order.shipping_address) || "Belum diisi"}</p></div>
          {order.arahan && <div className="sm:col-span-2"><K>Arahan untuk pembuat</K><p className="whitespace-pre-wrap break-words" data-testid="od-arahan-text">{order.arahan}</p></div>}
          {order.reference_notes && <div className="sm:col-span-2"><K>Catatan referensi</K><p className="whitespace-pre-wrap break-words" data-testid="od-reference-notes-text">{order.reference_notes}</p></div>}
          {internal && <div className="sm:col-span-2"><K>Catatan internal</K><p className="whitespace-pre-wrap break-words" data-testid="od-notes-text">{internal}</p></div>}
          {lama && (
            <div className="sm:col-span-2" data-testid="od-item-panel"><K>Barang</K>
              <p><b data-testid="od-item-description">{order.title || ci.description || "—"}</b>, <span data-testid="od-item-qty">{formatQty(isiLama?.quantity ?? ci.quantity)} {ci.unit}</span>{isiLama?.keterangan && ` (${isiLama.keterangan})`}{Number(ci.target_price) > 0 && `, target ${formatCurrency(ci.target_price)}/${ci.unit}`}</p>
              {specs.map(([k, v]) => <p key={k} className="text-fs-12 text-kn-text-2"><span className="capitalize">{k.replace(/_/g, " ")}</span>: {String(v)}</p>)}
            </div>
          )}
        </div>
      </Panel>

      <div className="grid gap-3">
        {order.status_history?.length > 0 && (
          <Panel testId="od-status-timeline" icon={History} title="Riwayat status">
            {/* 23 Okt — entri PERISTIWA (status tidak berubah, mis. "Desain … ACC → proofing dibuat") dulu berjudul status
                lama ("Terkonfirmasi") sehingga tampak seperti OD dikonfirmasi berkali-kali; kini judulnya peristiwanya. */}
            <Timeline items={order.status_history.map((h, i, all) => {
              const st = STATUS_STYLE[h.status] || {};
              const prev = i > 0 ? all[i - 1].status : null;
              const event = prev === h.status && !!h.note;
              const title = event ? h.note : (h.status === "confirmed" && prev === "pending_approval" ? "Disetujui" : st.label || h.status);
              return { icon: event ? Clock : st.icon || Clock, title, note: event || h.note === title ? null : h.note, meta: `${fmtDate(h.timestamp)} · ${h.user_name || h.user || "sistem"}` };
            }).reverse()} />
          </Panel>
        )}
      </div>
    </div>
  );
}
