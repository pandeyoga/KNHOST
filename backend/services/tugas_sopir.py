"""G4-A — kiriman yang ditugaskan kepada seorang sopir, untuk PT mana pun.

Satu truk boleh membawa barang beberapa PT, sedangkan akun sopir biasanya ditugaskan di satu PT. Yang membukakan kiriman PT
lain adalah PENUGASANNYA pada kiriman itu (dipilih petugas logistik), bukan PT atau gedung akunnya. Hanya kiriman itu dan
surat jalan yang dibawanya. Izin aksinya tetap diperiksa pintunya.

Akun yang kategori kerjanya sopir dan cakupan datanya "milik sendiri" HANYA membaca kiriman yang ditugaskan kepadanya,
termasuk di PT-nya sendiri: daftar, rincian, manifes, foto, riwayat, ringkasan, dan dasbor. Pengawas armada yang perlu
melihat semuanya memakai cakupan data "tim" atau "semua" (Peran & Hak Akses).

  hanya_tugasnya(...) benar untuk akun seperti itu
  ditugaskan(...)     dipakai pagar satu dokumen (`entity_scope.pastikan_akses`, `location_scope.assert_delivery`)
  saring_milik(...)   dipakai daftar, riwayat, dan angka pengiriman
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from db import db
from role_registry import category_of
from services.data_scope import scope_of

KIRIMAN, SURAT_JALAN = "logistics_deliveries", "shipments"


def hanya_tugasnya(user: Optional[Dict[str, Any]]) -> bool:
    return scope_of(user) == "milik_sendiri" and category_of((user or {}).get("role")) == "sopir"


async def ditugaskan(user: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> bool:
    saya = (user or {}).get("id") or ""
    if not saya or not doc:
        return False
    if koleksi == KIRIMAN:
        return doc.get("driver_user_id") == saya
    if koleksi == SURAT_JALAN and doc.get("id"):
        return bool(await db[KIRIMAN].find_one({"driver_user_id": saya, "shipment_ids": doc["id"], "status": {"$ne": "cancelled"}}, {"_id": 1}))
    return False


def saring_milik(saring: Dict[str, Any], user: Dict[str, Any], entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Saringan pengiriman untuk pembaca ini: sopir = tugasnya saja, akun lain = `saring` + yang ditugaskan kepadanya.
    Saringan PT yang dipilih di layar tetap berlaku."""
    milik = {"driver_user_id": user.get("id") or "__none__"}
    if entity_id and entity_id != "all":
        milik["entity_id"] = entity_id
    return milik if hanya_tugasnya(user) else {"$or": [saring, milik]}
