"""Purchasing / Procurement request schemas (di-reexport oleh `schemas.py`).

Dipisah dari `schemas.py` untuk menjaga batas ukuran file (compliance ≤800 baris).
Mencakup: Purchase Order + Amend, Blanket/Contract PO + Call-off, Supplier +
Supplier Price-List, Cash Transaction, PO Payment/Close, Vendor Bill (3-way),
Landed Cost, Input Tax (Faktur Masukan), RFQ, QC 4-point, Purchase Return,
Goods Receipt (GR/roll). Kontrak field TIDAK berubah (kode menang)."""
from typing import List, Literal, Optional, Dict, Any
from pydantic import BaseModel, Field
from services.text_normalize import PhoneStr
from core_utils import MoneyDecimal, OptQtyDecimal, PpnFaktur, QtyDecimal
from input_rules import ReasonStr
from schemas_return_rolls import ReturnRollDetail, SupplierRollRejectIn  # 23 Okt — retur per roll


# ─── R0 — Return Policy Engine (per-supplier, extensible) ────────────────────

# Mode refund kanonik untuk RETUR BELI (KN → supplier).
SUPPLIER_REFUND_MODES = ("cash", "ap_credit", "none")
# Klasifikasi asal barang (memengaruhi kebijakan retur — impor sering tak bisa diretur).
ORIGIN_TYPES = ("local", "import")


class ReturnPolicyInput(BaseModel):
    """Kebijakan retur ke supplier (R0). Semua field punya default aman;
    `custom_fields` bersifat extensible sehingga user dapat menambah aturan sendiri
    tanpa perubahan skema (keputusan owner #6)."""
    window_days: int = Field(30, ge=0, le=3650)             # batas hari retur (0 = tanpa batas eksplisit)
    refund_modes: List[str] = ["ap_credit"]                 # subset dari SUPPLIER_REFUND_MODES
    returnable_to_supplier: bool = True                     # False → impor sulit diretur → arahkan regrade + jual lokal
    rma_required: bool = False                              # wajib nomor RMA sebelum kirim balik
    restocking_fee_pct: float = Field(0.0, ge=0, le=100)    # biaya restocking (%)
    condition_requirements: str = ""                        # syarat kondisi barang (mis. kemasan asli, belum dipotong)
    custom_fields: Dict[str, Any] = {}                      # extensible — aturan tambahan buatan user
    valid_from: str = ""
    valid_until: str = ""
    notes: str = ""


# ─── Purchase Order Schemas ──────────────────────────────────────────────────

class POItemCreate(BaseModel):
    product_id: str
    quantity: QtyDecimal = Field(..., ge=0)                # PS-15/R5 — terima "10,5" & "10.5"
    unit: str = ""                                         # kosong = satuan dasar barangnya (PP-07; dulu ditebak meter)
    price: MoneyDecimal = Field(0.0, ge=0)
    discount_percent: MoneyDecimal = Field(0, ge=0, le=100)  # P0-1 — diskon per item dari supplier (0–100%)
    # Fase A · PS-09/D-19 — grade yang diharapkan WAJIB dipilih (tidak ada default).
    expected_grade: str = ""
    # FASE U — DUA SATUAN: jumlah gulungan (roll) di samping ukuran (`quantity`+`unit`).
    # `None` = dokumen/baris ini tidak menyebut jumlah roll (dokumen LAMA tampil "—",
    # BUKAN "0 roll" yang menyesatkan). Diisi manual saat memesan (rencana), atau
    # DIHITUNG dari roll nyata saat penerimaan/pengiriman/retur (lihat §U.D rencana).
    qty_rolls: Optional[int] = Field(None, ge=0)
    # Keputusan pemilik 2026-08-19: panjang 1 PANEL berbeda PER PESANAN, jadi
    # faktornya ditulis di BARIS dokumen — hanya sah untuk satuan yang masternya
    # ber-`factor_per_document=true` (mis. PANEL); dijaga `uom_service.line_factor`.
    unit_factor: Optional[float] = Field(None, gt=0)
    unit_factor_to: str = ""
    # FIX-6 (keputusan pemilik 10 Nov) — penanda "minta inspeksi": roll baris ini otomatis dirutekan ke gedung
    # berperan inspeksi (draf putaway `purpose=inspection`) sesudah diterima.
    inspection_requested: bool = False


class PurchaseOrderCreate(BaseModel):
    supplier_id: str = ""             # Fase 3 — FK ke suppliers (opsional; fallback manual)
    supplier_name: str = ""           # snapshot/manual (backward compat bila tanpa supplier_id)
    supplier_contact: str = ""
    # UAT 24 Okt (P9) — PO dikirim ke LOKASI: `ship_to_site_id` (baru). `warehouse_id` lama tetap diterima (klien
    # lama/skrip); server menurunkan gudang PENERIMAAN lokasi (Transit / Penerimaan Pusat) dari salah satunya.
    ship_to_site_id: str = ""
    warehouse_id: str = ""
    items: List[POItemCreate]
    expected_delivery_date: str = ""
    notes: str = ""
    created_by: str = "Admin"
    entity_id: str = ""
    order_discount_percent: float = Field(0, ge=0, le=100)  # P0-1 — diskon level order (0–100%)
    tax_mode: str = ""                # P0-1 — "" = ikut status pajak pemasoknya, lalu config | "ppn" (PPN Masukan) | "non_ppn"
    payment_term_code: str = ""       # PB-01 — termin; "" = dari kontrak blanket → supplier → config
    price_includes_ppn: Optional[bool] = None  # PB-01 — None = ikut config; True = harga sudah termasuk PPN
    import_flag: Optional[bool] = None  # R0 — override asal barang: None=ikut supplier.origin_type, True=impor, False=lokal
    # R6.3 — Budget Control: tag anggaran PO (opsional). Default = akun Persediaan (1-1300).
    budget_dimension: Optional[str] = ""   # "account" | "category"
    budget_key: Optional[str] = ""         # kode akun COA | kode kategori beban
    route_reason: str = ""                 # P05 DEC-07 — alasan jalur untuk artikel 'supplier atau makloon'
    over_reason: str = ""             # G7-T3 — wajib bila pembeliannya melebihi kebutuhan pesanan khusus
    supplier_reason: str = ""         # G7-T3 — wajib bila pemasoknya bukan pemenang sample pesanan khusus


class POStagePatch(BaseModel):
    """FASE P — tandai satu tahap PO di papan per lini.

    `stage_code` WAJIB salah satu tahap pada urutan lini dokumen itu (dibaca dari
    master `product_lines.stage_sequence`, BUKAN dari daftar di kode ini — kalau
    ditulis di sini, lini baru yang ditambah pemilik akan ditolak validasi tanpa
    sebab yang bisa dijelaskan). `note` opsional: alasan/keterangan yang tampil di
    riwayat PO."""
    stage_code: str
    status: str = "done"              # pending | in_progress | done
    note: str = ""


class POItemAmend(POItemCreate):
    price_typed: bool = False   # PP-07 — harganya diketik di revisi ini, jadi tetap angkanya walau PO-nya dijadikan tanpa PPN


class PurchaseOrderAmend(BaseModel):
    """Phase 7.2 — amandemen PO (revisi item/supplier/tanggal/catatan) + re-approval.
    `items` opsional: bila None → item tidak diubah. `reason` WAJIB (jejak audit)."""
    reason: str                       # WAJIB — alasan amandemen (audit)
    items: Optional[List[POItemAmend]] = None
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    supplier_contact: Optional[str] = None
    ship_to_site_id: Optional[str] = None       # P9 — ganti lokasi kirim (gudang penerimaan diturunkan ulang)
    warehouse_id: Optional[str] = None
    expected_delivery_date: Optional[str] = None
    sebab_mundur: str = Field("", max_length=40)   # G6-A — pilihan sebab umum untuk sales; `reason` tidak pernah sampai ke sales
    notes: Optional[str] = None
    order_discount_percent: Optional[float] = Field(None, ge=0, le=100)
    tax_mode: Optional[str] = None
    over_reason: str = ""             # G7-T3 — wajib bila PO dinaikkan melebihi kebutuhan pesanan khusus
    route_reason: str = ""            # P05 DEC-07 — alasan membeli jadi untuk barang tambahan; kosong = alasan revisinya
    payment_term_code: Optional[str] = None   # PP-07 — None = tetap; pemasok diganti → termin pemasok barunya
    price_includes_ppn: Optional[bool] = None  # PP-07 — None = tetap
    expected_version: Optional[int] = None   # P1-C — versi PO saat layarnya dibuka; sudah direvisi orang lain → 409
    amended_by: str = "Admin"


# ─── Blanket / Contract PO Schemas (P2 — call-off) ───────────────────────────

class BlanketPOItemCreate(BaseModel):
    product_id: str
    contract_qty: float = Field(..., ge=0)                # 1.c — komitmen kuantitas per item
    contract_price: float = Field(0.0, ge=0)        # harga sepakat (default call-off; 3.b boleh override)
    unit: str = ""                     # default = base_unit produk


class BlanketPOCreate(BaseModel):
    """P2 — kontrak Blanket/Contract PO. Tidak memicu penerimaan; call-off yang menariknya."""
    supplier_id: str = ""
    supplier_name: str = ""
    supplier_contact: str = ""
    warehouse_id: str                  # gudang default untuk call-off
    items: List[BlanketPOItemCreate]
    contract_value_cap: float = 0.0    # 1.c — plafon nilai GROSS (Rp); 0 = Σ qty×harga
    valid_from: str = ""
    valid_until: str = ""              # "" = open (tak kadaluarsa)
    notes: str = ""
    created_by: str = "Admin"
    entity_id: str = ""
    # PB-01 — syarat komersial kontrak → TURUN otomatis ke tiap call-off (PO anak).
    payment_term_code: str = ""        # kode master payment_terms; "" = ikut supplier
    tax_mode: str = ""                 # "" = ikut config | "ppn" | "non_ppn"
    price_includes_ppn: Optional[bool] = None  # None = ikut config; True = harga sudah termasuk PPN


class CallOffItemCreate(BaseModel):
    product_id: str
    quantity: float = Field(..., ge=0)
    unit: str = ""
    price: float = Field(0.0, ge=0)                 # 0 = pakai harga kontrak; >0 & beda = override (3.b)
    discount_percent: float = Field(0, ge=0, le=100)


class CallOffCreate(BaseModel):
    """P2 — call-off (release) terhadap Blanket PO → menjadi PO anak normal (2.a)."""
    items: List[CallOffItemCreate]
    warehouse_id: str = ""             # default ikut kontrak
    expected_delivery_date: str = ""
    notes: str = ""
    price_override_reason: str = ""    # WAJIB bila ada override harga (3.b)
    route_reason: str = ""             # G7-L2 — alasan membeli barang yang biasa dibuat di makloon (sama dengan PO biasa)
    over_reason: str = ""              # G7-T3 — sama dengan PO biasa
    supplier_reason: str = ""          # G7-T3 — sama dengan PO biasa
    order_discount_percent: float = Field(0, ge=0, le=100)
    tax_mode: str = ""
    created_by: str = "Admin"


class BlanketPriceItem(BaseModel):
    product_id: str
    contract_price: MoneyDecimal = Field(..., gt=0)


class BlanketPriceConfirm(BaseModel):
    """PP-07 — harga kontrak yang dipastikan (atau dibetulkan) orangnya, untuk kontrak lama yang harganya sama dengan harga jual."""
    items: List[BlanketPriceItem] = Field(..., min_length=1)


class BlanketCloseRequest(BaseModel):
    reason: str = ""


# ─── Procurement Schemas (Fase 3 — Supplier Master + Pengelolaan Kas) ─────────

class SupplierCreate(BaseModel):
    sama_dengan: str = ""                 # VP-2 — id pemasok di buku PT lain yang perusahaannya sama: identitas dan kode singkatnya dipakai bersama
    name: str
    npwp: str = ""
    status_pkp: Literal["", "pkp", "non_pkp"] = ""   # PP-07 — pemasok ini PKP atau bukan; "" = belum diisi (`supplier_service.pajak_pemasok`)
    pic_name: str = ""
    phone: PhoneStr = ""
    email: str = ""
    address: str = ""
    city: str = ""
    # Lokasi tervalidasi (2026-09) — negara → provinsi → kota/kab → kecamatan → kode pos (services/wilayah_service)
    country_code: str = ""
    province: str = ""
    province_code: str = ""
    city_code: str = ""
    district: str = ""
    district_code: str = ""
    postal_code: str = ""
    goods_type: str = ""              # jenis barang yang dipasok (benang/kain/bahan printing)
    payment_term_code: str = ""
    lead_time_days: int = Field(0, ge=0)           # Depth #3 — estimasi lead time default supplier (hari)
    entity_id: str = ""
    notes: str = ""
    created_by: str = "Admin"
    # ── R0 — Origin (impor/lokal) + Return Policy Engine ──
    origin_type: str = "local"        # local | import (memengaruhi kebijakan retur)
    country: str = ""                 # negara asal (relevan untuk import)
    return_policy: Optional[ReturnPolicyInput] = None  # embedded; None = pakai default engine
    # ── PB-02 — rekening bank supplier (SWIFT untuk pembayaran impor) ──
    bank: Optional[Dict[str, Any]] = None  # {bank_name, account_no, account_holder, swift_code, currency, branch}
    # ── FASE SL — pola label supplier (GS1 / QR JSON / teks berpemisah / regex) ──
    label_pattern: Optional[Dict[str, Any]] = None
    # ── KODE (kode produk baru §5.1) — kode pemasok 3 huruf/angka di kode artikel; kosong = belum diisi ──
    kode_singkat: str = ""


# ─── Depth #3: Supplier Price-List (koleksi supplier_price_lists, prefix spl_) ─

class SupplierPriceListCreate(BaseModel):
    product_id: str
    price: float = Field(..., ge=0)                      # harga beli per `unit`
    unit: str = ""                    # UOM; kosong → base_unit produk (UOM engine 1.13)
    min_qty: float = Field(0, ge=0)                # MOQ agar harga ini berlaku (0 = tanpa minimum)
    lead_time_days: int = Field(0, ge=0)           # lead time khusus produk; 0 = pakai default supplier
    valid_from: str = ""              # ISO/tanggal mulai berlaku; "" = sejak sekarang
    valid_until: str = ""             # ISO/tanggal kadaluarsa; "" = tanpa kadaluarsa
    currency: str = "IDR"
    price_includes_ppn: Optional[bool] = None   # PP-07 — harga ini sudah termasuk PPN? None = pengaturan PT, disimpan apa adanya saat dicatat
    notes: str = ""
    created_by: str = "Admin"


class CashTransactionCreate(BaseModel):
    cash_type: str = "kas_kecil"      # kas_kecil (per entitas) | kas_besar (gabungan)
    direction: str = "out"            # in (masuk) | out (keluar)
    amount: float = Field(..., ge=0)
    category: str = ""                # pembelian | operasional | gaji | lain
    description: str = ""
    entity_id: str = ""               # untuk kas_kecil; kas_besar dipaksa "all"
    ref_type: str = ""                # purchase_order | manual | ...
    ref_id: str = ""
    txn_date: str = ""                # ISO; default = sekarang
    account_id: str = ""              # EPIC7B — akun kas/bank (opsional)
    created_by: str = "Admin"


# ─── Depth #1: PO Payment + Retur Beli (Purchase Return / Nota Debit) ─────────

class POCloseRequest(BaseModel):
    # FIX-3a (B3b FRM-09 #5) — tutup PO kurang terima menghapus sisa penerimaan: alasan wajib ≥ 5 huruf (K-14).
    reason: ReasonStr                 # alasan tutup kurang (short-close)
    created_by: str = "Admin"


# ─── Fase 5.2 (P0-2): Vendor Bill + 3-Way Matching ───────────────────────────

class VendorBillItemInput(BaseModel):
    product_id: str
    po_line_id: Optional[str] = None                     # FN-02 — id baris PO (wajib bila produk muncul >1 baris)
    po_line_code: Optional[str] = None                   # kompat 2026-10-04 (line_code = lini produk, bukan id baris)
    po_id: Optional[str] = None                          # PP-12 — PO baris ini bila satu faktur memuat beberapa PO (kosong = PO utama)
    billed_qty: float = Field(..., ge=0)                 # qty yang ditagih supplier pada bill ini
    unit: str = Field("", max_length=30)                 # PP-12 — satuan di faktur (kosong = satuan PO)
    price: float = Field(0.0, ge=0)                # harga per unit (0 = ikut harga PO)
    discount_percent: Optional[float] = Field(None, ge=0, le=100)   # diskon per item (0–100%); PP-12: tidak dikirim = diskon PO


class VendorBillCreate(BaseModel):
    po_id: str                        # PO referensi (wajib — 3-way match)
    supplier_invoice_no: str = ""     # nomor invoice asli supplier (dedupe)
    bill_date: str = ""               # ISO; default sekarang
    due_date: str = ""                # jatuh tempo (aging AP)
    match_mode: str = "received"      # PP-12 — DIABAIKAN: selalu dicocokkan dengan barang yang diterima
    items: List[VendorBillItemInput]
    order_discount_percent: Optional[float] = Field(None, ge=0, le=100)   # PP-12: tidak dikirim = diskon pesanan di PO
    ppn_amount: Optional[PpnFaktur] = Field(None, ge=0)   # PP-12 — PPN yang tertulis di faktur; tidak dikirim = dihitung
    tax_mode: str = ""                # "" ikut PO/config | "ppn" | "non_ppn"
    notes: str = ""
    entity_id: str = ""
    submit_now: bool = False          # True = langsung submit setelah dibuat
    created_by: str = "Admin"


class ExpenseBillLine(BaseModel):
    """G4-C (VB-2) — satu baris tagihan biaya: uraian, akun beban (aktif & boleh diposting di PT), nominal (> 0).
    G6-C (AT-2) — `jenis` biaya | aset | aset_dp: baris aset tetap (kategori, nama, nomor seri, lokasi, pemegang) atau
    aset dalam penyelesaian (ADP baru: kategori + nama; ADP yang ada: `adp_id`); akunnya diturunkan server."""
    description: str = ""
    expense_account_code: str = ""
    amount: MoneyDecimal = Field(0.0, ge=0)
    jenis: str = Field("biaya", max_length=10)
    category: str = Field("", max_length=80)
    asset_name: str = Field("", max_length=120)
    serial_number: str = Field("", max_length=60)
    location_id: str = Field("", max_length=80)
    holder_name: str = Field("", max_length=80)
    adp_id: str = Field("", max_length=80)


class ExpenseBillCreate(BaseModel):
    """G4-C (VB-2, rancangan vendor biaya §5.4) — tagihan biaya tanpa PO dari vendor non-produk. PT = PT aktif sesi
    (bukan dari isi permintaan, N1); `items`/total/DPP/PPN/total akhir dihitung server dari `lines`."""
    vendor_id: str
    supplier_invoice_no: str = ""
    bill_date: str = ""               # YYYY-MM-DD (WIB); kosong = hari ini
    due_date: str = ""                # kosong = tanggal tagihan + termin vendor (dihitung pembaca hutang)
    lines: List[ExpenseBillLine]
    tax_mode: str = "non_ppn"         # non_ppn | ppn
    ppn_amount: PpnFaktur = Field(0.0, ge=0)   # PPN sesuai faktur (≤ DPP × tarif PPN PT pada tanggal tagihan)
    notes: str = ""
    ongkir_ids: List[str] = Field(default_factory=list, max_length=200)   # PP-15 — catatan ongkir yang ditagih faktur ini (satu nota boleh banyak kiriman)


class VendorBillPaymentCreate(BaseModel):
    amount: float = Field(..., ge=0)
    bank_account_id: str = ""         # PK-05 — rekening/kas sumber pembayaran (wajib; harus milik PT tagihan)
    cash_type: str = "kas_besar"      # DIABAIKAN sejak PK-05: jenis kas diambil dari rekening
    entity_id: str = ""               # DIABAIKAN sejak PK-05: PT kas = PT tagihan
    method: str = "transfer"          # transfer | tunai | giro
    notes: str = ""
    paid_at: str = ""
    created_by: str = "Admin"
    # FASE G-3 — keputusan selisih pembayaran supplier:
    #   {"kind": "ap_writeoff"|"ap_advance"|"ap_outstanding", "reason_code": "...", "note": "..."}
    variance: Optional[Dict[str, Any]] = None
    # Tinjauan akhir G3 (U-I2) — bayar dari baris mutasi bank keluar (Rekonsiliasi › Bayar pemasok): server memeriksa &
    # mengklaim kunci baris SEBELUM uang bergerak, lalu menautkan baris ke kas pembayarannya.
    bank_line_id: str = ""
    # G5-B (E7) — potongan uang muka pemasok (rupiah). Kosong = usulan otomatis server (min(uang muka tersedia, sisa −
    # kas) bila pengaturan potong otomatis PT ya); lebih kecil dari usulan → `alasan_potongan` wajib.
    potongan_uang_muka: Optional[float] = Field(None, ge=0)
    potongan_nota_debit: Optional[float] = Field(None, ge=0)   # PP-13 — nota debit retur beli, aturan yang sama
    alasan_potongan: str = ""


class VendorBillDecision(BaseModel):
    notes: str = ""                   # alasan reject/cancel


class JatuhTempoUbah(BaseModel):
    due_date: str                     # YYYY-MM-DD
    reason: str = ""


# ── Fase 5.4 (P0-5): Landed Cost Voucher → alokasi HPP roll ────────────────────
class LandedCostLineInput(BaseModel):
    category: str = "freight"         # freight|duty|insurance|handling|other
    description: str = ""
    amount: float = Field(0.0, ge=0)               # nominal biaya (Rp)


class LandedCostCreate(BaseModel):
    po_ids: List[str]                 # PO referensi (≥1) sumber roll yang dibebani
    provider_name: str = ""           # penyedia jasa (forwarder/bea cukai/asuransi)
    supplier_id: str = Field("", max_length=80)   # PP-12 — penyedia yang ada di data pemasok (NPWP, status PKP, termin); kosong = nama saja
    ppn_amount: PpnFaktur = Field(0.0, ge=0)   # PP-12 — PPN di faktur penyedia; tidak masuk harga pokok barang
    supplier_invoice_no: str = ""     # nomor invoice penyedia (dedupe)
    basis: str = "value"              # value (proporsional nilai) | quantity (panjang)
    cost_lines: List[LandedCostLineInput]
    voucher_date: str = ""            # ISO; default sekarang
    due_date: str = ""                # jatuh tempo (AP landed cost)
    notes: str = ""
    entity_id: str = ""
    submit_now: bool = False          # True = langsung submit (pending_approval)
    created_by: str = "Admin"


class LandedCostPaymentCreate(BaseModel):
    amount: float = Field(..., ge=0)
    cash_type: str = "kas_besar"      # kas_kecil | kas_besar (sumber dana); PK-20 — diturunkan dari rekening
    account_id: str = ""              # PK-20 — rekening sumber (`bank_accounts` milik PT voucher); kosong = rekening tunggal
    entity_id: str = ""               # PK-20 — DIABAIKAN: kas selalu milik PT voucher (`02` §3.4 N1)
    method: str = "transfer"          # transfer | tunai | giro
    notes: str = ""
    paid_at: str = ""
    created_by: str = "Admin"


class LandedCostDecision(BaseModel):
    notes: str = ""                   # alasan reject/cancel


# ── Fase 5.5 (P0-3): Faktur Pajak Masukan (Input VAT) dari Vendor Bill ─────────
class InputTaxInvoiceCreate(BaseModel):
    vendor_bill_id: str               # Vendor Bill sumber (posted/paid, ber-PPN)
    nsfp: str                         # Nomor Seri Faktur Pajak supplier (16-digit; dedupe)
    faktur_date: str = ""             # tanggal faktur pajak supplier (default = bill_date)
    kode_transaksi: str = "01"        # kode transaksi faktur (default 01)
    notes: str = ""
    created_by: str = "Admin"


class InputTaxInvoiceCancel(BaseModel):
    reason: str                       # alasan pembatalan (wajib)


# ── Fase 6.1 (P1): RFQ / Quotation ────────────────────────────────────────────
class RFQItemInput(BaseModel):
    product_id: str
    quantity: float = Field(..., ge=0)
    unit: str = ""                    # kosong = satuan dasar barangnya
    note: str = ""
    line_id: str = ""
    # FASE U — DUA SATUAN: jumlah gulungan (roll) di samping ukuran (`quantity`+`unit`).
    # `None` = dokumen/baris ini tidak menyebut jumlah roll (dokumen LAMA tampil "—",
    # BUKAN "0 roll" yang menyesatkan). Diisi manual saat memesan (rencana), atau
    # DIHITUNG dari roll nyata saat penerimaan/pengiriman/retur (lihat §U.D rencana).
    qty_rolls: Optional[int] = Field(None, ge=0)
    # Keputusan pemilik 2026-08-19: panjang 1 PANEL berbeda PER PESANAN, jadi
    # faktornya ditulis di BARIS dokumen — hanya sah untuk satuan yang masternya
    # ber-`factor_per_document=true` (mis. PANEL); dijaga `uom_service.line_factor`.
    unit_factor: Optional[float] = Field(None, gt=0)
    unit_factor_to: str = ""


class RFQCreate(BaseModel):
    source: str = "manual"            # "manual" | "pr"
    pr_id: str = ""                   # bila source=pr
    title: str = ""
    entity_id: str = ""
    ship_to_site_id: str = ""         # PP-07 — lokasi kirim; kosong = ikut permintaannya
    warehouse_id: str = ""
    route_reason: str = Field("", max_length=300)   # P05 DEC-07 — alasan membeli jadi barang yang biasanya dimakloon
    items: List[RFQItemInput] = []    # diabaikan bila source=pr (ditarik dari PR)
    supplier_ids: List[str] = []      # supplier yang diundang
    needed_by_date: str = ""
    due_date: str = ""                # batas akhir penawaran
    notes: str = ""
    created_by: str = "Admin"


class RFQQuoteLine(BaseModel):
    line_id: str
    price: float = Field(0, ge=0)
    available: bool = True
    note: str = ""


class RFQQuoteSubmit(BaseModel):
    supplier_id: str
    lines: List[RFQQuoteLine] = []
    valid_until: str = ""
    lead_time_days: int = Field(0, ge=0)
    price_includes_ppn: Optional[bool] = None   # PP-07 — harga penawarannya sudah termasuk PPN? None = pengaturan PT
    note: str = ""


class RFQLineAward(BaseModel):
    line_id: str
    supplier_id: str
    price: float = Field(0, ge=0)


class RFQAward(BaseModel):
    mode: str = "full"                # "full" | "line"
    full_supplier_id: str = ""        # bila mode=full
    line_awards: List[RFQLineAward] = []  # bila mode=line
    over_reason: str = ""             # G7-T3 — wajib bila pembeliannya melebihi kebutuhan pesanan khusus
    price_includes_ppn: Optional[bool] = None   # PP-07 — untuk penawaran yang tidak menyebut dasar PPN-nya; None = pengaturan PT
    route_reason: str = Field("", max_length=300)
    accept_expired: bool = False      # penawaran yang masa berlakunya lewat sudah dipastikan ke pemasoknya
    seen: Dict[str, str] = {}         # pemasok → `quoted_at` penawaran yang tampil di layar penetapnya


class RFQDecision(BaseModel):
    reason: str = ""


# ── Fase 6.2 (P1): QC 4-Point Inspection per roll ─────────────────────────────
class RollDefectInput(BaseModel):
    point_value: int                  # 1..4 (severity 4-point)
    count: int = 0                    # jumlah defect pada nilai poin ini
    note: str = ""
    interval: Optional[int] = None    # L05 LN-051 — indeks interval 15 yard (0 = 0–15); None = tanpa posisi
    code: str = ""                    # L05 — kode cacat (kamus final menunggu KLX-02)
    at_yard: Optional[float] = Field(None, ge=0, le=100000)   # G3-C — letak persis (yard ke berapa); `interval` diturunkan darinya


class RollInspectionInput(BaseModel):
    defects: List[RollDefectInput] = []
    gsm_actual: OptQtyDecimal = None      # gramasi aktual (PS-15 — desimal koma didukung)
    width_actual: OptQtyDecimal = None    # lebar aktual (PS-15 — desimal koma didukung)
    note: str = ""
    # FASE C (D-10) — titik input LOT saat inspeksi: petugas QC melengkapi/memperbaiki
    # nomor lot supplier & dye lot/shade. Penegakan mengikuti pengaturan (warn/block).
    supplier_lot: str = ""
    dye_lot: str = ""
    shade_ref: str = ""
    # Trial 22 Okt (F5) — grade roll diisi petugas QC (wajib selama `qc.grade_from_points` mati).
    grade: str = ""


class PurchaseReturnItem(BaseModel):
    product_id: str
    quantity: float = Field(..., ge=0)
    unit: str = "meter"
    price: float = Field(0.0, ge=0)
    reason: str = ""                  # cacat | salah_kirim | kelebihan | lain
    condition: str = "damaged"        # damaged | ok
    roll_ids: List[str] = []          # S#2026-07-21 — retur PRESISI per roll/lot (opsional)
    # 23 Okt — alasan, kondisi & checklist PER ROLL (sama dengan retur pelanggan).
    roll_details: Dict[str, ReturnRollDetail] = {}
    # FASE U — DUA SATUAN: jumlah gulungan (roll) di samping ukuran (`quantity`+`unit`).
    # `None` = dokumen/baris ini tidak menyebut jumlah roll (dokumen LAMA tampil "—",
    # BUKAN "0 roll" yang menyesatkan). Diisi manual saat memesan (rencana), atau
    # DIHITUNG dari roll nyata saat penerimaan/pengiriman/retur (lihat §U.D rencana).
    qty_rolls: Optional[int] = Field(None, ge=0)


class PurchaseReturnCreate(BaseModel):
    supplier_id: str = ""
    po_id: str = ""                   # opsional — retur bisa tanpa PO referensi
    warehouse_id: str = ""
    items: List[PurchaseReturnItem]
    reason: str = ""
    notes: str = ""
    entity_id: str = ""
    submit_now: bool = False
    created_by: str = "Admin"
    # R4 — alur RMA lintas supplier (requested→shipped→accepted/rejected→goods_back).
    #   supplier_flow=False → alur DIRECT (approve langsung konsumsi stok + Nota Debit + GL).
    supplier_flow: bool = False
    origin_sales_return_id: str = ""  # link ke retur JUAL asal (chain retur jual→beli)
    bypass_import_policy: bool = False  # override guard §J (impor & tak-returnable) — audit-only


class PurchaseReturnDecision(BaseModel):
    notes: str = ""


class PurchaseReturnApproval(PurchaseReturnDecision):
    nilai_dilihat: Optional[float] = None   # PP-12 — nilai retur yang tampil di layar penyetujunya; tidak dikirim = yang tersimpan di returnya


class PurchaseReturnPriceLine(BaseModel):
    """PP-07 — `line` = urutan barang di returnya (mulai 0); `price` = harga beli per satuan baris itu, tanpa PPN."""
    line: int = Field(ge=0)
    price: float = Field(gt=0)


class PurchaseReturnPriceIn(BaseModel):
    prices: List[PurchaseReturnPriceLine] = Field(min_length=1)


# ── R4 — Supplier RMA lifecycle inputs ───────────────────────────────────────
class SupplierShipInput(BaseModel):
    """Cara barang retur sampai ke pemasok. `ship_method`: own_fleet | expedition | supplier_pickup (kosong = panggilan
    lama yang tidak menyebutnya); `ship_date` TTTT-BB-HH, kosong = hari ini."""
    notes: str = ""
    ship_method: str = ""
    carrier: str = ""
    tracking_no: str = ""
    ship_date: str = ""


class SupplierAcceptInput(BaseModel):
    outcome: str = "ap_credit"        # refund | ap_credit
    notes: str = ""
    # R5.3 — akun Kas/Bank untuk outcome 'refund' (supplier kembalikan dana tunai). Default 1-1100.
    refund_account_code: str = ""
    # PK-20 — rekening penerima refund (`bank_accounts`, milik PT retur); kosong = rekening tunggal PT jenis kas itu.
    refund_account_id: str = ""
    # 23 Okt — supplier menerima SEBAGIAN: roll yang ia tolak tidak ikut Nota Debit dan menunggu "barang kembali".
    rejected_rolls: List[SupplierRollRejectIn] = []
    # PP-12 — nilai retur seutuhnya yang tampil di layar pencatatnya; tidak dikirim = yang tersimpan (yang disetujui).
    nilai_dilihat: Optional[float] = None


class SupplierRejectInput(BaseModel):
    reason: str = ""


class GoodsBackRegradeLine(BaseModel):
    roll_id: str
    grade: str = ""                   # "" = pertahankan grade saat ini


class GoodsBackInput(BaseModel):
    regrade: List[GoodsBackRegradeLine] = []
    warehouse_id: str = ""            # "" = kembali ke gudang asal retur
    notes: str = ""


class SalesToPurchaseReturnInput(BaseModel):
    """R4 — buat Retur Beli dari Retur Jual (barang cacat dari customer diteruskan ke supplier)."""
    roll_ids: List[str] = []          # roll karantina/available dari retur jual (kosong = semua kandidat)
    supplier_id: str = ""             # kosong = resolve dari PO terakhir produk
    warehouse_id: str = ""
    reason: str = ""
    notes: str = ""
    bypass_import_policy: bool = False


class POReceiveItem(BaseModel):
    """Penerimaan 1 baris PO (scan receive).

    FASE F-1 (F1-01) — **satuan supplier**: bila `doc_uom` + `doc_qty` diisi, server
    mengonversi ke satuan task (`wms_tasks.unit`) dan `actual_qty` DIABAIKAN. Bila kosong,
    perilaku lama dipakai apa adanya (backward-compatible 100%).

    `doc_qty` tidak dipagari `gt=0` (hanya `ge=0`) supaya qty **0** — salah ketik yang wajar
    di gudang — dijawab **400 dengan pesan Indonesia yang actionable**, bukan 422 detail
    Pydantic. Nilai NEGATIF tetap ditolak lapis skema (INV-NUM-01).
    """
    product_id: str
    # FIX-3a (B3b INP-10) — koma desimal Indonesia ("12,5") diterima (HP & desktop mengirim teks apa adanya).
    actual_qty: QtyDecimal = Field(0, ge=0, allow_inf_nan=False)
    doc_uom: str = ""                     # F1-01 — satuan pada surat jalan supplier
    doc_qty: OptQtyDecimal = Field(None, ge=0)   # F1-01 — qty apa adanya dari surat jalan
    variance_override_reason: str = ""    # F1-06 — lanjutkan walau di luar batas (tercatat audit)
    batch: str = ""
    lot: str = ""
    dye_lot: str = ""                     # P0-4 — dye lot aktual (warna/celup) per terima
    grade: str = ""                       # P0-4 — grade aktual saat terima ("" = default A)
    roll_id: str = ""
    bin_id: str = ""


class ReceiveUomPreviewIn(BaseModel):
    """FASE F-1 (F1-05) — pratinjau konversi satuan supplier (tidak menulis apa pun).

    `doc_qty` dipagari `ge=0` (bukan `gt=0`) supaya qty **0** dijawab **400 dengan pesan
    berbahasa Indonesia yang actionable** dari service — petugas gudang tidak bisa membaca
    422 detail Pydantic. Nilai NEGATIF tetap ditolak lapis skema (INV-NUM-01).
    """
    doc_uom: str = ""
    doc_qty: float = Field(0, ge=0)


class GRRollLine(BaseModel):
    """P0-4 — satu roll fisik saat Goods Receipt (panjang + dye lot + grade per roll).
    Fase 8 (catch-weight): `weight` = berat aktual roll (kg, opsional). Untuk PO yang
    dibeli per kg, isi `weight`; `length` (meter aktual) opsional → diturunkan dari faktor."""
    length: float = 0                     # panjang roll (base/meter; utk PO per-panjang)
    weight: float = Field(0, ge=0)                     # berat roll (kg) — catch-weight aktual (opsional)
    dye_lot: str = ""
    grade: str = "A"
    defects: List[str] = []


class GRCompletePayload(BaseModel):
    """P0-4 — body opsional saat selesaikan GR. Bila `rolls` diisi → multi-roll
    dengan dye_lot/grade per roll; bila kosong → satu roll pakai dye_lot/grade default.
    FASE B (D-07): `variance_override_reason` dipakai bila selisih berat/panjang hasil
    konversi vs aktual melewati batas blokir dan user berwenang tetap melanjutkan."""
    dye_lot: str = ""
    grade: str = ""
    rolls: List[GRRollLine] = []
    variance_override_reason: str = ""
    # FASE R0 — nomor surat jalan SUPPLIER (dicocokkan dengan SJ fisik pengirim)
    supplier_dn: str = ""
    # FASE C (D-10/D-26/D-27) — titik input LOT saat penerimaan.
    # `supplier_lot` = nomor lot versi supplier; `lot_number` opsional untuk
    # menempelkan penerimaan ini ke lot yang SUDAH ada (mis. sisa kiriman batch sama).
    supplier_lot: str = ""
    lot_number: str = ""
    shade_ref: str = ""
    roll_di_lantai: Optional[int] = Field(None, ge=0)   # BM-1 — jawaban atas 409 `HITUNG_LANTAI`


class QCDecision(BaseModel):
    """Depth #3a + P0-4 — keputusan inspeksi QC untuk 1 inbound task (qty dalam unit task)."""
    accept_qty: float = Field(0.0, ge=0)
    reject_qty: float = Field(0.0, ge=0)
    reject_disposition: str = "damaged"   # damaged | return
    # FIX-6 (keputusan pemilik 10 Nov, D2) — WAJIB bila disposisi `return`: replace (ganti barang) | bill_cut (potong
    # tagihan); alasan K-14 (kosong → memakai `reason`).
    return_remedy: str = ""
    return_remedy_reason: str = ""
    accept_grade: str = ""                # PP-17 — kosong = tiap roll tetap grade hitungannya; terisi = semua roll diterima (Master Grade)
    defects: List[str] = []               # P0-4 — profil cacat (mis. ["belang", "noda"])
    reason: str = ""


# ─── FASE E — Sourcing PR: realisasi ke PO / Order Makloon ───────────────────

class PRRef(BaseModel):
    pr_id: str
    line_nos: List[int] = Field(default_factory=list)


class PRRealizeItemIn(POItemCreate):
    """Barang di form Buat PO yang dibuka dari permintaan. Jumlahnya tidak dikirim = seluruh sisa permintaannya; dikirim kosong atau 0 = ditolak."""
    quantity: OptQtyDecimal = Field(None, ge=0)

    def isian(self) -> Dict[str, Any]:
        d = self.model_dump()
        if "quantity" in self.model_fields_set and self.quantity is None:
            d["quantity"] = 0.0
        if "discount_percent" not in self.model_fields_set and not self.price > 0:
            d["discount_percent"] = None   # harga dan diskonnya dicari bersama
        return d


class PRRealizeManyIn(BaseModel):
    """PP-07 — satu-satunya pintu simpan "permintaan → PO": satu atau beberapa PR (badan usaha, lokasi & supplier sama), semua barisnya atau
    yang dipilih, menjadi SATU PO. Isiannya form Buat PO yang sudah terisi dari permintaannya."""
    pr_refs: List[PRRef] = Field(default_factory=list)
    supplier_id: str = ""             # kosong = pemasok yang disebut permintaannya
    ship_to_site_id: str = ""         # kosong = lokasi permintaannya
    warehouse_id: str = ""
    expected_delivery_date: Optional[str] = None   # tidak dikirim = tanggal dibutuhkan di permintaannya; dikosongkan = belum ditentukan
    notes: str = ""
    # Yang diubah di form, per barang; harga 0 = dicari server. Barang yang tidak ada di permintaannya ikut dibeli di PO yang sama.
    items: List[PRRealizeItemIn] = Field(default_factory=list)
    order_discount_percent: float = Field(0, ge=0, le=100)
    tax_mode: str = ""
    payment_term_code: str = ""
    price_includes_ppn: Optional[bool] = None
    budget_dimension: str = ""
    budget_key: str = ""
    supplier_reason: str = ""         # G1-H — wajib bila pemasoknya bukan pemenang sample pesanan khusus
    over_reason: str = Field("", max_length=300)    # wajib bila pembeliannya melebihi sisa permintaan atau kebutuhan pesanan khusus
    route_reason: str = Field("", max_length=300)   # alasan membeli jadi untuk barang tambahan yang biasanya dimakloon


class PRRealizeMakloonIn(BaseModel):
    """Realisasi SATU baris PR ber-mode `makloon` menjadi Order Makloon.

    `payload` kosong ⇒ server memakai prefill dari Resep Proses (1 klik dari PR)."""
    line_no: int = Field(..., ge=1)
    payload: Dict[str, Any] = Field(default_factory=dict)
