"""G4-A — kiriman yang ditugaskan kepada seorang sopir, untuk PT mana pun.

Satu truk boleh membawa barang beberapa PT, sedangkan akun sopir biasanya ditugaskan di satu PT. Yang membukakan kiriman PT
lain adalah PENUGASANNYA pada kiriman itu (dipilih petugas logistik), bukan PT atau gedung akunnya. Hanya kiriman itu dan
surat jalan yang dibawanya; kiriman PT lain milik sopir lain tetap tertutup. Izin aksinya tetap diperiksa pintunya.

  ditugaskan(...)   dipakai pagar satu dokumen (`entity_scope.pastikan_akses`, `location_scope.assert_delivery`)
  tambah_milik(...) dipakai daftar pengiriman
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from db import db

KIRIMAN, SURAT_JALAN = "logistics_deliveries", "shipments"


async def ditugaskan(user: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> bool:
    saya = (user or {}).get("id") or ""
    if not saya or not doc:
        return False
    if koleksi == KIRIMAN:
        return doc.get("driver_user_id") == saya
    if koleksi == SURAT_JALAN and doc.get("id"):
        return bool(await db[KIRIMAN].find_one({"driver_user_id": saya, "shipment_ids": doc["id"], "status": {"$ne": "cancelled"}}, {"_id": 1}))
    return False


def tambah_milik(saring: Dict[str, Any], user: Dict[str, Any], entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Saringan daftar pengiriman + yang ditugaskan kepadanya. Saringan PT yang dipilih di layar tetap berlaku."""
    milik = {"driver_user_id": user.get("id") or "__none__"}
    if entity_id and entity_id != "all":
        milik["entity_id"] = entity_id
    return {"$or": [saring, milik]}
