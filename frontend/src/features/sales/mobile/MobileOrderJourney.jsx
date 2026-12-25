/**
 * MobileOrderJourney — perjalanan pesanan (US12) di HP: pesan → verifikasi → setuju →
 * konfirmasi → ambil → kirim → terima, plus posisi bayar. Hanya-baca; tidak butuh
 * akses layar gudang. Endpoint sama dengan panel desktop (`/sales-orders/{id}/journey`).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Circle, Loader2 } from "lucide-react";
import { formatCurrency, formatDate, formatDateTime } from "../../../utils/formatters";
import { orderJourney } from "../../sales_admin/workDeskApi";
import { useLive } from "../../../hooks/useLive";
import { apiErrorText } from "../../../utils/apiError";

// tanggal bisnis (mis. tanggal bayar) tanpa jam → tanggal saja; stempel waktu → tanggal + jam WIB.
const fmt = (s) => (!s ? "" : String(s).length <= 10 ? formatDate(`${s}T00:00:00+07:00`) : formatDateTime(s));
// Langkah TAGIHAN berjalan sejajar dengan langkah proses (bisa lunas sebelum dikirim) → tidak dipakai menilai "dilewati".
const MONEY_STEPS = ["ditagih", "dibayar"];
// Lapor Bayar (LB-T7) — langkah "Bayar dicek Finance" yang TIDAK BERLAKU bagi pesanan ini (bukan CBD/DP) ditandai
// `state: "skipped"` oleh server: bukan "dilewati", cukup tidak ditampilkan.
const TIDAK_BERLAKU = ["bayar_dicek"];

const TOPIK = ["sales-orders", "wms", "deliveries"];

/** `versi` = penanda pesanan berubah (mis. `updated_at`): perjalanan dimuat ulang tanpa menutup kartunya. */
export default function MobileOrderJourney({ orderId, versi = "" }) {
  const [j, setJ] = useState(null);
  const [err, setErr] = useState("");
  const giliran = useRef(0);
  const muat = useCallback(async () => {
    const no = ++giliran.current;
    try {
      const x = await orderJourney(orderId);
      if (no === giliran.current) { setJ(x); setErr(""); }
    } catch (e) { if (no === giliran.current) setErr(apiErrorText(e, "Perjalanan pesanan tidak bisa dimuat.")); }
  }, [orderId]);
  useEffect(() => { setJ(null); }, [orderId]);
  useEffect(() => { muat(); }, [muat, versi]);
  useLive(TOPIK, muat, { ids: [orderId] });
  if (err && !j) return <p className="py-2 text-fs-12 text-kn-danger-text" data-testid={`m-journey-error-${orderId}`}>{String(err)}</p>;
  if (!j) return <p className="py-2 text-fs-12 m-muted"><Loader2 size={12} className="mr-1 inline animate-spin" />Memuat perjalanan…</p>;
  // Server menandai langkah `state: "skipped"` (tidak berlaku / terlewati) — dihormati: tidak pernah jadi langkah aktif.
  const steps = (j.steps || []).filter((s) => !(s.state === "skipped" && TIDAK_BERLAKU.includes(s.key)));
  // UAT 24 Okt (audit UI tahap 2) — G2-20: SO batal tidak lagi menampilkan progres "11%"; langkah proses yang
  // belum selesai padahal langkah SESUDAHNYA sudah selesai (mis. verifikasi Admin Sales saat SO sudah disetujui)
  // ditandai "dilewati" dan bukan lagi langkah aktif. Urutan dari server, penilaian hanya tampilan.
  const isDone = (s) => s.done || s.state === "done";
  const cancelled = steps.some((s) => s.state === "cancelled");
  const proc = steps.filter((s) => !MONEY_STEPS.includes(s.key));
  const lastDone = proc.reduce((m, s, i) => (isDone(s) ? i : m), -1);
  const skipped = new Set([
    ...proc.filter((s, i) => i < lastDone && !isDone(s)).map((s) => s.key),
    ...steps.filter((s) => s.state === "skipped" && !isDone(s)).map((s) => s.key),
  ]);
  const aktif = (s, i) => i > lastDone && !isDone(s) && !skipped.has(s.key);
  const currentKey = cancelled ? "" : ((proc.find(aktif) || steps.find((s) => !isDone(s) && !skipped.has(s.key)) || {}).key || "");
  return (
    <div className="mt-2 rounded-xl border border-kn-divider bg-white p-2.5" data-testid={`m-journey-${orderId}`}>
      <div className="mb-1.5 flex items-center justify-between">
        <p className="text-fs-12 font-bold text-kn-text-2">Perjalanan pesanan</p>
        {cancelled
          ? <span className="text-fs-12 font-bold text-kn-danger-text" data-testid={`m-journey-cancelled-${orderId}`}>Dibatalkan</span>
          : <span className="text-fs-12 font-bold tabular-nums text-kn-action">{Math.round(j.progress?.percent || 0)}%</span>}
      </div>
      {!cancelled && <div className="mb-2 h-1.5 overflow-hidden rounded-full bg-kn-neutral-soft"><div className="h-full rounded-full bg-kn-action" style={{ width: `${Math.min(100, j.progress?.percent || 0)}%` }} /></div>}
      {steps.map((s, i) => {
        const done = isDone(s);
        const current = s.key === currentKey;
        const skip = skipped.has(s.key);
        return (
          <div key={s.key} className="flex gap-2" data-testid={`m-journey-step-${orderId}-${s.key}`}>
            <div className="flex flex-col items-center">
              {done ? <CheckCircle2 size={15} className="text-kn-success-text" /> : <Circle size={15} className={current ? "text-kn-action" : "text-kn-text-2"} />}
              {i < steps.length - 1 && <span className={`w-px flex-1 ${done ? "bg-kn-success-text" : "bg-kn-neutral-soft"}`} />}
            </div>
            <div className="min-w-0 flex-1 pb-2">
              <p className={`text-fs-14 font-semibold ${done ? "text-kn-text" : current ? "text-kn-action" : "text-kn-text-2"}`}>{s.label}
                {skip && <span className="ml-1 rounded bg-kn-neutral-soft px-1 text-fs-12 font-semibold text-kn-text-2" data-testid={`m-journey-skipped-${orderId}-${s.key}`}>dilewati</span>}</p>
              {skip ? <p className="text-fs-12 m-muted">Tidak dilakukan sebelum langkah berikutnya selesai.</p>
                : cancelled && !done ? null
                  : (s.detail || s.at) && <p className="text-fs-12 m-muted">{[s.detail, fmt(s.at), s.by].filter(Boolean).join(" · ")}</p>}
            </div>
          </div>
        );
      })}
      {/* Cek UI UAT v3 — pesanan ambil sendiri: kode pickup dibagikan sales ke pelanggan (dulu hanya terlihat Admin Gudang). */}
      {(j.logistics || []).filter((l) => l.mode === "self_pickup" && l.pickup_code).map((l) => (
        <p key={l.id} className="mb-1 rounded-lg bg-kn-special-soft px-2 py-1.5 text-fs-12 text-kn-special-text" data-testid={`m-journey-pickup-code-${l.id}`}>
          Kode pickup <b>{l.pickup_code}</b>{l.pickup_date ? ` · ambil ${l.pickup_date}` : ""} · {l.status_label}
        </p>
      ))}
      <div className="mt-1 grid grid-cols-2 gap-2 border-t border-kn-divider pt-2 text-fs-12">
        <div><p className="m-muted">Sudah dibayar</p><p className="font-bold tabular-nums text-kn-success-text">{formatCurrency(j.paid_total)}</p></div>
        <div className="text-right"><p className="m-muted">Sisa tagihan</p><p className="font-bold tabular-nums text-kn-danger-text" data-testid={`m-journey-outstanding-${orderId}`}>{formatCurrency(j.outstanding)}</p></div>
      </div>
    </div>
  );
}
