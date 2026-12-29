import KNSelect from "../../components/KNSelect";
import RekeningOngkir from "./RekeningOngkir";
import MoneyInput from "../../components/MoneyInput";
import { formatCurrency } from "../../utils/formatters";
import { entityOptions } from "../../utils/entityLabel";

// Satu jenis biaya logistik: cara kirim → penanggung → nominal (+PPN) → akun bayar (Finance) → PT pembeban.
// 23 Okt — setiap isian berlabel (dulu dropdown & kotak tanpa label yang membungkus ke baris kedua).
const L = ({ label, children, className = "" }) => (
  <label className={`block text-fs-12 font-semibold text-kn-text-2 ${className}`}>
    {label}
    <div className="mt-1 normal-case tracking-normal">{children}</div>
  </label>
);

export default function LogisticsCostRow({ type, label, v, ctx, locked, onChange }) {
  const set = (patch) => onChange({ ...v, ...patch });
  const modeOpts = Object.entries(ctx.modes).map(([value, l]) => ({ value, label: l }));
  const bearerOpts = ctx.bearer_options.filter((o) => o.mode === v.mode).map((o) => ({ value: o.bearer, label: o.label }));
  const companyPaid = v.bearer === "company" && v.mode !== "pickup";
  const payOpts = [{ value: "", label: "Bawaan (Pemetaan Akun)" }, ...ctx.pay_accounts.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))];
  const entOpts = entityOptions(ctx.entities);
  const setMode = (mode) => set({ mode, bearer: ctx.bearer_options.find((o) => o.mode === mode)?.bearer || "company" });
  const needsAmount = v.mode !== "pickup" && !(v.mode === "third_party" && v.bearer === "customer");
  // UAT 24 Okt (audit UI tahap 2) — G2-28: retur sudah selesai → mode BACA (teks), bukan 6 isian nonaktif yang tampak
  // bisa diubah tanpa tombol simpan.
  if (locked) {
    const optLabel = (opts, val) => (opts.find((o) => o.value === val) || {}).label || "";
    const facts = !v.filled ? [] : [
      ["Cara kirim", optLabel(modeOpts, v.mode) || v.mode],
      v.mode !== "pickup" && ["Ditanggung", optLabel(bearerOpts, v.bearer) || v.bearer],
      needsAmount && ["Ongkir", formatCurrency(Number(v.amount) || 0)],
      ctx.vat_enabled && companyPaid && Number(v.vat_amount) > 0 && ["PPN", formatCurrency(Number(v.vat_amount) || 0)],
      companyPaid && ["Akun pembayaran", optLabel(payOpts, v.pay_account_code) || "Bawaan (Pemetaan Akun)"],
      needsAmount && ["PT pembeban", optLabel(entOpts, v.charged_entity_id) || "—"],
      v.note && ["Catatan", v.note],
    ].filter(Boolean);
    return (
      <div className="border-t border-kn-divider pt-2.5" data-testid={`logistics-row-${type}`}>
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <span className="text-fs-13 font-semibold">{label}</span>
          {v.journal_entry_number && <span className="text-fs-12 text-kn-text-2" data-testid={`logistics-je-${type}`}>Jurnal {v.journal_entry_number}</span>}
        </div>
        {facts.length === 0
          ? <p className="text-fs-12 text-kn-text-2" data-testid={`logistics-readonly-${type}`}>Tidak dicatat.</p>
          : <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-fs-13 sm:grid-cols-2 lg:grid-cols-4" data-testid={`logistics-readonly-${type}`}>
            {facts.map(([k, val]) => (
              <div key={k}><dt className="text-fs-12 text-kn-text-2">{k}</dt><dd className="font-medium text-kn-text tabular-nums">{val}</dd></div>
            ))}
          </dl>}
      </div>
    );
  }
  return (
    <div className="border-t border-kn-divider pt-2.5" data-testid={`logistics-row-${type}`}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <span className="text-fs-13 font-semibold">{label}</span>
        {v.journal_entry_number && <span className="text-fs-12 text-kn-text-2" data-testid={`logistics-je-${type}`}>Jurnal {v.journal_entry_number}</span>}
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <L label="Cara kirim"><KNSelect data-testid={`logistics-mode-${type}`} disabled={locked} className="field" value={v.mode} options={modeOpts} onValueChange={setMode} /></L>
        {v.mode !== "pickup" && <L label="Ditanggung"><KNSelect data-testid={`logistics-bearer-${type}`} disabled={locked} className="field" value={v.bearer} options={bearerOpts} onValueChange={(b) => set({ bearer: b })} /></L>}
        {needsAmount && <L label="Ongkir (Rp)"><MoneyInput testId={`logistics-amount-${type}`} showPreview={false} disabled={locked} placeholder="0" className="field text-right tabular-nums" value={v.amount} onChange={(v) => set({ amount: v })} /></L>}
        {ctx.vat_enabled && companyPaid && <L label="PPN (Rp)"><MoneyInput testId={`logistics-vat-${type}`} showPreview={false} disabled={locked} placeholder="0" className="field text-right tabular-nums" value={v.vat_amount} onChange={(v) => set({ vat_amount: v })} /></L>}
        {companyPaid && <L label={ctx.can_post ? "Akun pembayaran" : "Akun pembayaran (dipilih Finance)"}><KNSelect searchable data-testid={`logistics-pay-${type}`} disabled={locked || !ctx.can_post} className="field" value={v.pay_account_code} options={payOpts} onValueChange={(c) => set({ pay_account_code: c, pay_account_id: "" })} /></L>}
        {companyPaid && Number(v.amount) > 0 && (   /* PP-15 — uangnya keluar dari rekening yang jelas; hanya satu = terpilih sendiri */
          <RekeningOngkir ctx={ctx} kode={v.pay_account_code} entityId={v.charged_entity_id} value={v.pay_account_id || ""} onChange={(x) => set({ pay_account_id: x })} testId={`logistics-rekening-${type}`} />)}
        {needsAmount && <L label="PT pembeban"><KNSelect data-testid={`logistics-entity-${type}`} disabled={locked} className="field" value={v.charged_entity_id} options={entOpts} onValueChange={(e) => set({ charged_entity_id: e, pay_account_id: "" })} placeholder="Pilih PT" /></L>}
        <L label="Catatan (opsional)" className="sm:col-span-2 lg:col-span-1"><input data-testid={`logistics-note-${type}`} disabled={locked} className="field" value={v.note} onChange={(e) => set({ note: e.target.value })} /></L>
      </div>
    </div>
  );
}
