import { useEffect, useState } from "react";
import { XCircle } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, isMasked } from "../../utils/formatters";
import { alasanPersetujuan, diajukan, pesanDiajukan, pesanHasil } from "./cancelRequestUtil";

/** 2026-10 — Batalkan SO dengan alasan (izin order.cancel); reservasi dilepas, sales diberi tahu.
 *  S3 (pelatihan 18 Nov) — pesanan yang sudah menerima pembayaran (uang muka): uangnya dipindah server menjadi titipan
 *  pelanggan; dialog memberi tahu sebelum dibatalkan dan pesan sesudahnya menyebut nominal yang dipindah.
 *  BTP-6 — dialog menanyakan `cancel-check`: bila wajib persetujuan, alasannya ditulis dan tombolnya menjadi
 *  "Ajukan pembatalan" (server menjawab 202, pesanan belum batal). */
export default function CancelOrderDialog({ order, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [check, setCheck] = useState(null);

  useEffect(() => {
    let hidup = true;
    (async () => {
      try {
        const res = await axios.get(`${API}/sales-orders/${order.id}/cancel-check`, { params: { action: "cancel" } });
        if (hidup) setCheck(res?.data || null);
      } catch { /* penilaian gagal → perilaku lama; server tetap memutuskan saat kirim */ }
    })();
    return () => { hidup = false; };
  }, [order.id]);

  const perluSetuju = Boolean(check?.needs_approval);

  async function submit() {
    setBusy(true); setError("");
    try {
      const res = await axios.post(`${API}/sales-orders/${order.id}/cancel`, { reason: reason.trim() });
      if (diajukan(res)) { onDone?.(pesanDiajukan(order, res.data)); return; }
      onDone?.(pesanHasil(order, "cancel", res.data));
    } catch (e) { setError(apiErrorText(e, "Gagal membatalkan pesanan.")); }
    finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} title={`Batalkan ${order.number}?`} icon={XCircle} size="sm" testId="cancel-order-dialog" busy={busy}
      subtitle="Roll yang direservasi dilepas dan tugas gudang dibatalkan. Sales pemilik pesanan mendapat pemberitahuan."
      footer={({ tutup }) => (
        <div className="kn-modal-actions">
          <Button onClick={tutup} testId="cancel-order-back" disabled={busy}>Kembali</Button>
          <Button jenis="bahaya" testId="cancel-order-confirm" sibuk={busy} disabled={reason.trim().length < 5} onClick={submit}>
            {busy ? (perluSetuju ? "Mengajukan…" : "Membatalkan…") : (perluSetuju && !check.can_self_approve ? "Ajukan pembatalan" : "Ya, batalkan pesanan")}
          </Button>
        </div>
      )}>
        {perluSetuju && (
          <div className="notice-bar warning" data-testid="cancel-order-approval-note">
            <span>Perlu persetujuan karena {alasanPersetujuan(check.basis, order).join(" dan ")}.
              {check.can_self_approve ? " Anda berwenang memutus, jadi pembatalan langsung dijalankan." : " Permintaan dikirim ke penyetuju; stok tetap dipesan sampai diputus."}</span>
          </div>
        )}
        {/* Tinjauan akhir G3 (M-7) — bayar tersamar: pemberitahuan tetap muncul dari status bayar, nominal "Rp ••••". */}
        {(isMasked(order.paid_total) ? ["partial", "paid"].includes(String(order.payment_status || "").toLowerCase())
          : Number(order.paid_total || 0) > 0) && (
          <div className="notice-bar warning" data-testid="cancel-order-paid-note">
            <span>Pesanan ini sudah dibayar {formatCurrency(order.paid_total)}. Sesudah dibatalkan, uang itu menjadi
              titipan pelanggan (Keuangan › Piutang › Titipan & Saldo Pelanggan). Finance mengembalikannya lewat Kasus
              atau memakainya untuk pesanan lain.</span>
          </div>
        )}
        <ErrorNotice message={error} testId="cancel-order-error" />
        <label className="field-label" htmlFor="cancel-order-reason">Alasan pembatalan</label>
        <textarea id="cancel-order-reason" data-testid="cancel-order-reason" className="textarea w-full" rows={3} placeholder="Wajib, minimal 5 huruf"
          value={reason} onChange={(e) => setReason(e.target.value)} />
    </FormModal>
  );
}
