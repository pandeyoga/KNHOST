/**
 * F-10 (keputusan owner Q-02, 2026-10-21) — termin bayar-sebelum-kirim (CBD / DP).
 * Menampilkan wajib-bayar sebelum kirim vs sudah dibayar, status Tertahan / Boleh kirim / Pengecualian, dan —
 * hanya untuk pemegang `order.release_unpaid` (bawaan Finance, Manager, Admin; diatur di Peran & Hak Akses) —
 * tombol beri / cabut pengecualian dengan alasan wajib. Server tetap penentu izin & aturannya.
 * Dipakai di detail SO dan di panel Ambil & Kirim (Barang Keluar).
 *
 * Lapor Bayar CBD & DP (LB-T7) — bila detail SO mengirim `order`: judul "Bayar sebelum gudang" untuk pesanan yang ditahan
 * bayar sebelum gudang (`pay_hold` atau wajib bayar dulu & belum dilepas), batas bayar + sisa hari, tombol "Lapor bayar"
 * (`payment_report.create`), daftar laporan (bukti, Terima/Tolak bagi `payment_report.decide`). Pencatat tanpa
 * `payment_report.decide` pada pesanan tertahan: server menolak kwitansi non-tunai 409 ("pakai Lapor bayar") tetapi
 * mengecualikan uang TUNAI baru — maka tombolnya jadi "Terima tunai" (formulir khusus tunai) bila
 * `pembayaran.sales_terima_tunai` mengizinkan, selain itu disembunyikan (LB-T8, R15 M3). `camera` = mode HP.
 */
import { useCallback, useEffect, useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { formatCurrency, formatDate, formatDecimal, isMasked } from "../../utils/formatters";
import ReceivePaymentModal from "../finance/payments/ReceivePaymentModal";   // MN-T3 — satu form terima pembayaran
import LaporBayarDialog from "./payReport/LaporBayarDialog";
import PayReportList from "./payReport/PayReportList";
import useSalesCashMode from "./payReport/useSalesCashMode";
import { isHeldForPayment, listReports } from "./payReport/payReportApi";

export const fetchGate = (orderId) => axios.get(`${API}/sales-orders/${orderId}/dispatch-payment-gate`).then((r) => r.data);
export const releaseGate = (orderId, reason) =>
  axios.post(`${API}/sales-orders/${orderId}/dispatch-payment-release`, { reason }).then((r) => r.data);
export const revokeGate = (orderId, reason) =>
  axios.post(`${API}/sales-orders/${orderId}/dispatch-payment-release/revoke`, { reason }).then((r) => r.data);

const errText = (e, d) => e?.response?.data?.detail || d;

// Sama dengan `customer_service.DEAD_STATUSES` (server tetap penentu).
const STATUS_MATI = ["cancelled", "draft", "expired", "rejected"];

/** Sisa hari sampai batas bayar (pembulatan ke atas; ≤ 0 = hari ini/lewat). */
export const sisaHari = (dueAt, now = Date.now()) => Math.ceil((Date.parse(dueAt) - now) / 86400000);
const teksBatas = (dueAt) => {
  const n = sisaHari(dueAt);
  const sisa = n > 0 ? `sisa ${n} hari` : n === 0 ? "berakhir hari ini" : `lewat ${-n} hari`;
  return `Batas bayar ${formatDate(dueAt)} · ${sisa}`;
};

/** C19 — sisanya tertutup giro yang belum cair: yang ditunggu bank, bukan bayaran baru dari toko. */
export const tungguCair = (gate) => Boolean(gate?.blocked) && Number(gate.paid_giro_pending || 0) > 0
  && Number(gate.shortfall || 0) <= Number(gate.paid_giro_pending) + 0.01;

/** Giro yang ditolak atau dibatalkan. Lebih dari satu lembar: jumlahnya tidak disebut, karena bisa melebihi nilai pesanannya. */
const kalimatGiroBatal = (gate) => `${gate.giro_batal_lembar > 1 ? `${gate.giro_batal_lembar} giro` : `Giro ${formatCurrency(gate.paid_giro_batal)}`} ditolak atau dibatalkan${
  Number(gate.paid_giro_pending || 0) > 0 ? ` dan tidak dihitung lagi. Giro lain ${formatCurrency(gate.paid_giro_pending)} masih ditunggu cair.` : ", jadi pesanan ini kembali belum dibayar."}`;

export function GateSummary({ gate, testPrefix = "gate", held = false }) {
  if (!gate?.applies) return null;
  const rel = gate.released;
  const cair = tungguCair(gate), batal = gate.blocked && !cair && Number(gate.paid_giro_batal || 0) > 0;
  const samar = isMasked(gate.required);   // pembacanya tidak melihat uang (gudang): kalimatnya tanpa angka
  const tone = gate.blocked ? "bg-kn-danger-soft text-kn-danger-text" : rel ? "bg-kn-warning-soft text-kn-warning-text" : "bg-kn-success-soft text-kn-success-text";
  return (
    <div className={`rounded-lg p-2.5 text-fs-13 ${tone}`} data-testid={`${testPrefix}-summary`}>
      <p className="flex items-center gap-1.5 font-semibold" data-testid={`${testPrefix}-state`}>
        {gate.blocked ? <ShieldAlert size={13} /> : <ShieldCheck size={13} />}
        {cair ? "Tertahan, menunggu giro cair" : batal ? (Number(gate.paid_giro_pending || 0) > 0 ? "Tertahan, sebagian gironya batal" : "Tertahan, gironya batal dan belum diganti") : gate.blocked ? "Tertahan, belum dibayar sesuai termin" : rel ? "Boleh kirim, pengecualian berizin" : "Boleh kirim, termin terpenuhi"}
      </p>
      {samar ? <p className="mt-0.5" data-testid={`${testPrefix}-samar`}>Termin <b>{gate.term_name}</b>{gate.blocked ? ". Tunggu Finance mencatat pembayarannya." : "."}</p> : <p className="mt-0.5">
        Termin <b>{gate.term_name}</b>: wajib dibayar {formatCurrency(gate.required)} ({formatDecimal(gate.dp_percent)}%) sebelum kirim ·
        sudah dibayar <b data-testid={`${testPrefix}-paid`}>{formatCurrency(gate.paid)}</b>
        {gate.shortfall > 0 && <> · kurang <b data-testid={`${testPrefix}-shortfall`}>{formatCurrency(gate.shortfall)}</b></>}
      </p>}
      {rel && (
        <p className="mt-0.5" data-testid={`${testPrefix}-release-info`}>
          Pengecualian oleh {rel.by} ({new Date(rel.at).toLocaleString("id-ID")}): “{rel.reason}”
        </p>
      )}
      {gate.release_exceeded && (   // C5 — izinnya berlaku sampai kekurangan yang dilihat pemberinya
        <p className="mt-0.5" data-testid={`${testPrefix}-release-exceeded`}>
          {gate.release_exceeded.sebab === "giro" ? `Izin kirim tanpa lunas dari ${gate.release_exceeded.by} gugur karena giro yang mendasarinya ditolak atau dibatalkan. Perlu izin baru, atau bayaran pengganti.`
            : samar ? `Izin dari ${gate.release_exceeded.by} tidak berlaku lagi karena nilai pesanannya naik. Perlu izin baru dari Finance.`
            : `Izin dari ${gate.release_exceeded.by} hanya sampai kekurangan ${formatCurrency(gate.release_exceeded.shortfall_at_release)}. Kekurangannya sekarang lebih besar, jadi perlu izin baru.`}
        </p>
      )}
      {batal && (   // PP-28 — ditolak bank atau dibatalkan: yang pernah dihitung bayaran tidak dihitung lagi
        <p className="mt-0.5" data-testid={`${testPrefix}-giro-batal`}>{kalimatGiroBatal(gate)}</p>
      )}
      {gate.blocked && (
        <p className="mt-0.5 text-fs-12" data-testid={`${testPrefix}-hint`}>
          {/* R21 — tertahan sebelum gudang: sales melapor bayar, Finance memutus (bukan "Uang Masuk" yang ditolak server). */}
          {cair ? `Giro ${formatCurrency(gate.paid_giro_pending)} belum cair. Barangnya dilepas sesudah gironya cocok dengan mutasi bank, atau pemegang izin “Kirim tanpa lunas” memberi pengecualian dengan alasan.` : held
            ? "Sales: Lapor bayar dengan bukti transfer. Finance mengecek lalu menerima. Atau pemegang izin “Kirim tanpa lunas” memberi pengecualian dengan alasan."
            : "Catat pembayaran di Uang Masuk, atau pemegang izin “Kirim tanpa lunas” memberi pengecualian dengan alasan."}
        </p>
      )}
    </div>
  );
}

export default function DispatchPaymentGatePanel({ orderId, currentUser, onChanged, testPrefix = "so-gate", initial,
                                                  customerId = "", customerName = "", order = null, camera = false }) {
  const [gate, setGate] = useState(initial || null);
  const [lapor, setLapor] = useState(false);       // LB-T7 — pop-up Lapor bayar
  const [reports, setReports] = useState(null);    // LB-T7 — `{items, bisa_lapor, bisa_putuskan}` | null
  const [paying, setPaying] = useState(false);   // cek UI UAT v3 (S2) — catat pembayaran CBD/DP langsung dari sini
  const [mode, setMode] = useState("");          // "" | "release" | "revoke"
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // R15 M3 — non-pemutus pada pesanan tertahan: kwitansi hanya untuk uang TUNAI baru, dan hanya bila PT mengizinkan sales
  // menerima tunai (`pembayaran.sales_terima_tunai` ≠ dilarang). Dibaca sekali per panel; hanya dipakai pesanan ber-`order`.
  const cash = useSalesCashMode(Boolean(order) && Boolean(gate?.applies) && !can(currentUser?.permissions, "payment_report", "decide"));
  const load = useCallback(() => {
    if (!orderId) return;
    fetchGate(orderId).then(setGate).catch(() => setGate(null));
  }, [orderId]);
  useEffect(() => { if (!initial) load(); }, [load, initial]);
  useEffect(() => { if (initial) setGate(initial); }, [initial]);
  const loadReports = useCallback(() => {
    if (!orderId || !order) return;
    listReports(orderId).then(setReports).catch(() => setReports(null));
  }, [orderId, order]);
  const gateApplies = Boolean(gate?.applies);
  useEffect(() => { if (gateApplies) loadReports(); }, [gateApplies, loadReports]);

  if (!gate?.applies) return null;
  const perms = currentUser?.permissions;
  const allowed = can(perms, "order", "release_unpaid");
  const canDecide = can(perms, "payment_report", "decide");
  const alive = !!order && !STATUS_MATI.includes(order.status);
  // Tertahan bayar sebelum gudang: satu predikat bersama (`isHeldForPayment`, cermin pagar server) — R16.
  const held = isHeldForPayment(order, gate);
  const cair = tungguCair(gate);
  const canReport = alive && gate.shortfall > 0 && !cair && can(perms, "payment_report", "create") && reports?.bisa_lapor !== false;
  // Pencatat tanpa `payment_report.decide` ditolak server (409) pada pesanan tertahan, KECUALI uang tunai baru (server
  // mengecualikannya) — maka tombolnya hanya muncul bila tunai diizinkan, dan formulirnya dibatasi cara bayar tunai.
  const cashOnly = held && !canDecide;
  const canReceipt = gate.blocked && !cair && !!customerId && can(perms, "ar_receipt", "create")
    && (!cashOnly || (cash.ready && cash.cashAllowed));
  const send = async () => {
    setBusy(true); setErr("");
    try {
      const next = mode === "release" ? await releaseGate(orderId, reason.trim()) : await revokeGate(orderId, reason.trim());
      setGate(next); setMode(""); setReason(""); onChanged?.(next);
    } catch (e) { setErr(errText(e, "Gagal menyimpan pengecualian.")); }
    finally { setBusy(false); }
  };
  return (
    <div className="space-y-1.5" data-testid={testPrefix}>
      {order && (
        <p className="text-fs-13 font-bold text-kn-text" data-testid={`${testPrefix}-title`}>
          {held ? "Bayar sebelum gudang" : "Bayar sebelum kirim"}
        </p>
      )}
      <GateSummary gate={gate} testPrefix={testPrefix} held={held} />
      {order?.pay_hold?.due_at && !cair && (
        <p className="text-fs-12 font-semibold text-kn-warning-text" data-testid={`${testPrefix}-batas`}>{teksBatas(order.pay_hold.due_at)}</p>
      )}
      {(canReport || canReceipt) && (
        <div className="flex flex-wrap gap-2">
          {canReport && (
            <button type="button" className="primary-button btn-sm whitespace-nowrap" data-testid={`${testPrefix}-lapor-open`}
                    onClick={() => setLapor(true)}>Lapor bayar</button>
          )}
          {canReceipt && (
            <button type="button" className="primary-button btn-sm whitespace-nowrap" data-testid={`${testPrefix}-receipt-open`}
                    onClick={() => setPaying(true)}>{cashOnly ? "Terima tunai" : "Terima pembayaran"} ({formatCurrency(gate.shortfall)})</button>
          )}
        </div>
      )}
      {lapor && (
        <LaporBayarDialog order={order} shortfall={gate.shortfall} camera={camera} onClose={() => setLapor(false)}
                          onDone={() => { setLapor(false); loadReports(); load(); onChanged?.(); }} />
      )}
      {order && reports && (
        <PayReportList reports={reports.items} canDecide={canDecide && reports.bisa_putuskan !== false}
                       canCreate={can(perms, "payment_report", "create") && reports.bisa_lapor !== false}
                       onChanged={() => { loadReports(); load(); onChanged?.(); }} />
      )}
      {paying && (
        <ReceivePaymentModal customerId={customerId} customerName={customerName} preselectOrderId={orderId} cashOnly={cashOnly}
                        onClose={() => setPaying(false)}
                        onDone={() => { setPaying(false); load(); onChanged?.(); }} />
      )}
      {allowed && (gate.blocked || gate.released) && (
        <div className="space-y-1">
          {!mode && (
            gate.blocked
              ? <Button kecil testId={`${testPrefix}-release-open`} onClick={() => setMode("release")}>Beri pengecualian kirim</Button>
              : <Button kecil className="text-kn-danger-text" testId={`${testPrefix}-revoke-open`} onClick={() => setMode("revoke")}>Cabut pengecualian</Button>
          )}
          {mode && (
            <div className="space-y-2">
              <input className="field w-full" aria-label="Alasan" value={reason} data-testid={`${testPrefix}-reason`}
                     onChange={(e) => setReason(e.target.value)}
                     placeholder={mode === "release" ? "Alasan pengecualian (minimal 5 huruf). Contoh: pelanggan transfer, bukti menyusul" : "Alasan mencabut (min. 5 huruf)"} />
              <div className="flex gap-2">
                <Button kecil jenis="utama" sibuk={busy} disabled={reason.trim().length < 5} testId={`${testPrefix}-confirm`} onClick={send}>
                  {mode === "release" ? "Simpan pengecualian" : "Cabut"}
                </Button>
                <Button kecil onClick={() => { setMode(""); setReason(""); setErr(""); }}>Batal</Button>
              </div>
            </div>
          )}
        </div>
      )}
      <ErrorNotice message={err} testId={`${testPrefix}-error`} />
    </div>
  );
}
