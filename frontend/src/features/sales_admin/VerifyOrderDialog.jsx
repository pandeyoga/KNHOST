/**
 * VerifyOrderDialog — FASE E-8 (E8.13 · US17) · **VERIFIKASI ADMINISTRATIF**.
 *
 * Trial 22 Okt (E8, keputusan pemilik) — dialog ini kini **Periksa & lepas ke gudang** dalam satu tombol: kelengkapan
 * diverifikasi, gerbang persetujuan diajukan, dan pesanan dilepas ke gudang (yang masih menunggu ACC Manajer dilepas
 * otomatis sesudah ACC). "Tahan dulu" = diperiksa tetapi belum dilepas.
 *
 * Verifikasi bukan sekadar checklist: Admin harus MELIHAT data yang diperiksanya.
 * Karena itu dialog ini dua kolom di layar besar — kiri DATA PESANAN (pelanggan,
 * alamat, termin, baris barang + kondisi stok, total), kanan DAFTAR PERIKSA.
 *
 * Di Meja Admin Sales form yang sama tampil di panel pekerjaan (`FormDiPanelContext`): isinya `PeriksaPesananRingkas`, tombolnya di
 * kaki panel. `onGagal(e)` = simpannya ditolak server (misalnya sudah dilepas rekan); meja memuat ulang antreannya.
 *
 * Batas wewenang ditulis apa adanya: baris **kredit** ditandai TIDAK menghalangi —
 * penahanan kredit adalah keputusan manajer, bukan hasil verifikasi Anda.
 */
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle, CheckCircle2, ClipboardCheck, ExternalLink, Info, XCircle,
} from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import { kalimatPemeriksa } from "../../utils/periksaPesanan";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FormModal from "../../components/FormModal";
import { useFormDiPanel } from "../../context/FormDiPanelContext";
import OrderPreviewCard from "./OrderPreviewCard";
import PeriksaPesananRingkas from "./PeriksaPesananRingkas";
import { releaseMessage, reviewRelease, verificationPreview } from "./workDeskApi";

export default function VerifyOrderDialog({
  orderId, orderNumber, customerName, onClose, onVerified, onOpenFull, onGagal,
}) {
  const panel = useFormDiPanel();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [hold, setHold] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try { setData(await verificationPreview(orderId)); setError(""); }
    catch (e) { setError(apiErrorText(e, "Gagal memuat daftar periksa.")); }
    finally { setLoading(false); }
  }, [orderId]);

  useEffect(() => { load(); }, [load]);

  async function submit() {
    setBusy(true); setActionError("");
    try {
      const res = await reviewRelease(orderId, note, hold);
      onVerified?.(releaseMessage(res, orderNumber), res);
    } catch (e) {
      setActionError(apiErrorText(e, "Gagal memeriksa & melepas pesanan."));
      load();
      onGagal?.(e);
    } finally { setBusy(false); }
  }

  const checks = Array.isArray(data?.checks) ? data.checks : [];
  const gaps = Array.isArray(data?.blocking_gaps) ? data.blocking_gaps : [];
  const warnings = Array.isArray(data?.warnings) ? data.warnings : [];
  const sudah = data?.verification?.status === "verified";
  // Sudah diverifikasi (mis. data lama) tetap boleh dilepas lewat tombol yang sama.
  const berhak = data?.wewenang?.boleh !== false;   // PP-02 — syarat yang sama dengan pintunya, dijawab server
  const bisa = berhak && !!data?.verifiable && !!data?.ready;

  const footer = (
    <div className="flex items-center justify-end gap-2">
      {!panel && <Button testId="verify-cancel" onClick={onClose} disabled={busy}>{bisa ? "Batal" : "Tutup"}</Button>}
      {berhak && (bisa || !sudah) && (
        <Button jenis="utama" data-kerja-utama testId="verify-submit" sibuk={busy} disabled={loading || !bisa}
                title={!data?.verifiable
                  ? "Pesanan ini sudah dilepas ke gudang / ditutup."
                  : gaps.length > 0
                    ? `Lengkapi dulu: ${gaps.join(", ")}`
                    : ""}
                onClick={submit}>
          {hold ? "Periksa & tahan" : "Periksa & lepas ke gudang"}
        </Button>
      )}
    </div>
  );

  return (
    <FormModal open onClose={onClose} size="xl" icon={ClipboardCheck} testId="verify-dialog"
      title={`Periksa & lepas ke gudang ${orderNumber}`}
      subtitle={<>{customerName}. Bila masih menunggu keputusan manajer, pesanan dilepas otomatis sesudah disetujui.</>}
      busy={busy} error={actionError || error} footer={footer}>
      {!berhak && <p className="notice-bar warning" data-testid="verify-wewenang">{data.wewenang.pesan} {kalimatPemeriksa(data.wewenang)}</p>}
      {panel ? <PeriksaPesananRingkas data={data} loading={loading} note={note} setNote={setNote} hold={hold} setHold={setHold} bisa={bisa} /> : <>
      {onOpenFull && (
        <div className="flex justify-end">
          <Button jenis="teks" icon={ExternalLink} testId="verify-open-full" onClick={onOpenFull}>Buka pesanan lengkap</Button>
        </div>
      )}
        {loading ? (
          <EmptyState kind="loading" what="data pesanan" testId="verify-loading" />
        ) : (
          <div className="mt-3 grid grid-cols-1 items-start gap-3 lg:grid-cols-[1.15fr_1fr]">
            {/* ── KIRI: data pesanan yang sedang diperiksa ── */}
            <OrderPreviewCard preview={data?.order_preview} testPrefix="verify-preview" />

            {/* ── KANAN: hasil pemeriksaan ── */}
            <div className="grid gap-2">
              {sudah && (
                <div data-testid="verify-already"
                     className="rounded-lg border border-kn-success-soft bg-kn-success-soft px-3 py-2">
                  <p className="text-fs-12 font-semibold text-kn-success-text">
                    Sudah diverifikasi oleh {data.verification.by}
                    {data.verification.by_role ? ` (${data.verification.by_role})` : ""}
                  </p>
                  <p className="text-fs-12 text-kn-success-text">
                    {formatDateTime(data.verification.at)}
                    {data.verification.note ? ` · ${data.verification.note}` : ""}
                  </p>
                </div>
              )}

              {gaps.length > 0 && (
                <div data-testid="verify-gaps"
                     className="rounded-lg border border-kn-danger-soft bg-kn-danger-soft px-3 py-2">
                  <p className="text-fs-12 font-semibold text-kn-danger-text">
                    Belum bisa diperiksa, lengkapi dulu:
                  </p>
                  <ul className="mt-0.5 list-disc pl-4 text-fs-12 text-kn-danger-text">
                    {gaps.map((g) => <li key={g}>{g}</li>)}
                  </ul>
                  <p className="mt-1 text-fs-12 text-kn-danger-text">
                    Perbaiki lewat "Buka pesanan lengkap", lalu buka lagi jendela ini.
                  </p>
                </div>
              )}

              {gaps.length === 0 && warnings.length > 0 && (
                <div data-testid="verify-warnings"
                     className="rounded-lg border border-kn-warning-soft bg-kn-warning-soft px-3 py-2">
                  <p className="text-fs-12 font-semibold text-kn-warning-text">
                    Boleh dilepas, tetapi perhatikan: {warnings.join(", ")}
                  </p>
                </div>
              )}

              <div className="divide-y divide-kn-divider rounded-lg border border-kn-divider"
                   data-testid="verify-checklist">
                <h3 className="bg-kn-neutral-soft px-3 py-2 text-fs-14 font-semibold">Daftar periksa</h3>
                {checks.map((c) => <CheckRow key={c.id} check={c} />)}
                {checks.length === 0 && (
                  <p className="px-3 py-6 text-center text-fs-12 text-kn-text-2">
                    Tidak ada daftar periksa untuk pesanan ini.
                  </p>
                )}
              </div>

              {!sudah && (
                <textarea data-testid="verify-note" className="field" rows={2}
                  value={note} onChange={(e) => setNote(e.target.value)}
                  placeholder="Catatan pemeriksaan (boleh kosong), misalnya alamat sudah dikonfirmasi lewat telepon" />
              )}
              {bisa && (
                <label data-testid="verify-hold" className="flex min-h-11 items-start gap-2 rounded-lg border border-kn-divider px-3 py-2 text-fs-14">
                  <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={hold} onChange={(e) => setHold(e.target.checked)} />
                  <span><b>Tahan dulu.</b> Sudah diperiksa, tetapi belum dilepas ke gudang. Lepas nanti dari antrean "Ditahan".</span>
                </label>
              )}
            </div>
          </div>
        )}
      </>}
    </FormModal>
  );
}

function CheckRow({ check }) {
  const ok = !!check.ok;
  const blocking = !!check.blocking;
  const Icon = ok ? CheckCircle2 : blocking ? XCircle : AlertTriangle;
  const color = ok ? "var(--kn-success-text)" : blocking ? "var(--kn-danger-text)" : "var(--kn-warning-text)";

  return (
    <div className="flex items-start gap-2 px-3 py-2" data-testid={`verify-check-${check.id}`}>
      <Icon size={14} className="mt-0.5 shrink-0" style={{ color }} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <p className="text-fs-14 font-semibold text-kn-text">{check.label}</p>
          {!blocking && (
            <span className="rounded-full border border-kn-divider bg-kn-neutral-soft px-1.5 py-0.5 text-fs-12 font-medium text-kn-text-2"
                  data-testid={`verify-nonblocking-${check.id}`}>
              tidak menghalangi
            </span>
          )}
        </div>
        <p className="text-fs-12" style={{ color: ok ? "var(--kn-neutral)" : color }}>
          {check.detail}
        </p>
        {check.hint && (
          <p className="mt-0.5 flex items-start gap-1 text-fs-12 text-kn-text-2">
            <Info size={10} className="mt-0.5 shrink-0" /> {check.hint}
          </p>
        )}
      </div>
    </div>
  );
}
