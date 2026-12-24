"""Pagar dokumen untuk Kotak Kerja (G8-B): bolehkah ORANG INI membuka dokumen ini?

Obrolan, tugas bertaut dokumen, dan orang yang disebut di dalamnya mengikuti pagar dokumennya: izin lihat, PT penugasan, lalu
pemilik (`owner_scope.milik_jejak`). Pintu permintaan memakai `routers.documents.pagar_linimasa` (aturan yang sama, untuk
pengguna yang sedang masuk); berkas ini menjawab untuk akun LAIN (penerima tugas, yang disebut).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import doc_status_registry as kamus
from db import db

#: Jenis di luar Jejak Dokumen memakai izin modulnya; selain itu `document.view`.
IZIN_JENIS: Dict[str, Tuple[str, str]] = {
    "logistics_delivery": ("logistics", "view"), "visit_plan": ("customer", "view"), "visit": ("customer", "view"),
    "lead": ("customer", "view")}
#: Bukan jenis dokumen berstatus, tetapi tugas menagih bertaut ke tokonya.
PELANGGAN = "customer"


def izin(jenis: str) -> Tuple[str, str]:
    return ("customer", "view") if jenis == PELANGGAN else IZIN_JENIS.get(jenis) or ("document", "view")


def koleksi(jenis: str) -> str:
    if jenis == PELANGGAN:
        return "customers"
    if jenis in kamus.JENIS:
        return kamus.JENIS[jenis]["koleksi"]
    from services.doc_refs_service import DOC_TYPES
    return (DOC_TYPES.get(jenis) or {}).get("collection") or ""


def nomor(jenis: str, dok: Dict[str, Any]) -> str:
    if jenis in kamus.JENIS:
        return kamus.nomor(jenis, dok)
    return str(dok.get("number") or dok.get("name") or dok.get("id") or "")


async def muat(jenis: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Dokumennya, atau `None` bila jenisnya tidak dikenal / dokumennya tidak ada."""
    coll = koleksi(jenis)
    if not coll or not doc_id:
        return None
    saring = kamus.JENIS[jenis]["saring"] if jenis in kamus.JENIS else {}
    return await db[coll].find_one({"id": doc_id, **saring}, {"_id": 0})


async def boleh_lihat(orang: Dict[str, Any], jenis: str, dok: Optional[Dict[str, Any]]) -> bool:
    from dependencies import has_permission
    from entity_scope import allowed_entities_for
    from services import owner_scope
    from services.data_scope import own_scoped, owner_ids
    if not dok or not await has_permission(orang, *izin(jenis)):
        return False
    pt = {e for e in (dok.get("entity_id"), dok.get("owner_entity_id"), dok.get("source_entity_id"),
                      dok.get("dest_entity_id")) if e}
    if pt and not pt & set(await allowed_entities_for(orang) or []):
        return False
    if jenis in IZIN_JENIS:
        return not own_scoped(orang) or kamus.pemegang(jenis, dok)["pic_id"] in (await owner_ids(orang) or [])
    return await owner_scope.milik_jejak(orang, koleksi(jenis), dok)
