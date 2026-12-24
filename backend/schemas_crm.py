"""CRM / Sales Force request schemas (KN_17 CRM-lite).

Dipisah dari schemas.py untuk menjaga batas ukuran file. Di-reekspor oleh
schemas.py agar `from schemas import ContactInfo, ...` tetap berfungsi.
"""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
from services.customer_identity import SEGMENTS
from services.text_normalize import PhoneStr


class ContactInfo(BaseModel):
    """Multi-PIC kontak customer (KN_17 §2)."""
    name: str
    role: str = ""
    phone: PhoneStr = ""
    email: str = ""
    is_primary: bool = False


class SalesTeamMember(BaseModel):
    sales_id: str = ""
    name: str = ""
    role: str = "co"            # "pic" (penanggung jawab) | "co" (co-sales)
    split_pct: float = Field(0, ge=0, le=100)        # 0–100; total seluruh anggota harus = 100 bila sales_team diisi


class CustomerAddressPatch(BaseModel):
    """PLG-T3 — ubah satu alamat pelanggan (`PATCH /customers/{id}/addresses/{address_id}`). Semua opsional; field yang
    tidak dikenal (mis. `is_primary`, `id`) ditolak 422 — utama kirim lewat `POST …/primary`, utama tagih `…/billing`."""
    model_config = ConfigDict(extra="forbid")
    label: Optional[str] = None
    recipient_name: Optional[str] = None
    phone: PhoneStr = ""
    city: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    province: Optional[str] = None
    province_code: Optional[str] = None
    city_code: Optional[str] = None
    district: Optional[str] = None
    district_code: Optional[str] = None
    postal_code: Optional[str] = None


class PaymentProfile(BaseModel):
    """Profil pembayaran default customer (KN_17 §5.1)."""
    allowed_methods: List[str] = Field(default_factory=lambda: ["tunai", "tempo"])
    default_method: str = "tempo"          # kontan|tunai|tempo|dp|bertahap
    term_days: int = Field(30, ge=0)                     # untuk 'tempo'
    dp_percent: float = Field(0, ge=0, le=100)                    # untuk 'dp'
    installment_count: int = Field(0, ge=0)               # untuk 'bertahap'
    installment_interval_days: int = Field(30, ge=0)


class CustomerPatch(BaseModel):
    """PLG-T4 — isian `PATCH /customers/{id}` (`data`), diolah `customer_write_service.update_customer`. Semua opsional;
    aturan hanya diperiksa untuk isian yang BERUBAH. Isian lain ditolak 422 (`extra="forbid"`); kunci yang punya jalur
    sendiri (PT/sales → Pindah Sales, alamat → daftar alamat, isian usang) dijawab router dengan galat berkalimat
    sebelum model ini dibaca. `phone` sengaja teks biasa: dibakukan pintu hanya bila berubah (data lama `08…` tidak
    dipaksa rapi)."""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = None
    pic_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    npwp: Optional[str] = None
    tax_profile: Optional[Dict[str, Any]] = None
    segment: Optional[Literal[SEGMENTS]] = None
    tags: Optional[List[str]] = None
    contacts: Optional[List[ContactInfo]] = None
    payment_profile: Optional[PaymentProfile] = None
    lot_policy: Optional[Literal["", "prefer_single", "strict_single", "allow_mixed"]] = None
    enforce_single_dye_lot: Optional[bool] = None
    sales_team: Optional[List[SalesTeamMember]] = None
    status: Optional[Literal["active", "inactive"]] = None
    # G2-A — DOMISILI toko (kota, dipakai cek kembar), bukan alamat kirim (`…/addresses`).
    city: Optional[str] = None
    city_code: Optional[str] = None
    province: Optional[str] = None
    province_code: Optional[str] = None
    district: Optional[str] = None
    district_code: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    alasan_kembar: str = ""


class CustomerReassign(BaseModel):
    """Pindah sales / PT pengelola toko (izin `sales_force.assign`, teraudit) — KN_17 §3; PLG-T2 pintu
    `customer_ownership.pindah_pengelola`. `assigned_sales_id` kosong = lepas dari sales. `reason` WAJIB (≥ 5 huruf):
    diperiksa pintu → 400 `ALASAN_WAJIB` berkalimat (bukan 422 skema). `to_entity_id` kosong = PT pengelola sekarang."""
    assigned_sales_id: str
    reason: str = ""
    to_entity_id: str = ""


class SalesTargetCreate(BaseModel):
    """Target sales per periode (KN_17 §6.1)."""
    sales_id: str
    entity_id: str = ""
    period_type: str = "month"            # month|quarter|year
    period: str                            # mis. 2026-06
    target_sales_amount: float = Field(0, ge=0)
    target_collection_amount: float = Field(0, ge=0)
    target_new_customers: int = 0
    target_focus_products: List[str] = Field(default_factory=list)
    notes: str = ""


class IncentiveTier(BaseModel):
    min_achievement: float = 0             # % capaian minimum
    rate: float = 0                         # % komisi pada tier ini


class SalesIncentiveCreate(BaseModel):
    """Skema insentif/komisi (KN_17 §6.2) — DEFAULT pencairan + tiered (S36)."""
    sales_id: str
    entity_id: str = ""
    period: str
    basis: str = "collection"             # collection|sales|tiered
    tiers: List[IncentiveTier] = Field(default_factory=list)
    bonus_new_customer: float = 0          # bonus per customer baru
    bonus_focus_product: float = 0
    notes: str = ""


class CreditOverrideCreate(BaseModel):
    """Permohonan izin kredit (KN_17 §5.2 / S37; CR-T3 — berlingkup, beralasan dari master alasan)."""
    customer_id: str = ""
    order_id: str = ""                     # CR-T3 — wajib bila `scope == "pesanan"`
    # PK-45 (CR-04) — nominal 0 (= tanpa batas) ditolak 400 berpesan di handler; negatif tetap ditolak skema.
    amount: float = Field(0, ge=0)
    scope: str = "pelanggan"               # CR-T3 — pesanan | pelanggan
    reason_code: str = ""                  # CR-T3 — wajib; master alasan ber-applies_to `credit_override`
    reason: str = ""                       # catatan (wajib bila alasan "Lainnya")
    entity_id: str = ""                    # CR-T3 — PT izin (N1: diadu dengan penugasan pengguna)
    rejection_id: str = ""                 # CR-T3 — penolakan gerbang yang dilanjutkan (opsional)
    evidence_url: str = ""


class CreditProfileRequestCreate(BaseModel):
    """CR-T1 — pengajuan perubahan profil kredit (POST /api/customers/{id}/credit-profile-requests).

    Tipe longgar disengaja: isian yang salah dijawab 400 berkalimat oleh `credit_profile_service`, bukan 422 skema."""
    entity_id: Optional[str] = None        # PT pesanan; kosong = PT aktif (resolve_requested_entity)
    changes: Optional[Any] = None          # {isian: nilai baru}
    reason: Optional[Any] = ""             # wajib, minimal 5 huruf (K-14)
    attachment_url: Optional[Any] = ""


class CreditProfileDecision(BaseModel):
    """CR-T1 — POST /api/credit-profile-requests/{id}/decision. `note` wajib saat menolak."""
    decision: Optional[Any] = None         # approve | reject
    note: Optional[Any] = ""


class CreditProfileCancel(BaseModel):
    """CR-T1 — POST /api/credit-profile-requests/{id}/cancel."""
    reason: Optional[Any] = ""


class CreditOverrideDecision(BaseModel):
    decision: str                          # approve|reject
    reason: str = ""


class CollectionFollowupCreate(BaseModel):
    """Jejak follow-up penagihan (KN_17 §7 / S39)."""
    customer_id: str
    order_id: str = ""
    note: str
    outcome: str = "contacted"            # contacted|promised|paid|no_response|escalated
    next_action_date: str = ""
    # CR-T5 — janji bayar: wajib bila `outcome == "promised"` (diperiksa `credit_desk_service.promise_fields`; tipe
    # longgar disengaja supaya isian salah dijawab 400 berkalimat, bukan 422 skema).
    promise_date: Optional[Any] = ""       # YYYY-MM-DD, tidak boleh lampau
    promise_amount: Optional[Any] = None   # > 0


class LeadConvert(BaseModel):
    """PLG-T5 — konversi lead → pelanggan (`POST /crm/leads/{id}/convert`). `customer_id` = tautkan ke toko yang ada
    (pemegang tidak diubah); kosong = buat toko baru lewat pintu tulis pelanggan: `name` (bawaan nama perusahaan lead),
    `pic_name` + `phone` (bawaan kontak lead), `city` (+ `LOCATION_KEYS`) wajib, `address` boleh menyusul (S2)."""
    model_config = ConfigDict(extra="forbid")
    customer_id: Optional[str] = None
    name: str = ""
    pic_name: str = ""
    phone: str = ""
    address: str = ""
    city: str = ""
    country: str = ""
    country_code: str = ""
    province: str = ""
    province_code: str = ""
    city_code: str = ""
    district: str = ""
    district_code: str = ""
    postal_code: str = ""
    alasan_kembar: str = ""


class DormancyDecision(BaseModel):
    """PLB-T6 — keputusan kasus toko tanpa belanja (`POST /customer-dormancy-cases/{id}/decide`). `to_sales_id` untuk
    `pindah_sales`/`pindah_pt`, `to_entity_id` hanya untuk `pindah_pt`; `pertahankan`/`lepas` mengabaikannya."""
    model_config = ConfigDict(extra="forbid")
    aksi: Literal["pertahankan", "pindah_sales", "pindah_pt", "lepas"]
    reason: str = ""
    to_sales_id: str = ""
    to_entity_id: str = ""


class ClaimRequestCreate(BaseModel):
    """PLB-T8 — `POST /customers/{id}/claim-requests`: alasan ingin memegang toko lepas (≥ 5 huruf diperiksa layanan)."""
    model_config = ConfigDict(extra="forbid")
    reason: str = ""


class ClaimDecision(BaseModel):
    """PLB-T8 — `POST /customer-claims/{id}/decide`."""
    model_config = ConfigDict(extra="forbid")
    aksi: Literal["setujui", "tolak"]
    reason: str = ""
