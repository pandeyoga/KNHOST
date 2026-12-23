"""FASE D — skema **PERMINTAAN DESAIN** (`<ENT>/DSR-#####`).

Batas tegas antar tiga dokumen desain (jangan dilanggar — kalau tidak, lahir
dokumen ke-4 yang tumpang tindih):
  * `design_requests` = **pekerjaan siapa & kapan** (penugasan, tenggat, keputusan)
  * `design_gallery`  = **artwork-nya** (berkas, versi, kode, ACC, nilai bintang)
  * `md_specs`        = **angka tekniknya** (gramasi, lebar, konstruksi)
"""
from typing import List, Optional

from pydantic import BaseModel, Field


class ColorTarget(BaseModel):
    """Warna yang diminta (dari Pustaka Warna / Pantone, atau warna bebas yang belum ada di Pustaka — G1-A)."""
    color_id: str = ""
    code: str = ""
    name: str = ""
    hex: str = ""
    pantone_code: str = ""
    note: str = ""


class DesignRequestCreate(BaseModel):
    source: str = "internal"          # so | customer | internal
    so_id: str = ""
    customer_id: str = ""
    line_code: str = ""
    target_type: str = "motif"        # LEGACY (motif | pattern | artwork) — layar kini memakai kategori
    #: Sinkron dengan Design Studio: Kategori Pattern + Kategori Design (master yang sama).
    category_code: str = ""
    design_category_code: str = ""
    brief: str = ""
    due_date: str = ""
    assigned_to: str = ""
    color_targets: List[ColorTarget] = Field(default_factory=list)
    #: Langsung diajukan (tanpa mampir status draf) — dipakai tombol "Ajukan" di layar.
    submit_now: bool = False


class DesignRequestUpdate(BaseModel):
    brief: Optional[str] = None
    due_date: Optional[str] = None
    target_type: Optional[str] = None
    category_code: Optional[str] = None
    design_category_code: Optional[str] = None
    line_code: Optional[str] = None
    color_targets: Optional[List[ColorTarget]] = None


class DesignRequestCreateDesign(BaseModel):
    """Desainer membuat desain di Design Studio LANGSUNG dari permintaan (tertaut otomatis)."""
    title: str = ""


class DesignRequestLinkDesign(BaseModel):
    """Menautkan desain yang sudah ada di Design Studio ke permintaan ini."""
    gallery_id: str


class DesignRequestAssign(BaseModel):
    assigned_to: str
    due_date: str = ""


class DesignRequestDeliver(BaseModel):
    gallery_id: str
    note: str = ""


class DesignRequestDecision(BaseModel):
    """Keputusan atasan. `reason` WAJIB untuk menolak/minta revisi & batal."""
    reason: str = ""
    note: str = ""
