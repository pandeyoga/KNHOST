/**
 * PaySupplierModal (MN-T3) — SATU form "Bayar pemasok" untuk tagihan pemasok dan kontrabon, dari titik masuk mana pun
 * (detail tagihan, detail kontrabon, Rekonsiliasi Bank, Perlu Tindakan, kartu pemasok). Diturunkan dari
 * `purchasing/contrabon/PayModal.jsx` (isian paling lengkap); memanggil pintu bayar hutang PK-05 yang sama.
 *
 * Tanda tangan: `{ target: { type: "vendor_bill" | "contra_bon", id }, bankLineId?, onClose, onPaid }`
 * (+ `preset` = { amount, date, accountId } dari baris mutasi, `onError`).
 *  · Isian: Pemasok · Dokumen (hanya-baca) · Sisa hutang (hanya-baca) · Nominal dibayar · Tanggal bayar · Cara bayar ·
 *    Rekening sumber (rekening AKTIF milik PT dokumen, `GET /ap-payments/accounts`) · Catatan.
 *  · Tombol "Bayar" → konfirmasi "Bayar Rp {nominal} ke {pemasok} dari {rekening} untuk {nama PT}?" ("Ya, bayar" /
 *    "Batal"). Mode Semua PT: tombol mati + "Pilih satu PT untuk mencatat pembayaran.". Kunci `useIntentKey`; galat
 *    server di dalam pop-up; niat bayar menggantung → Lanjutkan / Batalkan (`ApPaymentPending`, PK-05).
 *  · `bankLineId`: nominal, tanggal, dan rekening = baris mutasi (hanya-baca). Kontrabon → `pay-from-bank-line`;
 *    tagihan → `pay` dengan `bank_line_id`. Tinjauan akhir G3 (U-I2): untuk keduanya SERVER memeriksa & mengklaim kunci
 *    baris sebelum uang bergerak lalu menautkan baris ke kas pembayarannya (dulu tagihan dibayar dulu lalu dicocokkan
 *    dari layar — baris yang sedang dicatat dari mutasi tetap terbayar). Tautan yang gagal sesudah bayar dilaporkan
 *    server lewat `bank_line_error` (pembayaran tetap tercatat).
 *  · Selisih bayar: bayar sebagian = sisa tetap hutang (perilaku pintu PK-05); keputusan selisih pemasok lain
 *    belum ditawarkan (tidak ada endpoint takar selisih pemasok — dicatat di laporan MN-T3).
 *  · G5-B (E7) — tagihan: uang muka pemasok tersedia di PT tagihan (`GET /supplier-prepayments/tersedia`) diusulkan
 *    sebagai potongan (tertua dulu, tanpa jaminan); kas = sisa − potongan. Potongan diturunkan di bawah usulan → alasan
 *    wajib (server menolak tanpa alasan). Bayar dengan potongan saja (kas 0) tidak butuh rekening. Konfirmasi menyebut
 *    nominal potongan, nomor uang mukanya, kas keluar, dan PT.
 *  · PP-13 — nota debit retur beli ditawarkan juga, sebelum uang mukanya, dan kontrabon menawarkan keduanya
 *    (`GET /contra-bons/{id}/potongan-tersedia`): kas yang keluar sama dari pintu mana pun (`PotonganBayar`, `potonganBayar.js`). Kas yang diisi
 *    penuh membuat potongannya dilewati: alasannya wajib, disebut di konfirmasi, dan tertulis di riwayat bayarnya.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Banknote, Building2, Info } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { formatCurrency, formatDate, todayWib } from "../../../utils/formatters";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { apiErrorText } from "../../../utils/apiError";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { canonicalMethod, usePaymentMethods } from "../../../config/paymentMethods";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { askConfirm } from "../../../services/confirmService";
import { entityShortById } from "../../../utils/entityLabel";
import { ApPaymentPending, NEED_ACCOUNT_TEXT, NO_ACCOUNT_TEXT, accountLabel, useApPayment } from "../../purchasing/apPayment";
import { TEKS_PILIH_PT } from "./ReceivePaymentModal";
import RekeningTujuan from "./RekeningTujuan";
import PotonganBayar from "./PotonganBayar";
import { cekSatuPotongan, kalimatDilewati, kalimatPotongan, potonganDilewati, usulanPotongan } from "./potonganBayar";

// P23 (15 Nov, integrasi) — tanggal bayar bawaan = hari ini WIB, bukan zona perangkat.
const today = () => todayWib();

export const JENIS_DOKUMEN = { vendor_bill: "Tagihan pemasok", contra_bon: "Kontrabon" };

/** Isi `POST /vendor-bills/{id}/pay` dan `POST /contra-bons/{id}/pay` — bentuk sama untuk keduanya (U4). */
export function payBody({ amount, method, paidAt, accountId, notes = "" }) {
  return { amount: Number(amount), method, paid_at: paidAt, bank_account_id: accountId, notes: String(notes || "").trim() };
}

/** Kalimat konfirmasi N5 (persis spesifikasi). */
export const payConfirmText = ({ amount, supplier, account, pt }) =>
  `Bayar ${rpSen(amount)} ke ${supplier || "pemasok"} dari ${account} untuk ${pt}?`;

/** Pelatihan 18 Nov (uji variasi V5) — rupiah dengan sen bila ada ("Rp 1.764.800,5"); bilangan bulat sama persis dengan
 *  `formatCurrency`. Dipakai di form ini supaya konfirmasi & pesan tidak membulatkan nominal yang diketik. */
export const rpSen = (n) => new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", minimumFractionDigits: 0,
  maximumFractionDigits: 2 }).format(Number(n) || 0);

/**
 * Pelatihan 18 Nov (uji variasi V5) — periksa nominal yang DIKETIK terhadap sisa hutang (bukan dari mutasi bank).
 *  · `blok`: alasan tombol Bayar mati — nominal > sisa. Dulu kelebihan ≤ toleransi selisih (bawaan Rp 5.000) diterima
 *    diam-diam menjadi kas keluar kedua "uang muka supplier"; kelebihan di atasnya ditolak server dengan angka mentah
 *    ("Pembayaran (2000000.0) melebihi sisa hutang (1864800.0)") dan pilihan yang tidak ada di form ini.
 *  · `info`: kurang bayar yang masih di dalam toleransi selisih tagihan pemasok → server MENUTUP sisanya otomatis
 *    (tagihan Lunas, selisih dijurnal), padahal catatan form berkata "sisanya tetap hutang". Kini disebut sebelum simpan.
 */
export function cekNominalBayar({ amount, outstanding, tolerance }) {
  const amt = Number(amount) || 0;
  const sisa = Math.round((Number(outstanding) || 0) * 100) / 100;
  if (amt <= 0 || sisa <= 0) return { blok: "", info: "" };
  if (amt > sisa + 0.005) {
    return { blok: `Nominal ${rpSen(amt)} melebihi sisa hutang ${rpSen(sisa)}. Bayar paling banyak sebesar sisa hutang.`, info: "" };
  }
  const kurang = Math.round((sisa - amt) * 100) / 100;
  const tol = Number(tolerance) || 0;
  if (kurang > 0.005 && tol > 0 && kurang <= tol + 0.005) {
    return { blok: "", info: `Kurang ${rpSen(kurang)} dari sisa hutang — masih di dalam toleransi selisih ${rpSen(tol)}, `
      + "jadi sisa itu DITUTUP otomatis (menjadi Lunas, selisihnya dijurnal). Ketik nominal penuh bila ingin membayar persis." };
  }
  return { blok: "", info: "" };
}

/**
 * G5-B — aturan potongan uang muka di form (cermin server `ap_payment_service._rencana_potongan`):
 *  usulan = aktif ? min(tersedia, sisa − usulan nota debit) : 0, berapa pun kasnya; batas = min(tersedia, sisa − kas − nota debit);
 *  potongan < usulan → alasan wajib.
 */
export function cekPotongan({ um, outstanding, amount, nota = 0, potongan, alasan }) {
  if (!um) return { usulan: 0, batas: 0, blok: "", perluAlasan: false };
  const sisa = Number(outstanding) || 0;
  return cekSatuPotongan({ nama: "uang muka", aktif: um.aktif, tersedia: um.tersedia, nilai: potongan, alasan, rp: rpSen,
    ruang: sisa - (Number(amount) || 0) - (Number(nota) || 0), sisa: sisa - usulanPotongan(um, sisa).nota });
}

/** Ringkasan dokumen untuk kepala form: pemasok, nomor, sisa, PT. */
export function docSummary(type, doc) {
  if (!doc) return null;
  if (type === "contra_bon") {
    const t = doc.totals || {};
    return { supplier: doc.supplier_name, number: doc.number, outstanding: Number(t.outstanding ?? 0),
      entityId: doc.entity_id, firstPayment: !(doc.payments || []).length, deductions: Number(t.deductions_total || 0),
      defaultMethod: (doc.schedule || {}).method, defaultAccount: (doc.schedule || {}).bank_account_id || "" };
  }
  const fin = doc.financials || {};
  return { supplier: doc.supplier_name, number: doc.bill_number, outstanding: Number(fin.outstanding ?? doc.outstanding ?? 0),
    entityId: doc.entity_id, firstPayment: false, deductions: 0, defaultMethod: "", defaultAccount: "",
    tolerance: Number(doc.payment_tolerance) || 0 };
}

export default function PaySupplierModal({ target, bankLineId = "", preset = null, onClose, onPaid, onError }) {
  const type = target?.type === "contra_bon" ? "contra_bon" : "vendor_bill";
  const id = target?.id || "";
  const [doc, setDoc] = useState(null);
  const [loadErr, setLoadErr] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const inFlight = useRef(false);
  const { selectedEntity, entities } = useEntityScope();
  const allPt = !selectedEntity || selectedEntity === "all";
  const fromLine = Boolean(bankLineId);
  const [amount, setAmount] = useState(preset?.amount ? teksBaku(preset.amount) : "");
  const [paidAt, setPaidAt] = useState(preset?.date ? String(preset.date).slice(0, 10) : today());
  const [accountId, setAccountId] = useState(preset?.accountId || "");
  const [method, setMethod] = useState("transfer");
  const [notes, setNotes] = useState("");
  // G5-B, PP-13 — uang muka dan nota debit pemasok yang tersedia; null = tidak dimuat (server memakai usulannya sendiri).
  const [um, setUm] = useState(null);
  const [potongan, setPotongan] = useState("");
  const [nota, setNota] = useState("");
  const [alasanPotongan, setAlasanPotongan] = useState("");
  const intent = useIntentKey(type === "contra_bon" ? "cbpay" : "vbpay");

  const load = useCallback(async () => {
    if (!id) return;
    setLoadErr("");
    try {
      const r = await axios.get(`${API}/${type === "contra_bon" ? "contra-bons" : "vendor-bills"}/${id}`);
      setDoc(r.data || null);
    } catch (e) { setLoadErr(apiErrorText(e, "Dokumen yang akan dibayar belum bisa dimuat.")); }
  }, [type, id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!id) return undefined;
    let aktif = true;
    const alamat = type === "contra_bon" ? `${API}/contra-bons/${id}/potongan-tersedia` : `${API}/supplier-prepayments/tersedia`;
    // G1-I (X1-08) — ikut tanggal bayar: uang muka yang baru dibayar sesudah tanggal itu belum bisa dipotongkan.
    axios.get(alamat, { params: { ...(type === "contra_bon" ? {} : { bill_id: id }), amount: 0, tanggal: paidAt } })
      .then((r) => { if (aktif && r?.data && typeof r.data.tersedia === "number" && !r.data.amount_hidden) setUm(r.data); })
      .catch(() => {});   // tanpa izin / gagal: bagian potongan tidak tampil, server tetap memutus usulannya
    return () => { aktif = false; };
  }, [type, id, paidAt]);
  // Tanggal bayar diganti → potongan diusulkan ulang untuk tanggal itu (kas bawaan ikut, isian kas sendiri tidak).
  const kasUsulan = useRef(null);
  const potonganDiketik = useRef(false);   // potongan yang diisi orang tidak ikut menyesuaikan kasnya
  const ketikPotongan = (set) => (v) => { potonganDiketik.current = true; set(v); };
  /** Kas diketik: potongannya menyesuaikan sejauh masih muat, jadi yang dilewati langsung terlihat dan ditanyakan alasannya. */
  const ketikKas = (v) => {
    setAmount(v);
    if (!um || potonganDiketik.current) return;
    const n = parseDecimal(v);
    const u = usulanPotongan(um, sum?.outstanding, Number.isFinite(n) ? n : 0);
    setNota(String(u.nota)); setPotongan(String(u.uangMuka));
  };
  const gantiTanggal = (v) => { setPaidAt(v); potonganDiketik.current = false; if (um) { setPotongan(""); setNota(""); setAlasanPotongan(""); } };

  const sum = useMemo(() => docSummary(type, doc), [type, doc]);
  useEffect(() => {
    if (!sum) return;
    if (!fromLine && amount === "" && sum.outstanding > 0) setAmount(String(Math.round(sum.outstanding * 100) / 100));
    if (sum.defaultMethod) setMethod(canonicalMethod(sum.defaultMethod, "transfer"));
    if (!accountId && sum.defaultAccount) setAccountId(sum.defaultAccount);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sum]);
  // G5-B — sesudah nominal bawaan: potongan uang muka diusulkan, kas bawaan = sisa − potongan.
  useEffect(() => {
    if (!sum || !um || potongan !== "") return;
    // Kas yang diketik sendiri dipertahankan (kas bawaan = sisa hutang, atau usulan kas sebelumnya).
    const kasSendiri = !fromLine && kasUsulan.current !== null && amount !== kasUsulan.current;
    const kas = fromLine ? Number(preset?.amount) || 0 : kasSendiri ? parseDecimal(amount) || 0 : 0;
    const u = usulanPotongan(um, sum.outstanding, kas);
    const awal = u.nota + u.uangMuka;
    setNota(String(u.nota));
    setPotongan(String(u.uangMuka));
    if (!fromLine && !kasSendiri) {
      const kasBaru = String(Math.round((sum.outstanding - awal) * 100) / 100);
      kasUsulan.current = kasBaru;
      if (awal > 0 || amount !== "") setAmount(kasBaru);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sum, um]);
  const payMethods = usePaymentMethods("keluar", sum?.entityId);
  const ap = useApPayment(type, id, Boolean(id));
  const accounts = useMemo(() => ap.accounts || [], [ap.accounts]);
  const accountOptions = useMemo(() => accounts.map((a) => ({ value: a.id, label: accountLabel(a) })), [accounts]);
  const accLabel = (accounts.find((a) => a.id === accountId) && accountLabel(accounts.find((a) => a.id === accountId)))
    || "rekening terpilih";
  const ptName = entityShortById(entities, sum?.entityId || selectedEntity, "PT dokumen");
  // Pelatihan 18 Nov (uji variasi V5) — dibaca seperti isian rupiah lain (dulu `Number()`: "1764800,5" / "1 864 800" → 0
  // → tombol mati "Isi nominal dibayar.").
  const parsed = parseDecimal(amount);
  const amt = Number.isFinite(parsed) ? parsed : 0;
  const parsedPot = parseDecimal(potongan);
  const potUm = um && Number.isFinite(parsedPot) ? parsedPot : 0;
  const parsedNota = parseDecimal(nota);
  const potNota = um && Number.isFinite(parsedNota) ? parsedNota : 0;
  const pot = Math.round((potUm + potNota) * 100) / 100;
  const nd = um?.nota_debit || {};
  const cekNota = cekSatuPotongan({ nama: "nota debit", aktif: nd.aktif, tersedia: nd.tersedia, ruang: (sum?.outstanding || 0) - amt, sisa: sum?.outstanding || 0, nilai: potNota,
    alasan: alasanPotongan, rp: rpSen });
  const cekPot = cekPotongan({ um, outstanding: sum?.outstanding, amount: amt, nota: potNota, potongan: potUm, alasan: alasanPotongan });
  const toleransi = sum?.tolerance || Number(um?.toleransi) || 0;
  // G5-B — nominal diperiksa terhadap sisa SESUDAH potongan uang muka.
  const cek = fromLine ? { blok: "", info: "" }
    : cekNominalBayar({ amount: amt + pot, outstanding: sum?.outstanding, tolerance: toleransi });
  const reason = allPt ? TEKS_PILIH_PT : (!doc ? "" : amt <= 0 && pot <= 0 ? "Isi nominal dibayar." : cekNota.blok || cekPot.blok || cek.blok
    || (amt > 0 && !accountId ? NEED_ACCOUNT_TEXT : ""));

  // Tinjauan akhir G3 (U-I2) — tautan baris dikerjakan server dalam permintaan bayar yang sama; layar hanya membaca hasilnya.
  const lineText = (data) => (!fromLine ? "" : data?.bank_line ? " Baris mutasi ditautkan ke kas pembayarannya." : "");

  async function pay() {
    if (inFlight.current || saving) return;
    if (reason) { setErr(reason); return; }
    const body = { ...payBody({ amount: amt, method, paidAt, accountId, notes }),
      ...(fromLine && type === "vendor_bill" ? { bank_line_id: bankLineId } : {}),
      ...(um ? { potongan_uang_muka: potUm, alasan_potongan: cekPot.perluAlasan || cekNota.perluAlasan ? alasanPotongan.trim() : "",
        ...(um.nota_debit ? { potongan_nota_debit: potNota } : {}) } : alasanPotongan.trim() ? { alasan_potongan: alasanPotongan.trim() } : {}) };
    const kalimat = kalimatPotongan({ nota: potNota, uangMuka: potUm, um, rp: rpSen });
    const lewat = kalimatDilewati(um ? potonganDilewati({ cekNota, nota: potNota, cekUm: cekPot, uangMuka: potUm, um }) : [], alasanPotongan, rpSen);
    const teksPot = (kalimat ? ` ${kalimat}.` : "") + (lewat ? ` ${lewat}` : "");
    inFlight.current = true;
    try {
      const ok = await askConfirm({
        title: "Bayar pemasok",
        message: (amt > 0 ? payConfirmText({ amount: amt, supplier: sum?.supplier, account: accLabel, pt: ptName })
          : `Lunasi ${rpSen(pot)} ${type === "contra_bon" ? "kontrabon" : "tagihan"} ${sum?.number || ""} dari ${[potNota > 0 && "nota debit", potUm > 0 && "uang muka"].filter(Boolean).join(" dan ")} ${sum?.supplier || "pemasok"} di ${ptName} (tanpa kas keluar)?`)
          + teksPot + (cek.info ? ` ${cek.info}` : ""),
        confirmLabel: "Ya, bayar", cancelLabel: "Batal", testId: "pay-supplier-confirm",
      });
      if (!ok) return;
      setSaving(true); setErr("");
      let r;
      if (fromLine && type === "contra_bon") {
        const b = { note: notes.trim() || "Dibayar dari baris mutasi bank",
          ...Object.fromEntries(Object.entries(body).filter(([k]) => k.includes("potongan"))) };
        r = await intent.send({ id, line: bankLineId, ...b },
          (k) => moneyPost(`${API}/contra-bons/${id}/pay-from-bank-line/${bankLineId}`, b, k));
      } else {
        const url = type === "contra_bon" ? `${API}/contra-bons/${id}/pay` : `${API}/vendor-bills/${id}/pay`;
        r = await intent.send(body, (k) => moneyPost(url, body, k));
      }
      const data = r.data || {};
      const bank = lineText(data);
      const lunas = data.status === "paid" ? " — LUNAS." : ".";
      const warn = data.warning ? ` ${data.warning}` : "";   // memuat `bank_line_error` bila tautan gagal
      const dipotong = Number(data.potongan_uang_muka?.nominal) || 0;   // G5-B — potongan yang benar-benar dicatat server
      const dipotongNota = Number(data.potongan_nota_debit?.nominal) || 0;
      const teksDipotong = (dipotongNota > 0 ? ` + dipotong nota debit ${rpSen(dipotongNota)}` : "")
        + (dipotong > 0 ? ` + dipotong uang muka ${rpSen(dipotong)}` : "");
      onPaid?.(data, `${JENIS_DOKUMEN[type]} ${sum?.number || ""} dibayar ${rpSen(fromLine ? preset?.amount || amt : amt)}${teksDipotong}${lunas}${warn}${bank}`);
    } catch (e) {
      const msg = apiErrorText(e, "Pembayaran belum bisa dicatat.");
      setErr(msg); onError?.(e);
      ap.reload();
    } finally { setSaving(false); inFlight.current = false; }
  }

  return (
    <FormModal open onClose={onClose} title="Bayar pemasok" icon={Banknote} size="md" testId="pay-supplier-modal" busy={saving}
      subtitle={sum ? `${JENIS_DOKUMEN[type]} ${sum.number || ""} · ${sum.supplier || ""}` : ""}
      footer={(
        <div className="flex flex-wrap items-center justify-end gap-2">
          {reason && doc && <span className="text-fs-12 text-kn-text-2" data-testid={allPt ? "pay-supplier-scope-note" : "pay-supplier-reason"}>{reason}</span>}
          <button type="button" className="secondary-button btn-sm whitespace-nowrap" onClick={onClose} disabled={saving}
            data-testid="pay-supplier-cancel">Batal</button>
          <button type="button" className="primary-button btn-sm whitespace-nowrap" data-testid="pay-supplier-submit"
            disabled={saving || !doc || Boolean(reason) || Boolean(ap.pending)} onClick={pay}>
            {saving ? "Memproses…" : "Bayar"}
          </button>
        </div>
      )}>
      <div className="space-y-3">
        <p className="notice-bar info text-fs-12" data-testid="pay-supplier-pt">
          <Building2 size={13} aria-hidden="true" />PT: {allPt ? "Semua PT" : ptName}
        </p>
        <ErrorNotice message={loadErr || err} onRetry={loadErr ? load : undefined}
          onDismiss={loadErr ? undefined : () => setErr("")} testId="pay-supplier-error" />
        <ApPaymentPending pending={ap.pending} testId="pay-supplier-pending"
          onDone={(d) => { ap.reload(); if (d) onPaid?.(d, "Pembayaran yang tertunda dilanjutkan."); }} onError={setErr} />
        {ap.accounts && ap.accounts.length === 0 && (
          <p className="text-fs-12 text-kn-danger-text" data-testid="pay-supplier-no-account">{NO_ACCOUNT_TEXT}</p>
        )}
        {!doc && !loadErr ? (
          <p className="py-4 text-center text-fs-12 text-kn-text-2" data-testid="pay-supplier-loading">Memuat dokumen…</p>
        ) : doc && (
          <>
            <dl className="grid grid-cols-1 gap-2 text-fs-13 sm:grid-cols-3" data-testid="pay-supplier-doc">
              <div><dt className="field-label">Pemasok</dt><dd data-testid="pay-supplier-supplier">{sum.supplier || "—"}</dd></div>
              <div><dt className="field-label">Dokumen</dt><dd data-testid="pay-supplier-number">{JENIS_DOKUMEN[type]} {sum.number}</dd></div>
              <div><dt className="field-label">Sisa hutang</dt>
                <dd className="whitespace-nowrap font-semibold tabular-nums" data-testid="pay-supplier-outstanding">{rpSen(sum.outstanding)}</dd></div>
            </dl>
            <RekeningTujuan supplierId={doc.supplier_id} testId="pay-supplier-tujuan" />
            {type === "contra_bon" && sum.firstPayment && sum.deductions > 0 && (
              <p className="flex items-start gap-1 rounded-md bg-kn-action-soft px-2 py-1.5 text-fs-12" data-testid="pay-supplier-deduction-note">
                <Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
                Pada pembayaran pertama, potongan {formatCurrency(sum.deductions)} ikut diterapkan sebagai pelunasan non-kas;
                uang yang keluar hanya nilai bersihnya.
              </p>
            )}
            <PotonganBayar um={um} ptName={ptName} rp={rpSen} nota={nota} setNota={ketikPotongan(setNota)} cekNota={cekNota} uangMuka={potongan} setUangMuka={ketikPotongan(setPotongan)}
              cekUm={cekPot} alasan={alasanPotongan} setAlasan={setAlasanPotongan} />
            {!um && (alasanPotongan || err.startsWith("Tidak dipotong")) && (   /* pratinjaunya tidak termuat: server yang memberi tahu */
              <div>
                <label className="field-label">Alasan tidak dipotong (wajib)</label>
                <input data-testid="pay-supplier-advance-reason" className="field" value={alasanPotongan} onChange={(e) => setAlasanPotongan(e.target.value)} />
              </div>
            )}
            {fromLine && (
              <p className="notice-bar info text-fs-12" data-testid="pay-supplier-bank-line">
                Dari mutasi bank {preset?.date ? formatDate(preset.date) : ""}: nominal, tanggal, dan rekening mengikuti mutasi.
              </p>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="field-label">Nominal dibayar</label>
                {fromLine ? <p className="field flex items-center tabular-nums" data-testid="pay-supplier-amount-fixed">{formatCurrency(amt)}</p>
                  : <MoneyInput testId="pay-supplier-amount" className="field" value={amount} onChange={ketikKas} />}
                {!fromLine && <p className="mt-1 text-fs-12 text-kn-text-2">Bayar sebagian diizinkan; sisanya tetap hutang
                  {toleransi > 0 ? ` (kecuali selisih receh ≤ ${rpSen(toleransi)}: ditutup otomatis)` : ""}.</p>}
                {cek.info && <p className="mt-1 text-fs-12 text-kn-warning-text" data-testid="pay-supplier-variance-note">{cek.info}</p>}
              </div>
              <div>
                <label className="field-label">Tanggal bayar</label>
                <KNDatePicker data-testid="pay-supplier-date" value={paidAt} onChange={gantiTanggal} clearable={false} disabled={fromLine} />
              </div>
              <div>
                <label className="field-label">Cara bayar</label>
                <KNSelect data-testid="pay-supplier-method" value={method} onValueChange={setMethod} options={payMethods.options} className="field" />
              </div>
              <div>
                <label className="field-label">Rekening sumber</label>
                <KNSelect data-testid="pay-supplier-account" value={accountId} onValueChange={setAccountId} options={accountOptions}
                  className="field" placeholder="Pilih rekening" disabled={fromLine} />
              </div>
            </div>
            <div>
              <label className="field-label">Catatan</label>
              <textarea data-testid="pay-supplier-notes" className="textarea w-full" rows={2} value={notes}
                onChange={(e) => setNotes(e.target.value)} placeholder="Opsional — mis. nomor bukti transfer" />
            </div>
          </>
        )}
      </div>
    </FormModal>
  );
}
