"""LN-083 / C43 — batas hari retur dihitung sejak barang DITERIMA toko, memakai tanggal kirimannya sendiri. Belum ditandai diterima: tanggal
berangkatnya. Satu perhitungan untuk form ajukan retur, rincian retur, persetujuan, dan ketentuan di surat jalan."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, hari, uid

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


def jam(tanggal: str) -> str:
    return f"{tanggal}T03:00:00+00:00"   # 10.00 WIB


async def pesanan(db, d, nama: str, *kiriman):
    """`kiriman` = (berangkat, diterima | "", ditulis di surat | ""): satu roll per surat jalan. Batasnya 7 hari."""
    pid = await pk.barang(db, d, nama, rol=[50] * len(kiriman))
    rolls = await db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1).to_list(None)
    toko, oid = uid("cus"), uid("so")
    await db.customers.insert_one({"id": toko, "name": f"Toko {nama}", "entity_id": KSC, "assigned_sales_id": d["sales"]["id"], "addresses": [], "created_at": now_iso()})
    await db.sales_return_policies.insert_one({"id": uid("srp"), "entity_id": KSC, "name": f"Tujuh hari {nama}", "scope": "customer", "scope_ref": toko, "window_days": 7,
                                               "status": "active", "allowed_return_types": ["retur", "bs", "penggantian", "komplain", "garansi"], "created_at": now_iso()})
    for i, ((berangkat, diterima, tulis), r) in enumerate(zip(kiriman, rolls), 1):
        sid, lid = uid("shp"), uid("lgs")
        await db.shipments.insert_one({"id": sid, "order_id": oid, "customer_id": toko, "shipment_no": f"SJ-{oid[-6:]}-{i}", "product_id": pid, "product_name": nama, "status": "dispatched",
                                       "entity_id": KSC, "warehouse_id": d["wid"], "qty": 50, "unit": "meter", "created_at": jam(berangkat), "logistics_id": lid,
                                       "logistics_status": "delivered" if diterima else "in_transit",
                                       "rolls": [{"roll_id": r["id"], "lot": r["lot"], "length": 50, "unit": "meter"}]})
        await db.logistics_deliveries.insert_one({"id": lid, "number": lid, "order_id": oid, "shipment_ids": [sid], "entity_id": KSC, "departed_at": jam(berangkat), "created_at": jam(berangkat),
                                                  "status": "delivered" if diterima else "in_transit", "delivered_at": jam(diterima) if diterima else "",
                                                  "pod": {"receiver_name": "Bu Rina", "received_at": tulis or jam(diterima)} if diterima else {}})
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"status": "delivered", "reserved_ref": {"type": "sales_order", "id": oid}}})
    await db.sales_orders.insert_one({"id": oid, "number": oid.upper()[-10:], "customer_id": toko, "customer_name": f"Toko {nama}", "entity_id": KSC, "status": "shipped", "sales_id": d["sales"]["id"],
                                      "items": [{"product_id": pid, "product_name": nama, "quantity": 50 * len(rolls), "unit": "meter", "base_quantity": 50 * len(rolls), "price": 10000}],
                                      "allocations": [], "created_at": jam(kiriman[0][0])})
    return await pk.so_kini(db, oid), [r["id"] for r in rolls]


async def cek(order, **k):
    from services import return_policy_service as rps
    return await rps.check_sales_return_eligibility(order, **k)


def baris(order, *rolls):
    return [{"product_id": order["items"][0]["product_id"], "quantity_returned": 50 * len(rolls), "unit": "meter", "roll_ids": list(rolls)}]


async def test_sejak_diterima_bukan_sejak_berangkat(db, d):
    so, _ = await pesanan(db, d, "Diterima", (hari(-9), hari(-5), ""))
    x = await cek(so)
    assert x["reference_date"][:10] == hari(-5) and x["reference_source"]["basis"] == "diterima" and x["deadline"][:10] == hari(2) and x["within_window"]


async def test_tanggal_yang_ditulis_di_surat_jalan_yang_dipakai(db, d):
    so, _ = await pesanan(db, d, "Ditulis", (hari(-20), hari(-1), hari(-15)))   # buktinya baru diunggah kemarin
    x = await cek(so)
    assert x["reference_date"][:10] == hari(-15) and not x["within_window"] and x["decision"] == "outside_window"


async def test_belum_ditandai_diterima_memakai_tanggal_berangkat(db, d):
    so, _ = await pesanan(db, d, "Di jalan", (hari(-3), "", ""))
    x = await cek(so)
    assert x["reference_date"][:10] == hari(-3) and x["reference_source"]["basis"] == "berangkat" and x["deadline"][:10] == hari(4)


async def test_diterima_bertahap_memakai_tanggal_kirimannya_sendiri(klien, db, d):
    so, (r1, r2) = await pesanan(db, d, "Bertahap", (hari(-20), hari(-18), ""), (hari(-4), hari(-2), ""))
    satu, dua, dua2 = await cek(so, items=baris(so, r1)), await cek(so, items=baris(so, r2)), await cek(so, items=baris(so, r1, r2))
    assert (satu["deadline"][:10], satu["within_window"]) == (hari(-11), False)
    assert (dua["deadline"][:10], dua["within_window"]) == (hari(5), True)
    assert (dua2["deadline"][:10], dua2["within_window"]) == (hari(-11), False)   # satu roll sudah lewat: penyetuju yang memutus
    r = await klien.get(f"/api/sales-returns-form/pesanan/{so['id']}", headers=d["h_sales"])
    assert r.status_code == 200, r.text
    assert {x["roll_id"]: (x["batas_retur"][:10], x["lewat_batas"]) for x in r.json()["rolls"]} == {r1: (hari(-11), True), r2: (hari(5), False)}


async def test_retur_menyimpan_dan_layarnya_membaca_angka_yang_sama(klien, db, d):
    from services import return_service
    so, (r1, _r2) = await pesanan(db, d, "Tersimpan", (hari(-20), hari(-18), ""), (hari(-4), hari(-2), ""))
    ret = await return_service.create_return(order_id=so["id"], return_type="retur", items=baris(so, r1), notes="", entity_id=KSC, created_by="Uji", submit_now=True, tanpa_roll=True)
    assert ret["return_deadline"][:10] == hari(-11) and ret["policy_eligibility"]["decision"] == "outside_window"
    await db.logistics_deliveries.update_many({"order_id": so["id"]}, {"$set": {"pod.received_at": jam(hari(-1))}})   # diubah belakangan: retur yang sudah diajukan tetap
    r = await klien.get("/api/sales-return-policies/eligibility", headers=d["adm"], params={"order_id": so["id"], "return_id": ret["id"]})
    assert r.status_code == 200 and (r.json()["deadline"], r.json()["within_window"]) == (ret["return_deadline"], False), r.text


async def test_surat_jalan_menulis_batas_yang_dipakai(db, d):
    from services.pdf_resolvers import resolve_shipment
    so, _ = await pesanan(db, d, "Cetak", (hari(-1), "", ""))
    isi = await resolve_shipment(await db.shipments.find_one({"order_id": so["id"]}, {"_id": 0}), db)
    assert "7 hari sejak barang diterima" in isi["notes"], isi["notes"]
    await db.sales_return_policies.update_one({"scope_ref": so["customer_id"]}, {"$set": {"window_days": 12}})
    isi = await resolve_shipment(await db.shipments.find_one({"order_id": so["id"]}, {"_id": 0}), db)
    assert "12 hari sejak barang diterima" in isi["notes"], isi["notes"]


async def _kirim_dengan_foto(db, berangkat: str) -> str:
    lid = uid("lgs")
    await db.logistics_deliveries.insert_one({"id": lid, "number": lid, "entity_id": KSC, "mode": "own_fleet", "status": "in_transit", "departed_at": jam(berangkat), "created_at": jam(berangkat),
                                              "photos": [{"id": "f1", "kind": "pod"}], "shipment_ids": [], "timeline": []})
    return lid


async def test_bukti_terima_memakai_tanggal_yang_diisi_bukan_tanggal_unggah(klien, db, d):
    lid = await _kirim_dengan_foto(db, hari(-6))
    tandai = lambda **k: klien.post(f"/api/logistics/deliveries/{lid}/transition", headers=d["h_log"], json={"to": "delivered", "receiver_name": "Bu Rina", **k})   # noqa: E731
    for salah, sebab in ((hari(1), "belum tiba"), (hari(-7), "sebelum barangnya berangkat"), ("kemarin", "tidak dikenali")):
        r = await tandai(received_at=salah)
        assert r.status_code in (400, 409, 422) and sebab in r.text, (salah, r.status_code, r.text)
    assert (await db.logistics_deliveries.find_one({"id": lid}))["status"] == "in_transit"
    r = await tandai(received_at=hari(-6))   # paling jauh: hari berangkatnya sendiri
    assert r.status_code == 200, r.text
    x = await db.logistics_deliveries.find_one({"id": lid})
    from services.book_date import tanggal_buku
    assert tanggal_buku(x["pod"]["received_at"]) == hari(-6) and tanggal_buku(x["pod"]["at"]) == hari(0)


async def test_tanpa_tanggal_atau_hari_ini_memakai_jam_sekarang(klien, db, d):
    for isi in ({}, {"received_at": hari(0)}):
        lid = await _kirim_dengan_foto(db, hari(-1))
        r = await klien.post(f"/api/logistics/deliveries/{lid}/transition", headers=d["h_log"], json={"to": "delivered", "receiver_name": "Bu Rina", **isi})
        assert r.status_code == 200, r.text
        pod = (await db.logistics_deliveries.find_one({"id": lid}))["pod"]
        assert pod["received_at"][:16] == pod["at"][:16]


async def test_ditandai_diterima_di_pesanannya_dipakai_bila_catatan_antarnya_tidak_ada(db, d):
    so, _ = await pesanan(db, d, "Tanpa antar", (hari(-9), "", ""))
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "done", "delivered_at": jam(hari(-4))}})
    for hapus in (False, True):   # catatan antarnya masih jalan, lalu tidak ada sama sekali
        if hapus:
            await db.logistics_deliveries.delete_many({"order_id": so["id"]})
        x = await cek(await pk.so_kini(db, so["id"]))
        assert x["reference_date"][:10] == hari(-4) and x["reference_source"]["basis"] == "diterima", x["reference_source"]
    # dua kiriman: yang tercatat diterima memakai tanggalnya sendiri, yang tidak tercatat memakai tanggal pesanannya
    so, (r1, r2) = await pesanan(db, d, "Dua antar", (hari(-20), hari(-18), ""), (hari(-9), "", ""))
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "done", "delivered_at": jam(hari(-4))}})
    so = await pk.so_kini(db, so["id"])
    assert [(await cek(so, items=baris(so, r)))["reference_date"][:10] for r in (r1, r2)] == [hari(-18), hari(-4)]


async def test_hari_yang_tercetak_di_surat_jalan_mengikat(klien, db, d):
    """Kebijakan diganti sesudah barangnya berangkat: yang ditagih tetap hari yang tertulis di surat jalan toko itu."""
    from services.pdf_resolvers import resolve_shipment
    toko = d["toko"][KSC]["id"]
    kebijakan = uid("srp")
    await db.sales_return_policies.insert_one({"id": kebijakan, "entity_id": KSC, "name": "Sepuluh hari", "scope": "customer", "scope_ref": toko, "window_days": 10, "status": "active",
                                               "allowed_return_types": ["retur"], "created_at": now_iso()})
    pid = await pk.barang(db, d, "Tercetak", rol=[50])
    so = await pk.pesan(klien, db, d, [(pid, 50)])
    await pk.ambil_semua(klien, db, d, so["id"])
    from services.shipment_service import dispatch_task
    t, = await pk.tugas(db, so["id"])
    await dispatch_task(t, 50, "Uji")
    sj = await db.shipments.find_one({"order_id": so["id"]}, {"_id": 0})
    assert sj["retur_hari"] == 10
    await db.sales_return_policies.update_one({"id": kebijakan}, {"$set": {"window_days": 3}})
    assert "10 hari sejak barang diterima" in (await resolve_shipment(sj, db))["notes"]
    assert (await cek(await pk.so_kini(db, so["id"])))["window_days"] == 10
    await db.shipments.update_one({"id": sj["id"]}, {"$unset": {"retur_hari": ""}})   # surat jalan lama tanpa catatan: kebijakan sekarang
    assert (await cek(await pk.so_kini(db, so["id"])))["window_days"] == 3
    await db.sales_return_policies.delete_one({"id": kebijakan})


async def test_tiap_kiriman_memakai_hari_yang_tercetak_di_suratnya(klien, db, d):
    so, (r1, r2) = await pesanan(db, d, "Beda hari", (hari(-9), hari(-8), ""), (hari(-6), hari(-5), ""))
    sj = await db.shipments.find({"order_id": so["id"]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    await db.shipments.update_one({"id": sj[0]["id"]}, {"$set": {"retur_hari": 30}})
    await db.shipments.update_one({"id": sj[1]["id"]}, {"$set": {"retur_hari": 2}})
    r = await klien.get(f"/api/sales-returns-form/pesanan/{so['id']}", headers=d["h_sales"])
    assert {x["roll_id"]: x["lewat_batas"] for x in r.json()["rolls"]} == {r1: False, r2: True}
    x = await cek(so, items=baris(so, r1, r2))   # yang habis lebih dulu, walau diterimanya belakangan
    assert (x["window_days"], x["deadline"][:10], x["within_window"]) == (2, hari(-3), False)


async def test_retur_lama_tanpa_penilaian_dinilai_menurut_hari_diajukannya(klien, db, d):
    so, (r1,) = await pesanan(db, d, "Retur lama", (hari(-20), hari(-18), ""))
    rid = uid("sret")
    await db.sales_returns.insert_one({"id": rid, "number": rid, "order_id": so["id"], "entity_id": KSC, "customer_id": so["customer_id"], "status": "pending_approval", "return_type": "retur",
                                       "items": baris(so, r1), "submitted_at": jam(hari(-14)), "created_at": jam(hari(-15))})
    r = await klien.get("/api/sales-return-policies/eligibility", headers=d["adm"], params={"order_id": so["id"], "return_id": rid})
    assert r.status_code == 200 and r.json()["within_window"] is True, r.text   # diajukan hari ke-4 dari 7; dibuka hari ini sudah hari ke-18
