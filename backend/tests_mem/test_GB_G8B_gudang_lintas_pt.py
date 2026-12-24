"""G8-B × G3-A/G2-B/G6-C — petugas gudang melihat dan mengerjakan tugas gudangnya untuk PT mana pun, tanpa membuka tugas PT lain
yang bukan urusannya; retur dua tahap dan retur beli memakai arti "belum selesai" yang baru."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
WH, LUAR = "wh_g8g_a", "wh_g8g_b"


@pytest.fixture(scope="module")
async def o(db, akun, sesi, klien):
    from services import tugas_otomatis as oto
    d = {"oto": oto}
    for nama, peran, ent in (("gudang", "warehouse", KSC), ("kanda", "warehouse", KANDA), ("mgr", "manager", KANDA), ("ani", "sales", KSC),
                             ("fin", "finance", KANDA)):
        d[nama] = await akun(peran, entitas=(ent,))
        d[f"h_{nama}"] = await sesi(d[nama], entitas=ent)
    await db.warehouses.insert_many([{"id": w, "name": f"Gudang {w[-1]}", "site_id": f"site_{w}", "is_active": True} for w in (WH, LUAR)])
    for nama, wh in (("gudang", WH), ("kanda", LUAR)):
        await db.users.update_one({"id": d[nama]["id"]}, {"$set": {"location_warehouse_ids": [wh]}})
    for n, wh in ((1, WH), (2, LUAR)):
        await db.sales_orders.insert_one({"id": f"so_g8g_{n}", "number": f"KND/SO-{n}", "status": "confirmed", "entity_id": KANDA,
                                          "customer_id": "c", "customer_name": "Toko Kanda", "sales_id": "", "total_amount": 7654321})
        from core_utils import now_iso
        await db.wms_tasks.insert_one({"id": f"wt_g8g_{n}", "flow_type": "outbound", "order_id": f"so_g8g_{n}", "order_number": f"KND/SO-{n}",
                                       "entity_id": KANDA, "warehouse_id": wh, "status": "created", "quantity": 10, "picked_qty": 0,
                                       "created_at": now_iso()})
    await oto.selaras("ambil_barang", ["so_g8g_1", "so_g8g_2"])
    d["t1"], d["t2"] = [(await db.todo_tasks.find_one({"doc_ref.id": f"so_g8g_{n}"}, {"_id": 0}))["id"] for n in (1, 2)]
    r = await klien.post("/api/todo/tasks", headers=d["h_mgr"], json={"title": "Urusan kantor Kanda", "assignee_id": d["fin"]["id"]})
    assert r.status_code == 200, r.text
    d["kantor"] = r.json()["id"]
    return d


@pytest.fixture(params=[False, True], ids=["tanpa-batas-lokasi", "berbatas-lokasi"])
async def batas(request):
    from services import location_scope
    from services.config_resolver import set_value
    await set_value("wms.location_scope_enforced", request.param, scope_type="global", actor="Uji", reason="uji G8-B")
    location_scope.invalidate()
    yield request.param
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji G8-B")
    location_scope.invalidate()


async def _tugas(klien, h):
    r = await klien.get("/api/kerja/kotak", headers={**h, "X-Entity-Id": "all"})
    assert r.status_code == 200, r.text
    return {x["ref_id"] for q in r.json()["queues"] if q["id"] == "tugas_saya" for x in q["rows"]}


async def test_tugas_gudangnya_untuk_pt_mana_pun(klien, o, batas):
    ada = await _tugas(klien, o["h_gudang"])
    assert o["t1"] in ada, "barang PT lain di gudangnya = pekerjaannya"
    assert o["t2"] not in ada, "gudang lain bukan"
    daftar = (await klien.get("/api/todo/tasks", headers={**o["h_gudang"], "X-Entity-Id": "all"}, params={"page_size": 100})).json()["items"]
    assert o["t1"] in {x["id"] for x in daftar} and o["t2"] not in {x["id"] for x in daftar}
    for tid, kode in ((o["t1"], 200), (o["t2"], 404), (o["kantor"], 404)):
        assert (await klien.get(f"/api/todo/tasks/{tid}", headers=o["h_gudang"])).status_code == kode, tid
        assert (await klien.get(f"/api/kerja/obrolan/tugas/{tid}", headers=o["h_gudang"])).status_code == kode, tid
    assert (await klien.get(f"/api/todo/tasks/{o['t1']}", headers=o["h_ani"])).status_code == 404, "sales PT lain tetap tertutup"


async def test_diambil_diobrolkan_dan_dilepas(klien, o, db):
    r = await klien.post(f"/api/todo/tasks/{o['t1']}/ambil", headers=o["h_gudang"], json={})
    assert r.status_code == 200, r.text
    assert o["t1"] in await _tugas(klien, o["h_gudang"])
    r = await klien.post(f"/api/kerja/obrolan/tugas/{o['t1']}", headers=o["h_gudang"], data={"teks": "Ongkos bongkar Rp 50.000"})
    assert r.status_code == 200, r.text
    isi = (await klien.get(f"/api/kerja/obrolan/tugas/{o['t1']}", headers=o["h_gudang"])).json()["items"]
    assert isi[-1]["teks"] == "Ongkos bongkar Rp 50.000", "kalimat yang ditulis orang untuk rekannya tidak disamarkan"
    assert (await db.kerja_pesan.find_one({"ruang_id": o["t1"]}, {"_id": 0}))["entity_id"] == KANDA
    assert (await klien.post(f"/api/todo/tasks/{o['t1']}/lepas", headers=o["h_gudang"], json={})).status_code == 200


async def test_tugas_buatannya_milik_pt_penugasannya(klien, o):
    r = await klien.post("/api/todo/tasks", headers={**o["h_gudang"], "X-Entity-Id": "all"}, json={"title": "Sapu gudang"})
    assert r.status_code == 200 and r.json()["entity_id"] == KSC, r.text


async def test_kabar_tugas_tim_sampai_ke_gudangnya_saja(klien, o, db, monkeypatch):
    from services import todo_service as td
    t = td.dokumen_tugas(tid="tdo_g8g_kabar", entity_id=KANDA, judul="Periksa barang", pemberi=o["oto"].SISTEM, tim_izin="wms.scan",
                         tim_gudang_id=WH, tim_nama="Tim Gudang a")
    await db.todo_tasks.insert_one({**t})
    await o["oto"]._kabari_tim(t)
    penerima = {n["recipient_user"] async for n in db.notifications.find({"ref": {"$regex": "tdo_g8g_kabar"}}, {"_id": 0})}
    assert o["gudang"]["id"] in penerima and not penerima & {o["kanda"]["id"], o["ani"]["id"], o["mgr"]["id"]}
    lonceng = (await klien.get("/api/notifications", headers={**o["h_gudang"], "X-Entity-Id": "all"}, params={"limit": 100})).json()
    assert "tdo_g8g_kabar" in str(lonceng), "kabarnya tampil di lonceng walau PT-nya lain"


async def test_nominal_kotak_kerja_sama_dengan_meja(klien, o, db):
    await db.purchase_orders.insert_one({"id": "po_g8g", "po_number": "KSC/PO-G8G", "entity_id": KSC, "status": "pending", "supplier_name": "Pemasok",
                                         "warehouse_id": WH, "grand_total": 7654321, "updated_at": "2026-12-20T00:00:00+00:00"})
    kotak = await klien.get("/api/kerja/kotak", headers=o["h_gudang"])
    assert "KSC/PO-G8G" in kotak.text and "7654321" not in kotak.text, "harga beli tidak sampai ke layar gudang"
    import nominal_registry as nr
    from role_registry import HOME_BY_VIEW
    assert {q for m, q in nr.ANTREAN if m == "me" and q.startswith("meja:")} == {
        f"meja:{v}" for v in HOME_BY_VIEW if v.endswith("-desk") and v != "my-desk"}, "ringkasan meja peran terdaftar"
    from services import nominal
    assert nominal.jalur_untuk("/api/kerja/kotak") == nominal.jalur_untuk("/api/desks/me")


async def test_retur_dua_tahap_diperiksa_saat_tiba_di_area_qc(o, db):
    loc = {"stage": "arrived", "warehouse_id": WH, "at": "2026-12-24T01:00:00+00:00"}
    await db.sales_returns.insert_one({"id": "sret_g8g", "number": "SRET-G8G", "entity_id": KSC, "status": "approved", "flow": "qc2", "customer_id": "c",
                                       "items": [{"roll_ids": ["r1", "r2"]}], "roll_locations": {"r1": loc}, "goods_counts": {"at_warehouse": 1, "at_customer": 1}})
    async def putar(**isi):
        await db.sales_returns.update_one({"id": "sret_g8g"}, {"$set": isi})
        await o["oto"].selaras("retur_diperiksa", ["sret_g8g"])
        return await db.todo_tasks.find({"doc_ref.id": "sret_g8g"}, {"_id": 0, "status": 1, "tim_gudang_id": 1}).to_list(10)
    assert await putar() == [], "baru di gudang terdekat: belum waktunya diperiksa"
    ts = await putar(roll_locations={"r1": {**loc, "is_qc_area": True}}, goods_counts={"at_qc": 1, "at_customer": 1})
    assert [(t["status"], t["tim_gudang_id"]) for t in ts] == [("terbuka", WH)]
    ts = await putar(status="refund_settled")
    assert [t["status"] for t in ts] == ["terbuka"], "uangnya selesai lebih dulu, barangnya belum diperiksa"
    ts = await putar(goods_counts={"qc_done": 1, "at_customer": 1})
    assert [t["status"] for t in ts] == ["selesai"]
    ts = await putar(goods_counts={"qc_done": 1, "at_qc": 1})
    assert sorted(t["status"] for t in ts) == ["selesai", "terbuka"], "kiriman kedua = pekerjaan baru"


async def test_retur_beli_disetujui_selesai_sesudah_pemasok_menerima(o, db):
    pemicu = "status:purchase_return:approved"
    assert pemicu in o["oto"].pemicu_status(), "barangnya masih harus dikirim: bisa dipakai sebagai pemicu"
    await o["atur"](pemicu)
    await db.purchase_returns.insert_one({"id": "prn_g8g", "number": "PRN-G8G", "entity_id": KSC, "status": "approved", "warehouse_id": WH,
                                          "supplier_status": "requested_supplier", "created_at": "2026-12-20T00:00:00+00:00"})
    async def putar():
        await o["oto"].selaras(pemicu, ["prn_g8g"])
        return [t["status"] async for t in db.todo_tasks.find({"doc_ref.id": "prn_g8g"}, {"_id": 0, "status": 1})]
    assert await putar() == ["terbuka"]
    await db.purchase_returns.update_one({"id": "prn_g8g"}, {"$set": {"supplier_status": "accepted_supplier"}})
    assert await putar() == ["selesai"]
    assert await putar() == ["selesai"], "retur beli yang sudah beres tidak melahirkan tugas lagi"


@pytest.fixture(scope="module", autouse=True)
async def _atur(o, db):
    async def atur(pemicu):
        from services.config_resolver import set_value
        await set_value("tugas.aturan_otomatis", [{"pemicu": pemicu, "tugas": "Kirim {nomor}", "penerima": "tim", "izin": "wms.scan",
                                                   "tenggat_hari": 1, "selesai_bila": "otomatis", "aktif": True}],
                        scope_type="global", actor="Uji", reason="uji G8-B")
    o["atur"] = atur
