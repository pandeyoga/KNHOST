"""PP-03 — barang sudah siap dikirim, tetapi orang gudangnya tidak berwenang menyusun perjalanan: bagian logistik dikabari otomatis.

Dipanggil layar saat tombol Kirim dibuka tanpa wewenang itu. Kabarnya untuk orang yang berwenang menyusun perjalanan (`logistics.manage`),
bukan untuk peran tertentu. Sekali per isi: dikirim lagi hanya bila roll yang siap bertambah. Yang sudah terkirim tersimpan di pesanannya
(`siap_dikabari.<gudang>.<kiriman>`), jadi orang gudang melihat bahwa kabarnya sudah sampai, juga dari HP lain."""
from __future__ import annotations

from typing import Any, Dict, Optional

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk

IZIN = ("logistics", "manage")


def terkirim(order: Optional[Dict[str, Any]], warehouse_id: Optional[str], rencana_id: str) -> Optional[Dict[str, Any]]:
    """Kabar terakhir untuk kiriman ini di gudang ini: `{pada, oleh, roll, penerima}`."""
    return (((order or {}).get("siap_dikabari") or {}).get(warehouse_id or "") or {}).get(rencana_id or "")


async def kabari(order_id: str, warehouse_id: str, rencana_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """→ kabar yang tercatat. 409 bila kirimannya ternyata sudah punya truk atau belum ada roll yang diambil."""
    from services import daftar_muat as dm
    from services import notification_service as notif
    from services.loading_check_service import BELUM_DIAMBIL, roll_siap
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    r = rk.satu(order, rencana_id) if order else None
    if not r:
        raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
    if not dm.perlu_truk(r) or any(not t["terbit"] for t in await dm.truk(order, r["id"], warehouse_id)):
        raise rk.galat("TRUK_SUDAH_ADA", "Kiriman ini sudah punya truk. Muat ulang lalu kirim.", 409)
    rolls = await roll_siap(order_id, warehouse_id, r["id"], so=order)
    if not rolls:
        raise rk.galat("BELUM_DIAMBIL", BELUM_DIAMBIL, 409)
    lama = terkirim(order, warehouse_id, r["id"])
    if lama and lama["roll"] >= len(rolls):
        return lama
    gudang = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "name": 1}) or {}
    kirim = await notif.create_addressed(
        permission=IZIN, exclude_users=(actor.get("id") or "",), entity_id=order.get("entity_id"), warehouse_id=warehouse_id, notif_type="barang_siap_dikirim",
        title=f"{order.get('number', '')} siap dikirim, belum ada truknya",
        body=f"{len(rolls)} roll untuk {order.get('customer_name', '')} sudah diambil di {gudang.get('name', 'gudang')}. Susun perjalanannya di papan Rencana kirim.",
        severity="warning", link="logistics", ref=f"{order_id}:{r['id']}:{warehouse_id}:siap:{len(rolls)}", doc_type="sales_order", doc_id=order_id)
    kabar = {"pada": now_iso(), "oleh": actor.get("name", ""), "roll": len(rolls), "penerima": len(kirim) or (lama or {}).get("penerima", 0)}
    await db.sales_orders.update_one({"id": order_id}, {"$set": {f"siap_dikabari.{warehouse_id}.{r['id']}": kabar}})
    return kabar
