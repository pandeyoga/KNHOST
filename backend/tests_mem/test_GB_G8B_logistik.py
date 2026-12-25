"""G8-B — tugas dan obrolan kiriman, perjalanan, dan ongkir: dikerjakan di layar logistiknya, dibuka oleh yang bisa membuka dokumennya."""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "tugas.aturan_otomatis"


@pytest.fixture(scope="module")
async def o(db, akun, sesi, peran_sopir):
    d = {}
    for nama, peran, ent in (("sopir", peran_sopir, KANDA), ("sopir2", peran_sopir, KANDA), ("ani", "sales", KSC), ("budi", "sales", KSC),
                             ("admin", "sales_admin", KSC)):
        d[nama] = await akun(peran, entitas=(ent,))
        d[f"h_{nama}"] = await sesi(d[nama], entitas=ent)
    await db.customers.insert_one({"id": "cust_l", "name": "Toko L", "entity_id": KSC, "assigned_sales_id": d["ani"]["id"]})
    await db.sales_orders.insert_one({"id": "so_l", "number": "KSC/SO-L", "status": "confirmed", "entity_id": KSC, "customer_id": "cust_l",
                                      "customer_name": "Toko L", "sales_id": d["ani"]["id"]})
    muatan = [{"id": "m1", "urut": 1, "order_id": "so_l", "order_number": "KSC/SO-L", "rencana_id": "rk", "customer_name": "Toko L", "entity_id": KSC, "barang": []}]
    await db.perjalanan_kirim.insert_one({"id": "pj_l", "number": "JLN-L", "status": "disusun", "entity_ids": [KSC, KANDA], "tanggal": "2026-12-28",
                                          "mode": "own_fleet", "driver_user_id": d["sopir"]["id"], "muatan": muatan, "jemput": [], "photos": []})
    kirim = {"status": "prepared", "entity_id": KSC, "customer_id": "cust_l", "customer_name": "Toko L", "order_id": "so_l", "mode": "own_fleet",
             "driver_user_id": d["sopir"]["id"], "shipment_ids": [], "photos": [], "positions": [], "timeline": []}
    await db.logistics_deliveries.insert_many([{**kirim, "id": "lgs_ikut", "number": "LG-1", "perjalanan_id": "pj_l"}, {**kirim, "id": "lgs_satuan", "number": "LG-2"}])
    await db.biaya_kirim.insert_one({"id": "bk_l", "entity_id": KSC, "status": "dicatat", "sumber": {"jenis": "perjalanan", "id": "pj_l", "number": "JLN-L"},
                                     "amount": 1000, "rincian": [{"order_id": "so_l", "order_number": "KSC/SO-L", "amount": 1000, "ditanggung": "kn"}]})
    return d


async def _lahirkan(db, pemicu: str, did: str) -> list:
    from services import tugas_otomatis as oto
    from services.config_resolver import set_value
    await set_value(KUNCI, [{"pemicu": pemicu, "tugas": "Urus {nomor}", "penerima": oto.PEMEGANG, "izin": "logistics.update", "tenggat_hari": 1,
                             "selesai_bila": "otomatis", "aktif": True}], scope_type="global", actor="Uji", reason="uji G8-B")
    await oto.selaras(pemicu, [did])
    return await db.todo_tasks.find({"doc_ref.id": did, "aturan": pemicu}, {"_id": 0}).to_list(10)


async def test_tugas_perjalanan_di_pt_sopirnya(klien, o, db):
    (t,) = await _lahirkan(db, "status:perjalanan_kirim:disusun", "pj_l")
    assert (t["entity_id"], t["assignee_id"], t["title"]) == (KANDA, o["sopir"]["id"], "Urus JLN-L")
    r = await klien.get(f"/api/todo/tasks/{t['id']}", headers=o["h_sopir"])
    assert r.status_code == 200 and r.json()["doc_ref"]["type"] == "perjalanan_kirim"


async def test_kiriman_yang_ikut_perjalanan_dikerjakan_dari_perjalanannya(o, db):
    p = "status:logistics_delivery:prepared"
    assert [t["kerjakan"] for t in await _lahirkan(db, p, "lgs_ikut")] == [{"type": "perjalanan_kirim", "id": "pj_l"}]
    assert [t["kerjakan"] for t in await _lahirkan(db, p, "lgs_satuan")] == [None], "kiriman satuan dikerjakan di layarnya sendiri"
    await db.logistics_deliveries.update_one({"id": "lgs_ikut"}, {"$set": {"status": "in_transit"}})
    try:   # sesudah berangkat yang dikerjakan adalah serah terima per kiriman
        assert [t["kerjakan"] for t in await _lahirkan(db, "status:logistics_delivery:in_transit", "lgs_ikut")] == [None]
    finally:
        await db.logistics_deliveries.update_one({"id": "lgs_ikut"}, {"$set": {"status": "prepared"}})


@pytest.fixture(params=[False, True], ids=["sopir-seluas-pt", "sopir-hanya-tugasnya"])
async def dibatasi(request, o):
    """G4-A — pilihan "Sopir hanya melihat tugasnya": bawaannya mati (keputusan pemilik 2 Sep 2026)."""
    from services.config_resolver import set_value
    if request.param:
        await set_value("logistik.sopir_hanya_tugasnya", True, scope_type="global", actor="Uji", reason="uji G8-B")
    yield request.param
    if request.param:
        await set_value("logistik.sopir_hanya_tugasnya", False, scope_type="global", actor="Uji", reason="uji selesai")


@pytest.mark.parametrize("jenis,did,terbuka", [("logistics_delivery", "lgs_ikut", {"sopir", "ani", "budi", "admin"}), ("perjalanan_kirim", "pj_l", {"sopir", "ani", "admin"}),
                                               ("biaya_kirim", "bk_l", {"ani", "admin"})])
async def test_obrolan_dan_linimasa_ikut_pintunya(klien, o, jenis, did, terbuka, dibatasi):
    from services.dokumen_kerja import PINTU
    if jenis == "perjalanan_kirim" and not dibatasi:
        terbuka = terbuka | {"sopir2"}      # sopir lain di PT yang ikut truk itu; kirimannya sendiri milik PT lain, jadi tetap tertutup
    for alamat in (PINTU[jenis][1].replace("{id}", did), f"/api/kerja/obrolan/{jenis}/{did}", f"/api/documents/kejadian/{jenis}/{did}"):
        kode = {n: (await klien.get(alamat, headers=o[f"h_{n}"])).status_code for n in ("sopir", "sopir2", "ani", "budi", "admin")}
        assert {n for n, k in kode.items() if k == 200} == terbuka, (alamat, kode)
        assert {k for k in kode.values() if k != 200} <= {403, 404}, (alamat, kode)


async def test_sopir_yang_disebut_dikabari_di_pt_nya_sendiri(klien, o, db):
    r = await klien.post("/api/kerja/obrolan/logistics_delivery/lgs_ikut", headers=o["h_ani"], data={"teks": "Tolong telepon toko dulu", "sebut": json.dumps([o["sopir"]["id"]])})
    assert r.status_code == 200, r.text
    kabar = await db.notifications.find_one({"recipient_user": o["sopir"]["id"], "ref": {"$regex": "^obrolan:logistics_delivery:lgs_ikut"}}, {"_id": 0})
    assert kabar and kabar["entity_id"] == "", "kiriman PT lain: kabarnya tampil dari PT mana pun yang sedang ia pilih"
