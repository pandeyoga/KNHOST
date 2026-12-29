"""ALUR-KIRIM — dunia uji contoh pemilik: Rancamalang (Gudang Woven, Gudang Knitting, Gedung Transit; dua yang pertama bergerbang) dan Soreang
(satu gudang untuk semua jenis, bergerbang, tanpa Transit). Staf tiap gudang akunnya sendiri. FIXTURE: gudang, akun, barang, roll."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Dict, Iterable, List

from core_utils import now_iso
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, uid

GERBANG = {"has_gate": True, "confirm_mode": "gate", "pairs": []}


@asynccontextmanager
async def pagar_gudang():
    """Pagar gudang dinyalakan selama uji (`wms.location_scope_enforced`), seperti pemasangannya: staf hanya mengerjakan gudang tugasnya."""
    from services import location_scope
    from services.config_resolver import set_value
    await set_value(location_scope.SETTING_KEY, True, scope_type="global", actor="Uji", reason="uji alur kirim")
    location_scope.invalidate()
    yield
    await set_value(location_scope.SETTING_KEY, False, scope_type="global", actor="Uji", reason="uji alur kirim selesai")
    location_scope.invalidate()


async def _gudang(db, situs: str, nama: str, peran: Iterable[str], *, gerbang: bool = False) -> str:
    wid = uid("wh")
    pasangan = []
    if gerbang:
        dev = uid("dev")
        await db.rfid_devices.insert_one({"id": dev, "code": dev, "type": "gate", "direction": "out", "warehouse_id": wid, "enabled": True, "created_at": now_iso()})
        pasangan = [{"name": "Pintu 1", "in_device_id": "", "out_device_id": dev, "layout": "terpisah"}]
    await db.warehouses.insert_one({"id": wid, "name": nama, "code": wid[-6:], "city": "Bandung", "site_id": situs, "roles": list(peran), "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "gate_config": {**GERBANG, "pairs": pasangan} if gerbang else {}, "created_at": now_iso()})
    return wid


async def buat_dunia(db, akun, sesi, kepala_admin) -> Dict[str, Any]:
    d = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    rcm, srg = uid("site"), uid("site")
    await db.warehouse_sites.insert_many([{"id": rcm, "name": "Rancamalang", "city": "Bandung", "is_active": True}, {"id": srg, "name": "Soreang", "city": "Bandung", "is_active": True}])
    d["w"] = {"transit": await _gudang(db, rcm, "Gedung Transit", ["transit"]), "woven": await _gudang(db, rcm, "Gudang Woven", ["storage"], gerbang=True),
              "knitting": await _gudang(db, rcm, "Gudang Knitting", ["storage"], gerbang=True), "soreang": await _gudang(db, srg, "Gudang Soreang", ["storage"], gerbang=True)}
    d["staf"], d["h"] = {}, {}
    for nama, gudang in (("woven", ["woven"]), ("knitting", ["knitting"]), ("transit", ["transit"]), ("soreang", ["soreang"]), ("dua", ["woven", "knitting"])):
        u = await akun("warehouse", entitas=(KSC, KANDA))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [d["w"][g] for g in gudang]}})
        d["staf"][nama], d["h"][nama] = u, await sesi(u)
    return d


async def barang(db, d: Dict[str, Any], nama: str, gudang: str, *, ent: str = KSC, rol: Iterable[float] = (50, 50)) -> str:
    """Satu barang yang semua rollnya ada di satu gudang."""
    return await pk.barang(db, {**d, "wid": d["w"][gudang]}, nama, ent=ent, rol=rol)


async def rolls(db, pid: str) -> List[Dict[str, Any]]:
    return await db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1).to_list(None)


def alamat(d, gudang: str, so: Dict[str, Any], akhir: str = "", rid: str = "-") -> str:
    return f"/api/picking-list/{d['w'][gudang]}/{so['id']}/{rid}{akhir}"


async def buka(klien, d, gudang: str, so, *, siapa: str = "", status: int = 200) -> Dict[str, Any]:
    r = await klien.get(alamat(d, gudang, so), headers=d["h"][siapa or gudang])
    assert r.status_code == status, r.text
    return r.json()


async def ambil(klien, d, gudang: str, so, *, banyak: int = 0) -> List[str]:
    """Staf gudang itu memindai semua (atau `banyak`) roll di picking listnya → id rollnya."""
    p = await buka(klien, d, gudang, so)
    belum = [x for x in p["rolls"] if x["keadaan"] == "belum_diambil"]
    for x in belum[:banyak or None]:
        r = await klien.post(alamat(d, gudang, so, "/pindai"), headers=d["h"][gudang], json={"kode": x["roll_no"]})
        assert r.status_code == 200, r.text
    return [x["roll_id"] for x in belum[:banyak or None]]


async def bawa(klien, d, gudang: str, so, ids: List[str], *, status: int = 200, siapa: str = "") -> Dict[str, Any]:
    r = await klien.post(alamat(d, gudang, so, "/bawa"), headers=d["h"][siapa or gudang], json={"roll_ids": ids})
    assert r.status_code == status, r.text
    return r.json().get("bawaan") if status == 200 else r.json()["detail"]


async def tiba(klien, d, b, *, status: int = 200, siapa: str = "transit", **isi) -> Dict[str, Any]:
    r = await klien.post(f"/api/bawaan/{b['id']}/tiba", headers=d["h"][siapa], json=isi or {"jumlah": b["roll"]["di_jalan"]})
    assert r.status_code == status, r.text
    return r.json() if status == 200 else r.json()["detail"]


async def ke_transit(klien, d, gudang: str, so) -> List[str]:
    ids = await ambil(klien, d, gudang, so)
    await tiba(klien, d, await bawa(klien, d, gudang, so, ids))
    return ids


async def siap(klien, d, so, *, h=None) -> List[Dict[str, Any]]:
    r = await klien.get("/api/logistics/siap-dimuat", headers=h or d["h_log"])
    assert r.status_code == 200, r.text
    return [{**k, "tempat": t} for t in r.json()["tempat"] for k in t["kiriman"] if k["order_id"] == so["id"]]


async def gerbang(db, d, gudang: str, roll_id: str, arah: str = "out") -> str:
    """Putusan gerbang gudang itu untuk satu roll, lewat evaluator yang sudah ada: warna, atau kode merahnya."""
    from services import gate_evaluator as ge
    r = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    v = await ge.evaluate(arah, d["w"][gudang], r)
    warna = v.get("verdict") or v.get("color") or v.get("result")
    return "hijau" if warna == "green" else v.get("code") or v.get("reason_code") or str(v)


# ── pengiriman ──────────────────────────────────────────────────────────────────────────────────────────────────────
TRUK = {"mode": "own_fleet", "vehicle_plate": "D 8800 AK", "driver_name": "Pak Udin", "alasan": "Ikut jadwal truk"}
FOTO = {"id": "f1", "kind": "load", "filename": "muat.jpg", "at": "2026-01-01", "by": "uji", "path": "x"}


def muat(k: Dict[str, Any], ids: Any = None) -> Dict[str, Any]:
    """Satu baris Siap dimuat → satu muatan di Buat pengiriman."""
    if k.get("surat_lama"):
        return {"order_id": k["order_id"], "rencana_id": k["rencana_id"], "surat_lama": k["surat_lama"]["shipment_no"]}
    return {"order_id": k["order_id"], "rencana_id": k["rencana_id"], "versi": k["versi"], "roll_ids": ids if ids is not None else [r["roll_id"] for r in k["rolls"]]}


async def buat_pengiriman(klien, d, muatan: List[Dict[str, Any]], *, tempat: str = "transit", pid: str = "", status: int = 200, foto: bool = True, db=None, **isi) -> Dict[str, Any]:
    from tests_mem.pembantu_kirim import hari
    r = await getattr(klien, "put" if pid else "post")("/api/logistics/perjalanan" + (f"/{pid}" if pid else ""), headers=d["h_log"], json={
        "warehouse_id": d["w"][tempat], "tanggal": hari(0), **TRUK, **isi, "muatan": muatan})
    assert r.status_code == status, r.text
    if status != 200:
        return r.json()["detail"]
    if foto and db is not None:
        await db.perjalanan_kirim.update_one({"id": r.json()["id"]}, {"$set": {"photos": [FOTO]}})
    return r.json()


async def tekan(klien, d, pid: str, *, aksi: str = "berangkat", siapa=None, status: int = 200, **isi) -> Dict[str, Any]:
    r = await klien.post(f"/api/logistics/perjalanan/{pid}/{aksi}", headers=siapa or d["h_log"], json=isi)
    assert r.status_code == status, r.text
    return r.json() if status == 200 else r.json()["detail"]
