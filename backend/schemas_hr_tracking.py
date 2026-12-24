"""HRD H2 schemas — Live Field Tracking + Visits.

Re-exported via schemas.py. Koleksi: hr_field_tracks (trk_), hr_visits (visit_).
Lihat memory/PLAN_HRD.md §FASE H2.
"""
from typing import List, Optional
from pydantic import BaseModel, Field


class PositionInput(BaseModel):
    """Push posisi GPS (REST fallback bila WS terblok ingress)."""
    lat: float
    lon: float
    accuracy: float = 0
    battery: Optional[float] = None


class VisitCheckIn(BaseModel):
    """Sales masuk kunjungan: toko (`customer_id`), prospek (`lead_id`), atau nama toko yang belum terdaftar."""
    customer_id: str = ""
    customer_name: str = ""
    lead_id: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    accuracy: Optional[float] = None   # ketelitian lokasi HP (meter)
    purpose: str = ""                  # enum domain `visit_purpose`; kosong = tujuan di rencana hari itu
    photo_url: str = ""
    notes: str = ""


class VisitLink(BaseModel):
    type: str                          # sales_order | sample | special_order | payment_report | receipt
    id: str


class VisitCheckOut(BaseModel):
    """Sales keluar: tutup kunjungan + hasil."""
    lat: Optional[float] = None
    lon: Optional[float] = None
    accuracy: Optional[float] = None
    notes: str = ""
    outcome: str = ""          # enum domain `visit_outcome`; kosong (antrean HP lama) = other
    linked_so_id: str = ""     # id ATAU nomor pesanan pelanggan yang dikunjungi (hanya untuk hasil "order")
    links: Optional[List[VisitLink]] = Field(None, max_length=50)     # None = server menautkan sendiri; [] = sengaja kosong
    follow_up_date: str = ""   # YYYY-MM-DD; kosong = tanpa tindak lanjut
    follow_up_note: str = Field("", max_length=500)
    done_follow_ups: List[str] = Field(default_factory=list, max_length=50)   # tindak lanjut lama yang dibereskan
