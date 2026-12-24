/**
 * GroupConsolidationParts — daftar & jendela eliminasi Konsolidasi Grup (diekstrak dari GroupConsolidationView, batas 500 baris).
 *
 *  · `EliminationsPanel` (G7-L5) — satu baris per eliminasi; klik baris = rincian jurnalnya. Aksi utama "Tambah eliminasi";
 *    tiga alat (dari transaksi antar-PT, dari pasangan jurnal, cari saldo antar-PT) ada di satu menu "Alat eliminasi".
 *  · Tambah & cari = FormModal baku (galat di dalam jendela, Esc bertanya bila sudah diisi).
 */
import { useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import { ArrowRightLeft, Link2, Plus, ScissorsLineDashed, Trash2, Wand2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { parseDecimal } from "../../utils/decimalInput";
import { stripInternalCodes } from "../../utils/cleanText";
import { TabelJurnal } from "./ConsolidationPeriodParts";
import { angkaRp } from "./ReportTable";

// PK-42 (UX-18) — nilai isian rupiah (teks `MoneyInput`) → angka; kosong/tak sah → 0.
const amt = (v) => { const n = parseDecimal(v); return Number.isFinite(n) ? n : 0; };

// UAT 24 Okt (audit UI tahap 2) — G1-06: judul/catatan entri eliminasi lama masih memuat kode fase/invarian
// ("Auto G-6:", "(FASE G-6)", "(INV-IC-02/INV-IC-03)", "Auto-generated"); dibersihkan saat render.
const elimName = (n) => stripInternalCodes(n || "")
  .replace(/^Auto\s*:?\s*/i, "")
  .replace(/^Eliminasi antar-PT\b/i, "Eliminasi otomatis antar-PT")
  .replace(/^Eliminasi IC transfer\b/i, "Eliminasi otomatis transfer antar-PT");
const elimNote = (n) => stripInternalCodes(n || "")
  .replace(/Auto-generated dari intercompany transfer JE pair/i, "Dibuat otomatis dari pasangan jurnal transfer antar-PT")
  .replace(/Auto-generated dari/i, "Dibuat otomatis dari");

function LencanaEliminasi({ el }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <StatusBadge tone={el.balanced ? "success" : "danger"} icon={el.balanced ? "check" : "alert"} label={el.balanced ? "Seimbang" : "Tidak seimbang"} />
      {el.source_g6_pair_id && <StatusBadge testId={`cons-elim-auto-g6-${el.id}`} tone="info" icon="circle" label="Otomatis"
        title="Ikut transaksi antar-PT-nya: berubah saat transaksinya dilunasi, hilang saat transaksinya dibatalkan" />}
      {/* FASE E-7 (E7.3) — keputusan pemilik: HPP taksiran BOLEH, tetapi harus ditandai; alasannya di rincian. */}
      {el.g6_cost_estimated && <StatusBadge testId={`cons-elim-cost-estimated-${el.id}`} tone="warning" icon="alert" label="HPP taksiran"
        title={el.g6_cost_estimate_reason || "HPP penjual belum diposting"} />}
    </span>
  );
}

export function EliminationsPanel({ elims, onAdd, onDetect, onDelete, onSyncG6, onSyncPairs, busy, hasAuto = false }) {
  const [buka, setBuka] = useState(null);
  return (
    <section data-testid="cons-elim-panel">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h3 className="text-fs-14 font-bold">{hasAuto ? "Eliminasi yang ditambah sendiri" : "Eliminasi antar-PT"}</h3>
        <span className="text-fs-13 text-kn-text-2">{elims.length} eliminasi</span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <RowMenu teks="Alat eliminasi" label="Alat eliminasi" testId="cons-elim-tools-toggle" items={[
            { key: "g6", label: "Hitung ulang dari transaksi antar-PT", icon: ArrowRightLeft, onClick: onSyncG6, disabled: busy, testId: "cons-sync-g6-btn", title: "Menghapus laba antar-PT yang belum terjual ke luar grup" },
            { key: "pasangan", label: "Ambil dari pasangan jurnal lama", icon: Link2, onClick: onSyncPairs, disabled: busy, testId: "cons-sync-pairs-btn", title: "Transfer antar-PT lama yang dicatat sebesar nilai perolehan" },
            { key: "cari", label: "Cari saldo antar-PT", icon: Wand2, onClick: onDetect, disabled: busy, testId: "cons-detect-btn", title: "Mencari akun bersaldo antar-PT untuk dijadikan draf eliminasi" },
          ]} />
          <Button jenis="utama" icon={Plus} testId="cons-elim-add" onClick={onAdd}>Tambah eliminasi</Button>
        </div>
      </div>
      <ResponsiveTable rows={elims} rowTestId={(el) => `cons-elim-${el.id}`} onRowClick={setBuka} activeKey={buka?.id}
        empty={<EmptyState compact testId="cons-elim-empty" title={hasAuto ? "Belum ada eliminasi yang ditambah sendiri." : "Belum ada eliminasi antar-PT."}
          text={hasAuto ? "Transaksi antar-PT sudah dieliminasi otomatis pada daftar per bulan di atas." : "Transaksi antar-PT mengisi daftar ini sendiri. Untuk data lama, pakai Alat eliminasi."} />}
        columns={[
          { key: "name", header: "Nama", mobile: "title", lebar: 380, render: (el) => <b>{elimName(el.name)}</b> },
          { key: "effective_date", header: "Berlaku", mobile: "subtitle", render: (el) => formatDate(el.effective_date) },
          { key: "total_debit", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (el) => angkaRp(el.total_debit) },
          { key: "status", header: "Status", mobile: "badge", render: (el) => <LencanaEliminasi el={el} /> },
        ]} />
      {buka && (
        <DetailPopup open onClose={() => setBuka(null)} testId="cons-elim-detail" title={elimName(buka.name)} subtitle={`Berlaku ${formatDate(buka.effective_date)}`}
          badges={<LencanaEliminasi el={buka} />}
          footer={buka.source_g6_pair_id
            ? <p className="text-fs-13 text-kn-text-2">Diatur otomatis. Batalkan transaksi antar-PT-nya bila eliminasi ini ingin dihilangkan.</p>
            : <div className="flex justify-end"><Button jenis="bahaya" icon={Trash2} testId={`cons-elim-del-${buka.id}`} disabled={busy} onClick={() => { const el = buka; setBuka(null); onDelete(el); }}>Hapus eliminasi</Button></div>}>
          {buka.note && <p className="mb-3 text-fs-13">{elimNote(buka.note)}</p>}
          {buka.g6_cost_estimated && <p className="mb-3 text-fs-13 text-kn-warning-text">HPP taksiran: {buka.g6_cost_estimate_reason || "HPP penjual belum diposting"}</p>}
          <TabelJurnal lines={buka.lines} testId={`cons-elim-lines-${buka.id}`} />
        </DetailPopup>
      )}
    </section>
  );
}

export function EliminationModal({ initial, accounts, entities, onClose, onSaved }) {
  const [name, setName] = useState(initial.name || "Eliminasi antar-PT");
  const [effDate, setEffDate] = useState(() => todayWib());   // tanggal efektif bawaan = hari ini WIB
  const [note, setNote] = useState("");
  const [lines, setLines] = useState(initial.lines || [{ account_code: "", debit: 0, credit: 0, description: "" }, { account_code: "", debit: 0, credit: 0, description: "" }]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // G1-34 — tanpa opsi "—"; placeholder menjelaskan isian (opsional).
  const entOpts = entities.filter((e) => !e.is_group).map((e) => ({ value: e.id, label: e.short_name || e.id }));
  const [entFrom, setEntFrom] = useState("");
  const [entTo, setEntTo] = useState("");

  const setLine = (i, k, v) => setLines((ls) => ls.map((l, idx) => idx === i ? { ...l, [k]: v } : l));
  const addLine = () => setLines((ls) => [...ls, { account_code: "", debit: 0, credit: 0, description: "" }]);
  const rmLine = (i) => setLines((ls) => ls.filter((_, idx) => idx !== i));

  const totalD = lines.reduce((s, l) => s + amt(l.debit), 0);
  const totalC = lines.reduce((s, l) => s + amt(l.credit), 0);
  const balanced = Math.abs(totalD - totalC) < 0.5 && totalD > 0;

  const save = async () => {
    const clean = lines.filter((l) => l.account_code && (amt(l.debit) > 0 || amt(l.credit) > 0));
    if (clean.length === 0) { setErr("Minimal satu baris eliminasi dengan akun & nominal."); return; }
    setSaving(true); setErr("");
    try {
      await axios.post(`${API}/finance/consolidation/eliminations`, {
        name, effective_date: effDate, note, entity_from: entFrom || null, entity_to: entTo || null,
        lines: clean.map((l) => ({ account_code: l.account_code, debit: amt(l.debit), credit: amt(l.credit), description: l.description })),
      });
      onSaved();
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan eliminasi.")); setSaving(false); }
  };

  return (
    <FormModal open onClose={onClose} size="lg" icon={ScissorsLineDashed} testId="cons-elim-modal"
      title="Tambah eliminasi antar-PT" subtitle="Hanya mengubah laporan grup. Jurnal tiap PT tidak berubah."
      onSubmit={save} submitLabel={saving ? "Menyimpan…" : "Simpan eliminasi"} submitTestId="cons-form-save"
      busy={saving} submitDisabled={!balanced} error={err}>
        <div className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Nama" required><input data-testid="cons-form-name" className="field" value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Tanggal berlaku" required><KNDatePicker data-testid="cons-form-date" value={effDate} onChange={setEffDate} /></Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Dari PT (opsional)"><KNSelect className="field" value={entFrom} onValueChange={setEntFrom} options={entOpts} placeholder="Pilih PT" /></Field>
            <Field label="Ke PT (opsional)"><KNSelect className="field" value={entTo} onValueChange={setEntTo} options={entOpts} placeholder="Pilih PT" /></Field>
          </div>
          <Field label="Catatan (opsional)"><input data-testid="cons-form-note" className="field" value={note} onChange={(e) => setNote(e.target.value)} /></Field>

          <div className="rounded-md border border-kn-divider">
            <div className="flex items-center px-2 py-1.5 bg-kn-neutral-soft border-b border-kn-divider">
              <span className="text-fs-12 font-bold text-kn-text-2">Baris jurnal <span className="text-kn-danger-text">*</span></span>
              <button type="button" data-testid="cons-form-addline" className="ml-auto text-fs-12 text-kn-action font-semibold inline-flex items-center gap-1" onClick={addLine}><Plus size={12} /> Baris</button>
            </div>
            <div className="p-2 space-y-2">
              <div className="grid grid-cols-12 gap-1.5 px-0.5 text-fs-12 font-bold text-kn-text-2" data-testid="cons-form-line-head">
                <span className="col-span-5">Akun</span><span className="col-span-2 text-right">Debit</span>
                <span className="col-span-2 text-right">Kredit</span><span className="col-span-2">Keterangan</span><span className="col-span-1" />
              </div>
              {lines.map((l, i) => (
                <div key={i} className="grid grid-cols-12 gap-1.5 items-start" data-testid={`cons-form-line-${i}`}>
                  <div className="col-span-5"><KNSelect data-testid={`cons-form-line-acct-${i}`} className="field !py-1 text-fs-12" value={l.account_code} onValueChange={(v) => setLine(i, "account_code", v)} options={accounts} placeholder="Pilih akun" searchable /></div>
                  <div className="col-span-2"><MoneyInput testId={`cons-form-line-debit-${i}`} className="field !py-1 text-fs-12 tabular-nums" placeholder="Debit" aria-label={`Debit baris ${i + 1}`} value={l.debit || ""} onChange={(v) => setLine(i, "debit", v)} /></div>
                  <div className="col-span-2"><MoneyInput testId={`cons-form-line-credit-${i}`} className="field !py-1 text-fs-12 tabular-nums" placeholder="Kredit" aria-label={`Kredit baris ${i + 1}`} value={l.credit || ""} onChange={(v) => setLine(i, "credit", v)} /></div>
                  <input className="field !py-1 text-fs-12 col-span-2" aria-label="Keterangan baris" value={l.description || ""} onChange={(e) => setLine(i, "description", e.target.value)} />
                  <button type="button" className="col-span-1 text-kn-text-2 hover:text-kn-danger-text flex justify-center" onClick={() => rmLine(i)} aria-label="Hapus baris"><Trash2 size={13} /></button>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-3 px-3 py-2 border-t border-kn-divider text-fs-12">
              <span className="text-kn-text-2">Total debit: <b className="tabular-nums">{formatCurrency(totalD)}</b></span>
              <span className="text-kn-text-2">Total kredit: <b className="tabular-nums">{formatCurrency(totalC)}</b></span>
              <span data-testid="cons-form-balance" className={`ml-auto font-bold rounded-full px-2 py-0.5 ${balanced ? "bg-kn-success-soft text-kn-success-text" : "bg-kn-danger-soft text-kn-danger-text"}`}>{balanced ? "Seimbang ✓" : "Belum seimbang"}</span>
            </div>
          </div>
        </div>
    </FormModal>
  );
}

export function DetectModal({ detect, onClose, onUse }) {
  const cands = detect?.candidates || [];
  return (
    <DetailPopup open onClose={onClose} testId="cons-detect-modal" title="Saldo antar-PT yang ditemukan" subtitle={`${detect?.detected_accounts || 0} akun antar-PT diperiksa`}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <Button onClick={onClose}>Tutup</Button>
          <Button jenis="utama" testId="cons-detect-use" onClick={onUse} disabled={(detect?.suggested_lines || []).length === 0}>Jadikan draf eliminasi</Button>
        </div>
      )}>
      <ResponsiveTable rows={cands} rowKey="account_code" rowTestId={(c) => `cons-cand-${c.account_code}`}
        empty={<EmptyState compact testId="cons-detect-empty" title="Tidak ada saldo antar-PT." text='Akun ditemukan dari namanya: beri nama akun yang memuat "Antar-PT" supaya ikut diperiksa.' />}
        columns={[
          { key: "akun", header: "Akun", mobile: "title", lebar: 300, render: (c) => <><span className="mr-2 text-kn-text-2">{c.account_code}</span><b>{c.account_name}</b></> },
          { key: "per_entity", header: "Saldo tiap PT", wrap: true, mobile: "subtitle", render: (c) => (c.per_entity || []).map((p) => `${p.short_name} ${formatCurrency(p.balance)}`).join("; ") },
          { key: "total_net", header: "Selisih (Rp)", align: "right", mobile: "amount", render: (c) => angkaRp(c.total_net) },
        ]} />
    </DetailPopup>
  );
}

function Field({ label, required = false, children }) {
  return (<label className="block"><span className="text-fs-12 font-bold text-kn-text-2 block mb-1">{label}{required && <span className="text-kn-danger-text"> *</span>}</span>{children}</label>);
}

/**
 * Fase 4 · R2 (G1-33, data dari R6) — peringatan entri eliminasi otomatis antar-PT yang BASI: dokumen antar-PT
 * sumbernya sudah tidak ada/batal/draf, tetapi entrinya masih ikut mengeliminasi angka di laporan ini. Server hanya
 * MENDETEKSI (angka tidak diubah diam-diam) dan pembersihan data butuh keputusan pemilik → di sini HANYA peringatan,
 * tanpa tombol hapus. Field `eliminations_stale` tidak ada (backend lama) atau kosong → tidak tampil apa pun.
 */
export function StaleEliminationsNotice({ stale }) {
  const list = Array.isArray(stale) ? stale : [];
  if (list.length === 0) return null;
  const total = list.reduce((s, e) => s + (Number(e.ic_ar_eliminated) || 0), 0);
  const withGl = list.filter((e) => Number(e.gl_entries_left) > 0).length;
  const safe = list.length - withGl;
  return (
    <div className="notice-bar warning !items-start" role="alert" data-testid="cons-stale-elims">
      <div className="min-w-0 text-fs-12">
        <p className="font-semibold">
          {list.length} entri eliminasi otomatis antar-PT sudah basi: dokumen antar-PT sumbernya tidak ada lagi
          (atau batal/draf), tetapi masih ikut mengeliminasi{" "}
          <b className="tabular-nums" data-testid="cons-stale-elims-total">{formatCurrency(total)}</b> piutang antar-PT di
          laporan ini.
        </p>
        <ul className="mt-1 list-disc pl-4" data-testid="cons-stale-elims-split">
          {safe > 0 && <li>{safe} entri tanpa jurnal transaksi tersisa, aman dibersihkan lewat Alat eliminasi, “Hitung ulang dari transaksi antar-PT”.</li>}
          {withGl > 0 && (
            <li>
              {withGl} entri jurnal transaksinya MASIH ada dan perlu pembersihan data (keputusan pemilik), bukan hanya
              dihitung ulang.
            </li>
          )}
        </ul>
        <details className="mt-1">
          <summary className="cursor-pointer font-semibold">Lihat entri basi</summary>
          <ul className="mt-1 space-y-0.5" data-testid="cons-stale-elims-list">
            {list.map((e) => (
              <li key={e.id || e.pair_id} className="flex flex-wrap justify-between gap-x-3">
                <span className="min-w-0">{elimName(e.name) || e.pair_id}{e.effective_date ? `, ${formatDate(e.effective_date)}` : ""}</span>
                <span className="tabular-nums">{formatCurrency(e.ic_ar_eliminated || 0)}</span>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </div>
  );
}
