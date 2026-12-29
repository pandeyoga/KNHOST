"""EPIC7-C — General Ledger & Chart of Accounts (akuntansi inti).

Dua koleksi kanonik baru:
- `gl_accounts`    (prefix `gla_`) — Bagan Akun / Chart of Accounts (master).
- `journal_entries` (prefix `je_`) — Jurnal umum (double-entry, balanced).

PRINSIP:
- Setiap jurnal WAJIB seimbang: Σdebit == Σkredit (di-enforce saat create).
- Auto-posting DITURUNKAN dari SSOT yang sudah ada (idempotent by
  source_type+source_id) agar tidak double-count:
    * `sales_orders`     → pengakuan pendapatan (Dr Piutang/Kas, Cr Pendapatan + PPN Keluaran)
    * `cash_transactions`→ mutasi kas (Dr/Cr Kas/Bank vs lawan akun by ref_type)
- Trial Balance & Buku Besar diturunkan dari journal_entries (status != void).

Normal balance: asset & expense = debit; liability, equity, income = credit.
"""
import logging
import re
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from pymongo.errors import DuplicateKeyError

from db import db
from core_utils import (new_id, now_iso, next_doc_number, safe_doc, rupiah,
                        to_cents, from_cents, DEFAULT_ENTITY_ID)
from services import baris_pesanan, costing_service
from services.customer_service import (
    _order_grand_total as order_grand_total,
    order_payment_method,
    NON_AR_METHODS,
    DEAD_STATUSES,
)
from request_context import active_entity_or
logger = logging.getLogger(__name__)


EPS = 0.01

# ─── Tipe akun & normal balance ──────────────────────────────────────────────
ACCOUNT_TYPES = ["asset", "liability", "equity", "income", "expense"]
TYPE_LABELS = {
    "asset": "Aset",
    "liability": "Kewajiban",
    "equity": "Ekuitas",
    "income": "Pendapatan",
    "expense": "Beban",
}
DEBIT_TYPES = {"asset", "expense"}  # sisanya credit


def normal_balance(acc_type: str) -> str:
    return "debit" if acc_type in DEBIT_TYPES else "credit"


# ─── Default Chart of Accounts (Indonesia, ringkas namun lengkap) ────────────
# (code, name, type, parent_code, is_postable)
DEFAULT_COA: List = [
    # ASET
    ("1-0000", "ASET", "asset", "", False),
    ("1-1000", "Aset Lancar", "asset", "1-0000", False),
    ("1-1100", "Kas Besar / Bank", "asset", "1-1000", True),
    ("1-1105", "Kas Kasir", "asset", "1-1000", True),  # Kas & Bank 3 (C1) — uang tunai pelanggan di rekening kas kasir
    ("1-1110", "Kas Kecil", "asset", "1-1000", True),
    ("1-1150", "Kas & Bank Transit (Dana Dalam Perjalanan)", "asset", "1-1000", True),  # FASE G-9 — pindah-buku antar rekening sendiri
    ("1-1200", "Piutang Usaha", "asset", "1-1000", True),
    ("1-1250", "Piutang Antar-Perusahaan (IC-AR)", "asset", "1-1000", True),
    ("1-1260", "Piutang Klaim Mitra (Makloon)", "asset", "1-1000", True),  # Fase D — D-09 (ganti rugi mitra)
    ("1-1270", "Piutang Denda Pelanggan", "asset", "1-1000", True),  # FASE G-2 — denda keterlambatan
    ("1-1280", "Piutang Titipan Karyawan", "asset", "1-1000", True),  # FASE G-9 — uang perusahaan yang dipegang karyawan
    ("1-1290", "Piutang Karyawan – Kekurangan Kas", "asset", "1-1000", True),  # Kas & Bank 3 (C3) — kurang opname
    ("1-1300", "Persediaan Barang", "asset", "1-1000", True),
    # FASE G-6 — barang antar-PT yang SUDAH dibeli (dokumen & utang lahir) tetapi
    # BELUM diterima gudang pembeli. Tanpa akun ini, persediaan pembeli membengkak
    # sebelum barangnya ada (GL 1-1300 selalu drift dari subledger roll).
    ("1-1310", "Persediaan Dalam Perjalanan (Antar-PT)", "asset", "1-1000", True),
    # RQC (retur QC dua tahap, spec §6.3/P3) — barang retur yang SUDAH dinota-kredit tetapi belum tiba di gudang KN.
    # Dipakai hanya lewat pemetaan `retur.persediaan_perjalanan`; buku pembantu = `return_transit_values`.
    ("1-1320", "Persediaan Retur Dalam Perjalanan", "asset", "1-1000", True),
    ("1-1350", "Persediaan Dalam Proses (Makloon/WIP)", "asset", "1-1000", True),
    ("1-1400", "Uang Muka & Biaya Dibayar Dimuka", "asset", "1-1000", True),
    # Kas & Bank 4 (C8) — uang muka ke pemasok, akun sendiri (dulu satu akun 1-1400 bersama uang muka karyawan). Diisi
    # hanya lewat `akun_uang_muka_pemasok` sesudah PT memindah saldonya; akun kontrol buku pembantu uang muka pemasok.
    ("1-1410", "Uang Muka Pemasok", "asset", "1-1000", True),
    # G5-B (VB-4, keputusan pemilik F5 + M20) — uang muka & jaminan ke vendor non-produk, akun sendiri (terpisah dari uang
    # muka pemasok produk). Diisi hanya lewat `akun_uang_muka_vendor(PT, "biaya")`; akun kontrol `uang_muka_vendor_biaya`.
    ("1-1420", "Uang Muka & Jaminan Vendor Biaya", "asset", "1-1000", True),
    ("1-1500", "PPN Masukan", "asset", "1-1000", True),
    ("1-1900", "Aset Lancar Lainnya", "asset", "1-1000", True),
    ("1-9999", "Akun Sementara (Suspense)", "asset", "1-1000", True),
    ("1-2000", "Aset Tetap", "asset", "1-0000", False),
    ("1-2100", "Peralatan & Mesin", "asset", "1-2000", True),
    ("1-2200", "Kendaraan", "asset", "1-2000", True),               # R6.2 — Fixed Assets
    ("1-2300", "Inventaris & Perabot Kantor", "asset", "1-2000", True),  # R6.2
    ("1-2400", "Bangunan", "asset", "1-2000", True),                # R6.2
    ("1-2900", "Akumulasi Penyusutan Aset Tetap", "asset", "1-2000", True),  # R6.2 — contra-asset (saldo kredit)
    # KEWAJIBAN
    ("2-0000", "KEWAJIBAN", "liability", "", False),
    ("2-1000", "Kewajiban Lancar", "liability", "2-0000", False),
    ("2-1100", "Hutang Usaha", "liability", "2-1000", True),
    # G4-C (VB-2, keputusan pemilik F1 "akun terpisah") — hutang ke vendor non-produk (vendor biaya), akun kontrol
    # sendiri (buku pembantu = tagihan biaya). Kode templat; dipetakan per PT lewat `hutang.biaya` (Pemetaan Akun).
    ("2-1120", "Hutang Biaya", "liability", "2-1000", True),
    ("2-1150", "Hutang Belum Ditagih (GR/IR)", "liability", "2-1000", True),
    ("2-1250", "Utang Antar-Perusahaan (IC-AP)", "liability", "2-1000", True),
    ("2-1200", "PPN Keluaran", "liability", "2-1000", True),
    ("2-1300", "Hutang Pajak Lainnya", "liability", "2-1000", True),
    ("2-1400", "Uang Muka Pelanggan", "liability", "2-1000", True),
    ("2-1450", "Saldo Kredit Pelanggan (Store Credit)", "liability", "2-1000", True),  # R5.2 — store-credit ledger
    ("2-1500", "Hutang Insentif Penjualan", "liability", "2-1000", True),
    ("2-1600", "Hutang Gaji", "liability", "2-1000", True),
    ("2-1650", "Hutang Reimburse Karyawan", "liability", "2-1000", True),  # CX-05 — LPJ > uang muka
    ("2-1700", "Hutang BPJS", "liability", "2-1000", True),
    ("2-1800", "Hutang PPh 21", "liability", "2-1000", True),
    ("2-1900", "Kewajiban Lancar Lainnya", "liability", "2-1000", True),
    # FASE G-8 — dana masuk yang belum ketahuan pemiliknya diakui sebagai KEWAJIBAN
    # (titipan), bukan dibiarkan menggantung tanpa jurnal.
    ("2-1950", "Titipan Dana Belum Teridentifikasi", "liability", "2-1000", True),
    # EKUITAS
    ("3-0000", "EKUITAS", "equity", "", False),
    ("3-1000", "Modal Disetor", "equity", "3-0000", True),
    ("3-2000", "Laba Ditahan", "equity", "3-0000", True),
    ("3-2900", "Ekuitas Saldo Awal", "equity", "3-0000", True),
    ("3-3000", "Laba Tahun Berjalan", "equity", "3-0000", True),
    # PENDAPATAN
    ("4-0000", "PENDAPATAN", "income", "", False),
    ("4-1000", "Pendapatan Penjualan", "income", "4-0000", True),
    ("4-9000", "Pendapatan Lain-lain", "income", "4-0000", True),
    ("4-9100", "Laba Pelepasan Aset Tetap", "income", "4-0000", True),  # R6.2 — gain on disposal
    ("4-9200", "Pendapatan Klaim Makloon", "income", "4-0000", True),   # Fase D — D-09 (potong bon / ganti rugi)
    ("4-9300", "Pendapatan Denda Keterlambatan", "income", "4-0000", True),  # FASE G-2
    # BEBAN (termasuk HPP)
    ("5-0000", "BEBAN POKOK", "expense", "", False),
    ("5-1000", "Harga Pokok Penjualan", "expense", "5-0000", True),
    ("5-1100", "Overhead Produksi Diserap", "expense", "5-0000", True),  # R6.4 — applied mfg overhead (kredit → kapitalisasi ke persediaan)
    # FASE T — jasa makloon yang TIDAK bisa menempel ke kain mana pun. Terjadi bila
    # SPK berisi langkah "jasa murni" (mis. pembuatan kasa/screen) tetapi tidak ada
    # langkah kain sesudahnya yang bisa menyerap biayanya. Tanpa akun ini, nilainya
    # menggantung di WIP 1-1350 selamanya (drift yang tak pernah bisa dijelaskan).
    ("5-1200", "Beban Jasa Makloon Tak Terserap", "expense", "5-0000", True),
    ("5-9000", "Beban Angkut Pembelian", "expense", "5-0000", True),
    ("5-9500", "Beban Kerugian/Penghapusan Persediaan", "expense", "5-0000", True),  # R5.1 — write-off scrap/goods
    ("6-0000", "BEBAN OPERASIONAL", "expense", "", False),
    ("6-1000", "Beban Gaji", "expense", "6-0000", True),
    ("6-1100", "Beban BPJS (Perusahaan)", "expense", "6-0000", True),
    ("6-2000", "Beban Sewa", "expense", "6-0000", True),
    ("6-3000", "Beban Utilitas", "expense", "6-0000", True),
    ("6-4000", "Beban Operasional Lainnya", "expense", "6-0000", True),
    # Sub-akun beban petty cash (Digitalisasi Formulir Sukacita) — mapping configurable
    ("6-4100", "Beban ATK & Perlengkapan Kantor", "expense", "6-0000", True),
    ("6-4200", "Beban Konsumsi & Entertainment", "expense", "6-0000", True),
    ("6-4300", "Beban Cetak, Fotokopi & Materai", "expense", "6-0000", True),
    ("6-4400", "Beban Utilitas Kantor", "expense", "6-0000", True),
    ("6-4500", "Beban Kirim Dokumen & Ekspedisi", "expense", "6-0000", True),
    ("6-4600", "Beban Transportasi & BBM", "expense", "6-0000", True),
    ("6-4700", "Beban Pemasaran & Promosi", "expense", "6-0000", True),  # COMM-04 — realisasi biaya kampanye
    ("6-4900", "Beban Petty Cash Lainnya", "expense", "6-0000", True),
    ("6-5000", "Beban Insentif Penjualan", "expense", "6-0000", True),
    ("6-6000", "Beban Penyusutan Aset Tetap", "expense", "6-0000", True),  # R6.2 — depreciation expense
    ("6-7000", "Beban Sample & Pengembangan (R&D)", "expense", "6-0000", True),  # FASE F — bahan yang dipakai membuat sample
    ("6-8000", "Beban Administrasi Bank", "expense", "6-0000", True),  # FASE G-8 — biaya adm/transfer yang dipotong bank
    ("6-9000", "Beban Lain-lain", "expense", "6-0000", True),
    ("6-9100", "Beban Selisih Pembayaran Pelanggan", "expense", "6-0000", True),  # FASE G-3 — kurang bayar dihapus/pembulatan
    ("6-9200", "Selisih Kas", "expense", "6-0000", True),  # Kas & Bank 3 (C3) — selisih opname kas, satu akun dua arah
    ("6-9500", "Rugi Pelepasan Aset Tetap", "expense", "6-0000", True),  # R6.2 — loss on disposal
]
# BSK (Barang BS, spec §10) — beban penurunan mutu (roll bernilai turun ke BS); dipetakan `persediaan.penurunan_mutu`.
DEFAULT_COA += [("5-9600", "Beban Penurunan Mutu Persediaan", "expense", "5-0000", True)]
# BSK (Barang BS, spec §8/§10) — pendapatan Pesanan BS; dipetakan `penjualan.pendapatan_bs` (`bs_penjualan`).
DEFAULT_COA += [("4-1100", "Penjualan BS", "income", "4-0000", True)]

# Akun kunci untuk auto-posting
ACC_KAS_BESAR = "1-1100"
ACC_KAS_KECIL = "1-1110"
ACC_KAS_KASIR = "1-1105"       # Kas & Bank 3 (C1) — Kas Kasir (`cash_type` `kas_kasir`, kunci `kas_bank.kas_kasir`)
ACC_PIUTANG = "1-1200"
ACC_UANG_MUKA_PELANGGAN = "2-1400"  # KN-076-AR-GL-DRIFT — Uang Muka Pelanggan (deposit/kelebihan bayar)
ACC_IC_AR = "1-1250"           # M-3 — Piutang Antar-Perusahaan (inter-company)
ACC_PIUTANG_KLAIM = "1-1260"   # Fase D (D-09) — Piutang Klaim Mitra Makloon (ganti rugi)
ACC_PIUTANG_DENDA = "1-1270"   # FASE G-2 — Piutang Denda Pelanggan (keterlambatan)
ACC_KAS_TRANSIT = "1-1150"     # FASE G-9 — Kas/Bank Transit (pindah-buku antar rekening sendiri)
ACC_PIUTANG_KARYAWAN = "1-1280"  # FASE G-9 — Piutang Titipan Karyawan (uang KN dipegang karyawan)
ACC_PIUTANG_KURANG_KAS = "1-1290"  # Kas & Bank 3 (C3) — Piutang Karyawan – Kekurangan Kas (kurang opname karena orang)
ACC_PERSEDIAAN = "1-1300"     # F3 — Persediaan Barang (Inventory)
ACC_PERSEDIAAN_TRANSIT = "1-1310"  # FASE G-6 — Persediaan Dalam Perjalanan (antar-PT)
ACC_WIP_SUBCON = "1-1350"     # M2 — Persediaan Dalam Proses (Makloon/WIP-at-vendor)
ACC_HUTANG = "2-1100"
#: G4-C (VB-2, F1) — Hutang Biaya (vendor non-produk; bawaan `hutang.biaya`, dialihkan per PT lewat `REMAP_BY_DEFAULT`).
#: Dipakai HANYA lewat `akun_hutang_dokumen` (penjaga INV-HB-01 `scripts/guardrails/verify_akun_hutang_satu_pintu.py`).
ACC_HUTANG_BIAYA = "2-1120"
#: Jenis hutang yang DIPOTRET di dokumen hutang saat dibuat (`ap_ledger`): tagihan, kontrabon. Kosong = usaha (dokumen
#: lama). Ubah jenis vendor tidak memindah dokumen lama (M21).
LEDGER_USAHA, LEDGER_BIAYA = "usaha", "biaya"
ACC_GRIR = "2-1150"            # Gelombang 1 F-3/F-5 — GR/IR (barang diterima belum ditagih)
ACC_IC_AP = "2-1250"           # M-3 — Utang Antar-Perusahaan (inter-company)
ACC_UANG_MUKA = "1-1400"       # Uang Muka & Biaya Dibayar Dimuka (cash advance / petty cash)
ACC_UANG_MUKA_PEMASOK = "1-1410"  # Kas & Bank 4 (C8) — Uang Muka Pemasok (bawaan `hutang.uang_muka_pemasok`)
ACC_HUTANG_REIMBURSE = "2-1650"  # CX-05 — kelebihan pengeluaran LPJ di atas uang muka
ACC_PPN_IN = "1-1500"          # Gelombang 1 F-5 — PPN Masukan
ACC_EKUITAS_AWAL = "3-2900"    # Gelombang 1 F-3 — saldo awal persediaan
ACC_PPN_OUT = "2-1200"
ACC_PENDAPATAN = "4-1000"
ACC_PENDAPATAN_LAIN = "4-9000"
ACC_HPP = "5-1000"            # F3 — Harga Pokok Penjualan (COGS)
ACC_OVERHEAD_APPLIED = "5-1100"  # R6.4 — Overhead Produksi Diserap (contra-expense; kredit saat kapitalisasi ke persediaan)
ACC_JASA_TAK_TERSERAP = "5-1200"  # FASE T — jasa makloon "jasa murni" yang tak menempel ke kain
ACC_LANDED = "5-9000"
ACC_WRITEOFF = "5-9500"       # R5.1 — Beban Kerugian/Penghapusan Persediaan (scrap/goods write-off)
ACC_STORE_CREDIT = "2-1450"   # R5.2 — Saldo Kredit Pelanggan (store credit liability)
ACC_TITIPAN_DANA = "2-1950"   # FASE G-8 — Titipan Dana Belum Teridentifikasi (rekonsiliasi bank)
ACC_BEBAN_OPS = "6-4000"
ACC_BEBAN_PEMASARAN = "6-4700"  # COMM-04 — Beban Pemasaran (realisasi biaya kampanye)
ACC_BEBAN_INSENTIF = "6-5000"   # F0-E — Beban Insentif Penjualan
ACC_HUTANG_INSENTIF = "2-1500"  # F0-E — Hutang Insentif Penjualan (akrual)
ACC_BEBAN_GAJI = "6-1000"       # H4 — Beban Gaji & Upah
ACC_BEBAN_BPJS = "6-1100"       # H4 — Beban BPJS (kontribusi perusahaan)
ACC_HUTANG_GAJI = "2-1600"      # H4 — Hutang Gaji (take-home belum dibayar)
ACC_HUTANG_BPJS = "2-1700"      # H4 — Hutang BPJS (employee + employer)
ACC_HUTANG_PPH21 = "2-1800"     # H4 — Hutang PPh 21
ACC_SUSPENSE = "1-9999"
# R6.2 — Fixed Assets & Depresiasi
ACC_FA_ACCUM_DEP = "1-2900"     # Akumulasi Penyusutan Aset Tetap (contra-asset)
ACC_DEP_EXPENSE = "6-6000"      # Beban Penyusutan Aset Tetap
ACC_FA_GAIN = "4-9100"          # Laba Pelepasan Aset Tetap (gain on disposal)
ACC_KLAIM_MAKLOON = "4-9200"    # Fase D (D-09) — Pendapatan Klaim Makloon (potong bon / ganti rugi)
ACC_PENDAPATAN_DENDA = "4-9300"  # FASE G-2 — Pendapatan Denda Keterlambatan
ACC_SELISIH_BAYAR = "6-9100"     # FASE G-3 — Beban Selisih Pembayaran (kurang bayar dihapus)
ACC_SELISIH_KAS = "6-9200"       # Kas & Bank 3 (C3) — Selisih Kas (lebih: Dr kas/Cr; kurang: Dr/Cr kas)
ACC_BEBAN_RND = "6-7000"         # FASE F — Beban Sample & Pengembangan (bahan sample keluar gudang)
ACC_BEBAN_BANK = "6-8000"        # FASE G-8 — Beban Administrasi Bank (biaya adm/transfer dipotong bank)
ACC_FA_LOSS = "6-9500"          # Rugi Pelepasan Aset Tetap (loss on disposal)

# keyword kategori → akun (manual cash entries) untuk semantik akuntansi lebih tepat
CASH_OUT_KEYWORDS = [
    ("gaji", "6-1000"), ("payroll", "6-1000"),
    ("sewa", "6-2000"), ("rent", "6-2000"),
    ("listrik", "6-3000"), ("air", "6-3000"), ("utilitas", "6-3000"),
    ("internet", "6-3000"), ("telepon", "6-3000"),
    ("pembelian", "1-1300"), ("beli", "1-1300"), ("bahan", "1-1300"),
    ("operasional", "6-4000"),
    # Latihan Keuangan 17 Nov — kategori "Transfer / Top-up" = pindah dana antar kas/rekening SENDIRI: lewat 1-1150 Kas
    # Transit (sama dengan pindah-buku G-9). Dulu jatuh ke beban (keluar) dan Suspense (masuk) → beban palsu.
    ("transfer", ACC_KAS_TRANSIT),
]
#: G1-A (FIX-14, 14-KK-03) — kategori kas manual KELUAR "Prive" (uang perusahaan diambil pemilik): lawan akun = pemetaan
#: `ekuitas.prive` PT buku jurnal (tanpa bawaan, H4), dipotret di kas (`contra_account_code`) oleh
#: `cash_ledger.periksa_kategori_arah`. "Setoran Modal" (kata kunci "modal") hanya untuk arah MASUK.
KATEGORI_PRIVE = "prive"
KUNCI_PRIVE = "ekuitas.prive"


#: Perbaikan putaran 1 G1-A — dicocokkan TEPAT (nilai layar `prive` atau labelnya), bukan potongan kata: kategori teks
#: bebas yang kebetulan memuat "prive" tidak boleh dijurnal ke ekuitas.
_KATEGORI_PRIVE_SAH = frozenset({KATEGORI_PRIVE, "prive (diambil pemilik)"})


def kategori_prive(category: Any) -> bool:
    return " ".join(str(category or "").lower().split()) in _KATEGORI_PRIVE_SAH


CASH_IN_KEYWORDS = [
    ("transfer", ACC_KAS_TRANSIT),   # pasangan baris keluar di atas (masuk dari kas/rekening sendiri)
    ("modal", "3-1000"), ("capital", "3-1000"), ("investasi", "3-1000"), ("setoran modal", "3-1000"),
    ("bunga", "4-9000"), ("jasa giro", "4-9000"),
    ("penjualan tunai", "4-1000"),
    # FASE G-8 — dana masuk tak dikenal: Dr Bank / Cr 2-1950 Titipan (KEWAJIBAN), bukan
    # pendapatan dan bukan suspense. Kategori ini ditulis `bank_recon_service.to_holding`.
    ("titipan", "2-1950"),
]


async def account_for(key: str, entity_id: Optional[str] = None) -> str:
    """GL-01 — akun efektif sebuah kebutuhan (PT → global → bawaan registri)."""
    from services import gl_mapping_service as _glm
    return await _glm.account_for(key, entity_id)


async def _known(key: str) -> List[str]:
    from services import gl_mapping_service as _glm
    return await _glm.known_codes(key)


async def akun_rekening(entity_id: str, account_id: str) -> str:
    """Kode akun buku besar rekening `account_id` bila PT `entity_id` sudah memakai akun per rekening
    (`cash_account_mode.aktif`) DAN rekening itu milik PT itu ber-`gl_account_code`; selain itu "" (rekening PT lain,
    rekening tanpa sub-akun, PT belum aktif → jurnal memakai akun lama)."""
    if account_id and entity_id:
        from services import cash_account_mode as _mode
        if await _mode.aktif(entity_id):
            acc = await db.bank_accounts.find_one({"id": account_id},
                                                  {"_id": 0, "entity_id": 1, "gl_account_code": 1}) or {}
            kode = acc.get("gl_account_code") or ""
            if kode and (acc.get("entity_id") or "") == entity_id:
                return kode
    return ""


async def akun_kas(entity_id: str, account_id: str, cash_type: str, *, akun_lama: str = "") -> str:
    """Kas & Bank bagian 1 (D1) — SATU pembantu akun kas untuk jurnal yang menyentuh kas.

    PT `entity_id` sudah memakai akun per rekening DAN rekening `account_id` milik PT itu ber-`gl_account_code` → kode
    akun rekening itu (`akun_rekening`; akun khusus PT, bukan kode bawaan, jadi `remap_lines` tidak memetakannya ulang).
    Selain itu → akun lama: `akun_lama` bila pemanggil sudah memegang akun kas pilihan (mis. kode pemilih refund retur,
    akun sumber dana aset yang tersimpan), kalau kosong akun jenis kas: 1-1110 kas kecil, 1-1105 kas kasir (Kas & Bank
    3), 1-1100 kas besar/bank — dipetakan per PT di `_insert_entry` seperti sebelumnya, sehingga PT yang belum aktif
    menghasilkan jurnal yang persis sama. Penjaga statik `scripts/guardrails/verify_akun_kas_satu_pintu.py`
    (INV-CASH-02) menolak kode kas harfiah di baris jurnal di luar fungsi ini."""
    kode = await akun_rekening(entity_id, account_id)
    if kode:
        return kode
    if akun_lama:
        return akun_lama
    return {"kas_kecil": ACC_KAS_KECIL, "kas_kasir": ACC_KAS_KASIR}.get(cash_type, ACC_KAS_BESAR)


async def akun_kas_kasir(entity_id: str = "") -> set:
    """Kas & Bank 3 — akun kas kasir yang TIDAK boleh dipilih langsung di pemilih akun berbasis awalan `1-11` (pemilih
    refund `/gl/cash-accounts`, akun bayar ongkir retur `return_logistics_service.pay_accounts`): templat 1-1105 ∪ semua
    akun kebutuhan `kas_bank.kas_kasir` PT `entity_id` (bawaan, pemetaan global & PT itu, riwayatnya). Tanpa PT (pemilih
    templat global) → templat + pemetaan global yang berlaku saja (pemetaan PT lain tidak menyembunyikan akun templat).
    Kas kasir hanya diisi lewat pintu kas (`cash_ledger.create_cash`), jadi saldonya = buku kas rekening kasir; PT yang
    tidak memakai kas kasir tidak melihat pilihan baru."""
    from services import gl_mapping_service as _glm
    if not entity_id:
        return {ACC_KAS_KASIR, await _glm.account_for("kas_bank.kas_kasir", None)} - {""}
    return {ACC_KAS_KASIR} | set(await _glm.known_codes("kas_bank.kas_kasir", entity_id))


async def akun_kas_tanpa_dokumen(entity_id: str, cash_type: str) -> Dict[str, Any]:
    """Kas & Bank 1 — akun kas jurnal yang menyentuh kas TANPA dokumen kas / rekening (penjualan tunai tanpa surat
    jalan, hasil pelepasan aset): selalu akun lama (`akun_kas` tanpa rekening, dipetakan per PT seperti dulu).
    Ketetapan pengendali R6: TIDAK ke sub-akun rekening tunggal — tanpa dokumen kas, saldo sub-akun ≠ buku kas
    rekening (anti-tujuan §2 mengalahkan klausul rekening tunggal §5.1). → `{"account_code", "belum_tertaut"}`;
    `belum_tertaut` = PT sudah memakai akun per rekening (jurnal ditandai `ref.kas_belum_tertaut`)."""
    from services import cash_account_mode as _mode
    return {"account_code": await akun_kas(entity_id, "", cash_type),
            "belum_tertaut": bool(entity_id) and await _mode.aktif(entity_id)}


async def akun_uang_muka_pemasok(entity_id: Optional[str]) -> str:
    """Kas & Bank bagian 4 (C8) — SATU pembantu akun uang muka pemasok untuk semua jalur pemasok: kelebihan bayar tagihan
    (kas `ap_advance`), keputusan selisih bayar, kasus "lebih bayar pemasok" (uang muka & pengembalian dana), potongan
    kontrabon `supplier_advance`.

    PT `entity_id` belum memindah saldo uang muka pemasoknya (`supplier_advance_mode.aktif` salah) → `ACC_UANG_MUKA`
    1-1400 persis seperti sebelumnya (dipetakan per PT di `_insert_entry` lewat `kas_bank.uang_muka_karyawan`, jadi
    jurnalnya sama). Sudah pindah → akun pemetaan PT `hutang.uang_muka_pemasok` (bawaan `ACC_UANG_MUKA_PEMASOK` 1-1410).
    Uang muka karyawan (PD cair, LPJ, sisa dikembalikan) TIDAK lewat sini — tetap 1-1400. Penjaga statik
    `scripts/guardrails/verify_akun_uang_muka_pemasok.py` (INV-UMP-01) menolak akun uang muka harfiah di jalur pemasok."""
    from services import supplier_advance_mode as _mode
    if entity_id and await _mode.aktif(entity_id):
        return await account_for("hutang.uang_muka_pemasok", entity_id)
    return ACC_UANG_MUKA


def ledger_uang_muka(ledger: Any) -> str:
    """G5-B (VB-4) — jenis hutang kolam uang muka = potret `ap_ledger` dokumen hutang: `biaya` (vendor non-produk) atau
    `usaha` (pemasok produk & mitra makloon; kosong/dokumen lama = usaha)."""
    return LEDGER_BIAYA if str(ledger or "") == LEDGER_BIAYA else LEDGER_USAHA


async def akun_uang_muka_vendor(entity_id: Optional[str], ledger: Any) -> str:
    """G5-B (VB-4; rancangan vendor biaya §5.6, konflik 2 gap 00 §c0) — SATU pembantu akun uang muka ke pihak pemasok
    menurut jenis hutang yang DIPOTRET di dokumen uang muka: `biaya` → pemetaan PT `hutang.uang_muka_vendor_biaya`
    (bawaan 1-1420), `usaha` → `akun_uang_muka_pemasok(PT)` (1-1400 sampai PT memindah saldo, sesudahnya 1-1410). Dipakai
    bayar Uang Muka Pemasok (UMP), potong di tagihan/kontrabon, lebih bayar (`ap_advance`), kembali, dan hangus. Penjaga
    INV-UMP-01 menolak akun uang muka harfiah di jalur itu."""
    if ledger_uang_muka(ledger) == LEDGER_BIAYA:
        return await account_for("hutang.uang_muka_vendor_biaya", entity_id or None)
    return await akun_uang_muka_pemasok(entity_id)


async def ledger_uang_muka_rujukan(ref_type: str, ref_id: str) -> str:
    """G5-B — jenis hutang kolam uang muka kas `ap_advance` (potret `ap_ledger` tagihan yang dilebihbayar) atau kas UMP
    (`supplier_prepayment`, potret `ledger` dokumen UMP). Dokumen tak ada → usaha (perilaku sebelum G5-B)."""
    if ref_type == "ap_advance":
        b = await db.vendor_bills.find_one({"id": ref_id or "__none__"}, {"_id": 0, "ap_ledger": 1}) or {}
        return ledger_uang_muka(b.get("ap_ledger"))
    if ref_type in ("supplier_prepayment", "supplier_prepayment_return"):
        u = await db.supplier_prepayments.find_one({"id": ref_id or "__none__"}, {"_id": 0, "ledger": 1}) or {}
        return ledger_uang_muka(u.get("ledger"))
    if ref_type == "uang_muka_pemakaian":
        u = await db.uang_muka_pemakaian.find_one({"id": ref_id or "__none__"}, {"_id": 0, "ledger": 1}) or {}
        return ledger_uang_muka(u.get("ledger"))
    return LEDGER_USAHA


def akun_hutang_dokumen(doc: Optional[Dict[str, Any]]) -> str:
    """G4-C (VB-2) — SATU pembantu akun hutang dokumen hutang (tagihan, kontrabon): potret `ap_ledger == "biaya"` →
    `ACC_HUTANG_BIAYA` 2-1120 (dialihkan per PT ke pemetaan `hutang.biaya`), selain itu `ACC_HUTANG` 2-1100 (dokumen lama
    tanpa potret = usaha, persis seperti sebelumnya). Murni — dipakai jurnal tagihan, lawan kas bayar tagihan/kontrabon,
    potongan kontrabon, hapus sisa hutang & pembaliknya. Penjaga statik INV-HB-01 menolak akun hutang harfiah di jalur
    itu di luar fungsi ini."""
    return ACC_HUTANG_BIAYA if str((doc or {}).get("ap_ledger") or "") == LEDGER_BIAYA else ACC_HUTANG


#: Dokumen hutang yang dirujuk kas / potongan / keputusan selisih → koleksinya.
_DOKUMEN_HUTANG = {"vendor_bill": "vendor_bills", "contra_bon": "contra_bons"}


async def akun_hutang_rujukan(ref_type: str, ref_id: str) -> str:
    """Akun hutang dokumen `ref_type`/`ref_id` (tagihan atau kontrabon) dari potret `ap_ledger`-nya (`akun_hutang_dokumen`).
    Dokumen tak dikenal/tak ada → akun hutang usaha (perilaku sebelum G4-C). G4-C R1 — menolak rujukan tanpa dokumen
    MENYUSUL: pemanggil yang ada (mis. uji KB-4 potongan kontrabon) memakai rujukan sintetis; butuh cek data dulu —
    hitungan per PT: `scripts/cek_data_2026_11_30_g4c_rujukan_hutang_yatim.py` (mode lapor, G4-C R2)."""
    coll = _DOKUMEN_HUTANG.get(ref_type or "")
    doc = await db[coll].find_one({"id": ref_id}, {"_id": 0, "ap_ledger": 1}) if coll and ref_id else None
    return akun_hutang_dokumen(doc)


async def menyentuh_kas_lama(entity_id: str, codes: List[str]) -> bool:
    """Kas & Bank 1 (ketetapan R7) — PT `entity_id` sudah memakai akun per rekening DAN salah satu `codes` adalah akun
    kas LAMA PT itu (`report_basis.kode_kas` tanpa akun rekening: bawaan + pemetaan + riwayat) → jurnal tanpa dokumen
    kas ini ditandai `ref.kas_belum_tertaut` (mis. ongkir retur dibayar dari akun kas lama)."""
    from services import cash_account_mode as _mode
    if not entity_id or not await _mode.aktif(entity_id):
        return False
    from services import report_basis as _rb
    lama = await _rb.kode_kas(entity_id) - await kode_akun_rekening(entity_id)
    return any(c in lama for c in codes)


async def _cash_account(txn: Dict[str, Any], entity_id: str = "") -> str:
    """Akun kas dokumen kas `txn` = `akun_kas(PT buku jurnal, rekening, jenis kas)`. `entity_id` = PT buku jurnal
    (kosong → pemilik `owner_entity_id`, lalu PT dokumen kas). Rekening milik PT lain dari buku jurnalnya → akun lama."""
    ent = entity_id or txn.get("owner_entity_id") or txn.get("entity_id") or ""
    return await akun_kas(ent, txn.get("account_id") or "", txn.get("cash_type") or "")


# ═════════════════════════════════════════════════════════════════════════════
#  CHART OF ACCOUNTS (master)
# ═════════════════════════════════════════════════════════════════════════════

async def seed_default_coa() -> int:
    """Pastikan bagan akun baku tersedia (idempotent — hanya tambah yg belum ada).

    Akun template (`entity_id=None`) berlaku sebagai default lintas-PT. Setiap
    PT boleh membuat akun tambahan atau override nama/status via field `entity_id`
    (lihat M-3 CoA per-PT). Posting JE tetap resolve by-code global.
    """
    existing = {a["code"] for a in await db.gl_accounts.find(
        {"entity_id": {"$in": [None, ""]}}, {"_id": 0, "code": 1}).to_list(2000)}
    to_add = []
    for code, name, atype, parent, postable in DEFAULT_COA:
        if code in existing:
            continue
        to_add.append({
            "id": new_id("gla"),
            "code": code,
            "name": name,
            "type": atype,
            "normal_balance": normal_balance(atype),
            "parent_code": parent,
            "is_postable": bool(postable),
            "is_active": True,
            "system": True,           # akun baku — tak boleh dihapus
            "currency": "IDR",
            "description": "",
            "entity_id": None,        # M-3 — None = template global (SHARED)
            "created_at": now_iso(),
            "updated_at": now_iso(),
        })
    if to_add:
        await db.gl_accounts.insert_many(to_add)
    return len(to_add)


async def list_accounts(active_only: bool = False,
                        entity_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Daftar akun.
    - Tanpa `entity_id` → HANYA template global (entity_id=None).
    - Dengan `entity_id` → effective view: override PT (kalau ada) menang atas
      template global per `code`; akun khusus PT (code hanya ada di override) juga
      ikut muncul. Tidak menyentuh akun PT lain.
    """
    q: Dict[str, Any] = {}
    if active_only:
        q["is_active"] = True
    if entity_id:
        # Ambil template global + override untuk entity ini; dedupe by-code, override wins.
        q_or = [{"entity_id": {"$in": [None, ""]}}, {"entity_id": entity_id}]
        rows = await db.gl_accounts.find({**q, "$or": q_or}, {"_id": 0}).to_list(4000)
        merged: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            code = r.get("code", "")
            if not code:
                continue
            eid = r.get("entity_id")
            if code not in merged:
                merged[code] = r
            else:
                # Override wins bila entity_id cocok dengan yang diminta.
                if eid == entity_id:
                    merged[code] = r
        result = list(merged.values())
    else:
        q["entity_id"] = {"$in": [None, ""]}
        result = await db.gl_accounts.find(q, {"_id": 0}).to_list(2000)
    # FASE E-4 (E4.4) — sebutkan ASAL setiap baris. Tanpa ini layar CoA tidak bisa
    # membedakan "akun ini memang milik badan usaha saya" dari "akun ini warisan
    # template grup", padahal keduanya tampil identik dan konsekuensinya beda:
    # menonaktifkan yang pertama hanya kena satu badan usaha, yang kedua kena semua.
    # PK-36 (IC-06) — tanda akun kontrol & boleh-tidaknya jurnal manual, dari pengaturan dan pemetaan PT ini (tanpa PT =
    # lapisan global). Layar memakai `manual_allowed` untuk pilihan akun jurnal manual / reklas suspense.
    from services.config_resolver import value_of
    from services import gl_mapping_registry as _reg, gl_mapping_service as _glm
    kontrol = await _glm.control_accounts(entity_id)
    tolak = await value_of("gl.jurnal_manual_akun_kontrol", {"entity_id": entity_id or ""}) != "izinkan"
    pihak = await _glm.party_accounts(entity_id)   # G6-D T6 — layar jurnal manual meminta pihak untuk akun ini
    for row in result:
        info = pihak.get(row.get("code", "")) or {}
        row["party_types"] = list(info.get("types") or ())
        row["party_required"] = bool(info.get("wajib"))
        own = entity_id and row.get("entity_id") == entity_id
        row["entity_scope"] = "entity" if own else "global"
        row["source_label"] = "Badan usaha ini" if own else "Global"
        row["is_entity_override"] = bool(own)
        ledger = kontrol.get(row.get("code", ""), "")
        row["is_control"] = bool(ledger)
        row["control_ledger"] = ledger
        row["control_ledger_label"] = _reg.CONTROL_LEDGERS[ledger]["label"] if ledger else ""
        row["manual_allowed"] = not (ledger and tolak)
    result.sort(key=lambda a: a.get("code", ""))
    return result


async def get_account(code: str,
                      entity_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Ambil 1 akun by-code. Kalau `entity_id` diberikan, override PT diutamakan;
    fallback ke template global."""
    if entity_id:
        override = await db.gl_accounts.find_one(
            {"code": code, "entity_id": entity_id}, {"_id": 0})
        if override:
            return override
    return await db.gl_accounts.find_one(
        {"code": code, "entity_id": {"$in": [None, ""]}}, {"_id": 0})


async def create_account(payload, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Buat akun. `entity_id=None` = akun template global; `entity_id=<id>` =
    akun khusus PT (bisa akun baru atau override akun template dengan `code` sama).
    Duplicate check: unique per `(code, entity_id)`."""
    code = (payload.code or "").strip()
    name = (payload.name or "").strip()
    atype = (payload.type or "").strip()
    if not code or not name:
        raise ValueError("Kode dan nama akun wajib diisi.")
    if atype not in ACCOUNT_TYPES:
        raise ValueError(f"Tipe akun harus salah satu: {', '.join(ACCOUNT_TYPES)}")
    scope_q: Dict[str, Any] = {"code": code}
    if entity_id:
        scope_q["entity_id"] = entity_id
    else:
        scope_q["entity_id"] = {"$in": [None, ""]}
    if await db.gl_accounts.find_one(scope_q, {"_id": 0}):
        scope_note = f" untuk PT {entity_id}" if entity_id else " (template global)"
        raise ValueError(f"Kode akun '{code}' sudah dipakai{scope_note}.")
    if payload.parent_code:
        parent = await db.gl_accounts.find_one(
            {"code": payload.parent_code, "entity_id": {"$in": [None, "", entity_id]}},
            {"_id": 0})
        if not parent:
            raise ValueError("Akun induk tidak ditemukan.")
    doc = {
        "id": new_id("gla"),
        "code": code,
        "name": name,
        "type": atype,
        "normal_balance": normal_balance(atype),
        "parent_code": (payload.parent_code or "").strip(),
        "is_postable": bool(payload.is_postable if payload.is_postable is not None else True),
        "is_active": True,
        "system": False,
        "currency": payload.currency or "IDR",
        "description": (payload.description or "").strip(),
        "entity_id": entity_id or None,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.gl_accounts.insert_one(doc)
    return safe_doc(doc)


class AccountInUseError(ValueError):
    """PK-18 (GL-02) — akun yang masih dipakai pemetaan atau masih bersaldo tidak boleh dinonaktifkan (router → 409)."""


async def _tolak_akun_rekening_dipakai(acc: Dict[str, Any], aksi: str) -> None:
    """Kas & Bank 1 — akun buku besar rekening (ber-`bank_account_id`) yang masih ditautkan rekeningnya tidak boleh
    dihapus / dinonaktifkan: jurnal kas rekening itu akan gagal. `AccountInUseError` (router → 409)."""
    rid = (acc or {}).get("bank_account_id") or ""
    if not rid:
        return
    rek = await db.bank_accounts.find_one({"id": rid, "gl_account_code": acc.get("code")}, {"_id": 0, "name": 1})
    if rek:
        raise AccountInUseError(f"Akun {acc.get('code')} adalah akun buku besar rekening {rek.get('name') or rid} "
                                f"dan tidak bisa {aksi}.")


async def assert_can_deactivate(code: str, entity_id: Optional[str] = None) -> None:
    """PK-18 — tolak menonaktifkan akun yang (1) menjadi hasil Pemetaan Akun (`gl_mapping_service.account_for`) untuk
    salah satu kebutuhan `gl_mapping_registry.ENTRIES` pada PT itu — tanpa `entity_id`: bawaan global dan tiap PT yang
    tidak punya baris akun sendiri berkode sama; atau (2) bersaldo: Σ debit − Σ kredit jurnal tidak-void akun itu pada
    PT itu (tanpa `entity_id`: semua PT) ≠ 0 dalam sen. Akun nonaktif membuat setiap jurnal yang memakainya gagal."""
    from services import gl_mapping_registry as _reg, gl_mapping_service as _glm
    if entity_id:   # Kas & Bank 1 — akun buku besar rekening yang masih dipakai rekeningnya
        await _tolak_akun_rekening_dipakai(await db.gl_accounts.find_one(
            {"code": code, "entity_id": entity_id}, {"_id": 0}) or {}, "dinonaktifkan")
    nama = ((await effective_accounts([code], entity_id)).get(code) or {}).get("name", "")
    label = f"{code} {nama}".strip()
    if entity_id:
        pts: List[Optional[str]] = [entity_id]
    else:
        sendiri = {a.get("entity_id") for a in await db.gl_accounts.find(
            {"code": code, "entity_id": {"$nin": [None, ""]}}, {"_id": 0, "entity_id": 1}).to_list(500)}
        pts = [None] + [e["id"] for e in await db.business_entities.find({}, {"_id": 0, "id": 1}).to_list(500)
                        if e.get("id") not in sendiri]
    for eid in pts:
        for entry in _reg.ENTRIES:
            if await _glm.account_for(entry["key"], eid) == code:
                raise AccountInUseError(f"Akun {label} masih dipakai pemetaan akun \"{entry['label']}\". "
                                        f"Ganti pemetaannya dulu di Pemetaan Akun.")
    q: Dict[str, Any] = {"lines.account_code": code, "status": {"$ne": "void"}}
    if entity_id:
        q["entity_id"] = entity_id
    sen = 0
    async for je in db.journal_entries.find(q, {"_id": 0, "lines": 1}):
        for ln in je.get("lines") or []:
            if ln.get("account_code") == code:
                sen += _sen(ln.get("debit")) - _sen(ln.get("credit"))
    if sen != 0:
        raise AccountInUseError(f"Akun {label} masih bersaldo {rupiah(abs(sen) / 100)}. "
                                f"Pindahkan saldonya dulu sebelum dinonaktifkan.")


async def update_account(code: str, patch: Dict[str, Any],
                         entity_id: Optional[str] = None, *,
                         tolak_bila_dipakai: bool = False) -> Optional[Dict[str, Any]]:
    """Update akun. Kalau `entity_id` diberikan, target override PT (buat baru
    kalau belum ada — upsert override). Kalau tanpa `entity_id`, update akun
    template global. PK-18 — `tolak_bila_dipakai` (endpoint PATCH): menonaktifkan akun yang masih dipakai pemetaan
    atau bersaldo → `AccountInUseError` sebelum apa pun ditulis (fixture uji memanggil tanpa penanda ini)."""
    if tolak_bila_dipakai and patch.get("is_active") is False:
        cur = await get_account(code, entity_id=entity_id)
        if cur and cur.get("is_active") is not False:
            await assert_can_deactivate(code, entity_id)
    if tolak_bila_dipakai and patch.get("is_postable") is False and entity_id:
        # Kas & Bank 1 (tinjauan T1 M2) — akun rekening yang dijadikan akun induk membuat jurnal kas rekening gagal
        await _tolak_akun_rekening_dipakai(await db.gl_accounts.find_one(
            {"code": code, "entity_id": entity_id}, {"_id": 0}) or {}, "diubah menjadi akun induk")
    scope: Dict[str, Any] = {"code": code}
    if entity_id:
        scope["entity_id"] = entity_id
    else:
        scope["entity_id"] = {"$in": [None, ""]}
    acc = await db.gl_accounts.find_one(scope, {"_id": 0})
    if not acc and entity_id:
        # Belum ada override untuk PT ini → buat baru berbasis template global.
        template = await db.gl_accounts.find_one(
            {"code": code, "entity_id": {"$in": [None, ""]}}, {"_id": 0})
        if not template:
            return None
        override = {**template, "id": new_id("gla"), "entity_id": entity_id,
                    "system": False, "created_at": now_iso(), "updated_at": now_iso()}
        override.pop("_id", None)
        await db.gl_accounts.insert_one(override)
        acc = override
    if not acc:
        return None
    upd: Dict[str, Any] = {}
    for k in ["name", "description", "parent_code"]:
        if patch.get(k) is not None:
            upd[k] = str(patch[k]).strip()
    if patch.get("is_active") is not None:
        upd["is_active"] = bool(patch["is_active"])
    if patch.get("is_postable") is not None and not acc.get("system"):
        upd["is_postable"] = bool(patch["is_postable"])
    upd["updated_at"] = now_iso()
    await db.gl_accounts.update_one({"id": acc["id"]}, {"$set": upd})
    return await db.gl_accounts.find_one({"id": acc["id"]}, {"_id": 0})


async def delete_account(code: str, entity_id: Optional[str] = None) -> None:
    """Hapus akun. Untuk akun template global (entity_id=None) tidak boleh sistem.
    Untuk override PT, hanya menghapus override (template tetap). PK-36 (GL-10): akun khusus PT yang dipakai jurnal
    PT itu, dan akun yang masih dipetakan di Pemetaan Akun, tidak bisa dihapus."""
    scope: Dict[str, Any] = {"code": code}
    if entity_id:
        scope["entity_id"] = entity_id
    else:
        scope["entity_id"] = {"$in": [None, ""]}
    acc = await db.gl_accounts.find_one(scope, {"_id": 0})
    if not acc:
        raise ValueError("Akun tidak ditemukan.")
    if acc.get("system") and not entity_id:
        raise ValueError("Akun baku sistem tidak dapat dihapus (boleh dinonaktifkan).")
    await _tolak_akun_rekening_dipakai(acc, "dihapus")   # Kas & Bank 1
    # PK-36 (GL-10) — baris PT: (1) ada templat berkode sama → hanya penimpa, hapus boleh (laporan kembali ke templat);
    # (2) akun khusus PT → tolak bila dipakai jurnal PT itu; (3) templat maupun akun khusus PT → tolak bila masih
    # dipetakan (Pemetaan Akun). Pemetaan diperiksa dulu: pesannya bisa ditindaklanjuti (ganti pemetaan).
    penimpa = bool(entity_id) and bool(await db.gl_accounts.find_one(
        {"code": code, "entity_id": {"$in": [None, ""]}}, {"_id": 0, "id": 1}))
    if not penimpa:
        from services import gl_mapping_registry as _reg, gl_mapping_service as _glm
        lapisan: Dict[str, Any] = {"entity_id": {"$in": ["", None, entity_id]}} if entity_id else {}
        dipetakan = await db[_glm.COLL].find({"account_code": code, **lapisan}, {"_id": 0, "key": 1}).to_list(100)
        if dipetakan:
            label = ", ".join(sorted({(_reg.BY_KEY.get(m["key"]) or {}).get("label", m["key"]) for m in dipetakan}))
            raise ValueError(f"Akun {code} sedang dipakai di Pemetaan Akun ({label}). Ganti pemetaannya dulu.")
    if entity_id and not penimpa:
        used = await db.journal_entries.count_documents(
            {"entity_id": entity_id, "lines.account_code": code, "status": {"$ne": "void"}})
        if used:
            raise ValueError(f"Akun {code} dipakai pada {used} jurnal PT ini, jadi tidak bisa dihapus. "
                             f"Nonaktifkan saja bila tidak dipakai lagi.")
    # Cegah hapus bila dipakai jurnal (template global; override PT boleh dilepas karena kode templat tetap ada).
    if not entity_id:
        used = await db.journal_entries.count_documents(
            {"lines.account_code": code, "status": {"$ne": "void"}}
        )
        if used:
            raise ValueError(f"Akun dipakai pada {used} jurnal — tidak dapat dihapus.")
        child = await db.gl_accounts.count_documents(
            {"parent_code": code, "entity_id": {"$in": [None, ""]}})
        if child:
            raise ValueError("Akun memiliki sub-akun — hapus/abaikan sub-akun dahulu.")
    await db.gl_accounts.delete_one({"id": acc["id"]})


# ═════════════════════════════════════════════════════════════════════════════
#  JOURNAL ENTRIES (general ledger)
# ═════════════════════════════════════════════════════════════════════════════

def _norm_lines(raw_lines: List[Dict[str, Any]], names: Dict[str, str]) -> List[Dict[str, Any]]:
    out = []
    for ln in raw_lines:
        code = str(ln.get("account_code", "")).strip()
        debit = round(float(ln.get("debit", 0) or 0), 2)
        credit = round(float(ln.get("credit", 0) or 0), 2)
        norm = {
            "account_code": code,
            "account_name": names.get(code, ln.get("account_name", "")),
            "debit": debit,
            "credit": credit,
            "description": str(ln.get("description", "") or "").strip(),
        }
        # Digitalisasi Sukacita — bawa metadata voucher opsional bila ada. G6-D — bidang pihak baris (pemanggil / cap).
        for extra in ("job", "memo", "tax_code", "mapping_key", "po_id", *PIHAK_FIELDS):
            if ln.get(extra) not in (None, ""):
                norm[extra] = ln.get(extra)
        out.append(norm)
    return out


# ─── G6-D (kartu pihak Bagian 4, E8) — ID pihak di baris akun pihak, dicap di pintu posting ──────────────────────────
PIHAK_FIELDS = ("party_type", "party_id", "party_src", "party_status")
#: Jurnal yang tidak dicap: penutup periode (memindah saldo laba-rugi, bukan transaksi pihak).
TANPA_CAP_PIHAK = frozenset({"closing"})
K_PIHAK_WAJIB = "gl.pihak_wajib_akun_kontrol"
PESAN_TANPA_PIHAK = ("Baris akun {kode} ({akun}) belum punya {jenis}: {jenis} tidak ditemukan dari dokumen sumbernya. "
                     "Pengaturan PT ini menolak jurnal tanpa pihak — lengkapi dokumennya, lalu ulangi dari daftar "
                     "jurnal gagal di menu Keuangan.")


def _tanpa_bidang_pihak(ln: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in ln.items() if k not in PIHAK_FIELDS}


async def _cap_pihak(norm: List[Dict[str, Any]], *, source_type: str, source_id: str,
                     ref: Optional[Dict[str, Any]], entity_id: str,
                     cache: Optional[Dict[Tuple[str, str], Any]] = None,
                     pesan: str = "") -> List[Dict[str, Any]]:
    """G6-D T3 — baris akun pihak (`gl_mapping_service.party_accounts`) diberi `party_type`/`party_id`/`party_src`/
    `party_status` lewat SATU pemeta (`party_resolver.cap_baris`); bidang pihak di akun lain dibuang. Pemeta yang gagal
    tidak pernah menggagalkan posting (baris wajib → `belum`). Pengaturan `gl.pihak_wajib_akun_kontrol` = `tolak` →
    baris WAJIB `belum` = `JournalValidationError` (dokumen → Posting Gagal; `campuran`/`tak_terdaftar` tidak ditolak).

    Putaran 1 (ketetapan pemimpin, tinjauan T3 I1) — jurnal PEMBALIK (`ref.reverses_entry_id`, satu jalur PK-10) TIDAK
    ditolak `tolak`: barisnya mewarisi pihak & status baris asal (`cap_baris(warisan=True)`); pembalikan yang dibolehkan
    PK-36 dan batal dokumen atas jurnal ber-baris `belum` tetap terjurnal (`belum` tetap dihitung cek harian). `cache` =
    dokumen yang sudah dimuat pemanggil (mis. PERIKSA kas sebelum kasnya tersimpan)."""
    if source_type in TANPA_CAP_PIHAK:
        return [_tanpa_bidang_pihak(ln) for ln in norm]
    from services import gl_mapping_registry as _reg, gl_mapping_service as _glm, party_resolver as _pr
    try:
        akun = await _glm.party_accounts(entity_id)
    except Exception:  # noqa: BLE001 — pembaca pemetaan gagal: jurnal tetap terbit tanpa cap
        return [_tanpa_bidang_pihak(ln) for ln in norm]
    if not any(ln["account_code"] in akun for ln in norm):
        return [_tanpa_bidang_pihak(ln) for ln in norm]
    je = {"source_type": source_type, "source_id": source_id, "ref": ref or {}, "entity_id": entity_id, "lines": norm}
    pembalik = bool((ref or {}).get("reverses_entry_id"))
    try:
        lines = await _pr.cap_baris(je, akun, cache if cache is not None else {}, warisan=pembalik)
    except Exception:  # noqa: BLE001 — sabuk pengaman: `cap_baris` sendiri tidak melempar
        lines = []
        for ln in norm:
            info = akun.get(ln["account_code"])
            b = _tanpa_bidang_pihak(ln)
            if info and info.get("wajib"):
                b["party_status"] = "belum"
            lines.append(b)
    belum = [ln for ln in lines
             if ln.get("party_status") == "belum" and (akun.get(ln["account_code"]) or {}).get("wajib")]
    if belum and not pembalik:
        from services.config_resolver import value_of
        if await value_of(K_PIHAK_WAJIB, {"entity_id": entity_id}) == "tolak":
            ln = belum[0]
            info = akun[ln["account_code"]]
            raise JournalValidationError((pesan or PESAN_TANPA_PIHAK).format(
                kode=ln["account_code"], akun=_reg.require(info["key"])["label"].lower(),
                jenis=info["types"][0] if len(info["types"]) == 1 else "pihak"))
    return lines


# ─── G6-D T6 — jurnal manual: baris akun pihak memilih pihak milik PT itu ─────────────────────────────────────────────
NAMA_JENIS_PIHAK = {"pelanggan": "pelanggan", "pemasok": "pemasok atau mitra makloon", "karyawan": "karyawan"}


async def pihak_milik_pt(party_type: str, party_id: str, entity_id: str) -> Optional[Dict[str, Any]]:
    """`{id, name, code, jenis}` bila pihak terdaftar dan boleh dipakai di buku PT itu, selain itu None.

    Pelanggan: pemilik data PT itu, atau sudah bersaldo piutang tersimpan di PT itu (`customer_balances`). Pemasok:
    pemasok aktif yang bukan PT grup (antar-PT lewat dokumen antar-PT), atau mitra makloon aktif. Karyawan: karyawan
    PT itu (master `entity_id` atau penugasan sah `hr_employee_assignments`) yang belum keluar (`KARYAWAN_KELUAR`)."""
    pid = str(party_id or "").strip()
    if not pid:
        return None
    if party_type == "pelanggan":
        c = await db.customers.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "code": 1, "entity_id": 1,
                                                      "status": 1})
        if not c or c.get("status") in ("inactive", "merged"):   # putaran 1; PLG-T11 — digabung juga ditolak — sama dengan saringan `pilihan_pihak`
            return None
        if c.get("entity_id") != entity_id and not await db.customer_balances.find_one(
                {"customer_id": pid, "entity_id": entity_id}, {"_id": 1}):
            return None
        return {"id": pid, "name": c.get("name") or "", "code": c.get("code") or "", "jenis": "pelanggan"}
    if party_type == "pemasok":
        s = await db.suppliers.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "code": 1, "status": 1,
                                                      "partner_kind": 1, "group_entity_id": 1})
        if s:
            if s.get("status") == "inactive" or s.get("partner_kind") == "entity" or s.get("group_entity_id"):
                return None
            return {"id": pid, "name": s.get("name") or "", "code": s.get("code") or "", "jenis": "pemasok"}
        m = await db.makloons.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "code": 1, "status": 1})
        if m and str(m.get("status") or "active") not in ("inactive", "nonaktif"):
            return {"id": pid, "name": m.get("name") or "", "code": m.get("code") or "", "jenis": "makloon"}
        return None
    if party_type == "karyawan":
        # Putaran 1 (tinjauan T6 I1) — karyawan PT itu (master `entity_id` ATAU penugasan sah di PT itu; aturan yang
        # sama dengan reimbursement & masukan gaji) yang masih aktif.
        from services.cash_count_service import KARYAWAN_KELUAR
        from services.reimbursement_service import _karyawan_di_pt
        e = await db.hr_employees.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "full_name": 1,
                                                         "code": 1, "entity_id": 1, "status": 1})
        if not e or (e.get("status") or "") in KARYAWAN_KELUAR or not await _karyawan_di_pt(e, entity_id):
            return None
        return {"id": pid, "name": e.get("name") or e.get("full_name") or "", "code": e.get("code") or "",
                "jenis": "karyawan"}
    return None


async def _periksa_pihak_manual(lines: List[Dict[str, Any]], entity_id: str) -> List[Dict[str, Any]]:
    """G6-D T6 — baris akun pihak WAJIB jurnal manual harus memilih pihak berjenis akun itu yang terdaftar di PT itu
    (`ValueError` → 400); baris akun pihak opsional boleh tanpa pihak (bila diisi tetap diperiksa). Pihak dicap
    `party_src="pemanggil"`; bidang pihak di akun bukan pihak dibuang."""
    from services import gl_mapping_registry as _reg, gl_mapping_service as _glm
    akun = await _glm.party_accounts(entity_id)
    out: List[Dict[str, Any]] = []
    for ln in lines:
        b = _tanpa_bidang_pihak(ln)
        info = akun.get(ln["account_code"])
        jenis_baris, pid = str(ln.get("party_type") or ""), str(ln.get("party_id") or "").strip()
        if not info:
            out.append(b)
            continue
        label = _reg.require(info["key"])["label"].lower()
        nama = " atau ".join(NAMA_JENIS_PIHAK[t] for t in info["types"])
        if not pid or jenis_baris not in info["types"]:
            if info.get("wajib") or pid:
                raise ValueError(f"Baris akun {ln['account_code']} ({label}) wajib memilih {nama} — piutang, hutang, "
                                 "uang muka, dan titipan dicatat per pihak.")
            out.append(b)
            continue
        if not await pihak_milik_pt(jenis_baris, pid, entity_id):
            raise ValueError(f"{NAMA_JENIS_PIHAK[jenis_baris].capitalize()} yang dipilih di baris akun "
                             f"{ln['account_code']} tidak terdaftar di PT ini. Pilih dari daftar pihak PT ini.")
        out.append({**b, "party_type": jenis_baris, "party_id": pid, "party_src": "pemanggil", "party_status": "ada"})
    return out


async def pilihan_pihak(party_type: str, entity_id: str, q: str = "", batas: int = 30) -> List[Dict[str, Any]]:
    """G6-D T6 — pilihan pihak untuk baris jurnal manual (`GET /gl/party-options`): ≤ `batas` pihak berjenis itu yang
    lolos `pihak_milik_pt` di PT itu, dicari pada nama/kode."""
    import re as _re
    cari = _re.escape((q or "").strip())
    rx = {"$regex": cari, "$options": "i"} if cari else None
    out: List[Dict[str, Any]] = []
    if party_type == "pelanggan":
        ids = {b["customer_id"] async for b in db.customer_balances.find({"entity_id": entity_id},
                                                                         {"_id": 0, "customer_id": 1})}
        flt: Dict[str, Any] = {"$or": [{"entity_id": entity_id}, {"id": {"$in": sorted(ids)}}],
                               "status": {"$ne": "inactive"}}
        if rx:
            flt = {"$and": [flt, {"$or": [{"name": rx}, {"code": rx}]}]}
        async for c in db.customers.find(flt, {"_id": 0, "id": 1, "name": 1, "code": 1}).sort("name", 1).limit(batas):
            out.append({"id": c["id"], "name": c.get("name") or "", "code": c.get("code") or "", "jenis": "pelanggan"})
        return out
    if party_type == "pemasok":
        flt = {"status": {"$ne": "inactive"}, "partner_kind": {"$ne": "entity"},
               "group_entity_id": {"$in": [None, ""]}}
        if rx:
            flt = {"$and": [flt, {"$or": [{"name": rx}, {"code": rx}]}]}
        async for s in db.suppliers.find(flt, {"_id": 0, "id": 1, "name": 1, "code": 1}).sort("name", 1).limit(batas):
            out.append({"id": s["id"], "name": s.get("name") or "", "code": s.get("code") or "", "jenis": "pemasok"})
        flt_m: Dict[str, Any] = {"status": {"$nin": ["inactive", "nonaktif"]}}
        if rx:
            flt_m["name"] = rx
        async for m in db.makloons.find(flt_m, {"_id": 0, "id": 1, "name": 1, "code": 1}).sort("name", 1) \
                .limit(max(batas - len(out), 0)):
            out.append({"id": m["id"], "name": m.get("name") or "", "code": m.get("code") or "", "jenis": "makloon"})
        return out
    if party_type == "karyawan":
        from services.cash_count_service import KARYAWAN_KELUAR
        tugas = [a["employee_id"] async for a in db.hr_employee_assignments.find(
            {"entity_id": entity_id, "status": "approved"}, {"_id": 0, "employee_id": 1}) if a.get("employee_id")]
        flt = {"status": {"$nin": list(KARYAWAN_KELUAR)},
               "$or": [{"entity_id": entity_id}, {"id": {"$in": sorted(set(tugas))}}]}
        if rx:
            flt = {"$and": [flt, {"$or": [{"name": rx}, {"full_name": rx}, {"code": rx}]}]}
        async for e in db.hr_employees.find(flt, {"_id": 0, "id": 1, "name": 1, "full_name": 1, "code": 1}) \
                .sort("name", 1).limit(batas):
            out.append({"id": e["id"], "name": e.get("name") or e.get("full_name") or "",
                        "code": e.get("code") or "", "jenis": "karyawan"})
        return out
    raise ValueError("Jenis pihak tidak dikenal (pelanggan, pemasok, atau karyawan).")


async def _account_names(codes: List[str], entity_id: Optional[str] = None) -> Dict[str, str]:
    """Nama akun by-code — dari template global (posting-agnostik terhadap PT).

    Kas & Bank 1 — akun rekening (akun khusus PT ber-`bank_account_id`) tidak punya template global: namanya diambil
    dari bagan akun PT itu, PT sudah memakai akun per rekening atau belum (jurnal pindah saldo Tugas 3 bisa terbit
    sebelum PT menyala; tinjauan T1 M4). Akun khusus PT lainnya tetap tanpa nama di baris (seperti sebelumnya)."""
    rows = await db.gl_accounts.find(
        {"code": {"$in": list(set(codes))}, "entity_id": {"$in": [None, ""]}},
        {"_id": 0, "code": 1, "name": 1}).to_list(2000)
    names = {r["code"]: r["name"] for r in rows}
    hilang = sorted({c for c in codes if c and c not in names})
    if hilang and entity_id:
        async for a in db.gl_accounts.find({"code": {"$in": hilang}, "entity_id": entity_id,
                                            "bank_account_id": {"$nin": [None, ""]}},
                                           {"_id": 0, "code": 1, "name": 1}):
            names[a["code"]] = a.get("name", "")
    return names


# ─── FASE G-5 — Hard-lock periode tertutup (unlock berotoritas) ──────────────
class JurnalSudahTercatat(ValueError):
    """G1-I — jurnal ber-`sekali` sudah ditulis orang lain (kuncinya kedaluwarsa selagi dipakai); router → 409."""


class ClosedPeriodError(ValueError):
    """Posting ke periode tertutup tanpa jendela unlock aktif — pesan siap tampil (ID)."""


async def enforce_closed_period_guard(entity_id: str, date: str, *,
                                      source_type: str = "",
                                      can_backdate: bool = True) -> Optional[Dict[str, Any]]:
    """FASE G-5 — jaga agar tak ada jurnal MUNDUR menyusup ke periode `closed`.

    - `source_type == "closing"` → dilewati (jurnal penutup MEMANG di dalam periode).
    - Tanggal di luar periode tertutup → return None (posting normal, tanpa tanda).
    - Periode tertutup + ADA jendela unlock aktif → return dokumen `plu` (caller
      WAJIB menandai `backdated_in_unlock` dan mendaftarkan JE-nya).
    - Periode tertutup TANPA jendela unlock aktif → raise ClosedPeriodError.
    - Periode dibuka tapi `can_backdate=False` (tak punya izin) → raise ClosedPeriodError.
    """
    if source_type == "closing":
        return None
    if not date or not entity_id:
        return None
    from services.book_date import tanggal_buku   # PK-37 (GL-05) — tanggal buku WIB, bukan potong 10 huruf stempel UTC
    d = tanggal_buku(date)
    from services import closing_service as _cs
    st = await _cs.status_for_date(d, entity_id)
    if not st.get("closed"):
        return None
    label = st.get("period_label", st.get("period_key", d))
    from services import period_unlock_service as _pus
    plu = await _pus.find_active_unlock(entity_id, d)
    if not plu:
        raise ClosedPeriodError(
            f"Periode {label} sudah DITUTUP (terkunci). Jurnal bertanggal {d} baru bisa masuk sesudah periodenya dibuka "
            f"sementara. {await _pus.cara_membuka(entity_id)}")
    if not can_backdate:
        raise ClosedPeriodError(
            f"Periode {label} sedang dibuka, tetapi Anda tidak memiliki izin "
            f"'period.backdate' untuk memposting jurnal mundur.")
    return plu


class JournalValidationError(ValueError):
    """FN-15 — jurnal ditolak di pintu insert (tidak seimbang / angka / akun tidak layak)."""


# ─── PK-36 (IC-06) — akun kontrol hanya berubah lewat dokumennya ─────────────────────────────────────────────────────
class ControlAccountError(JournalValidationError):
    """PK-36 — jurnal manual / reklas suspense / pembalikan manual menyentuh akun kontrol (router → 422)."""

    def __init__(self, message: str, *, code: str, ledger: str) -> None:
        super().__init__(message)
        self.code = code
        self.ledger = ledger


async def assert_no_control_accounts(codes: List[str], entity_id: Optional[str], *, aksi: str,
                                     jurnal: Optional[Dict[str, Any]] = None) -> None:
    """PK-36 — tolak bila salah satu `codes` akun kontrol PT itu (pengaturan `gl.jurnal_manual_akun_kontrol` = tolak).

    `aksi`: "jurnal_manual" · "reklas_suspense" · "pembalikan_manual" (`jurnal` = jurnal asal, untuk pesannya).
    Tidak dipasang di `_insert_entry`: jurnal otomatis dokumen tetap bebas menulis akun kontrol (02 §1 P10)."""
    from services.config_resolver import value_of
    from services import gl_mapping_registry as _reg, gl_mapping_service as _glm
    if await value_of("gl.jurnal_manual_akun_kontrol", {"entity_id": entity_id or ""}) == "izinkan":
        return
    kontrol = await _glm.control_accounts(entity_id)
    kena = sorted({c for c in codes if c in kontrol})
    if not kena:
        return
    code = kena[0]
    ledger = kontrol[code]
    info = _reg.CONTROL_LEDGERS[ledger]
    if aksi == "pembalikan_manual":
        je = jurnal or {}
        msg = (f"Jurnal {je.get('number') or je.get('id', '')} berasal dari "
               f"{journal_source_label(je.get('source_type'))} dan menyentuh akun kontrol {info['label']}. "
               f"Batalkan atau koreksi dokumen sumbernya; pembalikan manual ditolak.")
    else:
        nama = ((await effective_accounts([code], entity_id)).get(code) or {}).get("name", "")
        msg = (f"Akun {code}{f' · {nama}' if nama else ''} adalah akun kontrol {info['label']} dan tidak menerima "
               f"jurnal manual. Koreksi lewat {info['dokumen']}.")
    raise ControlAccountError(msg, code=code, ledger=ledger)


async def assert_bukan_akun_rekening(codes: List[str], accounts: Dict[str, Dict[str, Any]], *,
                                     jurnal: Optional[Dict[str, Any]] = None) -> None:
    """Kas & Bank 1 — tolak jurnal manual ke akun rekening (akun bagan PT ber-`bank_account_id`, `accounts` = bagan
    akun efektif PT buku jurnal) dengan kalimat siap tampil (`ValueError` → router 400). `jurnal` diisi = pembalikan
    manual jurnal itu (tinjauan T1 I3): saldo akun rekening hanya berubah lewat dokumen kasnya (batal kas)."""
    for c in codes:
        rid = (accounts.get(c) or {}).get("bank_account_id") or ""
        if rid:
            rek = await db.bank_accounts.find_one({"id": rid}, {"_id": 0, "name": 1}) or {}
            nama = rek.get("name") or accounts[c].get("name") or rid
            if jurnal is not None:
                raise ValueError(f"Jurnal {jurnal.get('number') or jurnal.get('id', '')} menyentuh akun {c}, akun "
                                 f"rekening {nama}; balik lewat pembatalan dokumen kasnya, bukan pembalikan manual.")
            raise ValueError(f"Akun {c} adalah akun rekening {nama}; isi lewat kas atau Pindah Dana, bukan jurnal "
                             f"manual.")


async def effective_accounts(codes: Optional[List[str]] = None,
                             entity_id: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """FN-05/FN-06 — COA efektif satu entitas: template global + override/akun khusus entitas
    itu (override menang, deterministik). Tanpa entity_id → global saja (dimensi grup)."""
    q: Dict[str, Any] = {"$or": [{"entity_id": {"$in": [None, ""]}}]}
    if entity_id:
        q["$or"].append({"entity_id": entity_id})
    if codes is not None:
        q["code"] = {"$in": list(codes)}
    out: Dict[str, Dict[str, Any]] = {}
    for a in await db.gl_accounts.find(q, {"_id": 0}).to_list(5000):
        code = a.get("code")
        if code and (code not in out or (entity_id and a.get("entity_id") == entity_id)):
            out[code] = a
    return out


def _sen(x: Any) -> int:
    """PK-10 (GL-07) — rupiah → sen bulat. Seimbang dibandingkan dalam sen, bukan pecahan bertoleransi."""
    return int(round(float(x or 0) * 100))


async def _validate_entry_lines(norm: List[Dict[str, Any]], entity_id: Optional[str] = None) -> None:
    """FN-15 — validator pusat untuk SEMUA autopost & manual: angka finite, non-negatif,
    satu sisi per baris, seimbang setelah pembulatan, akun ada + aktif + boleh diposting."""
    import math
    if not norm:
        raise JournalValidationError("Jurnal tanpa baris")
    for ln in norm:
        d, c = ln["debit"], ln["credit"]
        if not (math.isfinite(d) and math.isfinite(c)):
            raise JournalValidationError(f"Nilai jurnal tidak valid (NaN/Infinity) pada akun {ln['account_code']}")
        if d < 0 or c < 0:
            raise JournalValidationError(f"Nilai jurnal negatif pada akun {ln['account_code']}")
        if d > 0 and c > 0:
            raise JournalValidationError(f"Baris akun {ln['account_code']} berisi debit DAN kredit sekaligus")
        if not ln["account_code"]:
            raise JournalValidationError("Baris jurnal tanpa kode akun")
    td = round(sum(ln["debit"] for ln in norm), 2)
    tc = round(sum(ln["credit"] for ln in norm), 2)
    sd, sc = sum(_sen(ln["debit"]) for ln in norm), sum(_sen(ln["credit"]) for ln in norm)
    if sd <= 0 or sd != sc:
        raise JournalValidationError(f"Jurnal tidak seimbang (debit {td:,.2f} ≠ kredit {tc:,.2f})")
    codes = sorted({ln["account_code"] for ln in norm})
    accs = await effective_accounts(codes, entity_id)  # FN-06 — resolver akun yang sama dgn laporan
    for code in codes:
        a = accs.get(code)
        if not a:
            raise JournalValidationError(f"Akun {code} tidak ada di bagan akun")
        if a.get("is_active") is False:
            raise JournalValidationError(f"Akun {code} nonaktif")
        if a.get("is_postable") is False:
            raise JournalValidationError(f"Akun {code} adalah akun induk (tidak boleh diposting)")


async def preflight_posting(entity_id: str, date: str = "") -> None:
    """P03 — cek periode SEBELUM efek bisnis ditulis (gagal cepat, tanpa state setengah jadi)."""
    from services.book_date import tanggal_buku   # PK-37 — kosong = hari ini di WIB
    await enforce_closed_period_guard(entity_id or DEFAULT_ENTITY_ID, tanggal_buku(date),
                                      source_type="preflight", can_backdate=True)


async def preflight_entry(*, lines: List[Dict[str, Any]], entity_id: str, date: str = "",
                          source_type: str = "preflight") -> None:
    """PK-05 — pemeriksaan yang SAMA dengan `_insert_entry` (pemetaan akun, normalisasi, validator, periode
    tertutup) tanpa nomor dan tanpa sisip. Dipanggil langkah PERIKSA aksi posting sebelum efek apa pun ditulis.
    Melempar `JournalValidationError` atau `ClosedPeriodError`."""
    from services import gl_mapping_service as _glm
    lines = await _glm.remap_lines(lines, entity_id or DEFAULT_ENTITY_ID, source_type)
    names = await _account_names([l["account_code"] for l in lines], entity_id)
    norm = [ln for ln in _norm_lines(lines, names) if ln["debit"] or ln["credit"]]
    await _validate_entry_lines(norm, entity_id)
    await enforce_closed_period_guard(entity_id or DEFAULT_ENTITY_ID, date or now_iso(),
                                      source_type=source_type, can_backdate=True)


def durable_fields(field: str = "gl_status") -> Dict[str, str]:
    """PK-18 — nama field penanda jurnal untuk `field` status: `gl_status` → `gl_error`/`gl_failed_at`/
    `journal_entry_id`; `void_gl_status` → `void_gl_error`/…; `steps.$.gl_status` → `steps.$.gl_error`/…"""
    pre = field[:-len("gl_status")] if field.endswith("gl_status") else f"{field}_"
    return {"status": field, "error": f"{pre}gl_error", "failed_at": f"{pre}gl_failed_at",
            "journal": f"{pre}journal_entry_id"}


async def post_durable(collection: str, doc_id: str, post: Callable[[], Awaitable[Any]], *,
                       source_type: str, source_id: str, field: str = "gl_status",
                       match: Optional[Dict[str, Any]] = None, raise_on_fail: bool = False,
                       tanpa_jurnal: bool = False) -> Dict[str, Any]:
    """PK-18 (GL-02, IV-04) — satu pintu tahan-gagal untuk jurnal dokumen apa pun (`02_STANDAR.md` §1 P1, langkah 4).

    `post` = fungsi tanpa argumen yang memanggil satu fungsi `post_*` (atau resep `posting_registry`). Urutan:
    (a) jalankan `post()`; (b) melempar → `<field>="failed"`, galat (≤ 300 huruf), waktu gagal; lempar ulang hanya bila
    `raise_on_fail`; (c) selesai → jurnal tidak-void ber-(`source_type`, `source_id`) ada → `posted` + id jurnalnya,
    tidak ada → `not_required` (fungsi posting sengaja tidak menjurnal, mis. nominal nol). Status ditulis dari HASIL,
    bukan dianggap berhasil. `match` = saringan tambahan untuk unsur larik (`{"steps.seq": 2}` dengan
    `field="steps.$.gl_status"`). `tanpa_jurnal` = kejadiannya sudah diputuskan tanpa jurnal (mode adaptasi): `post`
    tidak dipanggil, juga saat diulang sesudah mode dimatikan.
    → `{"gl_status", "gl_error", "journal_entry_id", "journal"}`."""
    f = durable_fields(field)
    flt = {"id": doc_id, **(match or {})}
    try:
        je = await post() if not tanpa_jurnal else None
    except Exception as exc:
        pesan = str(exc)[:300] or exc.__class__.__name__
        await db[collection].update_one(flt, {"$set": {f["status"]: "failed", f["error"]: pesan,
                                                       f["failed_at"]: now_iso(), "updated_at": now_iso()}})
        if raise_on_fail:
            raise
        return {"gl_status": "failed", "gl_error": pesan, "journal_entry_id": "", "journal": None}
    posted = je if isinstance(je, dict) and je.get("id") else await db.journal_entries.find_one(
        {"source_type": source_type, "source_id": source_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1})
    status = "posted" if posted else "not_required"
    jid = (posted or {}).get("id", "")
    await db[collection].update_one(flt, {"$set": {f["status"]: status, f["error"]: "", f["journal"]: jid,
                                                   "updated_at": now_iso()}})
    return {"gl_status": status, "gl_error": "", "journal_entry_id": jid,
            "journal": je if isinstance(je, dict) else None}


async def jurnal_hasil(hasil: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """G7-T2 — jurnal dari hasil `post_durable`, juga yang sudah terbit sebelum prosesnya mati (hasilnya lalu hanya id)."""
    return hasil["journal"] or (await db.journal_entries.find_one({"id": hasil["journal_entry_id"]}, {"_id": 0})
                                if hasil["journal_entry_id"] else None)


async def jurnal_pertama(kerja: Awaitable[Any], semua: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """G7-T2 — untuk isi `post_durable` yang pembaliknya (`reverse_document`) mengembalikan daftar: jurnal pertamanya yang menjadi
    penanda, seluruhnya ditaruh di `semua`. Yang sudah pernah dibalik mengembalikan pembaliknya yang lama, jadi aman diulang."""
    hasil = await kerja
    if semua is not None:
        semua.extend(hasil)
    return hasil[0] if hasil else None


async def post_cash_durable(txn: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """FN-07/FN-10/CX-04 — posting jurnal kas dengan status TERLIHAT di dokumen kas
    (`gl_status` posted|failed + galat). Idempotent; kegagalan dilempar ke pemanggil.
    PK-18 — pembungkus tipis `post_durable(..., raise_on_fail=True)`; perilakunya tidak berubah."""
    res = await post_durable("cash_transactions", txn["id"], lambda: _post_cash_transaction(txn),
                             source_type="cash_transaction", source_id=txn["id"], raise_on_fail=True)
    return res["journal"]


async def _insert_entry(*, lines: List[Dict[str, Any]], description: str, date: str,
                        source_type: str, source_id: str, entity_id: str,
                        created_by: str, source_label: str = "",
                        ref: Optional[Dict[str, Any]] = None, sekali: str = "",
                        isi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Insert jurnal seimbang. Caller MEMASTIKAN balance (helper auto-post).
    `ref` (opsional) = tautan dokumen induk, mis. {"order_id": ...} untuk jurnal per surat jalan.
    `sekali` (G1-I) = `_id` tetap untuk jurnal yang nilainya hasil "baca saldo lalu tulis selisihnya": penulis kedua
    ditolak basis data (`JurnalSudahTercatat`), juga di data lama yang indeks sumbernya tidak terpasang. `isi` = kolom
    tambahan yang ikut di tulisan yang sama."""
    from services import gl_mapping_service as _glm  # GL-01 — akun dari Pemetaan Akun
    lines = await _glm.remap_lines(lines, entity_id or DEFAULT_ENTITY_ID, source_type)
    names = await _account_names([l["account_code"] for l in lines], entity_id)
    norm = _norm_lines(lines, names)
    norm = [ln for ln in norm if ln["debit"] or ln["credit"] or ln["debit"] != ln["debit"]]  # buang baris 0/0
    await _validate_entry_lines(norm, entity_id)  # FN-15 — pintu kontrol, bukan tanggung jawab tiap caller
    # G6-D T3 — ID pihak per baris akun pihak (satu pemeta); `tolak` menolak di sini, sebelum nomor jurnal diambil.
    norm = await _cap_pihak(norm, source_type=source_type, source_id=source_id, ref=ref,
                            entity_id=entity_id or DEFAULT_ENTITY_ID)
    total_debit = round(sum(l["debit"] for l in norm), 2)
    total_credit = round(sum(l["credit"] for l in norm), 2)
    from services.book_date import tanggal_buku   # PK-37 (GL-05) — tanggal buku WIB 10 huruf; stempel di created_at
    book_date = tanggal_buku(date)
    number = await next_doc_number("journal_entries", "number", "JE-", entity_id=entity_id)
    doc = {
        "id": new_id("je"),
        "number": number,
        "date": book_date,
        "description": description,
        "source": source_type,
        "source_type": source_type,
        "source_id": source_id,
        "source_label": source_label,
        "lines": norm,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "status": "posted",
        "entity_id": entity_id or DEFAULT_ENTITY_ID,
        "created_by": created_by or "system",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    if ref:
        doc["ref"] = ref
    if isi:
        doc.update(isi)
    if sekali:
        doc["_id"] = sekali
    # AG-T5 — jurnal yang lahir dari permintaan kartu tindakan asisten (balik jurnal, kas bayar hutang/kas manual).
    from ai_card_context import card_field
    doc.update(card_field())
    # FASE G-5 — hard-lock periode tertutup + tandai jurnal mundur ber-unlock.
    plu = await enforce_closed_period_guard(
        doc["entity_id"], doc["date"], source_type=source_type, can_backdate=True)
    if plu:
        doc["backdated_in_unlock"] = plu["id"]
    try:
        await db.journal_entries.insert_one(doc)
    except Exception as exc:  # noqa: BLE001
        # PK-14 (W1) — jurnal aktif untuk sumber ini sudah ada (posting bersamaan): kembalikan yang ada, jangan melempar.
        # Duplikat pada `number` tetap dilempar.
        from indexes import is_duplicate_on
        kembar = source_id and is_duplicate_on(exc, "source_type", "source_id")
        if sekali and (kembar or (isinstance(exc, DuplicateKeyError) and await db.journal_entries.find_one(
                {"_id": sekali}, {"_id": 1}))):
            raise JurnalSudahTercatat(f"{description}: jurnalnya baru saja dicatat orang lain.") from exc
        if kembar:
            prior = await db.journal_entries.find_one(
                {"source_type": source_type, "source_id": source_id, "status": {"$in": ["posted", "draft"]}},
                {"_id": 0})
            if prior:
                return safe_doc(prior)
        raise
    if source_type != "closing":
        await _mark_stale_closings(doc["entity_id"], doc["date"])
        if plu:
            from services import period_unlock_service as _pus
            await _pus.register_backdated_je(plu["id"], doc["id"])
    return safe_doc(doc)


async def _mark_stale_closings(entity_id: str, date_iso: str) -> None:
    """F-9 — jurnal masuk ke periode yang sudah ditutup → penutupannya ditandai perlu ditutup ulang.
    P1-A (C1) — juga semua penutupan SESUDAH tanggal itu: jurnal di bulan terbuka yang lebih awal mengubah neraca mereka."""
    d = (date_iso or "")[:10]
    if not d or not entity_id:
        return
    # PK-11 — juga catatan yang SEDANG ditutup (`closing`): jurnal yang menyusup selama proses tidak hilang tanpa tanda.
    kena = {"entity_id": entity_id, "status": {"$in": ["closed", "closing"]}, "stale": {"$ne": True}, "end_date": {"$gte": d}}
    if not await db.period_closings.find_one(kena, {"_id": 1}):
        return
    for saring, sebab in (
            ({"start_date": {"$lte": d}}, f"Ada posting jurnal backdate ({d}) setelah periode ditutup"),
            ({"start_date": {"$gt": d}}, f"Ada jurnal bertanggal {d}, sebelum periode ini, yang masuk sesudah periode ditutup")):
        await db.period_closings.update_many(
            {**kena, **saring},
            {"$set": {"stale": True, "stale_at": now_iso(), "stale_reason": sebab, "updated_at": now_iso()}})


async def create_manual_entry(payload, actor: Dict[str, Any],
                              entity_id: Optional[str] = None,
                              can_backdate: bool = True, *,
                              hanya_periksa: bool = False,
                              disetujui: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Jurnal manual. KF-T6 — `hanya_periksa=True`: validasi + periksa periode SAJA (tanpa nomor, tanpa sisip) untuk
    usulan jurnal yang menunggu orang kedua; `disetujui` = penyetuju usulan (`approved_by` di jurnal; `actor` =
    pengusul sebagai `created_by`)."""
    raw = [ln.model_dump() if hasattr(ln, "model_dump") else dict(ln) for ln in (payload.lines or [])]
    if len(raw) < 2:
        raise ValueError("Jurnal minimal 2 baris (debit & kredit).")
    codes = [str(l.get("account_code", "")).strip() for l in raw]
    if any(not c for c in codes):
        raise ValueError("Setiap baris harus memilih akun.")
    # FN-06 — akun efektif badan usaha buku jurnal (global + override/akun khusus entitas).
    # PK-09 (IC-05) — PT dari ROUTER (sudah diadu dengan penugasan); isi jurnal tidak boleh menunjuk PT lain.
    if entity_id and payload.entity_id and payload.entity_id != entity_id:
        raise ValueError("PT pada isi jurnal berbeda dengan PT yang sedang aktif.")
    eid = entity_id or payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID)
    accounts = await effective_accounts(codes, eid)
    for c in codes:
        if c not in accounts:
            raise ValueError(f"Akun '{c}' tidak ditemukan.")
        if not accounts[c].get("is_postable", True):
            raise ValueError(f"Akun '{c}' adalah header — pilih akun detail (postable).")
        if accounts[c].get("is_active") is False:
            raise ValueError(f"Akun '{c}' nonaktif.")
    # Kas & Bank 1 (§7 butir 3) — akun rekening hanya diisi lewat kas/Pindah Dana, supaya saldonya = buku kas rekening;
    # juga untuk usulan (`hanya_periksa`) & saat disetujui.
    await assert_bukan_akun_rekening(codes, accounts)
    await assert_no_control_accounts(codes, eid, aksi="jurnal_manual")
    names = {c: accounts[c]["name"] for c in codes}
    # G6-D T6 — baris akun pihak memilih pihak milik PT ini (juga untuk usulan dua orang & saat disetujui).
    lines = await _periksa_pihak_manual(_norm_lines(raw, names), eid)
    import math as _math
    for l in lines:
        # G3 D4-GL-02 — NaN/±Infinity lolos semua perbandingan di bawah → tolak lebih dulu.
        if not (_math.isfinite(float(l["debit"])) and _math.isfinite(float(l["credit"]))):
            raise ValueError("Nilai debit/kredit harus angka terhingga (NaN/Infinity ditolak).")
    for l in lines:
        if l["debit"] < 0 or l["credit"] < 0:
            raise ValueError("Nilai debit/kredit tidak boleh negatif.")
        if _sen(l["debit"]) > 0 and _sen(l["credit"]) > 0:
            raise ValueError("Satu baris hanya boleh debit ATAU kredit.")
        if _sen(l["debit"]) == 0 and _sen(l["credit"]) == 0:   # PK-10 — baris 0,01 bukan "kosong"
            raise ValueError("Setiap baris harus punya nilai debit atau kredit.")
    total_debit = round(sum(l["debit"] for l in lines), 2)
    total_credit = round(sum(l["credit"] for l in lines), 2)
    # PK-10 (GL-07) — seimbang lewat VALIDATOR PUSAT (sen bulat), sebelum nomor jurnal diambil.
    await _validate_entry_lines(lines, eid)
    await _periksa_isi_akun_sementara(eid, lines, payload.date or "")
    if hanya_periksa:   # KF-T6 — usulan: periode diperiksa dengan aturan yang sama, tidak ada yang ditulis
        await enforce_closed_period_guard(eid, payload.date or now_iso(), source_type="manual",
                                          can_backdate=can_backdate)
        return {"entity_id": eid, "lines": lines, "total_debit": total_debit, "total_credit": total_credit}
    # FASE E-1 (E1.10) — jurnal manual masuk buku badan usaha konteks bila tak disebut (eid di atas).
    from services.book_date import tanggal_buku   # PK-37 (GL-05) — tanggal buku WIB 10 huruf
    book_date = tanggal_buku(payload.date)
    number = await next_doc_number("journal_entries", "number", "JE-", entity_id=eid)
    doc = {
        "id": new_id("je"),
        "number": number,
        "date": book_date,
        "description": (payload.description or "").strip() or "Jurnal manual",
        "source": "manual",
        "source_type": "manual",
        "source_id": "",
        "source_label": "Manual",
        "lines": lines,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "status": "posted",
        "entity_id": eid,
        "created_by": actor.get("name", "system"),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    from ai_card_context import card_field   # AG-T5 — jurnal manual dari kartu tindakan asisten
    doc.update(card_field())
    if disetujui:   # KF-T6 — jurnal manual dua orang: pengusul (created_by) ≠ penyetuju (approved_by)
        doc.update({"created_by_id": actor.get("id", ""), "approved_by": disetujui.get("name", ""),
                    "approved_by_id": disetujui.get("id", ""), "approved_at": now_iso(),
                    "proposal_id": disetujui.get("proposal_id", "")})
    # FASE G-5 — jurnal manual mundur ke periode tertutup butuh jendela unlock aktif.
    plu = await enforce_closed_period_guard(
        eid, doc["date"], source_type="manual", can_backdate=can_backdate)
    if plu:
        doc["backdated_in_unlock"] = plu["id"]
    await db.journal_entries.insert_one(doc)
    await _mark_stale_closings(eid, doc["date"])
    if plu:
        from services import period_unlock_service as _pus
        await _pus.register_backdated_je(plu["id"], doc["id"])
    return safe_doc(doc)


async def list_entries(source: Optional[str] = None, account_code: Optional[str] = None,
                       status: Optional[str] = None, limit: int = 500,
                       scope: Optional[Dict[str, Any]] = None, start: str = "",
                       end: str = "") -> List[Dict[str, Any]]:
    q = _journal_query(source, account_code, status, scope, start, end)
    rows = await db.journal_entries.find(q, {"_id": 0}).sort("number", -1).to_list(limit)
    return rows


def _journal_query(source: Optional[str], account_code: Optional[str],
                   status: Optional[str], scope: Optional[Dict[str, Any]], start: str = "",
                   end: str = "") -> Dict[str, Any]:
    """Satu tempat pembentuk filter jurnal — dipakai versi biasa MAUPUN versi paginasi,
    supaya halaman & total tidak pernah dihitung dari filter yang berbeda.

    PK-43 (UX-13) — `start`/`end` (`YYYY-MM-DD`) menyaring tanggal buku: batas bawah tanggal saja (≤ semua nilai hari
    itu), batas atas sampai akhir hari (`_gl_day_end`) — sama dengan laporan keuangan."""
    q: Dict[str, Any] = dict(scope or {})
    if source:
        q["source_type"] = source
    if account_code:
        q["lines.account_code"] = account_code
    if status:
        q["status"] = status
    rentang: Dict[str, str] = {}
    if start:
        rentang["$gte"] = start[:10]
    if end:
        rentang["$lte"] = _gl_day_end(end)
    if rentang:
        q["date"] = rentang
    return q


async def list_entries_paged(source: Optional[str] = None, account_code: Optional[str] = None,
                             status: Optional[str] = None, scope: Optional[Dict[str, Any]] = None,
                             page: int = 1, page_size: int = 20,
                             q: str = "", start: str = "", end: str = "") -> Dict[str, Any]:
    """P2 — satu halaman jurnal + total (kontrak {items,total,page,page_size,has_more}).

    Urutan `number` menurun dipertahankan supaya jurnal terbaru tetap di halaman 1 —
    sama seperti perilaku daftar tanpa paginasi.
    """
    from pagination import build_search, merge_query, envelope
    query = _journal_query(source, account_code, status, scope, start, end)
    if q:
        query = merge_query(query, build_search(
            q, ["number", "description", "memo", "ref_number", "source_type",
                "source_label"]))   # Latihan Keuangan 17 Nov — nomor dokumen sumber (KSC/CASH-…, AR-…) bisa dicari
    total = await db.journal_entries.count_documents(query)
    rows = await (db.journal_entries.find(query, {"_id": 0})
                  .sort([("number", -1), ("id", -1)])
                  .skip((page - 1) * page_size)
                  .limit(page_size)
                  .to_list(page_size))
    return envelope(rows, total, page, page_size)


async def get_entry(entry_id: str) -> Optional[Dict[str, Any]]:
    return await db.journal_entries.find_one(
        {"$or": [{"id": entry_id}, {"number": entry_id}]}, {"_id": 0})


async def void_entry(entry_id: str, actor: Dict[str, Any],
                     can_backdate: bool = True, reason: str = "") -> Optional[Dict[str, Any]]:
    je = await db.journal_entries.find_one({"id": entry_id}, {"_id": 0})
    if not je:
        return None
    if je.get("status") == "void":
        raise ValueError("Jurnal sudah di-void.")
    if je.get("source_type") != "manual":
        raise ValueError("Hanya jurnal manual yang dapat di-void langsung (jurnal otomatis mengikuti dokumen sumber).")
    if je.get("reversed_by_entry_id") or await reversal_of(je):  # G3 D4-GL-01 / PK-10 — semua mekanisme pembalik
        raise ValueError("Jurnal sudah/sedang dibalik — tidak bisa dianulir lagi.")
    # FN-09 — void mengubah angka periode jurnal itu: penjaga periode sama dengan posting.
    plu = await enforce_closed_period_guard(je.get("entity_id", ""), je.get("date", ""),
                                            source_type="manual_void", can_backdate=can_backdate)
    res = await db.journal_entries.update_one(
        {"id": entry_id, "status": {"$ne": "void"}, "reversed_by_entry_id": {"$exists": False}},
        {"$set": {"status": "void", "voided_by": actor.get("name", "system"),
                  "voided_at": now_iso(), "updated_at": now_iso(),
                  **({"void_reason": reason.strip()[:500]} if (reason or "").strip() else {}),   # S4 — N5
                  **({"voided_in_unlock": plu["id"]} if plu else {})}},
    )
    if res.modified_count != 1:
        raise ValueError("Jurnal sudah di-void.")
    if plu:
        from services import period_unlock_service as _pus
        await _pus.register_backdated_je(plu["id"], entry_id)
    # F-9 — void jurnal dalam periode tertutup juga mengubah angka → tandai stale
    await _mark_stale_closings(je.get("entity_id", ""), je.get("date", ""))
    return await db.journal_entries.find_one({"id": entry_id}, {"_id": 0})


async def reverse_entry(entry_id: str, date: str, reason: str,
                        actor: Dict[str, Any], *, periksa_akun_kontrol: bool = True) -> Optional[Dict[str, Any]]:
    """Kebijakan 2026-10-05 — jurnal pembalik (debit↔kredit) bertanggal pilihan user yang WAJIB di
    periode terbuka (jendela unlock tidak dipakai). Manual + otomatis; jurnal asli & dokumen sumber
    tidak berubah. Satu jurnal hanya bisa dibalik sekali (CAS), jurnal penutup/pembalik tidak.

    PK-36 — jurnal otomatis yang menyentuh akun kontrol tidak bisa dibalik manual (dokumennya yang dibatalkan).
    `periksa_akun_kontrol=False` hanya untuk pemilik dokumen yang membalik jurnalnya sendiri (P10)."""
    je = await db.journal_entries.find_one({"id": entry_id}, {"_id": 0})
    if not je:
        return None
    reason = (reason or "").strip()
    if len(reason) < 5:   # K-14 (26 Okt) — minimum seragam 5 huruf
        raise ValueError("Alasan pembalikan wajib diisi (minimal 5 huruf).")
    d = (date or "").strip()[:10]
    if len(d) != 10:
        raise ValueError("Tanggal jurnal pembalik wajib diisi (YYYY-MM-DD).")
    if je.get("status") == "void":
        raise ValueError("Jurnal sudah dianulir — tidak bisa dibalik.")
    if is_reversal_type(je.get("source_type")):
        raise ValueError("Jurnal penutup / jurnal pembalik tidak dapat dibalik.")
    prior = await reversal_of(je)
    if prior:
        raise ValueError(f"Jurnal sudah dibalik oleh {prior.get('number') or prior.get('id')}.")
    if d < (je.get("date") or "")[:10]:
        raise ValueError("Tanggal pembalik tidak boleh sebelum tanggal jurnal asli.")
    # PK-36 (IC-06) — sebelum klaim `reversed_by_entry_id`. Jurnal `manual` lama yang telanjur menyentuh akun kontrol
    # tetap boleh dibalik: pembalikannya justru mengembalikan saldo ke buku pembantu.
    if periksa_akun_kontrol and je.get("source_type") != "manual":
        await assert_no_control_accounts([ln.get("account_code", "") for ln in je.get("lines") or []],
                                         je.get("entity_id"), aksi="pembalikan_manual", jurnal=je)
    if periksa_akun_kontrol:
        # Kas & Bank 1 (tinjauan T1 I3) — pembalikan manual jurnal apa pun yang menyentuh akun rekening ditolak: dokumen
        # kasnya tetap tercatat sehingga saldo akun ≠ buku kas rekening. Batal kas memakai `post_cash_void` /
        # `_reverse_once` (bukan fungsi ini) dan tidak terhalang; pemilik dokumen (`periksa_akun_kontrol=False`) juga.
        kode = [ln.get("account_code", "") for ln in je.get("lines") or []]
        await assert_bukan_akun_rekening(kode, await effective_accounts(kode, je.get("entity_id")), jurnal=je)
        # Kas & Bank 1 (Tugas 2) — jurnal kas LAMA (akun lama) yang saldonya sudah dipindah ke akun rekening:
        # pembaliknya akan masuk akun rekening (`baris_kas_rekening`), padahal dokumen kasnya tetap tercatat → ditolak.
        alih = await baris_kas_rekening(je)
        if alih:
            a = next(iter(alih.values()))
            rek = await db.bank_accounts.find_one({"id": a["rekening"]}, {"_id": 0, "name": 1}) or {}
            raise ValueError(f"Jurnal {je.get('number') or je.get('id', '')} mencatat kas rekening "
                             f"{rek.get('name') or a['rekening']} yang saldonya sudah dipindah ke akun {a['akun']}; "
                             f"balik lewat pembatalan dokumen kasnya, bukan pembalikan manual.")
        # Kas & Bank 4 (C8) — jurnal uang muka pemasok lama yang saldonya sudah dipindah ke akun uang muka pemasok (akun
        # kontrol): pembaliknya akan masuk akun kontrol itu (`baris_uang_muka_pemasok`), padahal dokumennya tetap
        # tercatat → ditolak, sama dengan jurnal yang langsung menyentuh akun kontrol (PK-36).
        alih_um = await baris_uang_muka_pemasok(je)
        if alih_um:
            raise ValueError(f"Jurnal {je.get('number') or je.get('id', '')} mencatat uang muka pemasok yang saldonya "
                             f"sudah dipindah ke akun {next(iter(alih_um.values()))} Uang Muka Pemasok; koreksi lewat "
                             f"Kasus Keuangan atau Kontrabon, bukan pembalikan manual.")
        await _tolak_balik_saldo_awal_rekening(je)
    await enforce_closed_period_guard(je["entity_id"], d, source_type="reversal", can_backdate=False)
    from services.report_basis import SUMBER_SALDO_AWAL
    if je.get("source_type") in SUMBER_SALDO_AWAL:   # G7-T3 — saldo awal rekeningnya ikut dikembalikan
        from services.bank_service import balik_jurnal_saldo_awal
        return await balik_jurnal_saldo_awal(je, tanggal=d, alasan=reason, actor=actor)
    return await balik_manual(je, d, reason, actor)


async def balik_manual(je: Dict[str, Any], d: str, reason: str, actor: Dict[str, Any], *,
                       ulang: bool = False) -> Optional[Dict[str, Any]]:
    """Tulisan `reverse_entry` sesudah semua pemeriksaannya. `ulang` = meneruskan pembalikan yang terputus: pembalik yang
    sudah terbit dikembalikan, bukan ditolak."""
    return await _reverse_once(
        je, source_type="reversal", source_id=je["id"], date=f"{d}T00:00:00",
        description=f"Pembalik {je.get('number', '')}: {reason}", created_by=actor.get("name", "system"),
        source_label=f"Pembalik {je.get('number', '')}", line_desc=f"Pembalik {je.get('number', '')}",
        reason=reason, extra_ref={"reason": reason}, strict=not ulang)


async def _tolak_balik_saldo_awal_rekening(je: Dict[str, Any]) -> None:
    """Kas & Bank 1 (ketetapan pengendali R11) — jurnal saldo awal rekening (`bank_opening_balance` / penyesuaiannya
    `bank_opening_adjustment`) di PT yang sudah memakai akun per rekening tidak bisa dibalik manual: buku kas rekening
    tetap memuat saldo awalnya, jadi pembalikan memecah akun rekening ↔ buku kas. Koreksi lewat ubah saldo awal rekening
    (`bank_service.update_account` menjurnal selisihnya ke akun rekening). PT belum aktif → tidak berubah."""
    from services.report_basis import SUMBER_SALDO_AWAL
    eid = je.get("entity_id") or ""
    if je.get("source_type") not in SUMBER_SALDO_AWAL or not eid:
        return
    from services import cash_account_mode as _mode
    if not await _mode.aktif(eid):
        return
    rid = (je.get("source_id") or "").split(":")[0]
    rek = await db.bank_accounts.find_one({"id": rid}, {"_id": 0, "name": 1, "gl_account_code": 1}) or {}
    akun = f" yang saldonya sudah dipindah ke akun {rek['gl_account_code']}" if rek.get("gl_account_code") else ""
    raise ValueError(f"Jurnal {je.get('number') or je.get('id', '')} mencatat saldo awal rekening "
                     f"{rek.get('name') or rid}{akun}; koreksi lewat ubah saldo awal rekening itu di Rekening & Saldo, "
                     f"bukan pembalikan manual.")


# ═════════════════════════════════════════════════════════════════════════════
#  PK-10 (GL-01) — SATU JALUR PEMBALIK untuk semua mekanisme (manual, batal dokumen, batal kas, reklas deposit)
# ═════════════════════════════════════════════════════════════════════════════
_LEGACY_REVERSAL_TYPE = {"cash_transaction": "cash_transaction_void", "ar_receipt_deposit": "ar_receipt_deposit_void"}


def jenis_pembalik(source_type: Optional[str]) -> str:
    """`source_type` jurnal pembalik dokumen jenis `source_type` (penanda warisan `reversal_of`; dipakai juga pembaca
    berkelompok, mis. buku pembantu uang muka pemasok Kas & Bank 4)."""
    st = source_type or ""
    return _LEGACY_REVERSAL_TYPE.get(st, f"{st}_reversal")


def is_reversal_type(source_type: Optional[str]) -> bool:
    """Jurnal bertipe pembalik/penutup tidak bisa dibalik lagi."""
    st = source_type or ""
    return st in ("closing", "reversal") or st.endswith("_reversal") or st.endswith("_void")


async def reversal_of(je: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Jurnal pembalik yang SUDAH ada untuk `je`, siapa pun yang membuatnya. Penanda acuan dulu, lalu warisan."""
    for key in (je.get("reversed_by_entry_id"), je.get("reversal_id")):
        if key and key != "pending":
            r = await db.journal_entries.find_one({"id": key, "status": {"$ne": "void"}}, {"_id": 0})
            if r:
                return r
    if je.get("id"):
        r = await db.journal_entries.find_one({"ref.reverses_entry_id": je["id"], "status": {"$ne": "void"}},
                                              {"_id": 0})
        if r:
            return r
    sid = je.get("source_id") or ""
    if sid:
        st = je.get("source_type") or ""
        r = await db.journal_entries.find_one(
            {"source_type": jenis_pembalik(st), "source_id": sid,
             "status": {"$ne": "void"}}, {"_id": 0})
        if r:
            return r
    if je.get("reversed") is True:   # penanda warisan tanpa id jurnal pembalik
        return {"id": je.get("reversal_id") or "", "number": je.get("reversal_id") or "(tanpa nomor)"}
    return None


async def _reverse_once_ex(je: Dict[str, Any], *, source_type: str, source_id: str, date: str, description: str,
                           created_by: str, source_label: str = "", line_prefix: str = "Pembalik",
                           line_desc: str = "", reason: str = "", extra_ref: Optional[Dict[str, Any]] = None,
                           strict: bool = False) -> Tuple[Optional[Dict[str, Any]], bool]:
    """Balik `je` TEPAT SEKALI. → (jurnal pembalik, baru dibuat?). `strict`: tipe pembalik / sudah dibalik → ValueError.

    Klaim di jurnal asal (`reversed_by_entry_id: "pending"`) sebelum sisip; gagal sisip → klaim dicabut. Sesudah
    sisip semua penanda (acuan + cermin warisan) ditulis pada jurnal asal; pembalik membawa `ref.reverses_entry_id`.

    G7-T (GJ-01) — klaim yang tertinggal karena proses mati diambil alih sesudah `niat.BASI_MENIT`. Klaim yang masih
    jalan → ValueError: dulu dijawab "tidak ada jurnal" sehingga dokumennya ditandai tidak perlu jurnal."""
    if is_reversal_type(je.get("source_type")):
        if strict:
            raise ValueError("Jurnal penutup / jurnal pembalik tidak dapat dibalik.")
        return None, False
    prior = await reversal_of(je) or await db.journal_entries.find_one(
        {"source_type": source_type, "source_id": source_id, "status": {"$ne": "void"}}, {"_id": 0})
    if prior:
        if (prior.get("ref") or {}).get("reverses_entry_id") == je["id"]:   # mati sesudah sisip, sebelum ditandai
            await _tandai_dibalik(je["id"], prior, reason, created_by, {"reversed_by_entry_id": "pending"})
        if strict:
            raise ValueError(f"Jurnal sudah dibalik oleh {prior.get('number') or prior.get('id')}.")
        return prior, False
    from services.niat import batas_basi
    basi, saat = batas_basi(), now_iso()
    claim = await db.journal_entries.find_one_and_update(
        {"id": je["id"], "status": {"$ne": "void"}, "reversed": {"$ne": True}, "$or": [
            {"reversed_by_entry_id": {"$exists": False}},
            {"reversed_by_entry_id": "pending", "reversed_claim_at": {"$lt": basi}},
            {"reversed_by_entry_id": "pending", "reversed_claim_at": None, "updated_at": {"$lt": basi}}]},
        {"$set": {"reversed_by_entry_id": "pending", "reversed_claim_at": saat, "updated_at": saat}})
    if not claim:
        fresh = await db.journal_entries.find_one({"id": je["id"]}, {"_id": 0}) or je
        prior = await reversal_of(fresh)
        if prior and not strict:
            return prior, False
        if prior:
            raise ValueError(f"Jurnal sudah dibalik oleh {prior.get('number') or prior.get('id')}.")
        if fresh.get("reversed_by_entry_id") == "pending":
            raise ValueError(f"Jurnal {fresh.get('number') or fresh['id']} sedang dibalik proses lain dan pembaliknya "
                             "belum terbit. Coba lagi beberapa menit lagi")
        if strict:
            raise ValueError("Jurnal sedang/sudah dibalik — muat ulang.")
        return None, False
    ref = {**(je.get("ref") or {}), **(extra_ref or {}),
           "reverses_entry_id": je["id"], "reverses_entry_number": je.get("number", "")}
    try:
        # Kas & Bank 1 (§5.1) — baris kas LAMA milik dokumen kas ber-rekening yang saldonya sudah dipindah ke akun
        # rekening (PT aktif sesudah jurnal & kasnya terbit) dibalik ke akun rekening itu, bukan ke akun lama.
        alih = await baris_kas_rekening(je)
        # Kas & Bank 4 (C8) — baris 1-1400 uang muka pemasok yang saldonya sudah dipindah ke akun uang muka pemasok PT
        # (jurnal terbit sebelum PT pindah) dibalik ke akun itu, bukan ke 1-1400.
        alih_um = await baris_uang_muka_pemasok(je)
        rev = await _insert_entry(
            lines=[{"account_code": alih_um.get(i) or (alih.get(i) or {}).get("akun") or ln["account_code"],
                    "debit": float(ln.get("credit", 0) or 0), "credit": float(ln.get("debit", 0) or 0),
                    "description": line_desc or f"{line_prefix} {ln.get('description', '')}".strip(),
                    # G6-D T3 (P7) — pembalik menyalin pihak baris asal (juga bila akunnya dialihkan ke akun baru).
                    # Putaran 1 (tinjauan T3 I1) — juga asal & status (`belum`/`campuran`/`tak_terdaftar`): diwarisi
                    # `_cap_pihak` (pembalik tidak ditolak `gl.pihak_wajib_akun_kontrol` = tolak).
                    # PP-12 — juga PO barisnya: faktur untuk beberapa PO dibatalkan → sisa Barang Belum Ditagih kembali ke PO masing-masing.
                    **{k: ln[k] for k in ("po_id", *PIHAK_FIELDS) if ln.get(k)}}
                   for i, ln in enumerate(je.get("lines", []))],
            description=description, date=date or now_iso(), source_type=source_type, source_id=source_id,
            entity_id=je.get("entity_id", ""), created_by=created_by, source_label=source_label, ref=ref)
    except Exception:
        await db.journal_entries.update_one({"id": je["id"], "reversed_by_entry_id": "pending", "reversed_claim_at": saat},
                                            {"$unset": {"reversed_by_entry_id": "", "reversed_claim_at": ""}})
        raise
    await _tandai_dibalik(je["id"], rev, reason, created_by)
    return rev, True


async def _tandai_dibalik(entry_id: str, rev: Dict[str, Any], reason: str, created_by: str,
                          syarat: Optional[Dict[str, Any]] = None) -> None:
    """Penanda "sudah dibalik" di jurnal asal. `syarat` dipakai saat merapikan klaim yang tertinggal (G7-T)."""
    await db.journal_entries.update_one({"id": entry_id, **(syarat or {})}, {"$set": {
        "reversed_by_entry_id": rev["id"], "reversed_by_entry_number": rev.get("number", ""),
        "reversed": True, "reversed_at": now_iso(), "reversal_id": rev["id"],
        "reversal_reason": reason, "reversed_by": created_by, "updated_at": now_iso()},
        "$unset": {"reversed_claim_at": ""}})


async def _reverse_once(je: Dict[str, Any], **kw: Any) -> Optional[Dict[str, Any]]:
    rev, _created = await _reverse_once_ex(je, **kw)
    return rev


#: Kas & Bank 1 (Tugas 3, ketetapan R8b) — kas yang menumpang jurnal dokumen induk lewat RUJUKAN, bukan id jurnal:
#: `parent_journal = "{jenis}:{rujukan}"` (kas kembar antar-PT `interco_money_service.twin_cash`, refund retur per roll
#: yang jurnalnya terbit sesudah kas, kas perolehan aset sebelum jurnalnya tertaut). Jurnal induknya = jurnal PT kas itu
#: ber-`source_type` ∈ jenis di bawah (bawaan: jenis itu sendiri) dan `source_id` = rujukan, atau rujukan + sisi jurnal
#: kembar (`twin_journal.post_twin` / `interco_money_service.twin_je`: `{rujukan}:payer`, `{rujukan}:disburse:a`,
#: `{rujukan}:settle:b`, … — bagian terakhir ∈ `_SISI_KEMBAR`).
_JENIS_INDUK_RUJUKAN: Dict[str, Tuple[str, ...]] = {
    "fixed_asset_transfer": ("fixed_asset_transfer_settlement",),   # pelunasan pindah aset: `{aset}:settle:a|b`
}
_SISI_KEMBAR = ("a", "b", "payer", "payee")


def _rujukan_kas(parent: Any) -> Optional[Tuple[Tuple[str, ...], str]]:
    """`parent_journal` berbentuk rujukan → (jenis jurnal induk, rujukan); id jurnal / kosong → None."""
    jenis, sep, rujukan = str(parent or "").partition(":")
    if not sep or not jenis or not rujukan:
        return None
    return _JENIS_INDUK_RUJUKAN.get(jenis, (jenis,)), rujukan


def _rujukan_jurnal(je: Dict[str, Any]) -> List[str]:
    """Kebalikan `_rujukan_kas`: semua nilai `parent_journal` kas yang menumpang jurnal `je` lewat rujukan."""
    st, sid = je.get("source_type") or "", je.get("source_id") or ""
    if not st or not sid:
        return []
    jenis = [j for j in sorted({st, *_JENIS_INDUK_RUJUKAN}) if st in _JENIS_INDUK_RUJUKAN.get(j, (j,))]
    bagian = sid.split(":")
    awalan = [sid] + ([":".join(bagian[:i]) for i in range(1, len(bagian))] if bagian[-1] in _SISI_KEMBAR else [])
    return [f"{j}:{a}" for j in jenis for a in awalan]


async def kas_jurnal(je: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dokumen kas yang dijurnal `je`: kas sumber jurnal `cash_transaction` (id kas = `source_id`), atau kas yang
    menumpang jurnal induk (`journal_entry_id` / `parent_journal` = id jurnal — refund retur, gaji jalur lama, aset;
    Tugas 3: juga lewat rujukan `parent_journal = "{jenis}:{rujukan}"` di PT jurnal itu — kas kembar antar-PT, refund
    per roll). Kas berstatus apa pun (pembalik dipanggil saat kasnya sedang dibatalkan)."""
    if je.get("source_type") == "cash_transaction":
        t = await db.cash_transactions.find_one({"id": je.get("source_id") or "__none__"}, {"_id": 0})
        return [t] if t else []
    if not je.get("id"):
        return []
    kas = await db.cash_transactions.find({"$or": [{"journal_entry_id": je["id"]}, {"parent_journal": je["id"]}]},
                                          {"_id": 0}).to_list(50)
    rujukan = _rujukan_jurnal(je)
    if rujukan:
        ada = {t.get("id") for t in kas}
        kas += [t for t in await db.cash_transactions.find(
            {"parent_journal": {"$in": rujukan}, "entity_id": je.get("entity_id") or "__none__"},
            {"_id": 0}).to_list(50) if t.get("id") not in ada]
    return kas


async def jurnal_induk_kas(txn: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Jurnal dokumen induk (tidak-void) yang ditumpangi kas `txn` (`gl_posted`): `journal_entry_id` / `parent_journal`
    = id jurnal, atau rujukan `parent_journal = "{jenis}:{rujukan}"` (`_rujukan_kas`). Tidak ada → None (jurnal
    induknya belum terbit — "tertunda" bagi pindah saldo Tugas 3)."""
    for jid in (txn.get("journal_entry_id"), txn.get("parent_journal")):
        if jid:
            je = await db.journal_entries.find_one({"id": jid, "status": {"$ne": "void"}}, {"_id": 0})
            if je:
                return je
    ruj = _rujukan_kas(txn.get("parent_journal"))
    if not ruj:
        return None
    jenis, rujukan = ruj
    sisi = "^" + re.escape(rujukan) + ":([^:]+:)*(" + "|".join(_SISI_KEMBAR) + ")$"
    return await db.journal_entries.find_one(
        {"entity_id": txn.get("entity_id") or "__none__", "source_type": {"$in": list(jenis)},
         "status": {"$ne": "void"}, "$or": [{"source_id": rujukan}, {"source_id": {"$regex": sisi}}]}, {"_id": 0})


def pasang_baris_kas(lines: List[Dict[str, Any]], kas: List[Dict[str, Any]], lama: set) -> Dict[int, Dict[str, Any]]:
    """Kas & Bank 1 — SATU aturan pemasangan dokumen kas ↔ baris jurnal kas lama (dipakai pembalik `baris_kas_rekening`
    DAN pindah saldo Tugas 3, supaya saldo yang dipindah = baris yang kelak dialihkan pembaliknya). Tiap dokumen kas
    (berurutan) mengambil baris PERTAMA yang belum terpakai: akun ∈ `lama`, di sisi kas dokumen (masuk = debit, keluar =
    kredit), bernominal sama (sen). → `{indeks baris: dokumen kas}`."""
    out: Dict[int, Dict[str, Any]] = {}
    for t in kas:
        sisi = "debit" if t.get("direction") == "in" else "credit"
        sen = _sen(t.get("amount"))
        for i, ln in enumerate(lines):
            if i not in out and ln.get("account_code") in lama and _sen(ln.get(sisi)) == sen:
                out[i] = t
                break
    return out


async def baris_kas_rekening(je: Dict[str, Any]) -> Dict[int, Dict[str, str]]:
    """Kas & Bank 1 (§5.1 "pembalik jurnal kas lama sesudah PT aktif") — baris akun kas LAMA jurnal `je` yang mencatat
    kas ber-rekening dan saldonya SUDAH dipindah ke akun rekening (pindah saldo Tugas 3 memindah saldo per rekening per
    akun asal dari jurnal yang terbit sebelum PT menyala). → `{indeks baris: {"akun": kode akun rekening, "rekening": id
    rekening}}`; kosong = baris jurnal dipakai apa adanya.

    Syarat (semuanya): PT jurnal sudah aktif; jurnal DAN dokumen kasnya terbit sebelum PT aktif (`aktif_sejak`);
    rekening dokumen kas milik PT jurnal ber-akun rekening (`akun_rekening` — rekening PT lain tetap akun lama, R4);
    baris = akun kas lama PT itu (`report_basis.kode_kas` tanpa akun rekening: bawaan + pemetaan + riwayat) di sisi kas
    dokumen (kas masuk = debit, keluar = kredit) bernominal sama. Satu baris per dokumen kas. Dipakai pembalik terpadu
    (`_reverse_once_ex`: batal kas, batal dokumen) dan penolakan pembalikan manual (`reverse_entry`)."""
    eid = je.get("entity_id") or ""
    from services import cash_account_mode as _mode
    sejak = await _mode.aktif_sejak(eid)
    if not sejak or not (je.get("created_at") or "") or je["created_at"] >= sejak:
        return {}
    kas = [t for t in await kas_jurnal(je) if t.get("account_id") and (t.get("created_at") or "") < sejak]
    if not kas:
        return {}
    from services import report_basis as _rb
    lama = await _rb.kode_kas(eid) - await kode_akun_rekening(eid)
    akun: Dict[str, str] = {}
    berakun = []
    for t in kas:
        kode = await akun_rekening(eid, t["account_id"])
        if kode:
            akun[t["id"]] = kode
            berakun.append(t)
    return {i: {"akun": akun[t["id"]], "rekening": t["account_id"]}
            for i, t in pasang_baris_kas(je.get("lines") or [], berakun, lama).items()}


async def _aksi_kasus(case_id: str) -> str:
    c = await db.finance_cases.find_one({"id": case_id or "__none__"},
                                        {"_id": 0, "resolution_intent.action": 1, "resolution.action": 1}) or {}
    return (c.get("resolution_intent") or {}).get("action") or (c.get("resolution") or {}).get("action") or ""


async def jurnal_uang_muka_pemasok(je: Dict[str, Any]) -> bool:
    """Kas & Bank 4 (C8) — jurnal `je` milik dokumen uang muka PEMASOK: kas `ap_advance` (kelebihan bayar tagihan &
    keputusan selisih bayar "jadi uang muka"), kas masuk pengembalian dana kasus `terima_refund_supplier`, jurnal kasus
    `uang_muka_supplier` (`finance_case`, `{kasus}:ap_adv…`), potongan kontrabon `supplier_advance`. Uang muka karyawan
    (PD cair, LPJ, sisa PD), jurnal reklas pindah saldo, dan jurnal lain → False.

    G5-B — hanya kolam jenis hutang USAHA (akun `akun_uang_muka_pemasok`; uang muka vendor biaya 1-1420 tidak pernah di
    1-1400/1-1410): juga kas bayar Uang Muka Pemasok (`supplier_prepayment`), kas kembali UMP
    (`supplier_prepayment_return`), dan jurnal pemakaian (`uang_muka_pemakaian`: potongan tagihan/faktur, hangus)."""
    st, sid = je.get("source_type") or "", je.get("source_id") or ""
    if st == "cash_transaction":
        t = await db.cash_transactions.find_one({"id": sid or "__none__"},
                                                {"_id": 0, "ref_type": 1, "ref_id": 1, "direction": 1}) or {}
        if t.get("ref_type") in ("ap_advance", "supplier_prepayment"):
            return await ledger_uang_muka_rujukan(t["ref_type"], t.get("ref_id") or "") == LEDGER_USAHA
        if t.get("ref_type") == "supplier_prepayment_return":
            return await ledger_uang_muka_rujukan("uang_muka_pemakaian", t.get("ref_id") or "") == LEDGER_USAHA
        return (t.get("ref_type") == "finance_case" and t.get("direction") == "in"
                and await _aksi_kasus(t.get("ref_id") or "") == "terima_refund_supplier")
    if st == "uang_muka_pemakaian":
        return await ledger_uang_muka_rujukan("uang_muka_pemakaian", sid) == LEDGER_USAHA
    if st == "finance_case":
        case_id, _, sfx = sid.partition(":")
        return sfx.split(":")[0] == "ap_adv" and await _aksi_kasus(case_id) == "uang_muka_supplier"
    if st == "contra_bon_deduction":
        cb_id, _, ded = sid.partition(":")
        cb = await db.contra_bons.find_one({"id": cb_id or "__none__"}, {"_id": 0, "deductions": 1,
                                                                         "ap_ledger": 1}) or {}
        return ledger_uang_muka(cb.get("ap_ledger")) == LEDGER_USAHA and any(
            d.get("id") == ded and d.get("kind") == "supplier_advance" for d in cb.get("deductions") or [])
    return False


async def baris_uang_muka_pemasok(je: Dict[str, Any]) -> Dict[int, str]:
    """Kas & Bank 4 (C8) — baris akun uang muka 1-1400 jurnal uang muka pemasok `je` yang saldonya SUDAH dipindah ke akun
    uang muka pemasok PT (pindah saldo uang muka pemasok, `supplier_advance_cutover_service`). → `{indeks baris: kode
    akun uang muka pemasok PT}`; kosong = baris jurnal dipakai apa adanya. Pola `baris_kas_rekening` (Kas & Bank 1).

    Syarat (semuanya): PT jurnal sudah memindah saldo uang muka pemasoknya (`supplier_advance_mode.aktif_sejak`); jurnal
    terbit SEBELUM itu; jurnal milik dokumen uang muka pemasok (`jurnal_uang_muka_pemasok` — tidak pernah PD/LPJ/sisa
    PD); baris berakun uang muka 1-1400 PT itu (`known_codes("kas_bank.uang_muka_karyawan")`: bawaan + pemetaan +
    riwayat). Dipakai pembalik terpadu (`_reverse_once_ex`: batal kas, batal dokumen, `reverse_document`) supaya
    pembalikan uang muka pemasok lama sesudah pindah membebani akun tempat saldonya kini berada, dan penolakan pembalikan
    manual (`reverse_entry`)."""
    eid = je.get("entity_id") or ""
    from services import supplier_advance_mode as _mode
    sejak = await _mode.aktif_sejak(eid)
    if not sejak or not (je.get("created_at") or "") or je["created_at"] >= sejak:
        return {}
    from services import gl_mapping_service as _glm
    akun = await akun_uang_muka_pemasok(eid)
    lama = set(await _glm.known_codes("kas_bank.uang_muka_karyawan", eid)) - {akun}
    idx = [i for i, ln in enumerate(je.get("lines") or []) if ln.get("account_code") in lama]
    if not idx or not await jurnal_uang_muka_pemasok(je):
        return {}
    return {i: akun for i in idx}


# ═════════════════════════════════════════════════════════════════════════════
#  AUTO-POSTING (idempotent, derived from SSOT)
# ═════════════════════════════════════════════════════════════════════════════

async def _already_posted(source_type: str, source_id: str) -> bool:
    return bool(await db.journal_entries.find_one(
        {"source_type": source_type, "source_id": source_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1}))


async def any_posting_for(source_id: str) -> bool:
    """F-03/F-04 — sudah ada JE non-void APA PUN source_type-nya untuk dokumen ini?
    Menutup kelas dobel-posting lintas source_type (subcon_service vs vendor_bill)."""
    if not source_id:
        return False
    return bool(await db.journal_entries.find_one(
        {"source_id": source_id, "status": {"$ne": "void"},
         "source_type": {"$not": re.compile(r"_reversal$")}},
        {"_id": 0, "id": 1}))


async def post_order_revenue_and_cogs(order_id: str) -> Dict[str, Any]:
    """F-01 — posting pendapatan + HPP pada PERISTIWA bisnis (dispatch), bukan menunggu
    backfill. KEB-PDPT tahap 2 (pro-rata): bila pesanan punya surat jalan, pendapatan & HPP
    diakui PER SURAT JALAN sebanding nilai barang yang keluar (`shipment_revenue` /
    `shipment_cogs`); pesanan tanpa surat jalan (jalur lama) memakai jurnal per pesanan.
    Uang muka yang tertahan di 2-1400 direklas ke Piutang sebesar yang sudah berpendapatan."""
    fresh = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not fresh:
        return {"revenue": None, "cogs": None, "advance_reclass": None, "shipments": []}
    out: Dict[str, Any] = {"revenue": None, "cogs": None, "advance_reclass": None, "shipments": []}
    ships = await _order_shipments(order_id)
    if ships and not await _already_posted("sales_order", order_id):
        for sh in ships:
            rev = await post_shipment_revenue(sh, fresh)
            cogs = await post_shipment_cogs(sh, fresh)
            out["shipments"].append({"shipment_id": sh.get("id"), "revenue": rev, "cogs": cogs})
        out["revenue"] = next((x["revenue"] for x in out["shipments"] if x["revenue"]), None)
        out["cogs"] = next((x["cogs"] for x in out["shipments"] if x["cogs"]), None)
    else:
        out["revenue"] = await post_sales_order(fresh)
        out["cogs"] = await post_order_cogs(fresh)
    out["advance_reclass"] = await post_advance_reclass(fresh)
    return out


# ─── KEB-PDPT — kebijakan pengakuan pendapatan (Sesi #089/#090) ──────────────
# Pendapatan & HPP HANYA diakui saat barang DIKIRIM. Pembayaran (uang muka/DP) TIDAK
# memicu pengakuan: kas yang masuk untuk pesanan yang belum dikirim dibukukan Cr 2-1400
# Uang Muka Pelanggan (kewajiban) dan direklas ke Piutang sebesar pendapatan yang lahir.
# Tahap 2 — PRO-RATA: tiap surat jalan mengakui porsi nilai barangnya; surat jalan
# penutup (pesanan shipped/done) mengambil SISA supaya total tepat sama grand total.
# Jurnal historis per pesanan (`sales_order`) dibiarkan (prospektif).
REVENUE_STATUSES = {"shipped", "partially_shipped", "done"}
FULLY_SHIPPED_STATUSES = {"shipped", "done"}
ADVANCE_BUCKET = "advance"
SHIPMENT_DEAD = {"cancelled", "void"}
#: G4-A — jurnal surat jalan yang masih berlaku: surat jalan yang dibatalkan jurnalnya dibalik (`services/batal_sj.py`),
#: jadi pembaca "yang sudah diakui" tidak menghitung jurnal asalnya lagi.
JURNAL_SJ = {"source_type": "shipment_revenue", "reversed": {"$ne": True}}


def _revenue_eligible(order: Dict[str, Any]) -> bool:
    return order.get("status") in REVENUE_STATUSES


async def _order_shipments(order_id: str) -> List[Dict[str, Any]]:
    return await db.shipments.find(
        {"order_id": order_id, "status": {"$nin": list(SHIPMENT_DEAD)}}, {"_id": 0}
    ).sort("created_at", 1).to_list(None)


async def kode_akun_rekening(entity_id: str) -> set:
    """Kas & Bank 1 — kode akun rekening (akun bagan PT ber-`bank_account_id`) PT `entity_id`."""
    if not entity_id:
        return set()
    return {a["code"] async for a in db.gl_accounts.find(
        {"entity_id": entity_id, "bank_account_id": {"$nin": [None, ""]}}, {"_id": 0, "code": 1})}


async def order_revenue_posted(order_id: str) -> bool:
    """Sudah ada pendapatan yang lahir (per pesanan ATAU per surat jalan)?"""
    if await _already_posted("sales_order", order_id):
        return True
    return bool(await db.journal_entries.find_one(
        {**JURNAL_SJ, "ref.order_id": order_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1}))


#: PK-32 — jurnal nota koreksi pesanan yang ikut menentukan pendapatan yang sudah diakui (`ref.order_id`)
AMENDMENT_NOTE_SOURCES = ("amendment_credit_note", "amendment_debit_note")


async def order_amendment_recognized(order_id: str) -> Dict[str, float]:
    """PK-32 — {revenue, ppn, ar} neto jurnal nota koreksi pesanan: nota debit menambah (Cr 4-1000 / Cr 2-1200 /
    Dr 1-1200), nota kredit mengurangi (Dr 4-1000 / Dr 2-1200 / Cr 1-1200). G6-B — bagian nota kredit yang kembali ke uang
    muka (Cr 2-1400) ikut mengurangi `ar`: piutangnya sudah ditutup uang muka itu, dan reklasnya berkurang sebesar yang sama
    (`order_advance_reclassed`), jadi 1-1200 = `ar` − pelunasan langsung − reklas."""
    from services.muat_data import jumlah_per_akun
    flt = {"source_type": {"$in": list(AMENDMENT_NOTE_SOURCES)}, "ref.order_id": order_id, "reversed": {"$ne": True},
           "status": {"$ne": "void"}}
    semua = await jumlah_per_akun(flt, {ACC_PENDAPATAN, ACC_PPN_OUT, ACC_PIUTANG, ACC_UANG_MUKA_PELANGGAN})
    if not semua:
        return {"revenue": 0.0, "ppn": 0.0, "ar": 0.0}
    # G4-A — nota ongkir ikut piutang pesanan, tetapi bukan penjualan barang: pendapatan & PPN-nya tidak dihitung di sini.
    barang = await jumlah_per_akun({**flt, "ref.jenis": {"$ne": "ongkir"}}, {ACC_PENDAPATAN, ACC_PPN_OUT})

    def kredit(per: Dict[str, Dict[str, float]], akun: str) -> float:
        v = per.get(akun) or {}
        return float(v.get("credit") or 0) - float(v.get("debit") or 0)
    return {"revenue": round(kredit(barang, ACC_PENDAPATAN), 2), "ppn": round(kredit(barang, ACC_PPN_OUT), 2),
            "ar": round(-kredit(semua, ACC_PIUTANG) - kredit(semua, ACC_UANG_MUKA_PELANGGAN), 2)}


async def order_revenue_recognized(order_id: str, order: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """{revenue, ppn, ar} yang sudah diakui untuk pesanan (legacy + per surat jalan + PK-32 nota koreksi pesanan
    `amendment_credit_note`/`amendment_debit_note`), sehingga surat jalan penutup mengambil sisa terhadap nilai efektif.
    Piutang yang dikurangi nota kredit amandemen dihitung dari jurnalnya di sini — baris `payments[]` nota itu
    (`nota_koreksi`/`nota_tangguh`) tidak dihitung `order_direct_ar_paid`.
    BSK — pendapatan = kredit akun pendapatan pesanan itu (`bs_penjualan.kode_pendapatan_pesanan`; `order` None =
    dibaca dari pesanan tersimpan)."""
    flt = {"$or": [{"source_type": "sales_order", "source_id": order_id},
                   {**JURNAL_SJ, "ref.order_id": order_id}]}
    from services import bs_penjualan as _bsp   # BSK
    from services.muat_data import jumlah_per_akun
    kode = set(await _bsp.kode_pendapatan_pesanan(order, order_id))   # BSK
    per = await jumlah_per_akun({**flt, "status": {"$ne": "void"}}, kode | {ACC_PPN_OUT, ACC_PIUTANG, ACC_KAS_BESAR})
    rev = sum(v["credit"] for a, v in per.items() if a in kode)
    ppn = (per.get(ACC_PPN_OUT) or {}).get("credit", 0.0)
    ar = sum((per.get(a) or {}).get("debit", 0.0) for a in (ACC_PIUTANG, ACC_KAS_BESAR))
    amd = await order_amendment_recognized(order_id)
    return {"revenue": round(rev + amd["revenue"], 2), "ppn": round(ppn + amd["ppn"], 2),
            "ar": round(ar + amd["ar"], 2)}


async def order_effective_totals(order: Dict[str, Any]) -> Dict[str, float]:
    """PK-32 (`02` D1) — NILAI EFEKTIF PENDAPATAN pesanan `{grand, ppn, net}`: nilai tagihan (grand total + tagihan
    tambahan nota debit, `order_grand_total`) dikurangi Σ nota kredit amandemen yang tidak `void` (bagian yang menutup
    nota debit lama yang belum ditagih, `debit_note_offset`, tidak dihitung); PPN dengan cara yang sama. Dasar
    pendapatan surat jalan dan jurnal per pesanan. Pesanan tanpa nota dan tanpa tagihan tambahan = grand total & PPN
    mentah (tidak berubah satu rupiah pun). Nota batal item tidak dihitung: total pesanannya sudah turun saat batal."""
    tambahan = [x for x in (order.get("extra_billing_lines") or []) if isinstance(x, dict)]
    ongkir = sum(float(x.get("gross") or 0) for x in tambahan if x.get("jenis") == "ongkir")   # G4-A — bukan nilai barang
    grand = round(order_grand_total(order) - ongkir, 2)
    ppn = float(order.get("ppn_amount", order.get("tax", 0)) or 0) + sum(
        float(x.get("ppn") or 0) for x in tambahan if x.get("jenis") != "ongkir")
    oid = order.get("id")
    if oid:
        async for cn in db.credit_notes.find({"order_id": oid, "source": "amendment", "status": {"$ne": "void"}},
                                             {"_id": 0, "kind": 1, "gross_amount": 1, "ppn_amount": 1,
                                              "debit_note_offset": 1}):
            if (cn.get("kind") or "credit_note") != "credit_note":
                continue
            g = float(cn.get("gross_amount") or 0)
            part = g - float(cn.get("debit_note_offset") or 0)
            if part <= EPS or g <= EPS:
                continue
            grand -= part
            ppn -= float(cn.get("ppn_amount") or 0) * part / g
    grand, ppn = round(grand, 2), round(ppn, 2)
    return {"grand": grand, "ppn": ppn, "net": round(grand - ppn, 2)}


def order_advance_total(order: Dict[str, Any]) -> float:
    """Σ pembayaran ber-`gl_bucket=advance` (kas yang masuk lewat 2-1400)."""
    return round(sum(float(p.get("amount") or 0) for p in (order.get("payments") or [])
                     if p.get("gl_bucket") == ADVANCE_BUCKET), 2)


#: PK-32 — baris `payments[]` nota kredit amandemen: bagian tertangguh (`nota_tangguh`, pendapatannya belum diakui)
#: dan bagian yang dijurnal Cr 1-1200 (`nota_koreksi`, sudah dihitung `order_revenue_recognized` dari jurnalnya)
NOTE_BUCKETS = ("nota_koreksi", "nota_tangguh")


def order_direct_ar_paid(order: Dict[str, Any], exclude_receipt_id: str = "") -> float:
    """Σ pembayaran yang LANGSUNG mengkredit Piutang (bukan uang muka, bukan baris nota kredit amandemen)."""
    return round(sum(float(p.get("amount") or 0) for p in (order.get("payments") or [])
                     if p.get("gl_bucket") != ADVANCE_BUCKET and p.get("gl_bucket") not in NOTE_BUCKETS
                     and (not exclude_receipt_id or p.get("receipt_id") != exclude_receipt_id)), 2)


async def order_ar_room(order_id: str, exclude_receipt_id: str = "") -> float:
    """Piutang yang sudah LAHIR (pendapatan diakui) dan belum dilunasi, langsung maupun oleh uang muka yang sudah direklas —
    batas aman Cr 1-1200 untuk kwitansi baru; sisanya uang muka (2-1400). G6-B — dulu uang muka yang direklas tidak
    dihitung: uang kedua sesudah sebagian terkirim melunasi piutang yang sama sekali lagi."""
    if not await order_revenue_posted(order_id):
        return 0.0
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "payments": 1}) or {}
    ar = (await order_revenue_recognized(order_id))["ar"]
    return round(max(0.0, ar - order_direct_ar_paid(order, exclude_receipt_id) - await order_advance_reclassed(order_id)), 2)


async def tag_advance_payment(order_id: str, receipt_id: str) -> None:
    """Tandai pembayaran (payments[].receipt_id) sebagai uang muka yang belum diakui.

    PK-19 — satu dokumen sumber bisa punya LEBIH dari satu baris di pesanan yang sama (kwitansi kas + deposit), jadi
    SEMUA barisnya ditandai (dulu hanya baris pertama lewat `payments.$`)."""
    for _ in range(50):
        res = await db.sales_orders.update_one(
            {"id": order_id, "payments": {"$elemMatch": {"receipt_id": receipt_id,
                                                         "gl_bucket": {"$ne": ADVANCE_BUCKET}}}},
            {"$set": {"payments.$.gl_bucket": ADVANCE_BUCKET}})
        if not res.modified_count:
            break


async def order_advance_reclassed(order_id: str) -> float:
    """Netto uang muka yang sudah direklas ke Piutang (reklas − pembalik − bagian nota kredit yang kembali ke uang muka).
    G6-B — negatif = uang yang melunasi piutang langsung lalu jadi lebih karena notanya; menunggu piutang berikutnya."""
    flt = {"source_type": {"$in": ["advance_reclass", "advance_reclass_reversal", "amendment_credit_note"]},
           "$or": [{"ref.order_id": order_id}, {"source_id": order_id},
                   {"source_id": {"$regex": f"^{re.escape(order_id)}:"}}]}
    from services.muat_data import jumlah_per_akun
    per = (await jumlah_per_akun({**flt, "status": {"$ne": "void"}}, {ACC_UANG_MUKA_PELANGGAN})).get(ACC_UANG_MUKA_PELANGGAN)
    return round(per["debit"] - per["credit"], 2) if per else 0.0


#: G6-B — penanda baris bayar pesanan yang mungkin punya uang di 2-1400: uang muka, dan nota kredit yang membuat uang yang
#: sudah melunasi piutang jadi lebih (`post_amendment_credit_note`)
BUCKET_UANG_MUKA = (ADVANCE_BUCKET, "nota_koreksi")


def _mungkin_uang_muka(order: Dict[str, Any]) -> bool:
    return any(p.get("gl_bucket") in BUCKET_UANG_MUKA for p in order.get("payments") or [])


async def order_advance_unrecognized(order: Dict[str, Any]) -> float:
    """Uang muka yang MASIH kewajiban di 2-1400 (belum direklas karena barang belum keluar)."""
    if not _mungkin_uang_muka(order):
        return 0.0
    adv = order_advance_total(order)
    return round(max(0.0, adv - await order_advance_reclassed(order.get("id", ""))), 2)


async def post_advance_reclass(order: Dict[str, Any], *, tanggal: str = "") -> Optional[Dict[str, Any]]:
    """SATU aturan pembagian uang muka ↔ piutang satu pesanan, dua arah (G6-C). Uang muka yang menutup piutang selalu
    = min(uang muka, piutang yang sudah lahir − pelunasan langsung). Kurang dari itu → Dr 2-1400 Uang Muka Pelanggan /
    Cr 1-1200 Piutang; lebih dari itu → sebaliknya. Dipanggil sesudah tiap perubahan (kirim, uang masuk, retur, saldo
    dipakai, tutup sisa, dan pembatalannya); hanya selisihnya yang diposting, jadi aman diulang. source_id arah pertama:
    order_id, lalu `{order_id}:rc{n}`; arah baliknya `{order_id}:um{n}`. `tanggal` kosong = tanggal kirim terakhir.
    G1-I — urutannya dihitung SEBELUM saldo dibaca dan jurnalnya ditulis `sekali`: dua pencatat bersamaan memakai urutan
    yang sama, yang kedua ditolak lalu menghitung ulang sisanya."""
    sid = order.get("id")
    if not sid:
        return None
    hasil: Optional[Dict[str, Any]] = None
    for ke in range(4):   # dihitung lagi sesudah menulis: pencatat lain bisa mengubah pesanannya di sela ini
        order = await db.sales_orders.find_one({"id": sid}, {"_id": 0}) or order
        if not _mungkin_uang_muka(order):
            return hasil
        try:
            je = await _reklas_uang_muka(order, sid, tanggal)
        except JurnalSudahTercatat:
            if ke == 3:
                raise
            continue
        if je is None:
            return hasil
        hasil = je
    return hasil


async def seimbangkan_uang_muka(order_id: str) -> Optional[Dict[str, Any]]:
    """`post_advance_reclass` untuk perubahan yang terjadi HARI INI (retur, pembatalan, tutup sisa): jurnalnya bertanggal hari
    ini, bukan tanggal kirim yang bulannya mungkin sudah ditutup."""
    return await post_advance_reclass({"id": order_id}, tanggal=now_iso()) if order_id else None


async def _reklas_uang_muka(order: Dict[str, Any], sid: str, tanggal: str) -> Optional[Dict[str, Any]]:
    urut = {st: await db.journal_entries.count_documents(
        {"source_type": st, "$or": [{"ref.order_id": sid}, {"source_id": sid}]})
        for st in ("advance_reclass", "advance_reclass_reversal")}
    ar = (await order_revenue_recognized(sid))["ar"]
    # Piutang yang sudah dilunasi LANGSUNG (bukan lewat uang muka) tak boleh direklas lagi.
    target = round(min(order_advance_total(order), ar - order_direct_ar_paid(order)), 2)   # < 0 = pelunasan langsungnya sudah lebih
    if target < 0 and not await db.journal_entries.find_one(
            {"source_type": {"$in": ["sales_order", "shipment_revenue"]}, "$or": [{"ref.order_id": sid}, {"source_id": sid}],
             "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
        target = 0.0   # data awal: penjualannya tidak pernah dijurnal di sini, jadi uangnya juga bukan kelebihan
    delta = round(target - await order_advance_reclassed(sid), 2)
    if abs(delta) <= EPS:
        return None
    num = order.get("number", sid)
    if delta > 0:
        st, src = "advance_reclass", sid if urut["advance_reclass"] == 0 else f"{sid}:rc{urut['advance_reclass'] + 1}"
        lines = _balanced_pair(ACC_UANG_MUKA_PELANGGAN, ACC_PIUTANG, delta, f"Reklas uang muka → piutang {num}")
        ket, tgl = f"Uang muka {num} diakui sebagai pelunasan piutang", tanggal or await _revenue_date(order)
    else:
        st, src = "advance_reclass_reversal", f"{sid}:um{urut['advance_reclass_reversal'] + 1}"
        lines = _balanced_pair(ACC_PIUTANG, ACC_UANG_MUKA_PELANGGAN, -delta, f"Balik reklas uang muka {num}")
        ket, tgl = f"Uang {num} yang melebihi piutangnya kembali menjadi uang muka", tanggal or now_iso()
    return await _insert_entry(
        lines=lines, description=ket, date=tgl, source_type=st, source_id=src,
        entity_id=order.get("entity_id", ""), created_by="system", source_label=num,
        ref={"order_id": sid}, sekali=f"{st}:{src}")


async def post_advance_reclass_reversal(order: Dict[str, Any], receipt_id: str, amount: float,
                                        *, label: str = "") -> Optional[Dict[str, Any]]:
    """Kwitansi uang muka dibatalkan SETELAH (sebagian) direklas: kembalikan porsinya ke
    Piutang (Dr 1-1200 / Cr 2-1400) supaya net bersama jurnal void kas = Dr Piutang / Cr Kas.
    Besarnya = min(nominal kwitansi, netto yang sudah direklas). source_id `{order_id}:{receipt_id}`."""
    sid = order.get("id", "")
    amount = round(float(amount or 0), 2)
    if not sid or amount <= EPS:
        return None
    done = await order_advance_reclassed(sid)
    amount = round(min(amount, done), 2)
    if amount <= EPS:
        return None
    src = f"{sid}:{receipt_id}"
    if await _already_posted("advance_reclass_reversal", src):
        return None
    num = order.get("number", sid)
    lines = _balanced_pair(ACC_PIUTANG, ACC_UANG_MUKA_PELANGGAN, amount,
                           f"Balik reklas uang muka {num} · {label or receipt_id}")
    return await _insert_entry(
        lines=lines, description=f"Pembalikan reklas uang muka {num}", date=now_iso(),
        source_type="advance_reclass_reversal", source_id=src,
        entity_id=order.get("entity_id", ""), created_by="system", source_label=num,
        ref={"order_id": sid})


# ─── KEB-PDPT tahap 2 — pendapatan & HPP PER SURAT JALAN (pro-rata) ──────────
def _order_line_total(item: Dict[str, Any]) -> float:
    lt = item.get("line_total")
    if lt is None:
        lt = item.get("subtotal")
    if lt is None:
        lt = float(item.get("quantity") or 0) * float(item.get("price") or item.get("unit_price") or 0)
    return round(float(lt or 0), 2)


def _order_item_for(order: Dict[str, Any], product_id: str) -> Optional[Dict[str, Any]]:
    return next((it for it in order.get("items") or [] if it.get("product_id") == product_id), None)


async def porsi_kiriman(order: Dict[str, Any], shipment: Dict[str, Any]) -> float:
    """`shipment_value_share`; surat jalan lain pesanan ini hanya dibaca bila barangnya ada di beberapa baris."""
    return shipment_value_share(order, shipment, await _order_shipments(order.get("id") or "") if baris_pesanan.kembar(
        order, shipment.get("product_id", "")) else ())


def shipment_value_share(order: Dict[str, Any], shipment: Dict[str, Any], kiriman: Iterable[Dict[str, Any]]) -> float:
    """Porsi nilai pesanan (0..1) yang keluar lewat satu surat jalan = nilai baris × qty/qty baris. `kiriman` = semua surat jalan
    pesanan itu: menentukan baris mana yang keluar bila barangnya ada di beberapa baris (P1-G)."""
    total = round(sum(_order_line_total(it) for it in order.get("items") or []), 2)
    it = _order_item_for(order, shipment.get("product_id", ""))
    if total <= EPS or not it:
        return 0.0
    if baris_pesanan.kembar(order, shipment.get("product_id", "")):
        keluar = baris_pesanan.per_kiriman(order, kiriman, shipment)
        return max(0.0, min(1.0, sum(_order_line_total(b) * q / baris_pesanan.dasar(b) for b, q in keluar) / total))
    line_qty = float(it.get("base_quantity") or it.get("quantity") or 0)
    if line_qty <= 0:
        return 0.0
    frac = min(1.0, float(shipment.get("qty") or 0) / line_qty)
    return max(0.0, min(1.0, _order_line_total(it) * frac / total))


async def _is_closing_shipment(order: Dict[str, Any], shipment: Dict[str, Any]) -> bool:
    """Surat jalan PENUTUP: pesanan sudah shipped/done dan tidak ada surat jalan lain
    yang belum berjurnal → ambil SISA supaya total pendapatan tepat = grand total."""
    if order.get("status") not in FULLY_SHIPPED_STATUSES:
        return False
    others = [s for s in await _order_shipments(order["id"]) if s.get("id") != shipment.get("id")]
    for s in others:
        if not await _already_posted("shipment_revenue", s.get("id", "")):
            return False
    return True


async def post_shipment_revenue(shipment: Dict[str, Any],
                                order: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Pendapatan pro-rata satu surat jalan: Dr 1-1200 Piutang = porsi grand total;
    Cr 4-1000 Pendapatan = porsi (grand − PPN); Cr 2-1200 PPN Keluaran = porsi PPN.
    Idempotent (source_type shipment_revenue, source_id shipment.id, ref.order_id)."""
    shid, oid = shipment.get("id"), shipment.get("order_id")
    if not shid or not oid or shipment.get("status") in SHIPMENT_DEAD:
        return None
    order = order or await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    if not order or order.get("status") in DEAD_STATUSES:
        return None
    if await _already_posted("sales_order", oid):      # jalur lama per pesanan — jangan dobel
        return None
    if await _already_posted("shipment_revenue", shid):
        return None
    # PK-32 (FX-12/FX-14) — basis = NILAI EFEKTIF (nilai tagihan − nota kredit amandemen); tanpa nota = grand total.
    eff = await order_effective_totals(order)
    grand = eff["grand"]
    ppn_total = eff["ppn"]
    rev_total = round(grand - ppn_total, 2)
    if grand <= EPS:
        return None
    done = await order_revenue_recognized(oid, order)   # BSK — akun pendapatan pesanan ini
    if await _is_closing_shipment(order, shipment):
        rev = round(rev_total - done["revenue"], 2)
        ppn = round(ppn_total - done["ppn"], 2)
    else:
        from services.koreksi_sesudah_retur import nilai_kirim   # G6-B putaran 4 — harga berlaku, bukan rata-rata sisa pesanan
        share, pas = await porsi_kiriman(order, shipment), await nilai_kirim(order, shipment)
        rev = round(min(pas["net"] if pas else rev_total * share, rev_total - done["revenue"]), 2)
        ppn = round(min(pas["ppn"] if pas else ppn_total * share, ppn_total - done["ppn"]), 2)
    if rev <= EPS and ppn <= EPS:
        return None
    num, sj = order.get("number", oid), shipment.get("shipment_no", shid)
    ar = round(rev + max(ppn, 0.0), 2)
    from services import bs_penjualan as _bsp   # BSK
    lines = [{"account_code": ACC_PIUTANG, "debit": ar, "credit": 0.0,
              "description": f"Piutang {num} · {sj}"},
             await _bsp.baris_pendapatan(order, rev, f"Penjualan {num} · {sj}")]   # BSK — Pesanan BS: Penjualan BS
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_OUT, "debit": 0.0, "credit": ppn,
                      "description": f"PPN Keluaran {num} · {sj}"})
    return await _insert_entry(
        lines=lines, description=f"Pengakuan penjualan {num} · {sj}",
        date=shipment.get("created_at") or now_iso(), source_type="shipment_revenue",
        source_id=shid, entity_id=order.get("entity_id", ""), created_by="system",
        source_label=sj, ref={"order_id": oid, "order_number": num})


async def post_shipment_cogs(shipment: Dict[str, Any],
                             order: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """HPP satu surat jalan: Dr 5-1000 / Cr 1-1300 = qty keluar × cost baris (roll aktual/WAC)."""
    shid, oid = shipment.get("id"), shipment.get("order_id")
    if not shid or not oid or shipment.get("status") in SHIPMENT_DEAD:
        return None
    order = order or await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    if not order or order.get("status") in DEAD_STATUSES:
        return None
    if await _already_posted("sales_cogs", oid) or await _already_posted("shipment_cogs", shid):
        return None
    it = _order_item_for(order, shipment.get("product_id", ""))
    qty = float(shipment.get("qty") or 0)
    if not it or qty <= 0:
        return None
    snap = shipment.get("rolls") or []
    if snap:
        # FN-11 — snapshot biaya per roll yang BENAR-BENAR keluar pada surat jalan ini. PK-27 (IV-07) — SEMUA roll,
        # termasuk yang berbiaya 0 (dulu satu roll berbiaya 0 menjatuhkan seluruh surat jalan ke rata-rata roll
        # pesanan berbiaya > 0 × qty → HPP lebih besar dari nilai roll yang keluar). Σ dalam sen (`02` D5).
        cogs = from_cents(sum(
            to_cents(r["extended_cost"]) if r.get("extended_cost") is not None
            else to_cents(float(r.get("unit_cost") or 0) * float(r.get("length") or 0)) for r in snap))
    else:  # surat jalan lama tanpa snapshot → rata-rata roll pesanan (perilaku lama)
        cogs = round(qty * await _order_item_unit_cost(order, it), 2)
    if cogs <= EPS:
        return None
    num, sj = order.get("number", oid), shipment.get("shipment_no", shid)
    lines = _balanced_pair(ACC_HPP, ACC_PERSEDIAAN, cogs, f"HPP penjualan {num} · {sj}")
    return await _insert_entry(
        lines=lines, description=f"HPP penjualan {num} · {sj}",
        date=shipment.get("created_at") or now_iso(), source_type="shipment_cogs",
        source_id=shid, entity_id=order.get("entity_id", ""), created_by="system",
        source_label=sj, ref={"order_id": oid, "order_number": num})


async def _revenue_date(order: Dict[str, Any]) -> str:
    """Tanggal JE = tanggal EVENT pengakuan (pengiriman/pembayaran), bukan created_at."""
    ship = await db.shipments.find_one(
        {"order_id": order.get("id"), "status": {"$nin": list(SHIPMENT_DEAD)}}, {"_id": 0, "created_at": 1},
        sort=[("created_at", -1)])
    if ship and ship.get("created_at"):
        return ship["created_at"]
    if order.get("delivered_at"):
        return order["delivered_at"]
    pays = order.get("payments") or []
    if pays:
        last = pays[-1]
        return last.get("date") or last.get("created_at") or now_iso()
    return order.get("created_at") or now_iso()


def _balanced_pair(debit_acc: str, credit_acc: str, amount: float, desc: str) -> List[Dict[str, Any]]:
    return [
        {"account_code": debit_acc, "debit": amount, "credit": 0.0, "description": desc},
        {"account_code": credit_acc, "debit": 0.0, "credit": amount, "description": desc},
    ]


async def post_sales_order(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pengakuan pendapatan: Dr Piutang/Kas = grand_total; Cr Pendapatan = DPP; Cr PPN Keluaran."""
    if order.get("status") in DEAD_STATUSES:
        return None
    if not _revenue_eligible(order):
        return None
    sid = order.get("id")
    if not sid or await _already_posted("sales_order", sid):
        return None
    # KEB-PDPT tahap 2 — pesanan yang punya surat jalan dijurnal per surat jalan.
    if await db.shipments.find_one({"order_id": sid, "status": {"$nin": list(SHIPMENT_DEAD)}}, {"_id": 0, "id": 1}):
        return None
    # PK-32 — nilai efektif dikurangi bagian yang sudah dijurnal nota koreksi pesanan (tanpa nota = grand total).
    eff = await order_effective_totals(order)
    amd = await order_amendment_recognized(sid)
    grand = round(eff["grand"] - amd["revenue"] - amd["ppn"], 2)
    if grand <= EPS:
        return None
    ppn = round(eff["ppn"] - amd["ppn"], 2)
    is_cash = order_payment_method(order) in NON_AR_METHODS
    debit_acc, ref = ACC_PIUTANG, None
    if is_cash:   # Kas & Bank 1 (R6) — tanpa dokumen kas: akun lama; PT aktif → ditandai belum tertaut
        kas = await akun_kas_tanpa_dokumen(order.get("entity_id", ""), "kas_besar")
        debit_acc = kas["account_code"]
        ref = {"kas_belum_tertaut": True} if kas["belum_tertaut"] else None
    num = order.get("number", sid)
    lines = [{"account_code": debit_acc, "debit": grand, "credit": 0.0,
              "description": f"{'Tunai' if is_cash else 'Piutang'} {num}"}]
    # F-10 — basis pendapatan = HARGA JUAL (grand − PPN), BUKAN DPP Nilai Lain (11/12).
    # DPP nilai lain hanya representasi Faktur Pajak; akuntansi memakai harga jual.
    rev = round(grand - ppn, 2)
    from services import bs_penjualan as _bsp   # BSK
    lines.append(await _bsp.baris_pendapatan(order, rev, f"Penjualan {num}"))   # BSK — Pesanan BS: Penjualan BS
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_OUT, "debit": 0.0, "credit": ppn,
                      "description": f"PPN Keluaran {num}"})
    diff = round(grand - (rev + (ppn if ppn > EPS else 0)), 2)
    if abs(diff) > EPS:
        if diff > 0:
            lines.append({"account_code": ACC_PENDAPATAN_LAIN, "debit": 0.0, "credit": diff, "description": "Pembulatan"})
        else:
            lines.append({"account_code": ACC_PENDAPATAN_LAIN, "debit": -diff, "credit": 0.0, "description": "Pembulatan"})
    return await _insert_entry(
        lines=lines, description=f"Pengakuan penjualan {num}", date=await _revenue_date(order),
        source_type="sales_order", source_id=sid, entity_id=order.get("entity_id", ""),
        created_by="system", source_label=num, ref=ref)


COGS_ROLL_STATUSES = ["reserved", "committed", "picked", "packed", "in_transit_sales", "delivered"]


async def _order_item_unit_cost(order: Dict[str, Any], item: Dict[str, Any]) -> float:
    """F-7 — cost per unit untuk 1 baris order (engine costing TUNGGAL).

    Prioritas: (1) roll AKTUAL yang dialokasikan ke order (tertimbang length_initial),
    (2) snapshot cost-at-sale `item.unit_cost`, (3) WAC `costing_service` (fallback)."""
    pid = item.get("product_id", "")
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order.get("id"), "product_id": pid,
         "status": {"$in": COGS_ROLL_STATUSES}},
        {"_id": 0, "unit_cost": 1, "base_unit_cost": 1, "length_initial": 1}).to_list(2000)
    tot_c, tot_w = 0.0, 0.0
    for r in rolls:
        c = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
        w = float(r.get("length_initial") or 0)
        if c > 0 and w > 0:
            tot_c += c * w
            tot_w += w
    if tot_w > 0:
        return round(tot_c / tot_w, 2)
    snap = float(item.get("unit_cost") or 0)
    if snap > 0:
        return snap
    w = await costing_service.wac_for_product(pid, entity_id=order.get("entity_id") or None)
    return float(w.get("wac") or 0)


async def post_order_cogs(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """F3/F-7 — HPP penjualan: Dr HPP / Cr Persediaan = Σ(qty × cost roll aktual).
    Idempotent (source_type='sales_cogs'). Skip bila cost tak diketahui (0)."""
    if order.get("status") in DEAD_STATUSES:
        return None
    if not _revenue_eligible(order):
        return None
    sid = order.get("id")
    if not sid or await _already_posted("sales_cogs", sid):
        return None
    if await db.shipments.find_one({"order_id": sid, "status": {"$nin": list(SHIPMENT_DEAD)}}, {"_id": 0, "id": 1}):
        return None
    eid = order.get("entity_id", "")
    total_cogs = 0.0
    for it in order.get("items", []):
        qty = float(it.get("base_quantity", it.get("quantity", 0)) or 0)
        if qty <= 0:
            continue
        total_cogs += qty * await _order_item_unit_cost(order, it)
    total_cogs = round(total_cogs, 2)
    if total_cogs <= EPS:
        return None
    num = order.get("number", sid)
    lines = _balanced_pair(ACC_HPP, ACC_PERSEDIAAN, total_cogs, f"HPP penjualan {num}")
    return await _insert_entry(
        lines=lines, description=f"HPP penjualan {num}", date=await _revenue_date(order),
        source_type="sales_cogs", source_id=sid, entity_id=eid,
        created_by="system", source_label=num)


# ─── M-3 — Inter-company transfer JE (at-cost) ───────────────────────────────

async def _transfer_items_value_at_cost(
    transfer: Dict[str, Any], source_entity_id: str
) -> Dict[str, Any]:
    """Hitung nilai transfer at-cost dari WAC per produk di entitas SUMBER.
    Return {total, breakdown:[{product_id, sku, name, qty, unit_cost, value}]}."""
    from services.costing_service import wac_for_product
    breakdown: List[Dict[str, Any]] = []
    total = 0.0
    for it in transfer.get("items", []) or []:
        qty = float(it.get("qty") or it.get("quantity") or 0)
        if qty <= 0:
            continue
        pid = it.get("product_id")
        if not pid:
            continue
        wac = await wac_for_product(pid, entity_id=source_entity_id, use_cache=False)
        snap = it.get("unit_cost_snapshot")   # G3 D4-INTERCO-02 — biaya aktual roll yang dipindah
        unit_cost = float(snap) if snap is not None else float(wac.get("wac") or 0)
        value = round(qty * unit_cost, 2)
        breakdown.append({
            "product_id": pid, "sku": it.get("sku", "") or wac.get("sku", ""),
            "name": it.get("product_name", "") or wac.get("name", ""),
            "qty": round(qty, 2), "unit_cost": round(unit_cost, 2), "value": value,
            "cost_source": "roll_snapshot" if snap is not None else wac.get("source", "none"),
        })
        total += value
    return {"total": round(total, 2), "breakdown": breakdown}


async def post_intercompany_transfer(transfer: Dict[str, Any]) -> Dict[str, Any]:
    """M-3 — Posting JE saat kepemilikan roll berpindah antar-PT (at-cost).

    Konservatif (no IC profit sampai barang dijual ke external): senilai WAC-cost
    di entitas SUMBER.

    Buku B (source):  Dr `1-1250` IC-AR         / Cr `1-1300` Persediaan
    Buku E (dest):    Dr `1-1300` Persediaan    / Cr `2-1250` IC-AP

    Idempotent via source_type='inter_company_transfer' + source_id=transfer_id
    (dicek terpisah untuk sisi src dan dst via source_label suffix ':src' / ':dst').

    Jika total cost = 0 (barang tak ber-cost di source), JE dilewati dan return
    metadata dengan `posted=False` — bukan error.
    """
    tid = transfer.get("id")
    src = transfer.get("source_entity_id")
    dst = transfer.get("dest_entity_id")
    if not (tid and src and dst) or src == dst:
        return {"posted": False, "reason": "invalid_transfer", "total": 0.0}

    # G3 D4-INTERCO-01 — guard PER SISI (bukan OR): satu sisi yang sudah ada tidak berarti selesai;
    # sisi yang hilang diposting dengan nilai sisi yang ada, lalu pasangan ditautkan (idempoten).
    src_id = f"{tid}:src"
    dst_id = f"{tid}:dst"
    q_act = {"source_type": "inter_company_transfer", "status": {"$ne": "void"}}
    have_src = await db.journal_entries.find_one({**q_act, "source_id": src_id}, {"_id": 0})
    have_dst = await db.journal_entries.find_one({**q_act, "source_id": dst_id}, {"_id": 0})
    if have_src and have_dst and have_src.get("intercompany_pair_id") and have_dst.get("intercompany_pair_id"):
        return {"posted": False, "reason": "already_posted", "total": 0.0}

    valuation = await _transfer_items_value_at_cost(transfer, src)
    total = float(valuation["total"])
    done = have_src or have_dst
    if done:
        total = round(sum(float(l.get("debit", 0) or 0) for l in done.get("lines") or []), 2)
    if total <= EPS:
        return {"posted": False, "reason": "zero_cost", "total": 0.0,
                "breakdown": valuation["breakdown"]}

    code = transfer.get("code") or tid
    pair_id = f"ict_{tid}"
    date = transfer.get("approved_at") or transfer.get("updated_at") or now_iso()
    desc_src = f"Transfer antar-PT {code} → {dst} (at-cost)"
    desc_dst = f"Transfer antar-PT {code} ← {src} (at-cost)"

    # Buku SOURCE: Dr IC-AR / Cr Persediaan
    je_src = have_src or await _insert_entry(
        lines=_balanced_pair(ACC_IC_AR, ACC_PERSEDIAAN, total, desc_src), description=desc_src, date=date,
        source_type="inter_company_transfer", source_id=src_id, entity_id=src,
        created_by="system", source_label=code,
    )
    # Buku DEST: Dr Persediaan / Cr IC-AP
    je_dst = have_dst or await _insert_entry(
        lines=_balanced_pair(ACC_PERSEDIAAN, ACC_IC_AP, total, desc_dst), description=desc_dst, date=date,
        source_type="inter_company_transfer", source_id=dst_id, entity_id=dst,
        created_by="system", source_label=code,
    )

    # Tautkan pair (untuk audit/konsolidasi). Set pair_id sekaligus + counterpart
    # per-baris dalam DUA update_one terpisah (src.counterpart=dst, dst.counterpart=src).
    await db.journal_entries.update_one(
        {"id": je_src["id"]},
        {"$set": {"intercompany_pair_id": pair_id,
                  "intercompany_counterpart_entity_id": dst,
                  "updated_at": now_iso()}},
    )
    await db.journal_entries.update_one(
        {"id": je_dst["id"]},
        {"$set": {"intercompany_pair_id": pair_id,
                  "intercompany_counterpart_entity_id": src,
                  "updated_at": now_iso()}},
    )

    return {
        "posted": True, "total": total, "pair_id": pair_id,
        "source_je": {"id": je_src["id"], "number": je_src["number"], "entity_id": src},
        "dest_je": {"id": je_dst["id"], "number": je_dst["number"], "entity_id": dst},
        "breakdown": valuation["breakdown"],
    }


# ─── F-8 — Suspense (1-9999): laporan, saldo, reklasifikasi ──────────────────

async def suspense_report(scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Saldo & daftar jurnal yang menyentuh akun Suspense (wajib nol sebelum tutup buku)."""
    sus = await _known("lain.suspense")
    q = {**(scope or {}), "status": {"$ne": "void"}, "lines.account_code": {"$in": sus}}
    entries = await db.journal_entries.find(q, {
        "_id": 0, "id": 1, "number": 1, "date": 1, "description": 1, "source_type": 1, "source_label": 1, "entity_id": 1,
        "lines.account_code": 1, "lines.debit": 1, "lines.credit": 1}).sort("date", -1).to_list(None)
    balance = 0.0
    items: List[Dict[str, Any]] = []
    for je in entries:
        d = c = 0.0
        for l in je.get("lines", []):
            if l.get("account_code") in sus:
                d += float(l.get("debit", 0) or 0)
                c += float(l.get("credit", 0) or 0)
        balance += d - c
        items.append({"id": je["id"], "number": je.get("number", ""), "date": je.get("date", ""),
                      "description": je.get("description", ""), "source_type": je.get("source_type", ""),
                      "source_label": je.get("source_label", ""), "entity_id": je.get("entity_id", ""),
                      "suspense_debit": round(d, 2), "suspense_credit": round(c, 2)})
    return {"account_code": ACC_SUSPENSE, "account_name": "Suspense (Sementara)",
            "balance": round(balance, 2), "entry_count": len(items), "items": items}


async def suspense_balance(entity_id: str, as_of: str = "") -> float:
    """Saldo bersih (debit − kredit) akun Suspense per entitas s/d tanggal `as_of`."""
    sus = await _known("lain.suspense")
    q: Dict[str, Any] = {"entity_id": entity_id, "status": {"$ne": "void"},
                         "lines.account_code": {"$in": sus}}
    if as_of:
        q["date"] = {"$lte": as_of[:10] + "T23:59:59.9999"}
    bal = 0.0
    async for je in db.journal_entries.find(q, {"_id": 0, "lines": 1}):
        for l in je.get("lines", []):
            if l.get("account_code") in sus:
                bal += float(l.get("debit", 0) or 0) - float(l.get("credit", 0) or 0)
    return round(bal, 2)


async def sisa_suspense(entity_id: str, side: str, sejak: str) -> float:
    """G7-T3 — isi akun sementara PT ini di sisi `side` yang masih bisa dipindahkan bertanggal `sejak`: saldo terkecil sejak
    akhir hari itu sampai sekarang, sehingga pemindahan bertanggal mundur tidak memakai isi yang sudah dipindahkan
    belakangan atau yang belum masuk. Dihitung dalam sen."""
    sus = await _known("lain.suspense")
    arah = 1 if side == "debit" else -1
    per_hari: Dict[str, int] = {}
    async for je in db.journal_entries.find(
            {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": sus}},
            {"_id": 0, "date": 1, "lines.account_code": 1, "lines.debit": 1, "lines.credit": 1}):
        hari = max(str(je.get("date") or "")[:10], sejak)
        per_hari[hari] = per_hari.get(hari, 0) + sum(
            arah * (to_cents(float(ln.get("debit") or 0)) - to_cents(float(ln.get("credit") or 0)))
            for ln in je["lines"] if ln.get("account_code") in sus)
    saldo, sisa = 0, None
    for hari in sorted({sejak, *per_hari}):
        saldo += per_hari.get(hari, 0)
        sisa = saldo if sisa is None else min(sisa, saldo)
    return from_cents(max(sisa or 0, 0))


async def _urutan_reklas_suspense(entity_id: str) -> int:
    js = await db.journal_entries.find({"entity_id": entity_id, "source_type": "suspense_reclass"},
                                       {"_id": 0, "urutan_reklas": 1}).to_list(None)
    return max([len(js), *(int(j.get("urutan_reklas") or 0) for j in js)]) + 1


async def reclass_suspense(*, amount: float, side: str, target_account: str, note: str,
                           entity_id: str, actor_name: str, date: str = "") -> Dict[str, Any]:
    """F-8 — reklasifikasi saldo suspense ke akun yang benar (JE source suspense_reclass).

    side = posisi saldo suspense SAAT INI yang mau dibersihkan:
    'credit' (kas masuk tak dikenal) → Dr Suspense / Cr target; 'debit' → sebaliknya.

    S4 (pelatihan 18 Nov) — `date` (YYYY-MM-DD, opsional, ≤ hari ini) = tanggal buku jurnal reklas. Dulu selalu hari
    ini: saldo suspense Oktober yang ditemukan awal November direklas ke NOVEMBER, sehingga gerbang tutup buku Oktober
    (K-15, saldo per akhir periode) tetap terblokir. Periode tertutup tetap ditolak `_insert_entry`.

    G7-T3 — nominalnya paling banyak sebesar sisa (`sisa_suspense`). Satu pemindah per PT (`kunci_pesanan`), dipegang sejak
    sebelum sisa dibaca sampai jurnalnya tertulis; bila kuncinya kedaluwarsa, basis data menolak yang kedua karena jurnalnya
    ber-`_id` urutan yang diambil sebelum sisa dibaca."""
    from services.book_date import tanggal_buku
    try:
        tgl = tanggal_buku(date or None)
    except ValueError:
        raise ValueError("Tanggal reklasifikasi tidak dikenali (YYYY-MM-DD).")
    if tgl > tanggal_buku():
        raise ValueError("Tanggal reklasifikasi tidak boleh di masa depan.")
    amount = round(float(amount or 0), 2)
    if amount <= 0:
        raise ValueError("Nominal reklasifikasi harus lebih dari 0.")
    if side not in ("debit", "credit"):
        raise ValueError("side harus 'debit' atau 'credit'.")
    if target_account == ACC_SUSPENSE:
        raise ValueError("Akun tujuan tidak boleh akun suspense itu sendiri.")
    acc = await db.gl_accounts.find_one(
        {"code": target_account, "entity_id": {"$in": [None, ""]}}, {"_id": 0})
    if not acc:
        raise ValueError(f"Akun '{target_account}' tidak ditemukan.")
    if not acc.get("is_postable", True):
        raise ValueError(f"Akun '{target_account}' adalah header — pilih akun detail (postable).")
    await assert_no_control_accounts([target_account], entity_id, aksi="reklas_suspense")   # PK-36 (IC-06)
    desc = (note or "").strip() or "Reklasifikasi saldo suspense"
    if side == "credit":
        lines = [{"account_code": ACC_SUSPENSE, "debit": amount, "credit": 0.0, "description": desc},
                 {"account_code": target_account, "debit": 0.0, "credit": amount, "description": desc}]
    else:
        lines = [{"account_code": target_account, "debit": amount, "credit": 0.0, "description": desc},
                 {"account_code": ACC_SUSPENSE, "debit": 0.0, "credit": amount, "description": desc}]
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"akun_sementara:{entity_id}", "memindahkan isi akun sementara",
                             sebutan="Akun sementara PT ini"):
        await enforce_closed_period_guard(entity_id, tgl, source_type="suspense_reclass", can_backdate=True)
        urutan = await _urutan_reklas_suspense(entity_id)
        sisa = await sisa_suspense(entity_id, side, tgl)
        if to_cents(amount) > to_cents(sisa):
            raise ValueError(await _pesan_sisa_suspense(entity_id, side, tgl, sisa))
        try:
            return await _insert_entry(
                lines=lines, description=f"Reklas suspense → {target_account} · {desc}",
                date=tgl if date else now_iso(), source_type="suspense_reclass", source_id=new_id("reclass"),
                entity_id=entity_id, created_by=actor_name, source_label="Suspense",
                sekali=f"suspense_reclass:{entity_id}:{urutan}", isi={"urutan_reklas": urutan})
        except JurnalSudahTercatat as exc:
            raise ValueError("Isi akun sementara ini baru saja dipindahkan orang lain. Muat ulang, lalu periksa "
                             "sisanya.") from exc


async def _periksa_isi_akun_sementara(entity_id: str, lines: List[Dict[str, Any]], date: str) -> None:
    """PP-14 (PG-585) — jurnal manual yang memindahkan isi akun sementara dibatasi isinya, sama dengan Reklas."""
    from services.book_date import tanggal_buku
    sus = await _known("lain.suspense")
    gerak = to_cents(sum(float(b["debit"]) - float(b["credit"]) for b in lines if b["account_code"] in sus))
    if not gerak:
        return
    side, tgl = "credit" if gerak > 0 else "debit", tanggal_buku(date or None)
    sisa = await sisa_suspense(entity_id, side, tgl)
    if 0 < to_cents(sisa) < abs(gerak):   # kosong atau di sisi yang sama = menambah isinya, boleh
        raise ValueError(await _pesan_sisa_suspense(entity_id, side, tgl, sisa))


async def _pesan_sisa_suspense(entity_id: str, side: str, tgl: str, sisa: float) -> str:
    from services.book_date import tanggal_panjang
    from services.cash_ledger import _nama_pt
    nama, sisi = await _nama_pt(entity_id), "debit" if side == "debit" else "kredit"
    lain = await sisa_suspense(entity_id, "credit" if side == "debit" else "debit", tgl)
    tgl = tanggal_panjang(tgl)
    if sisa > 0:
        return (f"Isi akun sementara {nama} yang bisa dipindahkan bertanggal {tgl} tinggal {rupiah(sisa)} di sisi "
                f"{sisi}. Kurangi nominalnya.")
    if lain > 0:
        return (f"Isi akun sementara {nama} pada {tgl} ada di sisi {'kredit' if sisi == 'debit' else 'debit'} "
                f"({rupiah(lain)}), bukan {sisi}. Ganti posisi saldonya.")
    return f"Akun sementara {nama} sudah kosong pada {tgl}, atau isinya sudah dipindahkan sesudah tanggal itu."


async def reverse_order_journals(order_id: str, reason: str = "",
                                 actor_name: str = "system") -> List[Dict[str, Any]]:
    """Gelombang 1 F-1 — jurnal balik otomatis saat order batal/expired (audit trail utuh)."""
    out: List[Dict[str, Any]] = []
    entries = await db.journal_entries.find(
        {"$or": [{"source_id": order_id, "source_type": {"$in": ["sales_order", "sales_cogs"]}},
                 # KEB-PDPT tahap 2 — jurnal per surat jalan & reklas uang muka ikut dibalik
                 {"ref.order_id": order_id,
                  "source_type": {"$in": ["shipment_revenue", "shipment_cogs", "advance_reclass"]}}],
         "status": {"$ne": "void"}}, {"_id": 0}).to_list(200)
    for je in entries:
        # G4-A — pengakuan uang muka bisa sudah dibalik sebagian (surat jalan atau tagihan ongkirnya dibatalkan): yang sudah
        # kembali tidak dibalik dua kali, sisanya dibalik sekaligus di bawah
        if je["source_type"] == "advance_reclass" and not await reversal_of(je) \
                and await order_advance_reclassed(order_id) < round(sum(float(x.get("debit") or 0) for x in je["lines"]), 2) - EPS:
            continue
        rev_type = f"{je['source_type']}_reversal"
        rev_src = order_id if je["source_type"] in ("sales_order", "sales_cogs") else je["source_id"]
        rev, created = await _reverse_once_ex(   # PK-10 — satu jalur pembalik
            je, source_type=rev_type, source_id=rev_src, date=now_iso(),
            description=f"Reversal {je.get('number')} — {reason or 'order dibatalkan'}", created_by=actor_name,
            source_label=je.get("source_label", ""), line_prefix="Reversal:", reason=reason)
        if created:
            out.append(rev)
    if any(je["source_type"] == "advance_reclass" for je in entries):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {"id": order_id, "entity_id": entries[0].get("entity_id", "")}
        sisa = await post_advance_reclass_reversal(order, "batal", await order_advance_reclassed(order_id), label=reason or "order dibatalkan")
        if sisa:
            out.append(sisa)
    return out


async def reverse_document(source_type: str, source_id: str, *, reason: str = "",
                           actor_name: str = "system",
                           extra_source_types: Optional[List[str]] = None,
                           rev_suffix: str = "_reversal",
                           date: str = "", tanpa_asal: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """R5.4 — Reversal generik: balik SEMUA JE non-void utk (source_type[+extra], source_id)
    dengan reversing entry (Dr↔Cr). Append-only (JE asal tetap 'posted', ditandai reversed=True)
    agar audit trail utuh. Idempotent per (f'{type}{rev_suffix}', source_id).

    Dipakai R5.4 untuk membatalkan settle retur, redeem/adjust store credit, dll. tanpa
    menghapus data — trial balance otomatis nol (asal + reversal saling meniadakan).

    `tanpa_asal` = `{entity_id, lines, label}` — dokumennya dicatat TANPA jurnal (mode adaptasi) tetapi pembatalannya
    harus berjurnal (`adaptasi_service.pembatalan_tanpa_jurnal`): `lines` (sudah dibalik,
    `baris_batal_hapus_persediaan`) diterbitkan sebagai jurnal pembaliknya, sekali per (`{source_type}{rev_suffix}`,
    `source_id`)."""
    out: List[Dict[str, Any]] = []
    if not source_id:
        return out
    types = [source_type] + list(extra_source_types or [])
    entries = await db.journal_entries.find(
        {"source_id": source_id, "source_type": {"$in": types}, "status": {"$ne": "void"}},
        {"_id": 0}).to_list(50)
    for je in entries:
        rev_type = f"{je['source_type']}{rev_suffix}"
        # PK-10 — satu jalur pembalik; sudah dibalik (oleh mekanisme apa pun) → jurnal pembaliknya dikembalikan.
        rev = await _reverse_once(
            je, source_type=rev_type, source_id=source_id, date=date or now_iso(),
            description=f"Reversal {je.get('number')} — {reason or 'koreksi/pembatalan'}", created_by=actor_name,
            source_label=je.get("source_label", ""), line_prefix="Reversal:", reason=reason)
        if rev and rev not in out:
            out.append(rev)
    if tanpa_asal and not entries:
        rev_type = f"{source_type}{rev_suffix}"
        ada = await db.journal_entries.find_one(
            {"source_type": rev_type, "source_id": source_id, "status": {"$ne": "void"}}, {"_id": 0})
        out.append(ada or await _insert_entry(
            lines=tanpa_asal["lines"], date=date or now_iso(), source_type=rev_type, source_id=source_id,
            description=f"Reversal {tanpa_asal['label']} — {reason or 'koreksi/pembatalan'}",
            entity_id=tanpa_asal["entity_id"], created_by=actor_name, source_label=tanpa_asal["label"]))
    return out


async def post_goods_receipt(*, task_id: str, entity_id: str, amount: float,
                             label: str = "", date: str = "", po_id: str = "") -> Optional[Dict[str, Any]]:
    """Gelombang 1 F-3 — GR → GL: Dr Persediaan / Cr GR-IR (barang diterima belum ditagih).
    PK-28 — `po_id` → `ref.po_id` jurnal (sisa GR/IR per PO, `vendor_bill_service.grir_by_po`)."""
    amount = round(float(amount or 0), 2)
    if amount <= EPS or not task_id or await _already_posted("goods_receipt", task_id):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_PERSEDIAAN, ACC_GRIR, amount, f"Penerimaan barang {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Penerimaan barang {label}".strip(), date=date or now_iso(),
        source_type="goods_receipt", source_id=task_id, entity_id=entity_id,
        created_by="system", source_label=label, ref={"po_id": po_id} if po_id else None)


async def post_grir_clearing(po: Dict[str, Any], clearing: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PK-28 (IV-03) — kliring sisa GR/IR satu PO ke akun selisih harga pembelian (`pembelian.selisih_harga`).

      `direction="debit_grir"`  (sisa kredit, balance > 0) → Dr GR/IR / Cr selisih harga
      `direction="kredit_grir"` (sisa debit,  balance < 0) → Dr selisih harga / Cr GR/IR
    Nominal = `clearing.amount` (positif). Akun GR/IR dan akun selisih dari pemetaan PT PO (`02` P9). Idempoten per
    unsur kliring (`source_id = "<po_id>:<seq>"`). Tanggal = hari kliring (`clearing.at`)."""
    po_id, seq = po.get("id") or "", int(clearing.get("seq") or 0)
    amount = round(float(clearing.get("amount") or 0), 2)
    src = f"{po_id}:{seq}"
    if not po_id or not seq or amount <= EPS or await _already_posted("grir_clearing", src):
        return None
    eid = po.get("entity_id") or DEFAULT_ENTITY_ID
    selisih = await account_for("pembelian.selisih_harga", eid)
    if not selisih:
        raise JournalValidationError('Akun "Selisih harga pembelian" belum diatur untuk PT ini.')
    await seed_default_coa()
    num = po.get("po_number") or po_id
    desc = f"Kliring GR/IR {num} — {clearing.get('reason') or ''}".strip(" —")
    grir = {"account_key": "pembelian.gr_ir", "description": desc}
    lawan = {"account_key": "pembelian.selisih_harga", "description": desc}
    if clearing.get("direction") == "kredit_grir":
        lines = [{**lawan, "debit": amount, "credit": 0.0}, {**grir, "debit": 0.0, "credit": amount}]
    else:
        lines = [{**grir, "debit": amount, "credit": 0.0}, {**lawan, "debit": 0.0, "credit": amount}]
    return await _insert_entry(
        lines=lines, description=f"Kliring GR/IR {num}", date=clearing.get("at") or now_iso(),
        source_type="grir_clearing", source_id=src, entity_id=eid, created_by=clearing.get("by") or "system",
        source_label=f"{num} · kliring {seq}", ref={"po_id": po_id})


# ── M2 (Makloon/Subcon) — WIP-at-vendor postings ─────────────────────────────

async def post_subcon_issue(*, mko_id: str, step_seq: int, entity_id: str,
                            amount: float, label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """M2 — Keluarkan bahan KN ke makloon: Dr WIP (1-1350) / Cr Persediaan (1-1300).
    Nilai = WAC bahan yang di-issue. Idempotent per (mko,step)."""
    amount = round(float(amount or 0), 2)
    src = f"{mko_id}:{step_seq}"
    if amount <= EPS or not mko_id or await _already_posted("subcon_issue", src):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_WIP_SUBCON, ACC_PERSEDIAAN, amount,
                           f"Issue bahan ke makloon {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Subcon Issue {label}".strip(), date=date or now_iso(),
        source_type="subcon_issue", source_id=src, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_subcon_service(*, bill_id: str, mko_id: str, step_seq: int, entity_id: str,
                              net_amount: float, ppn: float = 0.0, grand_total: float = 0.0,
                              makloon_name: str = "", label: str = "", date: str = "",
                              ap_mode: str = "") -> Optional[Dict[str, Any]]:
    """M2 — Tagihan JASA makloon (posted): Dr WIP (net) + Dr PPN Masukan / Cr Hutang Usaha.
    Ongkos jasa+bahan pembantu ditambahkan ke WIP (biaya konversi). Idempotent per bill.

    MP-T4b (K-78) — `ap_mode="saat_faktur"`: jasa diterima belum ditagih → Dr WIP / Cr GR/IR 2-1150 sebesar nilai jasa
    (tanpa PPN); hutang lahir di `post_subcon_service_invoice` saat faktur mitra dicocokkan."""
    net_amount = round(float(net_amount or 0), 2)
    ppn = round(float(ppn or 0), 2)
    grand = round(float(grand_total or (net_amount + ppn)), 2)
    if ap_mode == "saat_faktur":
        if net_amount <= EPS or not bill_id or await _already_posted("subcon_service", bill_id):
            return None
        await seed_default_coa()
        lines = _balanced_pair(ACC_WIP_SUBCON, ACC_GRIR, net_amount,
                               f"Jasa makloon diterima, faktur belum dicocokkan {label}".strip())
        return await _insert_entry(
            lines=lines, description=f"Jasa Makloon Diterima {label}".strip(), date=date or now_iso(),
            source_type="subcon_service", source_id=bill_id, entity_id=entity_id,
            created_by="system", source_label=label, ref={"grir_mko_id": mko_id, "vendor_bill_id": bill_id})
    if grand <= EPS or not bill_id or await _already_posted("subcon_service", bill_id):
        return None
    await seed_default_coa()
    lines: List[Dict[str, Any]] = [
        {"account_code": ACC_WIP_SUBCON, "debit": net_amount, "credit": 0.0,
         "description": f"Ongkos makloon {label}".strip()}]
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_IN, "debit": ppn, "credit": 0.0,
                      "description": f"PPN Masukan jasa makloon {label}".strip()})
    diff = round(grand - net_amount - (ppn if ppn > EPS else 0), 2)
    if abs(diff) > EPS:
        acc = ACC_SUSPENSE
        if diff > 0:
            lines.append({"account_code": acc, "debit": diff, "credit": 0.0, "description": "Selisih pembulatan"})
        else:
            lines.append({"account_code": acc, "debit": 0.0, "credit": -diff, "description": "Selisih pembulatan"})
    lines.append({"account_code": ACC_HUTANG, "debit": 0.0, "credit": grand,
                  "description": f"Hutang jasa makloon — {makloon_name}".strip()})
    return await _insert_entry(
        lines=lines, description=f"Tagihan Jasa Makloon {label}".strip(), date=date or now_iso(),
        source_type="subcon_service", source_id=bill_id, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_subcon_service_invoice(*, bill_id: str, entity_id: str, net_amount: float, ppn: float = 0.0,
                                      makloon_name: str = "", label: str = "", invoice_no: str = "",
                                      date: str = "", mko_id: str = "", pembulatan: float = 0.0) -> Optional[Dict[str, Any]]:
    """MP-T4b (K-63, K-78) — faktur mitra makloon dicocokkan: Dr GR/IR 2-1150 (nilai jasa) + Dr PPN Masukan 1-1500 /
    Cr Hutang Usaha 2-1100 (total faktur). Idempoten per tagihan. `ref.grir_mko_id` = SPK (GR/IR per SPK).
    PP-12 — `pembulatan` (paling banyak Rp 1) = beda faktur dengan nilai jasa: hutangnya tetap sebesar fakturnya."""
    net_amount = round(float(net_amount or 0), 2)
    ppn = round(float(ppn or 0), 2)
    pembulatan = round(float(pembulatan or 0), 2)
    grand = round(net_amount + ppn + pembulatan, 2)
    if grand <= EPS or not bill_id or await _already_posted("subcon_service_invoice", bill_id):
        return None
    await seed_default_coa()
    lines: List[Dict[str, Any]] = [
        {"account_code": ACC_GRIR, "debit": net_amount, "credit": 0.0,
         "description": f"Kliring jasa makloon {label}".strip()}]
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_IN, "debit": ppn, "credit": 0.0,
                      "description": f"PPN Masukan jasa makloon {invoice_no}".strip()})
    if abs(pembulatan) > EPS:
        # Akun yang sama dengan pembulatan lain di pembukuan; akun penampung (1-9999) menahan tutup buku.
        lines.append({"account_code": ACC_PENDAPATAN_LAIN, "debit": max(pembulatan, 0.0), "credit": max(-pembulatan, 0.0),
                      "description": "Pembulatan"})
    lines.append({"account_code": ACC_HUTANG, "debit": 0.0, "credit": grand,
                  "description": f"Hutang jasa makloon — {makloon_name} {invoice_no}".strip()})
    return await _insert_entry(
        lines=lines, description=f"Faktur Jasa Makloon {invoice_no} {label}".strip(), date=date or now_iso(),
        source_type="subcon_service_invoice", source_id=bill_id, entity_id=entity_id,
        created_by="system", source_label=label, ref={"grir_mko_id": mko_id, "vendor_bill_id": bill_id})


async def post_repair_order_reklas(*, ro_id: str, bill_id: str, entity_id: str, amount: float, label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """P1-A (RP1) — ongkos perbaikan lama yang terlanjur menjadi hutang tanpa tagihan: saat tagihannya dibuat, hutangnya dipindah ke
    Belum Ditagih (Dr 2-1100 / Cr 2-1150) sampai faktur mitranya dicocokkan. Sekali per perbaikan."""
    amount = round(float(amount or 0), 2)
    if amount <= EPS or await _already_posted("repair_order_reklas", ro_id):
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=_balanced_pair(ACC_HUTANG, ACC_GRIR, amount, f"Ongkos perbaikan {label} menunggu faktur mitra".strip()),
        description=f"Tagihan ongkos perbaikan {label} dibuat, menunggu faktur mitra".strip(), date=date or now_iso(), source_type="repair_order_reklas",
        source_id=ro_id, entity_id=entity_id, created_by="system", source_label=label, ref={"grir_mko_id": ro_id, "vendor_bill_id": bill_id})


def baris_selisih_faktur_makloon(split: Dict[str, Any], amount: float, desc: str) -> List[Dict[str, Any]]:
    """G6-B (O9-2 b) — baris jurnal selisih faktur jasa makloon dari potret pembagian (`makloon_ap_service.bagi_nilai`).
    `amount` > 0 (faktur lebih mahal): Dr 1-1300 porsi stok + Dr 1-1350 porsi di mitra + Dr akun `makloon.selisih_harga_jasa`
    porsi yang sudah keluar / Cr Hutang 2-1100. `amount` < 0: sisi dibalik. Dipakai jurnal dan langkah PERIKSA."""
    amt = round(abs(float(amount or 0)), 2)
    naik = float(amount or 0) > 0
    pos: List[Dict[str, Any]] = []
    for kunci, akun in (("inventory_amount", {"account_code": ACC_PERSEDIAAN}),
                        ("wip_amount", {"account_code": ACC_WIP_SUBCON}),
                        ("out_amount", {"account_key": "makloon.selisih_harga_jasa"})):
        v = round(float(split.get(kunci) or 0), 2)
        if v > EPS:
            pos.append({**akun, "debit": v if naik else 0.0, "credit": 0.0 if naik else v, "description": desc})
    lawan = {"account_code": ACC_HUTANG, "debit": 0.0 if naik else amt, "credit": amt if naik else 0.0,
             "description": desc}
    return pos + [lawan]


async def post_subcon_invoice_variance(*, bill_id: str, entity_id: str, split: Dict[str, Any], amount: float,
                                       label: str = "", invoice_no: str = "", date: str = "",
                                       mko_id: str = "") -> Optional[Dict[str, Any]]:
    """G6-B (MK-2; keputusan O9-2 b) — selisih faktur mitra makloon terhadap nilai jasa yang diterima (GR/IR tidak
    disentuh): baris `baris_selisih_faktur_makloon`. Idempoten per tagihan (`source_id` = id tagihan; satu faktur per
    tagihan). Tanggal = saat faktur dicocokkan (`invoice_variance.at`), jadi ulang dari Posting Gagal tetap di periode
    jurnal fakturnya."""
    amount = round(float(amount or 0), 2)
    if abs(amount) <= EPS or not bill_id or await _already_posted("subcon_invoice_variance", bill_id):
        return None
    await seed_default_coa()
    desc = f"Selisih faktur jasa makloon {invoice_no} {label}".strip()
    return await _insert_entry(
        lines=baris_selisih_faktur_makloon(split, amount, desc), description=desc, date=date or now_iso(),
        source_type="subcon_invoice_variance", source_id=bill_id, entity_id=entity_id, created_by="system",
        source_label=label, ref={"mko_id": mko_id, "vendor_bill_id": bill_id} if mko_id else None)


async def post_subcon_tutup_kiriman(*, mko_id: str, step_seq: int, entity_id: str, split: Dict[str, Any],
                                    label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """G6-B R1 (T5; O9-4 + O9-2 b) — langkah yang seluruh hasilnya datang per kiriman DITUTUP tanpa hasil tambahan:
    nilai penutup (sisa bahan di mitra + jasa yang ditagih di akhir + jasa murni tertunda − barang sisa) keluar dari WIP
    ke roll kiriman: Dr 1-1300 porsi roll di gudang + Dr 1-1350 porsi roll di mitra berikut + Dr HPP porsi roll yang
    sudah keluar / Cr 1-1350 nilai penutup. Idempoten per (SPK, langkah).
    Putusan lead R2 (a)(ii): porsi roll yang sudah terjual adalah biaya produksi barang terjual → HPP lewat pemetaan HPP
    yang ada (`persediaan.hpp`, akun yang sama dengan jurnal pengiriman), BUKAN `makloon.selisih_harga_jasa` (akun itu
    hanya untuk selisih FAKTUR jasa bagian yang sudah keluar)."""
    nilai = round(float(split.get("nilai") or 0), 2)
    src = f"{mko_id}:{step_seq}"
    if nilai <= EPS or not mko_id or await _already_posted("subcon_tutup_kiriman", src):
        return None
    await seed_default_coa()
    desc = f"Tutup langkah makloon per kiriman {label}".strip()
    lines: List[Dict[str, Any]] = []
    for kunci, akun in (("inventory_amount", {"account_code": ACC_PERSEDIAAN}),
                        ("wip_amount", {"account_code": ACC_WIP_SUBCON}),
                        ("out_amount", {"account_key": "persediaan.hpp"})):
        v = round(float(split.get(kunci) or 0), 2)
        if v > EPS:
            lines.append({**akun, "debit": v, "credit": 0.0, "description": desc})
    lines.append({"account_code": ACC_WIP_SUBCON, "debit": 0.0, "credit": nilai, "description": desc})
    return await _insert_entry(lines=lines, description=desc, date=date or now_iso(),
                               source_type="subcon_tutup_kiriman", source_id=src, entity_id=entity_id,
                               created_by="system", source_label=label)


async def post_subcon_receipt(*, mko_id: str, step_seq: int, entity_id: str,
                              amount: float, label: str = "", date: str = "",
                              part: str = "") -> Optional[Dict[str, Any]]:
    """M2 — Terima output makloon: Dr Persediaan (1-1300) / Cr WIP (1-1350).
    `amount` = total nilai WIP yang di-clear (material + jasa + aux) → jadi HPP output.
    Byproduct/barang sisa dinilai 0 (metode conservative) → tak menambah 1-1300 di luar
    subledger (anti-drift). Idempotent per (mko,step).
    G6-B (O9-4) — `part` = kiriman sebagian per kiriman (`k<n>`): satu jurnal per kiriman (`<mko>:<step>:k<n>`)."""
    amount = round(float(amount or 0), 2)
    src = f"{mko_id}:{step_seq}" + (f":{part}" if part else "")
    if amount <= EPS or not mko_id or await _already_posted("subcon_receipt", src):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_PERSEDIAAN, ACC_WIP_SUBCON, amount,
                           f"Terima output makloon {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Subcon Receipt {label}".strip(), date=date or now_iso(),
        source_type="subcon_receipt", source_id=src, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_subcon_service_unabsorbed(*, mko_id: str, entity_id: str, amount: float,
                                        label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """FASE T — bersihkan WIP jasa "jasa murni" yang tak menempel ke kain mana pun.

    Langkah ber-`material_flow="service_only"` (mis. pembuatan kasa/screen) tidak
    memindahkan kain, jadi tidak ada penerimaan roll yang meng-clear WIP-nya.
    Biayanya **diserap langkah kain berikutnya** di SPK yang sama (`receive_step`
    menambahkannya ke `wip_total`). Bila SPK habis tanpa langkah kain — mis. SPK
    berisi Screen saja — sisanya WAJIB keluar dari WIP, kalau tidak saldo 1-1350
    membesar tanpa penjelasan dan `verify_data_integrity` akan melaporkan drift
    yang tak ada pemiliknya.

        Dr 5-1200 Beban Jasa Makloon Tak Terserap / Cr 1-1350 WIP Makloon

    Idempotent per order (satu SPK = satu pembersihan).
    """
    amount = round(float(amount or 0), 2)
    src = f"{mko_id}:service_unabsorbed"
    if amount <= EPS or not mko_id or await _already_posted("subcon_service_unabsorbed", src):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_JASA_TAK_TERSERAP, ACC_WIP_SUBCON, amount,
                           f"Jasa makloon tanpa kain penyerap {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Jasa Makloon Tak Terserap {label}".strip(),
        date=date or now_iso(), source_type="subcon_service_unabsorbed", source_id=src,
        entity_id=entity_id, created_by="system", source_label=label)


async def post_makloon_claim(*, mko_id: str, step_seq: int, entity_id: str, action: str,
                             amount: float, label: str = "", date: str = "",
                             split: Optional[Dict[str, Any]] = None,
                             debit_account: str = "") -> Optional[Dict[str, Any]]:
    """FASE D (PS-11 · D-09) — jurnal konsekuensi selisih makloon. Idempotent per (mko,step).

    * `potong_bon`  → Dr Hutang Usaha (2-1100) / Cr Pendapatan Klaim Makloon (4-9200):
      tagihan jasa mitra dipotong; utang berkurang, subledger vendor_bill ikut dikurangi
      oleh `makloon_claim_service` sehingga AP tetap rekonsiliasi.
    * `tagih_ganti` → Dr Piutang Klaim Mitra (1-1260) / Cr Pendapatan Klaim Makloon (4-9200).
    * `terima_catatan` → TIDAK ada jurnal: kerugian sudah terserap ke HPP output saat
      penerimaan (WIP di-clear penuh ke persediaan) — mencegah dobel-hitung & drift 1-1300.
    """
    amount = round(float(amount or 0), 2)
    src = f"{mko_id}:{step_seq}"
    if action == "terima_catatan":
        return None
    if amount <= EPS or not mko_id or await _already_posted("makloon_claim", src):
        return None
    if action == "potong_bon":
        debit, credit = ACC_HUTANG, ACC_KLAIM_MAKLOON
        desc = f"Potong bon klaim makloon {label}".strip()
    elif action == "tagih_ganti":
        debit, credit = ACC_PIUTANG_KLAIM, ACC_KLAIM_MAKLOON
        desc = f"Tagih ganti rugi mitra makloon {label}".strip()
    else:
        return None
    await seed_default_coa()
    if split is not None:
        # MP-T4b (K-64, K-79) — hasil klaim per keadaan roll hasil: stok → Cr Persediaan, WIP mitra → Cr WIP,
        # sudah keluar → Cr Pendapatan Klaim. Debit potong bon = 2-1150 bila faktur belum dicocokkan (`debit_account`).
        lines = [{"account_code": debit_account or debit, "debit": amount, "credit": 0.0, "description": desc}]
        for acc, key, ket in ((ACC_PERSEDIAAN, "inventory_amount", "pengurang biaya roll di stok"),
                              (ACC_WIP_SUBCON, "wip_amount", "pengurang biaya roll di mitra"),
                              (ACC_KLAIM_MAKLOON, "income_amount", "bagian hasil yang sudah keluar")):
            v = round(float(split.get(key) or 0), 2)
            if v > EPS:
                lines.append({"account_code": acc, "debit": 0.0, "credit": v, "description": f"{desc} — {ket}"})
        selisih = round(amount - sum(ln["credit"] for ln in lines), 2)
        if abs(selisih) > EPS:   # sisa sen pembulatan ke pendapatan klaim
            lines.append({"account_code": ACC_KLAIM_MAKLOON, "debit": 0.0 if selisih > 0 else -selisih,
                          "credit": selisih if selisih > 0 else 0.0, "description": "Selisih pembulatan klaim"})
        return await _insert_entry(
            lines=lines, description=desc, date=date or now_iso(),
            source_type="makloon_claim", source_id=src, entity_id=entity_id,
            created_by="system", source_label=label,
            ref={"grir_mko_id": mko_id} if debit_account == ACC_GRIR else None)
    lines = _balanced_pair(debit, credit, amount, desc)
    return await _insert_entry(
        lines=lines, description=desc, date=date or now_iso(),
        source_type="makloon_claim", source_id=src, entity_id=entity_id,
        created_by="system", source_label=label)


def baris_susut_abnormal_makloon(split: Dict[str, Any], desc: str) -> List[Dict[str, Any]]:
    """G6-B (O9-5) — baris jurnal susut makloon di atas toleransi dari potret pembagian: Dr akun pemetaan
    `makloon.beban_susut_abnormal` (porsi stok + di mitra) / Cr 1-1300 porsi stok / Cr 1-1350 porsi di mitra. Bagian hasil
    yang sudah keluar tidak dijurnal (sudah masuk harga pokok penjualan)."""
    inv = round(float(split.get("inventory_amount") or 0), 2)
    wip = round(float(split.get("wip_amount") or 0), 2)
    lines: List[Dict[str, Any]] = [{"account_key": "makloon.beban_susut_abnormal", "debit": round(inv + wip, 2),
                                    "credit": 0.0, "description": desc}]
    if inv > EPS:
        lines.append({"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": inv, "description": desc})
    if wip > EPS:
        lines.append({"account_code": ACC_WIP_SUBCON, "debit": 0.0, "credit": wip, "description": desc})
    return lines


async def post_makloon_susut_abnormal(*, mko_id: str, step_seq: int, entity_id: str, split: Dict[str, Any],
                                      label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """G6-B (MK-2; keputusan O9-5) — klaim selisih diputus "terima dengan catatan" pada PT ber-pengaturan susut di atas
    toleransi → beban: `baris_susut_abnormal_makloon`. Idempoten per (SPK, langkah) — satu keputusan klaim per langkah.
    Tanggal = saat klaim diputus (potret), jadi ulang dari Posting Gagal tetap di periode keputusannya."""
    amount = round(float(split.get("inventory_amount") or 0) + float(split.get("wip_amount") or 0), 2)
    src = f"{mko_id}:{step_seq}"
    if amount <= EPS or not mko_id or await _already_posted("makloon_susut_abnormal", src):
        return None
    await seed_default_coa()
    desc = f"Susut makloon di atas toleransi {label}".strip()
    return await _insert_entry(lines=baris_susut_abnormal_makloon(split, desc), description=desc,
                               date=date or now_iso(), source_type="makloon_susut_abnormal", source_id=src,
                               entity_id=entity_id, created_by="system", source_label=label)


async def post_contra_bon_deduction(*, cb_id: str, deduction_id: str, entity_id: str,
                                    kind: str, amount: float, label: str = "",
                                    date: str = "", dry_run: bool = False) -> Optional[Dict[str, Any]]:
    """FASE G-7 — jurnal POTONGAN kontrabon. Idempotent per (kontrabon, potongan).

    Lawan akun per jenis potongan:
      * `supplier_advance` → Dr 2-1100 Hutang / Cr uang muka pemasok (aset dipakai; `akun_uang_muka_pemasok`: 1-1400
        sampai PT memindah saldonya, sesudahnya akun pemetaan PT bawaan 1-1410 — Kas & Bank 4). G5-B — kontrabon Hutang
        Biaya: Dr 2-1120 / Cr uang muka vendor biaya 1-1420 (`akun_uang_muka_vendor`, potret `ap_ledger` kontrabon)
      * `supplier_penalty` → Dr 2-1100 Hutang / Cr 4-9300 Pendapatan Denda
      * `match_variance`   → Dr 2-1100 Hutang / Cr 2-1150 GR/IR (barangnya memang tak diterima)
      * `other_agreed`     → Dr 2-1100 Hutang / Cr 4-9000 Pendapatan Lain-lain

    **`purchase_return` SENGAJA TIDAK ADA di sini.** Retur beli `ap_credit` sudah
    memposting `Dr 2-1100 / Cr 1-1300` saat retur disetujui; menjurnalnya lagi akan
    mengurangi Hutang DUA KALI. Di kontrabon ia hanya diterapkan sebagai pelunasan
    non-kas pada subledger `vendor_bills` — justru itu yang menutup drift GL↔subledger.
    """
    credit_by_kind = {
        "supplier_penalty": ACC_PENDAPATAN_DENDA,
        "match_variance": ACC_GRIR,
        "other_agreed": ACC_PENDAPATAN_LAIN,
    }
    if kind == "supplier_advance":   # G5-B (VB-4) — akun uang muka kolam jenis hutang potret kontrabon (biaya → 1-1420)
        cb_doc = await db.contra_bons.find_one({"id": cb_id or "__none__"}, {"_id": 0, "ap_ledger": 1}) or {}
        credit = await akun_uang_muka_vendor(entity_id, cb_doc.get("ap_ledger"))
    else:
        credit = credit_by_kind.get(kind)
    amount = round(float(amount or 0), 2)
    src = f"{cb_id}:{deduction_id}"
    if not credit or amount <= EPS or await _already_posted("contra_bon_deduction", src):
        return None
    desc = f"Potongan kontrabon {label}".strip()
    # G4-C (VB-2) — sisi debit = akun hutang potret kontrabon (`ap_ledger`): usaha 2-1100 / biaya 2-1120.
    lines = _balanced_pair(await akun_hutang_rujukan("contra_bon", cb_id), credit, amount, desc)
    if dry_run:   # PK-05 — langkah PERIKSA: validasi tanpa menulis
        await preflight_entry(lines=lines, entity_id=entity_id, date=date or now_iso(),
                              source_type="contra_bon_deduction")
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=lines, description=desc, date=date or now_iso(),
        source_type="contra_bon_deduction", source_id=src, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_uang_muka_pemakaian(p: Dict[str, Any], *, dry_run: bool = False) -> Optional[Dict[str, Any]]:
    """G5-B (E7 + VB-4 + O9-3) — jurnal PEMAKAIAN uang muka pemasok (bukan kas; `uang_muka_pemakaian_service`).
    Idempotent per pemakaian (`source_id` = id pemakaian, unik per kejadian — P4). Kredit selalu akun uang muka kolam
    dari pembantu `akun_uang_muka_vendor(PT, jenis hutang)` (usaha → uang muka pemasok 1-1400/1-1410, biaya → 1-1420):
      * potongan (`bayar_tagihan`, `faktur_makloon`) → Dr akun hutang tagihan (potret `ap_ledger`,
        `akun_hutang_rujukan`: usaha 2-1100 / biaya 2-1120) / Cr uang muka;
      * jaminan hangus (`hangus`) → Dr akun beban PILIHAN pengguna (`akun_beban`, diperiksa saat diputus) / Cr uang muka.
    `dry_run` = langkah PERIKSA: baris diperiksa `preflight_entry` (pemetaan, akun aktif, periode) tanpa tulisan."""
    pid = p.get("id") or ""
    amount = round(float(p.get("nominal") or 0), 2)
    ent = p.get("entity_id") or ""
    if amount <= EPS or not pid:
        return None
    if not dry_run and await _already_posted("uang_muka_pemakaian", pid):
        return None
    pintu = p.get("pintu") or ""
    kredit = await akun_uang_muka_vendor(ent, p.get("ledger"))
    if pintu in ("bayar_tagihan", "faktur_makloon"):
        debit = await akun_hutang_rujukan("vendor_bill", p.get("dokumen_id") or "")
        desc = f"Potongan uang muka pemasok · {p.get('dokumen_nomor') or ''} · {p.get('pihak_nama') or ''}".strip(" ·")
    elif pintu == "hangus":
        debit = str(p.get("akun_beban") or "").strip()
        if not debit:
            raise JournalValidationError("Akun beban jaminan hangus belum dipilih.")
        desc = f"Jaminan hangus · {p.get('dokumen_nomor') or ''} · {p.get('pihak_nama') or ''}".strip(" ·")
    else:
        return None
    lines = _balanced_pair(debit, kredit, amount, desc)
    date = p.get("tanggal") or now_iso()
    if dry_run:
        await preflight_entry(lines=lines, entity_id=ent, date=date, source_type="uang_muka_pemakaian")
        return None
    await seed_default_coa()
    return await _insert_entry(lines=lines, description=desc, date=date, source_type="uang_muka_pemakaian",
                               source_id=pid, entity_id=ent, created_by=p.get("created_by") or "system",
                               source_label=p.get("dokumen_nomor") or "")


async def reverse_uang_muka_pemakaian(p: Dict[str, Any], *, reason: str = "",
                                      actor_name: str = "system") -> Optional[Dict[str, Any]]:
    """G5-B putaran 1 (butir 2) — PEMBALIK jurnal pemakaian uang muka (potongan tagihan / faktur jasa makloon yang
    dibatalkan): Dr akun uang muka kolam / Cr akun hutang tagihan, lewat satu jalur pembalik `_reverse_once_ex` (PK-10;
    baris uang muka pra-pindah saldo diarahkan ke akun uang muka pemasok PT). Tanggal = tanggal jurnal asal bila masih
    DI DEPAN tanggal buku, selain itu hari ini (`tanggal_pembalik_tagihan`, tidak mendahului jurnal asal). Idempoten:
    `source_type="uang_muka_pemakaian_reversal"`, `source_id` = id pemakaian. Jurnal asal tidak ada → None."""
    pid = p.get("id") or ""
    je = await db.journal_entries.find_one(
        {"source_type": "uang_muka_pemakaian", "source_id": pid or "__none__", "status": {"$ne": "void"}}, {"_id": 0})
    if not je:
        return None
    rev, _baru = await _reverse_once_ex(
        je, source_type="uang_muka_pemakaian_reversal", source_id=pid, date=tanggal_pembalik_tagihan(je),
        description=f"Pembalik {je.get('number', '')} — potongan uang muka dibatalkan: {reason}".strip(": "),
        created_by=actor_name, source_label=p.get("dokumen_nomor") or "", line_prefix="Pembalik:", reason=reason)
    return rev


async def post_production_output(*, wo_id: str, entity_id: str, overhead: float,
                                 label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """R6.4 — Produksi in-house: kapitalisasi OVERHEAD ke Persediaan Barang Jadi.
    Transformasi bahan→barang jadi memakai akun Persediaan 1-1300 yang sama (raw==FG),
    sehingga porsi bahan NET-0 di GL (subledger roll sudah menyeimbangkan). Hanya OVERHEAD
    yang menambah nilai persediaan: Dr 1-1300 / Cr 5-1100 (Overhead Diserap). Idempotent per WO.
    Bila overhead<=0 → tak ada jurnal (GL-3 tetap konsisten dari transformasi roll)."""
    overhead = round(float(overhead or 0), 2)
    if overhead <= EPS or not wo_id or await _already_posted("production_output", wo_id):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_PERSEDIAAN, ACC_OVERHEAD_APPLIED, overhead,
                           f"Kapitalisasi overhead produksi {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Produksi WO {label}".strip(), date=date or now_iso(),
        source_type="production_output", source_id=wo_id, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_makloon_material_loss(*, mko_id: str, step_seq: int, part: str, entity_id: str,
                                     expense: float, claim: float, label: str = "",
                                     claim_account: str = "", grir_mko_id: str = "") -> Optional[Dict[str, Any]]:
    """L01 — susut/hilang bahan di mitra (MKO batal): Dr 5-9500 (dalam toleransi) + Dr 1-1260
    Piutang Klaim Mitra (di atas toleransi, sesudah disetujui) / Cr 1-1350 WIP. Idempotent per catatan.
    Potong tagihan jasa: Dr Hutang 2-1100, atau (MP-T4b K-82) Dr GR/IR 2-1150 bila tagihan itu masih menunggu faktur
    mitra — `grir_mko_id` = SPK pemilik tagihan (GR/IR per SPK)."""
    expense, claim = round(float(expense or 0), 2), round(float(claim or 0), 2)
    total = round(expense + claim, 2)
    src = f"{mko_id}:{step_seq}:{part}"
    if total <= EPS or await _already_posted("makloon_material_loss", src):
        return None
    await seed_default_coa()
    lines = []
    if expense > EPS:
        lines.append({"account_code": ACC_WRITEOFF, "debit": expense, "credit": 0.0,
                      "description": f"Susut wajar bahan di mitra {label}"})
    if claim > EPS:
        deduct = claim_account in (ACC_HUTANG, ACC_GRIR)
        lines.append({"account_code": claim_account if deduct else ACC_PIUTANG_KLAIM, "debit": claim, "credit": 0.0,
                      "description": (f"Potong tagihan jasa mitra atas susut di atas toleransi {label}" if deduct
                                      else f"Klaim mitra atas susut di atas toleransi {label}")})
    lines.append({"account_code": ACC_WIP_SUBCON, "debit": 0.0, "credit": total,
                  "description": f"Bahan hilang/susut di mitra {label}"})
    return await _insert_entry(lines=lines, description=f"Susut bahan di mitra {label}".strip(), date=now_iso(),
                               source_type="makloon_material_loss", source_id=src, entity_id=entity_id,
                               created_by="system", source_label=label,
                               ref={"grir_mko_id": grir_mko_id} if claim_account == ACC_GRIR and grir_mko_id else None)


async def reverse_subcon_issue(*, mko_id: str, step_seq: int, entity_id: str,
                               amount: float, label: str = "", part: str = "") -> Optional[Dict[str, Any]]:
    """M2 — Batalkan issue bahan (step belum diterima): Dr Persediaan / Cr WIP.
    Mengembalikan nilai WIP ke Persediaan saat order/step dibatalkan. Idempotent."""
    amount = round(float(amount or 0), 2)
    src = f"{mko_id}:{step_seq}" + (f":{part}" if part else "")
    if amount <= EPS or not mko_id or await _already_posted("subcon_issue_reversal", src):
        return None
    await seed_default_coa()
    lines = _balanced_pair(ACC_PERSEDIAAN, ACC_WIP_SUBCON, amount,
                           f"Batal issue makloon {label}".strip())
    return await _insert_entry(
        lines=lines, description=f"Subcon Issue Reversal {label}".strip(), date=now_iso(),
        source_type="subcon_issue_reversal", source_id=src, entity_id=entity_id,
        created_by="system", source_label=label)


async def post_vendor_bill(bill: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Gelombang 1 F-5 — Vendor Bill posted → Dr GR-IR + Dr PPN Masukan / Cr Hutang Usaha.

    PK-28 (IV-03) — faktur ber-PO yang menyimpan `grir_amount` (Σ qty tagih × harga neto baris PO) dan
    `price_variance_amount` (neto faktur − `grir_amount`): GR/IR dihapus sebesar `grir_amount`, selisihnya ke akun
    `pembelian.selisih_harga` (selisih > 0 debit, < 0 kredit) — bila akun itu terpetakan untuk PT faktur; jurnal yang
    memuat selisih menandai `price_variance_posted=true`. Akun belum terpetakan, faktur lama tanpa `grir_amount`, atau
    selisih ≤ 0,005 → perilaku lama (Dr GR/IR sebesar neto). `ref.po_id` diisi untuk faktur ber-PO."""
    bid = bill.get("id")
    if not bid or bill.get("status") not in ("posted", "paid"):
        return None
    # F-03 (audit 2026-09-02) — tagihan JASA makloon sudah berjurnal lewat
    # `post_subcon_service` (Dr WIP / Cr Hutang); memposting lagi = Hutang dobel.
    if bill.get("bill_type") == "makloon_service":
        return None
    if await _already_posted("vendor_bill", bid) or await any_posting_for(bid):
        return None
    grand = round(float(bill.get("grand_total", bill.get("total_amount", 0)) or 0), 2)
    if grand <= EPS:
        return None
    await seed_default_coa()
    ppn = round(float(bill.get("ppn_amount", 0) or 0), 2)
    # F-10 — basis biaya/GRIR = harga beli neto (grand − PPN), BUKAN DPP Nilai Lain (11/12)
    net = round(grand - ppn, 2)
    num = bill.get("bill_number", bid)
    # COMM-04 lanjutan — tagihan vendor kampanye (tanpa PO): Dr Beban Pemasaran, bukan GR-IR.
    is_campaign = bill.get("bill_type") == "campaign_expense"
    # G4-C (VB-2) — tagihan biaya tanpa PO: Dr beban TIAP akun baris (dijumlah per akun), tanggal = tanggal tagihan.
    is_expense = bill.get("bill_type") == "expense"
    debit_acc = (bill.get("expense_account_code") or ACC_BEBAN_PEMASARAN) if is_campaign else ACC_GRIR
    # PP-12 (PG-1117) — faktur untuk beberapa PO: satu baris Barang Belum Ditagih dan satu baris selisih harga per PO, supaya sisa tiap PO
    # tetap terbaca dan selisih yang berlawanan tidak saling menutup.
    per_po = bill.get("grir_per_po") or []
    selisih_po = [(x.get("po_id") or "", round(float(x.get("price_variance_amount") or 0), 2)) for x in per_po or [bill]]
    berpo = not is_campaign and not is_expense and bill.get("grir_amount") is not None
    terpetakan = berpo and bool(await account_for("pembelian.selisih_harga", bill.get("entity_id") or None))
    split = terpetakan and any(abs(v) > 0.005 for _, v in selisih_po)
    selisih_desc = f"Selisih harga terhadap PO {bill.get('po_number') or ''} — {num}".replace("  ", " ")
    baris_selisih = [{"account_key": "pembelian.selisih_harga", "debit": max(v, 0.0), "credit": max(-v, 0.0), "description": selisih_desc,
                      **({"po_id": pid} if per_po else {})} for pid, v in selisih_po if split and abs(v) > 0.005]
    # PP-12 — PO lama termasuk PPN: PPN yang dulu ikut nilai barangnya keluar dari Barang Belum Ditagih. Nilai rollnya tidak diubah, jadi lawannya
    # mengurangi harga pokok (atau akun selisih harga bila sudah dipetakan), bukan menunggu pemetaan.
    ppn_barang = [(x.get("po_id") or "", round(float(x.get("ppn_di_barang") or 0), 2)) for x in per_po or [bill]] if berpo else []
    ppn_po = dict(ppn_barang)
    baris_selisih += [{"account_key": "pembelian.selisih_harga" if terpetakan else "persediaan.hpp", "debit": 0.0, "credit": v,
                       "description": f"PPN yang dulu ikut nilai barang PO {bill.get('po_number') or ''} — {num}".replace("  ", " "),
                       **({"po_id": pid} if per_po else {})} for pid, v in ppn_barang if v > 0.005]
    lines: List[Dict[str, Any]] = _baris_beban_tagihan(bill, num) if is_expense else [
        {"account_code": debit_acc, "debit": round(float(x["grir_amount"] if split else x["net_amount"] + ppn_po.get(x["po_id"], 0.0)), 2), "credit": 0.0,
         "description": f"Tagihan supplier {num}", "po_id": x["po_id"]} for x in per_po] if per_po else [
        {"account_code": debit_acc, "debit": round(float(bill["grir_amount"]), 2) if split else round(net + sum(ppn_po.values()), 2), "credit": 0.0,
         "description": (f"Biaya kampanye {bill.get('campaign_name', '')} {num}" if is_campaign
                         else f"Tagihan supplier {num}")}]
    lines += [x for x in baris_selisih if x["debit"]]
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_IN, "debit": ppn, "credit": 0.0,
                      "description": f"PPN Masukan {num}"})
    lines += [x for x in baris_selisih if x["credit"]]
    diff = round(grand - sum(float(ln["debit"]) for ln in lines) + sum(float(ln["credit"]) for ln in lines), 2)
    if abs(diff) > EPS:
        if diff > 0:
            lines.append({"account_code": ACC_SUSPENSE, "debit": diff, "credit": 0.0,
                          "description": "Selisih pembulatan"})
        else:
            lines.append({"account_code": ACC_SUSPENSE, "debit": 0.0, "credit": -diff,
                          "description": "Selisih pembulatan"})
    biaya = bill.get("ap_ledger") == LEDGER_BIAYA
    lines.append({"account_code": akun_hutang_dokumen(bill), "debit": 0.0, "credit": grand,
                  "description": f"{'Hutang biaya' if biaya else 'Hutang usaha'} {num} — {bill.get('supplier_name', '')}"
                                 .strip()})
    je = await _insert_entry(
        lines=lines, description=f"{'Tagihan biaya' if is_expense else 'Tagihan pemasok'} {num}",
        date=(bill.get("bill_date") or bill.get("posted_at") or now_iso()) if is_expense
        else (bill.get("tanggal_buku") or bill.get("posted_at") or bill.get("bill_date") or now_iso()),   # PP-12 — kampanye: bulan tagihannya
        source_type="vendor_bill", source_id=bid, entity_id=bill.get("entity_id", ""),
        created_by="system", source_label=num, ref={"po_id": bill["po_id"]} if bill.get("po_id") else None)
    if split:   # PK-28 — selisih sudah pindah dari GR/IR ke akun selisih harga
        await db.vendor_bills.update_one({"id": bid}, {"$set": {"price_variance_posted": True}})
    return je


def _baris_beban_tagihan(bill: Dict[str, Any], num: str) -> List[Dict[str, Any]]:
    """G4-C (VB-2) — baris debit tagihan biaya: satu baris per akun beban (urutan kemunculan), nominal = Σ baris akun itu
    dalam sen (D5), uraian = uraian baris (dipotong). Total = Σ baris = DPP tagihan (selisih pembulatan → suspense di
    `post_vendor_bill`)."""
    per_akun: Dict[str, List[Any]] = {}
    for it in bill.get("items") or []:
        code = str(it.get("expense_account_code") or "").strip()
        if not code:   # G4-C R1 (Minor T4) — ditolak, bukan diseimbangkan ke suspense
            raise JournalValidationError(f"Baris tagihan biaya {num} “{it.get('description') or ''}” tanpa akun beban.")
        sen = int(round(float(it.get("line_total", it.get("subtotal", 0)) or 0) * 100))
        cur = per_akun.setdefault(code, [0, []])
        cur[0] += sen
        cur[1].append(str(it.get("description") or it.get("product_name") or "").strip())
    out = []
    for code, (sen, uraian) in per_akun.items():
        teks = "; ".join(u for u in uraian if u)
        out.append({"account_code": code, "debit": round(sen / 100, 2), "credit": 0.0,
                    "description": f"Tagihan biaya {num} — {teks}"[:200].strip()})
    return out


async def preflight_tagihan_biaya(bill: Dict[str, Any]) -> None:
    """G4-C (VB-2) — langkah PERIKSA posting tagihan biaya: baris jurnal yang SAMA dengan `post_vendor_bill` (beban per
    akun + PPN masukan / Cr akun hutang potret) diperiksa `preflight_entry` (akun aktif & boleh diposting, pemetaan,
    periode tanggal tagihan) tanpa menulis apa pun. Melempar `JournalValidationError` / `ClosedPeriodError`."""
    num = bill.get("bill_number") or bill.get("id") or ""
    lines = _baris_beban_tagihan(bill, num)
    ppn = round(float(bill.get("ppn_amount") or 0), 2)
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_IN, "debit": ppn, "credit": 0.0, "description": f"PPN Masukan {num}"})
    lines.append({"account_code": akun_hutang_dokumen(bill), "debit": 0.0,
                  "credit": round(float(bill.get("grand_total") or 0), 2), "description": f"Hutang biaya {num}"})
    await preflight_entry(lines=lines, entity_id=bill.get("entity_id") or "", date=bill.get("bill_date") or now_iso(),
                          source_type="vendor_bill")


def tanggal_pembalik_tagihan(je: Optional[Dict[str, Any]]) -> str:
    """Perbaikan G4 (I-2) — tanggal jurnal pembalik tagihan (`reverse_vendor_bill`) dari jurnal asalnya: tanggal jurnal
    asal bila masih DI DEPAN tanggal buku hari ini, selain itu sekarang (`posting_registry.tanggal_pembalik`, pola V5).
    Satu sumber untuk PERIKSA (periode, `preflight_entry`) dan jurnal pembaliknya."""
    from services.posting_registry import tanggal_pembalik
    return tanggal_pembalik((je or {}).get("date")) or now_iso()


async def jurnal_tagihan_aktif(bill_id: str) -> Optional[Dict[str, Any]]:
    """Jurnal asal tagihan (`vendor_bill`) yang belum dianulir, atau None (Posting Gagal / belum terbit)."""
    return await db.journal_entries.find_one(
        {"source_type": "vendor_bill", "source_id": bill_id or "", "status": {"$ne": "void"}}, {"_id": 0})


async def reverse_vendor_bill(bill: Dict[str, Any], reason: str = "",
                              actor_name: str = "system") -> Optional[Dict[str, Any]]:
    """Session #074 (VB-CANCEL-GL) — balik jurnal Vendor Bill saat bill posted dibatalkan.
    Idempotent (source_type='vendor_bill_reversal'). Membalik Dr↔Cr dari JE vendor_bill.

    Perbaikan G4 (I-2) — tanggal pembalik = `tanggal_pembalik_tagihan(je)`: tanggal jurnal asal bila masih di depan
    (tagihan biaya dijurnal pada tanggal tagihan, boleh maju), selain itu hari ini — pembalik tidak mendahului jurnal
    asalnya (aturan `reverse_entry`, V5)."""
    bid = bill.get("id")
    if not bid:
        return None
    je = await db.journal_entries.find_one(
        {"source_type": "vendor_bill", "source_id": bid, "status": {"$ne": "void"}}, {"_id": 0})
    if not je:
        return None
    rev, created = await _reverse_once_ex(   # PK-10 — satu jalur pembalik
        je, source_type="vendor_bill_reversal", source_id=bid, date=tanggal_pembalik_tagihan(je),
        description=f"Reversal {je.get('number')} — {reason or 'bill dibatalkan'}", created_by=actor_name,
        source_label=je.get("source_label", ""), line_prefix="Reversal:", reason=reason)
    return rev if created else None


async def post_cycle_count_variance(*, source_id: str, entity_id: str, amount_signed: float,
                                    label: str = "", tanggal: str = "") -> Optional[Dict[str, Any]]:
    """FN-14 — selisih stock opname per baris hitung (idempoten per source_id = sesi:baris).
      amount_signed < 0 (kurang) → Dr 5-9500 Beban Kerugian Persediaan / Cr 1-1300 Persediaan.
      amount_signed > 0 (lebih)  → Dr 1-1300 Persediaan / Cr 4-9000 Pendapatan Lain-lain.
    `tanggal` = hari barangnya dihitung (C17, `opname_aturan.tanggal_hitung`); kosong = hari ini."""
    amount = round(abs(float(amount_signed or 0)), 2)
    if not source_id or amount <= EPS or await _already_posted("cycle_count_variance", source_id):
        return None
    await seed_default_coa()
    lbl = label or source_id
    if amount_signed < 0:
        lines = [{"account_code": ACC_WRITEOFF, "debit": amount, "credit": 0.0, "description": f"Selisih kurang {lbl}"},
                 {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount, "description": f"Susut opname {lbl}"}]
    else:
        lines = [{"account_code": ACC_PERSEDIAAN, "debit": amount, "credit": 0.0, "description": f"Surplus opname {lbl}"},
                 {"account_code": ACC_PENDAPATAN_LAIN, "debit": 0.0, "credit": amount, "description": f"Selisih lebih {lbl}"}]
    return await _insert_entry(lines=lines, description=f"Selisih stock opname {lbl}", date=tanggal or now_iso(),
                               source_type="cycle_count_variance", source_id=source_id, entity_id=entity_id or "",
                               created_by="system", source_label=lbl)


async def post_inventory_writeoff(*, roll_id: str, entity_id: str, amount: float,
                                  reason: str = "", label: str = "",
                                  date: str = "", source_id: str = "") -> Optional[Dict[str, Any]]:
    """R5.1 — Write-off / penghapusan persediaan (scrap & goods) → GL.
      Dr 5-9500 Beban Kerugian/Penghapusan Persediaan / Cr 1-1300 Persediaan.
    Dipanggil saat roll keluar dari subledger fisik menjadi 'damaged' (scrap) tanpa
    lawan-akun lain, agar GL 1-1300 turun sejalan subledger (anti INV-GL-DRIFT).
    Idempotent (source_type='inventory_writeoff', source_id=roll_id by default).
    `amount` = length_remaining * unit_cost roll yang di-scrap."""
    amount = round(float(amount or 0), 2)
    sid = source_id or roll_id
    if not sid or amount <= EPS or await _already_posted("inventory_writeoff", sid):
        return None
    await seed_default_coa()
    lbl = label or roll_id or sid
    rtxt = f" · {reason}" if reason else ""
    lines = [
        {"account_code": ACC_WRITEOFF, "debit": amount, "credit": 0.0,
         "description": f"Write-off persediaan {lbl}{rtxt}"},
        {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount,
         "description": f"Penghapusan stok {lbl}"},
    ]
    return await _insert_entry(
        lines=lines, description=f"Write-off persediaan {lbl}",
        date=date or now_iso(), source_type="inventory_writeoff",
        source_id=sid, entity_id=entity_id or "", created_by="system", source_label=lbl)


async def baris_batal_hapus_persediaan(entity_id: str, amount: float, label: str) -> List[Dict[str, Any]]:
    """Kebalikan baris `post_inventory_writeoff` pada akun pemetaan PT itu (jenis `…_reversal` tidak dipetakan ulang
    `remap_lines`). Dipakai batal scrap yang aslinya tanpa jurnal: PERIKSA (`preflight_entry`) dan terbitnya."""
    from services import gl_mapping_service as _glm
    return await _glm.remap_lines([
        {"account_code": ACC_PERSEDIAAN, "debit": amount, "credit": 0.0,
         "description": f"Reversal: Penghapusan stok {label}"},
        {"account_code": ACC_WRITEOFF, "debit": 0.0, "credit": amount,
         "description": f"Reversal: Write-off persediaan {label}"}], entity_id or "", "inventory_writeoff")


async def post_return_grade_impairment(*, source_id: str, entity_id: str, amount: float,
                                       label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """LN-091-T02 — penurunan nilai roll retur yang turun grade (terpisah dari kredit pelanggan).
      Dr 5-9500 Beban Kerugian Persediaan / Cr 1-1300 Persediaan. Idempotent per source_id."""
    amount = round(float(amount or 0), 2)
    if not source_id or amount <= EPS or await _already_posted("return_grade_impairment", source_id):
        return None
    await seed_default_coa()
    lines = [
        {"account_code": ACC_WRITEOFF, "debit": amount, "credit": 0.0,
         "description": f"Kerugian turun grade {label}"},
        {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount,
         "description": f"Penurunan nilai persediaan {label}"},
    ]
    return await _insert_entry(
        lines=lines, description=f"Kerugian turun grade {label}", date=date or now_iso(),
        source_type="return_grade_impairment", source_id=source_id, entity_id=entity_id or "",
        created_by="system", source_label=label)


# ── BSK (Barang BS, spec §7.2/§10) — penurunan nilai roll yang turun mutu; dipanggil `services/bs_nilai.py` lewat
#    `post_durable` (jenis registri `bs_penurunan_nilai`). Barisnya dipakai juga langkah PERIKSA (`preflight_entry`). ──
def baris_bs_penurunan_mutu(amount: float, label: str) -> List[Dict[str, Any]]:
    return [{"account_key": "persediaan.penurunan_mutu", "debit": amount, "credit": 0.0,
             "description": f"Beban penurunan mutu {label}"},
            {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount,
             "description": f"Penurunan nilai persediaan {label}"}]


async def post_bs_penurunan_mutu(*, doc_id: str, entity_id: str, amount: float, label: str,
                                 date: str = "") -> Optional[Dict[str, Any]]:
    """BSK — Dr Beban penurunan mutu (`persediaan.penurunan_mutu`) / Cr Persediaan sebesar `amount`. Idempoten per
    dokumen penurunan nilai (`source_type="bs_penurunan_mutu"`, `source_id=doc_id`)."""
    amount = round(float(amount or 0), 2)
    if not doc_id or amount <= EPS or await _already_posted("bs_penurunan_mutu", doc_id):
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=baris_bs_penurunan_mutu(amount, label), description=f"Penurunan nilai BS {label}",
        date=date or now_iso(), source_type="bs_penurunan_mutu", source_id=doc_id, entity_id=entity_id or "",
        created_by="system", source_label=label)


# ── GUDANG-1 (U08) — harga pokok roll stok awal / Barang Masuk Manual yang diisi SESUDAH saldo awal persediaan dicatat; dipanggil
#    `services/harga_pokok_roll.py` lewat `post_durable`. Lawannya sama dengan saldo awal: nilai barang yang memang sudah ada. ──
def baris_harga_pokok_awal(amount: float, label: str, *, balik: bool = False) -> List[Dict[str, Any]]:
    ket = f"Harga pokok stok awal {'dibatalkan, ' if balik else ''}{label}"
    return _balanced_pair(*((ACC_EKUITAS_AWAL, ACC_PERSEDIAAN) if balik else (ACC_PERSEDIAAN, ACC_EKUITAS_AWAL)), amount, ket)


async def post_harga_pokok_awal(*, doc_id: str, entity_id: str, amount: float, label: str, date: str = "", created_by: str = "system",
                                balik: bool = False) -> Optional[Dict[str, Any]]:
    """Dr Persediaan / Cr Ekuitas Saldo Awal (`balik` = kebalikannya). Satu jurnal per dokumen pengisian harga pokok dan satu per
    pembatalannya; nominal 0 → None."""
    amount, jenis = round(float(amount or 0), 2), "inventory_opening_cost_reversal" if balik else "inventory_opening_cost"
    if not doc_id or amount <= EPS or await _already_posted(jenis, doc_id):
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=baris_harga_pokok_awal(amount, label, balik=balik),
        description=f"{'Pembatalan harga' if balik else 'Harga'} pokok stok awal {label}", date=date or now_iso(), source_type=jenis,
        source_id=doc_id, entity_id=entity_id or "", created_by=created_by, source_label="HPP-STOK-AWAL")


# ── BSK (Barang BS, spec §9/§10) — penghapusan barang BS yang masih bernilai; dipanggil `services/bs_penghapusan.py`
#    lewat `post_durable` (jenis registri `bs_penghapusan`). Barisnya dipakai juga langkah PERIKSA. ──
def baris_bs_penghapusan(amount: float, label: str) -> List[Dict[str, Any]]:
    return [{"account_key": "persediaan.penghapusan", "debit": amount, "credit": 0.0,
             "description": f"Beban penghapusan BS {label}"},
            {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount,
             "description": f"Penghapusan persediaan BS {label}"}]


async def post_bs_penghapusan(*, doc_id: str, entity_id: str, amount: float, label: str,
                              date: str = "") -> Optional[Dict[str, Any]]:
    """BSK — Dr Beban penghapusan persediaan (`persediaan.penghapusan`) / Cr Persediaan sebesar `amount` (Σ nilai buku
    barang yang dihapus). Satu jurnal per dokumen penghapusan (`source_type="bs_penghapusan"`, `source_id=doc_id`);
    nominal 0 → None (tanpa jurnal)."""
    amount = round(float(amount or 0), 2)
    if not doc_id or amount <= EPS or await _already_posted("bs_penghapusan", doc_id):
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=baris_bs_penghapusan(amount, label), description=f"Penghapusan BS {label}",
        date=date or now_iso(), source_type="bs_penghapusan", source_id=doc_id, entity_id=entity_id or "",
        created_by="system", source_label=label)


async def post_sample_material_issue(*, movement_id: str, entity_id: str, amount: float,
                                     label: str = "", note: str = "",
                                     date: str = "",
                                     created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE F — Bahan yang dipakai MEMBUAT SAMPLE keluar dari persediaan → GL.
      Dr 6-7000 Beban Sample & Pengembangan (R&D) / Cr 1-1300 Persediaan.

    Tanpa jurnal ini nilai persediaan turun di subledger (roll berkurang) tetapi GL
    1-1300 tidak — memunculkan drift INV-GL-DRIFT (uang "hilang" tanpa jejak beban).
    Idempotent per `movement_id` (source_type='rnd_sample_issue')."""
    amount = round(float(amount or 0), 2)
    if not movement_id or amount <= EPS or await _already_posted("rnd_sample_issue", movement_id):
        return None
    await seed_default_coa()
    lbl = label or movement_id
    ntxt = f" · {note}" if note else ""
    lines = [
        {"account_code": ACC_BEBAN_RND, "debit": amount, "credit": 0.0,
         "description": f"Bahan sample {lbl}{ntxt}"},
        {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": amount,
         "description": f"Bahan keluar gudang untuk sample {lbl}"},
    ]
    return await _insert_entry(
        lines=lines, description=f"Pengambilan bahan sample {lbl}",
        date=date or now_iso(), source_type="rnd_sample_issue",
        source_id=movement_id, entity_id=entity_id or "", created_by=created_by or "system",
        source_label=lbl)


async def post_penalty_issue(*, penalty_id: str, entity_id: str, amount: float,
                             label: str = "", date: str = "",
                             created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-2 — Terbitkan denda keterlambatan:
      Dr 1-1270 Piutang Denda Pelanggan / Cr 4-9300 Pendapatan Denda Keterlambatan.

    Denda berstatus `draft` SENGAJA tidak pernah lewat sini (INV-PEN-01): itulah yang
    membuat denda bisa dinegosiasikan tanpa mengotori buku besar. Idempotent per
    (`penalty`, penalty_id).
    """
    amount = round(float(amount or 0), 2)
    if not penalty_id or amount <= EPS or await _already_posted("penalty", penalty_id):
        return None
    await seed_default_coa()
    lbl = label or penalty_id
    lines = _balanced_pair(ACC_PIUTANG_DENDA, ACC_PENDAPATAN_DENDA, amount,
                           f"Denda keterlambatan {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Denda keterlambatan {lbl}", date=date or now_iso(),
        source_type="penalty", source_id=penalty_id, entity_id=entity_id or "",
        created_by=created_by, source_label=lbl)


async def post_penalty_reversal(*, penalty_id: str, entity_id: str, amount: float,
                                label: str = "", date: str = "", created_by: str = "system",
                                suffix: str = "waive") -> Optional[Dict[str, Any]]:
    """FASE G-2 — Pembebasan / penyesuaian denda yang SUDAH terbit → jurnal PEMBALIK:
      Dr 4-9300 Pendapatan Denda / Cr 1-1270 Piutang Denda.

    Ledger append-only (aturan repo #7): jurnal lama TIDAK diubah/dihapus; koreksi
    selalu berupa jurnal baru yang bisa dibaca auditor. `suffix` memisahkan pembebasan
    dari penyesuaian sehingga keduanya bisa terjadi berurutan tanpa saling menimpa.
    """
    amount = round(float(amount or 0), 2)
    sid = f"{penalty_id}:{suffix}"
    if not penalty_id or amount <= EPS or await _already_posted("penalty_reversal", sid):
        return None
    await seed_default_coa()
    lbl = label or penalty_id
    lines = _balanced_pair(ACC_PENDAPATAN_DENDA, ACC_PIUTANG_DENDA, amount, lbl)
    return await _insert_entry(
        lines=lines, description=lbl, date=date or now_iso(),
        source_type="penalty_reversal", source_id=sid, entity_id=entity_id or "",
        created_by=created_by, source_label=penalty_id)


async def post_penalty_payment(*, penalty_id: str, entity_id: str, amount: float,
                               method: str = "transfer", label: str = "", date: str = "",
                               created_by: str = "system") -> Optional[Dict[str, Any]]:
    """USANG (PK-08) — tidak dipanggil kode aplikasi lagi: bayar denda kini lewat dokumen kas `cash_pnl_<id>`
    (`penalty_service.pay` → `post_cash_durable`). Kuncinya tetap `<id nota>:pay`, jadi pembayaran KEDUA dulu
    dilewati diam-diam (FX-02). Dibiarkan untuk jurnal lama.

    FASE G-2 — Pembayaran denda oleh pelanggan:
      Dr Kas/Bank (atau Kas Kecil untuk tunai) / Cr 1-1270 Piutang Denda.
    """
    amount = round(float(amount or 0), 2)
    sid = f"{penalty_id}:pay"
    if not penalty_id or amount <= EPS or await _already_posted("penalty_payment", sid):
        return None
    await seed_default_coa()
    from services.payment_method_service import is_cash   # PM-T1 — satu pembeda tunai
    # Kas & Bank 1 — tanpa dokumen kas / rekening → akun jenis kas lama (satu pembantu `akun_kas`)
    jenis = "kas_kecil" if await is_cash(entity_id or "", method) else "kas_besar"
    cash_acc = await akun_kas(entity_id or "", "", jenis)
    lbl = label or f"Pembayaran denda {penalty_id}"
    lines = _balanced_pair(cash_acc, ACC_PIUTANG_DENDA, amount, lbl)
    return await _insert_entry(
        lines=lines, description=lbl, date=date or now_iso(),
        source_type="penalty_payment", source_id=sid, entity_id=entity_id or "",
        created_by=created_by, source_label=penalty_id)


async def penalty_receivable_balance(entity_id: str = "") -> float:
    """Saldo akun 1-1270 (Piutang Denda) dari jurnal — bahan INV-PEN-03."""
    codes = await _known("penjualan.piutang_denda")
    flt: Dict[str, Any] = {"status": {"$ne": "void"}, "lines.account_code": {"$in": codes}}
    if entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    from services.muat_data import jumlah_per_akun
    return round(sum(v["debit"] - v["credit"] for v in (await jumlah_per_akun(flt, codes)).values()), 2)


# ── FASE G-3 — Selisih pembayaran (lebih / kurang bayar) ────────────────────
async def post_variance_writeoff(*, decision_id: str, entity_id: str, amount: float,
                                 label: str = "", date: str = "",
                                 created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-3 — Sisa KURANG bayar yang diputus dihapus (termasuk pembulatan otomatis):
      Dr 6-9100 Beban Selisih Pembayaran Pelanggan / Cr 1-1200 Piutang Usaha.

    Piutangnya benar-benar hilang dari buku (bukan hanya ditandai lunas di dokumen),
    sehingga subledger pesanan dan saldo Piutang di GL tetap bercerita sama.
    Idempotent per (`payment_variance_writeoff`, decision_id).
    """
    amount = round(float(amount or 0), 2)
    if not decision_id or amount <= EPS or await _already_posted(
            "payment_variance_writeoff", decision_id):
        return None
    await seed_default_coa()
    lbl = label or decision_id
    lines = _balanced_pair(ACC_SELISIH_BAYAR, ACC_PIUTANG, amount,
                           f"Selisih kurang bayar {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Selisih kurang bayar dihapus · {lbl}",
        date=date or now_iso(), source_type="payment_variance_writeoff",
        source_id=decision_id, entity_id=entity_id or "", created_by=created_by,
        source_label=lbl)


async def post_ap_variance_writeoff(*, decision_id: str, entity_id: str, amount: float, akun_hutang: str,
                                    label: str = "", date: str = "",
                                    created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-3 (jalur AP) — Sisa hutang supplier yang diputus tidak dibayar:
      Dr akun hutang tagihan / Cr 4-9000 Pendapatan Lain-lain (potongan dari supplier).

    G4-C (VB-2) — `akun_hutang` WAJIB dari potret tagihan (`akun_hutang_dokumen` / `akun_hutang_rujukan`): 2-1100 usaha,
    2-1120 biaya. Idempotent per (`ap_variance_writeoff`, decision_id).
    """
    amount = round(float(amount or 0), 2)
    if not decision_id or amount <= EPS or await _already_posted(
            "ap_variance_writeoff", decision_id):
        return None
    await seed_default_coa()
    lbl = label or decision_id
    lines = _balanced_pair(akun_hutang, ACC_PENDAPATAN_LAIN, amount,
                           f"Selisih pembayaran supplier {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Selisih hutang supplier ditutup · {lbl}",
        date=date or now_iso(), source_type="ap_variance_writeoff",
        source_id=decision_id, entity_id=entity_id or "", created_by=created_by,
        source_label=lbl)


async def post_variance_reallocation(*, decision_id: str, entity_id: str, amount: float,
                                    label: str = "", date: str = "",
                                    created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-3 — Kelebihan bayar dipakai melunasi pesanan LAIN:
      Dr 2-1400 Uang Muka Pelanggan / Cr 1-1200 Piutang Usaha.

    Kwitansi aslinya tidak diubah (append-only): uang yang tadi jadi kewajiban kami
    sekarang menutup piutang lain, dan perpindahannya punya jurnal sendiri.
    Idempotent per (`payment_variance_alloc`, decision_id).
    """
    amount = round(float(amount or 0), 2)
    if not decision_id or amount <= EPS or await _already_posted(
            "payment_variance_alloc", decision_id):
        return None
    await seed_default_coa()
    lbl = label or decision_id
    lines = _balanced_pair(ACC_UANG_MUKA_PELANGGAN, ACC_PIUTANG, amount,
                           f"Alokasi kelebihan bayar {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Kelebihan bayar dialokasikan · {lbl}",
        date=date or now_iso(), source_type="payment_variance_alloc",
        source_id=decision_id, entity_id=entity_id or "", created_by=created_by,
        source_label=lbl)


async def post_bank_holding_allocation(*, source_id: str, entity_id: str, amount: float,
                                      label: str = "", date: str = "",
                                      created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-8 — Titipan dana teridentifikasi → melunasi piutang pesanan:
      Dr 2-1950 Titipan Dana Belum Teridentifikasi / Cr 1-1200 Piutang Usaha.

    Kasnya SUDAH diakui saat dana dititipkan (Dr Bank / Cr 2-1950), jadi alokasi TIDAK
    boleh menyentuh kas lagi — kalau tidak, uang yang sama terhitung dua kali.
    Idempotent per (`bank_holding_alloc`, source_id).
    """
    amount = round(float(amount or 0), 2)
    if not source_id or amount <= EPS or await _already_posted("bank_holding_alloc", source_id):
        return None
    await seed_default_coa()
    lbl = label or source_id
    lines = _balanced_pair(ACC_TITIPAN_DANA, ACC_PIUTANG, amount,
                           f"Alokasi titipan dana {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Titipan dana dialokasikan · {lbl}",
        date=date or now_iso(), source_type="bank_holding_alloc",
        source_id=source_id, entity_id=entity_id or "", created_by=created_by,
        source_label=lbl)


async def post_paired_entry(*, source_type: str, source_id: str, entity_id: str,
                            lines: List[Dict[str, Any]], label: str = "",
                            date: str = "", created_by: str = "system"
                            ) -> Optional[Dict[str, Any]]:
    """FASE E-7 (E7f/E7g) — jurnal SATU SISI dari peristiwa antar-PT (dokumen kembar).

    Pinjaman uang & pindah aset tetap antar-PT membentuk dua jurnal terpisah — satu di
    buku PT pengirim, satu di buku PT penerima — karena tiap badan hukum punya neraca
    sendiri (dan sejak E7.4 tidak ada lagi buku "grup"). Fungsi ini menulis satu sisi
    dengan `source_id` yang sudah dibedakan pemanggilnya (`…:a` / `…:b`) sehingga
    idempotensinya per sisi, bukan per peristiwa.
    """
    total_d = round(sum(float(l.get("debit") or 0) for l in lines), 2)
    total_c = round(sum(float(l.get("credit") or 0) for l in lines), 2)
    if not lines or total_d <= EPS or abs(total_d - total_c) > 0.01:
        return None
    if await _already_posted(source_type, source_id):
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=lines, description=label or source_type, date=date or now_iso(),
        source_type=source_type, source_id=source_id, entity_id=entity_id or "",
        created_by=created_by, source_label=label or source_id)


SOURCE_PINDAH_SALDO_KAS = "pindah_saldo_kas"


async def post_pindah_saldo_kas(*, usulan_id: str, entity_id: str, lines: List[Dict[str, Any]], date: str,
                                label: str, created_by: str = "system") -> Optional[Dict[str, Any]]:
    """Kas & Bank 1 (D4, Tugas 3) — jurnal pindah saldo kas lama ke akun per rekening satu PT: per rekening per akun
    asal Dr akun rekening / Cr akun asal (dibalik bila negatif), bertanggal hari persetujuan. Baris disusun
    `cash_account_cutover_service` dari hitung ulang saat disetujui; kode akun dipakai APA ADANYA (`fixed_account`:
    akun asal 1-1100 tidak boleh dipetakan ulang ke akun pemetaan PT). Bukan jurnal manual — penjaga akun rekening
    `assert_bukan_akun_rekening` tidak berlaku. Idempoten per usulan (`source_id`); tanpa baris (semua rekening nol) →
    None. Dipanggil lewat `post_durable` (jenis Posting Gagal `pindah_saldo_kas`)."""
    ada = await db.journal_entries.find_one(
        {"source_type": SOURCE_PINDAH_SALDO_KAS, "source_id": usulan_id, "status": {"$ne": "void"}}, {"_id": 0})
    if ada:
        return safe_doc(ada)
    if not lines:
        return None
    await seed_default_coa()
    return await _insert_entry(
        lines=[{**ln, "fixed_account": True} for ln in lines], description=label, date=date,
        source_type=SOURCE_PINDAH_SALDO_KAS, source_id=usulan_id, entity_id=entity_id, created_by=created_by,
        source_label=label, ref={"cash_account_cutover_id": usulan_id})


SOURCE_PINDAH_UANG_MUKA_PEMASOK = "pindah_uang_muka_pemasok"


async def post_pindah_uang_muka_pemasok(*, usulan_id: str, entity_id: str, amount: float, date: str, label: str,
                                        bagian: str = "reklas",
                                        created_by: str = "system") -> Optional[Dict[str, Any]]:
    """Kas & Bank 4 (C8) — jurnal reklas uang muka pemasok satu PT dari akun uang muka karyawan (pemetaan PT
    `kas_bank.uang_muka_karyawan`, bawaan 1-1400) ke akun uang muka pemasok PT (pemetaan `hutang.uang_muka_pemasok`,
    bawaan 1-1410): `amount` > 0 → Dr pemasok / Cr 1-1400, < 0 → kebalikannya, 0 → None (tanpa jurnal).

    `bagian`: "reklas" (`source_id` = usulan) diposting SEBELUM penanda PT dinyalakan, saat `akun_uang_muka_pemasok`
    masih 1-1400 — jadi kedua akun diambil LANGSUNG dari pemetaan (`account_for`) dan dipakai apa adanya
    (`fixed_account`); "susulan" (`{usulan}:susulan`) sesudah penanda: uang muka pemasok yang terjurnal ke 1-1400 di sela
    hitung dan penanda (`supplier_advance_cutover_service`). Posting sistem — akun kontrol uang muka pemasok tidak
    menolaknya. Idempoten per (`source_type`, `source_id`). Dipanggil lewat `post_durable` (jenis Posting Gagal
    `pindah_uang_muka_pemasok`)."""
    src = usulan_id if bagian == "reklas" else f"{usulan_id}:{bagian}"
    ada = await db.journal_entries.find_one(
        {"source_type": SOURCE_PINDAH_UANG_MUKA_PEMASOK, "source_id": src, "status": {"$ne": "void"}}, {"_id": 0})
    if ada:
        return safe_doc(ada)
    sen = to_cents(amount)
    if not sen:
        return None
    pemasok = await account_for("hutang.uang_muka_pemasok", entity_id)
    karyawan = await account_for("kas_bank.uang_muka_karyawan", entity_id)
    dr, cr = (pemasok, karyawan) if sen > 0 else (karyawan, pemasok)
    nominal = from_cents(abs(sen))
    ket = f"{label} ({'susulan' if bagian != 'reklas' else 'reklas'})"
    await seed_default_coa()
    return await _insert_entry(
        lines=[{"account_code": dr, "debit": nominal, "credit": 0.0, "description": ket, "fixed_account": True},
               {"account_code": cr, "debit": 0.0, "credit": nominal, "description": ket, "fixed_account": True}],
        description=label, date=date, source_type=SOURCE_PINDAH_UANG_MUKA_PEMASOK, source_id=src,
        entity_id=entity_id, created_by=created_by, source_label=label,
        ref={"supplier_advance_cutover_id": usulan_id})


async def post_finance_case(*, case_id: str, entity_id: str, amount: float,
                            debit_acc: str, credit_acc: str, label: str = "",
                            suffix: str = "", date: str = "",
                            created_by: str = "system") -> Optional[Dict[str, Any]]:
    """FASE G-9 — Jurnal penyelesaian **kasus keuangan** (Pusat Kasus Keuangan).

    Satu pintu untuk seluruh playbook yang memindahkan uang: pindah-buku antar rekening
    sendiri, uang yang dipegang karyawan, settlement antar entitas, selisih biaya bank,
    uang muka supplier. Akun debit/kredit ditentukan playbook-nya (lihat
    `services/finance_case_playbooks.py`) supaya jurnalnya bisa dibaca auditor tanpa
    membuka kode.

    Idempotent per (`finance_case`, `case_id:suffix`) — satu kasus bisa melahirkan
    beberapa jurnal berlabel (mis. pindah-buku = 2 jurnal `keluar` & `masuk`), tetapi
    aksi yang sama tidak akan pernah menjurnal dua kali.

    PK-25 (FX-09) — kunci PER KEJADIAN: pemanggil mengirim `suffix` berakhiran nomor penyelesaian (`chg:<n>`), jadi
    penyelesaian kedua pada kasus yang sama menerbitkan jurnal kedua. Jurnal ber-kunci sama yang SUDAH ada dikembalikan
    (bukan kosong) supaya pengulangan mengadopsinya; untuk `n = 0` kunci lama tanpa nomor (`{id}:chg`, sebelum PK-25)
    ikut dikenali.
    """
    amount = round(float(amount or 0), 2)
    sid = f"{case_id}:{suffix}" if suffix else str(case_id or "")
    if not case_id or amount <= EPS:
        return None
    kunci = [sid] + ([f"{case_id}:{suffix[:-2]}"] if suffix.endswith(":0") and len(suffix) > 2 else [])
    for k in kunci:
        ada = await db.journal_entries.find_one(
            {"source_type": "finance_case", "source_id": k, "status": {"$ne": "void"}}, {"_id": 0})
        if ada:
            return safe_doc(ada)
    await seed_default_coa()
    lbl = label or case_id
    lines = _balanced_pair(debit_acc, credit_acc, amount, f"Kasus keuangan {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Penyelesaian kasus keuangan · {lbl}",
        date=date or now_iso(), source_type="finance_case", source_id=sid,
        entity_id=entity_id or "", created_by=created_by, source_label=lbl)


async def post_variance_reversal(*, decision_id: str, entity_id: str, amount: float,
                                 debit_acc: str, credit_acc: str, label: str = "",
                                 date: str = "", created_by: str = "system",
                                 suffix: str = "rev") -> Optional[Dict[str, Any]]:
    """FASE G-3 — PEMBALIK keputusan selisih pembayaran (ledger append-only).

    Dipakai saat kwitansinya dibatalkan / keputusan dianulir: jurnal lama TIDAK
    diubah, dibuat jurnal baru yang membalik arahnya supaya auditor bisa membaca
    kedua kejadian. Idempotent per (`payment_variance_reversal`, decision:suffix).
    """
    amount = round(float(amount or 0), 2)
    sid = f"{decision_id}:{suffix}"
    if not decision_id or amount <= EPS or await _already_posted(
            "payment_variance_reversal", sid):
        return None
    await seed_default_coa()
    lbl = label or decision_id
    lines = _balanced_pair(debit_acc, credit_acc, amount, f"Pembalik selisih bayar {lbl}")
    return await _insert_entry(
        lines=lines, description=f"Pembalik keputusan selisih · {lbl}",
        date=date or now_iso(), source_type="payment_variance_reversal",
        source_id=sid, entity_id=entity_id or "", created_by=created_by, source_label=lbl)


async def post_cash_void(txn_id: str, *, label: str = "",
                         created_by: str = "system", date: str = "") -> Optional[Dict[str, Any]]:
    """Pembalik jurnal mutasi kas yang DI-VOID (append-only, idempotent).

    Dipakai saat kwitansi / pembayaran dibatalkan: jurnal aslinya tidak diubah, dibuat
    jurnal baru dengan debit-kredit tertukar sehingga buku besar ikut kembali dan tidak
    ada saldo hantu (mis. Piutang sudah ter-kredit padahal uangnya dianulir).
    `date` kosong = hari ini (perilaku lama); PY-T4 — batal setoran kewajiban gaji membalik pada tanggal setornya.
    """
    if not txn_id:
        return None
    orig = await db.journal_entries.find_one(
        {"source_type": "cash_transaction", "source_id": txn_id, "status": {"$ne": "void"}},
        {"_id": 0})
    if not orig or not orig.get("lines"):
        return None
    # PK-10 (GL-01) — sudah dibalik manual / oleh rekonsiliasi → jurnal pembalik itu yang dipakai (tidak dibalik lagi).
    return await _reverse_once(
        orig, source_type="cash_transaction_void", source_id=txn_id, date=date or now_iso(),
        description=f"Pembalik mutasi kas · {label or orig.get('source_label', txn_id)}", created_by=created_by,
        source_label=orig.get("source_label", ""), line_prefix="Pembalik", reason=label)


async def post_deposit_only_receipt(r: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """W2-015 — kwitansi TANPA kas baru (murni deposit): reklasifikasi nonkas
    Dr Uang Muka Pelanggan (deposit dipakai) / Cr Piutang (porsi pesanan berpiutang). Idempotent."""
    rid = r.get("id") or ""
    used_dep = round(float(r.get("used_deposit", 0) or 0), 2)
    if not rid or used_dep <= EPS or await _already_posted("ar_receipt_deposit", rid):
        return None
    advance = 0.0
    for al in (r.get("allocations") or []):
        oid, amt_al = al.get("order_id"), round(float(al.get("applied") or 0), 2)
        if oid and amt_al > EPS and amt_al > (await order_ar_room(oid, exclude_receipt_id=rid)) + EPS:
            advance = round(advance + amt_al, 2)
            await tag_advance_payment(oid, rid)
    to_ar = round(float(r.get("applied_total", 0) or 0) - advance, 2)
    if to_ar <= EPS:
        return None   # deposit → uang muka pesanan belum dikirim: akun sama, tidak ada reklas
    lines = [{"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": to_ar, "credit": 0.0,
              "description": f"{r.get('number', '')} · pakai deposit"},
             {"account_code": ACC_PIUTANG, "debit": 0.0, "credit": to_ar,
              "description": f"{r.get('number', '')} · pelunasan AR dari deposit"}]
    return await _insert_entry(
        lines=lines, description=f"Pelunasan dari deposit · {r.get('number', '')}",
        date=r.get("receipt_date") or now_iso(), source_type="ar_receipt_deposit", source_id=rid,
        entity_id=r.get("entity_id", ""), created_by=created_by, source_label=r.get("number", ""))


async def reverse_deposit_only_receipt(receipt_id: str, *, label: str = "",
                                       created_by: str = "system") -> Optional[Dict[str, Any]]:
    """W2-015 — pembalik reklas deposit saat kwitansi di-void (append-only, idempotent)."""
    if not receipt_id:
        return None
    orig = await db.journal_entries.find_one(
        {"source_type": "ar_receipt_deposit", "source_id": receipt_id, "status": {"$ne": "void"}}, {"_id": 0})
    if not orig:
        return None
    rev, created = await _reverse_once_ex(   # PK-10 — satu jalur pembalik
        orig, source_type="ar_receipt_deposit_void", source_id=receipt_id, date=now_iso(),
        description=f"Pembalik pelunasan deposit · {label or orig.get('source_label', '')}", created_by=created_by,
        source_label=orig.get("source_label", ""), line_prefix="Pembalik", reason=label)
    return rev if created else None


async def customer_advance_balance(entity_id: str = "") -> float:
    """Saldo akun 2-1400 (Uang Muka Pelanggan) dari jurnal — bahan INV-VAR-02.

    Nilai positif = kewajiban (uang pelanggan yang kami tahan). Dihitung
    kredit − debit supaya arahnya sesuai sifat akun kewajiban.
    """
    codes = await _known("penjualan.uang_muka_pelanggan")
    flt: Dict[str, Any] = {"status": {"$ne": "void"},
                           "lines.account_code": {"$in": codes}}
    if entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    from services.muat_data import jumlah_per_akun
    return round(sum(v["credit"] - v["debit"] for v in (await jumlah_per_akun(flt, codes)).values()), 2)


async def variance_writeoff_total(entity_id: str = "") -> float:
    """Σ beban selisih pembayaran (6-9100) — bahan invarian & laporan."""
    codes = await _known("penjualan.selisih_bayar")
    flt: Dict[str, Any] = {"status": {"$ne": "void"},
                           "lines.account_code": {"$in": codes}}
    if entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    from services.muat_data import jumlah_per_akun
    return round(sum(v["debit"] - v["credit"] for v in (await jumlah_per_akun(flt, codes)).values()), 2)


async def post_asset_acquisition(*, asset_id: str, entity_id: str, amount: float,
                                 asset_acc: str, funding_acc: str = "", funding_fixed: bool = False,
                                 label: str = "", date: str = "") -> Optional[Dict[str, Any]]:
    """R6.2 — Perolehan aset tetap → GL.
      Dr <akun aset> (harga perolehan) / Cr <akun sumber dana> (kosong = akun kas besar lama lewat `akun_kas`).
    Menaruh aset di neraca sehingga disposal (Cr aset) tidak membuat saldo negatif.
    Idempotent per asset (source_type='fixed_asset_acquisition').
    PK-23 — `funding_fixed=True`: akun sumber dana sudah hasil pemetaan khusus aset (`aset.sumber_hutang`,
    `aset.sumber_saldo_awal`) dan dipakai apa adanya (tidak dialihkan pemetaan kebutuhan lain berkode bawaan sama)."""
    amount = round(float(amount or 0), 2)
    if amount <= EPS or await _already_posted("fixed_asset_acquisition", asset_id):
        return None
    await seed_default_coa()
    funding_acc = funding_acc or await akun_kas(entity_id or "", "", "kas_besar")
    lbl = label or asset_id
    lines = [
        {"account_code": asset_acc, "debit": amount, "credit": 0.0,
         "description": f"Perolehan aset {lbl}"},
        {"account_code": funding_acc, "debit": 0.0, "credit": amount,
         "description": f"Pembayaran perolehan aset {lbl}", **({"fixed_account": True} if funding_fixed else {})},
    ]
    return await _insert_entry(
        lines=lines, description=f"Perolehan aset tetap {lbl}",
        date=date or now_iso(), source_type="fixed_asset_acquisition",
        source_id=asset_id, entity_id=entity_id or "", created_by="system", source_label=lbl)


async def post_depreciation(*, asset_id: str, period: str, entity_id: str, amount: float,
                            asset_label: str = "", dep_exp_acc: str = ACC_DEP_EXPENSE,
                            acc_dep_acc: str = ACC_FA_ACCUM_DEP,
                            date: str = "", fixed_codes: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """R6.2 — Penyusutan bulanan (straight-line) → GL.
      Dr 6-6000 Beban Penyusutan / Cr 1-2900 Akumulasi Penyusutan.
    Idempotent per (asset_id, period) via source_type='fixed_asset_depreciation',
    source_id=f'{asset_id}:{period}'. Tidak mengubah subledger fisik (GL murni)."""
    amount = round(float(amount or 0), 2)
    sid = f"{asset_id}:{period}"
    if amount <= EPS or await _already_posted("fixed_asset_depreciation", sid):
        return None
    await seed_default_coa()
    lbl = asset_label or asset_id
    lines = [
        {"account_code": dep_exp_acc, "debit": amount, "credit": 0.0,
         "description": f"Beban penyusutan {lbl} ({period})"},
        {"account_code": acc_dep_acc, "debit": 0.0, "credit": amount,
         "description": f"Akumulasi penyusutan {lbl} ({period})"},
    ]
    _tandai_akun_tetap(lines, fixed_codes)
    return await _insert_entry(
        lines=lines, description=f"Penyusutan {lbl} — {period}",
        date=date or now_iso(), source_type="fixed_asset_depreciation",
        source_id=sid, entity_id=entity_id or "", created_by="system", source_label=lbl)


def _tandai_akun_tetap(lines: List[Dict[str, Any]], fixed_codes: Sequence[str]) -> None:
    """G3-E2 (AT-1) — baris berakun kelompok aset yang dipetakan sendiri (`fixed_asset_service.group_accounts`) tidak
    dialihkan pemetaan umum (`gl_mapping_service.remap_lines`), walau kodenya sama dengan kode umum lama."""
    tetap = set(fixed_codes or ())
    for ln in lines:
        if ln.get("account_code") in tetap:
            ln["fixed_account"] = True


def baris_pelepasan(*, acquisition_cost: float, accumulated: float, proceeds: float, asset_acc: str,
                    acc_dep_acc: str = ACC_FA_ACCUM_DEP, cash_acc: str = "", gain_acc: str = ACC_FA_GAIN,
                    loss_acc: str = ACC_FA_LOSS, label: str = "", ppn_amount: float = 0.0,
                    ppn_acc: str = ACC_PPN_OUT, receivable_acc: str = "",
                    fixed_codes: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """R6.2 · G6-C (AT-2) — baris jurnal pelepasan aset (SATU sumber untuk jurnal dan PERIKSA-nya):
      Dr Akumulasi (yang dihapus) · Dr Kas rekening ATAU Piutang pelepasan (hasil + PPN) · [Dr Rugi]
      / Cr Aset (harga perolehan yang dilepas) · [Cr PPN Keluaran] · [Cr Laba].
    Laba/rugi = hasil (DPP, tanpa PPN) − nilai buku; akun laba/rugi & PPN keluaran = kode bawaan yang dialihkan
    Pemetaan Akun PT (`aset.laba_pelepasan`, `aset.rugi_pelepasan`, `penjualan.ppn_keluaran`). Akun piutang pelepasan
    sudah hasil pemetaan khusus (`aset.piutang_pelepasan`) → dipakai apa adanya."""
    acquisition_cost = round(float(acquisition_cost or 0), 2)
    accumulated = round(float(accumulated or 0), 2)
    proceeds = round(float(proceeds or 0), 2)
    ppn = round(float(ppn_amount or 0), 2)
    terima = round(proceeds + ppn, 2)
    book_value = round(acquisition_cost - accumulated, 2)
    gain_loss = round(proceeds - book_value, 2)
    lbl = label or ""
    lines: List[Dict[str, Any]] = []
    if accumulated > EPS:
        lines.append({"account_code": acc_dep_acc, "debit": accumulated, "credit": 0.0,
                      "description": f"Hapus akumulasi penyusutan {lbl}"})
    if terima > EPS:
        if receivable_acc:
            lines.append({"account_code": receivable_acc, "debit": terima, "credit": 0.0, "fixed_account": True,
                          "description": f"Piutang hasil pelepasan {lbl}"})
        else:
            lines.append({"account_code": cash_acc, "debit": terima, "credit": 0.0,
                          "description": f"Hasil pelepasan {lbl}"})
    if gain_loss < -EPS:  # RUGI
        lines.append({"account_code": loss_acc, "debit": round(-gain_loss, 2), "credit": 0.0,
                      "description": f"Rugi pelepasan {lbl}"})
    lines.append({"account_code": asset_acc, "debit": 0.0, "credit": acquisition_cost,
                  "description": f"Hapus aset {lbl} (harga perolehan)"})
    if ppn > EPS:
        lines.append({"account_code": ppn_acc, "debit": 0.0, "credit": ppn, "description": f"PPN keluaran pelepasan {lbl}"})
    if gain_loss > EPS:  # LABA
        lines.append({"account_code": gain_acc, "debit": 0.0, "credit": round(gain_loss, 2),
                      "description": f"Laba pelepasan {lbl}"})
    _tandai_akun_tetap([ln for ln in lines if ln["account_code"] == acc_dep_acc], fixed_codes)
    return lines


async def preflight_pelepasan(*, entity_id: str, date: str, **kw: Any) -> None:
    """G6-C (AT-2) — PERIKSA baris jurnal pelepasan (`baris_pelepasan`) tanpa tulisan: akun aktif & boleh diposting,
    pemetaan, periode. Melempar `JournalValidationError` / `ClosedPeriodError`."""
    await seed_default_coa()
    lines = baris_pelepasan(**kw)
    await preflight_entry(lines=lines, entity_id=entity_id or "", date=date or now_iso(),
                          source_type="fixed_asset_disposal")


async def post_asset_disposal(*, asset_id: str, entity_id: str, acquisition_cost: float,
                              accumulated: float, proceeds: float, asset_acc: str,
                              acc_dep_acc: str = ACC_FA_ACCUM_DEP, cash_acc: str = "",
                              gain_acc: str = ACC_FA_GAIN, loss_acc: str = ACC_FA_LOSS,
                              label: str = "", date: str = "",
                              fixed_codes: Sequence[str] = (), ppn_amount: float = 0.0,
                              receivable_acc: str = "", source_id: str = "") -> Optional[Dict[str, Any]]:
    """R6.2 — Pelepasan/disposal aset tetap → GL (baris: `baris_pelepasan`). Idempotent per `source_id`
    (source_type='fixed_asset_disposal'; bawaan = id aset; pelepasan sebagian G6-C = `<aset>:lepas:<n>`, P4).
    Kas & Bank 1 — hasil pelepasan LAMA tanpa dokumen kas / rekening: `cash_acc` kosong = akun kas besar lama
    (`akun_kas` tanpa rekening); di PT yang sudah memakai akun per rekening jurnalnya ditandai `ref.kas_belum_tertaut`.
    G6-C (AT-2) — pelepasan berdokumen mengirim `cash_acc` rekening (kas lewat `cash_ledger.create_cash`, jurnal milik
    pelepasan) atau `receivable_acc` (piutang pelepasan), dan `ppn_amount` (PPN keluaran)."""
    sid = source_id or asset_id
    if await _already_posted("fixed_asset_disposal", sid):
        return None
    await seed_default_coa()
    ref = None
    terima = round(float(proceeds or 0) + float(ppn_amount or 0), 2)
    if not cash_acc and not receivable_acc:
        kas = await akun_kas_tanpa_dokumen(entity_id or "", "kas_besar")
        cash_acc = kas["account_code"]
        if terima > EPS and kas["belum_tertaut"]:
            ref = {"kas_belum_tertaut": True}
    lbl = label or asset_id
    lines = baris_pelepasan(acquisition_cost=acquisition_cost, accumulated=accumulated, proceeds=proceeds,
                            asset_acc=asset_acc, acc_dep_acc=acc_dep_acc, cash_acc=cash_acc, gain_acc=gain_acc,
                            loss_acc=loss_acc, label=lbl, ppn_amount=ppn_amount, receivable_acc=receivable_acc,
                            fixed_codes=fixed_codes)
    return await _insert_entry(
        lines=lines, description=f"Pelepasan aset {lbl} (gain/loss)",
        date=date or now_iso(), source_type="fixed_asset_disposal",
        source_id=sid, entity_id=entity_id or "", created_by="system", source_label=lbl, ref=ref)





#: PK-28 — dasar jurnal retur beli (`purchase_returns.ap_basis`): akun yang didebit.
PURCHASE_RETURN_BASES = ("gr_ir", "hutang", "kas")


async def purchase_return_basis(ret: Dict[str, Any], outcome: str = "ap_credit") -> str:
    """PK-28 — aturan memilih dasar retur beli: refund → `kas`; PO retur sudah punya faktur terposting/lunas → `hutang`; PO-nya
    belum ditagih → `gr_ir`. P2-A — retur tanpa PO → `hutang`: tidak ada tagihan yang jumlahnya berkurang karenanya, nilainya dipotong
    lewat kontrabon. Dulu `gr_ir`, sehingga hutang dan akun barang belum ditagih sama-sama tersisa sebesar nota debitnya."""
    if (outcome or "").lower() == "refund":
        return "kas"
    if ret.get("belum_ditagih"):   # PP-12 — PO-nya sudah punya faktur, tetapi bukan untuk barang yang diretur ini
        return "gr_ir"
    from services.isi_tagihan import tagihan_dibukukan
    po_id = ret.get("po_id")
    if not po_id or await db.vendor_bills.find_one(tagihan_dibukukan([po_id]), {"_id": 0, "id": 1}):
        return "hutang"
    return "gr_ir"


#: PK-27 (IV-06) — kunci Pemetaan Akun selisih nilai nota retur beli terhadap nilai buku roll (bawaan kosong, H4).
PURCHASE_RETURN_VARIANCE_KEY = "retur.selisih_retur_beli"


def purchase_return_book_diff(*, amount: float, ppn: float = 0.0,
                              book_value: Optional[float] = None) -> Optional[float]:
    """PK-27 (IV-06) — selisih nilai buku roll yang diretur (`B`) terhadap nilai nota tanpa PPN (`D = amount − ppn`),
    dalam rupiah 2 desimal (hitungan sen, `02` D5). `None` = retur lama tanpa nilai buku (perilaku lama)."""
    if book_value is None:
        return None
    return from_cents(to_cents(book_value) - (to_cents(amount) - to_cents(ppn)))


def nilai_barang_retur(ret: Dict[str, Any], amount: float, ppn: float, basis: str = "") -> float:
    """Nilai barang di jurnal retur beli: nota tanpa PPN. PP-07 — PO lama yang harganya sudah termasuk PPN dan belum ditagih: barangnya masuk ke
    GR/IR beserta PPN-nya (`barang_termasuk_ppn`), jadi dibalik beserta PPN-nya juga."""
    if ret.get("barang_termasuk_ppn") and (basis or ret.get("ap_basis")) == "gr_ir":
        return from_cents(to_cents(amount))
    return from_cents(to_cents(amount) - to_cents(ppn))


async def purchase_return_book_lines(ret: Dict[str, Any], lines: List[Dict[str, Any]], *, net: float,
                                     book_value: Optional[float] = None, label: str = "") -> List[Dict[str, Any]]:
    """PK-27 (IV-06) — baris persediaan jurnal retur beli dinilai pada NILAI BUKU roll yang keluar.

    Baris kredit persediaan sebesar nilai nota (`net` = D) diganti Cr persediaan `book_value` (B) + baris selisih
    `retur.selisih_retur_beli` (Dr bila B > D, Cr bila B < D). Tanpa `book_value`, selisih nol, atau kunci belum
    terpetakan untuk PT retur: baris dikembalikan apa adanya (perilaku lama; selisihnya dicatat di dokumen retur).
    Baris debit (hutang/GR-IR/kas) dan PPN masukan tidak disentuh."""
    diff = purchase_return_book_diff(amount=net, book_value=book_value)
    if diff is None or to_cents(diff) == 0:
        return lines
    eid = ret.get("entity_id") or DEFAULT_ENTITY_ID
    if not await account_for(PURCHASE_RETURN_VARIANCE_KEY, eid):
        return lines
    stok = [ln for ln in lines if ln.get("account_code") == ACC_PERSEDIAAN and not float(ln.get("debit") or 0)]
    if len(stok) != 1:
        return lines
    out = [ln for ln in lines if ln is not stok[0]]
    nilai_buku = from_cents(to_cents(book_value))
    if nilai_buku > 0:
        out.append({**stok[0], "credit": nilai_buku,
                    "description": f"Barang keluar retur beli {label} (nilai buku roll)"})
    desc = f"Selisih nilai buku roll vs nota retur beli {label}"
    out.append({"account_key": PURCHASE_RETURN_VARIANCE_KEY, "debit": diff if diff > 0 else 0.0,
                "credit": -diff if diff < 0 else 0.0, "description": desc})
    return out


def retur_belum_ditagih(ret: Dict[str, Any]) -> float:
    """PP-12 — bagian retur yang barangnya belum ditagih, di retur yang sebagian barangnya sudah: tidak ikut nota debit, menghapus Barang
    Belum Ditagih. Retur yang seluruhnya belum ditagih berdasar `gr_ir` dan tidak memakai ini."""
    return round(float(ret.get("nilai_belum_ditagih") or 0), 2)


async def post_purchase_return(ret: Dict[str, Any], *, amount: float, ppn: float = 0.0,
                               label: str = "", outcome: str = "ap_credit",
                               cash_account_code: str = "", ap_basis: str = "",
                               book_value: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Session #074 (PRET-GL) — Retur beli (Nota Debit) → balik GL. Dasar (`ap_basis`, lihat `purchase_return_basis`):
      hutang : Dr Hutang(2-1100) sebesar nilai + PPN / Cr Persediaan(1-1300) neto + Cr PPN Masukan.
      kas    : Dr Kas/Bank (supplier kembalikan dana) / Cr Persediaan [+ Cr PPN Masukan].
      gr_ir  : PK-28 — Dr GR/IR(2-1150) sebesar nilai TANPA PPN / Cr Persediaan; PPN masukan tidak dibalik (barang
               belum ditagih → PPN masukannya belum pernah dicatat).
    `ap_basis` kosong → dihitung saat ini (pemanggil lama). Idempotent (source_type='purchase_return'); `ref.po_id`.
    PK-27 (IV-06) — `book_value` (nilai buku roll yang diretur): baris persediaan = nilai buku + baris selisih
    (`purchase_return_book_lines`); tanpa `book_value` = Cr persediaan nilai nota tanpa PPN (perilaku lama)."""
    rid = ret.get("id")
    if not rid or await _already_posted("purchase_return", rid):
        return None
    from services.retur_tanpa_harga import wajib_berharga
    wajib_berharga(ret)   # PP-07 — harga yang belum diisi bukan retur senilai nol yang jurnalnya dilewati diam-diam
    amount = round(float(amount or 0), 2)
    if amount < 0 or (amount <= EPS and not float(book_value or 0) and retur_belum_ditagih(ret) <= EPS):
        return None
    await seed_default_coa()
    ppn = round(float(ppn or 0), 2)
    basis = ap_basis if ap_basis in PURCHASE_RETURN_BASES else await purchase_return_basis(ret, outcome)
    net = nilai_barang_retur(ret, amount, ppn, basis)
    if basis == "kas":   # Kas & Bank 1 — akun kas refund dari pemanggil (`cash_ledger.akun_refund`)
        debit_acc = cash_account_code or await akun_kas(ret.get("entity_id", ""), "", "kas_besar")
        debit_amt = amount
        debit_desc = f"Refund tunai supplier — retur beli {label}"
    elif basis == "hutang":
        debit_acc, debit_amt = ACC_HUTANG, amount
        debit_desc = f"Retur beli {label} (Nota Debit)"
    else:
        debit_acc, debit_amt = ACC_GRIR, net
        debit_desc = f"Retur beli {label} (Nota Debit) — barang belum ditagih"
    belum = retur_belum_ditagih(ret) if basis != "gr_ir" else 0.0
    net = round(net + belum, 2)
    lines = [{"account_code": debit_acc, "debit": debit_amt, "credit": 0.0,
              "description": debit_desc},
             *([{"account_code": ACC_GRIR, "debit": belum, "credit": 0.0, "description": f"Retur beli {label}: bagian yang belum ditagih"}] if belum > EPS else []),
             {"account_code": ACC_PERSEDIAAN, "debit": 0.0, "credit": net,
              "description": f"Barang keluar retur beli {label}"}]
    if ppn > EPS and basis != "gr_ir":
        lines.append({"account_code": ACC_PPN_IN, "debit": 0.0, "credit": ppn,
                      "description": f"Reversal PPN Masukan {label}"})

    lines = await purchase_return_book_lines(ret, lines, net=net, book_value=book_value, label=label)   # PK-27
    lines = [ln for ln in lines if ln.get("debit") or ln.get("credit")]   # PP-12 — barang gratis: notanya Rp 0, nilai buku rollnya tetap keluar
    if not lines:
        return None
    return await _insert_entry(
        lines=lines, description=f"Retur beli {label}",
        date=ret.get("approved_at") or now_iso(), source_type="purchase_return",
        source_id=rid, entity_id=ret.get("entity_id", ""), created_by="system", source_label=label,
        ref={"po_id": ret["po_id"]} if ret.get("po_id") else None)


def landed_cost_lines(capitalization: Dict[str, Any], label: str = "", ppn: Any = 0) -> List[Dict[str, Any]]:
    """PK-26 (IV-01, K-05) — baris jurnal voucher biaya masuk dari potret `capitalization` (murni, belum dipetakan).

    Dr persediaan (`inventory_amount`) · Dr persediaan dalam proses makloon (`wip_amount`) · Dr porsi sudah keluar
    (`expensed_amount`: HPP bila `expensed_to="hpp"`, akun biaya masuk pembelian bila `varians`) / Cr hutang (jumlah
    ketiganya = `allocated_total`). Akun lewat kunci Pemetaan Akun per PT (P9); baris bernilai 0 tidak ditulis."""
    from services.landed_cost_service import (EXPENSE_ACCOUNT_KEY, TREATMENT_ACCOUNT_KEY, TREATMENT_PERSEDIAAN,
                                              TREATMENT_WIP)
    cap = capitalization or {}
    porsi = [(TREATMENT_ACCOUNT_KEY[TREATMENT_PERSEDIAAN], to_cents(cap.get("inventory_amount")),
              f"Kapitalisasi landed cost {label} ke persediaan"),
             (TREATMENT_ACCOUNT_KEY[TREATMENT_WIP], to_cents(cap.get("wip_amount")),
              f"Kapitalisasi landed cost {label} ke barang di makloon"),
             (EXPENSE_ACCOUNT_KEY.get(cap.get("expensed_to"), EXPENSE_ACCOUNT_KEY["hpp"]),
              to_cents(cap.get("expensed_amount")), f"Landed cost {label} untuk roll yang sudah keluar")]
    lines = [{"account_key": key, "debit": from_cents(sen), "credit": 0.0, "description": desc}
             for key, sen, desc in porsi if sen > 0]
    total = sum(sen for _, sen, _ in porsi if sen > 0)
    if total <= 0:
        return []
    ppn = to_cents(ppn)
    if ppn > 0:   # PP-12 (PG-531) — PPN faktur ekspedisi/impor bukan harga pokok barang
        lines.append({"account_key": "pembelian.ppn_masukan", "debit": from_cents(ppn), "credit": 0.0, "description": f"PPN Masukan {label}"})
    lines.append({"account_key": "pembelian.hutang", "debit": 0.0, "credit": from_cents(total + ppn),
                  "description": f"Hutang landed cost {label}"})
    return lines


async def post_landed_cost(voucher: Dict[str, Any], *, amount: float = 0.0,
                           label: str = "") -> Optional[Dict[str, Any]]:
    """Session #074 (LC-APPLY-GL) — jurnal voucher landed cost. Idempotent (source_type='landed_cost').

    PK-26 — voucher ber-`capitalization` (disetujui sejak PK-26): baris dari potret itu (`landed_cost_lines`); ulang
    posting memakai potret yang sama. Voucher lama tanpa `capitalization`: perilaku lama, Dr Persediaan(1-1300) /
    Cr Hutang(2-1100) sebesar `amount`. Konsisten dgn LC-PAY (bayar = Dr Hutang / Cr Kas)."""
    vid = voucher.get("id")
    label = label or voucher.get("voucher_number") or vid or ""
    if not vid or await _already_posted("landed_cost", vid):
        return None
    if voucher.get("capitalization"):
        lines = landed_cost_lines(voucher["capitalization"], label, voucher.get("ppn_amount"))
        if not lines:
            return None
    else:
        amount = round(float(amount or 0), 2)
        if amount <= EPS:
            return None
        lines = _balanced_pair(ACC_PERSEDIAAN, ACC_HUTANG, amount, f"Kapitalisasi landed cost {label}")
    await seed_default_coa()
    return await _insert_entry(
        lines=lines, description=f"Landed cost {label}", date=now_iso(),
        source_type="landed_cost", source_id=vid, entity_id=voucher.get("entity_id", ""),
        created_by="system", source_label=label)


async def balik_landed_cost(voucher: Dict[str, Any], turun: Dict[str, int], *, alasan: str, oleh: str, date: str) -> Optional[Dict[str, Any]]:
    """PP-41 (PG-199) — jurnal pembatalan biaya masuk. Hutang dan PPN-nya cermin jurnal asalnya; persediaan dan barang di makloon turun sebesar nilai
    roll yang benar-benar turun (`landed_cost_service.lepas_dari_roll`), dan sisanya (roll yang sudah terjual, terolah, atau menyusut) kembali ke beban
    yang sama dengan porsi terjualnya. Sekali per voucher."""
    from services.landed_cost_service import EXPENSE_ACCOUNT_KEY, TREATMENT_ACCOUNT_KEY, expensed_to_for
    vid, label = voucher["id"], voucher.get("voucher_number") or voucher["id"]
    rev_type = jenis_pembalik("landed_cost")
    if ada := await db.journal_entries.find_one({"source_type": rev_type, "source_id": vid, "status": {"$ne": "void"}}, {"_id": 0}):
        return ada
    asal = await db.journal_entries.find_one({"source_type": "landed_cost", "source_id": vid, "status": {"$ne": "void"}}, {"_id": 0})
    if not asal:
        return None
    hutang = [ln for ln in asal["lines"] if to_cents(ln.get("credit")) > 0]
    ppn = [ln for ln in asal["lines"] if to_cents(ln.get("debit")) > 0 and str(ln.get("description") or "").startswith("PPN Masukan")]
    lines = [{"account_code": ln["account_code"], "debit": from_cents(to_cents(ln.get("credit"))), "credit": from_cents(to_cents(ln.get("debit"))),
              "description": f"Batal: {ln.get('description') or label}"} for ln in [*hutang, *ppn]]
    sisa = sum(to_cents(x["debit"]) - to_cents(x["credit"]) for x in lines)
    for golongan, sen in turun.items():
        if sen > 0:
            lines.append({"account_key": TREATMENT_ACCOUNT_KEY[golongan], "debit": 0.0, "credit": from_cents(sen), "description": f"Harga pokok roll turun, {label} dibatalkan"})
            sisa -= sen
    if sisa:
        ke = (voucher.get("capitalization") or {}).get("expensed_to") or await expensed_to_for(voucher.get("entity_id") or "")
        lines.append({"account_key": EXPENSE_ACCOUNT_KEY.get(ke, EXPENSE_ACCOUNT_KEY["hpp"]), "debit": from_cents(max(-sisa, 0)), "credit": from_cents(max(sisa, 0)),
                      "description": f"Bagian {label} di roll yang sudah keluar"})
    rev = await _insert_entry(lines=lines, description=f"Pembatalan biaya masuk {label}: {alasan}"[:300], date=date, source_type=rev_type, source_id=vid,
                              entity_id=voucher.get("entity_id", ""), created_by=oleh, source_label=label)
    await _tandai_dibalik(asal["id"], rev, alasan, oleh)
    return rev


async def post_sales_return(ret: Dict[str, Any], *, return_net: float, return_ppn: float,
                            return_cogs: float, is_cash: bool = False,
                            settlement: str = "", cash_account_code: str = "",
                            credit_note_number: str = "", ar_part: float = 0.0) -> Optional[Dict[str, Any]]:
    """F3 — Credit Note (retur penjualan) → GL reversal. Idempotent (source_type='sales_return').
      Dr Pendapatan (net) + Dr PPN Keluaran (ppn) / Cr Piutang|Kas|Store-Credit (gross)
      Dr Persediaan (cogs)  / Cr HPP (cogs)   — barang balik ke stok

    R5.2 — `settlement` menentukan akun kredit sisi kewajiban/aset:
      cash          → 1-1100 Kas (refund tunai; R5.3 buat cash_transaction terpisah)
      store_credit  → 2-1450 Saldo Kredit Pelanggan (bukan pengurang piutang; jadi kewajiban)
      ar/nego/""    → 1-1200 Piutang (pengurang piutang) — default lama (kompatibel `is_cash`).
    """
    rid = ret.get("id")
    if not rid or await _already_posted("sales_return", rid):
        return None
    if (is_cash or (settlement or "").lower() == "cash") and not cash_account_code:
        # Kas & Bank 1 — akun kas refund dari pemanggil (`cash_ledger.akun_refund`); kosong = akun kas besar lama
        cash_account_code = await akun_kas(ret.get("entity_id", ""), "", "kas_besar")
    lines = sales_return_lines(return_net=return_net, return_ppn=return_ppn, return_cogs=return_cogs, is_cash=is_cash,
                               settlement=settlement, cash_account_code=cash_account_code, ar_part=ar_part,
                               label=credit_note_number or ret.get("number", rid))
    if not lines:
        return None
    label = credit_note_number or ret.get("number", rid)
    return await _insert_entry(
        lines=lines, description=f"Credit Note / Retur penjualan {label}",
        date=ret.get("approved_at") or now_iso(),
        source_type="sales_return", source_id=rid, entity_id=ret.get("entity_id", ""),
        created_by="system", source_label=label)


def sales_return_lines(*, return_net: float, return_ppn: float, return_cogs: float, is_cash: bool = False,
                       settlement: str = "", cash_account_code: str = "", ar_part: float = 0.0,
                       label: str = "") -> List[Dict[str, Any]]:
    """Baris jurnal Nota Kredit retur (belum dipetakan per PT) — dipakai posting & pratinjau keputusan (23 Okt)."""
    return_net = round(float(return_net or 0), 2)
    return_ppn = round(float(return_ppn or 0), 2)
    return_cogs = round(float(return_cogs or 0), 2)
    gross = round(return_net + return_ppn, 2)
    if gross <= EPS and return_cogs <= EPS:
        return []
    stype = (settlement or "").lower()
    lines: List[Dict[str, Any]] = []
    if gross > EPS:
        lines.append({"account_code": ACC_PENDAPATAN, "debit": return_net, "credit": 0.0,
                      "description": f"Retur penjualan {label}"})
        if return_ppn > EPS:
            lines.append({"account_code": ACC_PPN_OUT, "debit": return_ppn, "credit": 0.0,
                          "description": f"Reversal PPN Keluaran {label}"})
        if is_cash or stype == "cash":
            if not cash_account_code:   # Kas & Bank 1 — akun kas refund dari pemanggil (`cash_ledger.akun_refund`)
                raise ValueError("Akun kas refund tunai belum ditentukan.")
            credit_acc, credit_desc = cash_account_code, "Refund tunai"
        elif stype == "store_credit":
            credit_acc, credit_desc = ACC_STORE_CREDIT, "Saldo pelanggan"
        else:
            credit_acc, credit_desc = ACC_PIUTANG, "Pengurang piutang"
        ar_part = round(min(max(float(ar_part or 0), 0.0), gross), 2) if credit_acc != ACC_PIUTANG else 0.0
        if ar_part > 0:   # LN-091 — potong tagihan SO asal dulu, sisanya refund/saldo
            lines.append({"account_code": ACC_PIUTANG, "debit": 0.0, "credit": ar_part,
                          "description": f"Pengurang piutang {label}"})
        if round(gross - ar_part, 2) > 0:
            lines.append({"account_code": credit_acc, "debit": 0.0, "credit": round(gross - ar_part, 2),
                          "description": f"{credit_desc} {label}"})
    if return_cogs > EPS:
        lines += _balanced_pair(ACC_PERSEDIAAN, ACC_HPP, return_cogs, f"Barang retur masuk stok {label}")
    return lines


def sales_return_settlement_lines(*, net: float, ppn: float, cogs: float, credits: List[Any],
                                  label: str = "", cogs_transit: float = 0.0,
                                  transit_account: str = "") -> List[Dict[str, Any]]:
    """UAT 23 Okt — Nota Kredit penyelesaian retur PER ROLL: Dr Pendapatan (DPP) + Dr PPN Keluaran / beberapa sisi
    kredit sekaligus (potong tagihan SO asal 1-1200 · refund kas · saldo pelanggan 2-1450) + Dr Persediaan / Cr HPP
    untuk roll yang kembali ke stok. `credits` = [(kode akun, nominal, keterangan)].

    RQC (retur qc2, spec §7) — `cogs_transit` > 0: HPP balik roll yang BELUM di gudang KN → pasangan tambahan
    Dr `transit_account` (pemetaan `retur.persediaan_perjalanan`, dari pemanggil) / Cr HPP. Tanpa argumen = baris lama."""
    net, ppn, cogs = round(float(net or 0), 2), round(float(ppn or 0), 2), round(float(cogs or 0), 2)
    lines: List[Dict[str, Any]] = []
    if net > EPS:
        lines.append({"account_code": ACC_PENDAPATAN, "debit": net, "credit": 0.0, "description": f"Retur penjualan {label}"})
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_OUT, "debit": ppn, "credit": 0.0, "description": f"Reversal PPN Keluaran {label}"})
    for acc, amount, desc in credits:
        amount = round(float(amount or 0), 2)
        if amount > EPS:   # RQC-T6 — `acc` boleh baris akun `{"account_key": …}` (potongan ongkir, tanpa remap kode)
            lines.append({**(acc if isinstance(acc, dict) else {"account_code": acc}), "debit": 0.0, "credit": amount,
                          "description": f"{desc} {label}"})
    if cogs > EPS:
        lines += _balanced_pair(ACC_PERSEDIAAN, ACC_HPP, cogs, f"Barang retur masuk stok {label}")
    cogs_transit = round(float(cogs_transit or 0), 2)   # RQC — roll retur qc2 belum di gudang KN
    if cogs_transit > EPS:
        if not transit_account:
            raise ValueError("Akun persediaan retur dalam perjalanan belum ditentukan (pemetaan "
                             "retur.persediaan_perjalanan).")
        lines += _balanced_pair(transit_account, ACC_HPP, cogs_transit,
                                f"Barang retur dalam perjalanan (belum di gudang) {label}")
    return lines


async def post_sales_return_settlement(ret: Dict[str, Any], settlement_id: str, *, net: float, ppn: float, cogs: float,
                                       credits: List[Any], label: str, cogs_transit: float = 0.0,
                                       transit_account: str = "") -> Optional[Dict[str, Any]]:
    """Jurnal satu penyelesaian per roll. Idempoten per (sales_return, `<retur>:<penyelesaian>`) — bisa dibalik per
    penyelesaian lewat `reverse_document("sales_return", "<retur>:<penyelesaian>")`. RQC — `cogs_transit` /
    `transit_account`: lihat `sales_return_settlement_lines`."""
    sid = f"{ret['id']}:{settlement_id}"
    if await _already_posted("sales_return", sid):
        return await db.journal_entries.find_one({"source_type": "sales_return", "source_id": sid, "status": {"$ne": "void"}},
                                                 {"_id": 0})
    lines = sales_return_settlement_lines(net=net, ppn=ppn, cogs=cogs, credits=credits, label=label,
                                          cogs_transit=cogs_transit, transit_account=transit_account)
    if not lines:
        return None
    return await _insert_entry(
        lines=lines, description=f"Credit Note / Retur penjualan {label}", date=now_iso(),
        source_type="sales_return", source_id=sid, entity_id=ret.get("entity_id", ""),
        created_by="system", source_label=label,
        ref={"return_id": ret["id"], "return_number": ret.get("number", ""), "settlement_id": settlement_id})


# RQC (retur QC dua tahap, spec §7) ───────────────────────────────────────────────────────────────────────────────────
async def post_return_transit_landing(*, transit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Roll retur qc2 yang dinota-kredit SEBELUM tiba di gudang KN akhirnya masuk karantina retur: nilai transitnya
    pindah ke persediaan. Dr `persediaan.persediaan` / Cr `retur.persediaan_perjalanan` sebesar `transit.amount` (baris
    `account_key`). Idempoten per id transit (`source_type="return_transit_landing"`); nominal 0 → tanpa jurnal.
    Dipanggil HANYA di dalam `post_durable` (`return_qc2_stock.land_transit`)."""
    tid = transit.get("id") or ""
    amount = round(float(transit.get("amount") or 0), 2)
    if not tid or amount <= EPS or await _already_posted("return_transit_landing", tid):
        return None
    await seed_default_coa()
    label = f"{transit.get('return_number', '')} · roll {transit.get('roll_no', '')}"
    lines = [{"account_key": "persediaan.persediaan", "debit": amount, "credit": 0.0,
              "description": f"Barang retur tiba di gudang {label}"},
             {"account_key": "retur.persediaan_perjalanan", "debit": 0.0, "credit": amount,
              "description": f"Persediaan retur dalam perjalanan mendarat {label}"}]
    return await _insert_entry(
        lines=lines, description=f"Retur tiba di gudang (nilai sejak nota kredit) {label}", date=now_iso(),
        source_type="return_transit_landing", source_id=tid, entity_id=transit.get("entity_id", ""),
        created_by="system", source_label=label,
        ref={"return_id": transit.get("return_id", ""), "return_number": transit.get("return_number", ""),
             "settlement_id": transit.get("settlement_id", ""), "roll_id": transit.get("roll_id", "")})


# RQC-T5 (retur QC dua tahap, spec §5.5(5), §7) ───────────────────────────────────────────────────────────────────────
async def post_return_transit_loss(*, transit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Roll retur qc2 yang dinota-kredit tetapi tidak pernah tiba ditandai hilang: nilai transitnya dihapus ke beban.
    Dr `persediaan.penghapusan` / Cr `retur.persediaan_perjalanan` sebesar `transit.amount` (baris `account_key`).
    Idempoten per id transit (`source_type="return_transit_loss"`); nominal 0 → tanpa jurnal. Dipanggil HANYA di dalam
    `post_durable` (`return_qc2_transit.post_loss`)."""
    tid = transit.get("loss_source_id") or transit.get("id") or ""   # P2-C — hilang lagi sesudah dibatalkan: jurnalnya sendiri
    amount = round(float(transit.get("amount") or 0), 2)
    if not tid or amount <= EPS or await _already_posted("return_transit_loss", tid):
        return None
    await seed_default_coa()
    label = f"{transit.get('return_number', '')} · roll {transit.get('roll_no', '')}"
    lines = [{"account_key": "persediaan.penghapusan", "debit": amount, "credit": 0.0,
              "description": f"Barang retur hilang di perjalanan {label}"},
             {"account_key": "retur.persediaan_perjalanan", "debit": 0.0, "credit": amount,
              "description": f"Persediaan retur dalam perjalanan dihapus {label}"}]
    return await _insert_entry(
        lines=lines, description=f"Retur hilang di perjalanan (nilai sejak nota kredit dihapus) {label}",
        date=now_iso(), source_type="return_transit_loss", source_id=tid, entity_id=transit.get("entity_id", ""),
        created_by="system", source_label=label,
        ref={"return_id": transit.get("return_id", ""), "return_number": transit.get("return_number", ""),
             "settlement_id": transit.get("settlement_id", ""), "roll_id": transit.get("roll_id", "")})


# RQC-T6 (retur QC dua tahap, spec §5.5(4), §7) ───────────────────────────────────────────────────────────────────────
async def post_return_manifest_cost(*, manifest: Dict[str, Any], rev: int) -> Optional[Dict[str, Any]]:
    """Biaya satu kiriman retur ke Rancamalang (manifes `KRT-`), revisi `rev`: Dr `retur.ongkir_perusahaan` (+ Dr
    `retur.ongkir_ppn_masukan` bila ada PPN) / Cr akun bayar pilihan Finance (`cost.pay_account_code`, akun tetap) atau
    `retur.ongkir_pembayaran`. Bagian pelanggan dipotong di nota kredit (Cr `retur.ongkir_pendapatan`), bukan di sini.
    Idempoten per (`return_manifest`, `<kiriman>:<rev>`); ubah biaya = `reverse_document` revisi lama + revisi baru
    (`return_manifest_cost.set_cost`). Revisi bukan revisi biaya terkini di basis data → ditolak. Dipanggil HANYA di
    dalam `post_durable`."""
    mid, cost = manifest.get("id") or "", manifest.get("cost") or {}
    tersimpan = ((await db.return_manifests.find_one({"id": mid}, {"_id": 0, "cost.rev": 1}) or {}).get("cost")
                 or {}).get("rev")   # revisi TERKINI di basis data (salinan pemanggil bisa basi)
    if int(cost.get("rev") or 0) != int(rev) or int(tersimpan or 0) != int(rev):
        raise ValueError(f"Biaya kiriman {manifest.get('number', '')} sudah diubah (revisi {cost.get('rev')}); jurnal "
                         f"revisi {rev} tidak diterbitkan.")
    sid = f"{mid}:{int(rev)}"
    amount, vat = round(float(cost.get("amount") or 0), 2), round(float(cost.get("vat_amount") or 0), 2)
    if not mid or amount <= EPS or await _already_posted("return_manifest", sid):
        return None
    await seed_default_coa()
    eid, nomor = manifest.get("entity_id") or "", manifest.get("number", "")
    desc = f"Ongkir kiriman retur {nomor}"
    from services.kas_ongkir_retur import akun_jurnal
    code = str(akun_jurnal(cost.get("pay_kas") or {}, cost.get("pay_account_code") or "")).strip()   # PP-15 — akun kas rekening yang membayar
    pay = {"account_code": code, "fixed_account": True} if code else {"account_key": "retur.ongkir_pembayaran"}
    lines = [{"account_key": "retur.ongkir_perusahaan", "debit": amount, "credit": 0.0, "description": desc}]
    if vat > EPS:
        lines.append({"account_key": "retur.ongkir_ppn_masukan", "debit": vat, "credit": 0.0,
                      "description": f"PPN masukan {desc}"})
    lines.append({**pay, "debit": 0.0, "credit": round(amount + vat, 2), "description": f"Pembayaran {desc}"})
    ref = {"manifest_id": mid, "manifest_number": nomor, "rev": int(rev)}
    if await menyentuh_kas_lama(eid, [code or await account_for("retur.ongkir_pembayaran", eid or None)]):
        ref["kas_belum_tertaut"] = True   # Kas & Bank 1 (R7) — dibayar dari akun kas lama tanpa dokumen kas
    return await _insert_entry(
        lines=lines, description=f"Biaya kiriman retur ke Rancamalang {nomor} (revisi {int(rev)})", date=now_iso(),
        source_type="return_manifest", source_id=sid, entity_id=eid, created_by=cost.get("set_by") or "system",
        source_label=f"Kiriman retur {nomor}", ref=ref)


# RQC-T8 (retur QC dua tahap, spec §5.5(7), §7, P4) ───────────────────────────────────────────────────────────────────
async def post_return_qc_qty_adjust(*, fate: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Koreksi panjang hasil QC Rancamalang saat nasib roll retur qc2 diterapkan (`return_roll_fates`): selisih qty QC −
    qty dinilai × biaya satuan roll (biaya satuan tetap, P4). Kurang: Dr `persediaan.penghapusan` / Cr
    `persediaan.persediaan`; lebih: sebaliknya. Nominal = `fate.adjust_amount`, arah = tanda `fate.adjust_qty`.
    Idempoten per id nasib (`source_type="return_qc_qty_adjust"`); nominal 0 → tanpa jurnal. Dipanggil HANYA di dalam
    `post_durable` (`return_qc2_nasib.post_adjust`)."""
    fid = fate.get("id") or ""
    amount = round(float(fate.get("adjust_amount") or 0), 2)
    if not fid or amount <= EPS or await _already_posted("return_qc_qty_adjust", fid):
        return None
    await seed_default_coa()
    kurang = float(fate.get("adjust_qty") or 0) < 0
    label = f"{fate.get('return_number', '')} · roll {fate.get('roll_no', '')}"
    beban, stok = "persediaan.penghapusan", "persediaan.persediaan"
    dr, cr = (beban, stok) if kurang else (stok, beban)
    arah = "kurang" if kurang else "lebih"
    lines = [{"account_key": dr, "debit": amount, "credit": 0.0, "description": f"Panjang hasil QC {arah} {label}"},
             {"account_key": cr, "debit": 0.0, "credit": amount, "description": f"Koreksi panjang hasil QC {label}"}]
    return await _insert_entry(
        lines=lines, description=f"Koreksi panjang hasil QC retur ({arah} {abs(float(fate.get('adjust_qty') or 0)):g} "
                                 f"{fate.get('unit', '')}) {label}", date=now_iso(),
        source_type="return_qc_qty_adjust", source_id=fid, entity_id=fate.get("entity_id", ""), created_by="system",
        source_label=label, ref={"return_id": fate.get("return_id", ""), "return_number": fate.get("return_number", ""),
                                 "roll_id": fate.get("roll_id", "")})


async def post_amendment_credit_note(note: Dict[str, Any], *, ar_part: float,
                                     store_credit_part: float) -> Optional[Dict[str, Any]]:
    """L02 LN-022-T03 — Nota Kredit amandemen (harga/qty turun setelah terbit).
      Dr Pendapatan (net) + Dr PPN Keluaran (ppn) / Cr Piutang (ar_part) + Cr Saldo Kredit (sisa).
    G6-B — `ar_part` yang melebihi piutang terbuka pesanan (sudah ditutup uang muka) kembali ke Uang Muka Pelanggan.
    Idempotent (source_type='amendment_credit_note', source_id=note.id)."""
    nid = note.get("id")
    if not nid or await _already_posted("amendment_credit_note", nid):
        return None
    # PK-32 (FX-14) — nota dari mesin nota (`credit_note_service`) hanya membalik pendapatan yang SUDAH diakui
    # (`revenue_reversed_*`); nota lama tanpa field itu = seluruh nilainya (perilaku lama).
    if "revenue_reversed_net" in note:
        net, ppn = round(float(note.get("revenue_reversed_net") or 0), 2), round(float(note.get("revenue_reversed_ppn") or 0), 2)
    else:
        net, ppn = round(float(note.get("net_amount") or 0), 2), round(float(note.get("ppn_amount") or 0), 2)
    ar_part, sc_part = round(float(ar_part or 0), 2), round(float(store_credit_part or 0), 2)
    if net + ppn <= EPS:
        return None
    um_part = 0.0
    if note.get("source") == "amendment" and "revenue_reversed_net" in note and ar_part > EPS:
        um_part = round(max(0.0, ar_part - await order_ar_room(note.get("order_id") or "")), 2)
        ar_part = round(ar_part - um_part, 2)
    label = note.get("number", nid)
    lines = [{"account_code": ACC_PENDAPATAN, "debit": net, "credit": 0.0,
              "description": f"Koreksi penjualan {label}"}]
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_OUT, "debit": ppn, "credit": 0.0,
                      "description": f"Koreksi PPN Keluaran {label}"})
    if ar_part > EPS:
        lines.append({"account_code": ACC_PIUTANG, "debit": 0.0, "credit": ar_part,
                      "description": f"Pengurang piutang {label}"})
    if um_part > EPS:
        lines.append({"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": 0.0, "credit": um_part,
                      "description": f"Kembali ke uang muka pesanan {label}"})
    if sc_part > EPS:
        lines.append({"account_code": ACC_STORE_CREDIT, "debit": 0.0, "credit": sc_part,
                      "description": f"Saldo pelanggan {label}"})
    return await _insert_entry(
        lines=lines, description=f"Nota Kredit amandemen {label}", date=note.get("created_at") or now_iso(),
        source_type="amendment_credit_note", source_id=nid, entity_id=note.get("entity_id", ""),
        created_by="system", source_label=label,
        ref={"order_id": note.get("order_id"), "order_number": note.get("order_number")})



async def post_amendment_debit_note(note: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PK-32 (FX-15, K-14) — Nota Debit amandemen (harga/qty naik setelah terbit) yang sudah menjadi tagihan tambahan:
      Dr 1-1200 Piutang (`revenue_added_net + revenue_added_ppn`) / Cr 4-1000 Pendapatan (`revenue_added_net`)
      / Cr 2-1200 PPN Keluaran (`revenue_added_ppn`).
    Hanya bagian yang barangnya sudah terkirim (`credit_note_service.recognition_split`); sisanya diakui surat jalan
    berikutnya lewat nilai efektif. Nol → tanpa jurnal. Idempotent (source_type='amendment_debit_note', source_id=note.id,
    ref.order_id)."""
    nid = note.get("id")
    if not nid or await _already_posted("amendment_debit_note", nid):
        return None
    net = round(float(note.get("revenue_added_net") or 0), 2)
    ppn = round(float(note.get("revenue_added_ppn") or 0), 2)
    if net + ppn <= EPS:
        return None
    label = note.get("number", nid)
    lines = [{"account_code": ACC_PIUTANG, "debit": round(net + ppn, 2), "credit": 0.0,
              "description": f"Tagihan tambahan {label}"}]
    ongkir = note.get("source") == "ongkir_kirim"   # G4-A — jasa kirim: akun penggantian ongkir, bukan penjualan barang
    if net > EPS:
        lines.append({**({"account_key": "retur.ongkir_pendapatan"} if ongkir else {"account_code": ACC_PENDAPATAN}), "debit": 0.0, "credit": net,
                      "description": f"{'Ongkos kirim' if ongkir else 'Koreksi penjualan'} {label}"})
    if ppn > EPS:
        lines.append({"account_code": ACC_PPN_OUT, "debit": 0.0, "credit": ppn,
                      "description": f"{'PPN ongkos kirim' if ongkir else 'Koreksi PPN Keluaran'} {label}"})
    return await _insert_entry(
        lines=lines, description=f"{'Ongkos kirim ditagih' if ongkir else 'Nota Debit amandemen'} {label}",
        date=note.get("issued_at") or note.get("created_at")
        or now_iso(), source_type="amendment_debit_note", source_id=nid, entity_id=note.get("entity_id", ""),
        created_by="system", source_label=label,
        ref={"order_id": note.get("order_id"), "order_number": note.get("order_number"), **({"jenis": "ongkir"} if ongkir else {})})


def _baris_pelanggan(lines: List[Dict[str, Any]], customer_id: str) -> List[Dict[str, Any]]:
    """G6-D — pelanggan pemanggil di SETIAP baris (`_cap_pihak` hanya mempertahankannya di baris akun pihak berjenis
    pelanggan; akun lain dibuang). Tanpa `customer_id` → baris apa adanya (pemeta dokumen)."""
    if not customer_id:
        return lines
    return [{**ln, "party_type": "pelanggan", "party_id": customer_id} for ln in lines]


async def post_store_credit_redemption(*, redemption_id: str, entity_id: str, amount: float,
                                        customer_label: str = "", date: str = "",
                                        advance: float = 0.0, customer_id: str = "") -> Optional[Dict[str, Any]]:
    """R5.2 — Redeem store credit sebagai pembayaran piutang.
      Dr 2-1450 Saldo Kredit Pelanggan / Cr 1-1200 Piutang (sebesar yang dialokasikan).
    KEB-PDPT (temuan gate INV-BAL-02, 18 Nov) — bagian yang dialokasikan ke pesanan yang pendapatannya BELUM lahir
    (`advance`, baris bayarnya ditandai `gl_bucket=advance`) adalah uang muka: Cr 2-1400, bukan Cr 1-1200; direklas ke
    piutang saat surat jalan (`post_advance_reclass`) — sama dengan kwitansi kas (`_receipt_lines`).
    Idempotent (source_type='store_credit_redeem', source_id=redemption_id)."""
    amount = round(float(amount or 0), 2)
    if not redemption_id or amount <= EPS or await _already_posted("store_credit_redeem", redemption_id):
        return None
    lbl = customer_label or redemption_id
    advance = round(min(max(float(advance or 0), 0.0), amount), 2)
    to_ar = round(amount - advance, 2)
    lines = [{"account_code": ACC_STORE_CREDIT, "debit": amount, "credit": 0.0,
              "description": f"Pemakaian saldo pelanggan {lbl}"}]
    if to_ar > 0:
        lines.append({"account_code": ACC_PIUTANG, "debit": 0.0, "credit": to_ar,
                      "description": f"Pelunasan piutang via saldo pelanggan {lbl}"})
    if advance > 0:
        lines.append({"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": 0.0, "credit": advance,
                      "description": f"Uang muka pesanan belum dikirim via saldo pelanggan {lbl}"})
    # G6-D T3 — jurnal ini terbit SEBELUM dokumen penebusannya disimpan: pelanggan dari pemanggil. Putaran 1 (tinjauan
    # T3 U3) — di BARIS (`party_src="pemanggil"`), bukan hanya `ref.customer_id` (yang dibaca pemeta dokumen).
    lines = _baris_pelanggan(lines, customer_id)
    return await _insert_entry(
        lines=lines, description=f"Pemakaian saldo pelanggan {lbl}",
        date=date or now_iso(), source_type="store_credit_redeem",
        source_id=redemption_id, entity_id=entity_id or "", created_by="system", source_label=lbl,
        ref={"customer_id": customer_id} if customer_id else None)


def baris_penyesuaian_saldo_kredit(amt: float, lbl: str) -> List[Dict[str, Any]]:
    """Baris jurnal penyesuaian saldo kredit: tambah → Dr 5-9500 / Cr 2-1450; kurangi → Dr 2-1450 / Cr 4-9000. Dipakai
    jurnalnya dan pemeriksaan sebelum menulis (`store_credit_service.adjust`)."""
    if amt > 0:
        return [
            {"account_code": ACC_WRITEOFF, "debit": amt, "credit": 0.0,
             "description": f"Penambahan saldo pelanggan {lbl}"},
            {"account_code": ACC_STORE_CREDIT, "debit": 0.0, "credit": amt,
             "description": f"Saldo pelanggan bertambah {lbl}"},
        ]
    return [
        {"account_code": ACC_STORE_CREDIT, "debit": -amt, "credit": 0.0,
         "description": f"Saldo pelanggan hangus/berkurang {lbl}"},
        {"account_code": ACC_PENDAPATAN_LAIN, "debit": 0.0, "credit": -amt,
         "description": f"Pendapatan saldo pelanggan hangus {lbl}"},
    ]


async def post_store_credit_adjust(*, adjust_id: str, entity_id: str, amount_signed: float,
                                    customer_label: str = "", date: str = "",
                                    customer_id: str = "") -> Optional[Dict[str, Any]]:
    """R5.2 — Penyesuaian manual saldo store credit (admin).
      amount_signed > 0 (tambah saldo)  → Cr 2-1450 / Dr 5-9500 (beban)
      amount_signed < 0 (kurangi saldo) → Dr 2-1450 / Cr 4-9000 (pendapatan lain, hangus)
    Idempotent (source_type='store_credit_adjust', source_id=adjust_id)."""
    amt = round(float(amount_signed or 0), 2)
    if not adjust_id or abs(amt) <= EPS or await _already_posted("store_credit_adjust", adjust_id):
        return None
    lbl = customer_label or adjust_id
    lines = baris_penyesuaian_saldo_kredit(amt, lbl)
    # G6-D T3 — penyesuaian tidak punya dokumen selain baris buku saldo kredit (ditulis sesudah jurnal): pelanggan dari
    # pemanggil, di baris (putaran 1) + `ref.customer_id`.
    lines = _baris_pelanggan(lines, customer_id)
    return await _insert_entry(
        lines=lines, description=f"Penyesuaian saldo pelanggan {lbl}",
        date=date or now_iso(), source_type="store_credit_adjust",
        source_id=adjust_id, entity_id=entity_id or "", created_by="system", source_label=lbl,
        ref={"customer_id": customer_id} if customer_id else None)


def _cash_out_contra(txn: Dict[str, Any], akun_um: str = "", akun_hutang: str = "") -> str:
    """Lawan akun kas KELUAR menurut `ref_type` / kategori / akun eksplisit. Murni (dipakai juga `preflight_cash`).

    Kas & Bank 4 (C8) — `ref_type="ap_advance"` memakai `akun_um`: hasil pembantu `akun_uang_muka_pemasok` untuk PT buku
    jurnal, diisi `_lawan_kas_keluar` (jurnal kas & PERIKSA). Tanpa akun itu → `ValueError`: pemanggil sinkron
    (`cash_contra_account`) hanya untuk kas manual."""
    ref_type = txn.get("ref_type") or ""
    if ref_type == "ar_refund":
        # FASE G-3 — pengembalian KELEBIHAN bayar pelanggan: uang itu tercatat sebagai
        # kewajiban (2-1400 Uang Muka Pelanggan) saat diterima, jadi saat dikembalikan
        # kewajibannya yang berkurang — bukan beban baru.
        contra = ACC_UANG_MUKA_PELANGGAN
    elif ref_type == "vendor_bill":
        # G4-C (VB-2) — akun hutang dari potret dokumen (`akun_hutang_rujukan`, diisi `_lawan_kas_keluar`).
        if not akun_hutang:
            raise ValueError("Akun hutang kas pembayaran tagihan belum ditentukan (pakai _lawan_kas_keluar).")
        contra = akun_hutang
    elif ref_type == "contra_bon":
        # FASE G-7 — satu kas keluar melunasi BANYAK faktur supplier dalam satu siklus
        # tukar faktur. Lawan akunnya tetap akun hutang dokumennya: yang berubah hanya caranya
        # (borongan, bukan per faktur), bukan sifat kewajibannya. G4-C — potret `ap_ledger` kontrabon.
        if not akun_hutang:
            raise ValueError("Akun hutang kas pembayaran kontrabon belum ditentukan (pakai _lawan_kas_keluar).")
        contra = akun_hutang
    elif ref_type in ("ap_advance", "supplier_prepayment"):
        # FASE G-3 — kelebihan bayar ke supplier menjadi UANG MUKA (aset), bukan beban. Kas & Bank 4 — akunnya dari
        # pembantu `akun_uang_muka_pemasok` (1-1400 sampai PT memindah saldo uang muka pemasoknya). G5-B — juga kas
        # bayar Uang Muka Pemasok (UMP); akun per jenis hutang potret dokumennya (`akun_uang_muka_vendor`: usaha →
        # uang muka pemasok, biaya → 1-1420).
        if not akun_um:
            raise ValueError("Akun uang muka pemasok kas ap_advance belum ditentukan (pakai _lawan_kas_keluar).")
        contra = akun_um
    elif ref_type == "landed_cost":
        contra = ACC_HUTANG   # S#074 (LC-PAY): lunasi Hutang landed-cost (dikapitalisasi ke Persediaan), bukan Beban Angkut (double-count)
    elif ref_type == "reimburse_payable":
        contra = ACC_HUTANG_REIMBURSE  # CX-05 — bayar kelebihan LPJ: Dr 2-1650 / Cr Kas
    elif ref_type == "cash_advance":
        contra = ACC_UANG_MUKA  # Sukacita: pencairan PD → Dr Uang Muka / Cr Kas (beban diakui saat settlement)
    elif kategori_prive(txn.get("category")):
        # G1-A (FIX-14) — Prive: akun dari pemetaan `ekuitas.prive` (async, `_lawan_kas_keluar`) atau potret di kas
        # (`contra_account_code`). Pemanggil sinkron (anggaran, kategori ditutup) mendapat "" = bukan akun beban.
        contra = ""
    else:
        contra = ACC_BEBAN_OPS
        cat = (txn.get("category") or "").lower()
        for kw, acc in CASH_OUT_KEYWORDS:
            if kw in cat:
                contra = acc
                break
    # FASE G-8 — lawan akun EKSPLISIT (biaya administrasi bank dari layar rekonsiliasi,
    # kodenya diatur di Pusat Pengaturan) menang atas dugaan berbasis kata kunci.
    return (txn.get("contra_account_code") or "").strip() or contra


async def _lawan_kas_keluar(txn: Dict[str, Any], entity_id: str) -> str:
    """Lawan akun kas KELUAR untuk jurnal dan PERIKSA kas (`_cash_out_contra`). Kas & Bank 4 (C8) — kelebihan bayar ke
    pemasok (`ap_advance`) memakai pembantu `akun_uang_muka_pemasok` PT buku jurnal `entity_id`."""
    rt = txn.get("ref_type") or ""
    # G5-B (VB-4) — akun uang muka per jenis hutang potret dokumen rujukan (tagihan yang dilebihbayar / dokumen UMP).
    um = (await akun_uang_muka_vendor(entity_id, await ledger_uang_muka_rujukan(rt, txn.get("ref_id") or ""))
          if rt in ("ap_advance", "supplier_prepayment") else "")
    # G4-C (VB-2) — bayar tagihan / kontrabon: akun hutang potret dokumen yang dibayar (usaha 2-1100 / biaya 2-1120).
    hut = await akun_hutang_rujukan(rt, txn.get("ref_id") or "") if rt in _DOKUMEN_HUTANG else ""
    lawan = _cash_out_contra(txn, um, hut)
    if not lawan and kategori_prive(txn.get("category")):
        # G1-A (FIX-14) — kas Prive tanpa potret akun (kas lama / ulang): pemetaan PT buku jurnal; kosong → ditolak (H4).
        lawan = await account_for(KUNCI_PRIVE, entity_id or None)
        if not lawan:
            raise JournalValidationError("Akun Prive belum ditetapkan di Pemetaan Akun PT ini.")
    return lawan


def cash_contra_account(txn: Dict[str, Any]) -> str:
    """PK-39 — lawan akun kas KELUAR yang akan dijurnal `_post_cash_transaction` (publik: pemeriksaan anggaran kas keluar
    membaca akun yang sama dengan jurnalnya). Logikanya tetap satu: `_cash_out_contra`. Hanya untuk kas manual (anggaran,
    kategori kas manual); kas uang muka pemasok `ap_advance` hanya lewat `_lawan_kas_keluar` (Kas & Bank 4)."""
    return _cash_out_contra(txn)


async def preflight_cash(txn: Dict[str, Any]) -> None:
    """PK-05 — periksa jurnal kas KELUAR yang akan terbit (akun, periode) tanpa menulis apa pun.

    Baris = baris `_post_cash_transaction` cabang keluar; tanggal `txn_date`; entitas = pemilik (owner) kas.
    Melempar `JournalValidationError` / `ClosedPeriodError`."""
    amount = round(float(txn.get("amount", 0) or 0), 2)
    if amount <= EPS or txn.get("direction") != "out":
        return
    ent = txn.get("owner_entity_id") or txn.get("entity_id") or ""
    lawan = await _lawan_kas_keluar(txn, ent)
    await preflight_entry(lines=_balanced_pair(lawan, await _cash_account(txn, ent), amount, "preflight"),
                          entity_id=ent, date=txn.get("txn_date") or now_iso(), source_type="cash_transaction")


async def _receipt_lines(r: Dict[str, Any], *, debit_acc: str, amount: float, number: str,
                         desc: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Baris jurnal uang baru kwitansi `r` dengan sisi debit `debit_acc` (kas/bank kwitansi biasa, atau piutang titipan
    karyawan untuk titipan tunai sales PM-T4). → (baris, pesanan yang uang mukanya perlu direklas sesudah jurnal).

    KN-076-AR-GL-DRIFT (bagian deposit): jangan meng-Cr Piutang untuk SELURUH uang bila ada kelebihan bayar / pemakaian
    deposit. Split: Dr `debit_acc` = amount (uang baru) ; Dr Uang Muka = used_deposit ; Cr Piutang = applied_total ;
    Cr Uang Muka = unapplied (applied + unapplied == amount + used_deposit → seimbang). KEB-PDPT — alokasi ke pesanan
    yang pendapatannya BELUM lahir (belum dikirim) adalah uang muka → Cr 2-1400, bukan Cr Piutang (pembayarannya
    ditandai `gl_bucket=advance`)."""
    adv_orders: List[str] = []
    applied = round(float(r.get("applied_total", amount) or 0), 2)
    used_dep = round(float(r.get("used_deposit", 0) or 0), 2)
    unapplied = round(float(r.get("unapplied_amount", 0) or 0), 2)
    advance = 0.0
    for al in (r.get("allocations") or []):
        oid, amt_al = al.get("order_id"), round(float(al.get("applied") or 0), 2)
        if not oid or amt_al <= EPS:
            continue
        # Pesanan terkirim SEBAGIAN: piutang yang lahir bisa lebih kecil dari
        # yang dibayar → kelebihannya uang muka (direklas pro-rata saat dikirim).
        room = await order_ar_room(oid, exclude_receipt_id=r.get("id", ""))
        if amt_al > room + EPS:
            advance = round(advance + amt_al, 2)
            adv_orders.append(oid)
            await tag_advance_payment(oid, r.get("id", ""))
    applied = round(applied - advance, 2)
    lines = [{"account_code": debit_acc, "debit": amount, "credit": 0.0,
              "description": f"{number} · {desc}"}]
    if used_dep > EPS:
        lines.append({"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": used_dep,
                      "credit": 0.0, "description": f"{number} · pakai deposit"})
    if applied > EPS:
        lines.append({"account_code": ACC_PIUTANG, "debit": 0.0, "credit": applied,
                      "description": f"{number} · pelunasan AR"})
    if advance > EPS:
        lines.append({"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": 0.0,
                      "credit": advance,
                      "description": f"{number} · uang muka pesanan belum dikirim"})
    if unapplied > EPS:
        lines.append({"account_code": ACC_UANG_MUKA_PELANGGAN, "debit": 0.0,
                      "credit": unapplied, "description": f"{number} · titipan/deposit"})
    return lines, adv_orders


async def post_cash_holding(holding: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """PM-T4 — jurnal titipan tunai sales (kwitansi tunai yang uangnya masih di tangan pencatatnya): Dr Piutang titipan
    karyawan (`kas_bank.piutang_karyawan`) sebesar uang baru kwitansi / Cr sisi kredit yang SAMA dengan jurnal kas
    kwitansi biasa (`_receipt_lines`: piutang untuk bagian yang sudah diakui, uang muka pelanggan untuk sisanya).
    Sumber `cash_holding` + id titipan; idempoten (jurnal tidak-batal yang sudah ada → None). Dipanggil lewat pintu
    tahan-gagal `post_durable` (`services/cash_holding_service.py`, panel Posting Gagal jenis `cash_holding`)."""
    hid = holding.get("id") or ""
    amount = round(float(holding.get("amount") or 0), 2)
    if not hid or amount <= EPS or holding.get("status") == "batal" or await _already_posted("cash_holding", hid):
        return None
    r = await db.ar_receipts.find_one({"id": holding.get("receipt_id") or "__none__"}, {"_id": 0})
    if not r:
        raise ValueError(f"Kwitansi titipan {holding.get('receipt_number') or ''} tidak ditemukan.")
    number = holding.get("number") or hid
    desc = f"Titipan tunai {holding.get('holder_name') or ''} · {r.get('number', '')} — {r.get('customer_name', '')}"
    lines, adv_orders = await _receipt_lines(r, debit_acc=ACC_PIUTANG_KARYAWAN, amount=amount, number=number,
                                             desc=desc)
    je = await _insert_entry(
        lines=lines, description=f"Titipan tunai sales · {desc}", date=holding.get("received_at") or now_iso(),
        source_type="cash_holding", source_id=hid, entity_id=r.get("entity_id") or holding.get("entity_id") or "",
        created_by=created_by, source_label=number, ref={"receipt_id": r.get("id", "")})
    for oid in adv_orders:
        fresh = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if fresh:
            await post_advance_reclass(fresh)
    return je


async def reverse_cash_holding(holding_id: str, *, label: str = "",
                               created_by: str = "system") -> Optional[Dict[str, Any]]:
    """PM-T4 — pembalik jurnal titipan tunai (kwitansi titipan dibatalkan sebelum disetor) lewat satu jalur pembalik
    (PK-10, `02` P7): sumber `cash_holding_reversal` + id titipan; jurnal asal ditandai. Idempoten: pembalik yang sudah
    ada dikembalikan."""
    if not holding_id:
        return None
    orig = await db.journal_entries.find_one(
        {"source_type": "cash_holding", "source_id": holding_id, "status": {"$ne": "void"}}, {"_id": 0})
    if not orig:
        return None
    return await _reverse_once(
        orig, source_type="cash_holding_reversal", source_id=holding_id, date=now_iso(),
        description=f"Pembalik titipan tunai · {label or orig.get('source_label', '')}", created_by=created_by,
        source_label=orig.get("source_label", ""), line_prefix="Pembalik", reason=label)


def _lawan_kas_masuk(txn: Dict[str, Any]) -> str:
    """Lawan akun kas MASUK selain kwitansi: kata kunci kategori (`CASH_IN_KEYWORDS`), bawaan akun penampung (tidak
    menggelembungkan pendapatan). FASE G-8 — lawan akun EKSPLISIT menang (bunga/jasa giro dari layar rekonsiliasi)."""
    contra = ACC_SUSPENSE
    cat = (txn.get("category") or "").lower()
    for kw, acc in CASH_IN_KEYWORDS:
        if kw in cat:
            contra = acc
            break
    return (txn.get("contra_account_code") or "").strip() or contra


PESAN_TANPA_PIHAK_KAS = ("Kas tidak dicatat: baris akun {kode} ({akun}) jurnalnya belum punya {jenis} — {jenis} tidak "
                         "ditemukan dari dokumen kas ini. Pengaturan PT ini menolak jurnal tanpa pihak; lengkapi "
                         "dokumennya lalu ulangi.")


async def periksa_pihak_kas(txn: Dict[str, Any]) -> None:
    """G6-D putaran 1 (tinjauan T3 I2) — PERIKSA pihak SEBELUM kas tersimpan (`cash_ledger.create_cash`): PT yang memilih
    `gl.pihak_wajib_akun_kontrol` = tolak dan jurnal kas yang akan terbit punya baris akun pihak wajib tanpa pihak →
    `JournalValidationError` (pembuat kas → `CashRejected`, tidak ada tulisan; pemanggil yang sudah mengurangi buku
    pembantu — cairkan saldo kredit lewat kasus — mengembalikannya). Baris = baris `_post_cash_transaction` (kas keluar:
    `_lawan_kas_keluar`; kas masuk selain kwitansi: `_lawan_kas_masuk`); kwitansi & kas berjurnal induk dilewati
    (pihaknya dari kwitansi / dokumen induk). Galat akun/rekening dibiarkan ke jalur jurnal biasa."""
    ent = txn.get("owner_entity_id") or txn.get("entity_id") or ""
    if not ent or txn.get("gl_posted") is True or (txn.get("direction") == "in" and txn.get("ref_type") == "ar_receipt"):
        return
    from services.config_resolver import value_of
    if await value_of(K_PIHAK_WAJIB, {"entity_id": ent}) != "tolak":
        return
    amount = round(float(txn.get("amount") or 0), 2)
    try:
        kas = await _cash_account(txn, ent)
        lines = (_balanced_pair(await _lawan_kas_keluar(txn, ent), kas, amount, "periksa pihak")
                 if txn.get("direction") == "out" else _balanced_pair(kas, _lawan_kas_masuk(txn), amount, "periksa pihak"))
    except Exception:  # noqa: BLE001 — bukan urusan pihak: jalur jurnal biasa yang melaporkannya
        return
    sid = str(txn.get("id") or "__periksa_kas__")
    await _cap_pihak(lines, source_type="cash_transaction", source_id=sid, ref=None, entity_id=ent,
                     cache={("cash_transactions", sid): {**txn, "id": sid}}, pesan=PESAN_TANPA_PIHAK_KAS)


async def _post_cash_transaction(txn: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Mutasi kas: Dr/Cr Kas/Bank vs lawan akun berdasar ref_type / kategori.

    PK-20 — PRIBADI: pemanggil luar memakai `post_cash_durable` (penanda gagal di dokumen kas) yang dipanggil hanya oleh
    pembuat kas `services/cash_ledger.py` (`create_cash` / `ensure_posted`) dan jalur ulang panel Posting Gagal;
    di sini dipakai pintu itu dan isi ulang jurnal (`backfill_journals`). Penjaga INV-CASH-01."""
    if txn.get("status") == "void":
        return None
    # F-04 (audit 2026-09-02) — kas ber-`gl_posted:true` sudah dijurnal oleh dokumen
    # induknya (CN/nota debit/pinjaman antar-PT/aset). Jangan dijurnal ulang.
    if txn.get("gl_posted") is True:
        return None
    tid = txn.get("id")
    if not tid or await _already_posted("cash_transaction", tid):
        return None
    amount = round(float(txn.get("amount", 0) or 0), 2)
    if amount <= EPS:
        return None
    ref_type = txn.get("ref_type") or ""
    direction = txn.get("direction")
    desc = txn.get("description") or txn.get("category") or "Transaksi kas"
    number = txn.get("number", tid)

    # KN-076-AR-GL-DRIFT (P2, INV-AR-01): entitas buku JE + split deposit.
    # AR receipt via kas_besar mem-set cash entity="all"; jika seluruh JE (termasuk Cr Piutang)
    # dibukukan di "all", saldo Piutang 1-1200 per-PT DRIFT. Bukukan JE penerimaan AR di entitas
    # PEMILIK piutang (= entitas receipt/order). Kas gabungan tetap ter-net di konsolidasi.
    je_entity = txn.get("entity_id", "")
    ar_receipt_doc = None
    adv_orders: List[str] = []
    if ref_type == "ar_receipt":
        ar_receipt_doc = await db.ar_receipts.find_one({"id": txn.get("ref_id")}, {"_id": 0})
        if ar_receipt_doc and ar_receipt_doc.get("entity_id") and ar_receipt_doc["entity_id"] != "all":
            je_entity = ar_receipt_doc["entity_id"]
    # FASE G-3 — pengembalian dana / pembayaran supplier lewat kas gabungan tetap harus
    # dibukukan di buku entitas PEMILIK kewajiban (pola KN-076-AR-GL-DRIFT).
    if txn.get("owner_entity_id"):
        je_entity = txn["owner_entity_id"]
    cash_acc = await _cash_account(txn, je_entity)   # Kas & Bank 1 — akun kas menurut PT buku jurnal & rekening

    if direction == "in":
        if ref_type == "ar_receipt":
            # KN-076-AR-GL-DRIFT (bagian deposit) — sisi kredit dihitung `_receipt_lines` (dipakai juga jurnal titipan
            # tunai sales PM-T4, `post_cash_holding`, supaya kedua jurnal mengkredit akun yang sama).
            r = ar_receipt_doc
            if r is None:
                lines = _balanced_pair(cash_acc, ACC_PIUTANG, amount, f"{number} · {desc}")
            else:
                lines, adv_orders = await _receipt_lines(r, debit_acc=cash_acc, amount=amount, number=number,
                                                         desc=desc)
        else:
            lines = _balanced_pair(cash_acc, _lawan_kas_masuk(txn), amount, f"{number} · {desc}")
    else:  # out
        lines = _balanced_pair(await _lawan_kas_keluar(txn, je_entity), cash_acc, amount, f"{number} · {desc}")

    je = await _insert_entry(
        lines=lines, description=f"Kas {({'in': 'masuk', 'out': 'keluar'}).get(direction, direction)} · {desc}", date=txn.get("txn_date") or now_iso(),
        source_type="cash_transaction", source_id=tid, entity_id=je_entity,
        created_by=txn.get("created_by", "system"), source_label=number)
    # Uang muka untuk pesanan yang SUDAH sebagian berpendapatan: reklas porsi yang lahir
    # ke Piutang sekarang (bukan menunggu surat jalan berikutnya).
    for oid in adv_orders:
        fresh = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if fresh:
            await post_advance_reclass(fresh)
    return je


async def _sudah_berjurnal(source_type: str, ids: Iterable[str]) -> Set[str]:
    """Id yang sudah punya jurnal hidup berjenis ini (satu kueri per kelompok, lewat indeks sumber jurnal)."""
    unik = [i for i in ids if i]
    if not unik:
        return set()
    return {j["source_id"] async for j in db.journal_entries.find(
        {"source_type": source_type, "source_id": {"$in": unik}, "status": {"$ne": "void"}}, {"_id": 0, "source_id": 1})}


#: Dokumen di Posting Gagal yang dicoba lagi tiap aplikasi menyala, per jenis (yang paling lama tidak dicoba didahulukan).
#: Batas teknis supaya aplikasi tetap cepat menyala; sisanya giliran berikutnya, tombol Sinkron, atau Ulang di Posting Gagal.
ULANG_GAGAL = 50


async def backfill_journals(entity_id: Optional[str] = None, *, sejak: str = "",
                            tanpa_surat_jalan: bool = True) -> Dict[str, Any]:
    """Posting otomatis (idempotent) seluruh SSOT yang belum berjurnal.

    Urutan: surat jalan & pesanan (pendapatan, HPP), mutasi kas, reklas uang muka, tagihan pemasok.
    Aman diulang — yang sudah posted dilewati.

    F-02 (audit 2026-09-02): satu dokumen yang jatuh ke periode TERTUTUP tidak boleh
    menghentikan loop (apalagi mematikan startup). Dokumen itu dikumpulkan ke
    `skipped_closed` dan dilaporkan; kegagalan lain dicatat ke `errors`.
    Dokumen kas, tagihan pemasok, dan surat jalan yang gagal atau bulannya terkunci juga ditandai `gl_status: failed`, jadi
    tampil di Posting Gagal dan ikut dicoba lagi di isi ulang berikutnya walau lebih tua dari `sejak`. Yang tidak punya
    tempat di panel itu disebut di `tanpa_tempat`: pemanggilnya tidak boleh memajukan `sejak`.

    G5-D — dulu 20.000 dokumen pertama diperiksa satu per satu (±6 kueri per pesanan) dan sisanya tidak pernah dilihat.
    Kini semua dokumen dibaca per kelompok dan hanya yang belum berjurnal yang diproses.
    * `sejak` (waktu ISO) — hanya dokumen yang DIBUAT sejak itu (dipakai saat aplikasi menyala).
    * `tanpa_surat_jalan=False` — pesanan yang tidak punya surat jalan tidak dijurnal. Pesanan aplikasi selalu dijurnal
      lewat surat jalannya; yang tidak punya adalah riwayat bawaan dari luar, dan nilainya sudah ada di saldo awal.
    * Pesanan bertanda `riwayat_impor: true` tidak pernah dijurnal di sini, dari pintu mana pun.
    """
    import logging
    log = logging.getLogger("gl.backfill")
    from services.muat_data import per_kelompok
    await seed_default_coa()
    posted_so = posted_cash = 0
    posted_cogs = 0
    posted_ulang = 0
    skipped_closed: List[Dict[str, str]] = []
    errors: List[Dict[str, str]] = []
    tanpa_tempat: List[str] = []
    ent_q: Dict[str, Any] = {"entity_id": entity_id} if entity_id else {}
    baru_q: Dict[str, Any] = {"created_at": {"$gte": sejak}} if sejak else {}
    pesanan_q: Dict[str, Any] = {**ent_q, "riwayat_impor": {"$ne": True}}

    async def _guarded(kind: str, doc_id: str, coro, koleksi: str = "", tanda_id: str = "", asal: str = ""):
        """Satu pencatatan; gagal → dokumen `koleksi`/`tanda_id` tampil di Posting Gagal. Yang masih `pending` dibiarkan:
        langkah sesudah kirimnya belum jalan dan sudah punya jalur lanjut sendiri di panel itu. `asal` = hanya bila statusnya
        masih itu."""
        try:
            return await coro
        except ClosedPeriodError as exc:
            skipped_closed.append({"kind": kind, "id": doc_id, "reason": str(exc)})
            pesan = str(exc)
        except Exception as exc:  # noqa: BLE001
            errors.append({"kind": kind, "id": doc_id, "error": str(exc)})
            log.warning("backfill %s %s gagal: %s", kind, doc_id, exc)
            pesan = str(exc) or exc.__class__.__name__
        if koleksi and tanda_id:
            await db[koleksi].update_one({"id": tanda_id, "gl_status": asal or {"$ne": "pending"}}, {"$set": {
                "gl_status": "failed", "gl_error": pesan[:300], "gl_failed_at": now_iso()}})
        else:
            tanpa_tempat.append(doc_id)
        return None

    async def _diperiksa(koleksi: str, dasar: Dict[str, Any]) -> Dict[str, Any]:
        """Dokumen `dasar` yang baru sejak `sejak`, ditambah giliran dokumen gagal yang lebih tua."""
        if not sejak:
            return dasar
        gagal = [d["id"] async for d in db[koleksi].find({**dasar, "gl_status": "failed"}, {"_id": 0, "id": 1})
                 .sort([("gl_failed_at", 1), ("id", 1)]).limit(ULANG_GAGAL)]
        return {**dasar, "$or": [baru_q, {"id": {"$in": gagal}}]}

    async def _ulang(jenis: str, koleksi: str, ids: List[str]) -> None:
        """Yang sudah di Posting Gagal diulang lewat jalur panel itu, supaya langkah lanjutannya ikut dan tandanya bersih."""
        nonlocal posted_ulang
        from services.posting_registry import KINDS
        async for d in db[koleksi].find({**ent_q, "id": {"$in": ids}, "gl_status": "failed"}, {"_id": 0}):
            gagal = len(skipped_closed) + len(errors)
            await _guarded(jenis, d["id"], KINDS[jenis]["retry"](d, {"id": "", "name": "system"}), koleksi, d["id"], "failed")
            posted_ulang += len(skipped_closed) + len(errors) == gagal

    # KEB-PDPT tahap 2 — pro-rata per surat jalan. Surat jalan pesanan yang sudah berjurnal per pesanan (jalur lama)
    # dilewati; PT pesanan yang berlaku, jadi saringan PT diterapkan pada pesanannya.
    async for kelompok in per_kelompok(db.shipments.find(
            await _diperiksa("shipments", {"status": {"$nin": list(SHIPMENT_DEAD)}}), {"_id": 0, "id": 1, "order_id": 1})):
        await _ulang("shipment", "shipments", [s["id"] for s in kelompok if s.get("id")])
        per_pesanan = await _sudah_berjurnal("sales_order", {s.get("order_id") for s in kelompok})
        ids = [s["id"] for s in kelompok if s.get("id")]
        rev, hpp = await _sudah_berjurnal("shipment_revenue", ids), await _sudah_berjurnal("shipment_cogs", ids)
        kurang = {s["order_id"] for s in kelompok if s.get("id") and s.get("order_id")
                  and s["order_id"] not in per_pesanan and not (s["id"] in rev and s["id"] in hpp)}
        async for o in db.sales_orders.find({**pesanan_q, "id": {"$in": sorted(kurang)}}, {"_id": 0}):
            for sh in await _order_shipments(o["id"]):
                sid = sh.get("id", "")
                if sh.get("gl_status") == "failed":   # baru saja diulang lewat panel dan masih gagal
                    continue
                if sid not in rev and await _guarded("shipment_revenue", sid, post_shipment_revenue(sh, o), "shipments", sid):
                    posted_so += 1
                if sid not in hpp and await _guarded("shipment_cogs", sid, post_shipment_cogs(sh, o), "shipments", sid):
                    posted_cogs += 1
    if tanpa_surat_jalan:
        async for kelompok in per_kelompok(db.sales_orders.find(
                {**pesanan_q, **baru_q, "status": {"$in": sorted(REVENUE_STATUSES)}}, {"_id": 0, "id": 1})):
            ids = [o["id"] for o in kelompok if o.get("id")]
            bersj = {s["order_id"] async for s in db.shipments.find(
                {"order_id": {"$in": ids}, "status": {"$nin": list(SHIPMENT_DEAD)}}, {"_id": 0, "order_id": 1})}
            sisa = [i for i in ids if i not in bersj]
            rev, hpp = await _sudah_berjurnal("sales_order", sisa), await _sudah_berjurnal("sales_cogs", sisa)
            async for o in db.sales_orders.find({"id": {"$in": [i for i in sisa if i not in rev or i not in hpp]}}, {"_id": 0}):
                oid = o.get("id", "")
                if await _guarded("sales_order", oid, post_sales_order(o)):
                    posted_so += 1
                # KN-076-COGS-ZERO (P2, INV-DATA): setiap order berpendapatan WAJIB punya jurnal HPP.
                if await _guarded("sales_cogs", oid, post_order_cogs(o)):
                    posted_cogs += 1
    # F-04 — kas ber-gl_posted sudah berjurnal lewat dokumen induknya.
    async for kelompok in per_kelompok(db.cash_transactions.find(
            await _diperiksa("cash_transactions", {**ent_q, "status": {"$ne": "void"}, "gl_posted": {"$ne": True}}),
            {"_id": 0, "id": 1})):
        await _ulang("cash_transaction", "cash_transactions", [t["id"] for t in kelompok if t.get("id")])
        ada = await _sudah_berjurnal("cash_transaction", [t.get("id") for t in kelompok])
        belum = [t["id"] for t in kelompok if t.get("id") and t["id"] not in ada]
        for t in await db.cash_transactions.find({"id": {"$in": belum}, "gl_status": {"$ne": "failed"}},
                                                 {"_id": 0}).sort("txn_date", 1).to_list(None):
            if await _guarded("cash_transaction", t.get("id", ""), _post_cash_transaction(t), "cash_transactions", t["id"]):
                posted_cash += 1
    # KEB-PDPT — setelah kas (penanda uang muka) terposting: reklas uang muka pesanan
    # yang sudah berpendapatan ke Piutang.
    uang_muka_q: Dict[str, Any] = {**pesanan_q, "payments.gl_bucket": {"$in": list(BUCKET_UANG_MUKA)}}
    if sejak:
        uang_muka_q["updated_at"] = {"$gte": sejak}
    async for o in db.sales_orders.find(uang_muka_q, {"_id": 0}):
        sj = await db.shipments.find_one({"order_id": o.get("id"), "status": {"$nin": list(SHIPMENT_DEAD)}},
                                         {"_id": 0, "id": 1}, sort=[("created_at", -1)]) or {}
        await _guarded("advance_reclass", o.get("id", ""), post_advance_reclass(o), "shipments", sj.get("id", ""))
    # Gelombang 1 F-5 — vendor bills posted/paid yang belum berjurnal.
    # F-03 — tagihan jasa makloon dijurnal `post_subcon_service`, bukan di sini.
    posted_bill = 0
    async for kelompok in per_kelompok(db.vendor_bills.find(
            await _diperiksa("vendor_bills", {**ent_q, "status": {"$in": ["posted", "paid"]}, "bill_type": {"$ne": "makloon_service"}}),
            {"_id": 0, "id": 1})):
        await _ulang("vendor_bill", "vendor_bills", [b["id"] for b in kelompok if b.get("id")])
        ada = await _sudah_berjurnal("vendor_bill", [b.get("id") for b in kelompok])
        async for b in db.vendor_bills.find({"id": {"$in": [b["id"] for b in kelompok if b.get("id") and b["id"] not in ada]},
                                             "gl_status": {"$ne": "failed"}}, {"_id": 0}):
            if await _guarded("vendor_bill", b.get("id", ""), post_vendor_bill(b), "vendor_bills", b["id"]):
                posted_bill += 1
    return {"sales_orders": posted_so, "cash_transactions": posted_cash,
            "vendor_bills": posted_bill, "sales_cogs": posted_cogs,
            "posting_ulang": posted_ulang,
            "total": posted_so + posted_cash + posted_bill + posted_cogs + posted_ulang,
            "skipped_closed": skipped_closed, "errors": errors, "tanpa_tempat": tanpa_tempat}


async def post_incentive_accrual(entity_id: str, period: str,
                                 created_by: str = "system", *, total: Optional[float] = None,
                                 date: str = "", rincian_sales: Optional[List[Dict[str, Any]]] = None
                                 ) -> Optional[Dict[str, Any]]:
    """F0-E — Akrual beban insentif penjualan per (entitas, periode).

    Model 1 (silo selling): biaya insentif ditanggung entitas SO (= entitas sales).
    Total = Σ total_incentive seluruh sales (komisi dihitung khusus entitas itu, jadi
    sales entitas lain otomatis 0). Idempotent via source_type='incentive_accrual',
    source_id=f'{entity_id}:{period}'.
      Dr Beban Insentif Penjualan / Cr Hutang Insentif Penjualan.

    PK-22 (FY-02, FY-08) — `total` (opsional) = Σ komisi slip gaji: posting gaji mengakru TEPAT angka yang dilunasi slip
    (dulu dihitung ulang dari daftar akun sales, bisa berbeda dari slip). `date` = tanggal buku jurnal periodik
    (`periodic_posting.journal_date`); kosong = hari ini (perilaku lama).

    KA-6 — aturan komisi bulan itu dibekukan (`commission_rules.bekukan_periode`): SESUDAH jurnal akrual pertama
    tersimpan (jurnal ditolak, mis. periode tertutup → tidak ada potret), dan pada setiap panggilan berikutnya selama
    akrual hidup ada, sebelum jurnal koreksi (idempoten). Potret terikat ke jurnal akrual itu: bila dianulir, potret
    diabaikan dan diganti saat akrual berikutnya. Galat pembekuan aturan merambat (gagal sesudah jurnal → panggilan
    akrual berikutnya membekukan). Bulan yang diakru sebelum fitur ini dibekukan pada panggilan akrual berikutnya.

    Tinjauan akhir I2 — catatan per sales di potret bulan = angka yang DIAKRU, tanpa menghitung ulang: `rincian_sales`
    dari pemanggil (posting gaji: komisi slip); tanpa `total` (akrual manual) mesin dijalankan SEKALI per sales
    (`incentive_accrual_rincian`) dan hasilnya menjadi total jurnal sekaligus catatannya.

    BTP-5 (A1-6, ruling R13) — setiap panggilan = finalisasi komisi PT·bulan itu: saldo potongan per sales dari
    `rincian_sales` (baris ber-`carry_out` — hasil mesin akrual manual, atau hasil mesin yang dibawa slip gaji) dicatat
    di `commission_carry_balances` (`commission_rules.catat_saldo_potongan`) — juga bila total PT 0 dan tidak ada
    jurnal, dan diperbarui setiap akrual diulang (koreksi). Panggilan dengan `total` tanpa `rincian_sales` tidak mencatat saldo.
    """
    if not entity_id or entity_id == "all" or not period:
        raise ValueError("Akrual insentif membutuhkan entitas spesifik & periode (mis. 2026-06).")
    src_id = f"{entity_id}:{period}"
    await seed_default_coa()
    sumber_rincian = "slip_gaji" if rincian_sales is not None else ""
    dikeluarkan: Optional[List[Dict[str, Any]]] = None
    if total is None:
        total, rincian_sales, dikeluarkan = await incentive_accrual_rincian_lengkap(entity_id, period)
        sumber_rincian = "akrual"
        # G2-B putaran 1 (b2-I1) — sales yang komisinya tidak diakru (tidak bisa dibayar) disimpan di potret bulan itu
        # (`commission_period_rules.dikeluarkan`, sesudah pembekuan) dan diberi tahu ke pemegang izin akrual — putaran 2:
        # SESUDAH jurnal/finalisasi berhasil (jurnal ditolak → tidak ada peringatan untuk akrual yang tidak terjadi)
    total = round(float(total or 0), 2)
    tgl = date or now_iso()
    # lokal: modul aturan memanggil mesin komisi
    from services.commission_rules import bekukan_periode, catat_saldo_potongan
    akrual = await db.journal_entries.find_one(
        {"source_type": "incentive_accrual", "source_id": src_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    sumber_saldo = sumber_rincian or "pemanggil"
    if not akrual:
        if total <= EPS:
            # BTP-5 (R13) — bulan difinalkan bertotal 0 (mis. semua komisi habis dipotong koreksi): tanpa jurnal, tetapi
            # saldo potongan tetap dicatat supaya terbawa ke bulan berikutnya.
            await catat_saldo_potongan(entity_id, period, rincian_sales, oleh=created_by, sumber=sumber_saldo)
            await _beritahu_dikeluarkan(entity_id, period, dikeluarkan)
            return None
        lines = _balanced_pair(ACC_BEBAN_INSENTIF, ACC_HUTANG_INSENTIF, total,
                               f"Akrual insentif penjualan {period}")
        entry = await _insert_entry(
            lines=lines, description=f"Akrual insentif penjualan {period}",
            date=tgl, source_type="incentive_accrual", source_id=src_id,
            entity_id=entity_id, created_by=created_by, source_label=f"INS-{period}")
        await bekukan_periode(entity_id, period, oleh=created_by, journal_id=entry["id"], rincian_sales=rincian_sales,
                              sumber_rincian=sumber_rincian)
        await _simpan_dikeluarkan(entity_id, period, dikeluarkan)
        await catat_saldo_potongan(entity_id, period, rincian_sales, oleh=created_by, sumber=sumber_saldo,
                                   journal_id=entry["id"])
        await _beritahu_dikeluarkan(entity_id, period, dikeluarkan)
        return entry
    # KA-6 — akrual hidup sudah ada: pastikan potretnya ada (idempoten), juga bila tidak ada selisih — pembekuan yang
    # gagal sesudah jurnal akrual pertama dibuat di panggilan berikutnya.
    await bekukan_periode(entity_id, period, oleh=created_by, journal_id=akrual["id"], rincian_sales=rincian_sales,
                          sumber_rincian=sumber_rincian)
    await _simpan_dikeluarkan(entity_id, period, dikeluarkan)
    # P17 COMM-04 — komisi on-collection berubah (pembayaran batal/susulan) → jurnal koreksi selisih.
    accrued, koreksi_lalu = await _incentive_accrued_rincian(src_id)
    delta = round(total - accrued, 2)
    koreksi = None
    if abs(delta) > EPS:
        dr, cr = (ACC_BEBAN_INSENTIF, ACC_HUTANG_INSENTIF) if delta > 0 else (ACC_HUTANG_INSENTIF, ACC_BEBAN_INSENTIF)
        desc = f"Koreksi akrual insentif {period} ({accrued:,.0f} → {total:,.0f})"
        # Kunci deterministik dari saldo saat ini: klik bersamaan → indeks unik menolak duplikat. G1-F (SSOT-08) — saldo
        # yang kembali ke angka lama (100 → 150 → 100 → 150) memakai kunci berikutnya; dulu koreksi sah itu tertelan
        # karena kuncinya sudah pernah dipakai.
        kunci = f"{src_id}@{accrued:.2f}"
        pernah = sum(1 for k in koreksi_lalu if k == kunci or k.startswith(f"{kunci}#"))
        try:
            koreksi = await _insert_entry(
                lines=_balanced_pair(dr, cr, abs(delta), desc), description=desc, date=tgl,
                source_type="incentive_accrual_adj", source_id=f"{kunci}#{pernah}" if pernah else kunci,
                entity_id=entity_id, created_by=created_by, source_label=f"INS-{period}-ADJ")
        except DuplicateKeyError:
            koreksi = None
    # BTP-5 (R13) — akrual diulang (koreksi) = finalisasi ulang: saldo potongan ikut diperbarui (tidak pernah basi),
    # SESUDAH jurnal koreksinya berhasil (jurnal ditolak → galat merambat, catatan tidak berubah).
    await catat_saldo_potongan(entity_id, period, rincian_sales, oleh=created_by, sumber=sumber_saldo,
                               journal_id=akrual["id"])
    await _beritahu_dikeluarkan(entity_id, period, dikeluarkan)
    return koreksi


async def _simpan_dikeluarkan(entity_id: str, period: str, dikeluarkan: Optional[List[Dict[str, Any]]]) -> None:
    """G2-B putaran 1 (b2-I1) — daftar "dikeluarkan dari akrual" disimpan di potret bulan itu (catatan, bukan angka)."""
    if dikeluarkan is None:
        return
    await db.commission_period_rules.update_one({"entity_id": entity_id, "period": period},
                                                {"$set": {"dikeluarkan": dikeluarkan}})


async def _beritahu_dikeluarkan(entity_id: str, period: str, dikeluarkan: Optional[List[Dict[str, Any]]]) -> None:
    """G2-B putaran 1 (b2-I1) — peringatan Finance: komisi mesin yang tidak ikut diakru karena tidak bisa dibayar."""
    if not dikeluarkan:
        return
    try:
        from services.notification_service import create_addressed
        nama = ", ".join(f"{d['nama'] or d['sales_id']} ({d['pesan']})" for d in dikeluarkan[:5])
        await create_addressed(
            permission=("sales_force", "post"), entity_id=entity_id, notif_type="komisi_tidak_diakru",
            ref=f"komisi_tidak_diakru:{entity_id}:{period}", dedupe_scope="day", severity="warning",
            link="incentive-scheme",
            title=f"Komisi {len(dikeluarkan)} sales tidak ikut diakru — {period}",
            body=(f"Komisi otomatis berikut tidak diakru karena tidak bisa dibayar lewat gaji PT ini: {nama}. "
                  "Tautkan akun ke data karyawan atau periksa penugasannya, lalu bukukan ulang akrual.")[:400])
    except Exception as exc:  # noqa: BLE001 — peringatan tidak boleh menggagalkan akrual
        import logging
        logging.getLogger("gl.akrual").warning("[akrual] peringatan komisi tidak diakru gagal: %s", exc)


async def _incentive_accrued(src_id: str) -> float:
    """Saldo akrual insentif bersih (akrual + koreksi, non-void) untuk (entitas, periode)."""
    return (await _incentive_accrued_rincian(src_id))[0]


async def _incentive_accrued_rincian(src_id: str) -> Tuple[float, List[str]]:
    """`(saldo akrual bersih, [source_id jurnal koreksi])`. G1-F (SSOT-08) — sisi hutang dibaca dari SEMUA akun yang pernah
    dipakai kebutuhan "Hutang insentif sales" PT itu (bawaan, pemetaan kini, riwayat): dulu hanya 2-1500, jadi sesudah
    akunnya dipetakan akrual terbaca nol dan klik berikutnya membukukan beban yang sama sekali lagi."""
    from services.gl_mapping_service import known_codes
    hutang = set(await known_codes("penjualan.hutang_insentif", src_id.split(":", 1)[0]))
    total, koreksi = 0.0, []
    async for je in db.journal_entries.find(
            {"status": {"$ne": "void"}, "$or": [
                {"source_type": "incentive_accrual", "source_id": src_id},
                {"source_type": "incentive_accrual_adj", "source_id": {"$regex": f"^{re.escape(src_id)}@"}}]},
            {"_id": 0, "lines": 1, "source_type": 1, "source_id": 1}):
        if je.get("source_type") == "incentive_accrual_adj":
            koreksi.append(je.get("source_id", ""))
        for ln in je.get("lines") or []:
            if ln.get("account_code") in hutang:
                total += float(ln.get("credit") or 0) - float(ln.get("debit") or 0)
    return round(total, 2), koreksi


async def incentive_accrual_rincian(entity_id: str, period: str) -> Tuple[float, List[Dict[str, Any]]]:
    """`(Σ komisi, rincian)` — lihat `incentive_accrual_rincian_lengkap` (tanpa daftar yang dikeluarkan)."""
    total, rincian, _keluar = await incentive_accrual_rincian_lengkap(entity_id, period)
    return total, rincian


async def incentive_accrual_rincian_lengkap(entity_id: str, period: str
                                            ) -> Tuple[float, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """`(Σ komisi, [{sales_id, total, breakdown, commission_raw, carry_in, carry_out}])` — mesin komisi SEKALI per sales
    daftar PT (`sales_roster`). Galat mesin merambat: akrual manual tidak boleh membukukan total yang kurang satu sales.
    BTP-5 — `carry_out` (saldo potongan komisi yang dibawa ke bulan berikutnya, ≤ 0) dicatat `post_incentive_accrual`
    di `commission_carry_balances` (`commission_rules.catat_saldo_potongan`), dibaca mesin bulan berikutnya."""
    from services import sales_force_service as sf
    from services.commission_rules import penilai_versi
    from services.incentive_targets import sales_roster
    from services.komisi_kb0 import ALASAN_TIDAK_DIBAYAR, VERSI_LAMA, alasan_tidak_dibayar
    rincian: List[Dict[str, Any]] = []
    keluar: List[Dict[str, Any]] = []
    daftar = await sales_roster(entity_id, "month", period)
    alasan = await alasan_tidak_dibayar(entity_id, period, [u["id"] for u in daftar])
    for u in daftar:
        # G2-B (KB-0, 11-D-08/D-31) — akrual hanya untuk penerima yang BISA dibayar (karyawan digaji PT·bulan itu dan
        # berizin penerima komisi), sama dengan slip; bulan beraturan lama (final sebelum KB-0) tetap daftar lama.
        # Putaran 1 (b2-I1) — yang dikeluarkan dicatat beserta komisi mesin & alasannya (tidak hilang diam-diam).
        if u["id"] in alasan and await penilai_versi(u["id"], entity_id)(entity_id, period) != VERSI_LAMA:
            c = await sf.compute_commission(u["id"], period, entity_id=entity_id)
            keluar.extend(_baris_dikeluarkan(u, alasan[u["id"]], c, ALASAN_TIDAK_DIBAYAR))
            continue
        dihitung = now_iso()   # BTP-5 R19 — waktu final = saat angka yang diakru dihitung
        c = await sf.compute_commission(u["id"], period, entity_id=entity_id)
        rincian.append({"sales_id": u["id"], "total": round(float(c.get("total_incentive", 0) or 0), 2),
                        "breakdown": c.get("breakdown") or [],
                        # BTP-5 — hasil mesin untuk catatan saldo potongan (`commission_rules.catat_saldo_potongan`)
                        **{k: round(float(c.get(k, 0) or 0), 2) for k in ("commission_raw", "carry_in", "carry_out")},
                        "computed_at": dihitung,
                        "versi_aturan": int(c.get("versi_aturan") or 0),   # G2-B — versi aturan angka yang diakru
                        "jenis_uang_dibayar": c.get("jenis_uang_dibayar")})
    return round(sum(float(r["total"]) for r in rincian), 2), rincian, keluar


def _baris_dikeluarkan(u: Dict[str, Any], alasan: str, c: Dict[str, Any], pesan: Dict[str, str]
                       ) -> List[Dict[str, Any]]:
    komisi = round(float(c.get("total_incentive", 0) or 0), 2)
    if not komisi:
        return []
    return [{"sales_id": u["id"], "nama": u.get("name") or "", "komisi": komisi, "alasan": alasan,
             "pesan": pesan[alasan]}]


async def incentive_accrual_dikeluarkan(entity_id: str, period: str, *, sudah_akru: bool = False
                                       ) -> List[Dict[str, Any]]:
    """G2-B putaran 1 (b2-I1) — komisi mesin yang TIDAK ikut diakru (penerima tidak bisa dibayar) + alasannya. Akrual
    berlaku sudah dibukukan (`sudah_akru`) → dibaca dari potret bulan itu (`commission_period_rules.dikeluarkan`,
    ditulis saat akrual); belum (atau potret tanpa daftar, mis. akrual dari gaji) → mesin dijalankan HANYA untuk sales
    yang tidak bisa dibayar (bukan seluruh daftar PT)."""
    if sudah_akru:
        potret = await db.commission_period_rules.find_one({"entity_id": entity_id, "period": period},
                                                            {"_id": 0, "dikeluarkan": 1})
        if potret and isinstance(potret.get("dikeluarkan"), list):
            return potret["dikeluarkan"]
    from services import sales_force_service as sf
    from services.commission_rules import penilai_versi
    from services.incentive_targets import sales_roster
    from services.komisi_kb0 import ALASAN_TIDAK_DIBAYAR, VERSI_LAMA, alasan_tidak_dibayar
    daftar = await sales_roster(entity_id, "month", period)
    alasan = await alasan_tidak_dibayar(entity_id, period, [u["id"] for u in daftar])
    keluar: List[Dict[str, Any]] = []
    for u in daftar:
        if u["id"] in alasan and await penilai_versi(u["id"], entity_id)(entity_id, period) != VERSI_LAMA:
            keluar.extend(_baris_dikeluarkan(u, alasan[u["id"]],
                                             await sf.compute_commission(u["id"], period, entity_id=entity_id),
                                             ALASAN_TIDAK_DIBAYAR))
    return keluar


async def incentive_accrual_estimate(entity_id: str, period: str) -> float:
    """Σ komisi otomatis bulan itu untuk daftar sales PT — angka yang dibukukan akrual manual (`post_incentive_accrual`
    tanpa `total`). KM-T4 (KM-07) — daftar = `sales_roster` (akun berperan acuan sales yang ditugaskan di PT + yang punya
    fakta/target bulan itu), sama dengan Meja Insentif; dulu semua akun berkategori sales seluruh grup. KM-T5 — juga
    dibaca layar sebelum konfirmasi "Bukukan akrual komisi {bulan}" (nominal di kalimat konfirmasi)."""
    return (await incentive_accrual_rincian(entity_id, period))[0]


async def incentive_accrual_status(entity_id: str, period: str, *, dengan_dikeluarkan: bool = True
                                   ) -> Dict[str, Any]:
    """Status akrual insentif (entitas, periode): sudah diposting? + ringkasan jurnal. `dengan_dikeluarkan=False` (PT
    yang tidak memakai akrual terpisah) → `dikeluarkan` kosong tanpa menjalankan mesin (G2-B putaran 2)."""
    src_id = f"{entity_id}:{period}"
    je = await db.journal_entries.find_one(
        {"source_type": "incentive_accrual", "source_id": src_id, "status": {"$ne": "void"}},
        {"_id": 0})
    return {
        "entity_id": entity_id,
        "period": period,
        "posted": bool(je),
        "amount": await _incentive_accrued(src_id) if je else 0.0,
        "journal_number": je.get("number") if je else None,
        "journal_id": je.get("id") if je else None,
        "posted_at": je.get("created_at") if je else None,
        # G2-B putaran 1 (b2-I1) — komisi mesin yang tidak ikut diakru (tidak bisa dibayar) + alasannya
        "dikeluarkan": (await incentive_accrual_dikeluarkan(entity_id, period, sudah_akru=bool(je))
                        if dengan_dikeluarkan else []),
    }


async def post_incentive_sheet(sheet: Dict[str, Any], created_by: str = "system") -> Optional[Dict[str, Any]]:
    """KM-T4 (K-22, K-13) — jurnal Lembar Insentif yang disahkan di PT bermode `sheet` (`hr.payroll_commission_mode`).

    Satu jurnal per lembar di buku PT lembar, bertanggal `sheet["journal_date"]` (akhir bulan periode dasar paling akhir
    lewat `periodic_posting.journal_date`). T = Σ nominal baris (rupiah bulat):
      T > 0  Dr Beban Insentif Penjualan / Cr Hutang Insentif Penjualan  sebesar T
      T < 0  Dr Hutang Insentif Penjualan / Cr Beban Insentif Penjualan  sebesar |T|   (lembar penyesuaian)
      T = 0  tanpa jurnal (`post_durable` mencatat `not_required`)
    Akun lewat pemetaan PT (`penjualan.beban_insentif` / `penjualan.hutang_insentif`, remap kode bawaan). Idempoten per
    (`incentive_sheet`, id lembar). Hutangnya dilunasi jurnal gaji (Dr hutang insentif / tagihan antar-PT)."""
    sid = sheet.get("id") or ""
    if not sid or await _already_posted("incentive_sheet", sid):
        return None
    total = round(sum(float(x.get("amount") or 0) for x in sheet.get("lines") or []), 2)
    if abs(total) <= EPS:
        return None
    await seed_default_coa()
    nomor = sheet.get("number") or sid
    desc = f"Beban insentif {nomor} (periode bayar {sheet.get('pay_period') or '-'})"
    dr, cr = (ACC_BEBAN_INSENTIF, ACC_HUTANG_INSENTIF) if total > 0 else (ACC_HUTANG_INSENTIF, ACC_BEBAN_INSENTIF)
    return await _insert_entry(
        lines=_balanced_pair(dr, cr, abs(total), desc), description=desc, date=sheet.get("journal_date") or now_iso(),
        source_type="incentive_sheet", source_id=sid, entity_id=sheet.get("entity_id") or "", created_by=created_by,
        source_label=nomor)


# ─── Digitalisasi Formulir Sukacita — Pertanggungjawaban petty cash → GL ─────

async def post_petty_cash_settlement(*, settlement_id: str, entity_id: str,
                                     category_lines: List[Dict[str, Any]],
                                     actor_name: str = "system", date: str = "",
                                     label: str = "",
                                     advance_amount: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Laporan Pertanggungjawaban (settlement) petty cash → jurnal.
    CX-05 — bila `advance_amount` diberikan dan pengeluaran melebihinya: Cr Uang Muka dibatasi
    nilai uang muka, kelebihannya Cr 2-1650 Hutang Reimburse Karyawan (dibayar lewat kas terpisah).

      Dr [beban per kategori COA] = Σ pengeluaran per kategori
      Cr 1-1400 Uang Muka        = Σ total pengeluaran

    Anti double-count: beban diakui SAAT settlement (bukan saat disburse). Pada
    pencairan (disburse) hanya Dr Uang Muka / Cr Kas (lihat _post_cash_transaction
    ref_type='cash_advance'); settlement membersihkan Uang Muka dengan beban riil.
    Idempotent (source_type='petty_cash_settlement').
    """
    if not settlement_id or await _already_posted("petty_cash_settlement", settlement_id):
        return None
    await seed_default_coa()
    lines: List[Dict[str, Any]] = []
    total = 0.0
    for cl in (category_lines or []):
        amt = round(float(cl.get("amount", 0) or 0), 2)
        if amt <= EPS:
            continue
        lines.append({"account_code": cl.get("account_code") or ACC_BEBAN_OPS,
                      "debit": amt, "credit": 0.0,
                      "description": cl.get("desc") or f"Beban kas kecil {label}".strip()})
        total += amt
    total = round(total, 2)
    if total <= EPS:
        return None
    to_advance = total if advance_amount is None else round(min(total, float(advance_amount)), 2)
    if to_advance > EPS:
        lines.append({"account_code": ACC_UANG_MUKA, "debit": 0.0, "credit": to_advance,
                      "description": f"Pertanggungjawaban {label}".strip()})
    excess = round(total - to_advance, 2)
    if excess > EPS:
        lines.append({"account_code": ACC_HUTANG_REIMBURSE, "debit": 0.0, "credit": excess,
                      "description": f"Kelebihan pengeluaran di atas uang muka {label}".strip()})
    return await _insert_entry(
        lines=lines, description=f"Pertanggungjawaban kas kecil {label}".strip(),
        date=date or now_iso(), source_type="petty_cash_settlement",
        source_id=settlement_id, entity_id=entity_id, created_by=actor_name,
        source_label=label)


async def post_reimbursement_claim(*, claim_id: str, entity_id: str, category_lines: List[Dict[str, Any]],
                                   actor_name: str = "system", date: str = "",
                                   label: str = "") -> Optional[Dict[str, Any]]:
    """G5-C (KK-1, O7-5) — klaim reimbursement karyawan (tanpa uang muka) DISETUJUI → pengakuan beban & hutang:

      Dr [akun beban kategori PT, per kategori] = Σ pengeluaran kategori itu
      Cr Hutang reimburse karyawan (pemetaan `kas_bank.hutang_reimburse`, bawaan 2-1650) = Σ klaim

    Akun beban sudah diperiksa pemanggil (`reimbursement_service`, akun kategori aktif, beban, bukan akun kontrol).
    Bayarnya terpisah: kas `reimbursement_claim` Dr hutang / Cr kas (Finance), atau slip gaji (komponen berakun hutang
    reimburse). Idempoten (`source_type="reimbursement_claim"`, `source_id` = id klaim; satu pengakuan per klaim)."""
    if not claim_id or await _already_posted("reimbursement_claim", claim_id):
        return None
    await seed_default_coa()
    lines: List[Dict[str, Any]] = []
    total = 0.0
    for cl in (category_lines or []):
        amt = round(float(cl.get("amount", 0) or 0), 2)
        if amt <= EPS:
            continue
        lines.append({"account_code": cl["account_code"], "debit": amt, "credit": 0.0,
                      "description": cl.get("desc") or f"Beban reimbursement {label}".strip()})
        total += amt
    total = round(total, 2)
    if total <= EPS:
        return None
    lines.append({"account_key": "kas_bank.hutang_reimburse", "debit": 0.0, "credit": total,
                  "description": f"Hutang reimburse karyawan {label}".strip()})
    return await _insert_entry(
        lines=lines, description=f"Klaim reimbursement karyawan {label}".strip(), date=date or now_iso(),
        source_type="reimbursement_claim", source_id=claim_id, entity_id=entity_id, created_by=actor_name,
        source_label=label)


async def post_reimbursement_claim_reversal(*, claim_id: str, reason: str = "", actor_name: str = "system",
                                            date: str = "") -> Optional[Dict[str, Any]]:
    """G5-C R2 (N3) — Anulir klaim reimbursement: jurnal pengakuan (`reimbursement_claim`) dibalik lewat
    `reverse_document` (append-only; idempoten per (`reimbursement_claim_reversal`, id klaim)). Satu nama `post_*` supaya
    jenis Posting Gagal `reimbursement_claim_anulir` mencakupnya. → jurnal pembalik (atau None bila tidak ada pengakuan)."""
    hasil = await reverse_document("reimbursement_claim", claim_id, reason=reason, actor_name=actor_name, date=date)
    return next((je for je in hasil if isinstance(je, dict) and je.get("id")), None)


# ═════════════════════════════════════════════════════════════════════════════
#  H4 — Payroll posting. PK-22 (FY-06): idempoten per PROSES gaji (dulu per entitas+periode). Lihat PLAN_HRD §4.4.
# ═════════════════════════════════════════════════════════════════════════════

async def payroll_source_id(run: Dict[str, Any]) -> str:
    """PK-22 (FY-06, P4) — kunci jurnal gaji (`payroll_run`, `payroll_pay`, pembaliknya) = id proses gaji, supaya proses
    kedua sesudah void/batal menerbitkan jurnalnya sendiri. Proses lama yang jurnalnya terbit dengan kunci lama
    "{PT}:{periode}" dikenali lewat `journal_id`-nya dan tetap memakai kunci lama (bayar & void menemukan jurnal yang
    sama). MEMBATALKAN perubahan kunci: kembalikan `f"{entity_id}:{period}"` di fungsi ini saja."""
    legacy = f"{run.get('entity_id')}:{run.get('period')}"
    jid = run.get("journal_id") or ""
    if jid:
        je = await db.journal_entries.find_one({"id": jid}, {"_id": 0, "source_id": 1})
        return legacy if je and je.get("source_id") == legacy else run["id"]
    # Data lama (sebelum PK-22 — belum ber-`journal_date`) yang sudah diposting tetapi `journal_id`-nya kosong: kunci lama
    # dipakai bila jurnal berkunci lama ada. Hitungan kasus ini di data nyata = kueri baca-saja laporan PK-22 (H3).
    if run.get("status") in ("posted", "paying", "paid", "voiding", "void") and not run.get("journal_date"):
        if await db.journal_entries.find_one({"source_type": "payroll_run", "source_id": legacy}, {"_id": 0, "id": 1}):
            return legacy
    return run["id"]


def payroll_journal_lines(slips: List[Dict[str, Any]], mode: str = "accrue_then_settle", *, entity_id: str = "",
                          charge_numbers: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """PY-T1 — baris jurnal gaji dari KOMPONEN slip (slip lama tanpa `components` dari kolomnya), akun dan arah tetap:

      pendapatan (selain kolom komisi) → Dr Beban Gaji 6-1000, atau Dr `account_code` komponen bila diisi
      kolom komisi                      → Dr Hutang Insentif 2-1500 [accrue_then_settle] / Dr Beban Insentif 6-5000
      baris Lembar Insentif (KM-T4)     → PT lembar = PT proses: Dr Hutang Insentif 2-1500 (apa pun mode proses: bebannya
                                          sudah diakui saat lembar disahkan); PT lain: Dr Piutang antar-PT 1-1250 per PT
                                          tertagih (memo = nomor tagihan `charge_numbers`). Negatif = kredit.
      tanggungan perusahaan (BPJS)      → Dr Beban BPJS 6-1100
      bersih                            → Cr Hutang Gaji 2-1600
      BPJS karyawan + perusahaan        → Cr Hutang BPJS 2-1700
      PPh 21                            → Cr Hutang PPh 21 2-1800 (negatif = lebih potong dikembalikan → Dr)
      potongan lain                     → Cr `account_code` komponennya (negatif → Dr)
    Untuk slip berisi komponen bawaan saja, barisnya SAMA dengan jurnal gaji sebelum PY-T1 (Σ salary_earnings → 6-1000)."""
    from services.hr_pay_components import commission_parts   # KM-T4 — komisi mesin/manual vs baris Lembar Insentif
    from services.incentive_payroll import akru               # KA-7 — `auto_and_sheet` juga mengakru komisi mesin
    salary = er_total = emp_total = pph21 = net = 0.0
    commission, lembar = commission_parts(slips)
    lembar_pt = round(lembar.pop(entity_id, 0.0), 2) if entity_id else 0.0
    extra: Dict[str, float] = {}       # akun → nominal bertanda (+ = debit) untuk pendapatan berakun & potongan lain
    extra_desc: Dict[str, str] = {}
    for s in slips:
        er_total += float(s.get("bpjs_er_total", 0) or 0)
        emp_total += float(s.get("bpjs_emp_total", 0) or 0)
        pph21 += float(s.get("pph21", 0) or 0)
        net += float(s.get("net", 0) or 0)
        comps = s.get("components")
        if not comps:
            salary += float(s.get("salary_earnings", 0) or 0)
            continue
        for c in comps:
            amt = float(c.get("amount") or 0)
            if c.get("kind") == "pendapatan" and c.get("bucket") != "commission":
                acc = (c.get("account_code") or "").strip()
                if acc:
                    extra[acc] = extra.get(acc, 0.0) + amt
                    extra_desc.setdefault(acc, f"Beban {c.get('name') or c.get('code')}")
                else:
                    salary += amt
            elif c.get("kind") == "potongan" and c.get("bucket") == "other_deductions":
                acc = (c.get("account_code") or "").strip()
                extra[acc] = extra.get(acc, 0.0) - amt
                extra_desc.setdefault(acc, f"Potongan gaji — {c.get('name') or c.get('code')}")
    salary, er_total, emp_total = round(salary, 2), round(er_total, 2), round(emp_total, 2)
    pph21, net, commission = round(pph21, 2), round(net, 2), round(commission, 2)

    def L(code, dr, cr, d=""):
        return {"account_code": code, "debit": round(dr, 2), "credit": round(cr, 2), "description": d}

    lines: List[Dict[str, Any]] = []
    if salary > EPS:
        lines.append(L(ACC_BEBAN_GAJI, salary, 0, "Beban gaji, tunjangan & lembur"))
    elif salary < -EPS:
        lines.append(L(ACC_BEBAN_GAJI, 0, -salary, "Koreksi beban gaji"))
    if er_total > EPS:
        lines.append(L(ACC_BEBAN_BPJS, er_total, 0, "Kontribusi BPJS perusahaan"))
    if abs(commission) > EPS:
        acc, d = ((ACC_HUTANG_INSENTIF, "Pelunasan hutang insentif via payroll") if akru(mode)
                  else (ACC_BEBAN_INSENTIF, "Beban insentif penjualan (payroll)"))
        lines.append(L(acc, commission, 0, d) if commission > 0 else L(acc, 0, -commission, d))
    if abs(lembar_pt) > EPS:   # KM-T4 — beban sudah diakui saat lembar disahkan; gaji melunasi hutangnya
        d = "Pelunasan hutang insentif — Lembar Insentif"
        lines.append(L(ACC_HUTANG_INSENTIF, lembar_pt, 0, d) if lembar_pt > 0 else L(ACC_HUTANG_INSENTIF, 0, -lembar_pt, d))
    for pt, amt in sorted(lembar.items()):   # KM-T4 (K-26) — insentif lembar PT lain: ditagihkan ke PT itu
        if abs(amt) <= EPS:
            continue
        memo = (charge_numbers or {}).get(pt) or ""
        d = f"Insentif sales ditagihkan antar-PT {memo}".strip()
        ln = L(ACC_IC_AR, amt, 0, d) if amt > 0 else L(ACC_IC_AR, 0, -amt, d)
        if memo:
            ln["memo"] = memo
        lines.append(ln)
    for acc, amt in extra.items():
        if amt > EPS and acc:
            lines.append(L(acc, round(amt, 2), 0, extra_desc[acc]))
    if net > EPS:
        lines.append(L(ACC_HUTANG_GAJI, 0, net, "Take-home pay terhutang"))
    if (emp_total + er_total) > EPS:
        lines.append(L(ACC_HUTANG_BPJS, 0, round(emp_total + er_total, 2), "Hutang BPJS (employee+employer)"))
    if pph21 > EPS:
        lines.append(L(ACC_HUTANG_PPH21, 0, pph21, "Hutang PPh 21"))
    elif pph21 < -EPS:  # HR-01 — lebih potong masa terakhir dikembalikan ke karyawan
        lines.append(L(ACC_HUTANG_PPH21, -pph21, 0, "Pengembalian lebih potong PPh 21"))
    for acc, amt in extra.items():
        if amt < -EPS and acc:
            lines.append(L(acc, 0, round(-amt, 2), extra_desc[acc]))
    return lines


async def post_payroll_run(run: Dict[str, Any], slips: List[Dict[str, Any]],
                           created_by: str = "system", *, date: str = "") -> Optional[Dict[str, Any]]:
    """Posting jurnal payroll run (SEIMBANG, idempotent per proses — `payroll_source_id`).

      Dr Beban Gaji (6-1000)            = Σ(pokok+tunjangan+lembur)
      Dr Beban BPJS Perusahaan (6-1100) = Σ kontribusi employer
      Dr Hutang Insentif (2-1500)       = Σ komisi   [mode accrue_then_settle]
        atau Dr Beban Insentif (6-5000) [mode expense_in_payroll]
      Cr Hutang Gaji (2-1600)           = Σ take-home (net)
      Cr Hutang BPJS (2-1700)           = Σ(employee + employer)
      Cr Hutang PPh21 (2-1800)          = Σ PPh21
    Anti double-count: mode accrue → komisi sudah jadi beban saat akrual penjualan,
    payroll hanya MEMINDAH liability 2-1500 → 2-1600 (bukan beban baru).

    PK-22 — akrual insentif (mode accrue) TIDAK lagi diposting diam-diam di sini (galatnya dulu ditelan): resep
    `posting_registry.post_payroll` mengakru Σ komisi slip lebih dulu dan galatnya menggagalkan posting. `date` =
    tanggal buku jurnal periodik (`periodic_posting.journal_date`); kosong = hari ini. Akun dan arah tidak berubah.

    PY-T1 — baris dibangun dari komponen slip (`payroll_journal_lines`): pendapatan berakun sendiri dan potongan lain
    (Cr akun komponennya) ikut; untuk komponen bawaan saja barisnya sama dengan sebelumnya.
    """
    entity_id = run.get("entity_id")
    period = run.get("period")
    src_id = await payroll_source_id(run)
    existing = await db.journal_entries.find_one(
        {"source_type": "payroll_run", "source_id": src_id, "status": {"$ne": "void"}}, {"_id": 0})
    if existing:
        return safe_doc(existing)
    await seed_default_coa()

    mode = run.get("commission_mode", "accrue_then_settle")
    label = run.get("number", f"PAY-{period}")   # K-09 — payroll memakai awalan PAY- (bukan PR- = Permintaan Pembelian)
    desc = f"Payroll {period} ({label})"
    lines = payroll_journal_lines(slips, mode, entity_id=entity_id or "",
                                  charge_numbers=run.get("_tagihan_antar_pt") or {})
    total_debit = round(sum(l["debit"] for l in lines), 2)
    total_credit = round(sum(l["credit"] for l in lines), 2)
    if abs(total_debit - total_credit) > 0.5:
        raise ValueError(f"Jurnal payroll tidak seimbang: Dr {total_debit:,.0f} ≠ Cr {total_credit:,.0f}")

    return await _insert_entry(
        lines=lines, description=desc, date=date or now_iso(),
        source_type="payroll_run", source_id=src_id, entity_id=entity_id,
        created_by=created_by, source_label=label)


# PY-T4 (PY-11) — bayar gaji tidak lagi menjurnal dari sini: kas keluar `cash_ledger.create_cash(ref_type="payroll_run")`
# berlawan akun pemetaan `sdm.hutang_gaji` menjurnal Dr hutang gaji / Cr kas rekening (`services/hr_payroll_pay.py`).
# `pay_payroll_run`, `assert_payroll_cash_account`, `payroll_cash_accounts` (akun bayar dari kode akun isi permintaan)
# dihapus; jurnal lama `payroll_pay` tetap dibaca (`payroll_source_id`, Jejak Dokumen, label sumber).



# ═════════════════════════════════════════════════════════════════════════════
#  REPORTS — Trial Balance & Account Ledger
# ═════════════════════════════════════════════════════════════════════════════

def _gl_day_end(d: Optional[str]) -> Optional[str]:
    """Gelombang 1 F-6 — as_of tanggal-saja mencakup SELURUH hari itu (konsisten dgn laporan keuangan)."""
    if not d:
        return None
    return d if "T" in d else f"{d}T23:59:59.999999"

async def trial_balance(as_of: Optional[str] = None,
                        scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Neraca saldo: saldo debit/kredit per akun (akun postable yg punya mutasi).

    `scope` = fragmen filter entitas untuk journal_entries (buku terpisah per PT).
    """
    accounts = await db.gl_accounts.find({}, {"_id": 0}).to_list(2000)
    amap = {a["code"]: a for a in accounts}
    q: Dict[str, Any] = {"status": {"$ne": "void"}, **(scope or {})}
    if as_of:
        q["date"] = {"$lte": _gl_day_end(as_of)}
    from services.muat_data import jumlah_per_akun
    agg = await jumlah_per_akun(q)   # W2-021 — semua jurnal, tanpa cap 50.000; G5-D — dijumlah di database

    rows: List[Dict[str, Any]] = []
    tot_debit = tot_credit = 0.0
    for code, v in agg.items():
        acc = amap.get(code, {})
        net = round(v["debit"] - v["credit"], 2)
        nb = acc.get("normal_balance", normal_balance(acc.get("type", "asset")))
        debit_bal = net if net > 0 else 0.0
        credit_bal = -net if net < 0 else 0.0
        rows.append({
            "code": code,
            "name": acc.get("name", code),
            "type": acc.get("type", ""),
            "type_label": TYPE_LABELS.get(acc.get("type", ""), ""),
            "normal_balance": nb,
            "debit": round(v["debit"], 2),
            "credit": round(v["credit"], 2),
            "debit_balance": round(debit_bal, 2),
            "credit_balance": round(credit_bal, 2),
        })
        tot_debit += debit_bal
        tot_credit += credit_bal
    rows.sort(key=lambda r: r["code"])
    return {
        "as_of": as_of or now_iso(),
        "rows": rows,
        "total_debit": round(tot_debit, 2),
        "total_credit": round(tot_credit, 2),
        "balanced": abs(tot_debit - tot_credit) < 0.5,
        "account_count": len(rows),
    }


async def account_ledger(code: str, as_of: Optional[str] = None,
                         scope: Optional[Dict[str, Any]] = None,
                         start: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Buku besar 1 akun: baris jurnal yg menyentuh akun + running balance (per entitas via `scope`).

    PK-43 (UX-13) — `start` (`YYYY-MM-DD`): `lines` hanya mutasi `start ≤ tanggal ≤ as_of`; `opening_balance` = saldo
    sebelum `start` (tanda mengikuti saldo normal akun), `running_balance` berangkat dari saldo awal, `balance` = saldo
    akhir, `period = {start, end}`. Tanpa `start` bentuk jawabannya tetap."""
    acc = await db.gl_accounts.find_one({"code": code}, {"_id": 0})
    if not acc:
        return None
    q: Dict[str, Any] = {"status": {"$ne": "void"}, "lines.account_code": code, **(scope or {})}
    if as_of:
        q["date"] = {"$lte": _gl_day_end(as_of)}
    entries = await db.journal_entries.find(q, {"_id": 0}).to_list(None)   # W2-021 — tanpa cap diam-diam
    nb = acc.get("normal_balance", normal_balance(acc.get("type", "asset")))
    sign = 1 if nb == "debit" else -1

    start = (start or "")[:10]
    flat: List[Dict[str, Any]] = []
    opening = 0.0
    for je in entries:
        for ln in je.get("lines", []):
            if ln.get("account_code") != code:
                continue
            debit = round(float(ln.get("debit", 0) or 0), 2)
            credit = round(float(ln.get("credit", 0) or 0), 2)
            if start and str(je.get("date") or "") < start:   # sebelum rentang → saldo awal
                opening += sign * (debit - credit)
                continue
            flat.append({
                "entry_id": je.get("id"),
                "number": je.get("number"),
                "date": je.get("date"),
                "description": ln.get("description") or je.get("description"),
                "source_type": je.get("source_type"),
                "source_id": je.get("source_id", ""),
                "source_label": je.get("source_label", ""),
                "debit": debit,
                "credit": credit,
            })
    flat.sort(key=lambda r: (r.get("date") or "", r.get("number") or ""))
    opening = round(opening, 2)
    running = opening
    total_debit = total_credit = 0.0
    for r in flat:
        running += sign * (r["debit"] - r["credit"])
        r["running_balance"] = round(running, 2)
        total_debit += r["debit"]
        total_credit += r["credit"]
    flat.reverse()  # terbaru dulu
    out = {
        "account": {"code": acc["code"], "name": acc["name"], "type": acc.get("type"),
                    "type_label": TYPE_LABELS.get(acc.get("type", ""), ""),
                    "normal_balance": nb},
        "lines": flat,
        "total_debit": round(total_debit, 2),
        "total_credit": round(total_credit, 2),
        "balance": round(running, 2),
        "count": len(flat),
    }
    if start:
        out.update({"opening_balance": opening, "period": {"start": start, "end": (as_of or "")[:10]}})
    return out


async def gl_summary(scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """KPI ringkas untuk header GL (per entitas via `scope`)."""
    tb = await trial_balance(scope=scope)
    # G5-D — jumlah jurnal, jumlah anulir, dan jenis sumber dari satu bacaan (dulu tiga kali membaca semua jurnal).
    per = await db.journal_entries.aggregate([
        {"$match": dict(scope or {})}, {"$group": {"_id": {"sumber": "$source_type", "status": "$status"}, "n": {"$sum": 1}}}]).to_list(None)
    voided = sum(r["n"] for r in per if r["_id"].get("status") == "void")
    accounts = await db.gl_accounts.count_documents({})
    # UAT 24 Okt (audit UI tahap 2) — G1-26: KPI menghitung jurnal NON-anulir, daftar jurnal menampilkan semua
    # (termasuk anulir) → 562 vs 563. Jumlah anulir & jenis sumber yang benar-benar ada dikirim supaya layar bisa
    # menyebut selisihnya dan filter sumber tidak hanya Manual/Penjualan/Kas.
    sources = sorted({r["_id"].get("sumber") for r in per} - {None, ""})
    return {
        "journal_count": sum(r["n"] for r in per) - voided,
        "void_count": voided,
        "sources": sources,
        "account_count": accounts,
        "total_debit": tb["total_debit"],
        "total_credit": tb["total_credit"],
        "balanced": tb["balanced"],
    }


# ═════════════════════════════════════════════════════════════════════════════
#  Gelombang 1 F-3 — Rekonsiliasi persediaan (subledger rolls vs GL) + saldo awal
# ═════════════════════════════════════════════════════════════════════════════

#: Ambang PEMBULATAN SEN rekonsiliasi persediaan — SATU angka untuk layar & penjelas
#: selisih (gap iterasi 256: layar memakai 0.01, penjelas memakai Rp 1). KF-T7 (#64) — angkanya pengaturan
#: `finance.rounding_tolerance_rupiah` (bawaan Rp 1, grup), dibaca kedua fungsi di bawah.

#: NILAI satu roll dalam SEN BULAT — SSOT-nya di `services/roll_service` supaya
#: rekonsiliasi, penjelas selisih, dan true-up saldo awal mustahil memakai rumus
#: yang berbeda (gap iterasi 257: uang tidak boleh dijumlahkan sebagai float).
from services.roll_service import roll_value_cents as _roll_value_cents  # noqa: E402

from services.roll_service import PHYSICAL_ROLL_STATUSES  # KN-C05 — satu definisi bersama (termasuk wip/blocked/damaged)

#: P05 rekonsiliasi — roll transfer INTERNAL yang masih di jalan tetap aset pemiliknya (GL tidak
#: bergerak saat transfer satu entitas), jadi subledger nilai persediaan ikut menghitungnya.
OWNED_ROLL_STATUSES = list(PHYSICAL_ROLL_STATUSES) + ["in_transit_transfer"]


#: PK-29 (IV-05/IV-09) — kebutuhan akun persediaan; saldo buku besar dibaca dari SEMUA akun yang pernah dipetakan untuk
#: kebutuhan ini di PT itu (`gl_mapping_service.known_codes(…, entity_id)`), bukan kode tetap 1-1300.
INVENTORY_ACCOUNT_KEY = "persediaan.persediaan"
#: Jurnal yang TIDAK dihitung sebagai "transaksi persediaan": jurnal saldo awal itu sendiri dan pembaliknya.
OPENING_SOURCES = ("inventory_opening", "inventory_opening_reversal",
                   "inventory_opening_cost", "inventory_opening_cost_reversal")   # GUDANG-1 — harga pokok stok awal yang menyusul
ROLL_VALUE_FIELDS = {"_id": 0, "length_remaining": 1, "unit_cost": 1, "base_unit_cost": 1}


class TrueupNotAllowed(ValueError):
    """PK-29 (K-06) — true-up ditolak karena PT sudah punya transaksi persediaan (router → 409)."""


async def _inventory_codes(entity_id: str) -> List[str]:
    from services import gl_mapping_service as _glm
    return [c for c in await _glm.known_codes(INVENTORY_ACCOUNT_KEY, entity_id) if c]


async def accounts_balance_cents(codes: List[str], entity_id: str, as_of: str = "") -> int:
    """PK-29 (IV-05) — saldo (debit − kredit) dalam SEN BULAT untuk baris berakun ∈ `codes` pada jurnal tidak-void PT
    itu. Satu agregasi di database; baris dikelompokkan per pasangan (debit, kredit) lalu tiap nominal dibulatkan ke sen
    lewat satu fungsi (`core_utils.to_cents`, `02` D5) — Σ round(debit × 100) − Σ round(credit × 100).
    PK-43 — `as_of` (`YYYY-MM-DD`, opsional): hanya jurnal bertanggal sampai akhir hari itu."""
    codes = [c for c in codes or [] if c]
    if not codes or not entity_id:
        return 0
    match: Dict[str, Any] = {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": codes}}
    if as_of:
        match["date"] = {"$lte": _gl_day_end(as_of)}
    pipe = [{"$match": match},
            {"$unwind": "$lines"},
            {"$match": {"lines.account_code": {"$in": codes}}},
            {"$group": {"_id": {"d": "$lines.debit", "c": "$lines.credit"}, "n": {"$sum": 1}}}]
    total = 0
    async for g in db.journal_entries.aggregate(pipe):
        k = g.get("_id") or {}
        total += int(g.get("n") or 0) * (to_cents(float(k.get("d") or 0)) - to_cents(float(k.get("c") or 0)))
    return total


async def _q_roll_di_buku(entity_id: str) -> Dict[str, Any]:
    """Roll yang nilainya masih tercatat di akun persediaan PT ini. P1-A — termasuk yang ditolak QC dan sudah dipisah untuk pemasoknya
    (`returned_supplier`), selama retur belinya belum disahkan: jurnal pengurangnya baru terbit saat disahkan (`gl_status` retur terisi).
    Dulu roll itu langsung hilang dari nilai stok, sehingga daftar periksa menyebut selisih sebesar nilainya."""
    menunggu = await db.purchase_returns.distinct("id", {
        "entity_id": entity_id, "source": "qc_reject", "gl_status": {"$in": [None, ""]}, "status": {"$nin": ["rejected", "cancelled"]}})
    milik: Dict[str, Any] = {"status": {"$in": OWNED_ROLL_STATUSES}}
    return {"owner_entity_id": entity_id,
            **({"$or": [milik, {"status": "returned_supplier", "returned_ref.id": {"$in": menunggu}}]} if menunggu else milik)}


async def _owned_rolls_value_cents(entity_id: str) -> int:
    """Nilai roll milik PT berstatus persediaan (`_q_roll_di_buku`) dalam sen — kursor tanpa batas (`02` D4, GL-13);
    nilai per roll dari SATU fungsi `roll_service.roll_value_cents` (`02` D5)."""
    total = 0
    async for r in db.inventory_rolls.find(await _q_roll_di_buku(entity_id), ROLL_VALUE_FIELDS):
        total += _roll_value_cents(r)
    return total


def _pt_text(name: str) -> str:
    """"PT {nama}" tanpa menggandakan bentuk badan usaha yang sudah tertulis di nama ("PT Uji", "CV Kanda")."""
    n = (name or "").strip()
    return n if re.match(r"^(PT|CV|UD|Koperasi|Yayasan)\.?\s", n, re.IGNORECASE) else f"PT {n}"


async def _has_inventory_transactions(entity_id: str, codes: List[str]) -> bool:
    """Ada jurnal tidak-void PT itu yang menyentuh akun persediaannya selain jurnal saldo awal (`OPENING_SOURCES`)?
    Pembalik manual (`reversal`) atas jurnal saldo awal ikut dianggap bagian saldo awal."""
    if not codes:
        return False
    async for je in db.journal_entries.find(
            {"entity_id": entity_id, "status": {"$ne": "void"}, "lines.account_code": {"$in": codes},
             "source_type": {"$nin": list(OPENING_SOURCES)}},
            {"_id": 0, "source_type": 1, "ref": 1}):
        asal = ((je.get("ref") or {}).get("reverses_entry_id") or "") if je.get("source_type") == "reversal" else ""
        if asal and await db.journal_entries.find_one(
                {"id": asal, "source_type": {"$in": list(OPENING_SOURCES)}}, {"_id": 0, "id": 1}):
            continue
        return True
    return False


async def assert_trueup_allowed(entity_id: str, *, entity_name: Optional[str] = None,
                                codes: Optional[List[str]] = None) -> None:
    """PK-29 (K-06) — bila `inventory.trueup_hanya_saldo_awal` benar untuk PT ini DAN PT sudah punya jurnal persediaan
    selain saldo awal → `TrueupNotAllowed` (pesan siap tampil). Pengaturan salah → lolos (perilaku sebelum PK-29).
    G1-I — PT yang pernah bermode adaptasi dan belum bersaldo awal tetap boleh SEKALI (`saldo_awal_pertama`).
    Dipanggil endpoint true-up dan baris rekonsiliasi (`trueup_allowed`); `post_inventory_opening_balance` (skrip impor
    stok awal, seed) tidak menegakkannya. `entity_name`/`codes` opsional (sudah dibaca pemanggil)."""
    from services.config_resolver import value_of
    if not await value_of("inventory.trueup_hanya_saldo_awal", {"entity_id": entity_id}):
        return
    if codes is None:
        codes = await _inventory_codes(entity_id)
    if not await _has_inventory_transactions(entity_id, codes):
        return
    from services.adaptasi_service import saldo_awal_pertama
    if await saldo_awal_pertama(entity_id):   # G1-I — keluar dari mode adaptasi: saldo awal pertama selalu boleh
        return
    if entity_name is None:
        ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "name": 1, "legal_name": 1}) or {}
        entity_name = ent.get("legal_name") or ent.get("name") or entity_id
    raise TrueupNotAllowed(
        f"True-up persediaan hanya untuk pengisian saldo awal. {_pt_text(entity_name)} sudah punya transaksi "
        "persediaan; telusuri selisihnya lewat \"Jelaskan selisih\" lalu koreksi dokumennya.")


async def _trueup_block_reason(entity_id: str, entity_name: str, codes: List[str]) -> str:
    """Alasan true-up ditolak untuk PT ini (kosong = boleh) — aturan yang SAMA dengan endpoint."""
    try:
        await assert_trueup_allowed(entity_id, entity_name=entity_name, codes=codes)
    except TrueupNotAllowed as exc:
        return str(exc)
    return ""


async def inventory_reconciliation(entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Banding nilai persediaan fisik (Σ roll × unit_cost) vs saldo buku besar akun persediaan, PER PT.

    `entity_ids` = PT yang dibaca (endpoint: penugasan pengguna); `None` = semua PT (skrip, penjaga data, pengingat).

    AMBANG PEMBULATAN (2026-06c, gap iterasi 256): nilai roll disimpan sebagai float, jadi Σ-nya bisa meninggalkan residu
    sen — `inventory_drift_explain()` menggolongkan selisih ≤ ambang sebagai "pembulatan sen"; layar memakai ambang yang
    SAMA yang dikirim dari sini (INV-HOME-01).

    PK-29: saldo buku besar = `accounts_balance_cents(known_codes("persediaan.persediaan", PT), PT)` (IV-05); nilai roll
    dari kursor tanpa batas (GL-13); `reconciled` per baris dan tingkat atas = SEMUA baris sinkron (IV-09) — PT A lebih
    dan PT B kurang dengan jumlah sama tidak lagi "sinkron". `total_difference` (jumlah aljabar) dipertahankan;
    `total_abs_difference` = Σ |selisih|. `trueup_allowed`/`trueup_blocked_reason` = aturan K-06 (`assert_trueup_allowed`).
    """
    from services.adaptasi_service import saldo_awal_pertama
    from services.nilai_pengaturan import nilai
    toleransi = float(await nilai("finance.rounding_tolerance_rupiah"))   # KF-T7
    tol_cents = to_cents(toleransi)
    q: Dict[str, Any] = {} if entity_ids is None else {"id": {"$in": [e for e in entity_ids if e]}}
    ents = [e async for e in db.business_entities.find(q, {"_id": 0, "id": 1, "name": 1, "legal_name": 1})]
    rows: List[Dict[str, Any]] = []
    for e in ents:
        name = e.get("legal_name") or e.get("name") or e["id"]
        codes = await _inventory_codes(e["id"])
        sub_cents = await _owned_rolls_value_cents(e["id"])
        gl_cents = await accounts_balance_cents(codes, e["id"])
        diff_cents = sub_cents - gl_cents
        alasan = await _trueup_block_reason(e["id"], name, codes)
        rows.append({"entity_id": e["id"], "entity_name": name,
                     "subledger_value": from_cents(sub_cents), "gl_balance": from_cents(gl_cents),
                     "difference": from_cents(diff_cents),
                     "rounding_only": bool(0 < abs(diff_cents) <= tol_cents),
                     "reconciled": abs(diff_cents) <= tol_cents,
                     "inventory_accounts": codes,
                     "saldo_awal_pertama": await saldo_awal_pertama(e["id"]),   # G1-I — keluar dari mode adaptasi
                     "trueup_allowed": not alasan, "trueup_blocked_reason": alasan})
    out_of_sync = sum(1 for r in rows if not r["reconciled"])
    return {"rows": rows,
            "total_difference": from_cents(sum(to_cents(r["difference"]) for r in rows)),
            "total_abs_difference": from_cents(sum(abs(to_cents(r["difference"])) for r in rows)),
            "rows_out_of_sync": out_of_sync,
            "roll_statuses": list(OWNED_ROLL_STATUSES),   # status roll yang dinilai (layar menampilkannya, `02` L6)
            "rounding_tolerance": toleransi,
            "reconciled": out_of_sync == 0,
            "as_of": now_iso()}


#: PK-27 — roll yang sudah dihapus-buku (scrap retur, jurnal `inventory_writeoff` belum dibalik) memang bernilai 0;
#: bukan "roll berbiaya 0" yang perlu diperbaiki datanya. G1-I — scrap di PT mode adaptasi (tanpa jurnal) sama.
WRITEOFF_ACTIVE: Dict[str, Any] = {"$or": [{"writeoff_je_id": {"$nin": [None, ""]}}, {"writeoff_tanpa_jurnal": True}],
                                   "writeoff_reversed": {"$ne": True}}


async def zero_cost_rolls(entity_ids: List[str], *, page: int = 1, page_size: int = 50, q: str = "") -> Dict[str, Any]:
    """PK-27 (IV-07) — daftar berhalaman roll berbiaya 0 per PT (`GET /api/gl/zero-cost-rolls`).

    `in_stock`: roll berstatus persediaan (`OWNED_ROLL_STATUSES`), sisa > 0, `unit_cost` dan `base_unit_cost` 0/kosong,
    bukan roll yang sudah dihapus-buku. `shipped`: baris potret `shipments.rolls[]` ber-`unit_cost` 0 pada surat jalan
    yang tidak batal (HPP-nya nol). Jumlah total dari kueri (`02` D4), bukan dari halaman. `q` (cek layar 15 Nov, KN_37
    butir cari) menyaring nomor roll / nama barang di daftar gudang dan nomor roll / surat jalan / pesanan di daftar
    terkirim, di server (berlaku untuk jumlah dan halaman)."""
    page, page_size = max(1, int(page or 1)), min(max(1, int(page_size or 50)), 200)
    skip = (page - 1) * page_size
    ids = [e for e in entity_ids if e]
    from services.harga_pokok_roll import tanpa_harga   # GUDANG-1 — satu saringan dengan Harga Pokok Stok
    q_roll: Dict[str, Any] = tanpa_harga(ids)
    cari = re.escape((q or "").strip())
    if cari:
        from services.cari_dokumen import id_barang
        pids = await id_barang(q)
        q_roll["$and"].append({"$or": [{"roll_no": {"$regex": cari, "$options": "i"}}, {"product_id": {"$in": pids}}]})
    total_roll = await db.inventory_rolls.count_documents(q_roll)
    rows = await (db.inventory_rolls.find(q_roll, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1,
                                                   "owner_entity_id": 1, "length_remaining": 1, "status": 1})
                  .sort([("roll_no", 1), ("id", 1)]).skip(skip).limit(page_size).to_list(page_size))
    names = {p["id"]: p.get("name") or p["id"] async for p in db.products.find(
        {"id": {"$in": list({r.get("product_id") for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    in_stock = [{"roll_id": r["id"], "roll_no": r.get("roll_no") or "", "product_name": names.get(r.get("product_id"), ""),
                 "entity_id": r.get("owner_entity_id", ""), "length_remaining": float(r.get("length_remaining") or 0),
                 "status": r.get("status", "")} for r in rows]
    base = [{"$match": {"entity_id": {"$in": ids}, "status": {"$nin": list(SHIPMENT_DEAD)},
                        "rolls.unit_cost": {"$in": [0, None]}}},
            {"$unwind": "$rolls"}, {"$match": {"rolls.unit_cost": {"$in": [0, None]}}}]
    base += [{"$lookup": {"from": "inventory_rolls", "localField": "rolls.roll_id", "foreignField": "id", "as": "_bs"}},
             {"$match": {"_bs.bs_nilai": {"$exists": False}}}]   # BSK — karung/roll BS terjual sengaja bernilai 0
    if cari:
        rids = [x["id"] async for x in db.inventory_rolls.find({"roll_no": {"$regex": cari, "$options": "i"}},
                                                                {"_id": 0, "id": 1})]
        base.append({"$match": {"$or": [{"shipment_no": {"$regex": cari, "$options": "i"}},
                                        {"order_number": {"$regex": cari, "$options": "i"}},
                                        {"rolls.roll_id": {"$in": rids}}]}})
    hit = await db.shipments.aggregate(base + [{"$group": {"_id": None, "n": {"$sum": 1}}}]).to_list(1)
    total_ship = int((hit[0] if hit else {}).get("n") or 0)
    srows = await db.shipments.aggregate(base + [
        {"$sort": {"created_at": -1, "id": 1}}, {"$skip": skip}, {"$limit": page_size},
        {"$project": {"_id": 0, "shipment_no": 1, "order_number": 1, "entity_id": 1, "created_at": 1,
                      "roll_id": "$rolls.roll_id", "length": "$rolls.length"}}]).to_list(page_size)
    nos = {r["id"]: r.get("roll_no") or "" async for r in db.inventory_rolls.find(
        {"id": {"$in": [x.get("roll_id") for x in srows if x.get("roll_id")]}}, {"_id": 0, "id": 1, "roll_no": 1})}
    shipped = [{"shipment_no": x.get("shipment_no", ""), "order_number": x.get("order_number", ""),
                "roll_no": nos.get(x.get("roll_id"), "") or x.get("roll_id", ""),
                "length": float(x.get("length") or 0), "shipped_at": x.get("created_at", ""),
                "entity_id": x.get("entity_id", "")} for x in srows]
    return {"in_stock": {"items": in_stock, "total": total_roll},
            "shipped": {"items": shipped, "total": total_ship}, "page": page, "page_size": page_size}


def _roll_ref(roll: Dict[str, Any]) -> Dict[str, Any]:
    """ALAMAT sebuah tuduhan selisih: roll mana, dokumen mana, layar mana.

    KENAPA ADA (2026-06): penjelas selisih sudah bisa berkata "Roll RTN-00001 bernilai
    Rp 900.000", tetapi kalimat itu berhenti sebagai TEKS — orang yang membacanya masih
    harus mencari roll itu sendiri di layar lain. Dengan alamat ini setiap dugaan
    penyebab bisa diklik sampai ke dokumennya (`kind` = apa yang dibuka, `q` = kata
    kunci pencariannya, `view` = layar tujuan bila pengguna ingin pindah).
    """
    acq = roll.get("acquired") or {}
    return {"kind": "roll", "id": roll.get("id", ""),
            "number": roll.get("roll_no") or "", "q": roll.get("roll_no") or "",
            "view": "inventory-rolls",
            "source_ref_id": acq.get("ref_id", ""),
            "source_via": acq.get("via") or roll.get("origin_type") or ""}


# UAT 24 Okt (audit UI tahap 2) — G1-07: kalimat penjelas selisih dulu memuat kode mentah ("Roll dengan asal
# 'cycle_count_found'", "Tidak ada jurnal goods_receipt / landed_cost"). Padanan frontend: finance/glSourceLabels.js.
ROLL_ORIGIN_LABEL: Dict[str, str] = {
    "initial": "Saldo awal", "inbound": "Barang masuk (penerimaan PO)", "transfer": "Transfer antar-PT",
    "production_output": "Hasil produksi", "subcon_receipt": "Terima dari makloon",
    "subcon_receipt_byproduct": "Hasil sampingan makloon", "return": "Retur penjualan",
    "cycle_count_found": "Temuan stock opname", "cut": "Hasil potong roll", "split": "Pecahan roll",
    "pod_auto": "Konfirmasi terima otomatis", "tidak tercatat": "Asal tidak tercatat",
    "manual_receipt": "Barang Masuk Manual",
}
JOURNAL_SOURCE_LABEL: Dict[str, str] = {
    "inventory_opening": "Saldo Awal Persediaan", "goods_receipt": "Penerimaan Barang", "landed_cost": "Biaya Masuk",
    "interco_transaction": "Antar-PT", "interco_return": "Retur Antar-PT", "production_output": "Hasil Produksi",
    "subcon_receipt": "Terima dari Makloon", "subcon_issue": "Kirim ke Makloon",
    # Gabung G6-B (MK-2): label buku besar untuk tiga jenis jurnal makloon baru.
    "subcon_invoice_variance": "Selisih Faktur Jasa Makloon", "makloon_susut_abnormal": "Susut Makloon di Atas Toleransi",
    "subcon_tutup_kiriman": "Tutup Langkah Makloon per Kiriman", "sales_return": "Retur Penjualan",
    "shipment_cogs": "HPP Kirim", "sales_cogs": "HPP Penjualan", "cycle_count_variance": "Selisih Stok Opname",
    "inventory_writeoff": "Hapus Persediaan", "purchase_return": "Retur Pembelian", "vendor_bill": "Tagihan Supplier",
    "manual": "Manual", "reversal": "Pembalik", "rnd_sample_issue": "Pemakaian Sample R&D",
    "return_cutloss": "Rugi Retur (cut-loss)", "return_grade_impairment": "Penurunan Grade Retur",
    "inter_company_transfer": "Transfer Antar-PT", "tanpa sumber": "Tanpa sumber",
    # PK-36 — sumber jurnal otomatis yang menyentuh akun kontrol disebut di pesan tolak pembalikan manual (padanan
    # frontend glSourceLabels.js).
    "cash_transaction": "Kas", "interco_settlement": "Pelunasan Antar-PT", "interco_loan": "Pinjaman Antar-PT",
    "interco_loan_repayment": "Cicilan Pinjaman Antar-PT", "ar_receipt_deposit": "Penerimaan Piutang",
    "sales_order": "Penjualan", "shipment_revenue": "Pendapatan Kirim", "contra_bon_deduction": "Potongan Kontrabon",
    "amendment_credit_note": "Nota Kredit Koreksi", "return_logistics": "Ongkir Retur",
    "suspense_reclass": "Reklas Akun Penampung", "finance_case": "Kasus Keuangan",
    "finance_case_reversal": "Pembalik Kasus Keuangan",   # P1-F
    "grir_clearing": "Kliring GR/IR",   # PK-28
    "cash_holding": "Titipan Tunai Sales", "cash_holding_reversal": "Pembalik Titipan Tunai",   # PM-T4
    "pindah_saldo_kas": "Pindah Saldo Kas per Rekening",   # Kas & Bank 1 (Tugas 3)
    "pindah_uang_muka_pemasok": "Pindah Saldo Uang Muka Pemasok",   # Kas & Bank 4 (Tugas 3/4b)
    "uang_muka_pemakaian": "Pemakaian Uang Muka Pemasok",   # G5-B — potongan tagihan/faktur jasa, jaminan hangus
    "uang_muka_pemakaian_reversal": "Pembalik Pemakaian Uang Muka Pemasok",   # G5-B putaran 1 — potongan dibatalkan
}
JOURNAL_SOURCE_LABEL["return_transit_landing"] = "Retur Tiba di Gudang (Persediaan Dalam Perjalanan)"   # RQC
# RQC-T5 — roll retur qc2 hilang di perjalanan + pembalik jurnal transit saat penyelesaian qc2 dibalik
JOURNAL_SOURCE_LABEL["return_transit_loss"] = "Retur Hilang di Perjalanan (Penghapusan Persediaan)"
JOURNAL_SOURCE_LABEL["return_transit_landing_reversal"] = "Pembalik Retur Tiba di Gudang"
JOURNAL_SOURCE_LABEL["return_transit_loss_reversal"] = "Pembalik Retur Hilang di Perjalanan"
# RQC-T6 — biaya kiriman retur ke Rancamalang (manifes) + pembaliknya saat biaya diubah
JOURNAL_SOURCE_LABEL["return_manifest"] = "Biaya Kiriman Retur"
JOURNAL_SOURCE_LABEL["return_manifest_reversal"] = "Pembalik Biaya Kiriman Retur"
# G1-I — sumber jurnal yang menyentuh akun persediaan, tampil di rincian saldo awal dan penjelas selisih
JOURNAL_SOURCE_LABEL.update({
    "repair_order": "Perbaikan", "repair_order_reklas": "Ongkos Perbaikan Menunggu Faktur", "inventory_writeoff_reversal": "Pembalik Hapus Persediaan",
    "bs_penurunan_mutu": "Penurunan Nilai BS", "bs_penghapusan": "Penghapusan BS",
    "inventory_opening_cost": "Harga Pokok Stok Awal", "inventory_opening_cost_reversal": "Pembatalan Harga Pokok Stok Awal"})
# RQC-T8 — koreksi panjang hasil QC saat nasib barang retur qc2 diterapkan
JOURNAL_SOURCE_LABEL["return_qc_qty_adjust"] = "Koreksi Panjang Hasil QC Retur"


def _human_code(code: Any) -> str:
    t = str(code or "").replace("_", " ").strip()
    return t[:1].upper() + t[1:] if t else "—"


def roll_origin_label(code: Any) -> str:
    return ROLL_ORIGIN_LABEL.get(str(code or ""), _human_code(code))


def journal_source_label(code: Any) -> str:
    return JOURNAL_SOURCE_LABEL.get(str(code or ""), _human_code(code))


async def inventory_drift_explain(entity_id: str) -> Dict[str, Any]:
    """PENJELAS SELISIH persediaan (lanjutan INV-GL-DRIFT, 2026-06).

    KENAPA ADA: layar rekonsiliasi bisa berkata "berselisih Rp 900.000" tetapi tidak
    bisa berkata **di mana**. Satu-satunya tombol yang tersedia lalu berupa true-up —
    menyamakan angka tanpa tahu penyebabnya, yang artinya cacat aslinya tetap hidup dan
    akan melahirkan selisih berikutnya. Modul ini tidak MENEBAK: ia memecah kedua sisi
    memakai field yang benar-benar ada di dokumennya, lalu menaruhnya berdampingan.

    Sisi FISIK dari koleksi `inventory_rolls` (`acquired.via` → asal barang), dipotong
    dengan status & rumus nilai yang SAMA dengan `inventory_reconciliation()` supaya
    totalnya tak mungkin berbeda dari angka di layar. Sisi GL dari baris jurnal
    berakun persediaan PT itu (`journal_entries.lines`), dikelompokkan per `source_type`.

    PK-29 — akun persediaan = `known_codes("persediaan.persediaan", PT)` (bukan kode tetap 1-1300) dan saldo dari
    `accounts_balance_cents`; roll dibaca lewat kursor tanpa batas (GL-13) dalam satu putaran (yang perlu diingat hanya
    roll terbesar per asal, contoh roll ber-HPP nol, dan tiga roll terbaru), putaran kedua hanya untuk mencari roll yang
    nilainya persis sebesar selisih.
    """
    from services.nilai_pengaturan import nilai
    toleransi = float(await nilai("finance.rounding_tolerance_rupiah"))   # KF-T7 — sama dengan rekonsiliasi
    ent = await db.business_entities.find_one(
        {"id": entity_id}, {"_id": 0, "id": 1, "name": 1, "legal_name": 1}) or {}
    roll_q = await _q_roll_di_buku(entity_id)
    roll_fields = {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "unit_cost": 1,
                   "base_unit_cost": 1, "acquired": 1, "origin_type": 1}

    per_origin: Dict[str, Dict[str, Any]] = {}
    zero_cost: Dict[str, Any] = {"count": 0, "length": 0.0, "examples": []}
    #: Roll TERBESAR per asal & roll ber-HPP nol pertama — dipakai sebagai ALAMAT
    #: tuduhan (lihat `_roll_ref`): satu klik harus sampai ke dokumennya, bukan
    #: berhenti di kategori.
    biggest_per_origin: Dict[str, Dict[str, Any]] = {}
    zero_cost_ref: Optional[Dict[str, Any]] = None
    subledger_cents = 0
    #: tiga roll paling baru masuk (tanggal turun; tanggal sama → urutan baca) — pengganti `sorted(rolls)[:3]`
    terbaru_rolls: List[Tuple[str, int, Dict[str, Any]]] = []
    i = -1
    async for r in db.inventory_rolls.find(roll_q, roll_fields):
        i += 1
        tgl = str((r.get("acquired") or {}).get("date") or "")
        terbaru_rolls = sorted(terbaru_rolls + [(tgl, i, r)], key=lambda x: (x[0], -x[1]), reverse=True)[:3]
        via = str(((r.get("acquired") or {}).get("via")
                   or r.get("origin_type") or "tidak tercatat"))
        # Nilai roll = SEN BULAT dari SSOT yang sama dengan rekonsiliasi (roll_service).
        value_cents = _roll_value_cents(r)
        value = from_cents(value_cents)
        subledger_cents += value_cents
        slot = per_origin.setdefault(via, {"origin": via, "rolls": 0, "value": 0.0,
                                           "value_cents": 0})
        slot["rolls"] += 1
        slot["value_cents"] += value_cents
        slot["value"] = from_cents(slot["value_cents"])
        if value > float((biggest_per_origin.get(via) or {}).get("value") or 0):
            biggest_per_origin[via] = {"roll": r, "value": value}
    # GUDANG-1 — saringan yang sama dengan Harga Pokok Stok (`harga_pokok_roll.tanpa_harga`), termasuk PK-27 (scrap) dan BS bernilai 0
    from services.harga_pokok_roll import tanpa_harga
    async for r in db.inventory_rolls.find(tanpa_harga([entity_id]), roll_fields).sort([("roll_no", 1), ("id", 1)]):
        zero_cost["count"] += 1
        zero_cost["length"] = round(zero_cost["length"] + float(r.get("length_remaining") or 0), 2)
        if len(zero_cost["examples"]) < 5:
            zero_cost["examples"].append(r.get("roll_no") or "(tanpa nomor)")
        zero_cost_ref = zero_cost_ref or _roll_ref(r)

    gl_by_source: Dict[str, float] = {}
    inv_codes = await _inventory_codes(entity_id)
    inv_account = await account_for(INVENTORY_ACCOUNT_KEY, entity_id)   # akun yang dipakai jurnal baru PT ini
    async for je in db.journal_entries.find(
            {"entity_id": entity_id, "lines.account_code": {"$in": inv_codes},
             "status": {"$ne": "void"}},
            {"_id": 0, "source_type": 1, "lines": 1}):
        for line in je.get("lines", []):
            if line.get("account_code") not in inv_codes:
                continue
            key = str(je.get("source_type") or "tanpa sumber")
            gl_by_source[key] = round(
                gl_by_source.get(key, 0.0)
                + float(line.get("debit") or 0) - float(line.get("credit") or 0), 2)

    gl_cents = await accounts_balance_cents(inv_codes, entity_id)
    gl_balance = from_cents(gl_cents)
    subledger = from_cents(subledger_cents)
    difference = from_cents(subledger_cents - gl_cents)

    #: Asal barang → jenis jurnal yang SEHARUSNYA menemaninya. Dipakai hanya untuk
    #: menuduh "asal ini tidak punya jurnal pasangan", bukan untuk menghitung angka.
    expected = {
        "initial": ("inventory_opening", "inventory_opening_cost"),
        "inbound": ("goods_receipt", "landed_cost"),
        "transfer": ("interco_transaction", "interco_return"),
        "production_output": ("production_output",),
        "subcon_receipt": ("subcon_receipt",),
        "subcon_receipt_byproduct": ("subcon_receipt",),
        "return": ("sales_return", "interco_return"),
        "manual_receipt": ("inventory_opening", "inventory_opening_cost"),   # G1-I — Barang Masuk Manual hanya ada di mode adaptasi
    }
    suspects: List[Dict[str, Any]] = []
    # G1-I — stok yang dicatat dalam mode adaptasi sejak saldo awal terakhir memang belum masuk buku: disebut pertama.
    saldo_awal = await db.journal_entries.find_one(
        {"entity_id": entity_id, "source_type": "inventory_opening", "status": {"$ne": "void"},
         "reversed": {"$ne": True}}, {"_id": 0, "created_at": 1}, sort=[("created_at", -1)]) or {}
    q_adaptasi = {"owner_entity_id": entity_id, "adaptasi": True,
                  **({"timestamp": {"$gt": saldo_awal["created_at"]}} if saldo_awal.get("created_at") else {})}
    n_adaptasi = await db.inventory_movements.count_documents(q_adaptasi) if abs(difference) > toleransi else 0
    if n_adaptasi:
        from services import adaptasi_service as _ads
        suspects.append({
            "kind": "mode_adaptasi", "value": difference,
            "label": f"{n_adaptasi} mutasi stok dicatat dalam mode adaptasi (tanpa jurnal)",
            "hint": (_ads.SALDO_AWAL_BELUM if not saldo_awal else
                     "Mutasi itu dicatat sesudah saldo awal persediaan, jadi nilainya belum masuk buku. Bahas "
                     "koreksinya dengan akuntan.")})
    #: Roll yang nilainya PERSIS sebesar selisih adalah petunjuk terkuat yang bisa
    #: diberikan tanpa menebak: ia menunjuk satu dokumen untuk diperiksa, bukan kategori.
    if abs(difference) > 1:
        async for r in db.inventory_rolls.find(roll_q, roll_fields):
            cost = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
            nilai = round(float(r.get("length_remaining", 0) or 0) * cost, 2)
            if nilai <= 0 or abs(nilai - abs(difference)) > 1:
                continue
            if n_adaptasi and await db.inventory_movements.find_one({**q_adaptasi, "roll_id": r["id"]},
                                                                    {"_id": 0, "id": 1}):
                continue
            acq = r.get("acquired") or {}
            suspects.append({
                "kind": "nilai_cocok_selisih", "value": nilai,
                "label": (f"Roll {r.get('roll_no') or '(tanpa nomor)'} bernilai "
                          f"{rupiah(nilai)} — PERSIS sebesar selisihnya"),
                "hint": (f"Masuk lewat {roll_origin_label(acq.get('via') or r.get('origin_type') or '—')}"
                         f" (dokumen {acq.get('ref_id') or '—'}, "
                         f"{str(acq.get('date') or '')[:10]}). Barangnya ada di gudang "
                         f"tetapi nilainya tidak pernah berjurnal ke {inv_account} — periksa "
                         "dokumen itu dulu, jangan langsung true-up."),
                "ref": _roll_ref(r)})
            break
    for slot in sorted(per_origin.values(), key=lambda s: -s["value"]):
        srcs = expected.get(slot["origin"])
        if not srcs:
            suspects.append({
                "kind": "asal_tak_dikenal", "value": slot["value"],
                "label": f"Roll dengan asal {roll_origin_label(slot['origin'])} ({slot['rolls']} roll)",
                "hint": "Asal ini belum punya pasangan jenis jurnal yang diketahui — "
                        "periksa pembuat roll-nya sebelum true-up.",
                "ref": _roll_ref((biggest_per_origin.get(slot["origin"]) or {}).get("roll") or {})})
            continue
        if slot["value"] > 0 and not any(abs(gl_by_source.get(s, 0.0)) > 0 for s in srcs):
            suspects.append({
                "kind": "tanpa_jurnal", "value": slot["value"],
                "label": (f"Barang dari {roll_origin_label(slot['origin'])} bernilai "
                          f"{rupiah(slot['value'])} ({slot['rolls']} roll)"),
                "hint": f"Tidak ada jurnal {' / '.join(journal_source_label(x) for x in srcs)} di buku ini — "
                        "barangnya masuk gudang tanpa jurnal pasangannya.",
                "ref": _roll_ref((biggest_per_origin.get(slot["origin"]) or {}).get("roll") or {})})
    if zero_cost["count"]:
        suspects.append({
            "kind": "roll_tanpa_hpp", "value": 0.0,
            "label": f"{zero_cost['count']} roll aktif tanpa HPP "
                     f"({zero_cost['length']:,.0f} unit)".replace(",", "."),
            "hint": "Roll ber-HPP nol membuat nilai FISIK lebih kecil dari GL. "
                    f"Contoh: {', '.join(zero_cost['examples'])}. Diisi di Buku Besar, Harga Pokok Stok; roll dari "
                    "pembelian, makloon, dan produksi mengikuti harga dokumennya.",
            "ref": zero_cost_ref or {}})
    opening = gl_by_source.get("inventory_opening", 0.0)
    if opening:
        last_trueup = await db.journal_entries.find_one(
            {"entity_id": entity_id, "source_type": "inventory_opening",
             "status": {"$ne": "void"}},
            {"_id": 0, "id": 1, "number": 1}, sort=[("date", -1)]) or {}
        suspects.append({
            "kind": "true_up_sebelumnya", "value": opening,
            "label": f"GL sudah pernah disamakan manual (true-up) {rupiah(opening)}",
            "hint": "Bagian ini bukan hasil transaksi — ia hasil penyesuaian orang. "
                    "Lihat riwayat true-up untuk dasarnya.",
            "ref": {"kind": "journal", "id": last_trueup.get("id", ""),
                    "number": last_trueup.get("number", ""),
                    "q": last_trueup.get("number", ""), "view": "general-ledger",
                    "source_type": "inventory_opening"}})
    by_source_total = round(sum(gl_by_source.values()), 2)
    if abs(by_source_total - gl_balance) > 0.01:
        suspects.append({
            "kind": "jurnal_di_luar_rincian", "value": round(gl_balance - by_source_total, 2),
            "label": "Ada saldo GL yang tidak terwakili rincian sumber di atas",
            "hint": "Kemungkinan jurnal manual/anulir yang bentuknya berbeda — buka Buku "
                    f"Besar akun {inv_account}.",
            "ref": {"kind": "account", "id": inv_account, "number": inv_account,
                    "q": inv_account, "view": "general-ledger"}})
    if 0 < abs(difference) <= toleransi:
        suspects.append({
            "kind": "pembulatan", "value": difference,
            "label": f"Selisihnya paling banyak {rupiah(toleransi)} — pembulatan sen",
            "hint": "Tidak perlu true-up; ambang peringatan sudah menyaringnya."})
    # Selisih yang MASIH belum tertunjuk tidak boleh berakhir tanpa arah: sebutkan
    # roll yang paling baru masuk supaya ada dokumen konkret untuk diperiksa.
    tertunjuk = {"tanpa_jurnal", "nilai_cocok_selisih", "roll_tanpa_hpp", "pembulatan", "mode_adaptasi"}
    if abs(difference) > toleransi and not any(s["kind"] in tertunjuk for s in suspects):
        terbaru_rolls = [r for _, _, r in terbaru_rolls]
        terbaru = [{"roll_no": r.get("roll_no") or "(tanpa nomor)",
                    "via": ((r.get("acquired") or {}).get("via")
                            or r.get("origin_type") or "—"),
                    "date": str((r.get("acquired") or {}).get("date") or "")[:10],
                    "value": round(float(r.get("length_remaining", 0) or 0)
                                   * float(r.get("unit_cost")
                                           or r.get("base_unit_cost") or 0), 2)}
                   for r in terbaru_rolls]
        suspects.append({
            "kind": "selisih_belum_terjelaskan", "value": difference,
            "label": f"{rupiah(difference)} belum bisa ditunjuk ke satu kategori",
            "hint": "Roll yang paling baru masuk: "
                    + " · ".join(f"{t['roll_no']} {rupiah(t['value'])} ({roll_origin_label(t['via'])}, "
                                 f"{t['date']})" for t in terbaru)
                    + ". Periksa dokumen sumbernya sebelum true-up.",
            "ref": _roll_ref(terbaru_rolls[0]) if terbaru_rolls else {}})

    return {
        "entity_id": entity_id,
        "entity_name": ent.get("legal_name") or ent.get("name") or entity_id,
        "subledger_value": subledger, "gl_balance": gl_balance, "difference": difference,
        "inventory_accounts": inv_codes,   # PK-29 — akun yang dibaca (sama dengan baris rekonsiliasi)
        "physical_by_origin": sorted(({**o, "origin_label": roll_origin_label(o["origin"])}
                                      for o in per_origin.values()), key=lambda s: -s["value"]),
        "gl_by_source": sorted(({"source": k, "source_label": journal_source_label(k), "net": v}
                                for k, v in gl_by_source.items()), key=lambda s: -abs(s["net"])),
        "zero_cost_rolls": zero_cost, "suspects": suspects, "as_of": now_iso(),
    }


def kunci_saldo_awal_persediaan(entity_id: str):
    """G1-I — satu pencatat saldo awal persediaan per PT, dipegang sejak SEBELUM selisihnya dibaca sampai jurnalnya
    tertulis. Lepas sendiri bila servernya mati. Endpoint memegangnya lebih dulu supaya pemeriksaannya ikut terkunci."""
    from services.kunci_pesanan import kunci_pesanan
    return kunci_pesanan(f"saldo_awal_persediaan:{entity_id}", "mencatat saldo awal persediaan",
                         sebutan="Persediaan PT ini")


async def _catat_saldo_awal_persediaan(entity_id: str, *, actor_name: str, tag: str, dasar: str,
                                       include_rounding: bool) -> Optional[Dict[str, Any]]:
    """Satu PT, di dalam `kunci_saldo_awal_persediaan`. Urutan jurnalnya diambil SEBELUM selisih dibaca dan menjadi
    `_id`-nya: bila kuncinya kedaluwarsa selagi dipakai, dua pencatat memegang urutan yang sama dan yang kedua ditolak
    (`JurnalSudahTercatat`). Urutan tersimpan di jurnalnya, jadi jurnal lama yang dihapus tidak membuatnya terpakai
    ulang."""
    lama = await db.journal_entries.find(
        {"source_type": "inventory_opening", "entity_id": entity_id},
        {"_id": 0, "source_id": 1, "urutan_saldo_awal": 1}).to_list(None)
    urutan = max([len(lama), *(int(j.get("urutan_saldo_awal") or 0) for j in lama)]) + 1
    from services.persediaan_berjalan import pastikan_tuntas   # G7-T3 — stok yang mendahului jurnalnya tidak ikut terhitung
    await pastikan_tuntas(entity_id)
    r = next(iter((await inventory_reconciliation([entity_id]))["rows"]), None)
    # `include_rounding` (2026-06c): sisa SEN warisan jurnal lama (≤ ambang pembulatan) sengaja TIDAK ikut true-up
    # otomatis — supaya tombol utama tidak menerbitkan jurnal Rp 0,01 tanpa diminta. Pemilik bisa merapikannya secara
    # SADAR lewat tombol "Rapikan sisa pembulatan" yang mengirim bendera ini.
    if not r or abs(r["difference"]) <= (0.0 if include_rounding else EPS):
        return None
    diff = r["difference"]
    from services.book_date import tanggal_buku
    base = f"{entity_id}:{tanggal_buku()}" + (f":{tag}" if tag else "")   # G1-I (X1-13) — tanggal WIB, = tanggal jurnal
    if diff > 0:
        lines = _balanced_pair(ACC_PERSEDIAAN, ACC_EKUITAS_AWAL, diff, f"Saldo awal persediaan {r['entity_name']}")
    else:
        lines = _balanced_pair(ACC_EKUITAS_AWAL, ACC_PERSEDIAAN, -diff, f"Penyesuaian persediaan {r['entity_name']}")
    je = await _insert_entry(
        lines=lines,
        description=(f"Saldo awal / true-up persediaan — {r['entity_name']}" + (f" · dasar: {dasar}" if dasar else "")),
        date=now_iso(), source_type="inventory_opening",
        source_id=f"{base}#{urutan}" if any(j.get("source_id") == base for j in lama) else base,
        entity_id=entity_id, created_by=actor_name, source_label="OPENING-INV",
        sekali=f"inventory_opening:{entity_id}:{urutan}",
        isi={"urutan_saldo_awal": urutan, **({"reason": dasar} if dasar else {})})
    return {"entity_id": entity_id, "amount": round(diff, 2), "journal_number": je["number"], "reason": dasar}


async def post_inventory_opening_balance(actor_name: str = "system",
                                         tag: str = "",
                                         reason: str = "",
                                         include_rounding: bool = False,
                                         entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """True-up saldo GL Persediaan ke nilai subledger per entitas.

    PK-29 — `entity_ids` diisi → hanya PT itu yang diproses (endpoint: PT aktif saja); kosong = semua PT (skrip impor
    stok awal, seed). Aturan K-06 (`assert_trueup_allowed`) SENGAJA tidak dipasang di sini: skrip impor stok awal
    memanggil fungsi ini langsung untuk stok yang memang saldo awal; yang ditutup adalah tombol di layar (endpoint).

    Dr Persediaan / Cr Ekuitas Saldo Awal (atau sebaliknya bila GL > subledger).

    IDEMPOTENSI YANG BENAR (INV-GL-DRIFT dibayar 2026-06): kuncinya BUKAN kalender.
    Versi lama memakai `f"{entitas}:{tanggal}"`, jadi begitu true-up sudah berjalan
    sekali hari ini, panggilan BERIKUTNYA di hari yang sama selalu dilewati
    (`_already_posted`) — padahal stok bisa bergerak lagi setelahnya. Akibatnya GL
    tertinggal dari subledger sampai HARI BERGANTI dan `verify_data_integrity` GL-3
    memperingatkan drift (mis. `ent_kanda` Δ900.000) yang tidak bisa dipulihkan hari
    itu juga. Sekarang kuncinya diberi urutan (`#n`) sehingga true-up boleh berjalan
    berapa kali pun. Klik ganda dan dua orang bersamaan (G1-I): satu kunci per PT
    dipegang sejak sebelum selisih dibaca sampai jurnalnya tertulis, jadi yang kedua
    membaca selisih 0; bila kuncinya kedaluwarsa, basis data menolaknya
    (`_catat_saldo_awal_persediaan`).
    `tag` opsional tetap didukung (dipakai fixture/QA yang ingin kunci bernama).

    `reason` (lanjutan 2026-06): DASAR penyesuaian ikut menempel di JURNALNYA
    (deskripsi + field `reason`), bukan hanya di jejak audit batch. Layar sudah lama
    MEWAJIBKAN alasan, tetapi alasan itu berhenti di `audit_logs`: akuntan yang membuka
    jurnal saat tutup buku hanya membaca "Saldo awal / true-up persediaan" tanpa tahu
    dasarnya, lalu harus menebak atau menelusuri audit log per-batch. Pertanggungjawaban
    yang tidak ada di tempat yang dibaca sama saja tidak ada.
    """
    await seed_default_coa()
    pts = entity_ids if entity_ids is not None else [
        r["entity_id"] for r in (await inventory_reconciliation())["rows"] if r["difference"]]
    posted: List[Dict[str, Any]] = []
    for eid in dict.fromkeys(e for e in pts if e):
        async with kunci_saldo_awal_persediaan(eid):
            hasil = await _catat_saldo_awal_persediaan(eid, actor_name=actor_name, tag=tag,
                                                       dasar=(reason or "").strip(), include_rounding=include_rounding)
        if hasil:
            posted.append(hasil)
    return {"posted": posted, "count": len(posted)}


# ═════════════════════════════════════════════════════════════════════════════
#  KONSOLIDASI GRUP vs PER-PT (Multi-Entity F0-E enhancement)
#  Memanfaatkan buku terpisah per entitas (scope journal_entries.entity_id) untuk
#  menyajikan ringkasan P&L + neraca tiap PT, lalu menjumlahkannya jadi gabungan.
# ═════════════════════════════════════════════════════════════════════════════

_CONS_SUM_FIELDS = [
    "revenue", "cogs", "opex", "expense", "gross_profit", "net_income",
    "assets", "liabilities", "equity", "retained_earnings", "equity_total",
    "cash", "ar", "ap", "ap_biaya", "inventory", "ppn_out", "journal_count",
]


async def _entity_financials(entity_id: str, as_of: Optional[str] = None) -> Dict[str, Any]:
    """Ringkasan keuangan satu buku (entity_id) dari trial balance terisolasi. Kas & Bank 1 (tinjauan T1 I2) — kas =
    akun `report_basis.kode_kas` PT itu (bawaan + pemetaan + `is_cash`, termasuk sub-akun rekening), sama dengan
    pembaca saldo kas lain."""
    from services import report_basis as _rb
    scope = {"entity_id": entity_id}
    tb = await trial_balance(as_of=as_of, scope=scope)
    kas = await _rb.kode_kas(scope)
    from services.gl_mapping_service import known_codes as _kc
    kode_hutang_biaya = set(await _kc("hutang.biaya", entity_id or None))   # G4-C — bawaan + pemetaan + riwayat
    # G1-F (SSOT-11) — piutang, persediaan, hutang usaha, PPN keluaran ikut Pemetaan Akun, seperti laporan lain
    kode_piutang, kode_persediaan, kode_hutang, kode_ppn_keluaran = [
        set(await _kc(k, entity_id or None)) for k in ("penjualan.piutang", "persediaan.persediaan", "pembelian.hutang",
                                                       "penjualan.ppn_keluaran")]
    revenue = cogs = opex = 0.0
    assets = liabilities = equity = 0.0
    cash = ar = ap = ap_biaya = ppn_out = inventory = 0.0
    for r in tb["rows"]:
        t = r.get("type")
        code = r.get("code", "")
        debit_net = round(r["debit_balance"] - r["credit_balance"], 2)
        credit_net = round(r["credit_balance"] - r["debit_balance"], 2)
        if t == "income":
            revenue += credit_net
        elif t == "expense":
            if code.startswith("5"):
                cogs += debit_net
            else:
                opex += debit_net
        elif t == "asset":
            assets += debit_net
        elif t == "liability":
            liabilities += credit_net
        elif t == "equity":
            equity += credit_net
        if code in kas:
            cash += debit_net
        elif code in kode_piutang:
            ar += debit_net
        elif code in kode_persediaan:
            inventory += debit_net
        elif code in kode_hutang:
            ap += credit_net
        elif code in kode_hutang_biaya:
            ap_biaya += credit_net   # G4-C (VB-2) — Hutang Biaya terpisah dari hutang usaha (F1)
        elif code in kode_ppn_keluaran:
            ppn_out += credit_net
    revenue = round(revenue, 2)
    cogs = round(cogs, 2)
    opex = round(opex, 2)
    expense = round(cogs + opex, 2)
    gross_profit = round(revenue - cogs, 2)
    net_income = round(revenue - expense, 2)
    equity = round(equity, 2)
    journal_count = await db.journal_entries.count_documents(
        {"status": {"$ne": "void"}, "entity_id": entity_id})
    return {
        "revenue": revenue, "cogs": cogs, "opex": opex, "expense": expense,
        "gross_profit": gross_profit, "net_income": net_income,
        "net_margin": round(net_income / revenue * 100, 1) if revenue > 0 else 0.0,
        "assets": round(assets, 2), "liabilities": round(liabilities, 2),
        "equity": equity, "retained_earnings": net_income,
        "equity_total": round(equity + net_income, 2),
        "cash": round(cash, 2), "ar": round(ar, 2), "ap": round(ap, 2), "ap_biaya": round(ap_biaya, 2),
        "inventory": round(inventory, 2), "ppn_out": round(ppn_out, 2),
        "journal_count": journal_count, "balanced": tb["balanced"],
    }


async def consolidation(entity_ids: List[str], as_of: Optional[str] = None) -> Dict[str, Any]:
    """Konsolidasi grup: ringkasan keuangan per-PT + total gabungan.

    `entity_ids` = entitas dalam cakupan baca user (admin/manager = semua aktif).
    Jurnal ber-entity_id 'all' (kas/bank grup) ditampilkan sebagai baris 'Grup /
    Kas Bersama' agar penjumlahan baris == total konsolidasi (faithful)."""
    from services.config_currency import base_currency   # KP-T1 — mata uang baris = registry, bukan master PT
    ents = {e["id"]: e for e in await db.business_entities.find(
        {"id": {"$in": list(entity_ids)}}, {"_id": 0}).to_list(200)}
    rows: List[Dict[str, Any]] = []
    for eid in entity_ids:
        e = ents.get(eid, {})
        if e.get("is_group"):
            continue
        fin = await _entity_financials(eid, as_of)
        raw_pkp = e.get("is_pkp")
        is_pkp = (e.get("default_tax_mode") in ("ppn", "pkp")) if raw_pkp is None else bool(raw_pkp)
        rows.append({
            "entity_id": eid,
            "entity_name": e.get("legal_name") or e.get("short_name") or eid,
            "short_name": e.get("short_name") or e.get("doc_prefix") or eid,
            "currency": await base_currency(eid),
            "is_pkp": is_pkp,
            "is_shared": False,
            **fin,
        })
    rows.sort(key=lambda r: r["revenue"], reverse=True)
    # Bucket grup (kas/bank bersama, entity_id == 'all')
    shared = await _entity_financials("all", as_of)
    if shared["journal_count"] > 0:
        rows.append({
            "entity_id": "all", "entity_name": "Grup / Kas Bersama", "short_name": "Grup",
            "currency": await base_currency(None), "is_pkp": None, "is_shared": True, **shared,
        })
    cons = {f: round(sum(float(r.get(f, 0) or 0) for r in rows), 2) for f in _CONS_SUM_FIELDS}
    cons["journal_count"] = int(cons["journal_count"])
    cons["net_margin"] = round(cons["net_income"] / cons["revenue"] * 100, 1) if cons["revenue"] > 0 else 0.0
    cons["balanced"] = all(r.get("balanced", True) for r in rows)
    cons["entity_count"] = len([r for r in rows if not r.get("is_shared")])
    return {"as_of": as_of or now_iso(), "entities": rows, "consolidated": cons}
