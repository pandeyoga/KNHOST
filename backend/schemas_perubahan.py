"""G6-B — isian satu "Permintaan perubahan" pesanan penjualan (`permintaan_perubahan_service`)."""
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from schemas import PersetujuanVersiIn


class PerubahanBaris(BaseModel):
    """Satu baris pesanan yang diubah: jumlah, harga, diskon, hapus, atau ganti dengan barang/warna lain (`replace_with`)."""
    product_id: str
    quantity: Optional[float] = None
    price: Optional[float] = Field(default=None, ge=0)
    discount_percent: Optional[float] = Field(default=None, ge=0, le=100)
    remove: bool = False
    replace_with: str = ""


class PerubahanTambah(BaseModel):
    product_id: str
    quantity: float
    price: Optional[float] = Field(default=None, ge=0)
    discount_percent: Optional[float] = Field(default=None, ge=0, le=100)


class PermintaanPerubahanIn(BaseModel):
    header: Dict[str, Optional[str]] = Field(default_factory=dict)
    lines: List[PerubahanBaris] = Field(default_factory=list, max_length=300)
    add_items: List[PerubahanTambah] = Field(default_factory=list, max_length=100)
    order_discount_percent: Optional[float] = Field(default=None, ge=0, le=100)
    #: roll yang dipegang di kota lain sesudah alamat/cara kirim berubah: dilepas atau tetap dipegang ("" = bawaan)
    other_city_rolls: Literal["", "lepas", "pegang"] = ""
    #: penanda isi pesanan yang dilihat pengusul (`change-context.version`); berbeda dengan isi sekarang = 409
    version: str = Field(default="", max_length=64)
    #: orang TOKO yang setuju versi warnanya diganti atau dicampur (`services/versi_warna.py`)
    versi_approval: Optional[PersetujuanVersiIn] = None
    reason_code: str = ""
    note: str = Field(default="", max_length=1000)
