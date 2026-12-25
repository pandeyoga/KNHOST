/**
 * G3-E2 (AT-1) — bagian layar Aset Tetap untuk metode penyusutan lengkap: isian metode di form Tambah Aset, pratinjau
 * jadwal dari server (satu mesin hitung: GET /fixed-assets/schedule-preview), pop-up Ubah Estimasi & Catat Pemakaian
 * (FormModal), riwayat ubah estimasi, dan kartu Jalankan Penyusutan (status penyusutan otomatis PT).
 * Angka tidak dihitung di layar: nominal berasal dari server (pratinjau / `next_depreciation` / jadwal).
 */
import { useEffect, useState } from "react";
import { PlayCircle, SlidersHorizontal, Gauge, AlertTriangle } from "lucide-react";
import Button from "../../components/Button";
import HelpTip from "../../components/HelpTip";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import KNMonthPicker from "@/components/KNMonthPicker";
import MoneyInput from "../../components/MoneyInput";
import FormModal from "../../components/FormModal";
import DecimalInput from "../../components/DecimalInput";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatPeriod, todayWib } from "../../utils/formatters";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

export const METHODS_FALLBACK = [
  { value: "straight_line", label: "Garis lurus" },
  { value: "declining_balance", label: "Saldo menurun" },
  { value: "double_declining", label: "Saldo menurun ganda" },
  { value: "sum_of_years", label: "Jumlah angka tahun" },
  { value: "units_of_production", label: "Unit produksi" },
];
export const methodLabel = (methods, v) => ((methods || METHODS_FALLBACK).find((m) => m.value === v) || {}).label || v;

/** Kategori dari meta server: objek {name, method, life_months, …}; meta lama (daftar nama) tetap diterima. */
export function normalizeCategories(meta) {
  const raw = Array.isArray(meta?.categories) && meta.categories.length ? meta.categories : ["Peralatan & Mesin"];
  const acc = meta?.category_account || {};
  return raw.map((c) => (typeof c === "string"
    ? { name: c, method: "straight_line", life_months: 60, salvage_pct: 0, rate_pct: 0, unit_label: "",
      asset_account: acc[c] || "" }
    : { method: "straight_line", life_months: 60, salvage_pct: 0, rate_pct: 0, unit_label: "", ...c }));
}

/** Isian metode di form Tambah Aset. `cat` = kategori terpilih (bawaan). */
export function MethodFields({ form, set, cat, methods }) {
  const opts = methods && methods.length ? methods : METHODS_FALLBACK;
  const bawaan = form.method === (cat?.method || "straight_line");
  return (
    <div className="grid gap-3" data-testid="asset-method-fields">
      <label className="grid gap-1">
        <span className="field-label">Metode Penyusutan</span>
        <KNSelect data-testid="asset-method-select" className="field" value={form.method}
          onValueChange={(v) => set("method", v)} aria-label="Metode penyusutan" options={opts} />
        <span className="text-fs-12 text-kn-text-2" data-testid="asset-method-source">
          {bawaan ? "Bawaan kategori" : `Khusus aset ini (bawaan kategori: ${methodLabel(opts, cat?.method)})`}
        </span>
      </label>
      {form.method === "declining_balance" && (
        <label className="grid gap-1">
          <span className="field-label">Tarif Saldo Menurun (% per tahun) *</span>
          <DecimalInput data-testid="asset-rate-input" className="field tabular-nums" min={1} max={100}
            value={form.declining_rate_pct} onChange={(v) => set("declining_rate_pct", v)} />
        </label>
      )}
      {form.method === "units_of_production" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1">
            <span className="field-label">Kapasitas Total *</span>
            <DecimalInput data-testid="asset-units-input" className="field tabular-nums" min={1}
              value={form.units_total} placeholder="mis. 90000" onChange={(v) => set("units_total", v)} />
          </label>
          <label className="grid gap-1">
            <span className="field-label">Satuan</span>
            <input data-testid="asset-unit-label-input" className="field" value={form.unit_label}
              placeholder="jam, meter, …" onChange={(e) => set("unit_label", e.target.value)} />
          </label>
        </div>
      )}
    </div>
  );
}

/** Pratinjau jadwal dari server (ditunda 300 ms supaya tidak memanggil server tiap ketukan). */
export function useSchedulePreview(entityId, form, cost) {
  const [preview, setPreview] = useState(null);
  const key = JSON.stringify([entityId, form.category, cost, form.acquisition_date, form.useful_life_months,
    form.salvage_value, form.method, form.declining_rate_pct, form.units_total]);
  useEffect(() => {
    if (!(cost > 0)) { setPreview(null); return undefined; }
    let batal = false;
    const t = setTimeout(async () => {
      try {
        const params = { entity_id: entityId, category: form.category, acquisition_cost: cost,
          acquisition_date: form.acquisition_date, useful_life_months: parseInt(form.useful_life_months || 0, 10) || 0,
          method: form.method };
        if (form.salvage_value !== "") params.salvage_value = parseDecimal(form.salvage_value) || 0;
        if (form.method === "declining_balance") params.declining_rate_pct = parseDecimal(form.declining_rate_pct) || 0;
        if (form.method === "units_of_production") params.units_total = parseDecimal(form.units_total) || 0;
        const res = await axios.get(`${API}/fixed-assets/schedule-preview`, { params });
        const d = res?.data;
        if (!batal) setPreview(d && !Array.isArray(d) && typeof d === "object" ? d : null);
      } catch {
        if (!batal) setPreview(null);
      }
    }, 300);
    return () => { batal = true; clearTimeout(t); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return preview;
}

export function SchedulePreviewLine({ preview, life }) {
  return (
    <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-3 py-2">
      <p className="text-fs-12 text-kn-text-2" data-testid="asset-monthly-preview">
        {!preview ? "Isi harga perolehan untuk melihat perkiraan penyusutan."
          : preview.error ? <span className="text-kn-danger-text">{preview.error}</span>
            : (
              <>
                {preview.method_label} · mulai {formatPeriod(preview.start_period)} · bulan pertama{" "}
                <b className="tabular-nums text-kn-text">{formatCurrency(preview.first_amount)}</b> · tahun pertama{" "}
                <b className="tabular-nums text-kn-text">{formatCurrency(preview.first_year_total)}</b>
                {preview.estimated ? " (perkiraan; nominal mengikuti pemakaian yang dicatat)" : ""}
                {life > 0 ? `; ${life} bulan, bulan terakhir mengambil seluruh sisanya` : ""}
              </>
            )}
      </p>
    </div>
  );
}

/** Riwayat ubah estimasi (ruas) di pop-up Jadwal. */
export function EstimateHistory({ asset, methods }) {
  const rows = asset?.estimate_changes || [];
  if (!rows.length) return null;
  return (
    <div className="mb-2 rounded-md border border-kn-divider px-3 py-2" data-testid="schedule-estimate-history">
      <p className="text-fs-12 font-semibold text-kn-text mb-1">Riwayat ubah estimasi</p>
      {rows.map((c) => (
        <p key={c.rev} className="text-fs-12 text-kn-text-2" data-testid={`schedule-estimate-${c.rev}`}>
          Mulai {formatPeriod(c.effective_period)}: {methodLabel(methods, c.before?.method)} {c.before?.useful_life_months} bln,
          {" "}sisa {formatCurrency(c.before?.salvage_value)} → <b className="text-kn-text">
            {methodLabel(methods, c.after?.method)} {c.after?.useful_life_months} bln, sisa {formatCurrency(c.after?.salvage_value)}
          </b> · nilai buku saat itu {formatCurrency(c.book_value)} · {c.by} — {c.reason}
        </p>
      ))}
    </div>
  );
}

/* ── Ubah Estimasi ───────────────────────────────────────────────────────── */
export function EstimateDialog({ asset, methods, busy, error = "", onCancel, onSubmit }) {
  const [life, setLife] = useState(String(asset?.useful_life_months || ""));
  const [salvage, setSalvage] = useState(String(asset?.salvage_value ?? ""));
  const [method, setMethod] = useState(asset?.method || "straight_line");
  const [rate, setRate] = useState(teksBaku(asset?.declining_rate_pct || ""));
  const [units, setUnits] = useState(teksBaku(asset?.units_total || ""));
  const [reason, setReason] = useState("");
  const done = Number(asset?.depreciated_months || 0);
  const lifeN = parseInt(life || 0, 10) || 0;
  const alasan = lifeN <= done ? `Masa manfaat harus lebih dari ${done} bulan yang sudah disusutkan.`
    : reason.trim().length < 5 ? "Isi alasan (minimal 5 huruf)." : "";
  const submit = () => onSubmit({
    useful_life_months: lifeN, salvage_value: salvage === "" ? null : Number(salvage), method,
    declining_rate_pct: method === "declining_balance" ? Number(rate || 0) : null,
    units_total: method === "units_of_production" ? Number(units || 0) : null, reason: reason.trim(),
  });
  return (
    <FormModal open onClose={onCancel} title={`Ubah Estimasi · ${asset?.number || ""}`} icon={SlidersHorizontal}
      size="md" testId="asset-estimate-dialog" onSubmit={submit} busy={busy} error={error}
      subtitle={`Berlaku mulai ${formatPeriod(asset?.next_depreciation?.period || "")}; nilai buku sekarang `
        + `${formatCurrency(asset?.book_value)} disusutkan ke depan. Periode yang sudah disusutkan tidak berubah.`}
      submitDisabled={!!alasan} submitLabel="Simpan Estimasi" submitTestId="asset-estimate-submit">
      <div className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1">
            <span className="field-label">Masa Manfaat Total (bulan) *</span>
            <input data-testid="asset-estimate-life" className="field tabular-nums" type="number" min={done + 1}
              value={life} onChange={(e) => setLife(e.target.value)} />
            <span className="text-fs-12 text-kn-text-2">Sudah disusutkan {done} bulan.</span>
          </label>
          <label className="grid gap-1">
            <span className="field-label">Nilai Sisa (Rp)</span>
            <MoneyInput testId="asset-estimate-salvage" className="field" value={salvage} onChange={setSalvage} />
          </label>
        </div>
        <label className="grid gap-1">
          <span className="field-label">Metode Penyusutan</span>
          <KNSelect data-testid="asset-estimate-method" className="field" value={method} onValueChange={setMethod}
            aria-label="Metode penyusutan baru" options={methods && methods.length ? methods : METHODS_FALLBACK} />
        </label>
        {method === "declining_balance" && (
          <label className="grid gap-1">
            <span className="field-label">Tarif Saldo Menurun (% per tahun) *</span>
            <DecimalInput data-testid="asset-estimate-rate" className="field tabular-nums" min={1} max={100}
              value={rate} onChange={(v) => setRate(v)} />
          </label>
        )}
        {method === "units_of_production" && (
          <label className="grid gap-1">
            <span className="field-label">Kapasitas Total ({asset?.unit_label || "unit"}) *</span>
            <DecimalInput data-testid="asset-estimate-units" className="field tabular-nums" min={1}
              value={units} onChange={(v) => setUnits(v)} />
          </label>
        )}
        <label className="grid gap-1">
          <span className="field-label">Alasan *</span>
          <input data-testid="asset-estimate-reason" className="field" value={reason}
            placeholder="mis. mesin diperbaiki, umur ekonomis bertambah" onChange={(e) => setReason(e.target.value)} />
        </label>
        {alasan && <p className="text-fs-12 text-kn-text-2" data-testid="asset-estimate-submit-reason">{alasan}</p>}
      </div>
    </FormModal>
  );
}

/* ── Catat Pemakaian (unit produksi) ─────────────────────────────────────── */
export function UsageDialog({ asset, busy, error = "", onCancel, onSubmit }) {
  const [period, setPeriod] = useState(asset?.next_depreciation?.period || todayWib().slice(0, 7));
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");
  const ok = qty !== "" && Number(qty) >= 0;
  return (
    <FormModal open onClose={onCancel} title={`Catat Pemakaian · ${asset?.number || ""}`} icon={Gauge} size="sm"
      testId="asset-usage-dialog" busy={busy} error={error} submitDisabled={!ok} submitLabel="Simpan Pemakaian"
      submitTestId="asset-usage-submit" subtitle={`Kapasitas total ${asset?.units_total || 0} ${asset?.unit_label || ""}`}
      onSubmit={() => onSubmit({ period, quantity: Number(qty), note: note.trim() })}>
      <div className="grid gap-3">
        <label className="grid gap-1">
          <span className="field-label">Periode</span>
          <KNMonthPicker data-testid="asset-usage-period" value={period} onChange={setPeriod} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Pemakaian ({asset?.unit_label || "unit"}) *</span>
          <DecimalInput data-testid="asset-usage-qty" className="field tabular-nums" min={0} value={qty}
            onChange={(v) => setQty(v)} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Catatan</span>
          <input data-testid="asset-usage-note" className="field" value={note} placeholder="opsional"
            onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
    </FormModal>
  );
}

/** Ubah Estimasi & Catat Pemakaian: keadaan, kirim (kunci idempotensi), dan pop-up-nya. */
export function useAssetMethodActions({ methods, reload, notify }) {
  const [estimateFor, setEstimateFor] = useState(null);
  const [usageFor, setUsageFor] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const estimateIntent = useIntentKey("faest");
  const usageIntent = useIntentKey("fause");
  async function kirim(kind, asset, body, intent, url, pesan, tutup) {
    setBusy(kind); setError("");
    try {
      await intent.send({ id: asset.id, ...body }, (k) => moneyPost(url, body, k));
      notify(pesan);
      tutup(null);
      await reload();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menyimpan."));
    } finally { setBusy(""); }
  }
  const dialogs = (
    <>
      {estimateFor && (
        <EstimateDialog asset={estimateFor} methods={methods} busy={busy === "estimate"} error={error}
          onCancel={() => setEstimateFor(null)}
          onSubmit={(body) => kirim("estimate", estimateFor, body, estimateIntent,
            `${API}/fixed-assets/${estimateFor.id}/estimate`,
            `Estimasi ${estimateFor.number} diubah; berlaku mulai periode berikutnya.`, setEstimateFor)} />
      )}
      {usageFor && (
        <UsageDialog asset={usageFor} busy={busy === "usage"} error={error} onCancel={() => setUsageFor(null)}
          onSubmit={(body) => kirim("usage", usageFor, body, usageIntent, `${API}/fixed-assets/${usageFor.id}/usage`,
            `Pemakaian ${usageFor.number} ${formatPeriod(body.period)} dicatat.`, setUsageFor)} />
      )}
    </>
  );
  return {
    openEstimate: (a) => { setError(""); setEstimateFor(a); },
    openUsage: (a) => { setError(""); setUsageFor(a); },
    dialogs,
  };
}

/** Kartu Jalankan Penyusutan Bulanan (dipindah dari FixedAssetsView) + status penyusutan otomatis PT. */
export function DepreciationRunCard({ period, setPeriod, busy, count, loaded, onRun, depResult, onCloseResult,
  canSeeFailures, onOpenFailures, auto, entitySelected }) {
  // G7-L5 — satu bilah tipis (dulu kartu besar yang mendorong daftar aset ke bawah layar).
  return (
    <div className="mb-3" data-testid="fa-penyusutan">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-kn-divider px-3 py-2 text-fs-13">
        <b>Penyusutan bulanan</b>
        <KNMonthPicker data-testid="fa-period-input" className="w-[170px]" value={period} onChange={setPeriod} />
        <Button icon={PlayCircle} testId="run-depreciation-btn" sibuk={busy} disabled={busy || count === 0} onClick={onRun}>Jalankan penyusutan</Button>
        <HelpTip label="Penyusutan" text="Dihitung menurut metode tiap aset, satu kali per aset per bulan, jadi aman dijalankan ulang. Dicatat ke akun beban dan akumulasi penyusutan kelompoknya." />
        {loaded && count === 0 && <span className="text-kn-text-2" data-testid="run-depreciation-reason">Tidak ada aset aktif berjurnal yang perlu disusutkan.</span>}
        {entitySelected && auto && (
          <span className="text-kn-text-2 sm:ml-auto" data-testid="fa-auto-status">
            {auto.enabled
              ? `Penyusutan otomatis menyala: bulan lalu dijurnal sendiri mulai tanggal ${auto.day}.`
              : "Penyusutan otomatis mati untuk PT ini."}
          </span>
        )}
      </div>
      {depResult && (
        <div className="notice-bar warning mt-2" data-testid="fa-dep-failed">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>
            {depResult.text} Gagal: {depResult.failed.map((f) => f.number).join(", ")}.
            {" "}Jurnalnya tersimpan untuk diulang.
          </span>
          {canSeeFailures && <Button jenis="teks" testId="fa-dep-failed-open" onClick={onOpenFailures}>Buka Posting Gagal</Button>}
          <button type="button" onClick={onCloseResult} aria-label="Tutup">×</button>
        </div>
      )}
    </div>
  );
}
