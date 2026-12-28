/**
 * FASE G-7 · US2 — **wizard buat kontrabon** (3 langkah).
 *
 * Ritual nyatanya: supplier datang membawa setumpuk faktur → kita pilih faktur mana
 * yang masuk siklus ini → terbit SATU tanda terima bernomor `<ENT>/CB-#####`.
 * Kandidat faktur, potongan tersedia, dan usulan jatuh tempo semuanya datang dari
 * `GET /contra-bons/prepare` supaya layar tidak pernah menawarkan faktur yang sudah
 * dipegang kontrabon lain (INV-CB-01).
 *
 * Fase 4 · R2 (L-03) — `.modal-overlay` + `.modal-panel` buatan sendiri → `FormModal` baku (Esc kini milik
 * FormModal, kaki Kembali/Batal/Lanjut menempel, layar penuh di HP). Langkah, isian & testid tetap
 * (`cb-create-wizard` kini kartu pop-up, `cb-create-*`).
 */
import ResponsiveTable from "../../../components/ResponsiveTable";
import { useCallback, useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import { Plus, ChevronRight, ChevronLeft, Info, AlertTriangle, PackageSearch } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { moneyPost } from "../../../utils/moneyRequest";
import { belumPasti } from "../../../utils/intentKeys";
import useIntentKey from "../../../hooks/useIntentKey";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { KNSelect } from "../../../components/KNSelect";
import { diffMoney, formatCurrency, isMasked, sumMoney } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import WizardCreditPicker from "./WizardCreditPicker";
import { fmtDate } from "./contraBonApi";

const STEPS = [
  { n: 1, label: "Pilih supplier" },
  { n: 2, label: "Pilih faktur" },
  { n: 3, label: "Periksa & terbitkan" },
];

/** Koneksi putus (tanpa jawaban) atau server galat 5xx: jawaban tidak disimpan server, kirim ulang dengan kunci sama. */
const isTransient = belumPasti;   // G1-F — termasuk 409 "masih diproses": rantai berhenti, kunci tiap langkah ditahan

export default function ContraBonCreateWizard({ suppliers, presetSupplierId, selectedEntity,
  onClose, onCreated, onError }) {
  const [step, setStep] = useState(presetSupplierId ? 2 : 1);
  const [supplierId, setSupplierId] = useState(presetSupplierId || "");
  const [prep, setPrep] = useState(null);
  const [picked, setPicked] = useState({});          // bill_id -> true
  const [amounts, setAmounts] = useState({});        // bill_id -> nominal (opsional)
  const [credPick, setCredPick] = useState({});      // ref_id -> true (potongan otomatis)
  const [credAmt, setCredAmt] = useState({});        // ref_id -> nominal (opsional)
  const [potonganDiubah, setPotonganDiubah] = useState(false);
  const [cycleDate, setCycleDate] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [pic, setPic] = useState("");
  const [notes, setNotes] = useState("");
  const [submitNow, setSubmitNow] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — satu niat per LANGKAH rantai terbitkan → potongan → ajukan. Kunci tiap langkah bertahan sampai SELURUH
  // rantai selesai: bila koneksi putus di langkah 2/3 lalu "Terbitkan" ditekan lagi, langkah 1 dikirim ulang dengan
  // kunci yang sama dan server memutar ulang jawabannya (kontrabon yang sama), bukan menerbitkan nomor kedua.
  const createIntent = useIntentKey("cbnew");
  const dedIntent = useIntentKey("cbwded");
  const submitIntent = useIntentKey("cbwsub");

  const supplierOptions = useMemo(
    () => (suppliers || []).map((s) => ({
      value: s.id, label: `${s.name}${s.code ? ` · ${s.code}` : ""}`,
    })), [suppliers]);

  const loadPrepare = useCallback(async (sid) => {
    if (!sid) return;
    setLoading(true); setErr("");
    try {
      const r = await axios.get(`${API}/contra-bons/prepare`, {
        params: { supplier_id: sid, ...(selectedEntity && selectedEntity !== "all"
          ? { entity_id: selectedEntity } : {}) },
      });
      const d = r.data || {};
      setPrep(d);
      setCycleDate((d.suggested || {}).cycle_date || "");
      setDueDate((d.suggested || {}).due_date || "");
      setPic(((d.supplier || {}).invoice_exchange || {}).pic_name || "");
      // Semua faktur yang tersedia dicentang lebih dulu: itulah kebiasaan lapangan
      // (supplier membawa SEMUA fakturnya), petugas hanya perlu membatalkan yang ditunda.
      const all = {};
      (d.bills || []).forEach((b) => { all[b.bill_id] = true; });
      setPicked(all);
      setAmounts({});
      setCredPick({});
      setCredAmt({});
      setPotonganDiubah(false);
    } catch (e) {
      setPrep(null);
      setErr(apiErrorText(e));
      onError?.(e);
    } finally { setLoading(false); }
  }, [selectedEntity, onError]);

  useEffect(() => { if (supplierId) loadPrepare(supplierId); }, [supplierId, loadPrepare]);

  const bills = prep?.bills || [];
  const chosen = bills.filter((b) => picked[b.bill_id]);
  const chosenTotal = sumMoney(chosen.map((b) => (amounts[b.bill_id] === undefined || amounts[b.bill_id] === "" ? b.outstanding : amounts[b.bill_id])));
  const poCount = new Set(chosen.map((b) => b.po_number).filter(Boolean)).size;
  const credits = prep?.credits || { purchase_returns: [], supplier_advances: [] };
  const creditList = [...credits.purchase_returns, ...credits.supplier_advances];
  const creditCount = creditList.length;
  const takenCredits = creditList.filter((c) => credPick[c.ref_id]);
  const creditsTotal = sumMoney(takenCredits.map((c) => (credAmt[c.ref_id] === undefined || credAmt[c.ref_id] === "" ? c.amount : credAmt[c.ref_id])));
  // PP-13 (PG-519) — nota debit dan uang muka yang tersedia dicentang lebih dulu, seperti fakturnya, sampai sebesar nilai fakturnya; petugas
  // tinggal membatalkan yang ditunda. Berhenti begitu potongannya diubah orang.
  useEffect(() => {
    if (!prep || potonganDiubah || isMasked(chosenTotal)) return;
    const otomatis = prep.potong_otomatis || {};
    let ruang = Math.round(Number(chosenTotal || 0) * 100);
    const pilih = {}; const nominal = {};
    [...(otomatis.nota_debit === false ? [] : prep.credits?.purchase_returns || []), ...(otomatis.uang_muka === false ? [] : prep.credits?.supplier_advances || [])]
      .filter((c) => !c.ap_ledger || c.ap_ledger === (chosen[0]?.ap_ledger || "usaha")).forEach((c) => {
        const ambil = Math.min(ruang, Math.round(Number(c.amount || 0) * 100));
        if (!(ambil > 0)) return;
        pilih[c.ref_id] = true;
        if (ambil < Math.round(Number(c.amount || 0) * 100)) nominal[c.ref_id] = String(ambil / 100);
        ruang -= ambil;
      });
    setCredPick(pilih); setCredAmt(nominal);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prep, chosenTotal, potonganDiubah]);
  const selisih = diffMoney(chosenTotal, creditsTotal);
  const netAfter = isMasked(selisih) ? selisih : Math.round(selisih * 100) / 100;

  /**
   * Terbitkan kontrabon LALU tempelkan potongan yang dipilih.
   *
   * Urutannya sengaja begini: nomor kontrabon & penjaga faktur (INV-CB-01) lahir dari
   * `POST /contra-bons`, sedangkan tiap potongan punya penjaganya sendiri (INV-CB-04:
   * satu nota debit / uang muka hanya boleh dipakai sekali) yang HARUS dijalankan
   * backend, bukan ditebak layar. Karena itu "Ajukan langsung" ditunda sampai seluruh
   * potongan menempel — kalau tidak, kontrabon sudah berpindah status dan potongan
   * ditolak ("hanya boleh sebelum verifikasi").
   *
   * PK-12 — penolakan bisnis (4xx) potongan/pengajuan tetap dikumpulkan di `failed` seperti sebelumnya. Koneksi putus
   * atau 5xx di langkah 2/3 MENGHENTIKAN rantai (wizard tetap terbuka) supaya "Terbitkan" bisa diulang dengan kunci
   * yang sama per langkah; langkah yang sudah sampai ke server diputar ulang, bukan dijalankan dua kali.
   */
  async function create() {
    setSaving(true); setErr("");
    let made = null;
    const body = {
      supplier_id: supplierId,
      entity_id: prep?.entity_id || "",
      bills: chosen.map((b) => ({
        bill_id: b.bill_id,
        applied_amount: amounts[b.bill_id] === undefined || amounts[b.bill_id] === ""
          ? null : Number(amounts[b.bill_id]),
      })),
      cycle_date: cycleDate,
      due_date: dueDate,
      supplier_pic: pic.trim(),
      notes: notes.trim(),
      submit_now: false,
    };
    try {
      try {
        const r = await moneyPost(`${API}/contra-bons`, body, createIntent.keyFor(body));
        made = r.data;
      } catch (e) {
        createIntent.settle(e);   // server sudah memutus (4xx) → percobaan berikut = niat baru; belum pasti → kunci ditahan
        throw e;
      }
      const failed = [];
      const deds = takenCredits.map((c) => ({
        c,
        body: {
          kind: c.kind,
          ref_id: c.ref_id,
          amount: credAmt[c.ref_id] === undefined || credAmt[c.ref_id] === ""
            ? null : Number(credAmt[c.ref_id]),
          note: `Dipotong saat tukar faktur — ${c.label}`,
        },
      }));
      // Satu niat untuk langkah 2 (seluruh potongan); tiap potongan memakai turunan kunci itu karena jalurnya sama.
      const dedKey = deds.length ? dedIntent.keyFor({ cb: made.id, deds: deds.map((d) => d.body) }) : "";
      for (let i = 0; i < deds.length; i += 1) {
        const { c, body: db } = deds[i];
        try {
          const d = await moneyPost(`${API}/contra-bons/${made.id}/deductions`, db, `${dedKey}-${i + 1}`);
          made = d.data;
        } catch (e) {
          if (isTransient(e)) { dedIntent.settle(e); throw e; }
          failed.push(`${c.ref_number || c.label}: ${apiErrorText(e)}`);
        }
      }
      if (submitNow) {
        try {
          const s = await moneyPost(`${API}/contra-bons/${made.id}/submit`, {},
            submitIntent.keyFor({ id: made.id, aksi: "submit" }));
          made = s.data;
        } catch (e) {
          if (isTransient(e)) { submitIntent.settle(e); throw e; }
          failed.push(`Pengajuan: ${apiErrorText(e)}`);
        }
      }
      createIntent.done(); dedIntent.done(); submitIntent.done();
      onCreated(made, failed);
    } catch (e) {
      const why = apiErrorText(e);
      setErr(made
        ? `Kontrabon ${made.number || ""} sudah terbit, tetapi langkah lanjutannya terputus: ${why} Tekan `
          + "“Terbitkan kontrabon” lagi untuk melanjutkan — kontrabon yang sama dipakai ulang."
        : why);
      onError?.(e);
    } finally { setSaving(false); }
  }

  return (
    <FormModal open onClose={onClose} size="lg" icon={Plus} title="Kontrabon baru · tukar faktur supplier"
      testId="cb-create-wizard" busy={saving}
      footer={(
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* G1-24 — tombol Kembali tidak tampil di langkah 1. */}
          {step > 1 ? (
            <button type="button" className="secondary-button" data-testid="cb-create-back" disabled={saving}
              onClick={() => setStep((st) => Math.max(1, st - 1))}>
              <ChevronLeft size={14} /> Kembali
            </button>
          ) : <span />}
          <div className="ml-auto flex items-center gap-2">
            <button type="button" className="secondary-button" onClick={onClose} disabled={saving}>Batal</button>
            {step < 3
              ? (
                <button type="button" className="primary-button" data-testid="cb-create-next"
                  disabled={(step === 1 && (!supplierId || !prep))
                    || (step === 2 && chosen.length === 0)}
                  onClick={() => setStep((st) => st + 1)}>
                  Lanjut <ChevronRight size={14} />
                </button>
              )
              : (
                <button type="button" className="primary-button" data-testid="cb-create-submit"
                  disabled={saving || chosen.length === 0 || netAfter < 0} onClick={create}>
                  {saving ? "Menerbitkan…" : "Terbitkan kontrabon"}
                </button>
              )}
          </div>
        </div>
      )}>
      <div className="-mx-4 -mt-3.5 mb-3 flex flex-wrap items-center gap-2 border-b border-kn-divider bg-kn-neutral-soft px-4 py-2">
        {STEPS.map((s) => (
          <div key={s.n} className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-fs-12 ${
            step === s.n ? "bg-kn-action-soft font-bold text-kn-action"
              : step > s.n ? "text-kn-success-text" : "text-kn-text-2"}`}
            data-testid={`cb-create-step-${s.n}`}>
            <span className={`flex h-4 w-4 items-center justify-center rounded-full text-fs-12 font-bold ${
              step >= s.n ? "bg-kn-action text-white" : "bg-kn-neutral-soft text-kn-text-2"}`}>
              {s.n}
            </span>
            {s.label}
          </div>
        ))}
        {/* G1-24 — supplier terpilih selalu terlihat di kepala langkah (dulu hilang saat dibuka dari baris GR). */}
        {step > 1 && (prep?.supplier?.name || prep?.supplier_name) && (
          <span className="ml-auto truncate text-fs-12 text-kn-neutral" data-testid="cb-create-supplier-name">
            Supplier: <b>{prep?.supplier?.name || prep?.supplier_name}</b>
          </span>
        )}
      </div>

      <div>
        {err && (
          <ErrorNotice message={err} onRetry={supplierId ? () => loadPrepare(supplierId) : undefined}
            onDismiss={() => setErr("")} testId="cb-create-error" />
        )}

        {step === 1 && (
          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                Supplier yang datang menukar faktur
              </label>
              <KNSelect data-testid="cb-create-supplier" value={supplierId}
                onValueChange={setSupplierId} options={supplierOptions} className="field"
                placeholder="Pilih supplier" />
            </div>
            {loading && <p className="text-fs-12 text-kn-text-2">Merakit kandidat faktur…</p>}
            {prep && (
              <div className="space-y-2" data-testid="cb-create-prep-summary">
                <div className="grid grid-cols-1 gap-3 min-[420px]:grid-cols-2 md:grid-cols-4">
                  <div className="stat-card">
                    <p className="stat-label">Tagihan siap</p>
                    <p className="stat-value text-kn-action">{bills.length}</p>
                    <p className="text-fs-12 text-kn-text-2">
                      {formatCurrency(prep.bills_total)}
                    </p>
                  </div>
                  <div className="stat-card">
                    <p className="stat-label">Potongan tersedia</p>
                    <p className="stat-value text-kn-warning-text">{creditCount}</p>
                    <p className="text-fs-12 text-kn-text-2">
                      {formatCurrency(prep.credits_total)}
                    </p>
                  </div>
                  <div className="stat-card">
                    <p className="stat-label">Belum ditagih</p>
                    <p className="stat-value">
                      {formatCurrency((prep.unbilled_receipts || {}).total_value)}
                    </p>
                    <p className="text-fs-12 text-kn-text-2">
                      {(prep.unbilled_receipts || {}).po_count || 0} PO
                    </p>
                  </div>
                  <div className="stat-card">
                    <p className="stat-label">Termin</p>
                    <p className="stat-value">
                      {(prep.supplier || {}).payment_term_code || "—"}
                    </p>
                    <p className="text-fs-12 text-kn-text-2">
                      jatuh tempo diusulkan {fmtDate((prep.suggested || {}).due_date)}
                    </p>
                  </div>
                </div>
                {((prep.supplier || {}).invoice_exchange || {}).mode !== "none" && (
                  <p className="flex items-start gap-1 rounded-md bg-kn-neutral-soft px-2 py-1.5 text-fs-12 text-kn-text">
                    <Info size={11} className="mt-[2px] shrink-0" />
                    Supplier ini punya jadwal tukar faktur tersimpan — pengingat H-n akan terbit
                    otomatis menjelang siklusnya.
                  </p>
                )}
                {(prep.unbilled_receipts || {}).overdue_count > 0 && (
                  <p className="flex items-start gap-1 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text">
                    <PackageSearch size={11} className="mt-[2px] shrink-0" />
                    {(prep.unbilled_receipts || {}).overdue_count} PO sudah tertunggak: barang
                    diterima tapi fakturnya belum datang. Tagih supplier saat tukar faktur ini.
                  </p>
                )}
              </div>
            )}
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3">
            {bills.length === 0
              ? (
                <p className="rounded-md bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text"
                  data-testid="cb-create-no-bills">
                  Tidak ada tagihan supplier yang siap dikontrabon. Tagihan harus berstatus
                  Terposting, masih ada sisa hutang, dan belum dipegang kontrabon lain.{" "}
                  <a className="font-semibold underline" href="?view=vendor-bills">Buka Tagihan Supplier</a>
                </p>
              )
              : (
                <ResponsiveTable testId="cb-create-bills" terpilih={(b) => !!picked[b.bill_id]} rowKey="bill_id" what="tagihan" rows={bills} rowTestId={(b) => `cb-create-bill-${b.bill_id}`} columns={[
                  { key: "bill_number", header: "Tagihan", render: (b) => (
                    <label className="flex min-h-11 cursor-pointer items-center gap-2">
                      <input type="checkbox" className="h-5 w-5 shrink-0" data-testid={`cb-create-pick-${b.bill_id}`} checked={!!picked[b.bill_id]}
                        onChange={(e) => { const ya = e.target.checked; setPicked((p) => ({ ...p, [b.bill_id]: ya })); }} />
                      <span><b>{b.bill_number}</b><span className="block text-fs-12 font-normal text-kn-text-2">Faktur pemasok {b.supplier_invoice_no || "belum diisi"}</span></span>
                    </label>
                  ) },
                  { key: "po_number", header: "PO" },
                  { key: "due_date", header: "Jatuh tempo", render: (b) => fmtDate(b.due_date) },
                  { key: "outstanding", header: "Sisa hutang", align: "right", mobile: "amount", render: (b) => (
                    <>{formatCurrency(b.outstanding)}{Number(b.claim_deduction) > 0 && <span className="block text-fs-12 font-normal text-kn-warning-text">Sudah termasuk potongan makloon {formatCurrency(b.claim_deduction)}</span>}</>
                  ) },
                  { key: "ditarik", header: "Ditarik ke kontrabon", align: "right", mobileWrap: true, render: (b) => (
                    <MoneyInput testId={`cb-create-amount-${b.bill_id}`} className="input-field w-[140px] text-right max-sm:w-full" disabled={!picked[b.bill_id]}
                      placeholder={isMasked(b.outstanding) ? "seluruhnya" : String(Math.round(Number(b.outstanding || 0)))}
                      value={amounts[b.bill_id] ?? ""} onChange={(v) => setAmounts((a) => ({ ...a, [b.bill_id]: v }))} />
                  ) },
                ]} />
              )}

            {(prep?.makloon_attached || []).length > 0 && (
              <div className="rounded-md border border-kn-divider bg-kn-neutral-soft px-3 py-2"
                data-testid="cb-create-makloon-info">
                <p className="flex items-center gap-1 text-fs-12 font-bold text-kn-warning-text">
                  <AlertTriangle size={11} /> Potongan klaim makloon sudah menempel di faktur
                </p>
                {(prep.makloon_attached || []).map((m) => (
                  <p key={m.bill_id} className="mt-0.5 text-fs-12 text-kn-text">
                    {m.bill_number} · {formatCurrency(m.amount)} — {m.note}
                  </p>
                ))}
              </div>
            )}

            <WizardCreditPicker credits={creditList} picked={credPick} amounts={credAmt}
              onTogglePick={(id, on) => { setPotonganDiubah(true); setCredPick((st) => ({ ...st, [id]: on })); }}
              onChangeAmount={(id, v) => { setPotonganDiubah(true); setCredAmt((st) => ({ ...st, [id]: v })); }} />

            <p className="text-fs-12 text-kn-text-2" data-testid="cb-create-selected-summary">
              Terpilih <b>{chosen.length}</b> faktur dari <b>{poCount}</b> PO · nilai{" "}
              <b>{formatCurrency(chosenTotal)}</b>
              {takenCredits.length > 0 && (
                <>
                  {" · potongan "}<b className="text-kn-warning-text">
                    {formatCurrency(creditsTotal)}
                  </b>
                  {" → dibayar "}<b className={netAfter < 0 ? "text-kn-danger-text" : "text-kn-action"}>
                    {formatCurrency(netAfter)}
                  </b>
                </>
              )}
            </p>
            {netAfter < 0 && (
              <p className="rounded-md bg-kn-danger-soft px-2 py-1.5 text-fs-12 text-kn-danger-text"
                data-testid="cb-create-negative-warning">
                Total potongan melebihi nilai faktur — nilai bersih kontrabon tidak boleh
                negatif. Kurangi nominal potongan atau tambahkan faktur.
              </p>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Tanggal tukar faktur
                </label>
                <KNDatePicker data-testid="cb-create-cycle-date" value={cycleDate} onChange={setCycleDate} clearable={false} />
              </div>
              <div>
                <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                  Jatuh tempo pembayaran
                </label>
                <KNDatePicker data-testid="cb-create-due-date" value={dueDate} onChange={setDueDate} />
                <p className="mt-1 text-fs-12 text-kn-text-2">
                  Diusulkan dari termin supplier ({(prep?.suggested || {}).term_days || 0} hari).
                </p>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">
                Yang menyerahkan faktur (pihak supplier)
              </label>
              <input data-testid="cb-create-pic" className="input-field w-full" value={pic}
                onChange={(e) => setPic(e.target.value)}
                placeholder="Nama pengantar faktur — tercetak di tanda terima" />
            </div>
            <div>
              <label className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Catatan</label>
              <textarea data-testid="cb-create-notes" className="textarea w-full" rows={2}
                value={notes} onChange={(e) => setNotes(e.target.value)}
                placeholder="Mis. 3 faktur asli diterima, 1 masih fotokopi menyusul." />
            </div>

            <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-3 py-2"
              data-testid="cb-create-review">
              <p className="text-fs-12 font-bold text-kn-text-2">
                Ringkasan
              </p>
              <p className="mt-1 text-fs-12 text-kn-text">
                {(prep?.supplier || {}).name} · <b>{chosen.length}</b> faktur dari{" "}
                <b>{poCount}</b> PO · nilai <b>{formatCurrency(chosenTotal)}</b>
              </p>
              {takenCredits.length > 0 && (
                <p className="mt-0.5 text-fs-12 text-kn-text"
                  data-testid="cb-create-review-credits">
                  Potongan langsung: <b>{takenCredits.length}</b> dokumen ·{" "}
                  <b className="text-kn-warning-text">{formatCurrency(creditsTotal)}</b> → yang
                  dibayar <b className="text-kn-action">{formatCurrency(netAfter)}</b>
                </p>
              )}
              <p className="mt-0.5 text-fs-12 text-kn-text-2">
                Nomor kontrabon terbit otomatis mengikuti kode PT.
                {takenCredits.length > 0
                  ? " Potongan ditempelkan sesudah nomor terbit, masing-masing lewat"
                    + " penjaganya sendiri."
                  : ""}
              </p>
            </div>

            <label className="flex items-center gap-1.5 text-fs-12 text-kn-text">
              <input type="checkbox" data-testid="cb-create-submit-now" checked={submitNow}
                onChange={(e) => setSubmitNow(e.target.checked)} />
              Langsung ajukan untuk verifikasi 3-way match
            </label>
          </div>
        )}
      </div>
    </FormModal>
  );
}
