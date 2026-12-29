"""`scripts/siapkan_coba_alur_kirim.py`: hanya berjalan di data contoh, menampilkan dulu, menulis lewat alamat layarnya, aman diulang, dan bisa dikembalikan."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from core_utils import now_iso
from tests_mem.pembantu_kirim import uid

pytestmark = pytest.mark.anyio
SKRIP = Path(__file__).resolve().parents[2] / "scripts" / "siapkan_coba_alur_kirim.py"
LOKAL, CONTOH = "http://localhost:8001", {"KN_DEMO_DATA": "true"}


@pytest.fixture(scope="module")
def sk():
    spec = importlib.util.spec_from_file_location("siapkan_coba_alur_kirim", SKRIP)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
async def dunia(db, sk, klien, kepala_admin):
    """Potongan data contoh: gudang Rancamalang dan Soreang, akun panduannya bertanda, dan roll barang contohnya belum bertag."""
    rcm, srg = uid("site"), uid("site")
    await db.warehouse_sites.insert_many([{"id": rcm, "name": "Rancamalang", "is_active": True}, {"id": srg, "name": "Soreang", "is_active": True}])
    for awalan, nama in sk.PT.items():      # PT ketiga beridentitas acak di tiap pemulihan data contoh
        if not await db.business_entities.find_one({"doc_prefix": awalan}):
            await db.business_entities.insert_one({"id": uid("ent"), "doc_prefix": awalan, "legal_name": nama, "short_name": nama, "status": "active", "created_at": now_iso()})
    pt = await sk.muat_pt(db)
    gudang = {}
    for kode, situs in (("RCM-WOVEN", rcm), ("RCM-KNITTING", rcm), ("RCM-TRANSIT", rcm), ("SRG-01", srg)):
        gudang[kode] = uid("wh")
        await db.warehouses.insert_one({"id": gudang[kode], "code": kode, "name": kode, "city": "Bandung", "site_id": situs, "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [], "active": True,
                                        "gate_config": {"has_gate": True, "physical_gate": True, "confirm_mode": "gate", "pairs": []} if kode == "SRG-01" else {}, "created_at": now_iso()})
    for a in sk.AKUN_PANDUAN:
        await db.users.update_one({"email": a + sk.DOMAIN}, {"$set": {"demo_batch": sk.BATCH, "email": a + sk.DOMAIN, "name": a, "role": "sales", "status": "active"}, "$setOnInsert": {"id": uid("user")}}, upsert=True)
    for nama, milik, kode in sk.BARANG:
        p = uid("prd")
        await db.products.insert_one({"id": p, "sku": p, "name": nama.strip() + " A", "base_unit": "yard", "status": "active"})
        await db.inventory_rolls.insert_many([{"id": uid("roll"), "roll_no": f"R-{p[-5:]}-{n}", "product_id": p, "warehouse_id": gudang[kode], "owner_entity_id": pt[milik], "status": "available", "length_remaining": 50.0,
                                               "length_initial": 50.0, "unit": "yard", "grade": "A", "active_movement": None, "created_at": now_iso()} for n in (1, 2)])
    admin = await db.users.find_one({"role": "admin", "status": "active"}, {"_id": 0})
    token = kepala_admin["Authorization"].split()[1]
    await db.users.update_one({"id": admin["id"]}, {"$addToSet": {"allowed_entity_ids": {"$each": list(pt.values())}}})
    u = sk.Admin(klien, token, admin)
    u.pt = pt
    return {"gudang": gudang, "u": u, "klien": klien}


async def test_menolak_yang_bukan_data_contoh(sk, db, dunia):
    assert await sk.sebab_ditolak(db, CONTOH, LOKAL) == []
    assert "KN_DEMO_DATA" in (await sk.sebab_ditolak(db, {}, LOKAL))[0]
    assert "bukan komputer ini" in (await sk.sebab_ditolak(db, CONTOH, "https://erp.contoh.id"))[0]
    await db.users.update_one({"email": "whadmin" + sk.DOMAIN}, {"$unset": {"demo_batch": ""}})
    x = await sk.sebab_ditolak(db, CONTOH, LOKAL)
    await db.users.update_one({"email": "whadmin" + sk.DOMAIN}, {"$set": {"demo_batch": sk.BATCH}})
    assert len(x) == 1 and "whadmin" in x[0]


async def test_tampil_dulu_lalu_siap_diulang_dan_dikembalikan(sk, db, dunia, tmp_path):
    u, g, berkas, baris = dunia["u"], dunia["gudang"], tmp_path / "c.json", []
    akun = {"email": {"$in": [a[0] + sk.DOMAIN for a in sk.AKUN]}}
    c = await sk.baca_catatan(db, berkas)
    n, gagal = await sk.kerjakan(await sk.rencana_siap(u, db, c), False, baris.append)
    assert n and not gagal and await db.users.count_documents(akun) == 0 and await db.rfid_tags.count_documents({}) == 0, "tanpa --jalankan tidak ada yang ditulis"
    assert not any(sk.DEMO_PASSWORD in b for b in baris), "sandinya tidak pernah dicetak"

    n, gagal = await sk.kerjakan(await sk.rencana_siap(u, db, c), True, baris.append)
    sk.simpan_catatan(berkas, c)
    assert n and not gagal, "\n".join(b for b in baris if "GAGAL" in b)
    per = {x["email"].split("@")[0]: x async for x in db.users.find(akun, {"_id": 0})}
    assert per["staf.woven"]["role"] == "warehouse" and per["staf.woven"]["location_warehouse_ids"] == [g["RCM-WOVEN"]] and per["sopir.coba"]["role"] == "driver"
    assert all(sorted(x["allowed_entity_ids"]) == sorted(u.pt.values()) for x in per.values()) and await sk.pastikan_bisa_masuk(dunia["klien"], u, db) == []
    from services import jalur_kirim
    from services.config_resolver import value_of
    assert all([await value_of(sk.SIMULASI, {"entity_id": i}) for i in u.pt.values()]) and (await jalur_kirim.semua())[g["SRG-01"]]["lewat_gerbang"]
    alat = await db.rfid_devices.find_one({"warehouse_id": g["SRG-01"], "direction": "out"})
    assert alat["test_device"] and alat["status"] == "online" and await db.ekspedisi.count_documents({"aktif": True}) == 1
    assert await db.rfid_tags.count_documents({"status": "active"}) == 8 and len(c["tag"]) == 8

    c = await sk.baca_catatan(db, berkas)
    assert (await sk.kerjakan(await sk.rencana_siap(u, db, c), True, baris.append)) == (0, []), "diulang: tidak ada yang berubah"

    dipakai = await db.rfid_tags.find_one({"id": c["tag"][0]})
    await db.inventory_rolls.update_one({"id": dipakai["roll_id"]}, {"$set": {"status": "in_transit_sales"}})      # sudah dikirim selagi mencoba
    n, gagal = await sk.kerjakan(await sk.rencana_beres(u, db, c), True, baris.append)
    assert n and not gagal, "\n".join(b for b in baris if "GAGAL" in b)
    assert await db.users.count_documents({**akun, "status": "active"}) == 0 and not await value_of(sk.SIMULASI, {"entity_id": u.pt[sk.KSC]})
    alat = await db.rfid_devices.find_one({"id": alat["id"]})
    assert not alat["test_device"] and alat["status"] == "offline" and not (await jalur_kirim.semua())[g["SRG-01"]]["lewat_gerbang"] and await db.ekspedisi.count_documents({"aktif": True}) == 0
    assert [t["id"] async for t in db.rfid_tags.find({"status": "active"})] == [dipakai["id"]], "tag roll yang sudah dipakai tetap"

    n, gagal = await sk.kerjakan(await sk.rencana_siap(u, db, c), True, baris.append)
    assert n and not gagal and await db.users.count_documents({**akun, "status": "active"}) == 4, "bisa disiapkan lagi, akunnya diaktifkan"


async def test_catatan_basis_data_lain_tidak_dipakai(sk, db, tmp_path):
    berkas = tmp_path / "c.json"
    sk.simpan_catatan(berkas, {"tanda": "lain", "sebelum": {"simulasi": True}, "tag": ["x"]})
    assert (await sk.baca_catatan(db, berkas))["tag"] == []
