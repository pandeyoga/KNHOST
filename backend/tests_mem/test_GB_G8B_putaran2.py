"""G8-B — tugas mengikuti keadaan dokumennya sendiri: data besar, penerima nonaktif, perkiraan yang pulih, dan tagihan yang dibayar."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    from services import tugas_otomatis as oto
    d = {"oto": oto}
    for nama, peran in (("ani", "sales"), ("budi", "sales"), ("gudang", "warehouse"), ("rekan", "warehouse"), ("lain", "warehouse"),
                        ("mgr", "manager"), ("fin", "finance")):
        d[nama] = await akun(peran)
        await db.users.update_one({"id": d[nama]["id"]}, {"$set": {"name": nama.title()}})
        d[f"h_{nama}"] = await sesi(d[nama])
    for nama, wh in (("gudang", "wh_1"), ("rekan", "wh_1"), ("lain", "wh_2")):
        await db.users.update_one({"id": d[nama]["id"]}, {"$set": {"location_warehouse_ids": [wh]}})
    await db.warehouses.insert_many([{"id": "wh_1", "name": "Gudang Satu"}, {"id": "wh_2", "name": "Gudang Dua"}])
    await db.customers.insert_one({"id": "cust_p", "name": "Toko Putri", "entity_id": KSC, "assigned_sales_id": d["ani"]["id"]})
    return d


async def _tugas(db, doc_id, **q):
    return await db.todo_tasks.find({"doc_ref.id": doc_id, **q}, {"_id": 0}).sort("created_at", 1).to_list(50)


async def _so(db, sid, wh="wh_1"):
    await db.sales_orders.insert_one({"id": sid, "number": f"KSC/{sid}", "status": "confirmed", "entity_id": KSC, "customer_id": "cust_p",
                                      "customer_name": "Toko Putri"})
    await db.wms_tasks.insert_one({"id": f"wt_{sid}", "flow_type": "outbound", "order_id": sid, "order_number": f"KSC/{sid}", "entity_id": KSC,
                                   "warehouse_id": wh, "status": "created", "quantity": 10, "picked_qty": 0,
                                   "created_at": "2026-12-01T00:00:00+00:00"})


# ── penutupan berdasarkan bukti dokumennya ──────────────────────────────────────────────────────────────────────────
async def test_seribu_seratus_pesanan_tidak_menutup_yang_belum_dikerjakan(o, db):
    n = 1100
    await db.sales_orders.insert_many([{"id": f"b{i}", "number": f"KSC/B{i}", "status": "confirmed", "entity_id": KSC} for i in range(n)])
    await db.wms_tasks.insert_many([{"id": f"wb{i}", "flow_type": "outbound", "order_id": f"b{i}", "order_number": f"KSC/B{i}", "entity_id": KSC,
                                     "warehouse_id": "wh_1", "warehouse_name": "Gudang Satu", "status": "created", "quantity": 1, "picked_qty": 0,
                                     "created_at": f"2026-11-{i % 28 + 1:02d}T00:00:00+00:00"} for i in range(n)])
    r = await o["oto"].selaras("ambil_barang")
    assert r["dibuat"] == n, "semua pesanan yang menunggu mendapat tugasnya"
    assert await o["oto"].selaras("ambil_barang") == {"dibuat": 0, "ditutup": 0}
    await db.wms_tasks.update_one({"id": "wb7"}, {"$set": {"status": "packing", "picked_qty": 1}})
    assert await o["oto"].selaras("ambil_barang") == {"dibuat": 0, "ditutup": 1}
    assert (await _tugas(db, "b7"))[0]["status"] == "selesai"
    assert await db.todo_tasks.count_documents({"aturan": "ambil_barang", "status": "terbuka"}) == n - 1
    await db.wms_tasks.delete_many({"id": {"$regex": "^wb"}})
    await db.todo_tasks.delete_many({"doc_ref.id": {"$regex": "^b"}})


async def test_yang_terlewat_di_daftar_dibaca_ulang_sebelum_ditutup(o, db, monkeypatch):
    await _so(db, "so_ragu")
    await o["oto"].selaras("ambil_barang", ["so_ragu"])
    asli = o["oto"].KEBUTUHAN["ambil_barang"]

    async def pincang(ids):   # daftar penuhnya tidak memuat pesanan ini, dokumennya sendiri masih menunggu
        return [] if ids is None else await asli(ids)
    monkeypatch.setitem(o["oto"].KEBUTUHAN, "ambil_barang", pincang)
    assert (await o["oto"].selaras("ambil_barang"))["ditutup"] == 0
    (t,) = await _tugas(db, "so_ragu")
    assert t["status"] == "terbuka"


async def test_gudang_yang_ramai_tidak_menghitung_dua_kali(klien, o, db, kepala_admin):
    from services import kotak_kerja_service as kks
    n = 230
    for i in range(n):
        await _so(db, f"r{i}")
    await db.wms_tasks.insert_one({"id": "wt_tua", "flow_type": "inbound", "po_id": "", "entity_id": KSC, "warehouse_id": "wh_1", "status": "receiving",
                                   "quantity": 5, "created_at": "2026-10-01T00:00:00+00:00", "updated_at": "2026-10-01T00:00:00+00:00"})
    await o["oto"].selaras("ambil_barang")
    kks._MEJA_DIMUAT.clear()
    j = (await klien.get("/api/kerja/kotak", headers=o["h_gudang"], params={"tunggu_meja": True})).json()
    q = {x["id"]: x for x in j["queues"]}
    sisa = await db.todo_tasks.count_documents({"aturan": "ambil_barang", "status": "terbuka", "assignee_id": "", "tim_gudang_id": "wh_1"})
    assert q["tugas_saya"]["count"] == sisa >= n > len(q["tugas_saya"]["rows"]), "baris yang tampil dibatasi, jumlahnya tetap benar"
    assert [x["ref_id"] for x in q["tugas_wms"]["rows"]] == ["wt_tua"] and q["tugas_wms"]["count"] == 1, "yang terlama tetap tampil; tugasnya tidak dihitung lagi"
    j = (await klien.get("/api/kerja/kotak", headers=kepala_admin, params={"tunggu_meja": True})).json()
    q = {x["id"]: x for x in j["queues"]}
    assert q["tugas_saya"]["count"] == 0 and q["tugas_wms"]["count"] > n, "pengawas: tugas timnya di Tim saya, antrean gudangnya tetap tampil"
    await db.wms_tasks.delete_many({"id": {"$regex": "^wt_(r|tua)"}})
    await db.todo_tasks.delete_many({"doc_ref.id": {"$regex": "^r[0-9]"}})


async def test_sapuan_tidak_membaca_satu_satu(o, db, monkeypatch):
    """Banyak kueri sapuan tidak ikut naik dengan banyak tugas yang sudah ada."""
    for i in range(30):
        await _so(db, f"q{i}")
    await o["oto"].selaras("ambil_barang")
    n = {"kueri": 0}
    asli = type(db.todo_tasks).find

    def hitung(self, *a, **k):
        n["kueri"] += 1
        return asli(self, *a, **k)
    monkeypatch.setattr(type(db.todo_tasks), "find", hitung)
    assert await o["oto"].selaras("ambil_barang") == {"dibuat": 0, "ditutup": 0}
    assert n["kueri"] < 15, n
    await db.wms_tasks.delete_many({"id": {"$regex": "^wt_q"}})


# ── penerima nonaktif ───────────────────────────────────────────────────────────────────────────────────────────────
async def test_penerima_nonaktif_tugas_kembali_atau_ditandai(klien, o, db, akun, sesi):
    keluar = await akun("warehouse")
    await db.users.update_one({"id": keluar["id"]}, {"$set": {"name": "Hendra", "location_warehouse_ids": ["wh_1"]}})
    await _so(db, "so_keluar")
    await o["oto"].selaras("ambil_barang", ["so_keluar"])
    (t,) = await _tugas(db, "so_keluar")
    assert (await klien.post(f"/api/todo/tasks/{t['id']}/ambil", headers=await sesi(keluar))).status_code == 200
    m = (await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={"title": "Rapikan rak", "assignee_id": keluar["id"]})).json()
    await db.special_orders.insert_one({"id": "od_k", "number": "KSC/OD-K", "entity_id": KSC, "status": "in_production", "customer_id": "cust_k",
                                        "customer_name": "Toko K", "sales_id": keluar["id"], "created_by_id": keluar["id"],
                                        "perkiraan": {"tanggal": "2027-01-10", "mundur": {"dari": "2027-01-05", "ke": "2027-01-10"}}})
    await db.users.update_one({"id": keluar["id"]}, {"$set": {"status": "inactive"}})
    for _ in range(3):
        await o["oto"].job_sapuan()
    (t,) = await _tugas(db, "so_keluar")
    assert (t["assignee_id"], t["tim_izin"], t["status"]) == ("", "wms.scan", "terbuka"), "tugas otomatis kembali ke timnya"
    assert t["id"] in [x["id"] for x in (await klien.get("/api/todo/tasks", headers=o["h_gudang"], params={"page_size": 100})).json()["items"]]
    for tampil in ("dibuat", "tim"):
        items = (await klien.get("/api/todo/tasks", headers=o["h_mgr"], params={"tampil": tampil, "page_size": 100})).json()["items"]
        assert next(x for x in items if x["id"] == m["id"])["penerima_nonaktif"] is True
    j = (await klien.get("/api/kerja/kotak", headers=o["h_mgr"], params={"tab": "minta"})).json()
    b = next(r for q in j["queues"] for r in q["rows"] if r["ref_id"] == m["id"])
    assert "penerimanya sudah tidak aktif, teruskan" in b["subtitle"] and b["action"] == "Teruskan"
    kabar = await db.notifications.find({"recipient_user": o["mgr"]["id"], "ref": {"$regex": f"nonaktif.*{m['id']}"}}).to_list(10)
    assert len(kabar) == 1, "pemberinya dikabari sekali"


# ── perkiraan yang pulih ────────────────────────────────────────────────────────────────────────────────────────────
async def _kira(db, oid, tanggal, mundur=None):
    await db.special_orders.update_one({"id": oid}, {"$set": {"perkiraan": {"tanggal": tanggal, "mundur": mundur or {},
                                                                            "dihitung_at": "2026-12-24T01:00:00+00:00"}}})


async def test_perkiraan_pulih(klien, o, db):
    for oid in ("od_a", "od_b"):
        await db.special_orders.insert_one({"id": oid, "number": f"KSC/{oid}", "entity_id": KSC, "status": "in_production", "customer_id": "cust_p",
                                            "customer_name": "Toko Putri", "sales_id": o["ani"]["id"], "created_by_id": o["ani"]["id"]})
        await _kira(db, oid, "2027-01-10", {"dari": "2027-01-05", "ke": "2027-01-10", "at": "2026-12-24T01:00:00+00:00"})
        await o["oto"].selaras("perkiraan_mundur", [oid])
    # belum dikabarkan → batal
    await _kira(db, "od_a", "2027-01-05")
    await o["oto"].selaras("perkiraan_mundur")
    (t,) = await _tugas(db, "od_a")
    assert (t["status"], t["done_by"]) == ("batal", "Ditutup sistem") and "sudah kembali" in t["alasan_batal"]
    # sudah dikabarkan → kabarkan tanggal yang benar
    (t,) = await _tugas(db, "od_b")
    assert (await klien.post(f"/api/todo/tasks/{t['id']}/selesai", headers=o["h_ani"])).status_code == 200
    await _kira(db, "od_b", "2027-01-05")
    for _ in range(2):
        await o["oto"].selaras("perkiraan_mundur")
    ts = await _tugas(db, "od_b")
    assert [x["status"] for x in ts] == ["selesai", "terbuka"]
    assert "5 Januari 2027" in ts[1]["title"] and "mundur" not in ts[1]["title"] and "10 Januari 2027" in ts[1]["note"]
    # tanggal yang sama pernah dikabarkan, berubah, lalu kembali lagi: tetap harus dikabarkan
    assert (await klien.post(f"/api/todo/tasks/{ts[1]['id']}/selesai", headers=o["h_ani"])).status_code == 200
    await _kira(db, "od_b", "2027-01-10", {"dari": "2027-01-05", "ke": "2027-01-10", "at": "2026-12-24T02:00:00+00:00"})
    await o["oto"].selaras("perkiraan_mundur")
    assert [x["status"] for x in await _tugas(db, "od_b")] == ["selesai", "selesai", "terbuka"]


async def test_hitung_ulang_yang_pulih_mengabari_pendengar(o, db, monkeypatch):
    from services import doc_events, special_order_perkiraan as sop
    terdengar = []
    monkeypatch.setattr(doc_events, "PENDENGAR", [lambda k, i: terdengar.append((k, i))])
    await _kira(db, "od_a", "2027-06-30", {"dari": "2027-01-05", "ke": "2027-06-30"})

    async def pulih(_od):
        return {"tanggal": "2027-01-05", "tahap": "x", "nama_tahap": "x", "pemegang": "", "terlambat": False, "lewat_hari": 0,
                "tahap_terlambat": [], "barang": [], "rencana": {}}
    monkeypatch.setattr(sop, "hitung", pulih)
    assert await sop.segarkan("od_a")
    assert ("special_orders", "od_a") in terdengar


# ── tagihan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tagihan(oid, tempo, sales):
    return {"order_id": oid, "customer_id": "cust_p", "entity_id": KSC, "overdue": 100, "hari_lewat": 4, "sales_id": sales, "sales_team": [],
            "tempo": tempo}


async def test_toko_yang_sudah_ditagih_tetap_ditagih_untuk_tagihan_lain(klien, o, db, monkeypatch):
    from services import ar_aging_service as ar, config_resolver as cr
    baris = [_tagihan("so_1", ["2026-12-01"], o["ani"]["id"])]

    async def palsu(*_a, **_k):
        return [dict(x) for x in baris]
    monkeypatch.setattr(ar, "piutang_per_pesanan", palsu)
    manual = [{**next(b for b in o["oto"].BAWAAN if b["pemicu"] == "faktur_lewat_tempo"), "selesai_bila": "manual"}]
    await cr.set_value(o["oto"].KUNCI, manual, actor="uji", reason="uji")

    async def selaras_lalu(n):
        await o["oto"].selaras("faktur_lewat_tempo")
        await o["oto"].selaras("faktur_lewat_tempo", ["cust_p"])
        ts = await _tugas(db, "cust_p")
        assert [x["status"] for x in ts] == ["selesai"] * (n - 1) + ["terbuka"], ts
        return ts[-1]

    async def tandai(t):
        assert (await klien.post(f"/api/todo/tasks/{t['id']}/selesai", headers=o["h_ani"])).status_code == 200
        await o["oto"].selaras("faktur_lewat_tempo")
        assert not await _tugas(db, "cust_p", status="terbuka"), "tagihan yang sama tidak ditugaskan lagi"
    await tandai(await selaras_lalu(1))
    baris[0]["tempo"] = ["2026-12-01", "2026-12-15"]                     # tempo berikutnya pesanan yang sama
    await tandai(await selaras_lalu(2))
    baris.append(_tagihan("so_2", ["2026-11-20"], o["ani"]["id"]))      # tagihan lain
    t = await selaras_lalu(3)
    baris.append(_tagihan("so_3", ["2026-12-20"], o["ani"]["id"]))      # menyusul selagi tugasnya terbuka: ikut dicakup
    await tandai(await selaras_lalu(3))
    assert t["id"] and "cakup" not in (await klien.get(f"/api/todo/tasks/{t['id']}", headers=o["h_ani"])).json()
    await cr.set_value(o["oto"].KUNCI, o["oto"].BAWAAN, actor="uji", reason="uji")


async def test_saldo_toko_berubah_langsung_menyamakan_tugas_tagihnya(o, db, monkeypatch):
    from services import ar_aging_service as ar, customer_balance_service as cbs, doc_events
    dibaca = []
    baris = [{**_tagihan("so_live", ["2026-12-01"], o["budi"]["id"]), "customer_id": "cust_live"}]
    await db.customers.insert_one({"id": "cust_live", "name": "Toko Live", "entity_id": KSC, "assigned_sales_id": o["budi"]["id"]})

    async def palsu(*_a, pelanggan=None, **_k):
        dibaca.append(pelanggan)
        return [dict(x) for x in baris]
    monkeypatch.setattr(ar, "piutang_per_pesanan", palsu)
    monkeypatch.setattr(o["oto"], "JEDA_TOKO", 0.01)
    monkeypatch.setattr(doc_events, "PENDENGAR", [])
    o["oto"].pasang()

    async def tunggu(status):
        for _ in range(1000):   # batas 20 detik: mesin uji yang sibuk membuat 2 detik terlalu pendek
            await asyncio.sleep(0.02)
            ts = await _tugas(db, "cust_live")
            if ts and ts[-1]["status"] == status:
                return ts
        raise AssertionError(f"tugas tagih tidak menjadi {status}: {await _tugas(db, 'cust_live')}")

    async def saldo(lewat):
        kosong = {k: 0 for k in cbs.FIELDS}
        await cbs._tulis({**kosong, "customer_id": "cust_live", "entity_id": KSC, "overdue_amount": lewat,
                          "oldest_due_date": "2026-12-01" if lewat else None, "overdue_as_of": "2026-12-24"})
    await saldo(100.0)
    await tunggu("terbuka")
    assert dibaca[-1] == {"cust_live"}, "hanya tokonya yang dihitung"
    baris.clear()
    await saldo(0.0)                      # kwitansi, koreksi, dan pembatalannya semua menulis saldo toko lewat pintu ini
    await tunggu("selesai")
    n = len(dibaca)
    await saldo(0.0)
    await asyncio.sleep(0.1)
    assert len(dibaca) == n, "saldo yang tidak berubah tidak memicu apa pun"


# ── meneruskan, menolak, ditutup sistem ─────────────────────────────────────────────────────────────────────────────
async def test_meneruskan_hanya_ke_yang_boleh_mengerjakan(klien, o, db):
    await _so(db, "so_terus")
    await o["oto"].selaras("ambil_barang", ["so_terus"])
    (t,) = await _tugas(db, "so_terus")

    async def terus(uid):
        r = await klien.post(f"/api/todo/tasks/{t['id']}/tugaskan", headers=o["h_mgr"], json={"assignee_id": uid})
        return r.status_code, str(r.json().get("detail") or "")
    assert await terus(o["ani"]["id"]) == (422, "Ani tidak memegang izin pekerjaan ini atau tidak bekerja di gudangnya. Pilih orang lain.")
    assert (await terus(o["lain"]["id"]))[0] == 422, "petugas gudang lain"
    r = await klien.get("/api/todo/people", headers=o["h_mgr"], params={"tugas_id": t["id"]})
    nama = {x["name"] for x in r.json()["items"]}
    assert {"Gudang", "Rekan"} <= nama and not nama & {"Ani", "Budi", "Lain"}, "pilihannya sama dengan yang diterima"
    assert (await terus(o["rekan"]["id"]))[0] == 200


async def test_yang_ditolak_tidak_bisa_ditandai_selesai(klien, o):
    t = (await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={"title": "Antar surat", "assignee_id": o["budi"]["id"]})).json()
    assert (await klien.post(f"/api/todo/tasks/{t['id']}/tolak", headers=o["h_budi"], json={"alasan": "Cuti"})).status_code == 200
    r = await klien.post(f"/api/todo/tasks/{t['id']}/selesai", headers=o["h_budi"])
    assert r.status_code == 409 and "sudah Anda tolak" in r.json()["detail"]


# ── kanal terarsip, percakapan gaji ─────────────────────────────────────────────────────────────────────────────────
async def test_kanal_terarsip_hanya_bisa_dibaca(klien, o, db):
    await db.kerja_kanal.insert_one({"id": "knl_x", "nama": "Lama", "entity_id": KSC, "cakupan": "orang", "anggota_ids": [o["mgr"]["id"]],
                                     "lokasi_ids": [], "peran_ids": [], "arsip": True, "dibuat_oleh_id": o["mgr"]["id"]})
    assert (await klien.get("/api/kerja/obrolan/kanal/knl_x", headers=o["h_mgr"])).status_code == 200
    r = await klien.post("/api/kerja/obrolan/kanal/knl_x", headers=o["h_mgr"], data={"teks": "halo"})
    assert r.status_code == 409 and "diarsipkan" in r.json()["detail"]


async def test_percakapan_gaji_tidak_ke_asisten(o):
    from types import SimpleNamespace

    from services import ai_provider, asisten_kerja
    from services.config_resolver import set_value
    ai_provider.set_test_provider(SimpleNamespace(name="tiruan"))
    await set_value("ai.enabled", True, actor="uji", reason="uji")
    mgr = {**o["mgr"], "role": "manager"}
    assert await asisten_kerja.siap(mgr, {"tipe": "sales_order", "id": "x", "isi": {}})
    assert not await asisten_kerja.siap(mgr, {"tipe": "payroll_run", "id": "x", "isi": {}})
    assert not await asisten_kerja.siap(mgr, {"tipe": "tugas", "id": "x", "isi": {"doc_ref": {"type": "payroll_run", "id": "p"}}})
    await set_value("ai.enabled", False, actor="uji", reason="uji")
    ai_provider.set_test_provider(None)
