/**
 * R6.2 — FixedAssetsParts — komponen pendukung FixedAssetsView (dipisah agar file < 500 baris).
 * Berisi: AssetStatusPill, FaKpi, ScheduleDialog, DisposeDialog, TransferAssetDialog. AddAssetDialog pindah ke
 * FixedAssetAddDialog.jsx (G3-E2) dan diekspor ulang di sini.
 *
 * Fase 3 · P4 (L-03) — tiga pop-up `.modal-card` buatan sendiri (+ dialog Pindah PT dari FixedAssetsView) kini
 * memakai cangkang baku: form → `FormModal` (Esc/klik-latar aman, kepala & kaki tetap, layar penuh di HP),
 * jadwal penyusutan (rincian) → `DetailModal framed`. Isian & testid tidak berubah.
 */
import MoneyInput from "../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import { useState } from "react";
import {
  X, RefreshCw, PackageMinus, CalendarClock, TrendingUp, TrendingDown, Building2,
  CheckCircle2, Hourglass, ArrowRightLeft, Clock, SlidersHorizontal, Gauge,
} from "lucide-react";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { parseDecimal } from "../../utils/decimalInput";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import DetailModal from "../../components/DetailModal";
import JournalStatusBadge, {
  JournalStatusBar, hasJournalBadge, journalStatusLabel,
} from "../../components/JournalStatusBadge";   // PK-18
import { docStatusLabel } from "../../utils/docStatus";
import { kpiValueParts } from "./financeShared";
import { EstimateHistory } from "./FixedAssetMethodParts";   // G3-E2
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";   // G6-C (AT-2)

export { AddAssetDialog } from "./FixedAssetAddDialog";   // G3-E2 — dipindah; impor lama tetap jalan

// PK-42 (UX-18) — satu pemformat tanggal WIB bersama ("23 Okt 2026"); dulu zona perangkat & tahun dua angka.
export const fmtDate = (s) => formatDate(s);

// PK-23 — status = ikon + teks + warna (KN_37 §8); label lewat `docStatusLabel` (peta lokal didahulukan). Label DUA
// KATA karena `.status-pill` memakai `text-transform: capitalize`.
const ASSET_STATUS_LABEL = {
  active: "Aktif", fully_depreciated: "Habis Susut", disposed: "Dilepas",
  // FASE E-7 (E7g) — aset yang sudah pindah ke badan usaha lain. Tanpa baris ini pil jatuh ke cadangan "Aktif"
  // (hijau) sehingga layar penjual mengaku masih memegang aset yang haknya sudah berpindah.
  transferred: "Pindah PT",
  transferring: "Sedang Dipindah", disposing: "Sedang Dilepas",   // PK-23 — klaim yang belum selesai
  // G6-C (AT-2) — aset dalam penyelesaian; aset yang tagihan asalnya dibatalkan
  in_progress: "Dalam Penyelesaian", cancelled: "Dibatalkan", cancelling: "Sedang Dibatalkan",
};
const STATUS_TONE = {
  active: ["pill-success", CheckCircle2], fully_depreciated: ["pill-warning", Hourglass],
  disposed: ["pill-muted", PackageMinus], transferred: ["pill-info", ArrowRightLeft],
  transferring: ["status-pending", Clock], disposing: ["status-pending", Clock],
  in_progress: ["status-pending", Hourglass], cancelled: ["pill-muted", X], cancelling: ["status-pending", Clock],
};

export function AssetStatusPill({ asset }) {
  const st = STATUS_TONE[asset?.status] ? asset.status : "active";
  const [cls, Icon] = STATUS_TONE[st];
  return (
    <span className="inline-flex flex-col items-start gap-1">
      <span className={`status-pill ${cls} inline-flex items-center gap-1 whitespace-nowrap`}
        data-testid={`asset-status-${asset?.id}`}>
        <Icon size={12} aria-hidden="true" /> {docStatusLabel(st, ASSET_STATUS_LABEL)}
      </span>
      {/* PK-18 — jurnal perolehan yang gagal/diproses tampil di daftar; yang terbit cukup di rincian */}
      {["failed", "pending"].includes(asset?.gl_status) && (
        <JournalStatusBadge status={asset.gl_status} error={asset.gl_error} testId={`asset-journal-${asset?.id}`} />
      )}
    </span>
  );
}

/** PK-23 — alasan aksi Pindah PT / Lepas tidak tersedia (sama dengan penolakan server); "" = tersedia. */
export function assetActionBlock(a) {
  const tr = a?.transfer || {};
  if (a?.status === "transferred") return `Aset ini sudah dipindahkan ke ${tr.to_entity_name || "PT lain"}.`;
  if (a?.status === "transferring") {
    return `Pindah ke ${tr.intent?.plan?.to_entity_name || "PT lain"} sedang diproses; bila jurnalnya gagal, ulangi dari `
      + "Keuangan › Posting Gagal.";
  }
  if (a?.status === "disposing") return "Pelepasan aset ini sedang diproses.";
  // G6-C (AT-2) — aset dalam penyelesaian & aset yang tagihan asalnya batal (sama dengan penolakan server)
  if (a?.status === "in_progress") return "Aset dalam penyelesaian — selesaikan dulu menjadi aset.";
  if (["cancelled", "cancelling"].includes(a?.status)) return "Aset ini dibatalkan bersama tagihan asalnya.";
  if (["failed", "pending"].includes(a?.gl_status)) {
    return "Jurnal perolehan belum terbit — ulangi di Keuangan › Posting Gagal.";
  }
  return "";
}

export function FaKpi({ label, value, hint, icon: Icon, tone = "text-kn-text", testId }) {
  // PK-23 — angka tidak pernah dipotong: tanpa `truncate`; hanya awalan "Rp" yang boleh turun baris
  // (`kpiValueParts`, sama dengan KpiCard Keuangan). Di HP ikon disembunyikan supaya angka mendapat ruang.
  return (
    <div className="section-card section-pad" data-testid={testId}>
      <div className="flex items-start gap-3">
        <div className="hidden w-9 h-9 rounded-lg bg-kn-action-soft items-center justify-center shrink-0 sm:flex">
          <Icon size={17} className="text-kn-action" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <p className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2">{label}</p>
          <p className={`text-fs-16 font-bold tabular-nums ${tone}`} data-testid={`${testId}-value`}>
            {kpiValueParts(value)}
          </p>
          {hint && <p className="text-fs-12 text-kn-text-2">{hint}</p>}
        </div>
      </div>
    </div>
  );
}

/* ── Jadwal Penyusutan ───────────────────────────────────────────────────── */
export function ScheduleDialog({ asset, loading, onClose, canEdit = false, methods, onEstimate, onUsage }) {
  const schedule = asset?.schedule || [];
  const entries = asset?.depreciation_entries || [];
  const postedCount = schedule.filter((r) => r.posted).length;
  // G3-E2 — Ubah Estimasi (sesudah ada penyusutan) & Catat Pemakaian (unit produksi): pop-up ini ditutup lalu
  // FormModal-nya dibuka (bukan pop-up kedua di atasnya).
  const aktif = ["active", "fully_depreciated"].includes(asset?.status);
  const bisaEstimasi = canEdit && aktif && Number(asset?.depreciated_months || 0) > 0 && !!onEstimate;
  const bisaPakai = canEdit && asset?.status === "active" && asset?.method === "units_of_production" && !!onUsage;

  // Rincian (baca-saja) → DetailModal framed; tombol tutup di kepala tetap (testid lama), tabel bergulir di dalam.
  return (
    <DetailModal onClose={onClose} framed showClose={false} size="lg" label="Jadwal penyusutan aset"
      testId="schedule-dialog">
        <div className="flex items-start justify-between gap-2 mb-3">
          <div>
            <h3 className="modal-title flex items-center gap-1.5">
              <CalendarClock size={16} className="text-kn-action" aria-hidden="true" /> Jadwal Penyusutan · {asset?.number}
            </h3>
            <p className="modal-subtitle">
              {asset?.name} · perolehan {formatCurrency(asset?.acquisition_cost)} · residu {formatCurrency(asset?.salvage_value)} ·
              {" "}{asset?.useful_life_months} bulan · terposting {postedCount}/{schedule.length}
            </p>
            <p className="text-fs-12 text-kn-text-2" data-testid="schedule-method">
              Metode {asset?.method_label || "Garis lurus"}
              {asset?.method === "declining_balance" ? ` ${asset?.declining_rate_pct}% per tahun` : ""}
              {asset?.method === "units_of_production" ? ` · kapasitas ${asset?.units_total} ${asset?.unit_label || ""}` : ""}
              {asset?.method_source === "aset" ? " · khusus aset ini" : asset?.method_source ? " · bawaan kategori" : ""}
              {asset?.depreciation_start_period ? ` · mulai ${asset.depreciation_start_period}` : ""}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            {bisaEstimasi && (
              <button type="button" data-testid="schedule-estimate-btn" className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => onEstimate(asset)}>
                <SlidersHorizontal size={12} aria-hidden="true" /> Ubah Estimasi
              </button>
            )}
            {bisaPakai && (
              <button type="button" data-testid="schedule-usage-btn" className="secondary-button btn-sm whitespace-nowrap"
                onClick={() => onUsage(asset)}>
                <Gauge size={12} aria-hidden="true" /> Catat Pemakaian
              </button>
            )}
            <button data-testid="schedule-close-btn" className="icon-button" onClick={onClose} aria-label="Tutup"><X size={15} /></button>
          </div>
        </div>
        <EstimateHistory asset={asset} methods={methods} />
        {hasJournalBadge(asset?.gl_status) && (   /* PK-18 — jurnal perolehan, di bilahnya sendiri */
          <div className="mb-2"><JournalStatusBar doc={asset} testId="schedule-journal-status" /></div>
        )}

        {asset?.disposal && (
          <div className="notice-bar success mb-2" data-testid="schedule-disposal-info">
            <span>
              Dilepas {fmtDate(asset.disposal.date)} · nilai jual {formatCurrency(asset.disposal.proceeds)} ·
              nilai buku {formatCurrency(asset.disposal.book_value)} ·{" "}
              <b>{asset.disposal.result === "gain" ? "Laba" : asset.disposal.result === "loss" ? "Rugi" : "Impas"} {formatCurrency(Math.abs(asset.disposal.gain_loss || 0))}</b>
              {asset.disposal.je_number ? ` · JE ${asset.disposal.je_number}` : ""}
            </span>
          </div>
        )}

        {loading ? (
          <div className="grid gap-2" data-testid="schedule-loading">
            {[0, 1, 2, 3, 4].map((i) => <div key={i} className="h-8 bg-kn-neutral-soft rounded animate-pulse" />)}
          </div>
        ) : schedule.length === 0 ? (
          <div className="py-8 text-center text-fs-12 text-kn-text-2" data-testid="schedule-empty">
            Jadwal penyusutan belum tersedia untuk aset ini.
          </div>
        ) : (
          <div className="table-wrap max-h-[46vh] overflow-auto">
            <table className="data-table head-wrap" data-testid="schedule-table">
              <thead>
                <tr>
                  <th>Periode</th>
                  <th className="text-right">Penyusutan</th>
                  <th className="text-right">Akumulasi</th>
                  <th className="text-right">Nilai Buku</th>
                  <th>Status</th>
                  <th>Jurnal</th>
                </tr>
              </thead>
              <tbody>
                {schedule.map((r) => {
                  const je = entries.find((e) => e.period === r.period);
                  // PK-23 — entri yang jurnalnya gagal/diproses BUKAN "terjurnal" (register belum memakainya)
                  // G3-E2 — entri nol unit produksi = "Tanpa jurnal"; perkiraan pemakaian merata = "Perkiraan"
                  const [cls, Icon, teks] = r.posted
                    ? ["pill-success", CheckCircle2, r.gl_status === "not_required" ? "Tanpa Jurnal" : "Terjurnal"]
                    : ["failed", "pending"].includes(r.gl_status) ? ["status-pending", Clock, journalStatusLabel(r.gl_status)]
                      : r.estimated ? ["pill-muted", CalendarClock, "Perkiraan"] : ["pill-muted", CalendarClock, "Rencana"];
                  return (
                    <tr key={r.period} data-testid={`schedule-row-${r.period}`}>
                      <td className="font-semibold text-kn-text whitespace-nowrap">{r.period}</td>
                      <td className="text-right tabular-nums">{formatCurrency(r.amount)}</td>
                      <td className="text-right tabular-nums text-kn-warning-text">{formatCurrency(r.accumulated)}</td>
                      <td className="text-right tabular-nums font-semibold">{formatCurrency(r.book_value)}</td>
                      <td>
                        <span className={`status-pill ${cls} inline-flex items-center gap-1 whitespace-nowrap`}>
                          <Icon size={12} aria-hidden="true" /> {teks}
                        </span>
                      </td>
                      <td className="text-fs-12 text-kn-text-2 whitespace-nowrap">{je?.je_number || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
    </DetailModal>
  );
}

/* ── Disposal ────────────────────────────────────────────────────────────── */
/** G6-C (AT-2, 14-AT-11) — kalimat penahan isian dokumen pelepasan ("" = siap dikirim). */
export function salahPelepasan({ proceeds, payment, buyer, account, accState, porsi }) {
  if (!(porsi > 0 && porsi <= 100)) return "Porsi dilepas harus lebih dari 0 dan paling banyak 100 %.";
  if (proceeds <= 0) return "";
  if (String(buyer || "").trim().length < 3) return "Isi nama pembeli (minimal 3 huruf).";
  if (payment === "kas" && cashAccountBlocked(accState, account)) return "Pilih rekening penerima hasil pelepasan.";
  if (payment === "piutang" && porsi < 100) return "Pelepasan sebagian secara piutang belum didukung.";
  return "";
}

export function DisposeDialog({ asset, busy, error = "", onCancel, onSubmit }) {
  const [proceeds, setProceeds] = useState("");
  const [date, setDate] = useState(todayWib());
  const [note, setNote] = useState("");
  // G6-C (AT-2) — dokumen pelepasan: pembeli, cara terima (rekening / piutang), PPN keluaran, porsi
  const [buyer, setBuyer] = useState("");
  const [payment, setPayment] = useState("kas");
  const [account, setAccount] = useState("");
  const [accState, setAccState] = useState("");
  const [taxMode, setTaxMode] = useState("non_ppn");
  const [porsiTeks, setPorsiTeks] = useState("100");

  const porsiV = parseDecimal(porsiTeks);
  const porsi = Number.isFinite(porsiV) ? porsiV : 0;
  const bookValue = Math.round((asset?.book_value || 0) * (porsi > 0 && porsi < 100 ? porsi / 100 : 1) * 100) / 100;
  const pv = parseDecimal(proceeds);
  const p = Number.isFinite(pv) ? pv : 0;
  const salah = salahPelepasan({ proceeds: p, payment, buyer, account, accState, porsi });
  const gainLoss = Math.round((p - bookValue) * 100) / 100;
  const isGain = gainLoss > 0.01;
  const isLoss = gainLoss < -0.01;

  // Tombol konfirmasi berwarna bahaya → kaki sendiri (`footer`), bukan tombol Simpan baku.
  const footer = (
    <div className="flex items-center justify-end gap-2">
      <button type="button" data-testid="dispose-cancel-btn" className="secondary-button" onClick={onCancel} disabled={busy}>Batal</button>
      <button type="button" data-testid="dispose-submit-btn" className="danger-button" disabled={busy || !!salah}
        onClick={() => onSubmit({ proceeds: p, date, note: note.trim(), ...(p > 0 ? {
          buyer_name: buyer.trim(), payment, bank_account_id: payment === "kas" ? account : "", tax_mode: taxMode } : {}),
          ...(porsi < 100 ? { portion_pct: porsi } : {}) })}>
        {busy ? <RefreshCw size={14} className="animate-spin" /> : <PackageMinus size={14} />} Konfirmasi Pelepasan
      </button>
    </div>
  );
  return (
    <FormModal open onClose={onCancel} title={`Lepas Aset · ${asset?.number || ""}`} icon={PackageMinus} size="md"
      subtitle={`${asset?.name || ""} · nilai buku saat ini ${formatCurrency(bookValue)}`}
      testId="dispose-dialog" busy={busy} error={error} footer={footer}>
        <div className="grid gap-3">
          <label className="grid gap-1">
            <span className="field-label">Nilai Jual (Rp)</span>
            <MoneyInput testId="dispose-proceeds-input" className="field tabular-nums" value={proceeds} placeholder="0"
              onChange={setProceeds} />
          </label>
          {p > 0 && (
            <div className="grid gap-3" data-testid="dispose-dokumen">
              <label className="grid gap-1">
                <span className="field-label">Pembeli *</span>
                <input data-testid="dispose-buyer-input" className="field" maxLength={120} value={buyer}
                  onChange={(e) => setBuyer(e.target.value)} />
              </label>
              <label className="grid gap-1">
                <span className="field-label">Hasil diterima</span>
                <KNSelect data-testid="dispose-payment-select" value={payment} className="field" onValueChange={(v) => setPayment(v || "kas")}
                  options={[{ value: "kas", label: "Masuk ke rekening kas/bank" }, { value: "piutang", label: "Piutang pembeli (dibayar kemudian)" }]} />
              </label>
              {payment === "kas" && (
                <CashAccountField entityId={asset?.entity_id} value={account} onChange={setAccount} onState={setAccState}
                  testId="dispose-cash-account" />
              )}
              <label className="grid gap-1">
                <span className="field-label">Pajak</span>
                <KNSelect data-testid="dispose-tax-select" value={taxMode} className="field" onValueChange={(v) => setTaxMode(v || "non_ppn")}
                  options={[{ value: "non_ppn", label: "Tanpa PPN" }, { value: "ppn", label: "Dengan PPN keluaran (tarif PT pada tanggal lepas)" }]} />
              </label>
            </div>
          )}
          <label className="grid gap-1">
            <span className="field-label">Porsi dilepas (%)</span>
            <input data-testid="dispose-portion-input" className="field tabular-nums" inputMode="decimal" value={porsiTeks}
              onChange={(e) => setPorsiTeks(e.target.value)} />
          </label>
          {salah && <p className="text-fs-12 text-kn-warning-text" data-testid="dispose-salah">{salah}</p>}
          <label className="grid gap-1">
            <span className="field-label">Tanggal Pelepasan</span>
            <KNDatePicker data-testid="dispose-date-input" value={date} onChange={setDate} clearable={false} />
          </label>
          <label className="grid gap-1">
            <span className="field-label">Catatan</span>
            <input data-testid="dispose-note-input" className="field" value={note}
              placeholder="opsional" onChange={(e) => setNote(e.target.value)} />
          </label>

          <div className={`rounded-md border border-kn-divider px-3 py-2.5 ${isLoss ? "bg-kn-danger-soft" : isGain ? "bg-kn-success-soft" : "bg-kn-neutral-soft"}`}>
            <p className="text-fs-12 font-bold uppercase tracking-wide text-kn-text-2 mb-1">Pratinjau Laba/Rugi Pelepasan</p>
            <p className="text-fs-12 text-kn-neutral tabular-nums">
              {formatCurrency(p)} <span className="text-kn-text-2">(nilai jual)</span> − {formatCurrency(bookValue)} <span className="text-kn-text-2">(nilai buku)</span> =
            </p>
            <p className={`text-fs-16 font-bold tabular-nums ${isLoss ? "text-kn-danger-text" : isGain ? "text-kn-success-text" : "text-kn-text"}`}
              data-testid="dispose-preview-gainloss">
              {isGain && <TrendingUp size={15} className="inline mr-1" />}
              {isLoss && <TrendingDown size={15} className="inline mr-1" />}
              {formatCurrency(gainLoss)} · {isGain ? "Laba" : isLoss ? "Rugi" : "Impas"}
            </p>
            <p className="text-fs-12 text-kn-text-2 mt-1">
              Penyusutan yang belum dijalankan sampai bulan pelepasan dicatat dulu (bila PT menyalakannya), jadi angka
              akhirnya bisa sedikit berbeda. Akun laba/rugi dan PPN keluaran mengikuti Pemetaan Akun PT.
            </p>
          </div>
        </div>
    </FormModal>
  );
}

/* ── Pindah aset ke badan usaha lain (FASE E-7 · E7g; dulu `.modal-card` di FixedAssetsView) ──────────── */
export function TransferAssetDialog({ asset, entities = [], busy, error = "", onCancel, onSubmit }) {
  const [to, setTo] = useState("");
  const [price, setPrice] = useState("");
  const [reason, setReason] = useState("");
  const submit = () => onSubmit({ to_entity_id: to, transfer_price: price ? Number(price) : null, reason });
  return (
    <FormModal open onClose={onCancel} title="Pindah Aset ke PT Lain" icon={Building2} size="md"
      testId="asset-transfer-modal" onSubmit={submit} busy={busy} error={error}
      submitDisabled={!to || reason.trim().length < 5} submitLabel={busy ? "Memproses…" : "Pindahkan Aset"}
      submitTestId="asset-transfer-submit">
      <p className="text-fs-12 leading-relaxed text-kn-text-2">
        <b>{asset.number} · {asset.name}</b> — nilai buku sekarang{" "}
        <b>{formatCurrency(asset.book_value)}</b> (akumulasi penyusutan{" "}
        {formatCurrency(asset.accumulated_depreciation)}). Aset akan lahir kembali
        di PT penerima dengan <b>masa manfaat SISA</b>, akumulasi penyusutan di
        PT ini dihapus lewat jurnal, dan bila harga pindah di atas nilai buku,
        labanya <b>dieliminasi di konsolidasi</b> (menjual ke PT sendiri bukan laba grup).
      </p>
      <div className="grid gap-3 mt-3">
        <div>
          <label className="field-label">PT Penerima *</label>
          <KNSelect data-testid="asset-transfer-to" className="field" value={to}
            onValueChange={setTo} aria-label="PT tujuan pindah aset"
            placeholder="— Pilih PT —"
            options={(entities || [])
              .filter((en) => en.id !== asset.entity_id && (en.status || "active") === "active")
              .map((en) => ({ value: en.id, label: en.short_name || en.legal_name || en.id }))} />
        </div>
        <div>
          <label className="field-label">
            Harga Pindah <span className="font-normal normal-case text-kn-text-2">(kosong = nilai buku)</span>
          </label>
          <MoneyInput testId="asset-transfer-price" className="field" value={price} onChange={(v) => setPrice(v)} />
        </div>
        <div>
          <label className="field-label">Alasan Pindah *</label>
          <input data-testid="asset-transfer-reason" className="field" value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="mis. mesin dipakai produksi PT itu mulai bulan depan" />
        </div>
        {(!to || reason.trim().length < 5) && (
          <p className="text-fs-12 text-kn-text-2" data-testid="asset-transfer-submit-reason">
            Pindahkan Aset aktif sesudah PT penerima dipilih dan alasan diisi (minimal 5 huruf).
          </p>
        )}
        <p className="text-fs-12 text-kn-text-2">
          Jurnal di kedua PT diperiksa dulu; bila salah satu belum bisa diterbitkan (periode tertutup, akun nonaktif),
          tidak ada yang berubah.
        </p>
      </div>
    </FormModal>
  );
}
