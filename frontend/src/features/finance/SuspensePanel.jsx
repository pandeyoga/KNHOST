/**
 * SuspensePanel (Gelombang 3 F-8) — pemantauan & reklasifikasi akun Suspense (1-9999).
 * Saldo suspense harus NOL sebelum tutup buku. Sumber: /api/gl/suspense (+ /reclass).
 * Dipakai sebagai tab di GeneralLedger.
 */
import { apiErrorText } from "../../utils/apiError";
import MoneyInput from "../../components/MoneyInput";
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, AlertTriangle, CheckCircle2, ArrowLeftRight } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { HelpTip } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import { angkaRp } from "./ReportTable";
import KNSelect from "../../components/KNSelect";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import KNDatePicker from "../../components/KNDatePicker";
import { parseDecimal } from "../../utils/decimalInput";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";

// G1-15 — tanggal lewat formatter bersama (WIB, "25 Okt 2026").
const fmtDate = (iso) => formatDate(iso);

export default function SuspensePanel({ refreshKey, accounts = [], entities = [], selectedEntity, onNotice, onChanged }) {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // PK-12 — reklas suspense membuat jurnal baru tiap panggilan: kirim ulang isi sama memakai kunci sama.
  const intent = useIntentKey("susp");

  const entityOptions = useMemo(
    () => entities.filter((e) => !e.is_group).map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id })),
    [entities]);
  // PK-36 (IC-06) — saringan yang sama dengan jurnal manual: akun kontrol yang ditolak pengaturan PT tidak ditawarkan.
  const targetOptions = useMemo(
    () => accounts.filter((a) => a.is_postable && a.code !== "1-9999" && a.manual_allowed !== false)
      .map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` })),
    [accounts]);

  const initialEntity = (selectedEntity && selectedEntity !== "all") ? selectedEntity : (entityOptions[0]?.value || "");
  // S4 (pelatihan 18 Nov) — tanggal jurnal reklas (bawaan hari ini, maks. hari ini). Saldo suspense bulan lalu yang
  // ditemukan sebelum bulan itu ditutup direklas bertanggal di bulan itu — gerbang tutup buku membaca saldo per akhir
  // periode; reklas bertanggal hari ini tidak membersihkannya.
  const [form, setForm] = useState({ entity_id: initialEntity, amount: "", side: "credit", target_account: "", note: "",
    date: todayWib() });
  const setF = (k, v) => setForm((p) => ({ ...p, [k]: v }));

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/gl/suspense`);
      setReport(res.data);
      const bal = res.data?.balance || 0;
      setForm((p) => ({
        ...p,
        entity_id: p.entity_id || initialEntity,
        side: bal < 0 ? "credit" : "debit",
        amount: p.amount || (Math.abs(bal) ? String(Math.abs(bal)) : ""),
      }));
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data suspense."));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { load(); }, [load, refreshKey]);

  const balance = report?.balance || 0;
  const isZero = Math.abs(balance) < 0.005;
  // UAT 24 Okt (audit UI tahap 2) — G1-27: validasi isian di dekat isiannya & tombol nonaktif sampai lengkap
  // (dulu tombol aktif tanpa akun tujuan, galatnya muncul sebagai pita merah halaman dengan "Coba lagi").
  const [touched, setTouched] = useState(false);
  const amtNum = parseDecimal(String(form.amount ?? ""));
  const fieldErr = {
    entity_id: form.entity_id ? "" : "Pilih entitas (PT).",
    amount: amtNum > 0 ? "" : "Nominal harus lebih dari 0.",
    target_account: form.target_account ? "" : "Pilih akun tujuan reklasifikasi.",
  };
  const canSubmit = !fieldErr.entity_id && !fieldErr.amount && !fieldErr.target_account;

  const submit = async () => {
    setTouched(true);
    if (!canSubmit) return;
    setError(""); setBusy(true);
    try {
      const amt = amtNum;
      const body = {
        amount: amt, side: form.side, target_account: form.target_account,
        note: form.note, entity_id: form.entity_id, date: form.date || todayWib(),
      };
      const res = await intent.send(body, (k) => moneyPost(`${API}/gl/suspense/reclass`, body, k));
      onNotice && onNotice(`Reklasifikasi suspense berhasil. Jurnal: ${res.data?.number || "—"} · tanggal ${fmtDate(res.data?.date)}.`);
      setForm((p) => ({ ...p, amount: "", note: "" }));
      setTouched(false);
      await load();
      onChanged && onChanged();
    } catch (e) {
      setError(e.response?.data?.detail || e.message || "Gagal reklasifikasi suspense.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <p className="text-fs-12 text-kn-text-2 py-6 text-center" data-testid="suspense-loading">Memuat saldo suspense…</p>;

  return (
    <div data-testid="suspense-panel">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="suspense-error" />

      {/* Banner saldo */}
      <div className={`mb-3 flex items-center gap-2 rounded-lg px-3 py-2 text-fs-14 ${isZero ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-warning-soft text-kn-warning-text"}`} data-testid="suspense-banner">
        {isZero ? <CheckCircle2 size={16} aria-hidden="true" className="shrink-0" /> : <AlertTriangle size={16} aria-hidden="true" className="shrink-0" />}
        <span className="min-w-0">
          <b>Akun sementara 1-9999: <span data-testid="suspense-balance" className="tabular-nums">{formatCurrency(balance)}</span>.</b>{" "}
          {isZero ? "Sudah nol, aman untuk tutup buku." : "Pindahkan ke akun yang benar sebelum tutup buku."}
        </span>
        <span className="ml-auto inline-flex shrink-0 items-center gap-2">
          <HelpTip label="Akun sementara" testId="suspense-help" text="Menampung transaksi yang belum jelas alokasinya, misalnya kas masuk tanpa identitas. Pindahkan ke akun yang benar supaya Laba Rugi dan Neraca tepat sebelum tutup buku." />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="suspense-refresh" onClick={load} />
        </span>
      </div>

      {/* Form reklasifikasi */}
      {!isZero && (
        <div className="mb-4 rounded-lg border border-kn-divider p-3" data-testid="suspense-reclass-form">
          <h4 className="mb-2 text-fs-14 font-bold text-kn-text">Pindahkan saldo akun sementara</h4>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            <Field label="PT" required error={touched ? fieldErr.entity_id : ""}>
              <KNSelect data-testid="suspense-entity" className="field w-full" value={form.entity_id}
                onValueChange={(v) => setF("entity_id", v)} placeholder="Pilih PT" options={entityOptions} />
            </Field>
            <Field label="Posisi saldo">
              <KNSelect data-testid="suspense-side" className="field w-full" value={form.side}
                onValueChange={(v) => setF("side", v)}
                options={[{ value: "credit", label: "Kredit (mis. kas masuk tak dikenal)" }, { value: "debit", label: "Debit (mis. kas keluar tak dikenal)" }]} />
            </Field>
            <Field label="Nominal" required error={touched ? fieldErr.amount : ""}>
              <MoneyInput testId="suspense-amount" className="field w-full" value={form.amount}
                onChange={(v) => setF("amount", v)} placeholder="0" />
            </Field>
            <Field label="Akun tujuan" required error={touched ? fieldErr.target_account : ""}>
              <KNSelect data-testid="suspense-target" className="field w-full" value={form.target_account}
                onValueChange={(v) => setF("target_account", v)} placeholder="Pilih akun" options={targetOptions} />
            </Field>
            <Field label="Tanggal jurnal">
              <KNDatePicker data-testid="suspense-date" clearable={false} max={todayWib()} value={form.date}
                onChange={(v) => setF("date", v)} />
              <span className="text-fs-12 text-kn-text-2" data-testid="suspense-date-hint">
                Saldo bulan lalu yang belum ditutup: pilih tanggal di bulan itu.</span>
            </Field>
            <Field label="Catatan (opsional)" className="md:col-span-2">
              <input data-testid="suspense-note" className="field w-full" value={form.note}
                onChange={(e) => setF("note", e.target.value)} placeholder="mis. Pelunasan piutang pelanggan X" />
            </Field>
          </div>
          <div className="mt-3 flex items-center gap-2">
            <Button jenis="utama" icon={ArrowLeftRight} testId="suspense-submit" onClick={submit} sibuk={busy} disabled={!canSubmit}
              title={canSubmit ? undefined : "Lengkapi PT, nominal, dan akun tujuan"}>Pindahkan</Button>
            <span className="text-fs-12 text-kn-text-2">
              {form.side === "credit" ? "Jurnal: debit akun sementara, kredit akun tujuan" : "Jurnal: debit akun tujuan, kredit akun sementara"}
            </span>
          </div>
        </div>
      )}

      {/* Daftar jurnal menyentuh suspense */}
      <h4 className="mb-1 text-fs-14 font-bold text-kn-text">Jurnal di akun sementara ({report?.entry_count || 0})</h4>
      <ResponsiveTable testId="suspense" rows={report?.items || []} rowKey="id" rowTestId={(it) => `suspense-row-${it.id}`}
        empty="Tidak ada jurnal di akun sementara."
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (it) => <b>{it.number}</b> },
          { key: "date", header: "Tanggal", mobile: "subtitle", render: (it) => fmtDate(it.date) },
          { key: "description", header: "Keterangan", mobile: "field", mobileWrap: true, lebar: 420, priority: 1, render: (it) => [it.description, it.source_label].filter(Boolean).join(" · ") },
          { key: "suspense_debit", header: "Debit (Rp)", align: "right", mobile: "field", priority: 2, render: (it) => (it.suspense_debit > 0 ? angkaRp(it.suspense_debit) : "—") },
          { key: "suspense_credit", header: "Kredit (Rp)", align: "right", mobile: "field", priority: 3, render: (it) => (it.suspense_credit > 0 ? angkaRp(it.suspense_credit) : "—") },
        ]} />
    </div>
  );
}

function Field({ label, children, className = "", required = false, error = "" }) {
  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      <span className="text-fs-13 font-semibold text-kn-text">{label}{required && <span className="text-kn-danger-text"> *</span>}</span>
      {children}
      {error && <span className="text-fs-12 text-kn-danger-text" data-testid="suspense-field-error">{error}</span>}
    </div>
  );
}
