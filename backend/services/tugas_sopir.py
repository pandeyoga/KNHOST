"""G4-A — kiriman yang ditugaskan kepada seorang sopir, untuk PT mana pun.

Satu truk boleh membawa barang beberapa PT, sedangkan akun sopir biasanya ditugaskan di satu PT. Yang membukakan kiriman PT
lain adalah PENUGASANNYA pada kiriman itu (dipilih petugas logistik), bukan PT atau gedung akunnya. Hanya kiriman itu dan
surat jalan yang dibawanya. Izin aksinya tetap diperiksa pintunya.

Akun yang mengantar tetapi tidak mengatur pengiriman dan tidak melihat pesanan (`pengantar`) membaca pengiriman dan perjalanan
seluas PT-nya (keputusan pemilik 2 Sep 2026), tanpa nilai uangnya. Pengaturan `logistik.sopir_hanya_tugasnya` (bawaan mati)
mempersempitnya ke yang ditugaskan kepadanya saja bila cakupan datanya "milik sendiri": daftar, rincian, manifes, foto, riwayat,
ringkasan, dasbor, perjalanan, dan cetakannya. Ukurannya izin dan cakupan data, bukan nama peran. MENULIS selalu hanya pada
kiriman yang ditugaskan kepadanya, di kedua keadaan (`routers/logistics.py:_guard_driver_write`).

  pengantar(...)      benar untuk akun seperti itu
  hanya_tugasnya(...) pengantar yang sedang dipersempit
  ditugaskan(...)     dipakai pagar satu dokumen (`entity_scope.pastikan_akses`, `location_scope.assert_delivery`)
  saring_milik(...)   dipakai daftar, riwayat, dan angka pengiriman
  tanpa_biaya(...)    pengiriman yang dikirim ke layarnya
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db
from services.data_scope import own_scoped, scope_of

KIRIMAN, SURAT_JALAN = "logistics_deliveries", "shipments"
KUNCI = "logistik.sopir_hanya_tugasnya"


async def pengantar(user: Optional[Dict[str, Any]]) -> bool:
    if not user or not own_scoped(user):
        return False
    from dependencies import has_permission
    return (await has_permission(user, "logistics", "update") and not await has_permission(user, "logistics", "manage")
            and not await has_permission(user, "order", "view"))      # punya pesanan sendiri = sales, lingkupnya pesanan itu


async def hanya_tugasnya(user: Optional[Dict[str, Any]]) -> bool:
    if not user or scope_of(user) != "milik_sendiri" or not await pengantar(user):
        return False
    from services.config_resolver import value_of
    return bool(await value_of(KUNCI))


async def ditugaskan(user: Optional[Dict[str, Any]], koleksi: str, doc: Optional[Dict[str, Any]]) -> bool:
    saya = (user or {}).get("id") or ""
    if not saya or not doc:
        return False
    if koleksi == KIRIMAN:
        return doc.get("driver_user_id") == saya
    if koleksi == SURAT_JALAN and doc.get("id"):
        return bool(await db[KIRIMAN].find_one({"driver_user_id": saya, "shipment_ids": doc["id"], "status": {"$ne": "cancelled"}}, {"_id": 1}))
    return False


async def saring_milik(saring: Dict[str, Any], user: Dict[str, Any], entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Saringan pengiriman untuk pembaca ini: `saring` + yang ditugaskan kepadanya, atau tugasnya saja bila dipersempit.
    Saringan PT yang dipilih di layar tetap berlaku."""
    milik = {"driver_user_id": user.get("id") or "__none__"}
    if entity_id and entity_id != "all":
        milik["entity_id"] = entity_id
    return milik if await hanya_tugasnya(user) else {"$or": [saring, milik]}


async def tanpa_biaya(rows: List[Dict[str, Any]], user: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Pengiriman untuk pengantar tidak menyebut biaya ekspedisinya, sama dengan catatan ongkir yang tertutup baginya."""
    return [{k: v for k, v in r.items() if k != "shipping_cost"} for r in rows] if await pengantar(user) else rows
