/**
 * PayManyBillsModal (S5, pelatihan keuangan 18 Nov) — **Bayar beberapa tagihan pemasok sekaligus** dari Hutang per
 * Pemasok. Permintaan pemilik: "di klik muncul semua hutang … dan bisa aksi bayar juga".
 *
 * Satu form untuk tagihan yang dicentang (satu pemasok, satu PT): Rekening sumber · Tanggal bayar · Cara bayar · Catatan,
 * lalu tabel nominal per tagihan (terisi sisa; boleh diubah, tidak boleh melebihi sisa). Tombol "Bayar n tagihan" →
 * SATU konfirmasi N5 menyebut total, pemasok, rekening, dan PT → tiap tagihan dibayar lewat pintu yang SUDAH ADA
 * (`POST /vendor-bills/{id}/pay`, PK-05) berurutan, satu kunci idempoten per tagihan (`useBatchKeys`): klik ulang /
 * jaringan putus tidak menggandakan kas. Hasil per tagihan tampil di form (Lunas · Dibayar sebagian · galat server);
 * yang gagal bisa diulang dengan kunci yang sama. Tidak ada aturan bisnis baru: selisih, toleransi, kontrabon pemegang,
 * periode tertutup — semuanya diputus pintu bayar itu.
 *
 * G5 perbaikan akhir (T5 M2, ruling pemimpin) — potongan uang muka pemasok yang akan diterapkan server dihitung dari
 * pratinjau server yang sama dengan form Bayar (`GET /supplier-prepayments/tersedia`, per jenis hutang), ditulis di form
 * dan di konfirmasi (nominal + nomor UMP), lalu dikirim apa adanya per tagihan (`potongan_uang_muka`) — tidak ada potongan
 * diam-diam. Pratinjau gagal dimuat → bayar ditahan (berkalimat).
 */
import ResponsiveTable from "../../../components/ResponsiveTable";
import { useEffect, useMemo, useRef, useState } from "react";
import { Banknote, Building2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { formatDate, todayWib } from "../../../utils/formatters";
import { parseDecimal } from "../../../utils/decimalInput";
import { apiErrorText } from "../../../utils/apiError";
import { moneyPost } from "../../../utils/moneyRequest";
import { usePaymentMethods } from "../../../config/paymentMethods";
import { askConfirm } from "../../../services/confirmService";
import { NO_ACCOUNT_TEXT, accountLabel, useApPayment } from "../../purchasing/apPayment";
import { rpSen } from "../payments/PaySupplierModal";
import RekeningTujuan from "../payments/RekeningTujuan";
import { kalimatDilewati } from "../payments/potonganBayar";
import { bayarBanyakConfirmText, bayarBerurutan, cekBayarBanyak, rencanaPotonganBanyak, ringkasHasil, teksPotonganBanyak,
  useBatchKeys } from "./apPartyApi";

export const TEKS_PRATINJAU_GAGAL = "Pratinjau uang muka pemasok belum termuat — tutup lalu buka lagi sebelum membayar.";

export default function PayManyBillsModal({ supplierId = "", supplierName, entityId, ptName, bills, allPt = false, onClose, onDone }) {
  const [amounts, setAmounts] = useState(() => Object.fromEntries((bills || []).map((b) => [b.bill_id,
    String(Math.round(Number(b.outstanding || 0) * 100) / 100)])));
  const diketik = useRef({});   // tagihan yang nominalnya sudah diisi orang
  const [paidAt, setPaidAt] = useState(todayWib());
  const [method, setMethod] = useState("transfer");
  const [accountId, setAccountId] = useState("");
  const [notes, setNotes] = useState("");
  const [alasan, setAlasan] = useState("");   // PP-13 — kenapa potongannya dilewati
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [results, setResults] = useState(null);
  const inFlight = useRef(false);
  const keys = useBatchKeys("vbpay");
  const first = bills?.[0]?.bill_id || "";
  const ap = useApPayment("vendor_bill", first, Boolean(first));
  const accounts = useMemo(() => ap.accounts || [], [ap.accounts]);
  const accountOptions = useMemo(() => accounts.map((a) => ({ value: a.id, label: accountLabel(a) })), [accounts]);
  const accLabel = (() => { const a = accounts.find((x) => x.id === accountId); return a ? accountLabel(a) : "rekening terpilih"; })();
  const payMethods = usePaymentMethods("keluar", entityId);

  // Tagihan yang tersisa untuk dibayar: semua (awal) atau yang gagal pada putaran sebelumnya.
  const pending = useMemo(() => {
    if (!results) return bills || [];
    const gagal = new Set(results.filter((r) => !r.ok).map((r) => r.bill_id));
    return (bills || []).filter((b) => gagal.has(b.bill_id));
  }, [bills, results]);
  const parsed = useMemo(() => Object.fromEntries(pending.map((b) => {
    const v = parseDecimal(amounts[b.bill_id]);
    return [b.bill_id, Number.isFinite(v) ? v : 0];
  })), [pending, amounts]);
  // G5 perbaikan akhir (T5 M2) — pratinjau uang muka per jenis hutang (tagihan pertama tiap jenis; satu pemasok, satu PT).
  const [pratinjau, setPratinjau] = useState({});
  const [pratinjauGagal, setPratinjauGagal] = useState(false);
  useEffect(() => {
    let alive = true;
    const per = {};
    (bills || []).forEach((b) => { const lg = b.ap_ledger === "biaya" ? "biaya" : "usaha"; if (!per[lg]) per[lg] = b.bill_id; });
    Promise.all(Object.entries(per).map(([lg, bid]) => axios.get(`${API}/supplier-prepayments/tersedia`,
      { params: { bill_id: bid, amount: 0, tanggal: paidAt } }).then((r) => [lg, r.data])))
      .then((pairs) => { if (alive) { setPratinjau(Object.fromEntries(pairs)); setPratinjauGagal(false); } })
      .catch(() => { if (alive) setPratinjauGagal(true); });
    return () => { alive = false; };
  }, [bills, paidAt]);   // G1-I (X1-08) — uang muka yang dibayar sesudah tanggal bayar tidak ikut dipotong
  // PP-13 — nominal yang belum diubah orang = sisa sesudah nota debit dan uang muka yang akan dipotongkan (sama dengan form Bayar satu tagihan).
  useEffect(() => {
    if (!Object.keys(pratinjau).length) return;
    setAmounts((a) => isiKas(a));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pratinjau, bills]);
  /** Kas tagihan yang belum diketik menyesuaikan potongan yang masih tersisa sesudah tagihan sebelumnya. */
  function isiKas(a) {
    const kas = (b) => { const n = parseDecimal(a[b.bill_id]); return Number.isFinite(n) ? n : 0; };
    const r = rencanaPotonganBanyak((bills || []).map((bill) => ({ bill, amount: diketik.current[bill.bill_id] ? kas(bill) : null })), pratinjau);
    return Object.fromEntries((bills || []).map((b) => [b.bill_id, diketik.current[b.bill_id] || !r.per[b.bill_id] ? a[b.bill_id] : String(r.per[b.bill_id].kas)]));
  }
  const cek0 = cekBayarBanyak(pending, parsed, { accountId, allPt });
  const rencana = rencanaPotonganBanyak(cek0.items, pratinjau);
  const ditahan = Object.values(pratinjau).flatMap((p) => p?.ditahan || []);   // PG-1123
  const lewat = kalimatDilewati(rencana.dilewati, "", rpSen);
  const cek = { ...cek0, blok: (pratinjauGagal ? TEKS_PRATINJAU_GAGAL : "") || (lewat && alasan.trim().length < 5 ? "Tulis alasan potongannya dilewati." : "") || cek0.blok };
  /** Alasan yang dikirim: yang ditulis orang, atau tagihan lain di pembayaran ini yang memakai potongannya. */
  const alasanUntuk = (it) => {
    if (!rencana.per[it.bill.bill_id]?.lewat) return undefined;
    if (alasan.trim().length >= 5) return alasan;
    const lain = cek0.items.filter((x) => x.bill.bill_id !== it.bill.bill_id && (rencana.per[x.bill.bill_id]?.potongan || rencana.per[x.bill.bill_id]?.nota));
    return `dipotong di ${lain.map((x) => x.bill.bill_number).join(", ")} dalam pembayaran yang sama`;
  };
  const selesai = results && !pending.length;

  async function bayar() {
    if (inFlight.current || saving) return;
    if (cek.blok) { setErr(cek.blok); return; }
    inFlight.current = true;
    try {
      const info = cek.items.map((it) => it.info).filter(Boolean).join(" ");
      const ok = await askConfirm({
        title: "Bayar beberapa tagihan",
        message: bayarBanyakConfirmText({ count: cek.items.length, total: cek.total, supplier: supplierName,
          account: accLabel, pt: ptName }) + teksPotonganBanyak(rencana) + (lewat ? ` ${kalimatDilewati(rencana.dilewati, alasan, rpSen)}` : "")
          + (info ? ` ${info}` : ""),
        confirmLabel: "Ya, bayar", cancelLabel: "Batal", testId: "pay-many-confirm",
      });
      if (!ok) return;
      setSaving(true); setErr("");
      const items = cek.items.map((it) => ({ ...it, potongan: rencana.per[it.bill.bill_id]?.potongan, nota: rencana.per[it.bill.bill_id]?.nota, alasan: alasanUntuk(it) }));
      const out = await bayarBerurutan({ items, base: { method, paidAt, accountId, notes }, keys,
        post: moneyPost, api: API, errText: (e) => apiErrorText(e, "Pembayaran belum bisa dicatat.") });
      const prev = (results || []).filter((r) => r.ok);
      const all = [...prev, ...out];
      setResults(all);
      // Review S5 (R-S5-04) — pesan untuk bilah HIJAU rincian pemasok hanya bila ada yang terbayar; dulu "Tidak ada tagihan
      // yang terbayar: n gagal." tampil sebagai pemberitahuan sukses. Rinciannya tetap di tabel hasil form ini.
      onDone?.(all, all.some((r) => r.ok) ? ringkasHasil(all) : "");
    } finally { setSaving(false); inFlight.current = false; }
  }

  const footer = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {!selesai && cek.blok && <span className="text-fs-12 text-kn-text-2" data-testid="pay-many-reason">{cek.blok}</span>}
      <button type="button" className="secondary-button btn-sm whitespace-nowrap" onClick={onClose} disabled={saving}
        data-testid="pay-many-close">{results ? "Tutup" : "Batal"}</button>
      {!selesai && (
        <button type="button" className="primary-button btn-sm whitespace-nowrap" data-testid="pay-many-submit"
          disabled={saving || Boolean(cek.blok)} onClick={bayar}>
          {saving ? "Memproses…" : results ? `Ulangi ${pending.length} yang gagal` : `Bayar ${pending.length} tagihan · ${rpSen(cek.total)}`}
        </button>
      )}
    </div>
  );

  return (
    <FormModal open onClose={onClose} title="Bayar beberapa tagihan" icon={Banknote} size="lg" testId="pay-many-modal"
      busy={saving} subtitle={`${supplierName || "Pemasok"} · ${(bills || []).length} tagihan`} footer={footer}>
      <div className="space-y-3">
        <p className="notice-bar info text-fs-12" data-testid="pay-many-pt">
          <Building2 size={13} aria-hidden="true" />PT: {allPt ? "Semua PT" : ptName}
        </p>
        <ErrorNotice message={err || ap.loadErr} onDismiss={() => setErr("")} testId="pay-many-error" />
        {ap.accounts && ap.accounts.length === 0 && (
          <p className="text-fs-12 text-kn-danger-text" data-testid="pay-many-no-account">{NO_ACCOUNT_TEXT}</p>
        )}
        {results && (
          <div className="table-wrap" data-testid="pay-many-results">
            <ResponsiveTable rowKey="bill_id" what="tagihan" rows={results} rowTestId={(r) => `pay-many-result-${r.bill_id}`} columns={[
              { key: "bill_number", header: "Tagihan" },
              { key: "amount", header: "Dibayar", align: "right", mobile: "amount", render: (r) => (r.ok ? rpSen(r.amount) : "—") },
              { key: "outstanding", header: "Sisa", align: "right", render: (r) => rpSen(r.outstanding) },
              { key: "message", header: "Hasil", wrap: true, mobileWrap: true, render: (r) => (r.ok
                ? <StatusBadge tone="success" icon="check" label={r.message} />
                : <span className="text-kn-danger-text">{r.message}</span>) },
            ]} />
            <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="pay-many-summary">{ringkasHasil(results)}</p>
          </div>
        )}
        {!selesai && (
          <>
            <RekeningTujuan supplierId={supplierId} testId="pay-many-tujuan" />
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="field-label">Rekening sumber</label>
                <KNSelect data-testid="pay-many-account" value={accountId} onValueChange={setAccountId} options={accountOptions}
                  className="field" placeholder="Pilih rekening" />
              </div>
              <div>
                <label className="field-label">Tanggal bayar</label>
                <KNDatePicker data-testid="pay-many-date" value={paidAt} onChange={setPaidAt} clearable={false} />
              </div>
              <div>
                <label className="field-label">Cara bayar</label>
                <KNSelect data-testid="pay-many-method" value={method} onValueChange={setMethod} options={payMethods.options} className="field" />
              </div>
              <div>
                <label className="field-label">Catatan</label>
                <input data-testid="pay-many-notes" className="field" value={notes} onChange={(e) => setNotes(e.target.value)}
                  placeholder="Opsional — mis. nomor bukti transfer" />
              </div>
            </div>
            <ResponsiveTable testId="pay-many-table" rowKey="bill_id" what="tagihan" rows={pending} rowTestId={(b) => `pay-many-row-${b.bill_id}`} columns={[
              { key: "bill_number", header: "Tagihan", render: (b) => (
                <><span className="font-semibold">{b.bill_number}</span>{b.supplier_invoice_no && <span className="block text-fs-12 text-kn-text-2">{b.supplier_invoice_no}</span>}</>
              ) },
              { key: "due_date", header: "Jatuh tempo", render: (b) => (b.due_date ? formatDate(b.due_date) : "—") },
              { key: "outstanding", header: "Sisa hutang", align: "right", render: (b) => rpSen(b.outstanding) },
              { key: "bayar", header: "Nominal dibayar", align: "right", mobileWrap: true, render: (b) => (
                <MoneyInput testId={`pay-many-amount-${b.bill_id}`} className="field w-40 max-sm:w-full" value={amounts[b.bill_id] ?? ""}
                  onChange={(v) => { diketik.current[b.bill_id] = true; setAmounts((a) => isiKas({ ...a, [b.bill_id]: v })); }} showPreview={false} />
              ) },
            ]} footer={(
              <p className="flex justify-between gap-3 border-t border-kn-divider px-3 py-2 text-fs-14 font-bold">
                <span>Total dibayar</span><span className="tabular-nums" data-testid="pay-many-total">{rpSen(cek.total)}</span>
              </p>
            )} />
            {teksPotonganBanyak(rencana) && (
              <p className="text-fs-12 text-kn-text-2" data-testid="pay-many-advance">
                {teksPotonganBanyak(rencana).trim()} Dipakai berurutan per tagihan.
              </p>
            )}
            {lewat && (
              <div className="rounded-md bg-kn-action-soft px-2 py-2 text-fs-12" data-testid="pay-many-dilewati">
                <p className="mb-1 text-kn-warning-text">{lewat} Kurangi nominalnya supaya dipotong, atau tulis alasannya.</p>
                <label className="field-label">Alasan tidak dipotong (wajib)</label>
                <input data-testid="pay-many-alasan" className="field" value={alasan} onChange={(e) => setAlasan(e.target.value)}
                  placeholder="Mis. pemasok minta dipotong bulan depan" />
              </div>
            )}
            {ditahan.length > 0 && (
              <p className="notice-bar warning text-fs-12" data-testid="pay-many-ditahan">
                Sedang dipegang kontrabon, jadi belum bisa dipotong di sini: {ditahan.map((x) => `${x.jenis === "nota_debit" ? "nota debit" : "uang muka"} ${rpSen(x.amount)} di ${x.kontrabon} (${x.status_label})`).join(", ")}.
              </p>
            )}
            {cek.items.some((it) => it.info) && (
              <p className="text-fs-12 text-kn-warning-text" data-testid="pay-many-variance-note">
                {cek.items.map((it) => it.info).filter(Boolean).join(" ")}
              </p>
            )}
            <p className="text-fs-12 text-kn-text-2">Bayar sebagian diizinkan; sisanya tetap hutang. Tiap tagihan menjadi satu kas
              keluar dan satu jurnal (Hutang Usaha di debit, rekening di kredit).</p>
          </>
        )}
      </div>
    </FormModal>
  );
}
