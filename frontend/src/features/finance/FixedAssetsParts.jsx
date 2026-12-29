/**
 * R6.2 — FixedAssetsParts — komponen pendukung FixedAssetsView (dipisah agar file < 500 baris).
 * Berisi: AssetStatusPill, ScheduleDialog (rincian aset + jadwal), DisposeDialog, TransferAssetDialog. AddAssetDialog pindah ke
 * FixedAssetAddDialog.jsx (G3-E2) dan diekspor ulang di sini.
 *
 * Fase 3 · P4 (L-03) — tiga pop-up `.modal-card` buatan sendiri (+ dialog Pindah PT dari FixedAssetsView) kini
 * memakai cangkang baku: form → `FormModal` (Esc/klik-latar aman, kepala & kaki tetap, layar penuh di HP),
 * rincian aset → `DetailPopup`. Isian & testid tidak berubah.
 */
import MoneyInput from "../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import { useState } from "react";
import {
  Building2, Gauge, Info, PackageMinus, RefreshCw, SlidersHorizontal, TrendingDown, TrendingUp,
} from "lucide-react";
import { formatCurrency, formatDate, formatPeriod, todayWib, formatDecimal } from "../../utils/formatters";
import { parseDecimal } from "../../utils/decimalInput";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import JournalStatusBadge, {
  JournalStatusBar, hasJournalBadge, journalStatusLabel,
} from "../../components/JournalStatusBadge";   // PK-18
import { docStatusLabel } from "../../utils/docStatus";
import { angkaRp } from "./ReportTable";
import { EstimateHistory } from "./FixedAssetMethodParts";   // G3-E2
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";
import DecimalInput from "../../components/DecimalInput";   // G6-C (AT-2)

export { AddAssetDialog } from "./FixedAssetAddDialog";   // G3-E2 — dipindah; impor lama tetap jalan

// PK-42 (UX-18) — satu pemformat tanggal WIB bersama ("23 Okt 2026"); dulu zona perangkat & tahun dua angka.
export const fmtDate = (s) => formatDate(s);

// PK-23 — status = ikon + teks + warna (KN_37 §8); label lewat `docStatusLabel` (peta lokal didahulukan).
const ASSET_STATUS_LABEL = {
  active: "Aktif", fully_depreciated: "Habis disusutkan", disposed: "Dilepas",
  // FASE E-7 (E7g) — aset yang sudah pindah ke badan usaha lain. Tanpa baris ini pil jatuh ke cadangan "Aktif"
  // (hijau) sehingga layar penjual mengaku masih memegang aset yang haknya sudah berpindah.
  transferred: "Pindah PT",
  transferring: "Sedang dipindah", disposing: "Sedang dilepas",   // PK-23 — klaim yang belum selesai
  // G6-C (AT-2) — aset dalam penyelesaian; aset yang tagihan asalnya dibatalkan
  in_progress: "Dalam penyelesaian", cancelled: "Dibatalkan", cancelling: "Sedang dibatalkan",
};
const STATUS_TONE = {
  active: ["success", "check"], fully_depreciated: ["neutral", "clock"], disposed: ["neutral", "archive"], transferred: ["info", "tag"],
  transferring: ["warning", "clock"], disposing: ["warning", "clock"], in_progress: ["warning", "clock"],
  cancelled: ["neutral", "ban"], cancelling: ["warning", "clock"],
};

export function AssetStatusPill({ asset }) {
  const st = STATUS_TONE[asset?.status] ? asset.status : "active";
  const [tone, icon] = STATUS_TONE[st];
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <StatusBadge testId={`asset-status-${asset?.id}`} tone={tone} icon={icon} label={docStatusLabel(st, ASSET_STATUS_LABEL)} />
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
  if (["cancelled", "cancelling"].includes(a?.status)) return a?.funding_source === "tagihan" ? "Aset ini dibatalkan bersama tagihan asalnya."
    : a.status === "cancelling" ? "Aset ini sedang dibatalkan." : `Aset ini sudah dibatalkan${a.cancel_reason ? `: ${a.cancel_reason}` : ""}.`;
  if (["failed", "pending"].includes(a?.gl_status)) {
    return "Jurnal perolehan belum terbit — ulangi di Keuangan › Posting Gagal.";
  }
  return "";
}

/* ── Rincian aset + jadwal penyusutan ────────────────────────────────────── */
export function ScheduleDialog({ asset, loading, onClose, canEdit = false, methods, onEstimate, onUsage, lokasi = "", namaPt = "", aksi = null }) {
  const schedule = asset?.schedule || [];
  const entries = asset?.depreciation_entries || [];
  const postedCount = schedule.filter((r) => r.posted).length;
  // G3-E2 — Ubah Estimasi (sesudah ada penyusutan) & Catat Pemakaian (unit produksi): pop-up ini ditutup lalu
  // FormModal-nya dibuka (bukan pop-up kedua di atasnya).
  const aktif = ["active", "fully_depreciated"].includes(asset?.status);
  const bisaEstimasi = canEdit && aktif && Number(asset?.depreciated_months || 0) > 0 && !!onEstimate;
  const bisaPakai = canEdit && asset?.status === "active" && asset?.method === "units_of_production" && !!onUsage;
  const alasan = assetActionBlock(asset);
  const tr = asset?.transfer || {};
  const metode = [asset?.method_label || "Garis lurus",
    asset?.method === "declining_balance" && `${formatDecimal(asset?.declining_rate_pct)}% per tahun`,
    asset?.method === "units_of_production" && `kapasitas ${asset?.units_total} ${asset?.unit_label || ""}`,
    asset?.method_source === "aset" ? "khusus aset ini" : asset?.method_source && "bawaan kategori",
    asset?.depreciation_start_period && `mulai ${formatPeriod(asset.depreciation_start_period)}`].filter(Boolean).join(", ");
  const isi = [
    ["Harga perolehan", formatCurrency(asset?.acquisition_cost)], ["Akumulasi penyusutan", formatCurrency(asset?.accumulated_depreciation)],
    ["Nilai buku", formatCurrency(asset?.book_value)], ["Nilai sisa", formatCurrency(asset?.salvage_value)],
    ["Tanggal perolehan", fmtDate(asset?.acquisition_date)], ["Umur", `${asset?.depreciated_months || 0} dari ${asset?.useful_life_months || 0} bulan sudah disusutkan`],
    ["Kategori", [asset?.category, asset?.gl_account_asset && `akun ${asset.gl_account_asset}`].filter(Boolean).join(", ")],
    namaPt && ["PT", namaPt], lokasi && ["Lokasi", lokasi], asset?.holder_name && ["Pemegang", asset.holder_name], asset?.serial_number && ["Nomor seri", asset.serial_number],
  ].filter(Boolean);
  const adaKaki = bisaEstimasi || bisaPakai || aksi;

  return (
    <DetailPopup open onClose={onClose} testId="schedule-dialog" title={asset?.name || "Aset"} subtitle={asset?.number} badges={<AssetStatusPill asset={asset} />}
      footer={adaKaki ? (
        <div className="flex flex-wrap justify-end gap-2">
          {bisaPakai && <Button icon={Gauge} testId="schedule-usage-btn" onClick={() => onUsage(asset)}>Catat pemakaian</Button>}
          {bisaEstimasi && <Button icon={SlidersHorizontal} testId="schedule-estimate-btn" onClick={() => onEstimate(asset)}>Ubah estimasi</Button>}
          {aksi}
        </div>
      ) : null}>
      <div className="space-y-4 text-fs-13">
        {alasan && (
          <div className="notice-bar info" data-testid={`asset-block-${asset?.id}`}><Info size={16} className="shrink-0" aria-hidden="true" />
            <span>{alasan}{asset?.status === "transferred" && tr.new_asset_number ? ` Aset penggantinya ${tr.new_asset_number}.` : ""}
              {asset?.status === "transferred" && tr.settled ? " Pembayarannya sudah dicatat." : ""}</span></div>
        )}
        {hasJournalBadge(asset?.gl_status) && <JournalStatusBar doc={asset} testId="schedule-journal-status" />}
        {asset?.disposal && (
          <div className="notice-bar info" data-testid="schedule-disposal-info"><Info size={16} className="shrink-0" aria-hidden="true" />
            <span>
              Dilepas {fmtDate(asset.disposal.date)}, nilai jual {formatCurrency(asset.disposal.proceeds)}, nilai buku {formatCurrency(asset.disposal.book_value)},{" "}
              <b>{asset.disposal.result === "gain" ? "laba" : asset.disposal.result === "loss" ? "rugi" : "impas"} {formatCurrency(Math.abs(asset.disposal.gain_loss || 0))}</b>
              {asset.disposal.je_number ? `, jurnal ${asset.disposal.je_number}` : ""}.
            </span>
          </div>
        )}
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid={`asset-lokasi-${asset?.id}`}>
          {isi.map(([k, v]) => <div key={k}><dt className="text-kn-text-2">{k}</dt><dd className="font-semibold">{v || "—"}</dd></div>)}
        </dl>
        <p data-testid="schedule-method"><span className="text-kn-text-2">Metode penyusutan: </span>{metode}</p>
        <EstimateHistory asset={asset} methods={methods} />
        <section>
          <h4 className="mb-1 text-fs-14 font-bold">Jadwal penyusutan <span className="font-normal text-kn-text-2">{postedCount} dari {schedule.length} bulan sudah dijurnal</span></h4>
          <ResponsiveTable testId="schedule-table" rows={schedule} loading={loading} rowKey="period" rowTestId={(r) => `schedule-row-${r.period}`} what="jadwal"
            empty={<EmptyState compact testId="schedule-empty" title="Jadwal penyusutan belum tersedia untuk aset ini." />}
            columns={[
              { key: "period", header: "Bulan", mobile: "title", render: (r) => <b>{formatPeriod(r.period)}</b> },
              { key: "amount", header: "Penyusutan (Rp)", align: "right", mobile: "amount", render: (r) => angkaRp(r.amount) },
              { key: "accumulated", header: "Akumulasi (Rp)", align: "right", priority: 2, render: (r) => angkaRp(r.accumulated) },
              { key: "book_value", header: "Nilai buku (Rp)", align: "right", priority: 1, render: (r) => angkaRp(r.book_value) },
              { key: "status", header: "Status", mobile: "badge", render: (r) => {
                // PK-23 — entri yang jurnalnya gagal/diproses BUKAN "terjurnal" (register belum memakainya)
                // G3-E2 — entri nol unit produksi = "Tanpa jurnal"; perkiraan pemakaian merata = "Perkiraan"
                const [tone, icon, teks] = r.posted ? ["success", "check", r.gl_status === "not_required" ? "Tanpa jurnal" : "Terjurnal"]
                  : ["failed", "pending"].includes(r.gl_status) ? ["warning", "clock", journalStatusLabel(r.gl_status)]
                    : ["neutral", "circle", r.estimated ? "Perkiraan" : "Rencana"];
                return <StatusBadge tone={tone} icon={icon} label={teks} />;
              } },
              { key: "je", header: "Jurnal", mobile: "subtitle", render: (r) => entries.find((e) => e.period === r.period)?.je_number || "—" },
            ]} />
        </section>
      </div>
    </DetailPopup>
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
            <DecimalInput data-testid="dispose-portion-input" className="field tabular-nums" value={porsiTeks}
              onChange={setPorsiTeks} />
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
            <p className="text-fs-12 font-semibold text-kn-text-2 mb-1">Pratinjau Laba/Rugi Pelepasan</p>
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
