/** Pesanan khusus (barang yang belum ada di katalog): daftar pelacak, form baru, dan rincian satu pesanan. */
import { useEffect, useState } from "react";
import { can } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { PageHeader } from "../../components/ListPageParts";
import useViewPreset from "../../hooks/useViewPreset";
import { notifySuccess } from "../../utils/feedback";
import CreateSpecialOrderForm from "./CreateSpecialOrderForm";
import DaftarPesananKhusus from "./DaftarPesananKhusus";
import SpecialOrderDetail from "./SpecialOrderDetail";

export default function SpecialOrders({ currentUser, focusDoc = null, onClearFocus }) {
  const [tahap, setTahap] = useState("");
  const [buat, setBuat] = useState(false);
  const [terbuka, setTerbuka] = useState(null);
  const [galat, setGalat] = useState("");
  const [muat, setMuat] = useState(0);
  const token = localStorage.getItem("kn_token");

  // Fase 3 · P3 (D-07) — tombol "Buka Pesanan Khusus →" papan beranda membawa preset `{ status }` (mis. Menunggu
  // Persetujuan): satu-satunya tempat keputusan PO Custom di desktop.
  useViewPreset("special-orders", (p) => {
    if (typeof p.status === "string") { setTahap(p.status); setBuat(false); setTerbuka(null); }
  });
  // Tautan dari meja kerja, pemberitahuan, atau dokumen lain → langsung buka rinciannya.
  useEffect(() => {
    if (!focusDoc?.focus_id) return;
    axios.get(`${API}/special-orders/${focusDoc.focus_id}`).then((r) => { setTerbuka(r.data); setBuat(false); }).catch(setGalat).finally(() => onClearFocus?.());
  }, [focusDoc?.focus_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (terbuka) {
    return (<>
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="special-order-error" />}
      <SpecialOrderDetail order={terbuka} token={token} currentUser={currentUser} onUpdate={setTerbuka}
        onBack={() => { setTerbuka(null); setGalat(""); setMuat((n) => n + 1); }} />
    </>);
  }
  return (
    <div data-testid="special-orders-view" className="view-container">
      <PageHeader title="Pesanan khusus" testId="special-order-header"
        help="Untuk barang yang belum ada di katalog: warna, motif, atau pegangan kain khusus. Sesudah disetujui, pesanan diteruskan sendiri ke tim desain dan R&D." />
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="special-order-error" />}
      {/* FE-04 — tombol mengikuti izin efektif server (POST /special-orders → order.create). */}
      <DaftarPesananKhusus tahap={tahap} onTahap={setTahap} onBuka={setTerbuka} muat={muat}
        onBuat={can(currentUser?.permissions, "order", "create") ? () => setBuat(true) : null} />
      {buat && <CreateSpecialOrderForm onCancel={() => setBuat(false)} onCreated={(pesanan, kendala) => {
        setBuat(false); setTerbuka(pesanan); setGalat(kendala || ""); notifySuccess(`Pesanan khusus ${pesanan.number} tersimpan`);
      }} />}
    </div>
  );
}
