"""G4-A — SATU pembaca kendaraan untuk dua daftar yang sudah ada.

`fleet_vehicles` (armada kirim, layar Logistik) dan `vehicles` (aset kendaraan, layar Aset & GA) dulu tidak saling melihat,
jadi mobil yang sama didaftarkan dua kali. Datanya TIDAK dipindah; pembacaan disatukan di sini menurut nomor polisi:

  daftar(...)        satu baris per nomor polisi dan PT; terdaftar di dua tempat → satu baris (status dari armada kirim)
  boleh_dipakai(id)  kendaraan yang dipilih untuk perjalanan, dari daftar mana pun: aktif, tidak dirawat, tidak sedang jalan
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from db import db
from services import fleet_service as fleet

ASET = "vehicles"


def kunci_plat(teks: Any) -> str:
    """"B 1234 xy" dan "B1234XY" = mobil yang sama."""
    return re.sub(r"[^A-Z0-9]", "", str(teks or "").upper())


async def _di_jalan(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """{id kendaraan: pengiriman yang sedang jalan} untuk kendaraan aset (statusnya tidak disimpan di masternya)."""
    return {d["vehicle_id"]: d async for d in db.logistics_deliveries.find(
        {"vehicle_id": {"$in": ids}, "status": "in_transit"}, {"_id": 0, "vehicle_id": 1, "number": 1, "perjalanan_id": 1, "id": 1})}


def _aset(v: Dict[str, Any], jalan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    status = "maintenance" if v.get("active") is False else "on_trip" if jalan else "available"
    return {"id": v["id"], "sumber": "aset", "entity_id": v.get("entity_id", ""), "plate": v.get("no_polisi", ""),
            "name": v.get("nama", ""), "type": v.get("jenis", ""), "type_label": str(v.get("jenis") or "").capitalize() or "Lainnya",
            "status": status, "status_label": "Tidak aktif" if v.get("active") is False else fleet.VEHICLE_STATUSES[status],
            "default_driver_user_id": "", "capacity_note": "", "current_delivery_id": (jalan or {}).get("id", "")}


async def daftar(saring_armada: Dict[str, Any], saring_aset: Dict[str, Any], *, hanya_aktif: bool = False) -> List[Dict[str, Any]]:
    armada = await fleet.list_vehicles(saring_armada, limit=1000)
    aset = await db[ASET].find(saring_aset, {"_id": 0}).sort("no_polisi", 1).to_list(1000)
    per: Dict[tuple, Dict[str, Any]] = {}
    for v in armada:
        per[(v.get("entity_id"), kunci_plat(v.get("plate")))] = {**v, "sumber": "armada"}
    jalan = await _di_jalan([a["id"] for a in aset])
    for a in aset:
        k = (a.get("entity_id"), kunci_plat(a.get("no_polisi")))
        if k in per:
            per[k].update({"sumber": "dua", "aset_id": a["id"], "name": per[k].get("name") or a.get("nama", "")})
        else:
            per[k] = _aset(a, jalan.get(a["id"]))
    out = [v for v in per.values() if not hanya_aktif or v["status"] != "maintenance"]
    return sorted(out, key=lambda v: (kunci_plat(v["plate"]), v.get("entity_id") or ""))


async def boleh_dipakai(vehicle_id: str, perjalanan_id: str = "", entity_id: str = "") -> Dict[str, Any]:
    """Kendaraan siap dipakai (kesalahan → ValueError berkalimat). `entity_id` kosong = tidak dibatasi PT: satu truk boleh
    membawa barang beberapa PT."""
    a = await db[ASET].find_one({"id": vehicle_id}, {"_id": 0}) if not await db[fleet.COLL].find_one({"id": vehicle_id}, {"_id": 1}) else None
    if not a:
        return await fleet.assert_assignable(vehicle_id, entity_id, perjalanan_id)
    if entity_id and a.get("entity_id") != entity_id:
        raise ValueError("Kendaraan milik badan usaha lain.")
    if a.get("active") is False:
        raise ValueError(f"Kendaraan {a.get('no_polisi')} sudah tidak aktif. Pilih kendaraan lain.")
    jalan = (await _di_jalan([vehicle_id])).get(vehicle_id)
    if jalan and not (perjalanan_id and jalan.get("perjalanan_id") == perjalanan_id):
        raise ValueError(f"Kendaraan {a.get('no_polisi')} sedang dalam perjalanan ({jalan['number']}). Pilih kendaraan lain.")
    return _aset(a, None)
