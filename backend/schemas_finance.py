"""Finance schemas (EPIC7) — Kas & Bank (7B), dipisah agar schemas.py < 800 baris.
Di-reexport oleh schemas.py."""
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


# ─── EPIC7-B: Kas & Bank (multi-akun + rekonsiliasi) ─────────────────────────

class BankAccountCreate(BaseModel):
    name: str                          # nama tampilan, mis. "BCA Operasional"
    account_type: str = "bank"         # bank | cash
    cash_type: str = ""                # kas_kecil | kas_kasir (tunai) | kas_besar (kosong = dari account_type)
    bank_name: str = ""                # nama bank (kosong utk cash)
    account_number: str = ""           # no rekening
    entity_id: str = ""                # pemilik akun; kosong = DEFAULT
    opening_balance: float = Field(0.0, ge=0)       # saldo awal
    currency: str = "IDR"
    note: str = ""
    # PM-T1 — atas nama, peruntukan, cara bayar yang dilayani, bawaan penerimaan, tampil di dokumen pelanggan.
    # Kosong (None) = nilai awal: empat peruntukan, cara bayar menurut jenis rekening.
    holder_name: str = ""
    purposes: Optional[List[str]] = None
    payment_method_codes: Optional[List[str]] = None
    default_receiving_methods: List[str] = Field(default_factory=list)
    show_on_documents: bool = False
    reason: str = ""                   # catatan untuk penyetuju (bila perubahan butuh orang kedua)
    # Kas & Bank 1 (D1) — akun bagan PT yang sudah ada untuk rekening baru di PT yang memakai akun per rekening.
    # Kosong = sistem membuat sub-akun `{induk}-{NN}`. PT belum aktif → harus kosong. Tidak bisa diubah sesudahnya.
    gl_account_code: str = ""
    # Kas & Bank 3 (C2) — dana tetap rekening kas kecil (0 = tidak memakai dana tetap) dan lokasi kerja opsional
    # (`warehouse_sites.id`, untuk kas kasir & kas kecil). Diperiksa `bank_service.periksa_bidang_kas`.
    dana_tetap: float = Field(0.0, ge=0)
    location_id: str = ""


class BankAccountUpdate(BaseModel):
    name: Optional[str] = None
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    opening_balance: Optional[float] = Field(None, ge=0)
    is_active: Optional[bool] = None
    note: Optional[str] = None
    holder_name: Optional[str] = None                     # PM-T1
    purposes: Optional[List[str]] = None
    payment_method_codes: Optional[List[str]] = None
    default_receiving_methods: Optional[List[str]] = None
    show_on_documents: Optional[bool] = None
    reason: Optional[str] = None
    # Kas & Bank 3 — jenis kas (terkunci sesudah rekening punya kas), dana tetap kas kecil, lokasi kerja ("" = hapus).
    cash_type: Optional[str] = None
    dana_tetap: Optional[float] = Field(None, ge=0)
    location_id: Optional[str] = None


class BankAccountChangeDecision(BaseModel):
    """PM-T1 — putusan atas perubahan rekening yang menunggu orang kedua."""
    decision: str                                         # approve | reject
    note: str = ""


class PindahSaldoSiapkan(BaseModel):
    """Kas & Bank 1 (Tugas 3) — siapkan pindah saldo PT: akun bagan PT pilihan Finance per rekening
    (`{id rekening: kode akun}`; "" = sub-akun buatan sistem; rekening yang tidak disebut = akun yang ada /
    sub-akun)."""
    pilihan_akun: Dict[str, str] = Field(default_factory=dict)


class PindahSaldoSetujui(BaseModel):
    """Sidik angka pratinjau yang dilihat penyetuju (beda dari hitung ulang server → 409 "Angka berubah, muat
    ulang."). `selisih_diperiksa` wajib true bila ada rekening berselisih dengan buku kasnya (ketetapan R10)."""
    sidik: str = ""
    selisih_diperiksa: bool = False


class PindahSaldoTolak(BaseModel):
    alasan: str = ""


class CashCountPecahan(BaseModel):
    """Kas & Bank 3 (C3) — satu baris rincian pecahan opname kas: nilai pecahan (Rp) × jumlah lembar/keping."""
    nilai: float = Field(0, ge=0)
    lembar: int = Field(0, ge=0)


class CashCountCreate(BaseModel):
    """Kas & Bank 3 (C3) — opname kas rekening tunai. `jumlah_fisik` kosong = total `pecahan`; keduanya diisi = harus
    sama (diperiksa layanan, 400 berkalimat). Saldo buku dipotret server saat dihitung."""
    account_id: str = ""
    jumlah_fisik: Optional[float] = Field(None, ge=0)
    pecahan: List[CashCountPecahan] = Field(default_factory=list)
    catatan: str = ""


class CashCountApprove(BaseModel):
    """Kas & Bank 3 (C3) — putusan selisih opname: `selisih_kas` | `piutang_karyawan` (kurang saja, `karyawan_id`
    wajib — karyawan HR PT pemilik rekening)."""
    perlakuan: str = ""
    karyawan_id: str = ""


class CashCountReject(BaseModel):
    """Kas & Bank 3 (C3) — tolak opname (alasan wajib ≥ 5 huruf, diperiksa layanan); penghitung menghitung ulang."""
    alasan: str = ""


class CashCountRepay(BaseModel):
    """PP-41 — karyawan membayar kekurangan kas dari opname: nominal, rekening penerima, tanggal (kosong = hari ini)."""
    amount: float = Field(0, ge=0)
    account_id: str = ""
    txn_date: str = ""


class CashCountCancel(BaseModel):
    """Kas & Bank 3 (tinjauan akhir Important 2) — batalkan opname `disetujui` (alasan wajib ≥ 5 huruf, diperiksa
    layanan): kas penyesuaiannya dibalik; rekening dihitung ulang."""
    alasan: str = ""


class FundTransferCreate(BaseModel):
    """Kas & Bank 1 (Tugas 4) — Pindah Dana antar dua rekening satu PT. Tanggal `YYYY-MM-DD` (kosong = hari ini);
    `tanggal_terima` kosong atau sama dengan `tanggal_kirim` = sekali jalan, lebih besar = dua tahap (dalam perjalanan).
    Nominal 0 / biaya negatif ditolak layanan dengan kalimat (400); nilai negatif juga ditolak skema (INV-NUM-01)."""
    entity_id: str = ""
    rekening_asal_id: str = ""
    rekening_tujuan_id: str = ""
    nominal: float = Field(0, ge=0)
    biaya: float = Field(0, ge=0)
    tanggal_kirim: str = ""
    tanggal_terima: str = ""
    catatan: str = ""


class FundTransferReceive(BaseModel):
    tanggal: str = ""   # tanggal uang diterima rekening tujuan; kosong = tanggal terima rencana dokumen


class FundTransferCancel(BaseModel):
    alasan: str = ""


class CashOutRequestReject(BaseModel):
    """Kas & Bank 2 (C6) — tolak pengajuan kas keluar manual (alasan wajib ≥ 5 huruf, diperiksa layanan)."""
    alasan: str = ""


class CashOutRequestCancel(BaseModel):
    """Kas & Bank 2 (C6) — batalkan pengajuan kas keluar manual yang masih menunggu (alasan opsional)."""
    alasan: str = ""


# ─── EPIC7-C: Chart of Accounts + General Ledger ─────────────────────────────

class GLAccountCreate(BaseModel):
    code: str                          # kode akun, mis. "6-5000"
    name: str
    type: str                          # asset | liability | equity | income | expense
    parent_code: str = ""
    is_postable: Optional[bool] = True
    currency: str = "IDR"
    description: str = ""


class GLAccountUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    parent_code: Optional[str] = None
    is_active: Optional[bool] = None
    is_postable: Optional[bool] = None


class JournalLineIn(BaseModel):
    account_code: str
    debit: float = 0.0
    credit: float = 0.0
    description: str = ""
    # Digitalisasi Sukacita (Voucher) — metadata opsional per baris jurnal
    job: Optional[str] = None       # kode job/proyek (analitik)
    memo: Optional[str] = None      # catatan tambahan per baris
    tax_code: Optional[str] = None  # kode pajak (mis. PPN/PPh) untuk voucher
    # G6-D T6 — pihak baris akun piutang/hutang/uang muka/titipan (wajib untuk akun pihak wajib; pelanggan/pemasok/karyawan)
    party_type: Optional[str] = None
    party_id: Optional[str] = None


class JournalEntryCreate(BaseModel):
    date: str = ""
    description: str = ""
    entity_id: str = ""
    lines: List[JournalLineIn] = []


# ─── Gelombang 3 F-8: reklasifikasi saldo Suspense (1-9999) ──────────────────

class SuspenseReclassInput(BaseModel):
    amount: float = Field(..., ge=0)                      # nominal yang direklasifikasi (> 0)
    side: str                          # posisi saldo suspense saat ini: "debit" | "credit"
    target_account: str                # akun tujuan reklasifikasi (bukan 1-9999)
    note: str = ""
    entity_id: Optional[str] = None    # entitas spesifik (default: entitas aktif)
    # S4 (pelatihan 18 Nov) — tanggal buku jurnal reklas (YYYY-MM-DD, ≤ hari ini, periode terbuka). Kosong = hari ini.
    # Saldo suspense bulan lalu harus bisa dibersihkan DI bulan itu sebelum bulan itu ditutup (gerbang K-15 membaca
    # saldo per akhir periode).
    date: str = ""


# ─── EPIC7 — Pusat Pajak (PPh manual record) ─────────────────────────────────

class TaxPeriodLockInput(BaseModel):
    """PK-40 — tandai masa pajak sudah dilaporkan (PT lewat `resolve_write_entity`, bukan dipercaya mentah)."""
    entity_id: str = ""
    note: str = ""


class TaxPeriodUnlockInput(BaseModel):
    """PK-40 — buka lagi masa pajak; alasan diperiksa layanan (400 berpesan, bukan 422)."""
    entity_id: str = ""
    reason: str = ""


class PphRecordInput(BaseModel):
    entity_id: str                     # entitas spesifik (wajib, bukan 'all')
    period: str                        # YYYY-MM
    code: str                          # kode butir PPh, mis. "pph23"
    name: str = ""                     # label butir (opsional; ambil dari config)
    rate: float = 0.0                  # % tarif efektif butir
    dpp: float = Field(0.0, ge=0)                   # Dasar Pengenaan Pajak (bruto)
    note: str = ""



# ─── P1-4: Anggaran (Budget) ─────────────────────────────────────────────────

class BudgetCreate(BaseModel):
    entity_id: Optional[str] = None       # default: entitas aktif konteks
    year: int
    month: int = 0                         # 0 = anggaran tahunan; 1-12 = bulanan
    dimension: str = "account"             # R6.3 — "account" (akun COA) | "category" (kategori beban)
    key: Optional[str] = None              # R6.3 — kode akun / kode kategori (fallback: account_code)
    account_code: Optional[str] = ""       # kode akun GL (revenue/expense) — legacy/back-compat
    category_code: Optional[str] = ""      # R6.3 — kode kategori beban (alias key)
    amount: float = Field(0.0, ge=0)
    note: str = ""


class BudgetUpdate(BaseModel):
    amount: Optional[float] = Field(None, ge=0)
    month: Optional[int] = None
    year: Optional[int] = None
    note: Optional[str] = None
    reason: str = ""                       # PK-39 — alasan perubahan (opsional), masuk riwayat pagu
    dari: Optional[float] = None           # G2-C — nominal di layar pemakai; sudah berubah → 409


