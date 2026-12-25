import { useState } from "react";
import { ClipboardList } from "lucide-react";
import { deliveryManifest } from "./logisticsApi";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { can } from "../../config/roles";
import { formatQty } from "../../utils/formatters";

// L07 LN-071 — manifest armada: semua SO + SJ + roll yang diangkut satu pengiriman.
// G1-E (SJ-2) — satu baris per NOMOR Surat Jalan (muatan) dan manifest = dokumen resmi `delivery_manifest` (nomor LG, kop
// PT, tanda tangan gudang & sopir; Pratinjau/Unduh/Tanda tangan lewat bar dokumen — izin `document.print`/`esign.sign`).
// Dulu hanya cetak layar peramban (`window.print`) tanpa nomor dokumen, kop, atau tanda tangan.
export default function ManifestPanel({ deliveryId, currentUser }) {
  // G3-A — bar dokumen memuat daftar jenis dokumen (`GET /pdf/doc-types` = `document.view`); tanpa izin lihat dokumen
  // tidak satu tombol pun bisa muncul, jadi bar tidak digambar (sopir bawaan: dulu 403 di rincian pengiriman). Pemanggil
  // lama tanpa `currentUser` = perilaku lama (server tetap menegakkan).
  const bolehDokumen = !currentUser?.permissions || can(currentUser.permissions, "document", "view");
  const [m, setM] = useState(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);

  async function toggle() {
    if (open) { setOpen(false); return; }
    setOpen(true); setErr("");
    try { setM(await deliveryManifest(deliveryId)); } catch (e) { setErr(e.response?.data?.detail || "Gagal memuat manifest."); }
  }

  return (
    <div className="mt-3" data-testid="logistics-manifest">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" data-testid="logistics-manifest-toggle" className="secondary-button btn-sm" onClick={toggle}>
          <ClipboardList size={12} aria-hidden="true" /> {open ? "Tutup manifest" : "Lihat manifest armada"}</button>
        {bolehDokumen && (
          <DocumentActionsBar docType="delivery_manifest" sourceId={deliveryId} label="Manifest Kendaraan" esignable
            currentUser={currentUser} compact autoCheckSignature={false} />
        )}
      </div>
      {open && err && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid="logistics-manifest-error">{err}</p>}
      {open && m && (
        <div className="mt-2 rounded-lg border border-kn-divider p-2.5" data-testid="logistics-manifest-body">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-fs-12 font-bold">Daftar muatan {[m.number, m.mode_label, m.vehicle_plate, m.driver_name].filter(Boolean).join(", ")}</p>
            <span className="text-fs-12 text-kn-text-2" data-testid="logistics-manifest-totals">{m.totals.orders} pesanan, {m.totals.shipments} surat jalan, {m.totals.rolls} roll</span>
          </div>
          {m.orders.map((o) => (
            <div key={o.order_id} className="mt-2 border-t border-kn-divider pt-1.5" data-testid={`logistics-manifest-order-${o.order_id}`}>
              <p className="text-fs-12 font-semibold">{o.order_number}, {o.customer_name}</p>
              {o.destination && <p className="text-fs-12 text-kn-text-2">{o.destination}</p>}
              {o.shipments.map((s) => (
                <p key={s.shipment_id} className="mt-0.5 text-fs-12" data-testid={`logistics-manifest-sj-${s.shipment_id}`}>
                  <b className="text-kn-action">{s.shipment_no}</b> {s.product_name}, {s.qty_text || `${formatQty(s.qty)} ${s.unit}`}
                  {s.is_partial ? " (sebagian)" : ""}, {s.warehouse_name}
                  <span className="block font-mono text-fs-12 text-kn-text-2">{s.rolls.map((r) => r.roll_no || r.roll_id).join(", ")}</span></p>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
