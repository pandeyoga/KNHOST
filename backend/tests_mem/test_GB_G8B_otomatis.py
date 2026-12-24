"""G8-B — tugas otomatis: lahir dari dokumen, tidak ganda, tutup sendiri, ikut aturan per PT, tidak menggagalkan aksi utama."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "tugas.aturan_otomatis"


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    from services import tugas_otomatis as oto
    d = {}
    for nama, peran, ent in (("ani", "sales", KSC), ("budi", "sales", KSC), ("gudang", "warehouse", KSC), ("woven", "warehouse", KSC),
                             ("kanda", "warehouse", KANDA), ("md", "md", KSC), ("mgr", "manager", KSC), ("sadmin", "sales_admin", KSC)):
        d[nama] = await akun(peran, entitas=(ent,))
        d[f"h_{nama}"] = await sesi(d[nama], entitas=ent)
    await db.warehouses.insert_many([{"id": "wh_uji_utama", "name": "Gudang Utama Uji", "site_id": "site_utama"},
                                     {"id": "wh_uji_woven", "name": "Gudang Woven Uji", "site_id": "site_woven"},
                                     {"id": "wh_uji_kanda", "name": "Gudang Kanda Uji", "site_id": "site_kanda"}])
    # G3-A: petugas gudang bekerja menurut gudangnya, bukan PT-nya, jadi akun Kanda juga diberi gudang (tanpa gudang = semua gudang)
    for nama, wh in (("gudang", "wh_uji_utama"), ("woven", "wh_uji_woven"), ("kanda", "wh_uji_kanda")):
        await db.users.update_one({"id": d[nama]["id"]}, {"$set": {"location_warehouse_ids": [wh]}})
    await db.customers.insert_one({"id": "cust_a", "name": "Toko Ani", "entity_id": KSC, "assigned_sales_id": d["ani"]["id"]})
    d["oto"] = oto
    return d


async def _so(db, sid, *, status="confirmed", ent=KSC, sales=""):
    await db.sales_orders.insert_one({"id": sid, "number": f"KSC/{sid}", "status": status, "entity_id": ent, "customer_id": "cust_a",
                                      "customer_name": "Toko Ani", "sales_id": sales})


async def _ambil(db, tid, so, *, wh="wh_uji_utama", status="created", ent=KSC, **isi):
    from core_utils import now_iso
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "outbound", "order_id": so, "order_number": f"KSC/{so}", "entity_id": ent,
                                   "warehouse_id": wh, "warehouse_name": "", "status": status, "quantity": 100, "picked_qty": 0,
                                   "created_at": now_iso(), **isi})


async def _tugas(db, doc_id, **q):
    return await db.todo_tasks.find({"doc_ref.id": doc_id, **q}, {"_id": 0}).sort("created_at", 1).to_list(50)


async def _daftar(klien, h, **p):
    r = await klien.get("/api/todo/tasks", headers=h, params={"page_size": 100, **p})
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["items"]}


async def _atur(klien, h, nilai, **scope):
    r = await klien.put(f"/api/config/value/{KUNCI}", headers=h, json={"value": nilai, "reason": "uji", **scope})
    return r


async def test_ambil_barang_satu_tugas_per_gudang_dan_tidak_ganda(klien, o, db):
    await _so(db, "so_1")
    await _ambil(db, "wt_1a", "so_1")
    await _ambil(db, "wt_1b", "so_1")
    await _ambil(db, "wt_1c", "so_1", wh="wh_uji_woven")
    for _ in range(3):
        await o["oto"].selaras("ambil_barang", ["so_1"])
    await asyncio.gather(*[o["oto"].selaras("ambil_barang") for _ in range(5)])     # kejadian terulang bersamaan
    ts = await _tugas(db, "so_1")
    assert sorted(t["tim_gudang_id"] for t in ts) == ["wh_uji_utama", "wh_uji_woven"], ts
    assert all(t["title"] == "Ambil barang KSC/so_1" and t["due_date"] and t["assignee_id"] == "" for t in ts)
    utama = next(t for t in ts if t["tim_gudang_id"] == "wh_uji_utama")
    assert utama["id"] in await _daftar(klien, o["h_gudang"]), "tim gudang asal melihatnya di Giliran saya"
    assert utama["id"] not in await _daftar(klien, o["h_woven"]), "gudang lain tidak"
    assert utama["id"] not in await _daftar(klien, o["h_kanda"]) and utama["id"] not in await _daftar(klien, o["h_ani"])
    assert utama["id"] not in await _daftar(klien, o["h_mgr"]), "pengawas bukan pelaksana"
    assert utama["id"] in await _daftar(klien, o["h_mgr"], tampil="tim")
    o["t_utama"] = utama["id"]


async def test_satu_orang_mengambil_tugas_tim(klien, o):
    tid = o["t_utama"]
    assert (await klien.post(f"/api/todo/tasks/{tid}/ambil", headers=o["h_woven"])).status_code == 404
    r = await klien.post(f"/api/todo/tasks/{tid}/ambil", headers=o["h_gudang"])
    assert r.status_code == 200 and r.json()["assignee_id"] == o["gudang"]["id"], r.text
    assert (await klien.post(f"/api/todo/tasks/{tid}/ambil", headers=o["h_gudang"])).status_code == 409
    r = await klien.post(f"/api/todo/tasks/{tid}/selesai", headers=o["h_gudang"])
    assert r.status_code == 409 and "selesai sendiri" in r.json()["detail"]
    assert (await klien.post(f"/api/todo/tasks/{tid}/lepas", headers=o["h_gudang"])).json()["assignee_id"] == ""
    await klien.post(f"/api/todo/tasks/{tid}/ambil", headers=o["h_gudang"])


async def test_selesai_sendiri_saat_roll_terakhir_diambil(o, db):
    await db.wms_tasks.update_one({"id": "wt_1a"}, {"$set": {"status": "packing", "picked_qty": 100}})
    await o["oto"].selaras("ambil_barang", ["so_1"])
    t = await db.todo_tasks.find_one({"id": o["t_utama"]})
    assert t["status"] == "terbuka", "masih ada satu tugas ambil di gudang itu"
    await db.wms_tasks.update_one({"id": "wt_1b"}, {"$set": {"status": "packing", "picked_qty": 100}})
    await o["oto"].selaras("ambil_barang", ["so_1"])
    t = await db.todo_tasks.find_one({"id": o["t_utama"]})
    assert (t["status"], t["done_by"]) == ("selesai", "Ditutup sistem")
    woven = next(x for x in await _tugas(db, "so_1") if x["tim_gudang_id"] == "wh_uji_woven")
    assert woven["status"] == "terbuka"
    # terkirim sebagian dan sisanya harus diambil lagi → tugas putaran berikutnya
    await db.wms_tasks.update_one({"id": "wt_1b"}, {"$set": {"status": "partially_shipped", "picked_qty": 60}})
    await o["oto"].selaras("ambil_barang", ["so_1"])
    await o["oto"].selaras("ambil_barang", ["so_1"])
    ts = [x for x in await _tugas(db, "so_1") if x["tim_gudang_id"] == "wh_uji_utama"]
    assert [x["status"] for x in ts] == ["selesai", "terbuka"]


async def test_dokumen_batal_membatalkan_tugasnya(o, db):
    await _so(db, "so_batal")
    await _ambil(db, "wt_batal", "so_batal")
    await o["oto"].selaras("ambil_barang", ["so_batal"])
    await db.sales_orders.update_one({"id": "so_batal"}, {"$set": {"status": "cancelled"}})
    await db.wms_tasks.update_one({"id": "wt_batal"}, {"$set": {"status": "cancelled"}})
    await o["oto"].selaras("ambil_barang", ["so_batal"])
    (t,) = await _tugas(db, "so_batal")
    assert (t["status"], t["alasan_batal"]) == ("batal", "Dokumennya dibatalkan.")


async def test_labdip_ditolak_untuk_pemegangnya_atau_tim(klien, o, db):
    ronde = {"id": "rd_1", "round_no": 1, "supplier_id": "sup_1", "type_code": "labdip", "status": "assessed", "result": "tolak",
             "assessed_at": "2026-12-24T01:00:00+00:00", "assess_note": "Terlalu tua"}
    await db.md_samples.insert_one({"id": "smp_1", "number": "KSC/SMP-1", "entity_id": KSC, "status": "in_progress",
                                    "created_by_id": o["md"]["id"], "rounds": [ronde]})
    await db.md_samples.insert_one({"id": "smp_2", "number": "KSC/SMP-2", "entity_id": KSC, "status": "in_progress",
                                    "created_by_id": o["ani"]["id"], "rounds": [ronde]})
    await o["oto"].selaras("labdip_ditolak")
    (t1,), (t2,) = await _tugas(db, "smp_1"), await _tugas(db, "smp_2")
    assert t1["assignee_id"] == o["md"]["id"] and "Terlalu tua" in t1["note"]
    assert t2["assignee_id"] == "" and t2["tim_izin"] == "rnd.decide", "sales pembuatnya tidak mengerjakan labdip: jatuh ke tim R&D"
    assert t2["id"] in await _daftar(klien, o["h_md"]) and t2["id"] not in await _daftar(klien, o["h_ani"])
    await db.md_samples.update_one({"id": "smp_1"}, {"$push": {"rounds": {**ronde, "id": "rd_2", "round_no": 2, "status": "sent",
                                                                          "result": ""}}})
    await o["oto"].selaras("labdip_ditolak", ["smp_1"])
    assert (await _tugas(db, "smp_1"))[0]["status"] == "selesai"
    await db.md_samples.update_one({"id": "smp_1", "rounds.id": "rd_2"}, {"$set": {"rounds.$.result": "revisi", "rounds.$.status": "assessed"}})
    await o["oto"].selaras("labdip_ditolak", ["smp_1"])
    assert [x["status"] for x in await _tugas(db, "smp_1")] == ["selesai", "terbuka"], "penolakan putaran kedua = tugas baru"


async def test_perkiraan_mundur_ditandai_selesai_oleh_sales(klien, o, db):
    m = {"dari": "2027-01-05", "ke": "2027-01-10", "at": "2026-12-24T01:00:00+00:00", "sebab": "benang terlambat"}
    await db.special_orders.insert_one({"id": "od_1", "number": "KSC/OD-1", "entity_id": KSC, "status": "in_production",
                                        "customer_id": "cust_a", "customer_name": "Toko Ani", "sales_id": o["ani"]["id"],
                                        "created_by_id": o["ani"]["id"], "perkiraan": {"tanggal": "2027-01-10", "mundur": m}})
    await o["oto"].selaras("perkiraan_mundur", ["od_1"])
    (t,) = await _tugas(db, "od_1")
    assert t["assignee_id"] == o["ani"]["id"] and "Toko Ani" in t["title"] and "10 Januari 2027" in t["title"]
    assert t["selesai_otomatis"] is False
    r = await klien.post(f"/api/todo/tasks/{t['id']}/selesai", headers=o["h_ani"])
    assert r.status_code == 200, r.text
    await o["oto"].selaras("perkiraan_mundur")
    assert len(await _tugas(db, "od_1")) == 1, "yang sudah ditandai selesai tidak dibuat lagi"
    await db.special_orders.update_one({"id": "od_1"}, {"$set": {"perkiraan.tanggal": "2027-01-15", "perkiraan.mundur.ke": "2027-01-15"}})
    await o["oto"].selaras("perkiraan_mundur", ["od_1"])
    await db.special_orders.update_one({"id": "od_1"}, {"$set": {"perkiraan.tanggal": "2027-01-20", "perkiraan.mundur.ke": "2027-01-20"}})
    await o["oto"].selaras("perkiraan_mundur", ["od_1"])
    assert [x["status"] for x in await _tugas(db, "od_1")] == ["selesai", "batal", "terbuka"], "mundur lagi: tugas lama digantikan"


async def test_retur_hanya_sesudah_barangnya_di_gudang(o, db):
    await db.sales_returns.insert_one({"id": "sret_1", "number": "SRET-1", "entity_id": KSC, "status": "approved", "customer_id": "cust_a",
                                       "customer_name": "Toko Ani", "items": [{"roll_ids": ["r1"]}], "roll_locations": {}})
    await o["oto"].selaras("retur_diperiksa", ["sret_1"])
    assert not await _tugas(db, "sret_1")
    await db.sales_returns.update_one({"id": "sret_1"}, {"$set": {"roll_locations": {"r1": {"stage": "received", "warehouse_id": "wh_uji_utama"}}}})
    await o["oto"].selaras("retur_diperiksa", ["sret_1"])
    (t,) = await _tugas(db, "sret_1")
    assert (t["tim_izin"], t["tim_gudang_id"], t["tim_nama"]) == ("inspection.inspect", "wh_uji_utama", "Tim Gudang Utama Uji")
    await db.sales_returns.update_one({"id": "sret_1"}, {"$set": {"status": "inspected"}})
    await o["oto"].selaras("retur_diperiksa", ["sret_1"])
    assert (await _tugas(db, "sret_1"))[0]["status"] == "selesai"


async def test_tagihan_lewat_tempo_untuk_penagihnya(o, db, monkeypatch):
    from services import ar_aging_service as ar
    baris = [{"order_id": "so_1", "customer_id": "cust_a", "entity_id": KSC, "overdue": 100, "hari_lewat": 4, "sales_id": o["ani"]["id"],
              "sales_team": []}]

    async def palsu(*_a, **_k):
        return baris
    monkeypatch.setattr(ar, "piutang_per_pesanan", palsu)
    await o["oto"].selaras("faktur_lewat_tempo")
    (t,) = await _tugas(db, "cust_a")
    assert (t["title"], t["assignee_id"], t["doc_ref"]["type"]) == ("Tagih Toko Ani", o["ani"]["id"], "customer")
    assert "100" not in t["title"] + t["note"], "tugas tidak memuat nominal"
    baris.clear()
    await o["oto"].selaras("faktur_lewat_tempo")
    assert (await _tugas(db, "cust_a"))[0]["status"] == "selesai"


async def test_aturan_diperiksa_saat_disimpan(o):
    p = o["oto"].periksa_aturan
    b = dict(o["oto"].BAWAAN[0])
    for ubah in ({"pemicu": "tidak_ada"}, {"tugas": ""}, {"tugas": "Ambil {nomer}"}, {"izin": "wms.ngawur"}, {"penerima": "x"},
                 {"tenggat_hari": 100}, {"selesai_bila": "x"}):
        with pytest.raises(ValueError):
            p([{**b, **ubah}])
    with pytest.raises(ValueError, match="sudah ada di baris 1"):
        p([b, b])
    assert p([{**b, "pemicu": "status:purchase_requisition:approved"}])


async def test_dimatikan_per_pt(klien, o, db, kepala_admin):
    await _so(db, "so_kanda", ent=KANDA)
    await _ambil(db, "wt_k", "so_kanda", ent=KANDA)
    await _so(db, "so_ksc2")
    await _ambil(db, "wt_k2", "so_ksc2")
    await o["oto"].selaras("ambil_barang", ["so_kanda", "so_ksc2"])
    assert (await _tugas(db, "so_kanda"))[0]["status"] == "terbuka"
    from services import config_resolver as cr
    mati = [{**o["oto"].BAWAAN[0], "aktif": False}]
    await cr.set_value(KUNCI, mati, scope_type="entity", scope_id=KANDA, actor="uji", reason="uji")
    await o["oto"].selaras("ambil_barang")
    (t,) = await _tugas(db, "so_kanda")
    assert (t["status"], t["alasan_batal"]) == ("batal", "Aturan tugas otomatisnya dimatikan.")
    assert (await _tugas(db, "so_ksc2"))[0]["status"] == "terbuka", "PT lain tidak ikut mati"
    assert (await o["oto"].aturan_untuk(KANDA))["labdip_ditolak"]["aktif"], "pemicu yang tidak ditulis tetap memakai bawaan"
    await cr.set_value(KUNCI, o["oto"].BAWAAN, scope_type="entity", scope_id=KANDA, actor="uji", reason="uji")
    await o["oto"].selaras("ambil_barang")
    assert [x["status"] for x in await _tugas(db, "so_kanda")] == ["batal", "terbuka"]


async def test_pemicu_status_dokumen(o, db):
    from services import config_resolver as cr
    p = "status:purchase_requisition:approved"
    await db.purchase_requisitions.insert_one({"id": "pr_1", "number": "KSC/PR-1", "entity_id": KSC, "status": "approved"})
    assert p not in await o["oto"]._pemicu_dipakai()
    await cr.set_value(KUNCI, [{"pemicu": p, "tugas": "Buat PO {nomor}", "penerima": "tim", "izin": "purchase_order.create",
                                "tenggat_hari": 2, "selesai_bila": "otomatis", "aktif": True}], actor="uji", reason="uji")
    assert p in await o["oto"]._pemicu_dipakai()
    await o["oto"].sesudah_dokumen("purchase_requisitions", "pr_1")
    assert (await _tugas(db, "pr_1"))[0]["title"] == "Buat PO KSC/PR-1"
    await db.purchase_requisitions.update_one({"id": "pr_1"}, {"$set": {"status": "converted"}})
    await o["oto"].sesudah_dokumen("purchase_requisitions", "pr_1")
    assert (await _tugas(db, "pr_1"))[0]["status"] == "selesai"


async def test_pendengar_jalan_sesudah_kejadian_dan_gagalnya_tidak_terasa(o, db, monkeypatch):
    from services import doc_events
    monkeypatch.setattr(doc_events, "PENDENGAR", [])
    o["oto"].pasang()
    o["oto"].pasang()
    assert len(doc_events.PENDENGAR) == 1
    await _so(db, "so_live")
    await _ambil(db, "wt_live", "so_live")
    dok = await db.sales_orders.find_one({"id": "so_live"}, {"_id": 0})
    assert await doc_events.catat_kejadian("sales_order", dok, "status", "approved", "confirmed")
    for _ in range(50):
        await asyncio.sleep(0.02)
        if await _tugas(db, "so_live"):
            break
    assert len(await _tugas(db, "so_live")) == 1

    async def rusak(*_a, **_k):
        raise RuntimeError("basis data mati")
    monkeypatch.setitem(o["oto"].KEBUTUHAN, "ambil_barang", rusak)
    await o["oto"].sesudah_dokumen("sales_orders", "so_live")      # tidak melempar
    r = await o["oto"].job_sapuan()
    assert any("basis data mati" in g for g in r["gagal"]), "kegagalannya dilaporkan, pemicu lain tetap jalan"
    monkeypatch.setattr(doc_events, "PENDENGAR", [lambda *_a: 1 / 0])
    assert await doc_events.catat_kejadian("sales_order", {**dok, "updated_at": "x"}, "status", "confirmed", "picked")
