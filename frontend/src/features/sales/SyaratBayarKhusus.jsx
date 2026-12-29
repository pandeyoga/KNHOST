/**
 * SyaratBayarKhusus (PP-10) — termin, PPN, dan kredit satu Pesanan Khusus. Tampil sejak pesanannya dibuat, jadi toko yang wajib bayar di muka atau
 * sedang tertahan ketahuan sebelum desain dan samplenya dikerjakan. Bisa diganti selama pesanan penjualannya belum lahir.
 */
import { useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { Kotak } from "../../components/Kotak";
import useSyaratPesanan from "../../hooks/useSyaratPesanan";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { PajakPesanan, TerminPesanan } from "../pos/SyaratPesanan";

const ASAL = { kredit: "termin bawaan di bagian Kredit toko", kartu_toko: "kartu toko", pt: "bawaan PT", izin_kredit: "termin yang diizinkan", uang_muka_khusus: "aturan uang muka pesanan khusus", dipilih: "dipilih di pesanan ini" };

function UbahSyarat({ order, onClose, onSaved }) {
  const lama = order.syarat_bayar;
  const [awal] = useState(() => ({ kode: lama.payment_term_source === "dipilih" ? lama.payment_term_code : "",
    ppn: lama.tax_source === "pesanan" ? lama.tax_override === "non_ppn" : null, alasan: lama.tax_source === "pesanan" ? lama.tax_override_reason || "" : "" }));
  const s = useSyaratPesanan({ customerId: order.customer_id, entityId: order.entity_id, khusus: true, awal });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const simpan = async () => {
    if (s.kurang) { setGalat(`${s.kurang}.`); return; }
    setSibuk(true); setGalat("");
    const isi = { ...s.kirim(), payment_term_code: s.kode, dilihat: { payment_term_code: order.payment_term_code || "" } };
    if (s.ppnSendiri === awal.ppn && s.alasan.trim() === awal.alasan) { delete isi.tax_override; delete isi.tax_override_reason; }   // PPN tidak disentuh = tetap
    if (isi.payment_term_code === s.bawaan?.code) isi.payment_term_code = "";
    delete isi.syarat_dilihat;   // di sini penandanya `dilihat`
    try { onSaved((await axios.put(`${API}/special-orders/${order.id}/syarat-bayar`, isi)).data); }
    catch (e) { setGalat(apiErrorText(e, "Termin belum tersimpan.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} size="sm" title="Termin dan PPN" subtitle={`${order.number}, ${order.customer_name}`} testId="od-syarat-modal" busy={sibuk || s.memuat} error={galat}
      onSubmit={simpan} submitTestId="od-syarat-simpan" submitLabel="Simpan">
      <div className="space-y-3">
        <TerminPesanan s={s} testId="od-syarat-termin" />
        <PajakPesanan s={s} testId="od-syarat-ppn" />
      </div>
    </FormModal>
  );
}

export default function SyaratBayarKhusus({ order, bolehUbah = false, onChanged }) {
  const [ubah, setUbah] = useState(false);
  const s = order.syarat_bayar;
  if (!s) return null;
  const tanpa = s.tax_override === "non_ppn";
  return (
    <Kotak testId="od-syarat" judul="Termin dan PPN" kelasIsi="space-y-2 text-fs-13"
      kanan={bolehUbah && !order.linked_sales_order_id && <Button kecil testId="od-syarat-ubah" onClick={() => setUbah(true)}>Ubah</Button>}>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
        <div><dt className="text-fs-12 text-kn-text-2">Termin</dt><dd data-testid="od-syarat-termin-kini"><b>{s.payment_term_name || s.payment_term_code}</b>
          <span className="block text-fs-12 text-kn-text-2">dari {ASAL[s.payment_term_source] || "bawaan PT"}</span></dd></div>
        <div><dt className="text-fs-12 text-kn-text-2">PPN</dt><dd data-testid="od-syarat-ppn-kini"><b>{tanpa ? "Tanpa PPN" : "Mengikuti aturan PT"}</b>
          {tanpa && <span className="block text-fs-12 text-kn-text-2">{s.tax_override_reason}</span>}</dd></div>
      </dl>
      {s.payment_term_note && <p className="text-kn-warning-text" data-testid="od-syarat-catatan">{s.payment_term_note}</p>}
      {s.kredit?.tertahan && <p className="notice-bar warning !mb-0" data-testid="od-syarat-kredit"><span>{s.kredit.sebab || "Kredit toko ini tertahan."} Pesanan penjualannya belum bisa dibuat sampai ini beres, jadi selesaikan sebelum harganya dikunci.</span></p>}
      {order.linked_sales_order_id && <p className="text-fs-12 text-kn-text-2" data-testid="od-syarat-di-pesanan">Sudah menjadi pesanan {order.linked_sales_order_number || "penjualan"}. Termin dan PPN-nya diubah lewat Ubah pesanan di sana.</p>}
      {ubah && <UbahSyarat order={order} onClose={() => setUbah(false)} onSaved={() => { setUbah(false); notifySuccess("Termin dan PPN pesanan khusus tersimpan."); onChanged?.(); }} />}
    </Kotak>
  );
}
