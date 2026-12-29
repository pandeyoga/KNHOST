"""GUDANG-2 (T-40) — Susunan gudang: menaruh dan memindah roll, mengubah susunan, dan mencari letak barang.

Gudang bersama berisi roll dua PT. Yang diuji = pintu yang dipakai layar dan HP (`POST /inventory/putaway`, `PUT /warehouses/{id}/structure`).

* R1  roll yang raknya dikosongkan dengan "" (bukan null) tetap bisa ditaruh.
* R2  roll yang sedang dipindah ke gudang lain tidak bisa ditaruh atau dipindah raknya; yang sudah dikirim juga tidak, juga bila ditekan dua kali.
* R3  roll milik PT di luar penugasan tidak bisa dipindah; petugas gudang (semua PT) bisa.
* R4  dua orang mengubah susunan dari tampilan yang sama: yang kedua diberi tahu, perubahan yang pertama tidak hilang.
* R5  bin dihapus tepat saat roll ditaruh ke sana: rollnya tidak tertinggal di alamat yang sudah tidak ada.
* R6  dua orang menaruh ke tempat terakhir di satu bin: hanya satu yang masuk.
* R7  letak barang: jumlah per alamat, juga yang belum punya rak, hanya PT yang boleh dilihat.
* R8  antrean berhalaman tidak menyalakan pita "isi layar belum lengkap".
* R10 satu kedatangan: rollnya yang belum punya rak terkumpul di bawah nomor dokumennya, dan bisa disaring.
* R11 isi rak tiap gudang (memilih gudang selama bilah atas menampilkan semuanya): kosong, tanpa rak, dan alamat yang sudah tidak ada terbedakan.
* R12 letak rak di denah: disimpan, tidak ikut terhapus oleh pengirim yang tidak mengenalnya, bisa dikembalikan ke otomatis, dan isi yang tidak sah dibuang.
* R13 saran rak: rak pemeriksaan tidak disarankan lebih dulu untuk roll biasa.
* R19 kode rak yang diganti sistem berjejak sebelum diganti, dan bisa dikembalikan dari jejaknya tanpa ditimpa lagi.
* R20 rak tanpa kode di susunan tidak menghapus kode di rollnya; kode yang diganti selagi versi lama terpasang menyusul saat server menyala.
* R9  jumlah isi bin sama dengan jumlah rollnya, per satuan, dan membawa nomor susunan.
"""
from __future__ import annotations

import asyncio
import copy

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
WH = "wh_gd2"
KAIN = "prod_gd2"


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


def _pesan(r):
    d = r.json()["detail"]
    return d["message"] if isinstance(d, dict) else d


def _zona():
    def bin_(k, cap=None):
        return {"id": f"b_{k}", "code": k.upper(), "capacity_rolls": cap}
    return [{"id": "z1", "name": "Zona W", "racks": [
        {"id": "r1", "name": "Lemari W01", "levels": [{"id": "l1", "name": "Rak 1", "bins": [bin_("w1", 5), bin_("w2", 1), bin_("w3")]},
                                                      {"id": "l2", "name": "Rak 2", "bins": [bin_("w4")]}]}]},
            {"id": "z2", "name": "Zona K", "racks": [{"id": "r2", "name": "Lemari K01", "levels": [{"id": "l3", "name": "Rak 1", "bins": [bin_("k1")]}]}]}]


@pytest.fixture
async def uji(klien, db, akun, sesi, peran_tanpa_acuan):
    await db.warehouses.delete_many({"id": WH})
    await db.inventory_rolls.delete_many({"product_id": KAIN})
    await db.bin_locks.delete_many({})
    await db.location_migrations.delete_many({"warehouse_id": WH})
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Rak", "code": "GD2", "active": True, "is_active": True, "sharing_mode": "shared",
                                    "entity_ids": [], "city": "Bandung", "zones": _zona()})
    await db.products.update_one({"id": KAIN}, {"$set": {"id": KAIN, "sku": "GD2-1", "name": "Kain Letak", "base_unit": "yard", "status": "active"}}, upsert=True)

    async def roll(i, **isi):
        d = {"id": f"gd2_{i}", "roll_no": f"GD2-{i}", "product_id": KAIN, "lot": "LOT-1", "owner_entity_id": KSC, "warehouse_id": WH, "status": "available",
             "length_initial": 40.0, "length_remaining": 40.0, "unit": "yard", "grade": "A", "bin_id": None, "bin_code": "", "created_at": now_iso(), **isi}
        await db.inventory_rolls.insert_one(d)
        return d["id"]
    kustom = await peran_tanpa_acuan({"inventory": ["view", "update"], "warehouse": ["view", "update"], "wms": ["view"], "product": ["view"], "field_visibility": ["rak"]})

    async def orang(peran, ents):
        return {**await sesi(await akun(peran, entitas=ents)), "X-Entity-Id": ents[0], "X-Lingkup-Kerja": "gudang"}
    return {"roll": roll, "admin": await orang("admin", (KSC, KANDA)), "kepala": await orang("warehouse_admin", (KSC,)),
            "petugas": await orang("warehouse", (KSC,)), "kustom": await orang(kustom, (KANDA,))}


async def _taruh(klien, h, rid, bin_id, **isi):
    return await klien.post("/api/inventory/putaway", headers=h, json={"roll_id": rid, "bin_id": bin_id, **isi})


async def test_R1_rak_dikosongkan_dengan_teks_kosong(klien, db, uji):
    rid = await uji["roll"]("kosong", bin_id="")
    _ok(await _taruh(klien, uji["petugas"], rid, "b_w1"))
    assert (await db.inventory_rolls.find_one({"id": rid}))["bin_id"] == "b_w1"


async def test_R2_roll_dalam_perpindahan_atau_dikirim_tidak_dipindah_raknya(klien, db, uji):
    gerak = await uji["roll"]("gerak", bin_id="b_w3", bin_code="W3", active_movement={"type": "putaway", "id": "pa1", "number": "PA-0001"})
    jalan = await uji["roll"]("jalan", bin_id="b_w3", bin_code="W3", status="in_transit_sales")
    habis = await uji["roll"]("habis", bin_id="b_w3", bin_code="W3", status="consumed", length_remaining=0.0)
    for rid, kata in ((gerak, "PA-0001"), (jalan, "perjalanan"), (habis, "tidak bisa ditempatkan")):
        for _ in range(3):   # penolakan tidak menyimpan keadaan apa pun yang meloloskan tekanan berikutnya
            r = await _taruh(klien, uji["admin"], rid, "b_w4")
            assert r.status_code in (400, 409) and kata in _pesan(r), r.text
        assert (await db.inventory_rolls.find_one({"id": rid}))["bin_id"] == "b_w3"


async def test_R3_pt_di_luar_penugasan(klien, db, uji):
    rid, milik = await uji["roll"]("ksc"), await uji["roll"]("kanda", owner_entity_id=KANDA)
    r = await _taruh(klien, uji["kustom"], rid, "b_w1")
    assert r.status_code == 403, r.text
    assert (await db.inventory_rolls.find_one({"id": rid}))["bin_id"] is None
    _ok(await _taruh(klien, uji["kustom"], milik, "b_w1"))
    lain = await uji["roll"]("kanda2", owner_entity_id=KANDA)
    _ok(await _taruh(klien, uji["petugas"], lain, "b_w1"))   # petugas gudang: semua PT di gudangnya


async def _lokasi(klien, h):
    return _ok(await klien.get(f"/api/warehouses/{WH}/locations", headers=h))


async def test_R4_dua_orang_mengubah_susunan(klien, db, uji):
    a, b = await _lokasi(klien, uji["admin"]), await _lokasi(klien, uji["kepala"])
    za, zb = copy.deepcopy(a["zones"]), copy.deepcopy(b["zones"])
    za[0]["racks"].append({"id": "r9", "name": "Lemari W02", "levels": [{"id": "l9", "name": "Rak 1", "bins": [{"id": "b_w9", "code": "W9"}]}]})
    zb[1]["name"] = "Zona Rajut"
    _ok(await klien.put(f"/api/warehouses/{WH}/structure", headers=uji["admin"], json={"zones": za, "rev": a["rev"]}))
    for _ in range(2):
        r = await klien.put(f"/api/warehouses/{WH}/structure", headers=uji["kepala"], json={"zones": zb, "rev": b["rev"]})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "SUSUNAN_BERUBAH", r.text
    kini = await _lokasi(klien, uji["kepala"])
    assert [x["name"] for x in kini["zones"][0]["racks"]] == ["Lemari W01", "Lemari W02"]
    kini["zones"][1]["name"] = "Zona Rajut"
    _ok(await klien.put(f"/api/warehouses/{WH}/structure", headers=uji["kepala"], json={"zones": kini["zones"], "rev": kini["rev"]}))
    akhir = await _lokasi(klien, uji["admin"])
    assert akhir["zones"][1]["name"] == "Zona Rajut" and len(akhir["zones"][0]["racks"]) == 2 and akhir["rev"] != kini["rev"]


async def test_R4b_serentak_tanpa_nomor_susunan_pun_tidak_saling_menimpa(klien, db, uji):
    """Layar lama yang belum membawa nomor susunan: dua simpanan di detik yang sama, yang kalah diberi tahu, bukan ditimpa diam-diam."""
    from services import location_service as ls
    dasar = (await db.warehouses.find_one({"id": WH}))["zones"]

    def tambah(n):
        z = copy.deepcopy(dasar)
        z[1]["racks"].append({"id": f"rk{n}", "name": f"Lemari K1{n}", "levels": [{"id": f"lk{n}", "name": "Rak 1", "bins": [{"id": f"b_n{n}", "code": f"N{n}"}]}]})
        return z
    asli = ls._migration_changes

    async def lambat(*a, **k):
        await asyncio.sleep(0.05)
        return await asli(*a, **k)
    ls._migration_changes = lambat
    try:
        hasil = await asyncio.gather(*(ls.save_warehouse_structure(WH, tambah(n), actor_name="Uji") for n in (1, 2)), return_exceptions=True)
    finally:
        ls._migration_changes = asli
    kalah = [x for x in hasil if isinstance(x, Exception)]
    assert len(kalah) == 1 and getattr(kalah[0], "status_code", 0) == 409, hasil


async def test_R5_bin_dihapus_saat_roll_ditaruh(klien, db, uji):
    from services import location_service as ls
    from services import placement_rules as pr
    rid = await uji["roll"]("balap")
    asli = pr.acquire_bin_lock

    async def dihapus_dulu(bin_id, *a, **k):
        if bin_id == "b_w4":   # orang lain menghapus binnya tepat sebelum kuncinya didapat
            z = (await db.warehouses.find_one({"id": WH}))["zones"]
            if z[0]["racks"][0]["levels"][1]["bins"]:
                z[0]["racks"][0]["levels"][1]["bins"] = []
                pr.acquire_bin_lock = asli
                await ls.save_warehouse_structure(WH, z, actor_name="Orang lain")
                pr.acquire_bin_lock = dihapus_dulu
        return await asli(bin_id, *a, **k)
    pr.acquire_bin_lock = dihapus_dulu
    try:
        r = await _taruh(klien, uji["admin"], rid, "b_w4")
    finally:
        pr.acquire_bin_lock = asli
    assert r.status_code == 409 and "W4" in _pesan(r), r.text
    assert not (await db.inventory_rolls.find_one({"id": rid}))["bin_id"]
    assert await db.bin_locks.count_documents({}) == 0


async def test_R5b_hapus_bin_yang_sedang_diisi_ditolak(klien, db, uji):
    from services import placement_rules as pr
    z = (await db.warehouses.find_one({"id": WH}))["zones"]
    z[0]["racks"][0]["levels"][1]["bins"] = []
    await pr.acquire_bin_lock("b_w4", "orang lain")
    r = await klien.put(f"/api/warehouses/{WH}/structure", headers=uji["admin"], json={"zones": z})
    assert r.status_code == 409, r.text
    assert len((await db.warehouses.find_one({"id": WH}))["zones"][0]["racks"][0]["levels"][1]["bins"]) == 1
    await pr.release_bin_lock("b_w4")
    _ok(await klien.put(f"/api/warehouses/{WH}/structure", headers=uji["admin"], json={"zones": z}))
    assert await db.bin_locks.count_documents({}) == 0


async def test_R6_tempat_terakhir_diperebutkan(klien, db, uji):
    ids = [await uji["roll"](f"rebut{i}") for i in range(2)]
    hasil = await asyncio.gather(*(_taruh(klien, uji[s], r, "b_w2") for s, r in zip(("admin", "petugas"), ids)))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text for r in hasil]
    assert await db.inventory_rolls.count_documents({"bin_id": "b_w2"}) == 1


async def test_R7_letak_barang(klien, db, uji):
    for i, isi in enumerate(({"bin_id": "b_w1", "bin_code": "W1"}, {"bin_id": "b_w1", "bin_code": "W1"}, {"bin_id": "b_k1", "bin_code": "K1", "owner_entity_id": KANDA},
                             {}, {"bin_id": ""}, {"bin_id": "b_w1", "status": "consumed", "length_remaining": 0.0})):
        await uji["roll"](f"letak{i}", **isi)
    p = {"level": "address", "warehouse_id": WH, "q": "kain letak"}
    j = _ok(await klien.get("/api/inventory/roll-groups", headers=uji["petugas"], params=p))
    assert {(g["bin_id"], g["roll_count"]) for g in j["groups"]} == {("b_w1", 2), ("b_k1", 1), ("", 2)}
    assert j["roll_total"] == 5 and all(g["warehouse_id"] == WH for g in j["groups"])
    j = _ok(await klien.get("/api/inventory/roll-groups", headers=uji["kustom"], params=p))
    assert {(g["bin_id"], g["roll_count"]) for g in j["groups"]} == {("b_k1", 1)}
    j = _ok(await klien.get("/api/inventory/roll-groups", headers=uji["petugas"], params={**p, "q": "GD2-letak3"}))
    assert [(g["bin_id"], g["roll_count"]) for g in j["groups"]] == [("", 1)]


async def test_R8_antrean_berhalaman_tidak_disebut_terpotong(klien, db, uji):
    await db.inventory_rolls.insert_many([{"id": f"gd2_antre_{i}", "roll_no": f"GD2A-{i:03d}", "product_id": KAIN, "owner_entity_id": KSC, "warehouse_id": WH,
                                           "status": "available", "length_remaining": 5.0, "unit": "yard", "bin_id": None} for i in range(130)])
    r = await klien.get("/api/inventory/putaway/queue", headers=uji["admin"], params={"warehouse_id": WH, "limit": 100})
    j = _ok(r)
    assert j["total"] == 130 and len(j["rolls"]) == 100 and j["truncated"] is True
    assert "x-data-terpotong" not in {k.lower() for k in r.headers}
    dua = _ok(await klien.get("/api/inventory/putaway/queue", headers=uji["admin"], params={"warehouse_id": WH, "limit": 100, "skip": 100}))
    assert len({x["id"] for x in j["rolls"] + dua["rolls"]}) == 130


async def test_R9_isi_bin_sama_dengan_rollnya(klien, db, uji):
    await uji["roll"]("i1", bin_id="b_w1")
    await uji["roll"]("i2", bin_id="b_w1", owner_entity_id=KANDA, length_remaining=12.5)
    await uji["roll"]("i3", bin_id="b_w1", unit="kg", length_remaining=20.25)
    await uji["roll"]("i4", bin_id="b_hilang")
    await uji["roll"]("i5")
    j = await _lokasi(klien, uji["petugas"])
    b = {x["bin_id"]: x for x in j["bins"]}
    assert b["b_w1"]["roll_count"] == 3 and b["b_w1"]["occupied_by_unit"] == {"yard": 52.5, "kg": 20.25} and b["b_w1"]["utilization"] == 60.0
    assert b["b_w3"]["roll_count"] == 0 and j["orphan"]["rolls"] == 1 and j["unassigned"]["rolls"] == 1 and j["binned_rolls"] == 3
    assert isinstance(j["rev"], int)


async def test_R10_satu_kedatangan(klien, db, uji):
    await db.goods_receipts.insert_one({"id": "grn_gd2", "number": "KSC/GRN-GD2", "entity_id": KSC})
    await db.makloon_orders.insert_one({"id": "mko_gd2", "mko_number": "KANDA/MKO-GD2", "entity_id": KANDA})
    for i in range(3):
        await uji["roll"](f"datang{i}", grn_id="grn_gd2", acquired={"via": "inbound", "ref_id": "po_x"}, created_at="2026-12-28T0%d:00:00" % i)
    await uji["roll"]("datang_sudah", grn_id="grn_gd2", acquired={"via": "inbound", "ref_id": "po_x"}, bin_id="b_w1")
    await uji["roll"]("mitra", owner_entity_id=KANDA, acquired={"via": "subcon_receipt", "ref_id": "mko_gd2"}, created_at="2026-12-27T01:00:00")
    await uji["roll"]("awal", acquired={"via": "initial", "ref_id": "STOK_AWAL"})
    j = _ok(await klien.get("/api/inventory/putaway/arrivals", headers=uji["petugas"], params={"warehouse_id": WH}))["items"]
    assert [(x["nomor"], x["roll"]) for x in j] == [("KSC/GRN-GD2", 3), ("KANDA/MKO-GD2", 1)] and all(x["jenis"] for x in j)
    r = _ok(await klien.get("/api/inventory/rolls", headers=uji["petugas"], params={"page": 1, "page_size": 50, "warehouse_id": WH, "bin_id": "", "scope": "physical", "asal": "grn_gd2"}))
    assert {x["id"] for x in r["items"]} == {"gd2_datang0", "gd2_datang1", "gd2_datang2"}
    satu = _ok(await klien.get("/api/inventory/putaway/arrivals", headers=uji["kustom"], params={"warehouse_id": WH}))["items"]
    assert [x["nomor"] for x in satu] == ["KANDA/MKO-GD2"]   # hanya PT penugasannya
    await db.goods_receipts.delete_one({"id": "grn_gd2"})
    await db.makloon_orders.delete_one({"id": "mko_gd2"})


async def test_R11_isi_rak_tiap_gudang(klien, db, uji):
    await db.warehouses.insert_one({"id": "wh_gd2_b", "name": "Gudang Tanpa Rak", "code": "GD2B", "active": True, "sharing_mode": "shared", "entity_ids": [], "zones": []})
    await uji["roll"]("a", bin_id="b_w1")
    await uji["roll"]("b", bin_id="b_w1", owner_entity_id=KANDA)
    await uji["roll"]("c")
    await uji["roll"]("d", bin_id="b_hilang")
    try:
        rows = {x["id"]: x for x in _ok(await klien.get("/api/warehouses/isi-rak", headers=uji["petugas"]))["items"]}
        w = rows[WH]
        assert (w["rak_terisi"], w["rak_total"], w["roll_total"], w["roll_belum_dirak"], w["roll_tak_terdaftar"]) == (1, 5, 4, 2, 1), w
        assert (rows["wh_gd2_b"]["rak_total"], rows["wh_gd2_b"]["roll_total"]) == (0, 0)
    finally:
        await db.warehouses.delete_one({"id": "wh_gd2_b"})


async def test_R12_letak_di_denah(klien, db, uji):
    async def simpan(h=None, tanda=None, **ubah):
        j = _ok(await klien.get(f"/api/warehouses/{WH}/locations", headers=uji["kepala"]))
        z = j["zones"]
        for rk in (rk for x in z for rk in x["racks"]):
            rk.pop("pos", None)   # seperti pengirim lama
            if rk["id"] in ubah:
                rk["pos"] = ubah[rk["id"]]
        return await klien.put(f"/api/warehouses/{WH}/structure", headers=h or uji["kepala"], json={"zones": z, "rev": j["rev"], **({} if tanda is None else {"tanda": tanda})})

    async def letak():
        j = _ok(await klien.get(f"/api/warehouses/{WH}/locations", headers=uji["petugas"]))
        return {rk["id"]: rk.get("pos") for x in j["zones"] for rk in x["racks"]}, j["tanda"]
    await uji["roll"]("isi", bin_id="b_w1")
    _ok(await simpan(r1={"x": 3, "y": 5}, tanda=[{"nama": "Pintu masuk", "x": 0, "y": 9}, {"nama": "", "x": 1, "y": 1}, {"nama": "Luar", "x": 99, "y": 1}]))   # tanpa alasan: rollnya tidak berpindah alamat
    pos, tanda = await letak()
    assert pos == {"r1": {"x": 3, "y": 5}, "r2": None} and [(t["nama"], t["x"], t["y"]) for t in tanda] == [("Pintu masuk", 0, 9)] and tanda[0]["id"]
    _ok(await simpan(r2={"x": 1, "y": 1}))
    pos, tanda = await letak()
    assert pos == {"r1": {"x": 3, "y": 5}, "r2": {"x": 1, "y": 1}} and len(tanda) == 1
    for buruk in ({"x": -1, "y": 2}, {"x": 1.5, "y": 2}, {"x": "1", "y": 2}, {"x": True, "y": 2}, {"x": 1}, "A", {"x": 1, "y": 9999}):
        _ok(await simpan(r2=buruk))
        assert (await letak())[0]["r2"] is None
    _ok(await simpan(r1=None))
    assert (await letak())[0]["r1"] is None
    assert (await simpan(h=uji["petugas"], r1={"x": 1, "y": 1})).status_code == 403   # menggeser rak = mengubah susunan: Admin Gudang
    assert (await db.inventory_rolls.find_one({"id": "gd2_isi"}))["bin_id"] == "b_w1"


async def test_R13_rak_pemeriksaan_saran_terakhir(klien, db, uji):
    z = _zona()
    z[1]["function"] = "qc"
    await db.warehouses.update_one({"id": WH}, {"$set": {"zones": z}})
    await uji["roll"]("sama", bin_id="b_k1")   # barang dan lot yang sama kebetulan ada di rak pemeriksaan
    r = await uji["roll"]("baru")
    s = _ok(await klien.get("/api/inventory/putaway/suggest", headers=uji["petugas"], params={"roll_id": r}))["suggestions"]
    assert [x["bin_id"] for x in s][-1] == "b_k1" and len(s) == 5


async def _simpan_susunan(klien, h, ubah, **isi):
    j = _ok(await klien.get(f"/api/warehouses/{WH}/locations", headers=h))
    ubah(j["zones"])
    return await klien.put(f"/api/warehouses/{WH}/structure", headers=h, json={"zones": j["zones"], "rev": j["rev"], **isi})


def _bin(zones, bid):
    return next(b for z in zones for rk in z["racks"] for lv in rk["levels"] for b in lv["bins"] if b["id"] == bid)


async def test_R14_kode_rak_diganti_ikut_di_roll(klien, db, uji):
    from services import location_service as ls
    for i, b in (("a", "b_w1"), ("b", "b_w1"), ("c", "b_w2")):
        await uji["roll"](i, bin_id=b, bin_code=b[2:].upper())
    await db.cycle_count_sessions.insert_many([
        {"id": f"cc_gd2_{st}", "warehouse_id": WH, "status": st, "items": [{"id": "i1", "bin_id": "b_w1", "bin_code": "W1"}, {"id": "i2", "bin_id": "b_w2", "bin_code": "W2"}]} for st in ("open", "approved")])
    await db.manual_receipts.insert_one({"id": "bmm_gd2", "warehouse_id": WH, "status": "draft", "lines": [{"line_id": "x", "bin_id": "b_w1", "bin_code": "W1"}]})
    try:
        assert (await _simpan_susunan(klien, uji["kepala"], lambda z: _bin(z, "b_w1").update(code="G-77"))).status_code == 200
        kode = {r["id"]: r["bin_code"] async for r in db.inventory_rolls.find({"product_id": KAIN})}
        assert kode == {"gd2_a": "G-77", "gd2_b": "G-77", "gd2_c": "W2"}
        cc = {d["status"]: [x["bin_code"] for x in d["items"]] async for d in db.cycle_count_sessions.find({"warehouse_id": WH})}
        assert cc == {"open": ["G-77", "W2"], "approved": ["W1", "W2"]}   # opname yang sudah selesai = riwayat
        assert (await db.manual_receipts.find_one({"id": "bmm_gd2"}))["lines"][0]["bin_code"] == "G-77"
        g = _ok(await klien.get("/api/inventory/roll-groups", headers=uji["petugas"], params={"level": "address", "warehouse_id": WH, "q": "GD2-a"}))["groups"]
        assert g[0]["bin_code"] == "G-77"
        w = await db.warehouses.find_one({"id": WH})
        assert w["kode_rak_rev"] == w["zones_rev"]
        # data lama yang kodenya sudah telanjur berbeda ikut dibetulkan sekali, lalu tidak disentuh lagi
        await db.inventory_rolls.update_one({"id": "gd2_c"}, {"$set": {"bin_code": "KODE LAMA"}})
        await db.warehouses.update_one({"id": WH}, {"$unset": {"kode_rak_rev": ""}})
        assert (await ls.sapu_kode_rak())["roll"] == 1 and (await db.inventory_rolls.find_one({"id": "gd2_c"}))["bin_code"] == "W2"
        assert (await ls.sapu_kode_rak())["gudang"] == 0
    finally:
        await db.cycle_count_sessions.delete_many({"warehouse_id": WH})
        await db.manual_receipts.delete_many({"warehouse_id": WH})


async def test_R15_susunan_lama_dan_spasi_kode(klien, db, uji):
    """Susunan lama (kotak langsung di rak): bentuknya yang dirapikan layar bukan perpindahan. Kode dirapikan spasinya, dan kembar walau beda spasi ditolak."""
    z = _zona()
    for zn in z:
        for rk in zn["racks"]:
            rk["bins"] = [b for lv in rk.pop("levels") for b in lv["bins"]]
    await db.warehouses.update_one({"id": WH}, {"$set": {"zones": z}})
    await uji["roll"]("isi", bin_id="b_w1", bin_code="W1")

    def tingkat(zones, geser=False):
        for zn in zones:
            for rk in zn["racks"]:
                rk["levels"] = [{"id": f"{rk['id']}_lv1", "name": "Tingkat 1", "bins": rk.pop("bins")}]
        zones[0]["racks"][0]["pos"] = {"x": 2, "y": 1}
    assert (await _simpan_susunan(klien, uji["kepala"], tingkat)).status_code == 200   # tanpa ditanya alasan
    r = await _simpan_susunan(klien, uji["kepala"], lambda q: _bin(q, "b_w2").update(code="  W 1 "))
    assert r.status_code == 400 and "dipakai dua kali" in _pesan(r)
    assert (await _simpan_susunan(klien, uji["kepala"], lambda q: _bin(q, "b_w2").update(code="  G  02 "))).status_code == 200
    assert _bin((await db.warehouses.find_one({"id": WH}))["zones"], "b_w2")["code"] == "G 02"
    assert (await _simpan_susunan(klien, uji["kepala"], lambda q: _bin(q, "b_w2").update(code="   "))).status_code == 400


async def test_R16_alasan_menyebut_paling_banyak_lima_rak(klien, db, uji):
    z = _zona()
    z[0]["racks"][0]["levels"][0]["bins"] = [{"id": f"b_m{i}", "code": f"M{i}"} for i in range(40)]
    await db.warehouses.update_one({"id": WH}, {"$set": {"zones": z}})
    for i in range(40):
        await uji["roll"](f"m{i}", bin_id=f"b_m{i}")

    def pindah(q):
        q[1]["racks"][0]["levels"][0]["bins"] += q[0]["racks"][0]["levels"][0]["bins"]
        q[0]["racks"][0]["levels"][0]["bins"] = []
    r = await _simpan_susunan(klien, uji["kepala"], pindah)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LOCATION_MIGRATION_REASON"
    assert "dan 35 rak lagi" in _pesan(r) and len(_pesan(r)) < 900
    assert (await _simpan_susunan(klien, uji["kepala"], pindah, migration_reason="gudang ditata ulang")).status_code == 200


async def test_R17_kedatangan_minta_izin_melihat_gudang(klien, db, uji, akun, sesi, peran_tanpa_acuan):
    peran = await peran_tanpa_acuan({"product": ["view"]})
    h = {**await sesi(await akun(peran, entitas=(KSC,))), "X-Entity-Id": KSC}
    for alamat in ("/api/inventory/putaway/arrivals", "/api/warehouses/isi-rak"):
        assert (await klien.get(alamat, headers=h, params={"warehouse_id": WH})).status_code == 403



async def test_R18_unduhan_sama_dengan_layar(klien, db, uji):
    """Unduhan "Belum punya rak" dan isi satu rak: roll terkirim dan yang kembali ke pemasok tidak ikut, kata cari dan pilihan kedatangan ikut."""
    await uji["roll"]("ada1", grn_id="grn_x1")
    await uji["roll"]("ada2", owner_entity_id=KANDA)
    await uji["roll"]("kirim", status="delivered", grn_id="grn_x1")
    await uji["roll"]("pemasok", status="returned_supplier")
    await uji["roll"]("habis", length_remaining=0.0)
    await uji["roll"]("dirak", bin_id="b_w1", bin_code="W1")
    await uji["roll"]("dirak_kirim", bin_id="b_w1", bin_code="W1", status="delivered")

    async def unduh(rak, cari="", asal=""):
        r = await klien.post("/api/export-center/preview", headers=uji["admin"], json={
            "limit": 200, "dataset": "inventory_rolls", "columns": ["roll_no"], "screen_filter": "roll_di_gudang" + (f":{asal}" if asal else ""), **({"search": cari} if cari else {}),
            "filter": {"op": "and", "items": [{"field": "warehouse_id", "cmp": "eq", "value": WH}, {"field": "bin_id", "cmp": "eq", "value": rak} if rak else {"field": "bin_id", "cmp": "empty"}]}})
        assert r.status_code == 200, r.text[:300]
        berkas = {b["roll_no"] for b in r.json()["rows"]}
        layar = _ok(await klien.get("/api/inventory/rolls", headers=uji["admin"], params={"page": 1, "page_size": 100, "warehouse_id": WH, "bin_id": rak, "scope": "physical", **({"q": cari} if cari else {}), **({"asal": asal} if asal else {})}))["items"]
        assert berkas == {x["roll_no"] for x in layar}, (berkas, layar)
        return berkas
    assert await unduh("") == {"GD2-ada1", "GD2-ada2"}
    assert await unduh("", asal="grn_x1") == {"GD2-ada1"}
    assert await unduh("", cari="ada2") == {"GD2-ada2"}
    assert await unduh("b_w1") == {"GD2-dirak"}


async def _kode(db):
    return {r["id"][4:]: r.get("bin_code", "tak ada") async for r in db.inventory_rolls.find({"product_id": KAIN})}


async def test_R19_jejak_kode_rak_dan_pengembaliannya(klien, db, uji, monkeypatch):
    from services import location_service as ls
    for i, k in (("a", "LAMA-1"), ("b", "W1"), ("c", None), ("d", "")):
        await uji["roll"](i, bin_id="b_w1", bin_code=k)
    await uji["roll"]("e", bin_id="b_w2", bin_code="W2")
    await uji["roll"]("f", bin_id="b_w1")
    await db.inventory_rolls.update_one({"id": "gd2_f"}, {"$unset": {"bin_code": ""}})
    await db.cycle_count_sessions.insert_one({"id": "cc_gd2", "warehouse_id": WH, "status": "open", "items": [{"id": "i1", "bin_id": "b_w2", "bin_code": "W2"}, {"id": "i2", "bin_id": "b_w1"}]})
    awal = await _kode(db)
    q = {"warehouse_id": WH, "jenis": "kode_rak"}
    try:
        with monkeypatch.context() as m:   # mati sesudah jejaknya ditulis: jejaknya lengkap, kodenya belum ada yang berubah
            async def mati(*_a, **_k):
                raise RuntimeError("mati")
            m.setattr(ls, "_ganti_kode", mati)
            with pytest.raises(RuntimeError):
                await ls.sapu_kode_rak(penyalaan=True)
        assert await _kode(db) == awal and await db.location_migrations.count_documents(q) == 5
        await db.location_migrations.delete_many(q)
        hasil = await ls.sapu_kode_rak(penyalaan=True)
        assert hasil["roll"] == 4 and set((await _kode(db)).values()) == {"W1", "W2"}
        jejak = await db.location_migrations.find(q).to_list(None)
        assert {(j["koleksi"], j["bin_id"], j["kode_lama"], j["tanpa_kolom"], j["kode_baru"], j["jumlah"]) for j in jejak} == {
            ("inventory_rolls", "b_w1", "LAMA-1", False, "W1", 1), ("inventory_rolls", "b_w1", None, False, "W1", 1), ("inventory_rolls", "b_w1", "", False, "W1", 1),
            ("inventory_rolls", "b_w1", None, True, "W1", 1), ("cycle_count_sessions", "b_w1", None, True, "W1", 1)}
        assert {(j["by"], j["jalan"], bool(j["at"])) for j in jejak} == {("penyalaan pertama", hasil["jalan"], True)}
        # roll yang sesudah itu dipindah rak tidak ikut dikembalikan
        await db.inventory_rolls.update_one({"id": "gd2_d"}, {"$set": {"bin_id": "b_w3", "bin_code": "W3"}})
        assert await ls.kembalikan_kode_rak(hasil["jalan"], "Admin Uji", WH) == 3
        assert await _kode(db) == {**awal, "d": "W3"}
        assert "bin_code" not in (await db.cycle_count_sessions.find_one({"id": "cc_gd2"}))["items"][1]
        assert (await db.location_migrations.find_one(q))["dikembalikan_oleh"] == "Admin Uji"
        assert await ls.kembalikan_kode_rak(hasil["jalan"], "Admin Uji") == 0
        # tidak ditimpa lagi oleh penyalaan berikutnya maupun simpanan susunan yang tidak menyentuh kodenya; lepas saat kode rak itu diganti
        await ls.sapu_kode_rak(penyalaan=True)
        assert (await _simpan_susunan(klien, uji["kepala"], lambda z: _bin(z, "b_w2").update(code="G-02"))).status_code == 200
        assert await _kode(db) == {**awal, "d": "W3", "e": "G-02"}
        assert (await _simpan_susunan(klien, uji["kepala"], lambda z: _bin(z, "b_w1").update(code="G-01"))).status_code == 200
        assert await _kode(db) == {"a": "G-01", "b": "G-01", "c": "G-01", "d": "W3", "e": "G-02", "f": "G-01"}
        nama = (await db.location_migrations.find_one({**q, "kode_baru": "G-01"}))["by"]
        assert nama and nama not in ("sistem", "penyalaan pertama")
    finally:
        await db.cycle_count_sessions.delete_many({"warehouse_id": WH})


async def test_R20_rak_tanpa_kode_dan_kode_yang_diganti_versi_lama(db, uji, caplog):
    from services import location_service as ls
    for i, b in (("a", "b_w1"), ("b", "b_w1"), ("c", "b_w2")):
        await uji["roll"](i, bin_id=b, bin_code=b[2:].upper())
    await ls.sapu_kode_rak()
    z = _zona()
    _bin(z, "b_w1")["code"], _bin(z, "b_w2")["code"] = "", "VERSI-LAMA"
    await db.warehouses.update_one({"id": WH}, {"$set": {"zones": z}})   # versi lama tidak menaikkan nomornya
    assert (await ls.sapu_kode_rak())["roll"] == 0
    with caplog.at_level("WARNING"):
        assert (await ls.sapu_kode_rak(penyalaan=True))["roll"] == 1
    assert await _kode(db) == {"a": "W1", "b": "W1", "c": "VERSI-LAMA"}
    assert any(WH in x.getMessage() and "2 roll" in x.getMessage() for x in caplog.records)
    assert (await db.location_migrations.find_one({"warehouse_id": WH}))["by"] == "penyalaan server"
