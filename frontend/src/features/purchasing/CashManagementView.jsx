import { useEffect, useMemo, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { Plus, RefreshCw, Wallet } from "lucide-react";
import { formatCurrency, formatDate } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import { usePagedList } from "../../hooks/usePagedList";
import PaginationBar from "../../components/PaginationBar";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import FormModal from "../../components/FormModal";
import { askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { can } from "../../config/roles";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import EntityGatedButton from "../../components/EntityGatedButton";   // PK-42 (UX-05)
import FocusNotice from "../../components/FocusNotice";
import { BudgetPreview } from "../../components/BudgetCheckNotice";   // PK-39 — pratinjau anggaran kas keluar
import useFocusDoc, { gulirKe } from "../../hooks/useFocusDoc";
import { useAppNav } from "../../context/AppNavContext";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — kolom Sumber membuka rincian dokumen
import { previewFor } from "../documents/preview/docPreviewRegistry";
import JournalDetailModal from "../finance/JournalDetailModal";   // Meja gelombang 2 — "Jurnal" membuka jurnal kas
import { sourceLabel } from "../finance/glSourceLabels";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../components/CashAccountField";   // PK-20
import { CATEGORIES, categoryLabel, kategoriSahUntukArah, kategoriUntukArah } from "./cashCategories";
import CashOutPendingSection from "../finance/cashout/CashOutPendingSection";   // Kas & Bank 2 — pengajuan menunggu
import { bacaBatas, butuhPersetujuan, catatanBatasBiaya } from "../finance/cashout/cashOutShared";
import { jenisKasRekening, judulJenisKas } from "../finance/jenisKas";   // Kas & Bank 3 — label jenis kas (+ kas kasir)
import BuktiKasView from "../finance/buktikas/BuktiKasView";   // G5-C (BK-1) — bagian Bukti kas
import BuktiKasModal from "../finance/buktikas/BuktiKasModal";
import { Angka } from "../finance/tabelUang";
import { entityShort } from "../../utils/entityLabel";

/**
 * CashManagementView (Fase 3 — Pengelolaan Kas).
 * Kas kecil (per entitas) + kas besar (gabungan). Catat kas masuk/keluar + saldo.
 * Koleksi kanonik: cash_transactions (prefix cash_).
 *
 * PK-16 (UX-07, UX-14) — ringkasan saldo menyebut PT angkanya (`scope_meta` /cash-transactions/summary); gagal
 * memuat → data dikosongkan. Form "Catat Transaksi Kas": isian "Entitas" beserta pilihan bawaan berisi nama PT yang
 * ditulis mati DIHAPUS; `entity_id` tidak dikirim — server memakai PT di kepala aplikasi (D-14, PK-09). Banner
 * varian form menyebut buku PT penerima catatan.
 *
 * PK-42 (UX-12, UX-05, UX-18) — daftar berhalaman di server (`usePagedList`, 50 per halaman, cari nomor / keterangan /
 * kategori di server) dengan "Menampilkan a–b dari N transaksi"; dulu ≤ 500 baris dimuat lalu dipotong diam-diam.
 * Lencana tab dari `summary.counts` (jumlah di server, bukan baris yang termuat). Tombol Catat mati di mode Semua PT.
 * Tanggal lewat `formatDate` (WIB).
 *
 * G7-L4 — kartu saldo = saringan jenis kas, satu bilah saringan, satu baris per transaksi dengan nama rekeningnya. Jurnal,
 * bukti kas, dan anulir ada di jendela rincian (klik baris).
 *
 * Kas & Bank 2 (Tugas 4, C5/C6) — kategori Pembelian & Gaji ditutup untuk kas manual baru (`cashCategories`, label lama
 * tetap). Kas KELUAR di atas batas PT (`GET /cash-out-requests/batas`, kontrol `kontrol.kas_keluar_manual`) = PENGAJUAN:
 * form menulis "Di atas Rp … — akan diajukan untuk disetujui orang kedua" dan tombolnya "Ajukan"; jawaban 202 `{request}`
 * → toast + baris di bagian "Menunggu persetujuan" (`CashOutPendingSection`), tanpa kas. Server tetap penentu: 202 juga
 * ditangani bila batasnya belum termuat. Tautan masuk: Pusat Persetujuan (preset `{status}` → gulir ke bagian itu),
 * notifikasi & Jejak (`focusDoc` `cash_out_request` → pratinjau pengajuan).
 *
 * Kas & Bank 3 (tinjauan akhir Important #3) — jenis kas ketiga **Kas Kasir** (uang tunai pelanggan, server
 * `summary.kas_kasir` / `cash_type=kas_kasir`): kartu ringkasan, tab saringan, pilihan form "Kas Kasir (tunai pelanggan)"
 * (rekening kasir saja — `CashAccountField`), dan satu label (`jenisKas.judulJenisKas`) untuk baris, CSV, dan konfirmasi
 * anulir. Hanya tampil bila PT punya rekening kas kasir (`GET /bank-accounts`) atau sudah ada kas kasir; PT lain melihat
 * layar persis seperti dulu.
 */
const EMPTY_FORM = {
  cash_type: "kas_kecil", direction: "out", amount: "",
  category: "operasional", description: "", account_id: "",   // PK-20 — rekening wajib (tunggal → otomatis)
};
// Kategori kas manual: Transfer/Top-up (Kas & Bank 1) dan Pembelian/Gaji (Kas & Bank 2, C5) DITUTUP untuk kas baru; label
// lama tetap untuk kas LAMA berkategori itu (daftar & CSV). Satu sumber: `cashCategories.js`.
export { CATEGORIES };

// PK-42 — butir CSV di "Unduh ▾" = kolom yang terlihat di layar (INV-UI-07).
export const CASH_CSV_COLUMNS = [
  { key: "number", header: "Nomor" },
  { key: "txn_date", header: "Tanggal", type: "date" },
  { key: "description", header: "Keterangan" },
  { header: "Kategori", get: (t) => categoryLabel(t.category) },
  { header: "Jenis kas", get: (t) => judulJenisKas(t.cash_type) },
  { key: "account_name", header: "Rekening" },
  { header: "Arah", get: (t) => (t.direction === "in" ? "Masuk" : "Keluar") },
  { key: "amount", header: "Nominal", type: "num" },
];

const TEKS_BANTU_KAS = "Saldo di kartu = saldo awal rekening ditambah transaksi kas yang tercatat (masuk dikurangi keluar). Angka utama Kas & Bank di Rekening & Saldo diambil dari buku besar, jadi bisa berbeda bila ada jurnal kas manual.";

export const REF_LABEL = {
  ar_receipt: "kwitansi piutang", customer_advance: "uang muka pelanggan", sales_return: "retur penjualan",
  vendor_bill_payment: "pembayaran tagihan supplier", purchase_return: "retur pembelian", interco_settlement: "pelunasan antar-PT",
  cash_advance: "pengajuan dana", petty_cash_settlement: "LPJ kas kecil", refund: "pengembalian dana",
  // PK-24 — kas dari LPJ: pengembalian sisa uang muka (masuk) dan bayar hutang reimburse (keluar).
  cash_advance_return: "pengembalian sisa uang muka", cash_advance_full_return: "uang muka yang kembali utuh", cash_count_repay: "pelunasan kurang kas", reimburse_payable: "bayar reimburse karyawan",
  // Kas & Bank 1 — label sama dengan backend `cash_ledger.REF_LABEL["fund_transfer"]`.
  fund_transfer: "Pindah Dana",
  // Kas & Bank 3 (Tugas 4b) — kas penyesuaian opname (label sama dengan backend `cash_ledger.REF_LABEL["cash_count"]`).
  cash_count: "opname kas",
  // S4 (pelatihan 18 Nov) — kas bayar gaji & setoran PPh 21/BPJS tidak membawa nomor dokumen: dulu "Anulir lewat dokumen lain".
  // Label pendek: kolom aksi tidak turun baris (teks panjang terpotong).
  payroll_run: "Proses Gaji", statutory_remittance: "Setoran gaji",
  tax_remittance: "Setor pajak",   // G1-B (TAX-S) — label sama dengan backend `cash_ledger.REF_LABEL`
  // G5-C (KK-1) — kas pengeluaran kas kecil & bayar klaim reimbursement (dianulir dari dokumennya di Kas Kecil).
  petty_expense: "pengeluaran kas kecil", reimbursement_claim: "klaim reimbursement",
};

/**
 * Meja gelombang 2 — `ref_type` kas yang `ref_id`-nya terbukti id dokumen berpratinjau (bukti di laporan Tugas 5):
 * kwitansi (`ar_receipt_service` `ref_id=receipt.id`), pembayaran tagihan & kelebihan bayarnya (`ap_payment_service`
 * `ref_id=bill.id`), pembayaran kontrabon (`ref_id=cb.id`), refund retur jual (`return_service` `ref_id=ret.id`).
 * Jenis lain (retur beli, denda, gaji, setoran, LPJ, …) tak punya pratinjau / `ref_id` bukan id dokumen → teks.
 */
export const CASH_REF_DOC = {
  ar_receipt: "ar_receipt", vendor_bill: "vendor_bill", ap_advance: "vendor_bill", contra_bon: "contra_bon", sales_return: "sales_return",
  // Kas & Bank 1 (Tugas 6) — kas Pindah Dana (`fund_transfer_service`: `ref_id` = id dokumen, nomor di `fund_transfer_number`).
  fund_transfer: "fund_transfer",
  // Kas & Bank 3 (Tugas 4b) — kas penyesuaian opname (`cash_count_service.setujui`: `ref_id` = id opname,
  // nomor di `cash_count_number`).
  cash_count: "cash_count",
};

/** Nomor dokumen asal yang dibawa kas tanpa `ref_number` (Pindah Dana: "Pindah Dana PDN-…"). */
const refNomor = (t) => (t.ref_type === "fund_transfer" && t.fund_transfer_number ? `Pindah Dana ${t.fund_transfer_number}`
  : t.ref_type === "cash_count" && t.cash_count_number ? `Opname ${t.cash_count_number}`
    // G5-C — nomor dokumen kas kecil yang dibawa kasnya (`extra` di `cash_ledger.create_cash`).
    : t.ref_type === "petty_expense" && t.petty_expense_number ? `Pengeluaran ${t.petty_expense_number}`
      : t.ref_type === "reimbursement_claim" && t.reimbursement_number ? `Reimbursement ${t.reimbursement_number}` : "");

export default function CashManagementView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const nav = useAppNav();
  const { go, canOpen } = nav;   // MN-T3 — tautan ke Hutang › Tagihan (form Bayar pemasok)
  const [summary, setSummary] = useState({ kas_kecil: {}, kas_besar: {}, kas_kecil_per_entity: {} });
  const [entities, setEntities] = useState([]);
  // Kas & Bank 3 — rekening PT dalam cakupan (hanya untuk mengetahui ada/tidaknya rekening kas kasir).
  const [rekening, setRekening] = useState([]);
  const [error, setError] = useState("");
  // Pelatihan 18 Nov (S4): galat MUAT terpisah dari galat AKSI. Dulu muat ulang ringkasan yang selesai belakangan
  // menghapus `error` → pesan penolakan anulir ("sudah dicocokkan — lepaskan dulu") hilang sebelum terbaca.
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [filter, setFilter] = useState("all"); // all | kas_kecil | kas_kasir | kas_besar
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  // PK-12 — satu niat = satu Idempotency-Key; tombol mati selama menunggu jawaban (klik ganda tidak mencatat dua kali).
  const [saving, setSaving] = useState(false);
  const [accState, setAccState] = useState("memuat");
  const [voidingId, setVoidingId] = useState("");
  const [rinci, setRinci] = useState(null);       // baris kas yang rinciannya dibuka
  const [journal, setJournal] = useState(null);   // jurnal kas yang sedang dibuka (`GET /gl/journal/{id}`)
  const [buktiKas, setBuktiKas] = useState("");   // G5-C — id kas yang bukti kasnya sedang dibuka
  const [buktiKey, setBuktiKey] = useState(0);
  const [journalErr, setJournalErr] = useState("");
  const createIntent = useIntentKey("kas");
  const voidIntent = useIntentKey("kasv");
  // Kas & Bank 2 — batas kontrol kas keluar manual PT aktif (dimuat saat form dibuka) + muat ulang bagian menunggu.
  const [batasKas, setBatasKas] = useState(null);
  const [batasBiaya, setBatasBiaya] = useState(null);   // G5-B (F8) — batas biaya kas manual PT (jawaban /batas)
  const [pengajuanKey, setPengajuanKey] = useState(0);
  const [sorotPengajuan, setSorotPengajuan] = useState("");

  // Sisir gerbang peran (2026-10-20): catat = cash.create, anulir = cash.delete.
  const canCreate = can(currentUser?.permissions, "cash", "create");
  const canVoid = can(currentUser?.permissions, "cash", "delete");
  // Pelatihan 18 Nov — pratinjau anggaran (POST /finance/budget-check) butuh `budget.view`; tanpa izin itu (mis. Finance)
  // dulu tetap dipanggil dan selalu dijawab 403 (galat merah di konsol tiap mengetik nominal). Peringatan anggaran
  // tetap muncul sesudah simpan (`budget_check.warnings`) dan mode Tolak tetap ditegakkan server.
  const canBudget = can(currentUser?.permissions, "budget", "view");
  const canJournal = can(currentUser?.permissions, "accounting", "view");   // izin yang sama dengan `GET /gl/journal/{id}`
  // G5-C (BK-1, O7-3) — Bukti Kas Keluar/Masuk: tombol per baris (bawaan per transaksi) + bagian Bukti kas (gabung).
  const lihatBukti = can(currentUser?.permissions, "cash_voucher", "view");

  // PK-42 — daftar berhalaman di server; saringan jenis kas & cari ikut kueri (kembali ke halaman 1 saat berubah).
  const scoped = !!selectedEntity && selectedEntity !== "all";
  const listParams = useMemo(() => ({
    ...(scoped ? { entity_id: selectedEntity } : {}),
    ...(filter !== "all" ? { cash_type: filter } : {}),
  }), [scoped, selectedEntity, filter]);
  const paged = usePagedList("/cash-transactions", { pageSize: 50, params: listParams, search });

  useEffect(() => { loadAll(); }, [selectedEntity]); // eslint-disable-line

  // Kas & Bank 2 — batas PT dibaca saat form dibuka (nilai bisa diubah di Pusat Pengaturan sejak layar dibuka). Gagal →
  // tanpa catatan; server tetap memutus (202 ditangani di `handleSubmit`).
  useEffect(() => {
    if (!showForm || !scoped || !canCreate) return undefined;
    let hidup = true;
    axios.get(`${API}/cash-out-requests/batas`, { params: { entity_id: selectedEntity } })
      .then((r) => { if (hidup) { setBatasKas(bacaBatas(r?.data)); setBatasBiaya(r?.data || null); } })
      .catch(() => { if (hidup) { setBatasKas(null); setBatasBiaya(null); } });
    return () => { hidup = false; };
  }, [showForm, scoped, selectedEntity, canCreate]);
  const pengajuan = butuhPersetujuan(batasKas, form);
  const catatanBiaya = catatanBatasBiaya(batasBiaya, form);   // G5-B (F8)

  // Pusat Persetujuan / pratinjau "Buka layar penuh" → bagian "Menunggu persetujuan" (baris pengajuan disorot).
  useViewPreset("cash-management", (p) => {
    if (p?.status !== "menunggu_persetujuan") return;
    setSorotPengajuan(p.sorot || "");
    gulirKe(p.sorot ? `cash-out-row-${p.sorot}` : "cash-out-pending", 600);
  });

  // Muat ulang ringkasan + daftar (sesudah catat / anulir / "Coba lagi"). Pemuatan pertama daftar dijalankan hook.
  async function reloadAll() {
    await Promise.all([loadAll(), paged.refresh()]);
  }

  async function loadAll() {
    try {
      const params = scoped ? { entity_id: selectedEntity } : {};
      const [sRes, eRes, rekeningPt] = await Promise.all([
        axios.get(`${API}/cash-transactions/summary`, { params }),
        axios.get(`${API}/entities`).catch(() => ({ data: [] })),
        // Kas & Bank 3 — gagal dimuat = dianggap tanpa rekening kasir (kartu/saringan kasir tetap tampil bila sudah ada kas
        // kasir, dari `summary.counts`).
        Promise.resolve().then(() => axios.get(`${API}/bank-accounts`, { params }))
          .then((r) => (Array.isArray(r?.data) ? r.data : [])).catch(() => []),
      ]);
      setSummary(sRes.data || { kas_kecil: {}, kas_besar: {}, kas_kecil_per_entity: {} });
      setEntities(Array.isArray(eRes.data) ? eRes.data : []);
      setRekening(rekeningPt);
      setLoadError("");
    } catch (e) {
      setLoadError(apiErrorText(e, "Gagal memuat data kas."));
      // PK-16 (RP-04) — saldo dari permintaan sebelumnya tidak boleh tertinggal di layar.
      setSummary({ kas_kecil: {}, kas_besar: {}, kas_kecil_per_entity: {} });
      setRekening([]);
    }
  }

  async function handleSubmit() {
    if (saving) return;
    if (!form.amount || Number(form.amount) <= 0) { setError("Nominal harus lebih dari 0."); return; }
    setSaving(true);
    try {
      const payload = { ...form, amount: Number(form.amount) };
      if (!payload.account_id) delete payload.account_id;
      const res = await createIntent.send(payload, (k) => moneyPost(`${API}/cash-transactions`, payload, k));
      // Kas & Bank 2 (C6) — 202 `{request}`: kas keluar di atas batas menjadi PENGAJUAN (belum ada kas & jurnal).
      if (res?.status === 202 && res.data?.request) {
        const req = res.data.request;
        notifySuccess(`Diajukan ${req.number ? `${req.number} ` : ""}(${formatCurrency(req.amount)}) — menunggu persetujuan `
          + "orang kedua. Kas keluar baru tercatat sesudah disetujui.");
        // Perbaikan akhir (Minor 3, §7.8.4 "memberi tahu lebih awal") — peringatan anggaran (mode Peringatkan) saat
        // diajukan ikut di bilah pemberitahuan, seperti kas langsung; anggaran yang menentukan diperiksa lagi saat disetujui.
        const reqWarn = (req.budget_check?.warnings || []).join(" ");
        if (reqWarn) {
          setNotice(`Pengajuan ${req.number ? `${req.number} ` : ""}menunggu persetujuan orang kedua. `
            + `Peringatan anggaran: ${reqWarn}`);
        }
        setShowForm(false);
        setForm(EMPTY_FORM);
        setSorotPengajuan(req.id || "");
        setPengajuanKey((k) => k + 1);
        return;
      }
      // PK-39 — peringatan anggaran (mode Peringatkan) ikut di bilah pemberitahuan; mode Tolak → 400 di pop-up.
      const bWarn = (res.data.budget_check?.warnings || []).join(" ");
      setNotice(`Transaksi ${res.data.number} (${res.data.direction === "in" ? "masuk" : "keluar"}) dicatat.`
        + (bWarn ? ` Peringatan anggaran: ${bWarn}` : ""));
      setShowForm(false);
      setForm(EMPTY_FORM);
      await reloadAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal mencatat transaksi kas."));
    } finally {
      setSaving(false);
    }
  }

  // UAT 24 Okt (audit UI tahap 2) — G1-20: anulir meminta ALASAN (dikirim & dicatat server) dan menyebut dampaknya.
  // Kas turunan dokumen lain (kwitansi piutang, uang muka, retur, AP) ditolak server — tombolnya dinonaktifkan
  // dengan penjelasan, bukan dialog yang berakhir galat.
  // PK-20 — kas manual kini ber-`ref_type="manual"` (rujukan = kunci permintaan): tetap kas manual, boleh dianulir di sini.
  const derivedFrom = (t) => (t.ref_type === "manual" ? ""
    : (t.ref_type || t.ref_id ? (t.ref_number || refNomor(t) || REF_LABEL[t.ref_type] || "dokumen lain") : ""));

  /** Meja gelombang 2 — sumber kas: DocLink bila jenisnya punya pratinjau & id; selain itu teks nomor / label jenis. */
  const sourceCell = (t) => {
    // Kas & Bank 2 — kas manual yang terbit dari pengajuan kas keluar (`ref_id` = id pengajuan): nomor PKK = pratinjau.
    // Tetap kas manual (anulir di sini).
    if (t.ref_type === "manual" && t.cash_out_request_number) {
      return (
        <span data-testid={`cash-source-row-${t.id}`}>
          Dari pengajuan{" "}
          <DocLink docType="cash_out_request" docId={t.ref_id} number={t.cash_out_request_number} entityId={t.entity_id}
            perms={currentUser?.permissions} testId={`cash-request-${t.id}`} />
        </span>
      );
    }
    const text = derivedFrom(t);
    if (!text) return null;
    const docType = CASH_REF_DOC[t.ref_type];
    return (
      <span data-testid={`cash-source-row-${t.id}`} title={text}>
        {docType && previewFor(docType) ? (
          <DocLink docType={docType} docId={t.ref_id} number={t.ref_number || t.fund_transfer_number || t.cash_count_number || text}
            entityId={t.source_entity_id ? t.source_entity_id : t.entity_id}
            perms={currentUser?.permissions} testId={`cash-source-${t.id}`}>{text}</DocLink>
        ) : <span data-testid={`cash-source-${t.id}-text`}>{text}</span>}
      </span>
    );
  };

  async function openJournal(id) {
    setJournalErr("");
    try { setJournal((await axios.get(`${API}/gl/journal/${id}`)).data); }
    catch (e) { setJournalErr(apiErrorText(e, "Jurnal kas belum bisa dimuat.")); }
  }

  async function handleVoid(t) {
    const dir = t.direction === "in" ? "masuk" : "keluar";
    const reason = await askReason({
      danger: true,
      title: `Anulir ${t.number}?`,
      message: `Kas ${dir} ${formatCurrency(t.amount)} (${judulJenisKas(t.cash_type)}`
        + `${t.description ? ` · ${t.description}` : ""}) dibatalkan dan jurnal pembalik dibuat; saldo kas berubah. `
        + "Tindakan tidak dapat dibatalkan.",
      reasonLabel: "Alasan anulir",
      reasonPlaceholder: "Mis. salah input nominal — dicatat ulang sebagai KSC/CASH-…",
      confirmLabel: "Anulir Transaksi",
      testId: "cash-void-modal",
    });
    if (reason === null) return;
    setRinci(null);
    setVoidingId(t.id);
    try {
      await voidIntent.send({ id: t.id, aksi: "void", reason },
        (k) => moneyPost(`${API}/cash-transactions/${t.id}/void`, { reason }, k));
      setNotice(`Transaksi ${t.number} dianulir.`);
      await reloadAll();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menganulir transaksi."));
    } finally {
      setVoidingId("");
    }
  }

  const entityName = (id) => {
    if (id === "all") return "Gabungan";
    return id ? entityShort(entities.find((e) => e.id === id), "PT tanpa nama") : "—";
  };
  const showPerEntity = Object.keys(summary.kas_kecil_per_entity || {}).length > 1;
  // PK-42 — lencana tab = jumlah di server (`summary.counts`); belum ada → tanpa angka (bukan 0 yang menyesatkan).
  const cashCount = (k) => summary.counts?.[k];
  // Kas & Bank 3 — kas kasir tampil (kartu, saringan) hanya di PT yang memakainya: punya rekening kas kasir, atau sudah
  // ada kas kasir (server mengirim `counts.kas_kasir` hanya bila > 0). Pilihan form hanya bila ada rekening kasir aktif.
  const rekeningKasir = rekening.filter((a) => a?.account_type === "cash" && jenisKasRekening(a) === "kas_kasir");
  const pakaiKasir = rekeningKasir.length > 0 || Number(cashCount("kas_kasir")) > 0;
  const bisaCatatKasir = rekeningKasir.some((a) => a.is_active !== false && a.status !== "inactive");
  const JENIS_FORM = [{ value: "kas_kecil", label: "Kas Kecil (tunai)" },
    ...(bisaCatatKasir || form.cash_type === "kas_kasir" ? [{ value: "kas_kasir", label: "Kas Kasir (tunai pelanggan)" }] : []),
    { value: "kas_besar", label: "Kas Besar / Bank (transfer)" }];
  const TAB_JENIS = [{ k: "all", l: "Semua kas" }, { k: "kas_kecil", l: "Kas Kecil" },
    ...(pakaiKasir ? [{ k: "kas_kasir", l: "Kas Kasir" }] : []), { k: "kas_besar", l: "Kas Besar" }];
  // Pindah ke PT tanpa kas kasir saat tab Kas Kasir terpilih → kembali ke Semua (tab-nya tidak ada lagi).
  useEffect(() => { if (!pakaiKasir && filter === "kas_kasir") setFilter("all"); }, [pakaiKasir, filter]);
  const txns = paged.items;
  // PK-44 (IA-04) — tautan dokumen: transaksi kas tidak punya panel rincian → dicari lewat kotak cari SERVER (nomornya;
  // halaman yang dimuat tidak harus memuatnya) lalu barisnya disorot. Tidak ada → "Dokumen … tidak ditemukan di PT ini."
  const [sorot, setSorot] = useState("");
  const fokus = useFocusDoc(focusDoc, ["cash_transaction", "cash_out_request"], async (id, fd) => {
    // Kas & Bank 2 — pengajuan kas keluar (notifikasi, Jejak) dibuka sebagai pratinjau pengajuan.
    if (fd.focus_type === "cash_out_request") {
      nav.openDocPreview({ docType: "cash_out_request", docId: id, ...(fd.number ? { number: fd.number } : {}) });
      return true;
    }
    const params = { ...(scoped ? { entity_id: selectedEntity } : {}), q: fd.number || id, page: 1, page_size: 20 };
    const r = await axios.get(`${API}/cash-transactions`, { params });
    const list = Array.isArray(r.data) ? r.data : (r.data?.items || []);
    const t = list.find((x) => x.id === id);
    if (!t) return false;
    setFilter("all"); setSearch(t.number || fd.number || ""); setSorot(id);
    gulirKe(`cash-row-${id}`, 700);
    return true;
  }, onClearFocus);

  const kartu = (k, label, d, testId) => ({ label, value: formatCurrency(d?.balance), testId, active: filter === k,
    hint: `masuk ${formatCurrency(d?.in)} · keluar ${formatCurrency(d?.out)}`, onClick: () => setFilter(filter === k ? "all" : k) });

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="cash-management-view">
      <PageHeader icon={Wallet} title={<span data-testid="cash-title">Transaksi Kas</span>} help={TEKS_BANTU_KAS} testId="cash-header" />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="cash-notice" />
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="cash-error" />
      <ErrorNotice message={journalErr} onDismiss={() => setJournalErr("")} testId="cash-journal-error" />
      <ErrorNotice message={loadError} onRetry={reloadAll} onDismiss={() => setLoadError("")} testId="cash-load-error" />
      <FocusNotice {...fokus} testId="cash-focus-notice" />
      <EntityScopeBanner meta={summary.scope_meta} />

      {/* FASE E-7 (E7.4) — kas tingkat grup DIHAPUS (setiap uang wajib milik satu badan
          usaha). Sisa data lama tidak disembunyikan: ia ditegur di sini, dengan perintah
          migrasinya, supaya tidak ada saldo yatim yang diam-diam hilang dari laporan. */}
      {(summary.group_cash_pending?.transactions > 0 || summary.group_cash_pending?.accounts > 0) && (
        <div className="notice-bar warning mb-3" data-testid="cash-group-pending">
          <span>
            <b>Masih ada kas tingkat grup</b>: {summary.group_cash_pending.transactions} transaksi
            {summary.group_cash_pending.accounts > 0
              ? ` dan ${summary.group_cash_pending.accounts} rekening`
              : ""} belum punya pemilik badan usaha
            (nilai bersih {formatCurrency(summary.group_cash_pending.net_amount || 0)}).
            Selama belum dipetakan, laporan keuangan tiap badan usaha belum utuh.
            Minta admin menjalankan{" "}
            <code className="rounded bg-white/60 px-1">python scripts/migrate_e7_group_cash.py --report</code>{" "}
            lalu <code className="rounded bg-white/60 px-1">--apply</code>. Baris yang tidak
            bisa dibuktikan pemiliknya otomatis menjadi kasus di <b>Pusat Kasus Keuangan</b>.
          </span>
        </div>
      )}

      {/* Kartu saldo = saringan jenis kas (klik lagi = semua). Kas Kasir hanya bila PT memakainya (C1). */}
      <MetricRow testId="cash-kpi" items={[
        kartu("kas_besar", "Kas Besar / Bank", summary.kas_besar, "cash-besar-card"),
        kartu("kas_kecil", "Kas Kecil", summary.kas_kecil, "cash-kecil-card"),
        pakaiKasir && kartu("kas_kasir", "Kas Kasir", summary.kas_kasir, "cash-kasir-card"),
      ]} />
      {/* Fase 3 · P4 (D-13 B) — kas kecil per PT hanya bila ADA lebih dari satu PT di datanya (selain itu angka ganda). */}
      {showPerEntity && (
        <p className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-fs-13 text-kn-text-2" data-testid="cash-per-entity-card">
          <span className="font-semibold">Kas kecil per PT</span>
          {Object.entries(summary.kas_kecil_per_entity).map(([eid, v]) => (
            <span key={eid}>{entityName(eid)} <b className="tabular-nums text-kn-text">{formatCurrency(v.balance)}</b></span>))}
        </p>
      )}

      {/* Kas & Bank 2 (Tugas 4) — pengajuan kas keluar manual di atas batas yang menunggu orang kedua (tidak digambar
          bila kosong). Setujui menerbitkan kas → ringkasan & daftar dimuat ulang. */}
      <CashOutPendingSection currentUser={currentUser} selectedEntity={selectedEntity} entityName={entityName}
        refreshKey={pengajuanKey} sorot={sorotPengajuan} onDecided={reloadAll} />

      {/* Create form */}
      {/* FASE P4 — pencatatan kas menjadi POP-UP (dulu menyelip di antara ringkasan
          saldo dan daftar transaksi). Logika form tidak diubah. */}
      <FormModal
        open={showForm && canCreate}
        onClose={() => setShowForm(false)}
        title="Catat Transaksi Kas"
        subtitle={bisaCatatKasir ? "Kas kecil, kas kasir (tunai) atau kas besar/bank — masuk & keluar"
          : "Kas kecil (tunai) atau kas besar/bank — masuk & keluar"}
        icon={Wallet}
        size="md"
        testId="cash-form"
        onSubmit={handleSubmit}
        submitLabel={pengajuan.butuh ? "Ajukan" : "Catat Transaksi"}
        submitTestId="submit-cash-button"
        cancelTestId="cancel-cash-button"
        busy={saving}
        error={error}
        submitDisabled={cashAccountBlocked(accState, form.account_id)}
      >
        <div className="space-y-3">
            {/* PK-16 — menggantikan isian "Entitas": catatan masuk ke buku PT di kepala aplikasi. */}
            <EntityScopeBanner variant="form" testId="cash-form-scope" className="" />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Jenis Kas">
                <KNSelect data-testid="cash-type-select" value={form.cash_type} onValueChange={(v) => setForm({ ...form, cash_type: v })} className="field"
                  options={JENIS_FORM} />
              </Field>
              <Field label="Arah">
                <KNSelect data-testid="cash-direction-select" value={form.direction} onValueChange={(v) => setForm({ ...form, direction: v, category: kategoriSahUntukArah(form.category, v) })} className="field"
                  options={[{ value: "out", label: "Keluar (pengeluaran)" }, { value: "in", label: "Masuk (penerimaan)" }]} />
              </Field>
              <Field label="Nominal (Rp)" req>
                <MoneyInput testId="cash-amount-input" value={form.amount} onChange={(v) => setForm({ ...form, amount: v })} className="field" placeholder="0" />
              </Field>
              <Field label="Kategori">
                <KNSelect data-testid="cash-category-select" value={form.category} onValueChange={(v) => setForm({ ...form, category: v })} className="field" options={kategoriUntukArah(form.direction)} searchable={false} />
              </Field>
            </div>
            <CashAccountField entityId={selectedEntity} cashType={form.cash_type} value={form.account_id}
              onChange={(v) => setForm((f) => ({ ...f, account_id: v }))} onState={setAccState} testId="cash-account" />
            {cashAccountBlocked(accState, form.account_id) && accState !== "kosong" && (
              <p className="text-fs-12 text-kn-text-2" data-testid="cash-account-reason">{cashAccountBlockReason(accState)}</p>
            )}
            {pengajuan.butuh && (
              // Kas & Bank 2 (C6) — kas keluar di atas batas PT menjadi pengajuan (aturan sama dengan server).
              <p className="notice-bar warning text-fs-12" data-testid="cash-approval-note">{pengajuan.catatan}</p>
            )}
            {catatanBiaya && (
              // G5-B (F8) — biaya di atas batas PT dicatat sebagai tagihan biaya (server menolak kas manual berakun beban).
              <p className="notice-bar warning text-fs-12" data-testid="cash-expense-limit-note">{catatanBiaya}</p>
            )}
            <Field label="Deskripsi">
              <input data-testid="cash-description-input" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="field" placeholder="Keterangan transaksi..." />
            </Field>
            {/* Kas & Bank 1 (Tugas 5/6) — pindah uang antar rekening sendiri tidak dicatat sebagai kas manual. */}
            {canOpen("fund-transfers") ? (
              <p className="text-fs-12 text-kn-text-2" data-testid="cash-fund-transfer-link">
                Setor tunai, isi kas kecil, atau pindah antar rekening?{" "}
                <button type="button" className="link-button" onClick={() => { setShowForm(false); go("fund-transfers"); }}>
                  Pakai Pindah Dana</button>
                {" "}— biaya transfernya diisi di sana. Biaya administrasi bank dicatat dari Rekonsiliasi Bank (Catat biaya bank).
              </p>
            ) : (
              <p className="text-fs-12 text-kn-text-2" data-testid="cash-fund-transfer-hint">
                Setor tunai, isi kas kecil, dan pindah antar rekening dicatat lewat Kas &amp; Bank › Pindah Dana, bukan kas manual.
              </p>
            )}
            {/* MN-T3 — kas keluar untuk tagihan pemasok lewat satu form Bayar pemasok (hutang ikut berkurang). */}
            {form.direction === "out" && canOpen("vendor-bills") && (
              <p className="text-fs-12 text-kn-text-2" data-testid="cash-pay-supplier-link">
                Membayar tagihan pemasok?{" "}
                <button type="button" className="link-button" onClick={() => { setShowForm(false); go("vendor-bills"); }}>
                  Pakai form Bayar pemasok</button>
              </p>
            )}
            {form.direction === "out" && showForm && canBudget && (
              <BudgetPreview entityId={selectedEntity} source="cash_out" category={form.category}
                amount={form.amount} date={form.txn_date || ""} testId="cash-budget-preview" />
            )}
        </div>
      </FormModal>

      <ListToolbar testId="cash-txn-toolbar" count={paged.total ? `${paged.total} transaksi` : ""} actions={(<>
        <IconButton icon={RefreshCw} label="Muat ulang" testId="cash-refresh" onClick={reloadAll} />
        {canCreate && (
          <EntityGatedButton selectedEntity={selectedEntity} what="mencatat transaksi kas" data-testid="create-cash-button"
            onClick={() => { setShowForm(!showForm); setForm({ ...EMPTY_FORM }); }} className="primary-button">
            <Plus size={14} /> Transaksi
          </EntityGatedButton>
        )}
      </>)}>
        <SearchInput testId="cash-txn-search" placeholder="Cari nomor, keterangan, atau kategori" value={search}
          onChange={(v) => { setSearch(v); if (!v) setSorot(""); }} />
        <FilterSelect testId="cash-filter" ariaLabel="Jenis kas" value={filter} onChange={(v) => setFilter(v || "all")}
          options={TAB_JENIS.map((t) => ({ key: t.k, label: t.l, count: cashCount(t.k) }))} />
        {filter === "kas_kecil" && canOpen("cash-advances") && (
          <Button jenis="teks" testId="cash-link-petty" onClick={() => go("cash-advances")}>Pengajuan & LPJ Kas Kecil</Button>)}
      </ListToolbar>

      {/* PK-42 — berhalaman & cari di server; satu baris per transaksi, sisanya di jendela rincian. */}
      <div data-testid="cash-list">
        <ResponsiveTable testId="cash-table" rows={txns} rowTestId={(t) => `cash-row-${t.id}`} what="transaksi kas" cardFields={2}
          loading={paged.loading && txns.length === 0} error={paged.error || null} onRetry={paged.refresh} onRowClick={setRinci}
          activeKey={rinci?.id} rowClassName={(t) => (t.id === sorot ? "row-focus" : "")}
          filtered={!!search.trim() || filter !== "all"} onReset={() => { setSearch(""); setSorot(""); setFilter("all"); }}
          empty={search.trim() ? `Tidak ada transaksi kas yang cocok dengan “${search.trim()}”.` : filter !== "all" ? "Tidak ada transaksi di jenis kas ini."
            : canCreate ? "Belum ada transaksi kas. Catat lewat tombol Transaksi." : "Belum ada transaksi kas."}
          columns={[
            { key: "number", header: "Nomor", priority: 3, render: (t) => (
              <span className="font-semibold">{t.number}{t.status === "void" ? " (batal)" : ""}</span>), mobile: "field" },
            { key: "txn_date", header: "Tanggal", mobile: "subtitle", render: (t) => <span data-testid={`cash-row-date-${t.id}`}>{formatDate(t.txn_date)}</span> },
            { key: "description", header: "Keterangan", mobile: "title", lebar: 210 },
            { key: "category", header: "Kategori", priority: 2, lebar: 120, render: (t) => categoryLabel(t.category) },
            { key: "sumber", header: "Sumber", priority: 1, lebar: 120, render: sourceCell },
            { key: "account_name", header: "Rekening", priority: 1, lebar: 150, render: (t) => t.account_name || judulJenisKas(t.cash_type) },
            !scoped && { key: "entity_id", header: "PT", priority: 2, render: (t) => entityName(t.entity_id) },
            { key: "direction", header: "Arah", mobile: "badge", render: (t) => <ArahKas t={t} /> },
            { key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount",
              render: (t) => <Angka v={t.amount} nada={t.direction === "in" ? "beres" : ""} tebal /> },
          ]}
          footer={!paged.error && paged.total > 0 ? (
            <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
              loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="cash-pager" label="transaksi"
              exportConfig={{ columns: CASH_CSV_COLUMNS, rows: txns, fetchAll: paged.fetchAll, filename: "transaksi-kas" }}
              exportSpec={{ dataset: "cash_transactions", label: "transaksi-kas", search,
                filters: [["cash_type", "eq", filter !== "all" ? filter : ""], ["status", "ne", "void"]],
                sort: [{ key: "txn_date", dir: "desc" }] }} />) : null} />
      </div>

      {rinci && (
        <DetailPopup open onClose={() => setRinci(null)} title={rinci.number || "Transaksi kas"} testId="cash-detail"
          subtitle={`${formatDate(rinci.txn_date)} · ${entityName(rinci.entity_id)}`} badges={<ArahKas t={rinci} />}
          footer={(<>
            {canJournal && rinci.journal_entry_id && (
              <Button testId={`cash-journal-${rinci.id}`} onClick={() => { setRinci(null); openJournal(rinci.journal_entry_id); }}>Jurnal</Button>)}
            {lihatBukti && (rinci.status !== "void" || rinci.bukti_kas_id) && (
              <Button testId={`cash-bukti-${rinci.id}`} onClick={() => { setRinci(null); setBuktiKas(rinci.id); }}>
                {rinci.bukti_kas_number ? `Bukti kas ${rinci.bukti_kas_number}` : "Bukti kas"}</Button>)}
            {canVoid && rinci.status !== "void" && !derivedFrom(rinci) && (
              <Button jenis="bahaya" testId={`void-cash-${rinci.id}`} disabled={voidingId === rinci.id} onClick={() => handleVoid(rinci)}>Anulir</Button>)}
          </>)}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Butir label="Nominal"><b className="tabular-nums">{formatCurrency(rinci.amount)}</b> {rinci.direction === "in" ? "masuk" : "keluar"}</Butir>
            <Butir label="Rekening">{rinci.account_name || "Tidak tertaut ke rekening"} · {judulJenisKas(rinci.cash_type)}</Butir>
            <Butir label="Kategori">{categoryLabel(rinci.category)}</Butir>
            <Butir label="Sumber">{derivedFrom(rinci) || rinci.cash_out_request_number || "Dicatat manual"}</Butir>
            <Butir label="Keterangan" lebar>{rinci.description || "–"}</Butir>
          </div>
          {canVoid && rinci.status !== "void" && derivedFrom(rinci) && (
            // Alasan tertulis (bukan tombol mati): kas turunan dianulir lewat dokumen asalnya.
            <p className="mt-4 text-fs-13 text-kn-text-2" data-testid={`void-cash-note-${rinci.id}`}>Anulir lewat {derivedFrom(rinci)}</p>
          )}
        </DetailPopup>
      )}

      {lihatBukti && (
        <BuktiKasView currentUser={currentUser} selectedEntity={selectedEntity} entities={entities} refreshKey={buktiKey}
          onChanged={() => paged.refresh()} />
      )}
      {buktiKas && (
        <BuktiKasModal cashId={buktiKas} currentUser={currentUser} entities={entities}
          onClose={() => setBuktiKas("")} onChanged={() => { paged.refresh(); setBuktiKey((n) => n + 1); }} />
      )}

      {journal && (
        <JournalDetailModal je={journal} sourceMeta={(c) => ({ label: sourceLabel(c), tone: "bg-kn-neutral-soft text-kn-text-2" })}
          entities={entities} selectedEntity={selectedEntity} onClose={() => setJournal(null)} currentUser={currentUser} />
      )}
    </div>
  );
}

/** Uang masuk / keluar: ikon + teks + warna. Transaksi batal ditulis batal. */
function ArahKas({ t }) {
  if (t.status === "void") return <StatusBadge status="void" label="Batal" tone="neutral" icon="ban" />;
  return t.direction === "in" ? <StatusBadge status="in" label="Masuk" tone="success" icon="circle" />
    : <StatusBadge status="out" label="Keluar" tone="neutral" icon="circle" />;
}

const Butir = ({ label, children, lebar = false }) => (
  <div className={lebar ? "sm:col-span-2" : ""}><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14">{children}</div></div>);

function Field({ label, req, children }) {
  return (
    <div>
      <label className="field-label">
        {label} {req && <span className="req">*</span>}
      </label>
      {children}
    </div>
  );
}
