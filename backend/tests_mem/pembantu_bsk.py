"""Pembantu fixture topik BS kiloan (BSK). Fungsi biasa, bukan fixture; dipakai bersama tugas BSK berikutnya
(jangan disalin ke berkas uji). Semua fungsi menulis langsung ke `db` aplikasi uji yang sedang aktif.
"""
import uuid
from typing import Any, Dict

from core_utils import now_iso

#: Tanggal "hari ini" uji BSK — disuntik ke fungsi yang membaca tanggal (`hari_ini`), tidak bergantung jam sungguhan.
HARI = "2026-12-15"
PERIODE = HARI[:7]


def uid(awalan: str) -> str:
    return f"{awalan}_bsk_{uuid.uuid4().hex[:8]}"


async def gudang(db, ent: str) -> str:
    """Gudang uji satu per PT (dibuat sekali, dipakai ulang)."""
    wid = f"wh_bsk_{ent}"
    if not await db.warehouses.find_one({"id": wid}):
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang Uji BSK {ent}", "entity_id": ent,
                                        "is_active": True, "created_at": now_iso()})
    return wid


async def produk(db, nama: str, base_unit: str = "yard", grade: str = "A", bs_kiloan: bool = False) -> str:
    """Produk uji; `bs_kiloan=True` → jenis BS kiloan (spec §6.3: satuan kg, grade BS, tahap sisa)."""
    pid = uid("prd")
    doc: Dict[str, Any] = {"id": pid, "name": nama, "sku": f"SKU-{pid}", "base_unit": base_unit, "grade": grade,
                           "harga_pokok": 0, "price": 0, "is_active": True, "created_at": now_iso()}
    if bs_kiloan:
        doc.update({"bs_kiloan": True, "stage": "remnant", "lifecycle": "produksi", "category": "BS Kiloan"})
    await db.products.insert_one(doc)
    return pid


async def roll(db, ent: str, grade: str = "A", length: float = 100.0, unit_cost: Any = 20_000.0,
               status: str = "available", unit: str = "yard", product_id: str = "", **lain: Any) -> Dict[str, Any]:
    """Roll uji milik PT `ent` (sisa = panjang awal, `base_unit_cost` = `unit_cost` kecuali diberi lewat `lain`)."""
    rid = uid("roll")
    pid = product_id or await produk(db, f"Kain Uji BSK {rid[-4:]}", unit, grade)
    doc: Dict[str, Any] = {
        "id": rid, "roll_no": f"BSK-{rid[-8:].upper()}", "product_id": pid, "warehouse_id": await gudang(db, ent),
        "owner_entity_id": ent, "entity_id": ent, "unit": unit, "status": status, "length": length,
        "length_initial": length, "length_remaining": length, "unit_cost": unit_cost, "base_unit_cost": unit_cost,
        "grade": grade, "lot": f"LOT-{rid[-6:]}", "created_at": now_iso()}
    doc.update(lain)
    await db.inventory_rolls.insert_one(dict(doc))
    return doc
