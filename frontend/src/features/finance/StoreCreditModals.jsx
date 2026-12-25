/**
 * Pop-up Saldo Pelanggan — Pakai saldo, Sesuaikan saldo, Batalkan entri (dipakai Titipan & Saldo Pelanggan — `CustomerCreditView`, MN-T2; dulu StoreCreditView).
 *
 * Fase 4 · R2 (L-03) — diekstrak dari `StoreCreditView.jsx`; cangkang `Modal` buatan sendiri (`div fixed inset-0
 * z-[120]`, tanpa Esc/klik latar) → `FormModal` baku (Esc lewat tumpukan lapisan, klik latar gestur utuh, layar penuh
 * di HP). Isian, teks & testid tetap (`sc-*-modal`, `sc-*-modal-close`, `sc-*-cancel`, `sc-*-submit`, `sc-*-error`);
 * galat tetap di DALAM pop-up. Pilihan Tambah/Kurangi kini `aria-pressed` (saklar), aksen ungu → biru baku.
 */
import { useEffect, useState } from "react";
import {
  AlertTriangle, ArrowDownCircle, CheckCircle2, Loader2, Minus, Plus, RotateCcw, TicketPercent,
} from "lucide-react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import useIntentKey from "../../hooks/useIntentKey";
import { toast } from "../../hooks/use-toast";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";
import { moneyPost } from "../../utils/moneyRequest";
import { parseDecimal } from "../../utils/decimalInput";

/** Saldonya sudah berubah, tetapi jurnalnya tertahan: orang keuangan perlu tahu ke mana menuntaskannya. */
const beriTahuJurnal = (d) => {
  if (d?.gl_status === "failed") toast({ title: "Saldo sudah berubah, jurnalnya belum terbit",
    description: "Buka Posting Gagal lalu tekan Ulangi untuk menerbitkan jurnalnya." });
};

function ErrBox({ testId, children }) {
  return (
    <div role="alert" className="flex items-center gap-1.5 rounded-md bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text" data-testid={testId}>
      <AlertTriangle size={13} className="shrink-0" /> {children}
    </div>
  );
}

function Footer({ prefix, onClose, onSubmit, busy, disabled, danger = false, icon: Icon, label }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <button type="button" className="secondary-button" onClick={onClose} disabled={busy} data-testid={`${prefix}-cancel`}>Batal</button>
      <button type="button" className={danger ? "danger-button" : "primary-button"} onClick={onSubmit} disabled={busy || disabled}
        data-testid={`${prefix}-submit`}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Icon size={14} />} {label}
      </button>
    </div>
  );
}

export function RedeemModal({ row, onClose, onDone }) {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [amount, setAmount] = useState("");
  const [orderId, setOrderId] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const intent = useIntentKey("sc-pakai");

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const res = await axios.get(`${API}/store-credit/open-orders`, { params: { customer_id: row.customer_id } });
        const list = Array.isArray(res.data) ? res.data : [];
        setOrders(list);
        if (list.length) { setOrderId(list[0].order_id); }
      } catch (e) { setErr(apiErrorText(e, "Gagal memuat order AR.")); }
      finally { setLoading(false); }
    })();
  }, [row.customer_id]);

  const target = orders.find((o) => o.order_id === orderId);
  // A3 retur (pelatihan 18 Nov) — nilai saldo & tagihan bisa bersen (Nota Kredit/SO Rp …,50). Dulu dibulatkan ke rupiah
  // utuh: [Maks] pada saldo Rp 3.386.332,50 mengisi 3.386.333 → server menolak (melebihi saldo/sisa tagihan), dan Rp 0,50
  // tidak pernah bisa dipakai. Kini dibulatkan ke sen.
  const sen = (v) => Math.round((Number(v) || 0) * 100) / 100;
  const maxRedeem = sen(Math.min(row.balance || 0, target?.outstanding || 0));

  const submit = async () => {
    setErr(""); setOk("");
    const amt = sen(parseDecimal(amount || "0"));
    if (!amt || amt <= 0) { setErr("Masukkan jumlah > 0."); return; }
    if (amt > sen(row.balance) + 0.001) { setErr("Melebihi saldo pelanggan."); return; }
    setBusy(true);
    try {
      const body = { customer_id: row.customer_id, entity_id: row.entity_id || undefined, amount: amt };
      if (orderId) body.allocations = [{ order_id: orderId, amount: amt }];
      const res = await intent.send(body, (k) => moneyPost(`${API}/store-credit/redeem`, body, k));
      setOk(`Berhasil dipakai ${formatCurrency(res.data?.applied_amount)} (${res.data?.number}).`);
      setTimeout(onDone, 900);   // tombol tetap terkunci sampai jendela tertutup
    } catch (e) { setErr(apiErrorText(e, "Gagal memakai saldo pelanggan.")); setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={ArrowDownCircle} testId="sc-redeem-modal" busy={busy}
      title={`Pakai Saldo Pelanggan — ${row.customer_name || ""}`}
      footer={<Footer prefix="sc-redeem" onClose={onClose} onSubmit={submit} busy={busy} disabled={orders.length === 0}
        icon={ArrowDownCircle} label="Pakai Saldo" />}>
      <div className="space-y-3">
        <div className="rounded-md bg-kn-action-soft px-3 py-2 text-fs-12">Saldo tersedia: <b className="tabular-nums text-kn-action" data-testid="sc-redeem-balance">{formatCurrency(row.balance)}</b></div>
        {err && <ErrBox testId="sc-redeem-error">{err}</ErrBox>}
        {ok && <div className="flex items-center gap-1.5 rounded-md bg-kn-success-soft px-3 py-2 text-fs-12 text-kn-success-text" data-testid="sc-redeem-ok"><CheckCircle2 size={13} /> {ok}</div>}
        <div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Pesanan piutang tujuan</label>
          {loading ? <div className="h-9 bg-kn-neutral-soft rounded animate-pulse mt-1" /> : orders.length === 0 ? (
            <div className="mt-1 rounded-md border border-dashed border-kn-divider p-3 text-fs-12 text-kn-text-2" data-testid="sc-redeem-no-orders">Tidak ada pesanan piutang terbuka untuk pelanggan ini.</div>
          ) : (
            <KNSelect data-testid="sc-redeem-order" className="field w-full mt-1" value={orderId}
              onValueChange={setOrderId} aria-label="Pesanan yang dipotong saldo pelanggan"
              options={orders.map((o) => ({
                value: o.order_id,
                // "outstanding" (Inggris) sebelumnya lolos audit bahasa karena terpotong
                // antar-ekspresi JSX; setelah jadi satu template literal, gate
                // `audit_i18n_id` langsung menangkapnya. Diterjemahkan.
                label: `${o.number} — belum lunas ${formatCurrency(o.outstanding)}`,
              }))} />
          )}
        </div>
        <div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Jumlah dipakai</label>
          <div className="flex items-center gap-2 mt-1">
            <div className="w-full"><MoneyInput testId="sc-redeem-amount" className="field w-full" placeholder="0" value={amount} onChange={setAmount} /></div>
            <button data-testid="sc-redeem-max" type="button" className="secondary-button whitespace-nowrap" onClick={() => setAmount(String(maxRedeem))} disabled={maxRedeem <= 0}>Maks</button>
          </div>
          {target && <p className="text-fs-12 text-kn-text-2 mt-1">Maks utk pesanan ini: {formatCurrency(maxRedeem)}</p>}
        </div>
      </div>
    </FormModal>
  );
}

export function AdjustModal({ row, onClose, onDone }) {
  const [dir, setDir] = useState("plus");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("sc-sesuai");

  const submit = async () => {
    setErr("");
    const amt = Math.round(parseDecimal(amount || "0"));
    if (!amt || amt <= 0) { setErr("Masukkan jumlah > 0."); return; }
    const signed = dir === "plus" ? amt : -amt;
    setBusy(true);
    try {
      const body = { customer_id: row.customer_id, entity_id: row.entity_id || undefined, amount: signed, note };
      const res = await intent.send(body, (k) => moneyPost(`${API}/store-credit/adjust`, body, k));
      beriTahuJurnal(res?.data);
      setTimeout(onDone, 400);
    } catch (e) { setErr(apiErrorText(e, "Gagal menyesuaikan saldo.")); setBusy(false); }
  };

  const dirCls = (on, tone) => `flex-1 rounded-md border py-2 text-fs-12 font-semibold flex items-center justify-center gap-1 ${on ? tone : "border-kn-divider text-kn-text-2"}`;
  return (
    <FormModal open onClose={onClose} size="sm" icon={TicketPercent} testId="sc-adjust-modal" busy={busy}
      title={`Sesuaikan Saldo — ${row.customer_name || ""}`}
      footer={<Footer prefix="sc-adjust" onClose={onClose} onSubmit={submit} busy={busy} icon={TicketPercent} label="Simpan" />}>
      <div className="space-y-3">
        {err && <ErrBox testId="sc-adjust-error">{err}</ErrBox>}
        <div className="flex gap-2" role="group" aria-label="Arah penyesuaian">
          <button type="button" data-testid="sc-adjust-plus" aria-pressed={dir === "plus"} className={dirCls(dir === "plus", "border-kn-success-text bg-kn-success-soft text-kn-success-text")} onClick={() => setDir("plus")}><Plus size={13} /> Tambah</button>
          <button type="button" data-testid="sc-adjust-minus" aria-pressed={dir === "minus"} className={dirCls(dir === "minus", "border-kn-danger bg-kn-danger-soft text-kn-danger-text")} onClick={() => setDir("minus")}><Minus size={13} /> Kurangi</button>
        </div>
        <div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Jumlah</label>
          <MoneyInput testId="sc-adjust-amount" className="field w-full mt-1" placeholder="0" value={amount} onChange={setAmount} />
        </div>
        <div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Alasan / catatan</label>
          <input data-testid="sc-adjust-note" className="field w-full mt-1" placeholder="mis. koreksi, kompensasi, kadaluarsa..." value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      </div>
    </FormModal>
  );
}

export function ReverseModal({ entry, typeLabel, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const isRedeem = entry.type === "redeem";
  const intent = useIntentKey("sc-batal");

  const submit = async () => {
    setErr("");
    setBusy(true);
    try {
      const res = await intent.send({ entry: entry.id, reason },
        (k) => moneyPost(`${API}/store-credit/entries/${entry.id}/reverse`, { reason }, k));
      beriTahuJurnal(res?.data);
      setTimeout(onDone, 400);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal membatalkan baris saldo pelanggan."));
      setBusy(false);
    }
  };

  return (
    <FormModal open onClose={onClose} size="sm" icon={RotateCcw} testId="sc-reverse-modal" busy={busy}
      title="Batalkan / Balikkan Saldo Pelanggan"
      footer={<Footer prefix="sc-reverse" onClose={onClose} onSubmit={submit} busy={busy} danger icon={RotateCcw} label="Batalkan Entri" />}>
      <div className="space-y-3">
        {err && <ErrBox testId="sc-reverse-error">{err}</ErrBox>}
        <div className="rounded-md bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
          {isRedeem
            ? "Membatalkan pemakaian ini akan mengembalikan saldo pelanggan dan sisa tagihan pesanannya, serta membalik jurnalnya."
            : "Membatalkan penyesuaian ini akan membalik jurnal dan mengembalikan saldo. Ditolak bila membuat saldo negatif."}
        </div>
        <div className="rounded-md border border-kn-divider px-3 py-2 text-fs-12">
          <div className="flex justify-between gap-2"><span className="text-kn-text-2">Jenis</span><b>{typeLabel || entry.type}</b></div>
          <div className="flex justify-between gap-2"><span className="text-kn-text-2">Referensi</span><b>{entry.ref_number || "—"}</b></div>
          <div className="flex justify-between gap-2"><span className="text-kn-text-2">Nilai</span><b className="tabular-nums">{formatCurrency(entry.amount)}</b></div>
        </div>
        <div>
          <label className="text-fs-12 font-semibold text-kn-text-2">Alasan pembatalan</label>
          <input data-testid="sc-reverse-reason" className="field w-full mt-1" placeholder="mis. salah input, dobel, koreksi..." value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
      </div>
    </FormModal>
  );
}
