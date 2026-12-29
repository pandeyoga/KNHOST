"""FASE G-1 — Skema request amandemen dokumen (koreksi ber-alasan & ber-jejak)."""
from typing import List, Optional

from pydantic import BaseModel, Field


class AmendmentDecisionIn(BaseModel):
    action: str                      # approve | reject
    note: str = ""
    seen_delta: Optional[float] = None   # G6-B — dampak yang tampil di layar penyetuju; sudah berubah → 409 dengan angka barunya


class AmendmentTarikIn(BaseModel):
    note: str = Field(default="", max_length=400)


class AmendmentReasonIn(BaseModel):
    code: str
    label: str
    help: str = ""
    applies_to: List[str] = Field(default_factory=lambda: ["sales_order"])
    affects_master: bool = False
    status: str = "active"
