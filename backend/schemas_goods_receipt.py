"""GRN Fase 2 — skema Kedatangan Barang (Penerimaan berbasis Surat Jalan)."""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field
from input_rules import ReasonStr

from schemas_scan_label import ManualLabelIn


class GRNCreateIn(BaseModel):
    partner_type: Literal["supplier", "makloon"]
    partner_id: str = Field(..., min_length=1)
    # UAT 24 Okt (P9.3) — boleh kosong untuk kedatangan PO: gudangnya selalu gudang penerimaan PO (diisi server).
    warehouse_id: str = ""
    po_ids: List[str] = []
    mko_ids: List[str] = []


class GRNArrivalIn(BaseModel):
    """FIX-6 (keputusan pemilik 10 Nov, D9) — SATU kedatangan (satu SJ supplier) berisi barang beberapa PT:
    dipecah menjadi GRN per PT pemilik (× gudang penerimaan PO-nya), lintas PT dalam satu lokasi."""
    partner_id: str = Field(..., min_length=1)
    po_ids: List[str] = Field(..., min_length=1, max_length=50)


class GRNVersionIn(BaseModel):
    expected_version: int = Field(..., ge=1)


class GRNFinishIn(GRNVersionIn):
    roll_di_lantai: Optional[int] = Field(None, ge=0)   # BM-1 — jawaban atas 409 `HITUNG_LANTAI`


class GRNReasonIn(GRNVersionIn):
    reason: ReasonStr   # K-14 — FIX-3a: dihitung HURUF (5 spasi/"....." ditolak), satu validator bersama


class GRNDnPatch(GRNVersionIn):
    number: Optional[str] = None
    date: Optional[str] = None
    date_text: Optional[str] = None
    supplier_name_printed: Optional[str] = None
    recipient_name: Optional[str] = None
    po_refs: Optional[List[str]] = None
    other_refs: Optional[List[Dict[str, str]]] = None
    vehicle_plate: Optional[str] = None
    annotations: Optional[List[Dict[str, Any]]] = None


class GRNDeclared(BaseModel):
    qty: Optional[float] = Field(None, ge=0)
    unit: str = ""
    rolls: Optional[int] = Field(None, ge=0)
    weight_kg: Optional[float] = Field(None, ge=0)
    weight_basis: Optional[Literal["gross", "net", "unknown"]] = None
    grade: str = ""
    lot: str = ""


class GRNTargetIn(BaseModel):
    type: Literal["po_task", "mko_step"]
    task_id: str = ""
    mko_id: str = ""
    step_seq: Optional[int] = Field(None, ge=1)


class GRNLineIn(GRNVersionIn):
    declared: GRNDeclared = GRNDeclared()
    is_non_stock: bool = False
    target: Optional[GRNTargetIn] = None
    decision: Optional[Literal["accept", "reject_line", "pending"]] = None
    item_code: str = ""
    description: str = ""
    po_ref: str = ""
    role: Literal["output", "byproduct"] = "output"


class GRNExpectedRoll(BaseModel):
    seq: Optional[int] = Field(None, ge=1)   # G2-D — nomor roll di packing list tersimpan; kosong = baris baru
    length: Optional[float] = Field(None, ge=0)
    length_unit: str = ""
    weight_kg: Optional[float] = Field(None, ge=0)
    lot: str = ""
    grade: str = ""


class GRNLinePatch(GRNVersionIn):
    declared: Optional[GRNDeclared] = None
    is_non_stock: Optional[bool] = None
    target: Optional[GRNTargetIn] = None
    clear_target: bool = False
    decision: Optional[Literal["accept", "reject_line", "pending"]] = None
    item_code: Optional[str] = None
    description: Optional[str] = None
    po_ref: Optional[str] = None
    role: Optional[Literal["output", "byproduct"]] = None
    verified: Optional[bool] = None          # hasil OCR = usulan; manusia mencentang "sudah dicek"
    expected_rolls: Optional[List[GRNExpectedRoll]] = None   # Fase 6 — daftar roll packing list (bisa dikoreksi)


class GRNCatalogIn(GRNVersionIn):
    supplier_sku: str = Field(..., min_length=1)
    supplier_item_name: str = ""


class GRNModeIn(BaseModel):
    entity_id: str = Field(..., min_length=1)
    mode: Literal["legacy", "grn"]
    reason: ReasonStr   # FIX-3a — K-14 dihitung huruf


class GRNProfilePatch(BaseModel):
    number_locale: Optional[Literal["id", "en", "unknown"]] = None
    add_alias: Optional[str] = None
    remove_alias: Optional[str] = None
    remove_item_key: Optional[str] = None
    format_notes: Optional[str] = None
    clear_corrections: Optional[bool] = None


class GRNScanIn(BaseModel):
    raw: str = ""
    manual: Optional[ManualLabelIn] = None
    # BM-1 — jawaban atas 409 `ROLL_TADI`: ini roll yang ditanyakan (`roll_tadi` = id rollnya), atau roll lain dari yang ditanyakan (`roll_lain` = id rollnya).
    roll_tadi: str = ""
    roll_lain: str = ""
    expected_version: Optional[int] = None


class GRNCountRollIn(BaseModel):
    length: float = Field(0, ge=0)
    # Trial 22 Okt (D2) — satuan angka `length` yang diketik (satuan SJ/PO atau satuan dasar produk).
    # Kosong = satuan baris (seperti label layar); server mengonversi ke satuan dasar produk.
    length_unit: str = ""
    weight_kg: float = Field(0, ge=0)
    lot: str = ""
    grade: str = "A"
    expected_seq: Optional[int] = None       # Fase 6 — roll packing list yang sedang diukur
    roll_tadi: str = ""                      # BM-1 — sama dengan di GRNScanIn
    satukan_dari: str = ""                   # BM-1 — bersama `roll_tadi`: ukurannya diambil dari roll ini, lalu roll ini dibatalkan
    roll_lain: str = ""
    expected_version: Optional[int] = None


class GRNResolveIn(GRNVersionIn):
    action: Literal["accept_note", "claim_supplier", "claim_makloon", "reject_goods", "accept_bs"]   # BSK-T5 accept_bs
    reason: ReasonStr   # K-14 — FIX-3a: dihitung HURUF (5 spasi/"....." ditolak), satu validator bersama
