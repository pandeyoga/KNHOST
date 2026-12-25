/** R1/R3 — Modal penyelesaian retur (settle). inspected → refund/credit/nego settled.
 *  Empat outcome + partial per item (kecualikan item / sebagian qty).
 *  R3 — untuk outcome yang mengembalikan barang ke stok (refund/store_credit),
 *  user memilih LOKASI gudang penerimaan (return_warehouse_id). Kepemilikan (owner)
 *  tetap = entitas SO agar rekonsiliasi subledger↔GL persediaan aman; perpindahan
 *  kepemilikan lintas-PT dilakukan via aksi "Transfer Kepemilikan" di panel karantina. */
import { useState, useEffect } from "react";
import axios, { API } from "../../services/apiClient";
import { Receipt } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import QtyDual from "../../components/QtyDual";
import ResponsiveTable from "../../components/ResponsiveTable";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import CashAccountField from "../../components/CashAccountField";   // PK-20 — rekening kas refund tunai
import DecimalInput from "../../components/DecimalInput";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal } from "../../utils/decimalInput";

// UAT 23 Okt — "Tukar Barang" jadi pilihan keputusan sendiri (dulu hanya lewat tipe pengajuan "Penggantian"):
// di server = Saldo pelanggan + retur menjadi tipe penggantian → Admin Sales membuat pesanan pengganti.
const OUTCOMES = [
  { value: "refund", label: "Pengembalian Dana", desc: "Dana dikembalikan tunai atau mengurangi piutang. Barang masuk stok." },
  { value: "store_credit", label: "Saldo pelanggan", desc: "Nilainya memotong pesanan atau tagihan berikutnya (potong bon). Barang masuk stok." },
  { value: "exchange", label: "Tukar Barang", desc: "Nilainya jadi saldo untuk pesanan pengganti barang yang sama. Barang masuk stok." },
  { value: "nego", label: "Nego (Diskon)", desc: "Potongan atau diskon lewat nota kredit. Barang tidak masuk stok." },
];
const TYPE_LABEL = { retur: "Retur", bs: "BS", komplain: "Komplain", garansi: "Garansi", penggantian: "Penggantian" };

/** UAT 23 Okt — nilai keputusan SEBELUM diselesaikan (dulu modal tanpa rupiah sama sekali): Nota Kredit, pembagiannya,
 *  barang ke stok, dan jurnal — dihitung server dengan fungsi yang sama dengan penyelesaian (`/settle-preview`). */
const KOLOM_JURNAL = [
  { key: "akun", header: "Akun", mobile: "title", wrap: true, render: (j) => `${j.account_code} ${j.account_name}` },
  { key: "debit", header: "Debit", align: "right", render: (j) => (j.debit ? formatCurrency(j.debit) : "") },
  { key: "kredit", header: "Kredit", align: "right", render: (j) => (j.credit ? formatCurrency(j.credit) : "") },
];
const Baris = ({ kiri, kanan, ...sisa }) => <li className="flex justify-between gap-3 py-0.5" {...sisa}><span>{kiri}</span><span className="tabular-nums">{kanan}</span></li>;

export function SettleValuePanel({ pv, err, busy }) {
  if (err) return <div className="mt-3"><ErrorNotice message={err} testId="settle-preview-error" /></div>;
  if (!pv) return busy ? <p className="mt-3 text-fs-13 text-kn-text-2" data-testid="settle-preview-loading">Menghitung nilai keputusan…</p> : null;
  if (pv.blocked) return <p className="notice-bar warning mt-3" data-testid="settle-preview-blocked">{pv.blocked}</p>;
  const billed = pv.split.some((x) => x.kind === "source_bill");
  return (
    <section className={`mt-3 space-y-2 rounded-md bg-kn-neutral-soft p-3 text-fs-13 ${busy ? "opacity-60" : ""}`} data-testid="settle-preview">
      <p className="flex items-baseline justify-between gap-3">
        <span>Nilai nota kredit</span>
        <b className="text-fs-16 tabular-nums" data-testid="settle-preview-gross">{formatCurrency(pv.gross_amount)}</b>
      </p>
      <ul>
        {pv.lines.map((l, i) => (
          <Baris key={i} data-testid={`settle-preview-line-${i}`} kanan={formatCurrency(l.line_total)}
            kiri={`${l.roll_no ? `${l.roll_no}, ${l.outcome_label}, ` : ""}${l.product_name}, ${formatQty(l.quantity)} ${l.unit} × ${formatCurrency(l.unit_price)}`} />))}
        <Baris kiri="DPP" kanan={formatCurrency(pv.net_amount)} />
        <Baris kiri="PPN (mengikuti pesanan asal)" kanan={formatCurrency(pv.ppn_amount)} />
      </ul>
      <div className="border-t border-kn-divider pt-2">
        <p className="font-semibold">Ke mana nilainya</p>
        <ul data-testid="settle-preview-split">
          {pv.split.map((x) => <Baris key={x.kind} kiri={x.label} kanan={formatCurrency(x.amount)} />)}
          {pv.source_bill_checked && !billed && <li className="text-kn-text-2">{pv.order_number || "Pesanan asal"} sudah lunas, tidak ada tagihan yang dipotong.</li>}
        </ul>
      </div>
      <p data-testid="settle-preview-stock">
        {pv.post_stock
          ? <>Barang masuk stok karantina{pv.cogs_amount != null && <>, nilai persediaan kembali {formatCurrency(pv.cogs_amount)}</>}.</>
          : "Barang tidak masuk stok."}
      </p>
      <details data-testid="settle-preview-journal">
        <summary className="min-h-touch cursor-pointer py-2 text-kn-action">Lihat jurnal yang akan terbentuk</summary>
        <ResponsiveTable testId="settle-journal" columns={KOLOM_JURNAL} rows={pv.journal} rowKey={(j, i) => `${j.account_code}-${i}`} />
        {pv.cost_hidden && <p className="mt-1 text-fs-12 text-kn-text-2">Baris persediaan dan HPP hanya terlihat oleh yang berizin melihat harga pokok.</p>}
      </details>
      <p className="text-fs-12 text-kn-text-2">{pv.basis}. Angka resminya di nota kredit saat retur diselesaikan.</p>
    </section>
  );
}

/** Kompensasi potongan/diskon untuk pelanggan (KLR-10): dipakai kedua jendela penyelesaian. */
export function PilihanKompensasi({ testId, itemTestId, value, onChange, bantuan }) {
  return (
    <fieldset className="text-fs-13" data-testid={testId}>
      <legend className="field-label">Kompensasi untuk pelanggan</legend>
      <span className="flex flex-wrap gap-x-4">
        {[["store_credit", "Jadi saldo"], ["refund", "Refund tunai"], ["", "Kurangi piutang pesanan asal saja"]].map(([v, l]) => (
          <label key={v || "ar"} className="inline-flex min-h-touch items-center gap-1.5">
            <input type="radio" name={testId} data-testid={`${itemTestId}-${v || "ar"}`} checked={value === v} onChange={() => onChange(v)} /> {l}
          </label>))}
      </span>
      {bantuan && <p className="text-fs-12 text-kn-text-2">{bantuan}</p>}
    </fieldset>
  );
}

export default function ReturnSettleModal({ ret, open, onClose, onSettle }) {
  // Cek UI UAT v3 (S15) — retur Penggantian (tukar barang) = Saldo pelanggan: nilainya jadi saldo yang dipakai pesanan
  // pengganti (panel "Pesanan pengganti"). Dulu default Pengembalian Dana tanpa petunjuk → pengguna mencari outcome "Tukar".
  const isSwap = ret.return_type === "penggantian";
  const [outcome, setOutcome] = useState(isSwap ? "exchange" : "refund");
  const apiOutcome = outcome === "exchange" ? "store_credit" : outcome;
  const [notes, setNotes] = useState("");
  const [decisionNote, setDecisionNote] = useState("");   // L08 LN-081 — bukti keputusan di luar sistem
  const [payout, setPayout] = useState("store_credit");   // KLR-10 — nego: customer pilih refund / saldo
  const physLocs = Object.values(ret.roll_locations || {});
  const physNames = [...new Set(physLocs.map((l) => l.warehouse_name || l.to_warehouse_name).filter(Boolean))];
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");   // FE-07 — pesan gagal tampil DI modal; input tetap
  const [warehouses, setWarehouses] = useState([]);
  const [returnWarehouseId, setReturnWarehouseId] = useState("");
  const [cashAccounts, setCashAccounts] = useState([]);
  const [refundAccount, setRefundAccount] = useState("");
  const [refundAccountId, setRefundAccountId] = useState("");   // PK-20 — rekening (bank_accounts) kas refund
  const [decisions, setDecisions] = useState(() =>
    (ret.items || []).map((it) => ({ include: true, settle_qty: it.quantity_returned ?? 0 })));

  // R3 — daftar gudang; R5.3 — daftar akun Kas/Bank untuk refund tunai
  useEffect(() => {
    if (!open) return;
    let active = true;
    (async () => {
      try {
        const res = await axios.get(`${API}/warehouses`);
        const list = Array.isArray(res.data) ? res.data : (res.data?.items || []);
        if (active) setWarehouses(list);
      } catch { if (active) setWarehouses([]); }
      try {
        const res2 = await axios.get(`${API}/gl/cash-accounts`);
        if (active) setCashAccounts(Array.isArray(res2.data) ? res2.data : []);
      } catch { if (active) setCashAccounts([]); }
    })();
    return () => { active = false; };
  }, [open]);

  const itemDecisions = () => decisions.map((d, i) => ({
    index: i,
    outcome: d.include ? "" : "reject",
    settle_qty: d.include ? (parseDecimal(d.settle_qty) || 0) : -1,
  }));
  const refundAcc = outcome === "refund" || (outcome === "nego" && payout === "refund") ? refundAccount : "";

  // Nilai keputusan dihitung ulang tiap pilihan berubah (jeda singkat supaya tidak memanggil server per ketikan).
  const [pv, setPv] = useState(null);
  const [pvErr, setPvErr] = useState("");
  const [pvBusy, setPvBusy] = useState(false);
  // Kas & Bank 1 (Tugas 6) — rekening refund ikut ke pratinjau: di PT yang memakai akun per rekening, jurnal pratinjau
  // menulis sub-akun rekening itu (sama dengan penyelesaian), bukan akun kas bersama.
  const refundRek = refundAcc || outcome === "refund" ? refundAccountId : "";
  const pvKey = JSON.stringify([apiOutcome, outcome === "exchange", itemDecisions(), outcome === "nego" ? payout : "", refundAcc,
    refundRek]);
  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    setPvBusy(true);
    const t = setTimeout(async () => {
      const [o, exchange, item_decisions, po, acc, rek] = JSON.parse(pvKey);
      try {
        const r = await axios.post(`${API}/sales-returns/${ret.id}/settle-preview`,
          { outcome: o, exchange, item_decisions, payout: po, refund_account_code: acc, refund_account_id: rek });
        if (alive) { setPv(r.data); setPvErr(""); }
      } catch (e) {
        if (alive) { setPv(null); setPvErr(apiErrorText(e, "Nilai keputusan belum bisa dihitung.")); }
      } finally { if (alive) setPvBusy(false); }
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [open, ret.id, pvKey]);

  if (!open) return null;
  const upd = (i, patch) => setDecisions((d) => d.map((x, idx) => (idx === i ? { ...x, ...patch } : x)));
  const movesStock = apiOutcome === "refund" || apiOutcome === "store_credit";

  async function confirm() {
    setBusy(true); setErr("");
    try {
      const failed = await onSettle(ret, apiOutcome, itemDecisions(), notes, movesStock && !physLocs.length ? returnWarehouseId : "",
                     refundAcc, decisionNote, outcome === "nego" ? payout : "", outcome === "exchange",
                     refundRek);
      if (failed) { setErr(failed); return; }
      onClose();
    } finally { setBusy(false); }
  }

  const anyIncluded = decisions.some((d) => d.include && (parseDecimal(d.settle_qty) || 0) > 0);
  const ownerName = ret.entity_short_name || ret.entity_name || ret.entity_id || "entitas SO";

  const labelOutcome = OUTCOMES.find((o) => o.value === outcome)?.label || outcome;
  const KOLOM = [
    { key: "ikut", header: "Sertakan", mobile: "badge", render: ({ it, i }) => (
      <label className="inline-flex min-h-touch items-center gap-1.5"><input type="checkbox" data-testid={`settle-include-${i}`} aria-label={`Sertakan ${it.product_name || "barang tanpa nama"}`}
        checked={decisions[i].include} onChange={(e) => upd(i, { include: e.target.checked })} /><span className="sm:hidden">Sertakan</span></label>
    ) },
    { key: "produk", header: "Barang", mobile: "title", wrap: true, render: ({ it }) => it.product_name || "Barang tanpa nama" },
    { key: "retur", header: "Jumlah retur", align: "right", render: ({ it }) => <QtyDual rolls={it.qty_rolls} measure={it.quantity_returned} unit={it.unit} compact /> },
    { key: "selesai", header: "Diselesaikan", align: "right", render: ({ it, i }) => (
      <DecimalInput data-testid={`settle-qty-${i}`} aria-label={`Jumlah diselesaikan ${it.product_name || "barang tanpa nama"}`} min="0" max={it.quantity_returned}
        className="field w-28 text-right tabular-nums" disabled={!decisions[i].include}
        value={decisions[i].settle_qty} onChange={(v) => upd(i, { settle_qty: v })} />
    ) },
  ];
  return (
    <FormModal open={open} onClose={onClose} busy={busy} size="lg" icon={Receipt} testId="settle-modal"
      title={`Selesaikan retur ${ret.number}`}
      subtitle="Pilih cara penyelesaian dan barang yang diselesaikan. Boleh sebagian."
      footer={({ tutup }) => (
        <>
          <ErrorNotice message={err} testId="settle-error" />
          <div className="kn-modal-actions">
            <Button onClick={tutup} disabled={busy}>Batal</Button>
            <Button jenis="utama" testId="confirm-settle-btn" sibuk={busy} disabled={!anyIncluded} onClick={confirm}>Selesaikan ({labelOutcome})</Button>
          </div>
        </>
      )}>
      <div className="space-y-4 text-fs-13">
        <fieldset>
          <legend className="field-label">Cara penyelesaian</legend>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {OUTCOMES.map((o) => (
              <button key={o.value} type="button" data-testid={`settle-outcome-${o.value}`} aria-pressed={outcome === o.value}
                onClick={() => setOutcome(o.value)}
                className={`min-h-touch rounded-lg border p-2.5 text-left ${outcome === o.value ? "border-kn-action bg-kn-action-soft" : "border-kn-divider bg-white"}`}>
                <span className={`block font-semibold ${outcome === o.value ? "text-kn-action" : ""}`}>{o.label}</span>
                <span className="block text-fs-12 text-kn-text-2">{o.desc}</span>
              </button>
            ))}
          </div>
        </fieldset>

        {outcome === "exchange" && (
          <div className="notice-bar info" data-testid="settle-swap-hint">
            {/* notice-bar = flex: isi dibungkus satu blok supaya kalimatnya tidak pecah jadi kolom */}
            <div>
              Nilai retur menjadi saldo pelanggan, lalu Admin Sales membuat pesanan pengganti (barang dan warna sama, harga transaksi asal)
              di panel Pesanan pengganti. Kalau penggantinya lebih banyak, selisihnya ditagih. Kalau lebih sedikit, sisa saldo tetap milik pelanggan.
              {!isSwap && <span className="mt-1 block" data-testid="settle-swap-type-change">
                Tipe retur ini berubah dari {TYPE_LABEL[ret.return_type] || ret.return_type} menjadi Penggantian dan tercatat di riwayat.</span>}
            </div>
          </div>
        )}
        {isSwap && (outcome === "refund" || outcome === "nego") && (
          <div className="notice-bar warning" data-testid="settle-swap-warning">
            <div>Retur ini diajukan sebagai Penggantian (tukar barang). Pilihan ini tidak membuat pesanan pengganti.</div>
          </div>
        )}

        {/* R3 — Lokasi gudang penerimaan (pemilik tetap = PT pesanan) */}
        {movesStock && physLocs.length > 0 && (
          <p data-testid="settle-physical-location">
            Roll masuk karantina di tempat terakhir dipindai: <b>{physNames.join(", ") || "-"}</b>.
            Untuk memindah barang, pindai Kirim lalu Tiba di panel Perjalanan retur.
          </p>
        )}
        {movesStock && !physLocs.length && (
          <div data-testid="settle-destination">
            <label className="field-label">Gudang penerima retur</label>
            <KNSelect className="field w-full" data-testid="settle-return-warehouse"
              value={returnWarehouseId} onValueChange={setReturnWarehouseId}
              aria-label="Gudang tujuan roll retur"
              placeholder="Otomatis (gudang pengiriman pesanan)"
              options={[
                { value: "", label: "Otomatis (gudang pengiriman pesanan)" },
                ...warehouses.map((w) => ({ value: w.id, label: `${w.name || w.code || w.id}${w.city ? `, ${w.city}` : ""}` })),
              ]} />
            <p className="mt-1 text-fs-12 text-kn-text-2">Roll masuk karantina di gudang ini dan tetap milik {ownerName}. Kepemilikan bisa dipindah ke PT lain sesudah roll lepas dari karantina.</p>
          </div>
        )}

        {/* R5.3 — Akun Kas/Bank untuk refund TUNAI (hanya relevan bila order dibayar tunai) */}
        {outcome === "refund" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="settle-refund-account-box">
            <div>
              <label className="field-label">Akun kas atau bank pengembalian dana</label>
              <KNSelect className="field w-full" data-testid="settle-refund-account"
                value={refundAccount} onValueChange={setRefundAccount}
                aria-label="Akun kas atau bank untuk pengembalian dana tunai"
                placeholder="Bawaan (1-1100 Kas Besar / Bank)"
                options={[
                  { value: "", label: "Bawaan (1-1100 Kas Besar / Bank)" },
                  ...cashAccounts.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` })),
                ]} />
            </div>
            <CashAccountField entityId={ret.entity_id} cashType={refundAccount === "1-1110" ? "kas_kecil" : "kas_besar"}
              value={refundAccountId} onChange={setRefundAccountId} label="Rekening pengembalian dana"
              testId="settle-refund-bank-account" />
            <p className="text-fs-12 text-kn-text-2 sm:col-span-2">Dipakai kalau penjualannya tunai: dana keluar dari akun ini dan tercatat sebagai kas keluar. Penjualan kredit langsung mengurangi piutang.</p>
          </div>
        )}

        <ResponsiveTable testId="settle-items" columns={KOLOM} rows={(ret.items || []).map((it, i) => ({ it, i }))} rowKey="i" rowTestId={(r) => `settle-item-${r.i}`} what="barang" />

        {outcome === "nego" && <PilihanKompensasi testId="settle-nego-payout" itemTestId="settle-payout" value={payout} onChange={setPayout}
          bantuan="Tagihan pesanan asal yang belum lunas dipotong dulu. Utang pesanan lain tidak ikut dipotong." />}
      </div>

      <SettleValuePanel pv={pv} err={pvErr} busy={pvBusy} />

      <div className="mt-3 space-y-3 text-fs-13">
        <label className="block"><span className="field-label">Bukti keputusan (opsional)</span>
          <input data-testid="settle-decision-note" className="field w-full" placeholder="Contoh: disetujui Pak Budi lewat WA 12/10"
            value={decisionNote} onChange={(e) => setDecisionNote(e.target.value)} /></label>
        <label className="block"><span className="field-label">Catatan penyelesaian (opsional)</span>
          <textarea data-testid="settle-notes" className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
        <p className="text-fs-12 text-kn-text-2" data-testid="settle-cost-basis-note">
          Barang kembali ke stok dengan harga pokok rata-rata, termasuk biaya masuk untuk barang impor.
        </p>
      </div>
    </FormModal>
  );
}
