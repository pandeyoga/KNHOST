/**
 * supplierPrepaymentShared (G5-B T11; E7 + VB-4 + O9-3) — pembantu murni layar **Uang Muka Pemasok** (UMP-): daftar & form
 * di rincian Hutang per Pemasok, rincian Pemasok Non-produk, dan Makloon 360 (dipakai juga uji jest).
 *
 * Server: `/api/supplier-prepayments` (`backend/services/supplier_prepayment_service.py`). Izin per JENIS HUTANG (M25 a):
 * pemasok produk & mitra makloon (Hutang Usaha) → `supplier_prepayment.<aksi>`; pemasok non-produk (Hutang Biaya) →
 * `expense_bill.<aksi>`. Aksi per baris = daftar `aksi` dari server (izin + status dinilai server); layar hanya
 * menampilkan tombolnya. Kontrol dua orang dinilai pintunya (ajukan/setujui).
 */
import { can } from "../../../config/roles";
import { parseDecimal } from "../../../utils/decimalInput";
import { isMasked } from "../../../utils/formatters";
import { rupiahText } from "../../../utils/moneyConfirm";

export const USAHA = "usaha";
export const BIAYA = "biaya";

/** Sumber daya izin per jenis hutang (sama dengan `supplier_prepayment_service.MODUL`). */
export const MODUL_IZIN = { [USAHA]: "supplier_prepayment", [BIAYA]: "expense_bill" };

/** Jenis hutang pihak: pemasok non-produk → Hutang Biaya; pemasok produk & mitra makloon → Hutang Usaha. */
export const ledgerPihak = ({ pihakJenis = "pemasok", vendorKind = "" } = {}) =>
  (pihakJenis !== "makloon" && vendorKind === "non_produk" ? BIAYA : USAHA);

/** Izin aksi UMP untuk jenis hutang (petunjuk layar; server tetap menegakkan). */
export const bolehUmp = (perms, ledger, aksi) => can(perms, MODUL_IZIN[ledger] || MODUL_IZIN[USAHA], aksi);

/** Pilihan jenis dokumen: jaminan hanya untuk pemasok non-produk (VB-4). */
export const jenisPilihan = (ledger) => [
  { value: "uang_muka", label: "Uang muka (dipotong otomatis saat bayar tagihan berikutnya)" },
  ...(ledger === BIAYA ? [{ value: "jaminan", label: "Jaminan / deposit (kembali atau hangus, tidak dipotong)" }] : []),
];

export const ALASAN_MIN = 5;

/** Alasan tombol simpan form UMP mati ("" = boleh disimpan). */
export function cekFormUmp({ amount, alasan, jenis = "uang_muka", ledger = USAHA, allPt = false,
  tagihanBiayaAktif = true } = {}) {
  if (allPt) return "Pilih satu PT dulu (kanan atas) untuk memberi uang muka.";
  if (ledger === BIAYA && !tagihanBiayaAktif) {
    return "PT ini belum memakai Tagihan Biaya — uang muka ke pemasok non-produk dicatat sesudah Tagihan Biaya dinyalakan.";
  }
  if (jenis === "jaminan" && ledger !== BIAYA) return "Jaminan hanya untuk pemasok non-produk.";
  if (!isMasked(amount) && !(parseDecimal(amount) > 0)) return "Isi nominal uang muka.";
  if (String(alasan || "").trim().length < ALASAN_MIN) return `Tulis alasan uang muka (min. ${ALASAN_MIN} huruf).`;
  return "";
}

/** Isi `POST/PATCH /supplier-prepayments`. */
export function umpBody({ pihakJenis = "pemasok", pihakId, jenis = "uang_muka", amount, alasan, rencanaTanggal = "",
  notes = "" }) {
  return { pihak_jenis: pihakJenis, pihak_id: pihakId, jenis, amount: isMasked(amount) ? undefined : parseDecimal(amount) || 0,
    alasan: String(alasan || "").trim(), rencana_tanggal: rencanaTanggal || "", notes: String(notes || "").trim() };
}

/** Kalimat batas kontrol dua orang dari `meta.kontrol` (`{min_orang, batas_nominal}`). G5-B putaran 1 (butir 3) —
 *  Ajukan selalu menunggu Setujui; jumlah orang 1 = pemegang izin setuju boleh menyetujui ajuannya sendiri. */
export function catatanKontrolUmp(kontrol) {
  if (!kontrol) return "";
  if (String(kontrol.min_orang) === "2") return "Setiap uang muka disetujui orang lain sebelum dibayar.";
  if (kontrol.batas_nominal != null && Number(kontrol.batas_nominal) > 0) {
    return `Sampai ${rupiahText(kontrol.batas_nominal)} pemegang izin setuju boleh menyetujui ajuannya sendiri; di atasnya `
      + "disetujui orang lain.";
  }
  return "Uang muka disetujui pemegang izin setuju sebelum dibayar (boleh pengajunya sendiri).";
}

/** Urutan & label tombol aksi baris (kunci = isi `aksi` dari server). */
export const AKSI_UMP = [
  { key: "ajukan", label: "Ajukan" },
  { key: "setujui", label: "Setujui" },
  { key: "bayar", label: "Bayar" },
  { key: "kembalikan", label: "Catat pengembalian" },
  { key: "hanguskan", label: "Hanguskan" },
  { key: "ubah", label: "Ubah" },
  { key: "tolak", label: "Tolak", danger: true },
  { key: "batal", label: "Batalkan", danger: true },
];

/** Tombol yang tampil untuk satu baris: hanya aksi yang dikirim server, urut baku. */
export const aksiBaris = (row) => AKSI_UMP.filter((a) => (row?.aksi || []).includes(a.key));

const jenisKata = (row) => (row?.jenis === "jaminan" ? "jaminan" : "uang muka");

/**
 * Isi dialog konfirmasi uang (`confirmMoney` / `reasonMoney`, utils/moneyConfirm): judul + efek + nominal + PT dokumen.
 * `extra`: `{ rekening, akun, nominal }` untuk bayar / kembali / hangus.
 */
export function umpKonfirmasi(aksi, row, { pihak = "", rekening = "", akun = "", nominal } = {}) {
  const no = row?.number || "";
  const nama = pihak || row?.pihak_nama || "pemasok";
  const kata = jenisKata(row);
  const amount = nominal != null ? nominal : (aksi === "kembalikan" || aksi === "hanguskan" ? row?.sisa : row?.amount);
  const base = { amount: Number(amount) || 0, entityId: row?.entity_id || "", testId: `ump-confirm-${aksi}` };
  const isi = {
    ajukan: { title: `Ajukan ${kata} ${no}?`, confirmLabel: "Ajukan",
      effect: `${kata[0].toUpperCase()}${kata.slice(1)} ke ${nama} diajukan untuk disetujui sebelum dibayar.` },
    setujui: { title: `Setujui ${kata} ${no}?`, confirmLabel: "Setujui",
      effect: `${kata[0].toUpperCase()}${kata.slice(1)} ke ${nama} disetujui dan siap dibayar.` },
    tolak: { title: `Tolak ${kata} ${no}?`, confirmLabel: "Tolak", danger: true, reasonLabel: "Alasan penolakan",
      effect: `${kata[0].toUpperCase()}${kata.slice(1)} ke ${nama} ditolak; pengaju bisa mengubah lalu mengajukan lagi.` },
    batal: { title: `Batalkan ${kata} ${no}?`, confirmLabel: "Batalkan", danger: true, reasonLabel: "Alasan pembatalan",
      effect: `${kata[0].toUpperCase()}${kata.slice(1)} ke ${nama} dibatalkan (belum ada uang yang keluar).` },
    bayar: { title: `Bayar ${kata} ${no}?`, confirmLabel: "Ya, bayar",
      effect: `Bayar ${kata} ke ${nama} dari ${rekening || "rekening terpilih"}: kas keluar dan jurnal uang muka dicatat.` },
    kembalikan: { title: `Catat pengembalian ${kata} ${no}?`, confirmLabel: "Ya, catat",
      effect: `${nama} mengembalikan ${kata} ke ${rekening || "rekening terpilih"}: kas masuk dan sisa uang muka berkurang.` },
    hanguskan: { title: `Hanguskan jaminan ${no}?`, confirmLabel: "Hanguskan", danger: true,
      effect: `Jaminan ke ${nama} tidak kembali dan dibebankan ke akun ${akun || "beban terpilih"}.` },
  }[aksi] || { title: `${aksi} ${no}`, effect: "", confirmLabel: "Ya" };
  return { ...base, ...isi };
}

/** Nada lencana status (StatusBadge) — "Habis" = sudah dibayar dan sisanya 0. */
export function nadaStatus(row) {
  const st = row?.status;
  if (st === "paid") return Number(row?.sisa || 0) > 0.005 ? "info" : "success";
  return { draft: "neutral", submitted: "warning", approved: "info", rejected: "danger", cancelled: "neutral" }[st] || "neutral";
}
