"""G4-A — SATU pembaca kendaraan untuk dua daftar yang sudah ada.

`fleet_vehicles` (armada kirim, layar Logistik) dan `vehicles` (aset kendaraan, layar Aset & GA) dulu tidak saling melihat,
jadi mobil yang sama didaftarkan dua kali. Datanya TIDAK dipindah; pembacaan disatukan di sini menurut nomor polisi:

  daftar(...)        satu baris per nomor polisi dan PT; terdaftar di dua tempat → satu baris (status dari armada kirim)
  boleh_dipakai(id)  kendaraan yang dipilih untuk perjalanan, dari daftar mana pun: aktif, tidak dirawat, tidak bertabrakan

P1-B (G-5) — kendaraan dan sopir memakai SATU aturan "sedang di jalan" (`di_jalan` + `pastikan_kosong`): yang sedang jalan boleh
direncanakan untuk tanggal sesudah ia pulang; tanggal yang sama, atau belum bertanggal, ditolak; berangkat selalu menunggu ia pulang.
"""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from functools import wraps
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional

from db import db
from services import fleet_service as fleet
from services.book_date import tanggal_buku

ASET = "vehicles"
BEBAS = "9999-12-31"      # tanggal yang tidak mungkin bertabrakan: jalannya tidak dinilai, sisanya (aktif, dirawat) tetap


def kunci_plat(teks: Any) -> str:
    """"B 1234 xy" dan "B1234XY" = mobil yang sama."""
    return re.sub(r"[^A-Z0-9]", "", str(teks or "").upper())


async def di_jalan(kolom: str, ids: Iterable[str], *, kecuali: str = "", perjalanan_id: str = "") -> Dict[str, Dict[str, Any]]:
    """{id: yang sedang membawanya, `sampai` tanggal berapa} untuk kendaraan (`vehicle_id`) atau sopir (`driver_user_id`), PT mana pun.
    `kecuali` = pengiriman ini sendiri; `perjalanan_id` = kiriman lain di truk yang sama bukan halangan. Truk yang hanya menjemput
    retur tidak punya pengiriman, jadi perjalanannya ikut dibaca."""
    ids, hari, out = [i for i in ids if i], tanggal_buku(), {}
    if not ids:
        return out

    def catat(d: Dict[str, Any], sampai: Any, pengiriman: str) -> None:
        x = out.setdefault(d[kolom], {"number": d.get("number", ""), "id": pengiriman, "entity_ids": [], "sampai": hari})
        x["sampai"] = max(x["sampai"], str(sampai or "")[:10])
        x["entity_ids"] += d.get("entity_ids") or [d.get("entity_id", "")]
    isi = {"_id": 0, "id": 1, "number": 1, kolom: 1, "entity_id": 1}
    async for d in db.logistics_deliveries.find({kolom: {"$in": ids}, "status": "in_transit", "id": {"$ne": kecuali},
                                                 **({"perjalanan_id": {"$ne": perjalanan_id}} if perjalanan_id else {})}, {**isi, "eta": 1}):
        catat(d, d.get("eta"), d["id"])
    async for p in db.perjalanan_kirim.find({kolom: {"$in": ids}, "status": "berangkat", "jemput.status": "rencana",
                                             "id": {"$ne": perjalanan_id}}, {**isi, "tanggal": 1, "entity_ids": 1}):
        catat(p, p.get("tanggal"), "")
    return out


@asynccontextmanager
async def pegang_armada(vehicle_id: Any = "", driver_user_id: Any = ""):
    """Dipegang dari "masih di jalan atau tidak" sampai pemakaiannya tertulis: dua orang yang menekan bersamaan dinilai bergantian, jadi
    satu kendaraan atau satu sopir tidak berangkat dua kali. Kuncinya kedaluwarsa sendiri bila prosesnya mati."""
    from services.kunci_pesanan import kunci_pesanan
    ids = [f"{jenis}:{x}" for jenis, x in (("kendaraan", vehicle_id), ("sopir", driver_user_id)) if x]
    async with kunci_pesanan(ids, "memberangkatkan kiriman lain", sebutan="Kendaraan atau sopir ini"):
        yield


@asynccontextmanager
async def pegang_truk(warehouse_id: str, tanggal: str, plat: Any):
    """PP-03 — satu truk di satu gudang pada satu hari, dari mencari perjalanannya sampai kirimannya tertulis di sana: dua orang yang menekan
    Kirim bersamaan untuk truk yang sama menghasilkan satu perjalanan."""
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan(f"truk:{warehouse_id}:{tanggal}:{kunci_plat(plat)}", "menyusun perjalanan truk ini", tunggu=45.0, sebutan="Truk ini"):
        yield


def sambil_pegang_armada(simpan: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Untuk pintu yang mengganti armada satu kiriman: `simpan(id, isian, …)` berjalan sambil memegang kendaraan dan sopir di isiannya."""
    @wraps(simpan)
    async def jalan(delivery_id: str, patch: Dict[str, Any], *a: Any, **k: Any) -> Any:
        async with pegang_armada(patch.get("vehicle_id"), patch.get("driver_user_id")):
            return await simpan(delivery_id, patch, *a, **k)
    return jalan


def pastikan_kosong(nama: str, jalan: Optional[Dict[str, Any]], tanggal: Optional[str]) -> None:
    """`nama` = "Kendaraan D 1234 AA" atau "Sopir Asep". `tanggal` = rencana pemakaiannya ("" = belum bertanggal); `None` = sekarang juga."""
    if not jalan or (tanggal and str(tanggal)[:10] > jalan["sampai"]):
        return
    nomor = f" ({jalan['number']})" if jalan.get("number") else ""
    if tanggal is None:
        raise ValueError(f"{nama} masih di jalan{nomor}. Tunggu sampai selesai, atau ganti dulu.")
    from services.pdf_resolvers import fmt_date
    raise ValueError(f"{nama} sedang di jalan{nomor} sampai {fmt_date(jalan['sampai'])}. Pilih tanggal sesudahnya, atau pilih yang lain.")


def _aset(v: Dict[str, Any], jalan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    status = "maintenance" if v.get("active") is False else "on_trip" if jalan else "available"
    return {"id": v["id"], "sumber": "aset", "entity_id": v.get("entity_id", ""), "plate": v.get("no_polisi", ""),
            "name": v.get("nama", ""), "type": v.get("jenis", ""), "type_label": str(v.get("jenis") or "").capitalize() or "Lainnya",
            "status": status, "status_label": "Tidak aktif" if v.get("active") is False else fleet.VEHICLE_STATUSES[status],
            "default_driver_user_id": "", "capacity_note": "", "current_delivery_id": (jalan or {}).get("id", ""),
            "jalan_sampai": (jalan or {}).get("sampai", "")}


async def daftar(saring_armada: Dict[str, Any], saring_aset: Dict[str, Any], *, hanya_aktif: bool = False) -> List[Dict[str, Any]]:
    armada = await fleet.list_vehicles(saring_armada, limit=1000)
    aset = await db[ASET].find(saring_aset, {"_id": 0}).sort("no_polisi", 1).to_list(1000)
    per: Dict[tuple, Dict[str, Any]] = {}
    for v in armada:
        per[(v.get("entity_id"), kunci_plat(v.get("plate")))] = {**v, "sumber": "armada"}
    jalan = await di_jalan("vehicle_id", [v["id"] for v in (*armada, *aset)])
    for v in per.values():
        v["jalan_sampai"] = (jalan.get(v["id"]) or {"sampai": tanggal_buku()})["sampai"] if v["status"] == "on_trip" else ""
    for a in aset:
        k = (a.get("entity_id"), kunci_plat(a.get("no_polisi")))
        if k in per:
            per[k].update({"sumber": "dua", "aset_id": a["id"], "name": per[k].get("name") or a.get("nama", "")})
        else:
            per[k] = _aset(a, jalan.get(a["id"]))
    out = [v for v in per.values() if not hanya_aktif or v["status"] != "maintenance"]
    return sorted(out, key=lambda v: (kunci_plat(v["plate"]), v.get("entity_id") or ""))


async def boleh_dipakai(vehicle_id: str, perjalanan_id: str = "", entity_id: str = "", *, tanggal: Optional[str] = None,
                        kecuali: str = "") -> Dict[str, Any]:
    """Kendaraan siap dipakai (kesalahan → ValueError berkalimat). `entity_id` kosong = tidak dibatasi PT: satu truk boleh
    membawa barang beberapa PT. `tanggal` = rencana pemakaiannya, `None` = berangkat sekarang (`pastikan_kosong`)."""
    jalan = (await di_jalan("vehicle_id", [vehicle_id], kecuali=kecuali, perjalanan_id=perjalanan_id)).get(vehicle_id)
    a = await db[ASET].find_one({"id": vehicle_id}, {"_id": 0}) if not await db[fleet.COLL].find_one({"id": vehicle_id}, {"_id": 1}) else None
    if not a:
        v = await fleet.assert_assignable(vehicle_id, entity_id)
        if not jalan and v.get("status") == "on_trip" and v.get("current_delivery_id") not in {perjalanan_id, kecuali} - {""}:
            jalan = {"number": "", "sampai": tanggal_buku()}      # tertanda jalan tanpa catatan pengiriman (data lama)
        pastikan_kosong(f"Kendaraan {v['plate']}", jalan, tanggal)
        return v
    if entity_id and a.get("entity_id") != entity_id:
        raise ValueError("Kendaraan milik badan usaha lain.")
    if a.get("active") is False:
        raise ValueError(f"Kendaraan {a.get('no_polisi')} sudah tidak aktif. Pilih kendaraan lain.")
    pastikan_kosong(f"Kendaraan {a.get('no_polisi')}", jalan, tanggal)
    return _aset(a, None)
