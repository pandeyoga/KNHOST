/**
 * PaymentVarianceDialog — FASE G-3 · dialog **Selisih Pembayaran** (lebih / kurang bayar).
 *
 * Bahasa manusia lebih dulu:
 *   “Dibayar Rp 9.950.000, seharusnya Rp 10.000.000. Kurang Rp 50.000 — mau bagaimana?”
 *
 * Lalu 3 kartu pilihan dengan DAMPAK masing-masing, label alasan WAJIB, dan input
 * tambahan sesuai pilihan (tanggal baru untuk ubah jadwal · pesanan tujuan untuk alokasi ·
 * cara pengembalian untuk refund). Dipakai dua tempat dengan komponen yang sama:
 *   • saat kwitansi dibuat (`onConfirm` mengembalikan payload ke form kwitansi);
 *   • saat diputus belakangan dari antrean Selisih Bayar.
 *
 * Fase 4 · R2 (L-03) — `.modal-card` buatan sendiri (klik latar tanpa gestur utuh, tanpa Esc) → `FormModal` baku:
 * Esc lewat tumpukan lapisan (aman di atas pop-up Kwitansi), kaki Batal/Simpan menempel, layar penuh di HP. API
 * (props) & testid tetap (`payment-variance-dialog` kini di kartu pop-up, `pv-cancel`, `pv-submit`, `pv-error`, …);
 * × kepala kini `payment-variance-dialog-close` (dulu `pv-close`, tidak dipakai uji/tur).
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, ArrowRightLeft, CalendarClock, Coins, Eraser, HandCoins, Loader2, PiggyBank, Scale,
} from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { money } from "./paymentApi";
import MoneyInput from "../../../components/MoneyInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { canonicalMethod, usePaymentMethods } from "../../../config/paymentMethods";
// PK-20 — "kembalikan dana" melahirkan kas keluar: rekening sumber wajib (rekening aktif PT kwitansi).
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../../components/CashAccountField";
import { useEntityScope } from "../../../context/EntityScopeContext";
import axios, { API } from "../../../services/apiClient";

// PK-42 (UX-18) — nominal alokasi (teks `MoneyInput`, koma desimal boleh) → angka; kosong/tak sah → 0.
const amt = (v) => { const n = parseDecimal(v); return Number.isFinite(n) ? n : 0; };

const ICONS = {
  outstanding: Coins,
  reschedule: CalendarClock,
  writeoff: Eraser,
  deposit: PiggyBank,
  allocate: ArrowRightLeft,
  refund: HandCoins,
};

// PM-T1 — cara pengembalian dari daftar induk cara bayar (arah keluar); label menyebut buku kasnya.
const refundOptions = (methods) => methods.filter((m) => m.needs_account === "bank" || m.needs_account === "kas")
  .map((m) => ({ value: m.code, label: `${m.name} (${m.needs_account === "kas" ? "Kas Kecil" : "Kas Besar"})` }));

function Sentence({ a }) {
  const gap = Math.abs(Number(a?.delta || 0));
  const under = Number(a?.delta || 0) < 0;
  // UAT 24 Okt (audit UI tahap 2) — G1-12: batas 0/kosong (takar ulang sesudah alokasi) tidak boleh menjadi
  // "seharusnya Rp 0"; pakai `expected` yang sama dengan tabel antrean.
  const should = Number(a?.boundary) > 0 ? a.boundary : a?.expected;
  return (
    <p className="text-fs-13 leading-relaxed text-kn-text" data-testid="pv-sentence">
      Dibayar <b className="tabular-nums">{money(a?.funds)}</b>, seharusnya{" "}
      <b className="tabular-nums">{money(should)}</b>{" "}
      <span className="text-kn-text-2">({a?.boundary_label || "tagihan yang jatuh tempo"})</span>.{" "}
      <b className={under ? "text-kn-danger-text" : "text-kn-warning-text"}>
        {under ? "Kurang" : "Lebih"} {money(gap)}
      </b>{" "}
      — mau bagaimana?
    </p>
  );
}

export default function PaymentVarianceDialog({
  assessment,
  reasons = [],
  busy = false,
  error = "",
  submitLabel = "Simpan keputusan",
  onCancel,
  onConfirm,
}) {
  const a = assessment || {};
  const options = useMemo(() => a.options || [], [a.options]);
  const [kind, setKind] = useState("");
  const [reasonCode, setReasonCode] = useState("");
  const [note, setNote] = useState("");
  const [dueDate, setDueDate] = useState(a.suggested_due_date || "");
  const [method, setMethod] = useState(canonicalMethod(a?.policy?.refund_method, "transfer"));
  const [alloc, setAlloc] = useState({});
  const payMethods = usePaymentMethods("keluar", a.entity_id || "");
  const methodOptions = useMemo(() => refundOptions(payMethods.methods), [payMethods.methods]);
  const { selectedEntity } = useEntityScope();
  const [accountId, setAccountId] = useState("");
  const [accState, setAccState] = useState("memuat");
  const refundBlocked = kind === "refund" && cashAccountBlocked(accState, accountId);

  const gap = Math.round(Math.abs(Number(a.delta || 0)) * 100) / 100;
  const under = Number(a.delta || 0) < 0;

  useEffect(() => {
    const dflt = options.find((o) => o.default && o.available) || options.find((o) => o.available);
    setKind(dflt?.value || "");
    setDueDate(a.suggested_due_date || "");
    setMethod(canonicalMethod(a?.policy?.refund_method, "transfer"));
    // Alokasi diisi otomatis serakah (tertua dulu) supaya petugas cukup memeriksa.
    const next = {};
    let left = gap;
    (a.others || []).forEach((o) => {
      const take = Math.min(left, Number(o.outstanding || 0));
      if (take > 0) { next[o.order_id] = Math.round(take * 100) / 100; left = Math.round((left - take) * 100) / 100; }
    });
    setAlloc(next);
    // P1-D (S-11) — alasan tidak diisikan: catatan ini dipakai laporan, jadi harus pilihan orangnya. Yang lazim hanya disebut.
    setReasonCode("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.direction, a.delta, options.length, reasons.length]);

  const allocTotal = useMemo(
    () => Math.round(Object.values(alloc).reduce((s, v) => s + amt(v), 0) * 100) / 100,
    [alloc],
  );

  // Uji peran kustom 18 Nov (agen A) — hapus sisa / pengembalian dana diputus Aturan Persetujuan
  // (`payment_variance.hapus_sisa`, KP-T4), bukan "manager / admin". Dulu layar menulis id peran mentah ("wajib manager")
  // dan menawarkan pilihan itu kepada peran kustom yang lalu ditolak server. Kini layar bertanya ke server; jawaban
  // "tidak" yang jelas (ber-`code`) menonaktifkan pilihan dengan kalimat server. Gagal bertanya = perilaku lama.
  const perluWewenang = options.some((o) => o.requires_role);
  const [wewenang, setWewenang] = useState(null);
  useEffect(() => {
    if (!perluWewenang) { setWewenang(null); return undefined; }
    let hidup = true;
    Promise.resolve(axios.get(`${API}/approval-policies/can-decide/me`, { params: {
      doc_kind: "payment_variance.hapus_sisa", entity_id: a.entity_id || undefined, amount: gap } }))
      .then((r) => { if (hidup) setWewenang(r?.data?.allowed === false && r.data.code ? { message: r.data.message || "" } : null); })
      .catch(() => { if (hidup) setWewenang(null); });
    return () => { hidup = false; };
  }, [perluWewenang, a.entity_id, gap]);
  const ditolakWewenang = (o) => Boolean(o?.requires_role && wewenang);
  useEffect(() => {   // pilihan bawaan yang ternyata di luar wewenang → pindah ke pilihan pertama yang boleh
    if (!wewenang) return;
    const cur = options.find((o) => o.value === kind);
    if (cur && cur.requires_role) setKind((options.find((o) => o.available && !o.requires_role) || {}).value || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wewenang]);
  const picked = options.find((o) => o.value === kind);
  const allocInvalid = kind === "allocate" && (allocTotal <= 0 || allocTotal > gap + 0.01);
  const canSubmit = !!kind && !!reasonCode && !busy && !allocInvalid
    && (kind !== "reschedule" || !!dueDate) && !refundBlocked && !ditolakWewenang(picked);

  const lazim = reasons.find((r) => r.code === (under ? "partial_payment_agreed" : "customer_overtransfer"))?.label || "";
  const sebabMati = canSubmit || busy ? "" : !kind ? "Pilih keputusannya dulu." : ditolakWewenang(picked) ? "Pilih keputusan lain, yang ini di luar wewenang Anda."
    : allocInvalid ? "Periksa jumlah alokasinya." : kind === "reschedule" && !dueDate ? "Isi tanggal jatuh tempo baru."
      : !reasonCode ? "Pilih alasannya dulu." : "";

  function submit() {
    const payload = { kind, reason_code: reasonCode, note };
    if (kind === "reschedule") payload.due_date = dueDate;
    if (kind === "refund") {
      payload.method = method; payload.amount = gap;
      if (accountId) payload.account_id = accountId;
    }
    if (kind === "allocate") {
      payload.allocations = Object.entries(alloc)
        .filter(([, v]) => amt(v) > 0)
        .map(([order_id, v]) => ({ order_id, amount: amt(v) }));
      payload.amount = allocTotal;
    }
    onConfirm?.(payload);
  }

  return (
    <FormModal open onClose={() => onCancel?.()} icon={Scale} testId="payment-variance-dialog" busy={busy}
      title={`Selisih Pembayaran · ${under ? "Kurang bayar" : "Lebih bayar"}`}
      subtitle={`${a.customer_name || "Pelanggan"} · toleransi otomatis ${money(a.tolerance)}. `
        + "Setiap selisih di luar toleransi wajib punya keputusan berlabel."}
      footer={(
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-fs-12 text-kn-text-2">
            Keputusan tercatat sebagai dokumen bernomor beserta nama pemutus.
          </span>
          <div className="ml-auto flex items-center gap-2">
            {refundBlocked && (
              <span className="text-fs-12 text-kn-text-2" data-testid="pv-account-reason">
                {cashAccountBlockReason(accState)}
              </span>
            )}
            {!refundBlocked && sebabMati && <span className="text-fs-12 text-kn-warning-text" data-testid="pv-blocked">{sebabMati}</span>}
            <button type="button" className="secondary-button" onClick={onCancel}
              disabled={busy} data-testid="pv-cancel">Batal</button>
            <button type="button" className="primary-button" onClick={submit}
              disabled={!canSubmit} data-testid="pv-submit">
              {busy ? <Loader2 size={13} className="animate-spin" /> : null} {submitLabel}
            </button>
          </div>
        </div>
      )}>
      <div className="space-y-3">
        <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-3">
          <Sentence a={a} />
          {(a.explain || []).length > 0 && (
            <ul className="mt-1.5 space-y-0.5" data-testid="pv-explain">
              {(a.explain || []).map((e, i) => (
                <li key={i} className="text-fs-12 text-kn-text-2">• {e}</li>
              ))}
            </ul>
          )}
        </div>

        <div className="grid gap-2" data-testid="pv-options">
          {options.map((o) => {
            const Icon = ICONS[o.value] || Coins;
            const active = kind === o.value;
            const bisa = o.available && !ditolakWewenang(o);
            return (
              <button key={o.value} type="button" disabled={!bisa}
                data-testid={`pv-option-${o.value}`} data-selected={active ? "1" : "0"}
                onClick={() => bisa && setKind(o.value)}
                className={`flex w-full items-start gap-2.5 rounded-lg border p-2.5 text-left transition-colors ${
                  active ? "border-kn-action bg-kn-action-soft"
                    : bisa ? "border-kn-divider bg-white hover:border-kn-action"
                      : "border-kn-divider bg-kn-neutral-soft opacity-60"}`}>
                <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${
                  active ? "bg-kn-action text-white" : "bg-kn-neutral-soft text-kn-neutral"}`}>
                  <Icon size={14} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-1.5">
                    <b className="text-fs-13 text-kn-text">{o.label}</b>
                    {o.default && (
                      <span className="rounded bg-kn-success-soft px-1.5 py-0.5 text-fs-12 font-medium text-kn-success-text">
                        disarankan
                      </span>
                    )}
                    {o.requires_role && (
                      <span className="rounded bg-kn-warning-soft px-1.5 py-0.5 text-fs-12 font-medium text-kn-warning-text">
                        perlu wewenang
                      </span>
                    )}
                  </span>
                  <span className="mt-0.5 block text-fs-12 text-kn-neutral">{o.help}</span>
                  <span className="mt-0.5 block text-fs-12 text-kn-text-2">Dampak: {o.impact}</span>
                  {!o.available && o.unavailable_reason && (
                    <span className="mt-0.5 block text-fs-12 font-semibold text-kn-danger-text">
                      {o.unavailable_reason}
                    </span>
                  )}
                  {o.available && ditolakWewenang(o) && wewenang.message && (
                    <span className="mt-0.5 block text-fs-12 font-semibold text-kn-danger-text" data-testid={`pv-option-wewenang-${o.value}`}>
                      {wewenang.message}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>

        {kind === "reschedule" && (
          <div className="grid gap-1 rounded-lg border border-kn-divider bg-white p-2.5">
            <label className="kicker">Jatuh tempo baru untuk sisa {money(gap)}</label>
            <KNDatePicker value={dueDate} data-testid="pv-due-date" onChange={setDueDate} />
            <p className="text-fs-12 text-kn-text-2">
              Baris jadwal akan dipecah: bagian yang sudah dibayar tetap, sisanya pindah ke
              tanggal ini. Jumlah seluruh rencana tidak berubah.
            </p>
          </div>
        )}

        {kind === "refund" && (
          <div className="grid gap-1 rounded-lg border border-kn-divider bg-white p-2.5">
            <label className="kicker">Cara pengembalian {money(gap)}</label>
            <KNSelect className="field" value={method} onValueChange={setMethod}
              data-testid="pv-refund-method" options={methodOptions} />
            <CashAccountField entityId={a.entity_id || selectedEntity}
              cashType={payMethods.isCash?.(method) ? "kas_kecil" : "kas_besar"} value={accountId}
              onChange={setAccountId} onState={setAccState} label="Rekening sumber" testId="pv-refund-account" />
            <p className="text-fs-12 text-kn-text-2">
              Kas keluar dicatat di buku kas & berjurnal (Uang Muka Pelanggan turun).
            </p>
          </div>
        )}

        {kind === "allocate" && (
          <div className="rounded-lg border border-kn-divider bg-white p-2.5">
            <div className="mb-1.5 flex items-center justify-between">
              <label className="kicker">Pesanan terbuka lain</label>
              <span className={`text-fs-12 font-semibold tabular-nums ${
                allocInvalid ? "text-kn-danger-text" : "text-kn-success-text"}`} data-testid="pv-alloc-total">
                {money(allocTotal)} / {money(gap)}
              </span>
            </div>
            <div className="max-h-[180px] space-y-1 overflow-y-auto">
              {(a.others || []).length === 0 && (
                <p className="py-2 text-center text-fs-12 text-kn-text-2">
                  Tidak ada pesanan terbuka lain.
                </p>
              )}
              {(a.others || []).map((o) => (
                <div key={o.order_id} className="flex items-start gap-2 text-fs-12"
                  data-testid={`pv-alloc-row-${o.order_id}`}>
                  <span className="min-w-0 flex-1">
                    <b className="text-kn-action">{o.number}</b>
                    <span className="ml-1 text-fs-12 text-kn-text-2">
                      sisa {money(o.outstanding)}
                    </span>
                  </span>
                  <div className="w-40">
                    <MoneyInput className="field tabular-nums" testId={`pv-alloc-input-${o.order_id}`}
                      aria-label={`Nominal alokasi ${o.number || ""}`.trim()}
                      value={alloc[o.order_id] ?? ""} placeholder="0"
                      onChange={(t) => {
                        // Tidak boleh melebihi sisa tagihan pesanan itu (perilaku lama dipertahankan).
                        const n = amt(t);
                        const max = Number(o.outstanding || 0);
                        setAlloc((p) => ({ ...p, [o.order_id]: n > max ? max : n < 0 ? "" : t }));
                      }} />
                  </div>
                </div>
              ))}
            </div>
            {allocInvalid && (
              <p className="mt-1 flex items-center gap-1 text-fs-12 font-semibold text-kn-danger-text">
                <AlertTriangle size={11} /> Total alokasi harus lebih dari 0 dan tidak melebihi
                kelebihan bayar {money(gap)}.
              </p>
            )}
          </div>
        )}

        <div className="grid gap-2 md:grid-cols-2">
          <div className="grid gap-1">
            <label className="kicker">Alasan (wajib)</label>
            <KNSelect className="field" value={reasonCode} onValueChange={setReasonCode}
              data-testid="pv-reason" placeholder="Pilih alasan…"
              options={(reasons || []).map((r) => ({ value: r.code, label: r.label }))} />
          </div>
          <div className="grid gap-1">
            <label className="kicker">Catatan</label>
            <input className="field" value={note} data-testid="pv-note"
              onChange={(e) => setNote(e.target.value)}
              placeholder="Mis. hasil pembicaraan dengan pelanggan…" />
          </div>
        </div>

        {!reasonCode && (
          <p className="flex items-center gap-1 text-fs-12 text-kn-warning-text" data-testid="pv-reason-hint">
            <AlertTriangle size={11} className="shrink-0" /> Pilih alasan yang sebenarnya.{lazim && ` Yang paling sering: ${lazim}.`}
          </p>
        )}
        {picked?.requires_role && (
          <p className="text-fs-12 text-kn-text-2">
            Keputusan ini hanya bisa disimpan pemegang wewenang menurut Aturan Persetujuan (Pengaturan › Persetujuan).
          </p>
        )}
        {/* PK-38 — batas pengurang piutang tanpa uang masuk dari server (satu angka untuk hapus sisa & kasus). */}
        {Number(picked?.needs_second_person_above || 0) > 0 && (
          <p className="text-fs-12 text-kn-text-2" data-testid="pv-second-person-hint">
            Di atas {money(picked.needs_second_person_above)}, keputusan harus oleh orang yang berbeda dari pembuat dokumen.
          </p>
        )}
        {error && (
          <div className="notice-bar danger !py-1.5" data-testid="pv-error">
            <span className="text-fs-12">{error}</span>
          </div>
        )}
      </div>
    </FormModal>
  );
}
