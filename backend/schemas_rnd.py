"""FASE F — Schemas **R&D & Design** (`md_specs`, `md_samples`).

Di-re-export lewat `schemas.py`. Rujukan: `docs/KN_31_PLAN_FASE_F_RND_DESIGN.md`
(PS-12 alur R&D · PS-13 warna berstandar · PS-14 design/pattern · PS-18 iterasi round
· PS-19 stok sample). Angka desimal memakai tipe `QtyDecimal`/`MoneyDecimal` supaya
input "10,5" maupun "10.5" diterima seragam (PS-15 / R5).
"""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from core_utils import MoneyDecimal, OptQtyDecimal, QtyDecimal


class SpecTarget(BaseModel):
    """Target teknis kain yang diminta R&D (dipakai membentuk produk saat ACC)."""
    stage: str = "finished"
    fabric_type: str = ""          # WAJIB (INV-DOMAIN-02) — woven | knit
    gramasi: OptQtyDecimal = None  # GSM — wajib untuk stage >= grey (D-22)
    lebar: OptQtyDecimal = None    # cm
    yarn_count: str = ""
    yarn_count_system: str = ""
    # MD-01 — isian khas BENANG (stage `yarn`): bukan gramasi/lebar.
    yarn_material: str = ""
    yarn_ply: str = ""
    yarn_twist: str = ""
    yarn_dye_status: str = ""
    epi: OptQtyDecimal = None
    ppi: OptQtyDecimal = None
    warp_count: str = ""
    weft_count: str = ""
    reed_width: OptQtyDecimal = None
    grade: str = ""


class ColorTarget(BaseModel):
    """Warna target. Dari Pustaka (`color_id`/`code`) ATAU — UAT 24 Okt (P4.4) — warna BARU labdip produk baru:
    nama + hex + Pantone (wajib saat dikirim ke supplier). Pustaka lahir dari labdip yang di-ACC."""
    color_id: str = ""
    code: str = ""
    name: str = ""
    hex: str = ""
    pantone_code: str = ""
    family: str = ""
    note: str = ""          # G1-A — catatan warna dari pesanan khusus ikut terbawa


class SpecInput(BaseModel):
    template_id: str = ""
    target_product_id: str = ""
    variant_attrs: Dict[str, str] = Field(default_factory=dict)
    variant_options: Dict[str, str] = Field(default_factory=dict)
    # UAT 24 Okt (P5.3) — nilai sumbu BARU (mis. warna hasil labdip ACC): {sumbu: {code, label, value, hex}};
    # ditambahkan ke induk saat spesifikasi di-ACC, bersamaan dengan kelahiran SKU.
    new_axis_values: Dict[str, Dict[str, str]] = Field(default_factory=dict)
    title: str = ""
    category: str = ""
    base_unit: str = ""
    sku_hint: str = ""                  # kode SKU usulan (dipakai saat ACC)
    sample_type_hint: str = "labdip"    # labdip | proofing | bulk_sample
    target: SpecTarget = Field(default_factory=SpecTarget)
    color_target: ColorTarget = Field(default_factory=ColorTarget)
    design_id: str = ""
    design_version: int = 0
    customer_id: str = ""
    so_id: str = ""
    target_price: MoneyDecimal = 0
    notes: str = ""
    line_code: str = ""                 # FASE L — lini kerja MD (woven/knit/printing/…)
    base_fabric_template_id: str = ""   # kain dasar dari master data (mis. woven polos utk labdip/printing)


class SpecPatch(BaseModel):
    template_id: Optional[str] = None
    base_fabric_template_id: Optional[str] = None
    target_product_id: Optional[str] = None
    variant_attrs: Optional[Dict[str, str]] = None
    variant_options: Optional[Dict[str, str]] = None
    new_axis_values: Optional[Dict[str, Dict[str, str]]] = None   # induk yang baru dipilih saat mengubah
    title: Optional[str] = None
    category: Optional[str] = None
    base_unit: Optional[str] = None
    sku_hint: Optional[str] = None
    sample_type_hint: Optional[str] = None
    target: Optional[SpecTarget] = None
    color_target: Optional[ColorTarget] = None
    design_id: Optional[str] = None
    design_version: Optional[int] = None
    customer_id: Optional[str] = None
    so_id: Optional[str] = None
    target_price: Optional[float] = None
    notes: Optional[str] = None


class ReasonBody(BaseModel):
    reason: str = Field(..., min_length=5)   # K-14 (26 Okt): alasan minimum seragam 5 huruf
    note: str = ""


class ReleaseBody(ReasonBody):
    override_reason: str = ""   # W2-REQ-03 — wajib bila uji wajib belum ACC


class SpecApproveBody(BaseModel):
    """ACC spesifikasi → produk lahir (lifecycle `disetujui`, BELUM boleh dijual)."""
    sku: str = ""
    name: str = ""
    price: MoneyDecimal = 0
    note: str = ""
    override_reason: str = ""   # W2-REQ-03
    warna_sama: bool = False    # T-31 — "NAVY" dan "NAVY 5A" ditegaskan sebagai warna yang sama
    contract_valid_to: str = Field("", max_length=10)   # T-31 — tanggal baru bila masa berlaku kontrak pemenangnya sudah lewat


class SampleInput(BaseModel):
    spec_id: str = ""
    # Konsolidasi: spesifikasi produk boleh langsung diisi saat membuat permintaan sample
    # (tanpa membuka tab Spesifikasi terpisah). Diabaikan bila `spec_id` sudah diisi.
    spec: Optional[SpecInput] = None
    # FASE S — BOLEH LEBIH DARI SATU jenis (labdip + handfeel + proofing). Kosong =
    # ambil usulan dari master lini (`product_lines.sample_types_default`), bukan
    # bawaan yang diketik di kode.
    sample_types: List[str] = Field(default_factory=list)
    # Kompatibilitas pemanggil lama (skrip & integrasi yang masih mengirim tunggal).
    # SENGAJA tidak diberi bawaan "labdip": bawaan di sini akan mengalahkan usulan
    # master lini dan membuat masternya tampak tidak berpengaruh.
    sample_type: str = ""
    title: str = ""
    brief: str = ""
    color_target: ColorTarget = Field(default_factory=ColorTarget)
    design_id: str = ""
    design_version: int = 0
    customer_id: str = ""
    so_id: str = ""
    target_date: str = ""
    qty_requested: QtyDecimal = 0
    unit: str = ""
    line_code: str = ""                # FASE L — lini kerja MD (warisi spec bila kosong)
    product_id: str = ""               # P05 IMP-17 — uji tambahan untuk SKU aktif (tanpa spesifikasi/SKU baru)
    revalidation_supplier_id: str = ""  # L03 LN-034 — supplier/mitra yang diuji ulang (hasil per supplier)
    revalidation_reason: str = ""       # L03 LN-034 — alasan siklus
    # UAT 24 Okt (P4.2) — rantai produk baru: labdip merujuk handfeel ACC (induk).
    parent_sample_id: str = ""
    # Keputusan pemilik K-16 (26 Okt) — labdip produk baru TANPA handfeel ACC: boleh dengan alasan (≥ 5 huruf, tercatat).
    chain_override_reason: str = ""
    base_fabric_override_reason: str = ""   # MP-T3 (K-72) — kain dasar proofing menyimpang (tahap/jenis kain)
    # UAT 24 Okt (P4.3) — labdip MULTI-WARNA: ≥2 warna → satu sampel per warna dalam satu kelompok.
    color_targets: List[ColorTarget] = Field(default_factory=list)
    special_order_id: str = ""          # diisi jalur pesanan khusus (bebas aturan rantai produk baru)


class SamplePatch(BaseModel):
    title: Optional[str] = None
    brief: Optional[str] = None
    color_target: Optional[ColorTarget] = None
    design_id: Optional[str] = None
    design_version: Optional[int] = None
    target_date: Optional[str] = None
    qty_requested: Optional[float] = None
    unit: Optional[str] = None
    # FASE S — jenis boleh ditambah selama permintaan masih terbuka; tautan pesanan
    # & pelanggan bisa dipasang belakangan (user story S.F-2).
    sample_types: Optional[List[str]] = None
    so_id: Optional[str] = None
    customer_id: Optional[str] = None


class SampleSendBody(BaseModel):
    """Kirim permintaan ke ≥1 supplier × ≥1 jenis (bisa dibandingkan hasilnya)."""
    supplier_ids: List[str] = Field(default_factory=list)
    # Kosong = semua jenis yang diminta dokumen. Diisi bila pemakai hanya ingin
    # mengirim sebagian (mis. labdip dulu, handfeel menyusul).
    type_codes: List[str] = Field(default_factory=list)
    due_date: str = ""
    note: str = ""


class RoundOpenBody(BaseModel):
    supplier_id: str
    # FASE S — WAJIB diisi bila dokumen menempuh >1 jenis; server menolak bila kosong
    # supaya round tidak pernah masuk ke rangkaian yang salah.
    type_code: str = ""
    due_date: str = ""
    note: str = ""
    reason: str = ""          # wajib bila melewati batas `rnd.max_rounds`


class RoundSubmitBody(BaseModel):
    """Setor hasil round.

    FASE S — `measurements` sengaja **bebas-kunci** (`Dict[str, float|None]`), bukan
    5 field tetap seperti sebelumnya. Kolom yang WAJIB diisi ditentukan master jenis
    (`sample_types.measurement_fields`) dan divalidasi di layanan; skema yang
    mengunci 5 nama justru sumber cacatnya — `handfeel_score` tidak punya tempat
    sementara `delta_e` diminta pada jenis yang tidak mengukur warna.
    """
    note: str = ""
    measurements: Dict[str, Optional[float]] = Field(default_factory=dict)
    cost: MoneyDecimal = 0
    performed_by_user_id: str = ""   # W2-REQ-01 — pelaksana fisik (wajib), terpisah dari penginput


class RoundAssessBody(BaseModel):
    result: str            # acc | revisi | tolak
    score: OptQtyDecimal = None
    note: str = ""


class SampleDecideBody(BaseModel):
    supplier_id: str = ""
    reason_code: str = ""
    result: str = ""            # L03 LN-034 — uji ulang: pass | fail (tanpa harga/kontrak)
    contract_id: str = ""       # L03 LN-034 — referensi kontrak existing (opsional, tidak diubah)
    note: str = ""
    price: MoneyDecimal = 0
    supplier_sku: str = ""
    # 23 Okt — nama barang versi supplier (dual name KN-supplier). Dulu TIDAK ada di skema → isian modal
    # "Nama barang versi supplier" dibuang diam-diam dan roll tidak membawa nama versi supplier.
    supplier_item_name: str = ""
    supplier_uom: str = ""
    moq: QtyDecimal = 0
    lead_time_days: int = 0
    valid_to: str = ""
    # Diisi SAAT sampling ACC (bukan di awal): nama & kode warna versi supplier → disinkronkan ke pustaka warna.
    supplier_color_name: str = ""
    supplier_color_code: str = ""
    # Sekaligus ACC spesifikasi → master produk (SKU) lahir sebagai varian induk / produk konsep.
    approve_spec: bool = False
    product_sku: str = ""
    product_name: str = ""
    warna_sama: bool = False    # T-31 — lihat SpecApproveBody
    contract_valid_to: str = Field("", max_length=10)
    override_reason: str = ""   # W2-REQ-03
    tariff_mode: str = ""   # MP-T3 (K-68) — pemenang mitra makloon: "per_proses" (bawaan) atau "borongan" (per lot)


class IssueMaterialBody(BaseModel):
    roll_id: str
    qty: QtyDecimal
    note: str = ""


# ─── FASE S — pelaksanaan sample (user story S.F-4) ──────────────────────────
class SampleFinishBody(BaseModel):
    """Tandai sample JADI. Tanggal kosong = hari ini (dicatat penuh dengan jam)."""
    date: str = ""
    note: str = ""


class SampleDeliverBody(BaseModel):
    """Catat sample dikirim — `to` WAJIB (pelanggan/sales/supplier/internal).

    `to` tidak diberi bawaan DENGAN SENGAJA: bawaan apa pun akan membuat separuh
    dokumen bertujuan "pelanggan" hanya karena tombolnya ditekan cepat, dan laporan
    pengiriman sample berhenti bisa dipakai.
    """
    to: str = Field(..., min_length=2)
    to_name: str = ""
    date: str = ""
    note: str = ""


class DesignVersionBody(BaseModel):
    note: str = ""
    repeat_cm: OptQtyDecimal = None
    color_count: Optional[int] = None
    screen_count: Optional[int] = None


class DesignMasterPatch(BaseModel):
    """Perluasan master design (PS-14) pada koleksi `design_gallery` yang SUDAH ADA."""
    code: Optional[str] = None
    design_type: Optional[str] = None      # motif | pattern | artwork
    repeat_cm: Optional[float] = None
    color_count: Optional[int] = None
    screen_count: Optional[int] = None
    status: Optional[str] = None           # draft | approved | retired
