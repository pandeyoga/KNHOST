/**
 * FinanceDesk — Keuangan › Beranda Keuangan › **Perlu Tindakan** (MN-T2; dulu "Meja Finance" FASE E-8 apa adanya).
 *
 * SATU daftar berkelompok. Tiap kelompok tampil hanya bila pengguna memegang izin modul sumbernya (`PERLU_TINDAKAN`)
 * DAN kelompok itu berisi; tiap baris punya satu tombol. Aksi di tempat (`IN_PLACE`): terbitkan Faktur Pajak, terima
 * pembayaran lewat satu form `ReceivePaymentModal` (MN-T3), dan "Bayar" hutang jatuh tempo yang membuka kartu pemasok
 * (tagihannya dibayar dari sana dengan satu form `PaySupplierModal`). Aksi lain membuka pop-up rincian baris dulu.
 * MN-T3 — nama pelanggan baris "Uang masuk perlu dicatat" membuka kartu pelanggan. Sumber angka:
 *  · antrean meja `GET /api/finance/desk` (G2-C2: pintu = salah satu izin antreannya; antrean disaring server dan
 *    membawa `izin`-nya) — uang masuk, selisih bayar, faktur pajak, nota kredit, hutang jatuh tempo ≤ `notif.ap_due_soon_days`, denda,
 *    piutang lewat jatuh tempo, sample berbayar, retur;
 *  · papan hutang `GET /api/home/finance` (`contra_bon.view` / `vendor_bill.view`, PK-17) — kontrabon menunggu
 *    verifikasi/ACC/sengketa, tagihan pemasok menunggu ACC (`approval_backlog_service`, INV-HOME-01);
 *  · `GET /api/finance/posting-failures` (`accounting.view`) — posting gagal (lencana yang sama di menu Tutup Buku).
 * Keadaan: memuat · galat per sumber (kotak merah + Coba lagi; TIDAK pernah berbunyi "tidak ada yang perlu ditindak")
 * · kosong "Tidak ada yang perlu ditindak hari ini." hanya bila semua sumber terbaca dan semua kelompok kosong.
 * LB-T8 — kelompok "Uang masuk" juga memuat antrean `lapor_bayar` (laporan bayar sales; hanya pemegang `payment_report.decide`):
 * "Putuskan" membuka pop-up berisi bukti + pratinjau pesanan, Terima/Tolak di tempat (`PayReportQueuePanel`).
 * Uang muka pesanan belum dikirim (dulu antrean pantau di meja ini) = kolom di Piutang › Titipan & Saldo Kredit.
 * F1 (kwitansi otomatis dari mutasi, §5.4) — kelompok yang sama memuat antrean `mutasi_berkode` (mutasi berkode bayar yang
 * tidak cocok sempurna; hanya pemegang `cash.create` DAN `ar_receipt.create`): "Catat kwitansi" di tempat membuka form
 * Terima pembayaran terisi dari mutasi (`bankLineId` → satu permintaan atomik); klik baris → pop-up `BankLineQueuePanel`
 * (alasan, pratinjau pesanan, Terima/Tolak laporan bayar menunggu pesanan itu bersama mutasi); satu tombol kaki
 * "Buka Rekonsiliasi" → Rekonsiliasi Bank. Kartu yang menyebut kwitansi terbuka (`receipt_id`) tanpa "Catat kwitansi".
 * Kas & Bank 3 (Tugas 4b, §5.3) — kelompok "Opname kas jatuh tempo" (antrean `opname_kas_jatuh_tempo`; rekening tunai yang
 * sudah waktunya dihitung fisik; hanya pemegang `cash.create` = penghitung): "Opname" membuka form Hitung DI TEMPAT terisi
 * rekening baris itu (`CashCountForm`, hasil hitung tampil di pop-up yang sama); "Buka layar penuh" → Opname Kas tersaring
 * ke rekening itu.
 * Kas & Bank 4 (Tugas 4a, §5.2) — kelompok "LPJ uang muka lewat tenggat" (antrean `lpj_uang_muka_lewat_tenggat`; PD cair
 * yang LPJ-nya belum diajukan sampai tenggat; pemegang `cash_advance.view` = yang bisa membuka PD): baris → pop-up fakta
 * (pemegang, PT, nominal, hari lewat) dengan satu tombol "Buka PD di Kas Kecil" (rincian PD, `ROW_TARGET.cash_advance`).
 *
 * Meja gelombang 1 (spek 2026-11-25 §5.1) — kerangka `DeskFrame` (judul halaman + ikon ?, muat ulang global, pemulihan
 * gulir). Meja ini SUDAH tab hub Beranda Keuangan, jadi tidak menggambar tab Antrean/Pantau sendiri (R4: tanpa tab
 * tingkat ketiga): Pantau (kartu retur internal + Pelacak SO) adalah tab hub saudara `finance-desk-pantau` yang
 * merender komponen ini dengan `tab="pantau"`. Tab itu tampil dengan syarat izin yang sama dengan tab meja
 * (`access_modules.VIEW_ACTION_REQUIREMENTS`: pintu meja, G2-C2); di sana hanya antrean meja (untuk daftar
 * "Bukan wewenang" di ikon ?) yang dimuat, bukan papan hutang & posting gagal.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { compareFilledQueues } from "../sales_admin/deskQueueOrder";   // perapian Meja Finance 14 Nov: urutan kelompok
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import EmptyState from "../../components/EmptyState";
import OpeningCostBanner from "../../components/OpeningCostBanner";
import useIsMobile from "../../hooks/useIsMobile";
import { apiErrorText } from "../../utils/apiError";
import { isMasked, NOMINAL_MASK, sumMoney } from "../../utils/formatters";
import { can, viewActionNeed } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { toast } from "@/hooks/use-toast";
import { boardRowLink } from "../../config/waitingBoards";
import DeskQueueCard, { DeskQueueCardSkeleton, inPlaceOf } from "../sales_admin/DeskQueueCard";
import SoTrackerCard from "../sales_admin/SoTrackerCard";
import ReturnDeskSummaryCard, { returnSummaryHasContent, useReturnDeskSummary } from "../home/ReturnDeskSummaryCard";
import DeskRowDetail from "../desks/DeskRowDetail";
import DeskFrame, { DESK_GRID_CLASS } from "../desks/DeskFrame";
import { markDeskReturn } from "../desks/deskSession";
import { dedupeFinanceGroups } from "../desks/deskDedupe";
import { financeDesk, issueTaxInvoice, rowLink, soTrackerLink } from "../sales_admin/workDeskApi";
import KeuanganHariIni, { KelompokHp } from "./KeuanganHariIni";
import ReceivePaymentModal from "./payments/ReceivePaymentModal";
import TaxIssueDialog from "./TaxIssueDialog";
import PaymentVarianceDecideDialog from "./payments/PaymentVarianceDecideDialog";
import useIssuePenalty from "./payments/penaltyIssue";
import SamplePaymentApproveDialog from "../samples/SamplePaymentApproveDialog";
import { markReminded } from "../crm/collectionMark";
import { tandaiOngkirDitagih } from "./ongkirDitagih";
import { CustomerCardLink } from "./cards/partyCards";
import CashCountForm from "./cashcount/CashCountForm";   // Kas & Bank 3 (Tugas 4b) — opname kas jatuh tempo, di tempat
import { labelJenisKas } from "./jenisKas";   // Kas & Bank 3 — label jenis kas di petunjuk jarak opname

export const TEKS_KOSONG = "Tidak ada yang perlu ditindak hari ini.";
const TEKS_TANPA_AKSES = "Anda belum punya akses ke antrean keuangan. Minta Admin menambahkan akses yang sesuai.";
const POSTING_ROWS = 20;

/**
 * Kelompok Perlu Tindakan, urut tampil. `izin` = salah satu cukup (modul sumber datanya / layar penanganannya);
 * `queues` = id antrean `/finance/desk`; `boards` = kunci papan `/home/finance`; `posting` = daftar posting gagal.
 */
export const PERLU_TINDAKAN = [
  { key: "uang_masuk", label: "Uang masuk perlu dicatat", izin: [["ar_receipt", "create"], ["payment_report", "decide"]],
    queues: ["uang_masuk", "bayar_sebelum_kirim", "lapor_bayar", "mutasi_berkode"],   // yang belum dibayar dipisah: `pisahMenungguBayar`
    // LB-T8 — antrean yang butuh izin sendiri di dalam kelompok: laporan bayar hanya untuk pemutusnya (server pun hanya mengirimnya ke mereka).
    // F1 — mutasi berkode: SEMUA izin dalam daftar (kas + kwitansi), sama dengan server (`work_desk_service` 2d).
    queueIzin: { uang_masuk: ["ar_receipt", "create"], bayar_sebelum_kirim: ["ar_receipt", "create"], lapor_bayar: ["payment_report", "decide"],
      mutasi_berkode: [["cash", "create"], ["ar_receipt", "create"]] },
    hint: "Uang yang sudah dibayar pelanggan dan tinggal dicatat: laporan bayar dari sales, mutasi bank berkode bayar yang belum bisa menjadi kwitansi otomatis, dan penjualan tunai yang barangnya sudah keluar." },
  // C5 — pesanan yang pelanggannya menunggak sesudah dibuat; barisnya membuka pesanannya, izinnya diberikan di sana atau di Meja Kredit.
  { key: "ditahan_kredit", label: "Barang ditahan: pelanggan menunggak", izin: [["credit_override", "approve"]], queues: ["ditahan_kredit"],
    hint: "Pelanggannya punya tagihan telat sesudah pesanan dibuat. Catat pembayarannya, atau buka pesanannya lalu Beri izin kredit dengan alasan; barangnya jalan lagi sendiri." },
  { key: "selisih_bayar", label: "Selisih bayar perlu diputus", izin: [["payment_variance", "decide"]],
    queues: ["selisih_bayar"], hint: "Lebih/kurang bayar yang belum diputus. Di luar batas kewenangan → manajer." },
  { key: "faktur_pajak", label: "Faktur pajak perlu terbit", izin: [["tax_invoice", "create"]],
    queues: ["siap_faktur_pajak"], hint: "Pesanan ber-PPN yang belum punya faktur pajak keluaran aktif." },
  { key: "nota_kredit", label: "Nota kredit perlu ditinjau", izin: [["finance_amendment", "review_credit_note"]],
    queues: ["nota_batal_item"], hint: "Nota kredit batal item pesanan khusus menunggu tinjauan: koreksi nilai, terbitkan, atau batalkan." },
  { key: "hutang_jatuh_tempo", label: "Hutang jatuh tempo", izin: [["vendor_bill", "view"]],
    queues: ["hutang_jatuh_tempo"], boards: ["vendor_bill"],
    hint: "Pesanan pembelian dan tagihan pemasok belum lunas yang lewat atau segera jatuh tempo (jumlah harinya di Pengaturan), dan tagihan pemasok menunggu ACC." },
  // G4-C T9 — tagihan biaya pemasok non-produk di atas batas satu orang (antrean server `tagihan_biaya`).
  { key: "tagihan_biaya", label: "Tagihan biaya menunggu", izin: [["expense_bill", "approve"]], queues: ["tagihan_biaya"],
    hint: "Tagihan biaya pemasok non-produk di atas batas satu orang, menunggu diputus orang kedua (bukan pengajunya)." },
  { key: "kontrabon", label: "Kontrabon menunggu", izin: [["contra_bon", "view"]],
    boards: ["contra_bon_verify", "contra_bon_approve", "contra_bon_dispute"],
    hint: "Kontrabon menunggu verifikasi berkas, persetujuan, atau penyelesaian sengketa — pemasok belum bisa dibayar." },
  { key: "posting_gagal", label: "Posting gagal", izin: [["accounting", "view"]], posting: true, view: "posting-failures",
    hint: "Dokumen yang jurnalnya gagal tercatat; perbaiki penyebabnya lalu ulang di Tutup Buku › Posting Gagal." },
  { key: "denda", label: "Denda perlu diterbitkan", izin: [["penalty", "issue"]], queues: ["denda_draft"],
    hint: "Nota denda hasil hitungan sistem; pembebasan → manajer." },
  { key: "piutang_lewat_tempo", label: "Piutang lewat jatuh tempo", izin: [["accounting", "view"], ["penalty", "issue"]],
    queues: ["jatuh_tempo"], hint: "Tagihan pelanggan yang sudah melewati tanggal jatuh tempo." },
  { key: "sample_bayar", label: "Sample berbayar menunggu ACC bayar", izin: [["sample_order", "approve_payment"]],
    queues: ["sample_acc_bayar"], hint: "Pastikan pembayaran atau kesepakatan bayar ada, lalu setujui." },
  { key: "retur_nilai", label: "Retur selesai QC — putuskan nilai", izin: [["sales_return", "decide_compensation"]],
    queues: ["retur_putus_nilai"], hint: "Barang retur sudah diperiksa QC: putuskan kompensasi atau lanjutkan penyelesaian." },
  { key: "retur_harga", label: "Retur beli menunggu harga", izin: [["purchase_return", "update"]],
    queues: ["retur_harga"], hint: "Barangnya sudah diretur gudang, tetapi harga belinya tidak ada di PO mana pun. Isi harganya supaya bisa disetujui." },
  // RQC-T12 — tiga antrean Finance retur alur dua tahap (`return_qc2_desk`; label & petunjuk = teks server); baris membuka retur (klaim: retur asalnya).
  { key: "retur_qc2_uang", label: "Retur disetujui — proses uang pelanggan", izin: [["sales_return", "post"]], queues: ["retur_qc2_proses_uang"],
    hint: "Retur sudah diputus boleh. Proses uang pelanggan per roll (pengembalian dana, saldo pelanggan, tukar, diskon); barang boleh diperiksa QC Rancamalang lebih dulu, tetapi nasibnya menunggu uang diproses." },
  { key: "retur_ongkir", label: "Ongkir retur perlu ditagih", izin: [["sales_return", "post"]], queues: ["retur_ongkir_tagih"],
    hint: "Ongkir kiriman retur yang ditanggung pelanggan tidak bisa dipotong dari pengembaliannya. Buat nota debit ke pelanggan, lalu tandai ditagih dengan nomor nota debitnya." },
  { key: "retur_klaim", label: "Draf klaim pemasok menunggu diperiksa", izin: [["sales_return", "post"]], queues: ["retur_klaim_periksa"],
    hint: "Hasil QC menunjuk cacat dari pemasok/makloon. Periksa nilai klaim per roll dan ongkir, lalu teruskan (buat retur beli atau tandai diteruskan manual) atau batalkan." },
  // Kas & Bank 3 (Tugas 4b) — penghitung = pemegang `cash.create` (pintu `POST /api/cash-counts`).
  { key: "opname_kas", label: "Opname kas jatuh tempo", izin: [["cash", "create"]], queues: ["opname_kas_jatuh_tempo"],
    valueLabel: "Saldo buku",   // nilai baris = saldo buku rekening (server `value_label`), bukan nominal dokumen
    // Tinjauan akhir Minor 2 — jarak opname TIDAK ditulis mati (`kas.opname_*_hari` bisa diubah, `02_STANDAR` §2): dibaca
    // dari baris server (`cash_type` + `jarak_hari` = pengaturan yang berlaku untuk PT rekening itu).
    hint: (rows) => petunjukOpname(rows) },
  // Kas & Bank 4 (Tugas 4a) — PD cair yang LPJ-nya lewat tenggat; pembacanya = pemegang izin lihat PD (layar tujuan).
  { key: "lpj_uang_muka", label: "LPJ uang muka lewat tenggat", izin: [["cash_advance", "view"]],
    queues: ["lpj_uang_muka_lewat_tenggat"], valueLabel: "Nominal",
    hint: "Uang muka karyawan yang sudah cair tetapi LPJ-nya belum diajukan sampai tenggat (Pengaturan › Bank & uang yang "
      + "nyangkut › Uang muka karyawan (PD) & LPJ). Ingatkan pemegangnya." },
];

/** Petunjuk kelompok "Opname kas jatuh tempo" dari baris server: jarak opname per jenis kas yang sedang jatuh tempo. */
export function petunjukOpname(rows) {
  const jarak = [];
  for (const r of rows || []) {
    const hari = Number(r?.jarak_hari);
    if (!r?.cash_type || !Number.isFinite(hari) || hari <= 0) continue;
    const teks = `${labelJenisKas(r.cash_type).toLowerCase()} tiap ${hari} hari`;
    if (!jarak.includes(teks)) jarak.push(teks);
  }
  return "Rekening tunai yang sudah waktunya dihitung fisik, sesuai jarak opname di Pengaturan › Bank & uang yang "
    + `nyangkut › Opname kas${jarak.length ? ` (${jarak.join(", ")})` : ""}. Selisih hitungan diputuskan orang kedua.`;
}

export const bolehKelompok = (perms, g) => g.izin.some(([r, a]) => can(perms, r, a));
/** Izin satu antrean di dalam kelompok: `[modul, aksi]`, atau daftar `[[modul, aksi], …]` yang SEMUANYA wajib dipegang. */
const bolehAntrean = (perms, izin) => (Array.isArray(izin[0]) ? izin.every(([r, a]) => can(perms, r, a)) : can(perms, ...izin));
/**
 * G2-C2 (12-IZ-01/02) — syarat antrean DARI SERVER (`izin` tiap antrean `/finance/desk`, tabel
 * `backend/services/desk_queue_access.py`): daftar alternatif, tiap alternatif = pasangan yang semuanya wajib. Server
 * sudah menyaring; layar membaca syarat yang sama, tidak menulis ulang. `izin` / `queueIzin` di `PERLU_TINDAKAN` tetap
 * dipakai untuk papan hutang & posting gagal, dan sebagai cadangan antrean tanpa `izin` (jawaban lama).
 */
export const bolehIzinServer = (perms, izin) => izin.length === 0
  || izin.some((alt) => Array.isArray(alt) && alt.every(([r, a]) => can(perms, r, a)));
/** Pintu meja (G2-C2, M43 b) = `view_actions["finance-desk"]` server: salah satu izin antrean. Cadangan bila konteks akses
 *  belum dimuat: pintu lama. */
export function bolehPintuMeja(perms) {
  const need = viewActionNeed("finance-desk");
  return need ? need.some(([r, a]) => can(perms, r, a)) : can(perms, "payment_variance", "decide");
}

const boardRows = (b) => (b?.rows || []).map((r) => ({
  ref_type: b.key, ref_id: r.id, number: r.number || "—", title: r.title || "—", subtitle: r.note || b.label || "",
  value: isMasked(r.amount) ? r.amount : Number(r.amount) || 0, age_days: Number(r.days_waiting) || 0, badge: "", action: "Buka", action_kind: "open",
  row_key: `${b.key}-${r.id}`, _link: boardRowLink(b, r),
}));

const postingRows = (items) => (items || []).map((it) => ({
  ref_type: it.kind, ref_id: it.id, number: it.number || "—", title: it.kind_label || "Dokumen",
  subtitle: it.error || "", value: Number(it.amount) || 0, age_days: 0, badge: "", action: "Buka", action_kind: "open",
  row_key: `${it.kind}-${it.id}`, _view: "posting-failures",
}));

/** Susun kelompok tampil dari tiga sumber + izin. Kelompok tanpa baris tidak dikembalikan. */
export function susunKelompok(perms, { desk, boards, posting }, canOpen = () => true) {
  const qmap = Object.fromEntries((desk?.queues || []).map((q) => [q.id, q]));
  const bmap = Object.fromEntries((boards?.waiting_boards || []).map((b) => [b.key, b]));
  const out = [];
  for (const g of PERLU_TINDAKAN) {
    const kelompokBoleh = bolehKelompok(perms, g);
    if (g.view && !canOpen(g.view)) continue;
    const rows = []; let count = 0; let oldest = 0;
    for (const id of g.queues || []) {
      const q = qmap[id];
      if (!q) continue;
      if (Array.isArray(q.izin)) {
        if (!bolehIzinServer(perms, q.izin)) continue;   // G2-C2 — syarat dari server
      } else {
        if (!kelompokBoleh) continue;
        if (g.queueIzin?.[id] && !bolehAntrean(perms, g.queueIzin[id])) continue;
      }
      rows.push(...(q.rows || []).map((r) => ({ ...r, _queue: id })));
      count += Number(q.count) || 0;
      oldest = Math.max(oldest, Number(q.oldest_age_days) || 0);
    }
    if (!kelompokBoleh && rows.length === 0 && count === 0) continue;
    for (const k of kelompokBoleh ? g.boards || [] : []) {
      const b = bmap[k];
      if (!b) continue;
      const br = boardRows(b);
      rows.push(...br);
      count += Number(b.count) || 0;
      oldest = Math.max(oldest, ...br.map((r) => r.age_days), 0);
    }
    if (kelompokBoleh && g.posting && posting) {
      rows.push(...postingRows(posting.items));
      count += Number(posting.total) || 0;
    }
    if (count <= 0 && rows.length === 0) continue;
    out.push({ id: g.key, label: g.label, hint: typeof g.hint === "function" ? g.hint(rows) : g.hint, count, shown: rows.length,
      // G1-E (IA-03) — ada nilai yang disembunyikan server → jumlahnya juga "••••", bukan jumlah sebagian.
      total_value: rows.some((r) => isMasked(r.value)) ? NOMINAL_MASK
        : Math.round(rows.reduce((s, r) => s + (Number(r.value) || 0), 0) * 100) / 100,
      value_kind: "money", value_label: g.valueLabel || "Nilai", oldest_age_days: oldest, action_label: "Buka", rows });
  }
  return out;
}

/** Baris yang uangnya SUDAH dibayar pelanggan: laporan bayar, mutasi bank berkode, dan tunai yang barangnya sudah keluar. */
const sudahDibayar = (r) => r._queue === "lapor_bayar" || r._queue === "mutasi_berkode" || Boolean(r.tunai_belum_dicatat);

/**
 * G7-L4 — kartu "Uang masuk" hanya berisi yang sudah dibayar. Tagihan yang belum dibayar (belum jatuh tempo, CBD/DP yang
 * menahan kiriman) pindah ke kartu "Menunggu pembayaran pelanggan" dengan tombol yang sama. Dipanggil sesudah
 * `dedupeFinanceGroups` (yang lewat tempo sudah di kartu Piutang). Baris yang tidak ikut terkirim server (antrean lebih
 * panjang dari batasnya) dihitung di kartu yang belum dibayar.
 */
export function pisahMenungguBayar(groups) {
  const masuk = groups.find((g) => g.id === "uang_masuk");
  const belum = (masuk?.rows || []).filter((r) => !sudahDibayar(r));
  if (!belum.length) return groups;
  const sudah = masuk.rows.filter(sudahDibayar);
  const kartu = (dasar, rows, count) => ({ ...dasar, rows, count, shown: rows.length,
    total_value: sumMoney(rows.map((r) => r.value)),   // ada yang tersamar → jumlahnya ikut tersamar
    oldest_age_days: Math.max(0, ...rows.map((r) => Number(r.age_days) || 0)) });
  const baru = kartu({ ...masuk, id: "belum_dibayar", label: "Menunggu pembayaran pelanggan",
    hint: "Tagihan yang belum dibayar, termasuk pesanan yang kirimannya tertahan sampai dibayar (CBD/DP). Tekan Terima "
      + "pembayaran begitu uangnya masuk." }, belum, Math.max(belum.length, (Number(masuk.count) || 0) - sudah.length));
  return groups.flatMap((g) => (g !== masuk ? [g] : sudah.length ? [kartu(masuk, sudah, sudah.length), baru] : [baru]));
}

/** Nama pihak ditulis utuh (dua baris bila panjang), tidak dipotong di tengah. */
const namaUtuh = (r) => (r._titleNode || typeof r.title !== "string" ? r
  : { ...r, _titleNode: <span className="-mt-0.5 line-clamp-2 whitespace-normal text-fs-14 leading-tight sm:text-fs-12 sm:leading-[14px]">{r.title}</span> });

const DESK_KEY = "finance";
const P = "fin-desk";
const IN_PLACE = inPlaceOf(["issue_tax", "receipt", "receipt_from_line", "supplier_card", "decide_variance", "issue_penalty",
  "approve_payment", "mark_reminded", "hitung_opname", "ongkir_ditagih"]);
/** Tombol barisnya langsung dikerjakan, tanpa rincian di antaranya. C5 — "Buka pesanan" pada barang yang ditahan membuka pesanannya. */
const LANGSUNG = (row) => IN_PLACE(row) || row?._queue === "ditahan_kredit";
const HELP = (
  <>
    Pekerjaan uang yang menunggu Anda, dikelompokkan per jenis. Kelompok hanya tampil bila Anda berhak atas modulnya
    dan ada isinya; tiap baris membuka layar penanganannya.
  </>
);

export default function FinanceDesk({ currentUser, selectedEntity = "all", onOpenDocument, tab = "antrean" }) {
  const perms = currentUser?.permissions || {};
  const { go, canOpen, openSupplierCard, cardsEnabled, previewsEnabled } = useAppNav();
  const pantauTab = tab === "pantau";
  // Tab Pantau hanya memuat antrean meja (untuk ikon ?); kartu retur internal & Pelacak SO memuat datanya sendiri.
  const pakaiDesk = bolehPintuMeja(perms);   // G2-C2 — pintu yang sama dengan router & menu (M43 b)
  const pakaiPapan = !pantauTab && (can(perms, "contra_bon", "view") || can(perms, "vendor_bill", "view"));
  const pakaiPosting = !pantauTab && can(perms, "accounting", "view") && canOpen("posting-failures");
  const [src, setSrc] = useState({ desk: null, boards: null, posting: null });
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(true);
  const [refreshingId, setRefreshingId] = useState("");
  const [tick, setTick] = useState(0);
  const [busyRef, setBusyRef] = useState("");   // baris yang aksinya langsung jalan (terbit denda, catat ditagih)
  const { issue: terbitkanDenda } = useIssuePenalty();
  const [variRow, setVariRow] = useState(null);     // { row, qid } — putuskan selisih bayar di pop-up bersama
  const hp = useIsMobile(640) && !pantauTab;
  const [hpBuka, setHpBuka] = useState("");       // kelompok yang dibuka dari "Keuangan hari ini"
  const [hpBaris, setHpBaris] = useState(null);   // pembayaran masuk yang dibuka rinciannya
  const pakaiSetoran = hp && can(perms, "cash_holding", "view");
  const [sampleRow, setSampleRow] = useState(null); // pesanan sample untuk dialog setujui bayar
  const [payRow, setPayRow] = useState(null);
  const [issueRow, setIssueRow] = useState(null);   // { row, qid } — pop-up pratinjau terbit faktur pajak
  const [opnameRow, setOpnameRow] = useState(null); // { accountId, qid } — form Hitung opname kas (Kas & Bank 3)

  // `quiet` — muat ulang sesudah aksi: halaman tidak dikosongkan, hanya kartu terkait bertanda (`refreshingId`).
  const load = useCallback(async ({ quiet = false } = {}) => {
    if (!quiet) setLoading(true);
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    const tugas = {
      desk: pakaiDesk ? financeDesk(params) : null,
      boards: pakaiPapan ? axios.get(`${API}/home/finance`, { params }).then((r) => r.data) : null,
      posting: pakaiPosting ? axios.get(`${API}/finance/posting-failures`, { params: { page: 1, page_size: POSTING_ROWS } })
        .then((r) => r.data) : null,
      // HP saja: setoran tunai sales yang menunggu diterima (di komputer ada di Kas & Bank › Titipan Sales).
      setoran: pakaiSetoran ? axios.get(`${API}/cash-deposits`, { params: { ...params, status: "diajukan", page: 1, page_size: 50 } })
        .then((r) => r.data) : null,
    };
    const hasil = await Promise.all(Object.entries(tugas).map(async ([k, p]) => {
      if (!p) return [k, null, ""];
      try { return [k, await p, ""]; } catch (e) {
        // PK-17 — 403 = peran ini memang tidak berhak atas sumber itu: kelompoknya tidak digambar, bukan galat.
        if (e?.response?.status === 403) return [k, null, ""];
        return [k, null, apiErrorText(e, "gagal dimuat")];
      }
    }));
    setSrc(Object.fromEntries(hasil.map(([k, d]) => [k, d])));
    setErrors(Object.fromEntries(hasil.filter(([, , e]) => e).map(([k, , e]) => [k, e])));
    if (!quiet) setLoading(false);
  }, [selectedEntity, pakaiDesk, pakaiPapan, pakaiPosting, pakaiSetoran]);
  useEffect(() => { load(); }, [load]);

  const groups = useMemo(() => pisahMenungguBayar(dedupeFinanceGroups(susunKelompok(perms, src, canOpen).map((g) => ({ ...g, rows: g.rows.map((r) => {
    if (r.action_kind === "receipt") {
      return { ...r, action: "Terima pembayaran", _titleNode: <span className="-mt-0.5 line-clamp-2 whitespace-normal text-fs-14 leading-tight sm:text-fs-12 sm:leading-[14px]">
        <CustomerCardLink id={r.ref_id} name={r.title} perms={perms} testId={`fin-desk-customer-${r.row_key || r.ref_id}`} /></span> };
    }
    // "Catat sudah ditagih" memakai izin yang sama dengan server (`order.update`); tanpa izin baris tetap pindah ke Aging.
    if (r._queue === "jatuh_tempo" && r.customer_id && !r.reminded && can(perms, "order", "update")) {
      return { ...r, action: "Catat sudah ditagih", action_kind: "mark_reminded" };
    }
    if (r._queue === "hutang_jatuh_tempo" && r.ref_type === "vendor_bill" && r.action === "Bayar" && r.supplier_id && cardsEnabled && can(perms, "supplier", "view")) {
      return { ...r, action: "Bayar", action_kind: "supplier_card" };
    }
    // F1 — satu tombol ke Rekonsiliasi Bank di kaki pop-up ("Buka layar penuh" bernama tujuannya). Kartu yang menyebut
    // kwitansi terbuka (`receipt_id`: calon kwitansi di rekening lain/berselisih pecahan, lunas oleh kwitansi terbuka,
    // mutasi serupa sudah dicatat) tidak menawarkan "Catat kwitansi" — uangnya mungkin sama; baris hanya dibuka (Lihat).
    if (r._queue === "mutasi_berkode") {
      return r.receipt_id ? { ...r, _openFullLabel: "Buka Rekonsiliasi", action: "Lihat", action_kind: "view" }
        : { ...r, _openFullLabel: "Buka Rekonsiliasi" };
    }
    // Kas & Bank 3 — "Opname" = form Hitung di tempat (kelompok sudah disaring `cash.create`); layar penuh = riwayat opname.
    if (r._queue === "retur_ongkir_tagih" && (r.ongkir_entries || []).length) {   // PP-15 (PG-369) — barisnya selesai di tempat
      return { ...r, action: "Sudah ditagih", action_kind: "ongkir_ditagih" };
    }
    if (r._queue === "opname_kas_jatuh_tempo") {
      return { ...r, action: "Opname", action_kind: "hitung_opname", _openFullLabel: "Buka Opname Kas" };
    }
    // Kas & Bank 4 — "Buka" = pop-up fakta baris; satu tombol kaki ke rincian PD (tanpa tombol aksi kedua yang sama).
    if (r._queue === "lpj_uang_muka_lewat_tenggat") return { ...r, action_kind: "view", _openFullLabel: "Buka PD di Kas Kecil" };
    return r;
  }) }))))
    .map((g) => ({ ...g, rows: g.rows.map(namaUtuh) }))
    // Hapus ganda (§5.6) — sesudah penyaringan izin kelompok (`susunKelompok`): hanya antar kartu yang terlihat.
    // Perapian Meja Finance (14 Nov, cabang gifted-cori `01ce23b`): kelompok berisi diurutkan umur tertua → nilai →
    // jumlah; seri mengikuti urutan `PERLU_TINDAKAN`. Kelompok kosong memang tidak tampil (MN-T2), jadi lipatan
    // "antrean kosong" dari perapian itu tidak dipakai.
    .map((g, i) => ({ g, i })).sort((x, y) => compareFilledQueues(x.g, y.g) || x.i - y.i).map((x) => x.g),
  [perms, src, canOpen, cardsEnabled]);

  async function reloadQueue(queueId) {
    setRefreshingId(queueId || "");
    try { await load({ quiet: true }); } finally { setRefreshingId(""); }
  }
  function done(msg, queueId) {
    toast({ title: msg });
    reloadQueue(queueId);
  }

  function open(link) {
    markDeskReturn(DESK_KEY);
    onOpenDocument?.(link);
  }

  /** Layar tujuan `navigate(row)` (id view) — dasar "Buka layar penuh" hanya bila boleh dibuka (G2-C2, DP-03, M43 c). */
  function tujuanBaris(row) {
    if (row._view) return row._view;
    if (row._queue === "mutasi_berkode") return "bank-reconciliation";
    if (row._link) return row._link.view;
    return rowLink(row, row._queue, DESK_KEY).view;
  }
  const bolehBukaPenuh = (row) => !previewsEnabled || !tujuanBaris(row) || canOpen(tujuanBaris(row));

  /** Layar penanganan baris (aksi pindah layar & "Buka layar penuh"). */
  function navigate(row) {
    if (row._view) { markDeskReturn(DESK_KEY); go(row._view, { preset: { from: { view: "finance-desk" } } }); return; }
    // F1 — mutasi berkode: pilihan lain (titipkan, abaikan, cocokkan manual) di Rekonsiliasi Bank, rekening mutasi terpilih.
    if (row._queue === "mutasi_berkode") {
      markDeskReturn(DESK_KEY);
      go("bank-reconciliation", { preset: { bank_account_id: row.bank_account_id || "", from: { view: "finance-desk" } } });
      return;
    }
    if (row._link) { open(row._link); return; }
    open(rowLink(row, row._queue, DESK_KEY));
  }

  /** Aksi satu langkah (konfirmasi di dalam `fn`): sukses → toast + muat ulang kartu; galat → kotak galat meja. */
  async function aksiLangsung(row, qid, fn, pesan) {
    setErrors((x) => { const n = { ...x }; delete n.aksi; return n; });
    try {
      if (await fn(() => setBusyRef(row.ref_id))) done(pesan, qid);
    } catch (e) {
      setErrors((x) => ({ ...x, aksi: apiErrorText(e, "Aksi gagal.") }));
    } finally { setBusyRef(""); }
  }

  function handleAction(row, queue) {
    const qid = queue?.id || "";
    if (row.action_kind === "issue_tax") { setIssueRow({ row, qid }); return; }
    if (row.action_kind === "receipt") {
      setPayRow({ customer_id: row.ref_id, customer_name: row.title, order_id: row.order_id, qid });
      return;
    }
    if (row.action_kind === "receipt_from_line") {
      // F1 §5.4 — form terisi dari mutasi (nominal, tanggal, rekening, referensi, pesanan); tanpa pelanggan → langkah Pilih.
      setPayRow({ customer_id: row.customer_id || "", customer_name: row.customer_id ? row.title : "", order_id: row.order_id,
        bankLineId: row.line_id || row.ref_id, amount: row.value,
        preset: { accountId: row.bank_account_id || "", date: row.stmt_date || "", reason: row.alasan || "",
          reference: row.ref || (row.codes || [])[0] || "" }, qid });
      return;
    }
    if (row.action_kind === "supplier_card") { openSupplierCard(row.supplier_id); return; }
    if (row.action_kind === "hitung_opname") { setOpnameRow({ accountId: row.account_id || row.ref_id, qid }); return; }
    if (row.action_kind === "decide_variance") { setVariRow({ row, qid }); return; }
    if (row.action_kind === "approve_payment") {
      setSampleRow({ id: row.ref_id, number: row.number, title: row.title, sample_billing: row.sample_billing,
        grand_total: row.grand_total ?? row.value, paid_total: row.paid_total,
        sample_payment_status: row.sample_payment_status || (row.badge === "ACC ulang" ? "reapproval_required" : ""), qid });
      return;
    }
    if (row.action_kind === "issue_penalty") { aksiLangsung(row, qid, (sibuk) => terbitkanDenda({ id: row.ref_id, number: row.number,
      amount: row.value, customer_name: row.title, entity_id: row.entity_id }, sibuk), `Denda ${row.number} diterbitkan.`); return; }
    if (row.action_kind === "ongkir_ditagih") { aksiLangsung(row, qid, (sibuk) => tandaiOngkirDitagih(row, sibuk), `Ongkir retur ${row.number} ditandai sudah ditagih.`); return; }
    if (row.action_kind === "mark_reminded") { aksiLangsung(row, qid, async (sibuk) => {
      sibuk();
      await markReminded({ customer_id: row.customer_id, order_id: row.order_id || row.ref_id, order_number: row.number });
      return true;
    }, `${row.title} ditandai sudah diingatkan.`); return; }
    navigate(row);
  }

  const reloadAll = () => { load({ quiet: true }); setTick((t) => t + 1); };   // P1-E (K-3) — diam: kartu/pop-up yang terbuka tidak tertutup
  const SUMBER = { desk: "antrean uang masuk & pajak", boards: "antrean hutang pemasok", posting: "posting gagal",
    setoran: "setoran sales", aksi: "aksi" };
  const galat = Object.entries(errors);
  const adaSumber = pakaiDesk || pakaiPapan || pakaiPosting;

  // G7-L4 — HP: "Keuangan hari ini" (daftar pekerjaan); kelompok yang dibuka memakai kartu meja yang sama.
  const kartu = (g) => (
    <DeskQueueCard key={g.id} queue={g} busyRef={busyRef} loading={loading || refreshingId === g.id}
      testPrefix={P} rowTestPrefix={`${P}-${g.id}`} stateKey={`${DESK_KEY}:${g.id}`} inPlace={LANGSUNG} currentUser={currentUser}
      onAction={handleAction} onOpenFull={(row) => navigate(row)} canOpenFull={bolehBukaPenuh}
      onRowChanged={(row, queue) => reloadQueue(queue?.id)} />
  );
  const terbuka = hp && groups.find((g) => g.id === hpBuka);
  const isiHp = terbuka ? <KelompokHp onKembali={() => setHpBuka("")}>{kartu(terbuka)}</KelompokHp> : (
    <>
      <KeuanganHariIni groups={groups} setoran={src.setoran}
        kosong={galat.length ? "Sebagian daftar belum bisa dimuat." : adaSumber ? TEKS_KOSONG : TEKS_TANPA_AKSES}
        onBuka={(id) => { if (id === "setoran") { markDeskReturn(DESK_KEY); go("cash-holdings", { preset: { from: { view: "finance-desk" } } }); } else setHpBuka(id); }}
        onCocokkan={(r) => (IN_PLACE(r) ? handleAction(r, { id: "uang_masuk" }) : setHpBaris(r))} />
      {hpBaris && (
        <DeskRowDetail row={hpBaris} queue={groups.find((g) => g.id === "uang_masuk")} testPrefix={P} inPlace={IN_PLACE} currentUser={currentUser}
          onAction={handleAction} onOpenFull={(row) => navigate(row)} canOpenFull={bolehBukaPenuh}
          onRowChanged={() => reloadQueue("uang_masuk")} onClose={() => setHpBaris(null)} />
      )}
    </>
  );

  const antrean = pantauTab ? null : loading && groups.length === 0 ? (
    <div data-testid={`${P}-loading`} className={DESK_GRID_CLASS}>
      {[0, 1, 2, 3].map((i) => <DeskQueueCardSkeleton key={i} testPrefix={P} index={i} />)}
    </div>
  ) : hp ? isiHp : groups.length === 0 ? (
    !galat.length && (
      <EmptyState testId={`${P}-empty`} kind={adaSumber ? "empty" : "forbidden"} title={adaSumber ? TEKS_KOSONG : TEKS_TANPA_AKSES} text="" />
    )
  ) : (
    <div className={DESK_GRID_CLASS} data-testid={`${P}-groups`}>
      {groups.map(kartu)}
    </div>
  );

  // Meja gelombang 1 (§5.1) — kartu retur internal (dulu di atas meja, AppViewRouter) dan Pelacak SO (izin `order.view`).
  // Pantau "kosong" diputuskan dari yang benar-benar tampil: kartu retur hanya bila berizin DAN ada isinya.
  const retSummary = useReturnDeskSummary(selectedEntity, {
    enabled: pantauTab && (can(perms, "sales_return", "view") || can(perms, "interco", "view")), refreshKey: tick,
  });
  const returns = pantauTab && returnSummaryHasContent(retSummary) && (
    <ReturnDeskSummaryCard key="returns" selectedEntity={selectedEntity} summary={retSummary}
      onNavigate={(t) => { markDeskReturn(DESK_KEY); go(t); }} />
  );
  const tracker = pantauTab && can(perms, "order", "view") && (
    <SoTrackerCard key="tracker" desk="finance" selectedEntity={selectedEntity} testPrefix={P} refreshKey={tick} sisaTagihan pageSize={20}
      showRefresh={false} currentUser={currentUser}
      onOpen={(r) => open(soTrackerLink(r))} onOpenFull={(r) => open(soTrackerLink(r))} />
  );
  const pantau = returns || tracker ? (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">{returns}{tracker}</div>
  ) : null;

  return (
    <div data-testid="finance-desk" className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <EntityScopeBanner testId="fin-desk-scope" />
      {!pantauTab && <OpeningCostBanner onNavigate={(v) => go(v)} selectedEntity={selectedEntity} />}   {/* GUDANG-1 (U08) */}
      {!pantauTab && galat.map(([k, msg]) => (
        <ErrorNotice key={k} testId={`fin-desk-error-${k}`} onRetry={() => load()}
          onDismiss={k === "aksi" ? () => setErrors((x) => { const n = { ...x }; delete n.aksi; return n; }) : undefined}
          message={k === "aksi" ? msg : `Daftar ${SUMBER[k]} tidak bisa dimuat. ${msg}`} />
      ))}

      <DeskFrame deskKey={DESK_KEY} testPrefix={P} help={HELP} notMine={src.desk?.not_my_desk || []}
        tabsInHub tab={pantauTab ? "pantau" : "antrean"} antrean={antrean} pantau={pantau}
        pantauLoading={retSummary === undefined} ready={!loading} onReload={reloadAll} />

      {issueRow && (
        <TaxIssueDialog
          target={{ kind: "order", id: issueRow.row.ref_id, number: issueRow.row.number, orderNumber: issueRow.row.number,
            customerName: issueRow.row.title, npwp: issueRow.row.customer_npwp || "", entityId: issueRow.row.entity_id,
            dpp: issueRow.row.dpp ?? null, ppnAmount: issueRow.row.ppn_amount, total: issueRow.row.value ?? null }}
          submit={(body) => issueTaxInvoice(issueRow.row.ref_id, body)}
          onClose={() => setIssueRow(null)}
          onDone={(f) => {
            const { row, qid } = issueRow;
            setIssueRow(null);
            done(`Faktur Pajak ${f?.number || ""} diterbitkan untuk ${row.number}.`, qid);
          }} />
      )}

      {variRow && (
        <PaymentVarianceDecideDialog receiptId={variRow.row.ref_id} receiptNumber={variRow.row.number}
          entityId={variRow.row.entity_id || ""} onClose={() => setVariRow(null)} onStale={() => reloadQueue(variRow.qid)}
          onDone={(msg) => { const qid = variRow.qid; setVariRow(null); done(msg, qid); }} />
      )}

      {sampleRow && (
        <SamplePaymentApproveDialog order={sampleRow} onClose={() => setSampleRow(null)} onStale={() => reloadQueue(sampleRow.qid)}
          onDone={() => {
            const p = sampleRow; setSampleRow(null);
            done(p.sample_payment_status === "reapproval_required"
              ? `${p.number}: tagihan baru disetujui — kiriman sample dilepas.`
              : `${p.number}: pembayaran sample disetujui — kini siap diteruskan ke gudang.`, p.qid);
          }} />
      )}

      {/* Kas & Bank 3 — hitungan tersimpan: kartu dimuat ulang; hasil (saldo buku & selisih) tetap di pop-up sampai ditutup. */}
      {opnameRow && (
        <CashCountForm open accountId={opnameRow.accountId} entityId={selectedEntity}
          onClose={() => setOpnameRow(null)} onSaved={() => reloadQueue(opnameRow.qid)} />
      )}

      {payRow && (
        <ReceivePaymentModal
          customerId={payRow.customer_id}
          customerName={payRow.customer_name}
          preselectOrderId={payRow.order_id}
          bankLineId={payRow.bankLineId || ""}
          amountHint={payRow.bankLineId ? payRow.amount : undefined}
          preset={payRow.preset || null}
          onClose={() => setPayRow(null)}
          onDone={(msg) => { const qid = payRow.qid; setPayRow(null); done(msg || "Kwitansi tercatat.", qid); }}
        />
      )}
    </div>
  );
}
