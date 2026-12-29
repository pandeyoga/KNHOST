"""NOMOR-ROLL-1 (pemilik 29 Des 2026) — nomor roll dimulai lagi dari RL-00001 untuk roll yang belum punya label.

    python -m pytest backend/tests_mem/test_NOMOR_ROLL_1.py -n 0 -q
"""
import pytest

from scripts import nomor_roll_dari_1 as skrip
from services import roll_service

PT = "ent_ksc"


def _roll(no, **x):
    return {"id": f"roll_{no}", "roll_no": no, "status": "available", "owner_entity_id": PT, "length_remaining": 50.0,
            "unit": "yard", "rfid_tag_id": None, "reserved_ref": None, "product_id": "p1", **x}


@pytest.fixture
async def data(db):
    for k in ("inventory_rolls", "rfid_tags", "roll_label_prints", "rfid_print_jobs", "number_sequences", "audit_logs"):
        await db[k].delete_many({})
    await db.migrations.delete_many({"id": skrip.MIGRASI_ID})
    await db.inventory_rolls.insert_many([
        _roll("RL-47203", rfid_tag_id="t1"),            # berlabel → tetap
        _roll("RL-47204"),                              # tag lama sudah dicabut → pernah berlabel → tetap
        _roll("RL-47205"),                              # pernah dicetak (label QR) → tetap
        _roll("RL-47206"),                              # ada di job cetak → tetap
        _roll("RL-47207", status="delivered"),          # sudah keluar → tetap
        _roll("RL-47210"), _roll("RL-47208"), _roll("RL-47209"),      # belum berlabel → diganti, urut nomor lama
        _roll("RL-47211", reserved_ref={"id": "so1"}),  # dicadangkan → tetap
        _roll("RL-47212"), _roll("RL-47212-1"),         # induk yang sudah dipotong & potongannya → tetap
    ])
    await db.rfid_tags.insert_many([{"id": "t1", "epc": "E1", "roll_id": "roll_RL-47203", "status": "active"},
                                    {"id": "t2", "epc": "E2", "roll_id": "roll_RL-47204", "status": "retired"}])
    await db.roll_label_prints.insert_one({"id": "lp1", "roll_id": "roll_RL-47205"})
    await db.rfid_print_jobs.insert_one({"id": "j1", "status": "cancelled", "items": [{"roll_id": "roll_RL-47206"}]})
    await db.number_sequences.insert_many([
        {"entity_id": "_global", "doc_type": "ROLL", "prefix": "RL-", "last_no": 47212},
        {"entity_id": "_global", "doc_type": "ROLL_CHILD:RL-47212", "prefix": "RL-47212", "last_no": 1}])
    return db


async def _nomor(db):
    return {r["id"]: r["roll_no"] async for r in db.inventory_rolls.find({}, {"_id": 0, "id": 1, "roll_no": 1})}


async def test_uji_coba_tidak_menulis(data):
    sebelum = await _nomor(data)
    lap = await skrip.jalankan()
    assert [(p["lama"], p["baru"]) for p in lap["pasangan"]] == [
        ("RL-47208", "RL-00001"), ("RL-47209", "RL-00002"), ("RL-47210", "RL-00003")]
    assert not lap["masalah"] and await _nomor(data) == sebelum
    assert not await data.migrations.find_one({"id": skrip.MIGRASI_ID}) and not await data.audit_logs.count_documents({})


async def test_terapkan_hanya_roll_tanpa_label_lalu_berlanjut(data):
    sebelum = {r["id"]: r async for r in data.inventory_rolls.find({}, {"_id": 0, "updated_at": 0})}
    lap = await skrip.jalankan(terapkan=True)
    assert lap["diubah"] == 3 and not lap["masalah"]
    ganti = {"roll_RL-47208": "RL-00001", "roll_RL-47209": "RL-00002", "roll_RL-47210": "RL-00003"}
    async for r in data.inventory_rolls.find({}, {"_id": 0, "updated_at": 0}):
        assert r == {**sebelum[r["id"]], "roll_no": ganti.get(r["id"], sebelum[r["id"]]["roll_no"])}, r
    a = await data.audit_logs.find_one({"action": "ubah_nomor_roll", "entity_id": "roll_RL-47209"})
    assert a["before"]["roll_no"] == "RL-47209" and a["after"]["roll_no"] == "RL-00002" and a["scope_entity_id"] == PT
    assert await data.audit_logs.count_documents({"action": "ubah_nomor_roll"}) == 3
    assert await roll_service.next_roll_no() == "RL-00004"              # barang masuk berikutnya melanjutkan
    ulang = await skrip.jalankan(terapkan=True)                         # jalan kedua: tidak mengubah apa pun
    assert ulang["mode"] == "sudah_selesai" and ulang["diubah"] == 0
    assert await data.audit_logs.count_documents({"action": "ubah_nomor_roll"}) == 3


async def test_jalan_terhenti_dilanjutkan_dengan_pasangan_sama(data):
    pas = (await skrip.jalankan())["pasangan"]
    await data.migrations.insert_one({"id": skrip.MIGRASI_ID, "pasangan": pas, "selesai": False})
    await data.number_sequences.update_one(skrip.PENGHITUNG, {"$set": {"last_no": 5}})    # 2 roll masuk di sela itu
    await data.inventory_rolls.update_one({"id": pas[0]["id"]}, {"$set": {"roll_no": pas[0]["baru"]}})
    await data.rfid_tags.insert_one({"id": "t9", "epc": "E9", "roll_id": pas[2]["id"], "status": "pending_print"})
    lap = await skrip.jalankan(terapkan=True)
    n = await _nomor(data)
    assert n[pas[0]["id"]] == "RL-00001" and n[pas[1]["id"]] == "RL-00002"
    assert n[pas[2]["id"]] == "RL-47210" and len(lap["masalah"]) == 1  # baru dicetak → nomor di label dipertahankan
    assert (await data.number_sequences.find_one(skrip.PENGHITUNG))["last_no"] == 5
    assert await data.audit_logs.count_documents({"action": "ubah_nomor_roll"}) == 2


async def test_nomor_sudah_dipakai_ditolak(data):
    await data.inventory_rolls.insert_one(_roll("RL-00002", rfid_tag_id="tx"))
    lap = await skrip.jalankan(terapkan=True)
    assert lap["masalah"] == ["nomor RL-00002 sudah dipakai"] and lap["diubah"] == 0
    assert not await data.migrations.find_one({"id": skrip.MIGRASI_ID})


async def test_penghitung_melompati_nomor_label_lama(data):
    await data.number_sequences.update_one(skrip.PENGHITUNG, {"$set": {"last_no": 47202}})
    assert await roll_service.next_roll_no() == "RL-47213"              # 47203..47212 masih dipegang roll lain
    assert await roll_service.next_roll_no() == "RL-47214"
