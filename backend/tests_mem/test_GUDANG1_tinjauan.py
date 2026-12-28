"""GUDANG-1, putaran sesudah ditinjau — butir uang (1, 5, 6, 7, 12, 13), akses (3, 4), dan opname (11).

Butir 2 (harga diisi bersamaan dengan potong, koreksi, kirim, …) ada di `test_GUDANG1_harga_bersamaan.py`."""
from __future__ import annotations

import asyncio

import pytest

from pembantu_bsk import uid
from test_GUDANG1_harga_bersamaan import AKTOR, _isi_langsung, _potong, _siap
from test_GUDANG1_harga_pokok import URL, _isi, _jurnal, _kain, _kepala, _kosong, _pt, _rekon

pytestmark = pytest.mark.anyio


async def _batal(klien, h, did):
    r = await klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "salah ketik harganya"})
    assert r.status_code == 200, r.text
    return r.json()["batal"]


async def _perbaiki(db, ent, rid, ongkos, keluar=None):
    """Satu perbaikan intern sampai diterima, lewat pintunya."""
    from services import repair_order_service as ros
    r = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
    ro = {"id": uid("rep"), "number": uid("PRB"), "kind": "perbaikan", "partner_type": "internal", "entity_id": ent, "status": "sent", "reason": "uji",
          "cost": {"basis": "lumpsum", "rate": ongkos}, "created_by": "Uji", "created_at": r["created_at"], "status_history": [],
          "lines": [{"roll_id": rid, "roll_no": r["roll_no"], "product_id": r["product_id"], "qty": r["length_remaining"], "qty_sent": r["length_remaining"],
                     "unit": "yard", "grade": "A", "grade_before": "A", "lot": r.get("lot", ""), "lot_before": r.get("lot", ""), "warehouse_id": r["warehouse_id"]}]}
    await db.repair_orders.insert_one(dict(ro))
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "wip", "repair_open": ro["id"], "bucket_ref": {"type": "repair", "id": ro["id"]}}})
    return await ros.receive(ro["id"], {"lines": [{"roll_id": rid, "qty_out": keluar or r["length_remaining"], "grade": "A"}], "actual_cost": ongkos}, AKTOR)


async def test_1_ongkos_perbaikan_tidak_dihitung_dua_kali(klien, db, sesi):
    """Contoh peninjau: dua roll 100 yard, satu pernah diperbaiki Rp 100.000, harga barangnya Rp 10.000 → stok = buku = Rp 2.100.000."""
    ent, pid, wid, rid = await _siap(db)
    dua, = await _kosong(db, ent, pid, 1, sisa=100, warehouse_id=wid)
    awal = (await _rekon(ent))["gl_balance"]
    await _perbaiki(db, ent, rid, 100_000)
    h = await _kepala(sesi, ent)
    b, = (await klien.get(URL, headers=h)).json()["items"]
    assert (b["roll"], b["ongkos"]) == (2, 100_000), b
    r = (await _isi(klien, h, pid, 10_000)).json()
    assert (r["roll"], r["nilai"], r["dokumen"][0]["ongkos"]) == (2, 2_000_000, 100_000), r
    harga = {x["id"]: (x["unit_cost"], x["cost_missing"]) async for x in db.inventory_rolls.find({"id": {"$in": [rid, dua]}})}
    assert harga == {rid: (11_000, False), dua: (10_000, False)}
    rek = await _rekon(ent)
    assert rek["gl_balance"] - awal == 2_100_000 and abs(rek["difference"]) < 1, rek
    b = await _batal(klien, h, r["dokumen"][0]["id"])     # yang dibatalkan harga barangnya; ongkosnya tetap di roll dan di buku
    assert b["nilai"] == 2_000_000 and abs((await _rekon(ent))["difference"]) < 1
    assert (await db.inventory_rolls.find_one({"id": rid}))["unit_cost"] == 1_000
    assert (await klien.get(URL, headers=h)).json()["items"][0]["ongkos"] == 100_000


@pytest.mark.parametrize("sebab", ["perbaikan_menyusut", "biaya_masuk"])
async def test_1b_jurnal_selalu_tambahan_nilainya(klien, db, sesi, sebab):
    from services import gl_service as gl
    ent, pid, wid, rid = await _siap(db)
    if sebab == "perbaikan_menyusut":
        await _perbaiki(db, ent, rid, 77_777, keluar=93.7)
    else:       # biaya masuk 1.234,5 per yard sudah dibukukan ke persediaan; harga barangnya belum
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {"unit_cost": 1_234.5, "landed_cost_total": 123_450}})
        await gl._insert_entry(lines=gl._balanced_pair("1-1300", "2-1100", 123_450.0, "uji"), description="uji", date="", source_type="landed_cost",
                               source_id=uid("lc"), entity_id=ent, created_by="uji")
    assert abs((await _rekon(ent))["difference"]) < 1
    h = await _kepala(sesi, ent)
    r = await _isi(klien, h, pid, 9_999.99)
    assert r.status_code == 200 and r.json()["roll"] == 1, r.text
    assert abs((await _rekon(ent))["difference"]) < 0.02
    await _batal(klien, h, r.json()["dokumen"][0]["id"])
    assert abs((await _rekon(ent))["difference"]) < 0.02


async def test_1c_harga_lengkap_bukan_ongkos(db):
    """Roll yang harganya sudah lengkap (mis. dibeli dari PT lain) tidak muncul lagi, walau tandanya tertinggal dari pemilik lama."""
    from services import harga_pokok_roll as hpr
    ent, pid, wid, rid = await _siap(db)
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"unit_cost": 15_000, "base_unit_cost": 15_000}})
    assert (await hpr.ringkas([ent]))["total"] == 0


async def test_5_batal_membawa_potongannya(klien, db, sesi):
    from services import gl_service as gl
    ent, pid, wid, rid = await _siap(db)
    h = await _kepala(sesi, ent)
    did = (await _isi(klien, h, pid, 100_000)).json()["dokumen"][0]["id"]
    await (await _potong(db, ent, pid, wid, rid))()         # 28 yard jadi roll sendiri, 2 yard susut (dijurnal)
    anak = await db.inventory_rolls.find_one({"parent_roll_id": rid})
    jual, = await _kosong(db, ent, pid, 1, sisa=0, awal=10, status="delivered", unit_cost=100_000, cost_missing=False, hpp_isi={"id": did, "harga": 100_000})
    await db.inventory_rolls.update_one({"id": rid}, {"$inc": {"length_remaining": -10}})     # 10 yard lagi sudah terkirim, HPP-nya dijurnal
    await gl._insert_entry(lines=gl._balanced_pair("5-1000", "1-1300", 1_000_000.0, "uji"), description="uji", date="", source_type="shipment_cogs",
                           source_id=uid("shp"), entity_id=ent, created_by="uji")
    assert abs((await _rekon(ent))["difference"]) < 1
    b = await _batal(klien, h, did)
    assert (b["jumlah_roll"], b["nilai"], b["keluar"]) == (2, 88 * 100_000, 12), b
    assert abs((await _rekon(ent))["difference"]) < 1
    assert (await db.inventory_rolls.find_one({"id": anak["id"]}))["unit_cost"] is None
    r = await _isi(klien, h, pid, 10_000)                     # diisi ulang: tidak ada yang tertinggal di harga yang salah
    assert r.json()["roll"] == 2 and abs((await _rekon(ent))["difference"]) < 1
    assert {x["unit_cost"] async for x in db.inventory_rolls.find({"product_id": pid, "id": {"$ne": jual}})} == {10_000}


async def test_5c_mati_saat_membatalkan_roll_yang_berubah(db, monkeypatch):
    """Rollnya dipotong tepat sebelum dibatalkan, lalu server mati sesudah harganya dikembalikan: yang dibalik tetap nilai saat itu."""
    from services import harga_pokok_roll as hpr, roll_cost_history as rch
    ent, pid, wid, rid = await _siap(db)
    did = (await _isi_langsung(ent, pid))["dokumen"][0]["id"]
    potong = await _potong(db, ent, pid, wid, rid)
    asli = hpr.UpdateOne

    class Mati(BaseException):
        pass

    async def mati(*a, **k):
        raise Mati()
    simpan, sudah = hpr._simpan, []

    async def sela(d, **k):          # niat batalnya tersimpan, lalu rollnya dipotong orang lain
        r = await simpan(d, **k)
        if k.get("status") == "membatalkan" and not sudah:
            sudah.append(1)
            await potong()
        return r
    monkeypatch.setattr(hpr, "_simpan", sela)
    monkeypatch.setattr(rch, "record_banyak", mati)
    with pytest.raises(Mati):
        await hpr.batalkan(ent, did, alasan="salah harga", actor=AKTOR)
    monkeypatch.undo()
    assert sudah and hpr.UpdateOne is asli
    await db.order_work_locks.delete_many({})
    await hpr.batalkan(ent, did, alasan="salah harga", actor=AKTOR)
    assert abs((await _rekon(ent))["difference"]) < 1
    assert {x["unit_cost"] async for x in db.inventory_rolls.find({"product_id": pid})} == {None}


async def test_5b_kunci_kirim_sama_isinya_lain(klien, db, sesi):
    from fastapi import HTTPException
    from services import harga_pokok_roll as hpr
    ent, pid, wid, rid = await _siap(db)
    k = uid("k")

    async def kirim(harga):
        return await hpr.isi(ent, [{"product_ids": [pid], "satuan": "yard", "nama": "x", "harga": harga}], dilihat_pada="", kunci=k, actor=AKTOR)
    did = (await kirim(1_000))["dokumen"][0]["id"]
    assert (await kirim(1_000))["dokumen"][0]["id"] == did      # kiriman ulang yang sama tetap satu isian
    with pytest.raises(HTTPException):
        await kirim(1_200)
    await _batal(klien, await _kepala(sesi, ent), did)
    with pytest.raises(HTTPException):
        await kirim(1_000)


async def test_6_mutu_menurut_rollnya(klien, db, sesi):
    ent, pid, wid, rid = await _siap(db)
    bs, = await _kosong(db, ent, pid, 1, sisa=50, warehouse_id=wid, grade="BS")
    await _kosong(db, ent, pid, 1, sisa=10, warehouse_id=wid, unit_cost=8_000, base_unit_cost=8_000, cost_missing=False)    # dasar usulan
    h = await _kepala(sesi, ent)
    k = {x["mutu"]: x for x in (await klien.get(URL, headers=h)).json()["items"]}
    assert {m: (x["roll"], x["panjang"], x["usulan"]["harga"]) for m, x in k.items()} == {"": (1, 100, 8_000), "BS": (1, 50, 0)}
    assert "BS" in k["BS"]["warna"] and k["BS"]["id"] != k[""]["id"]
    roll_bs = (await klien.get(f"{URL}/roll", headers=h, params={"product_ids": pid, "satuan": "yard", "mutu": "BS"})).json()
    assert [x["id"] for x in roll_bs["items"]] == [bs]
    r = await _isi(klien, h, pid, 10_000)
    assert r.json()["roll"] == 1 and (await db.inventory_rolls.find_one({"id": bs}))["unit_cost"] is None
    badan = {"kelompok": [{"product_ids": [pid], "satuan": "yard", "mutu": m, "nama": "x", "harga": 500} for m in ("", "BS")]}
    r = await klien.post(URL, headers={**h, "Idempotency-Key": uid("k")}, json=badan)
    assert r.status_code == 200 and r.json()["roll"] == 1 and (await db.inventory_rolls.find_one({"id": bs}))["unit_cost"] == 500


async def test_7_satu_saringan_roll_tanpa_harga(klien, db, sesi):
    """Harga Pokok Stok, pengingatnya, dan Tutup Buku menyebut jumlah yang sama; roll retur yang sudah diputus bisa diisi."""
    from services import gl_service as gl
    ent, pid, wid, rid = await _siap(db)
    retur = {"via": "return", "ref_id": "sret"}
    selesai, = await _kosong(db, ent, pid, 1, unit_cost=0, acquired=retur, return_intake={"state": "valued"})
    for isi in ({"status": "quarantine", "acquired": retur, "return_intake": {"state": "received"}}, {"acquired": retur, "grade_impairment_amount": 54_000},
                {"acquired": retur, "writeoff_unit_cost": 18_000, "status": "damaged"}, {"bs_nilai": {"id": "x"}}):
        await _kosong(db, ent, pid, 1, **{"unit_cost": 0, **isi})
    beli, = await _kosong(db, ent, pid, 1, acquired={"via": "inbound", "ref_id": "po"})
    h = await _kepala(sesi, ent)
    ringkas = (await klien.get(f"{URL}/ringkas", headers=h)).json()
    daftar = (await klien.get(URL, headers=h)).json()
    buku = (await klien.get("/api/gl/zero-cost-rolls", headers=h)).json()["in_stock"]
    drift = (await gl.inventory_drift_explain(ent) if hasattr(gl, "inventory_drift_explain") else (await klien.get(f"/api/gl/inventory-drift-explain?entity_id={ent}", headers=h)).json())
    assert (ringkas["total"], ringkas["dari_dokumen"], daftar["roll_total"]) == (2, 1, 2)
    assert buku["total"] == drift["zero_cost_rolls"]["count"] == 3 and {x["roll_id"] for x in buku["items"]} == {rid, selesai, beli}
    assert (await _isi(klien, h, pid, 7_000)).json()["roll"] == 2


async def test_12_tambah_stok_menunggu_finance(klien, db, sesi):
    ent, pid, wid, rid = await _siap(db)
    await db.products.update_one({"id": pid}, {"$set": {"cost_price": 5_000, "standard_cost": 6_000}})
    h = await _kepala(sesi, ent)
    badan = {"product_id": pid, "warehouse_id": wid, "quantity": 10, "unit": "yard", "lot": "LOT 1", "grade": "A", "owner_entity_id": ent}
    r = await klien.post("/api/inventory/initial-stock", headers=h, json=badan)
    assert r.status_code == 200, r.text
    x = await db.inventory_rolls.find_one({"id": r.json()["roll_id"]})
    assert (x["unit_cost"], x["cost_missing"]) == (None, True) and abs((await _rekon(ent))["difference"]) < 1
    assert (await klien.post("/api/inventory/initial-stock", headers=h, json={**badan, "unit_cost": 7_000})).status_code == 400
    assert (await _isi(klien, h, pid, 7_000)).json()["roll"] == 2 and abs((await _rekon(ent))["difference"]) < 1


async def test_13_draf_bmm_lama_harga_ikut_barangnya(db):
    from services import manual_receipt_service as mrs
    ent, pid, wid, rid = await _siap(db)
    lain = await _kain(db)
    baris = {"line_id": "ln1", "product_id": pid, "lot": "L", "grade": "A", "unit": "yard", "lengths": [10]}
    lama = {"lines": [{**baris, "unit_cost": 12_000}]}
    badan = lambda **k: {"warehouse_id": wid, "date": "", "lines": [{**baris, **k}]}  # noqa: E731
    tetap = await mrs._normalisasi(badan(), ent, lama=lama)
    ganti = await mrs._normalisasi(badan(product_id=lain), ent, lama=lama)
    assert tetap["lines"][0]["unit_cost"] == 12_000 and ganti["lines"][0]["unit_cost"] is None


async def test_terhenti_menahan_pengisian(klien, db, sesi):
    """Perbaikan yang servernya mati di tengah menyimpan harga lama di rencananya: harga tidak diisi sebelum itu tuntas."""
    from datetime import datetime, timedelta, timezone
    ent, pid, wid, rid = await _siap(db)
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    await db.repair_orders.insert_one({"id": uid("rep"), "number": "PRB-9", "entity_id": ent, "status": "sent", "saga_lock": {
        "action": "repair_receive", "token": "t", "started_at": lalu, "detak": lalu}})
    r = await _isi(klien, await _kepala(sesi, ent), pid, 1_000)
    assert r.status_code == 409 and "PRB-9" in r.json()["detail"]["message"], r.text


# ─── Akses ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _peran_turunan(db, dasar, izin, nama):
    """Peran kustom turunan `dasar`, seperti tersimpan sebelum `costing.set` ada."""
    rid = uid("peran")
    await db.custom_roles.insert_one({"id": rid, "label": nama, "base_role": dasar, "active": True, "levels": {}, "traits": {}})
    await db.permission_settings.update_one({"id": "default"}, {"$set": {f"matrix.{rid}": izin}})
    return rid


@pytest.mark.parametrize("mati", ["", "izin", "audit"])
async def test_3_costing_set_tidak_ikut_peran_dasar(db, klien, monkeypatch, mati):
    import bootstrap as bs
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    lihat = {"costing": ["view"], "inventory": ["view"]}
    gudang = await _peran_turunan(db, "admin", {**lihat, "product": ["view"]}, f"Kepala Gudang {mati}")
    sempit = await _peran_turunan(db, "finance", dict(lihat), f"Pembaca HPP {mati}")
    salinan = await _peran_turunan(db, "finance", {**m["finance"], "costing": ["view"]}, f"Salinan Finance {mati}")
    terlanjur = await _peran_turunan(db, "admin", {**lihat, "costing": ["view", "set"]}, f"Terlanjur {mati}")
    await db.permission_settings.update_one({"id": "default"}, {"$set": {f"matrix.{r}.costing": ["view"] for r in ("admin", "finance")} | {
        f"defaults_applied.{r}.costing": ["view"] for r in ("admin", "finance")}})
    await db.system_settings.update_one({"scope": "__migrations__"}, {"$unset": {k: "" for k in (
        "gudang1_harga_pokok", "gudang1_harga_pokok_2", "gudang1_harga_pokok_2_rencana")}}, upsert=True)
    await db.audit_logs.delete_many({"action": "permission_migrated"})

    async def naik():
        await bs.sync_permission_modules()
        return await bs.migrate_gudang1_harga_pokok()
    if mati:
        class Mati(BaseException):
            pass

        async def berhenti(*a, **k):
            raise Mati()
        import dependencies
        import access_modules
        if mati == "izin":
            monkeypatch.setattr(access_modules, "levels_of", lambda *a: (_ for _ in ()).throw(Mati()))
        else:
            monkeypatch.setattr(dependencies, "audit", berhenti)
        with pytest.raises(Mati):
            await naik()
        monkeypatch.undo()
    await naik()
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert {n: "set" in m[r]["costing"] for n, r in (("gudang", gudang), ("sempit", sempit), ("salinan", salinan), ("terlanjur", terlanjur), ("finance", "finance"))} == {
        "gudang": False, "sempit": False, "salinan": True, "terlanjur": False, "finance": True}
    j, = await db.audit_logs.find({"action": "permission_migrated"}).to_list(None)
    assert f"Salinan Finance {mati}" in str(j) and f"Terlanjur {mati}" in str(j)
    # keputusan Admin sesudahnya bertahan
    await db.permission_settings.update_one({"id": "default"}, {"$set": {f"matrix.{gudang}.costing": ["view", "set"], f"matrix.{salinan}.costing": ["view"]}})
    await naik()
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert (m[gudang]["costing"], m[salinan]["costing"]) == (["view", "set"], ["view"])


async def test_4_unduhan_hanya_daftar_gudang_yang_lintas_pt(klien, db, sesi, akun):
    """Kepala menu gudang tidak membuka daftar penjualan atau pembelian PT yang tidak ditugaskan; berkas latar daftar gudang bisa diambil."""
    from services.lingkup_gudang import UNDUHAN_GUDANG
    a, b = await _pt(False), await _pt(False)
    pid, wid = await _kain(db), uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji", "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": []})
    for e in (a, b):
        await _kosong(db, e, pid, 1, warehouse_id=wid)
        await db.sales_orders.insert_one({"id": uid("so"), "number": f"SO-{e}", "entity_id": e, "status": "confirmed", "customer_name": "Rahasia", "items": [], "created_at": "2026-12-01"})
    orang = await akun("warehouse_admin", entitas=[a])
    biasa = await sesi(orang, entitas=a)

    async def lihat(dataset, lingkup=""):
        h = {**biasa, **({"X-Lingkup-Kerja": lingkup} if lingkup else {})}
        r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "limit": 100, "entity_scope": "active"})
        return r.status_code, (r.json().get("total") if r.status_code == 200 else r.text[:300])
    for ds in ("sales_orders", "sales_order_items", "sales_finance", "purchase_orders", "makloon_orders", "supplier_contracts"):
        dasar = await lihat(ds)
        assert dasar[0] == 403 or ds not in UNDUHAN_GUDANG
        assert await lihat(ds, "gudang") == dasar and await lihat(ds, f"gudang:{b}") == dasar, ds
    assert (await lihat("inventory_rolls"))[1] == 1 and (await lihat("inventory_rolls", "gudang"))[1] >= 2
    h = {**biasa, "X-Lingkup-Kerja": "gudang"}
    j = await klien.post("/api/export-center/jobs", headers=h, json={"dataset": "inventory_rolls", "format": "csv"})
    assert j.status_code == 200, j.text
    # basis data tiruan tidak mengenal `$unset` di pipeline, jadi berkasnya ditaruh di sini; yang diuji haknya saat mengunduh
    from routers.export_center import EXPORT_DIR
    await asyncio.sleep(0.2)
    berkas = EXPORT_DIR / f"{j.json()['id']}.csv"
    berkas.parent.mkdir(parents=True, exist_ok=True)
    berkas.write_text("uji")
    await db.export_jobs.update_one({"id": j.json()["id"]}, {"$set": {"status": "done", "file_path": str(berkas)}})
    assert (await klien.get(f"/api/export-center/jobs/{j.json()['id']}/download", headers=biasa)).status_code == 200
    # hak yang dicabut sesudahnya tetap menutup berkasnya
    await db.users.update_one({"id": orang["id"]}, {"$set": {"role": "sales"}})
    from services import lingkup_gudang as lg
    pts, _ = await lg.pt_unduhan(await db.users.find_one({"id": orang["id"]}, {"_id": 0}), {"dataset": "inventory_rolls", "lingkup_gudang": {"gudang": None}})
    assert pts == [a]
    berkas.unlink()


async def test_11_opname_tidak_menebak_pt(klien, db, sesi):
    a, b = await _pt(False), await _pt(False)
    pid = await _kain(db)
    khusus, bersama, kosong = uid("wh"), uid("wh"), uid("wh")
    dasar = {"active": True, "is_active": True, "zones": []}
    await db.warehouses.insert_many([{**dasar, "id": khusus, "name": "Khusus B", "sharing_mode": "dedicated", "entity_ids": [b]},
                                     {**dasar, "id": bersama, "name": "Bersama", "sharing_mode": "shared", "entity_ids": []},
                                     {**dasar, "id": kosong, "name": "Kosong", "sharing_mode": "shared", "entity_ids": []}])
    await _kosong(db, b, pid, 1, warehouse_id=bersama)
    h = {**await sesi("admin@kainnusantara.id", entitas="all"), "X-Lingkup-Kerja": "gudang"}

    async def buat(wid, lingkup="gudang"):
        r = await klien.post("/api/cycle-count/sessions", headers={**h, "X-Lingkup-Kerja": lingkup, "Idempotency-Key": uid("k")}, json={"warehouse_id": wid, "name": uid("opn")})
        assert r.status_code == 200, r.text
        return r.json()
    k, s, z, p = await buat(khusus), await buat(bersama), await buat(kosong), await buat(bersama, f"gudang:{a}")
    assert (k["entity_id"], k.get("gudang_bersama")) == (b, None) and s["gudang_bersama"] and (p["entity_id"], p.get("gudang_bersama")) == (a, None)

    async def daftar(pt):
        r = await klien.get("/api/cycle-count/sessions", headers={**h, "X-Lingkup-Kerja": f"gudang:{pt}" if pt else "gudang"})
        return {x["id"]: x for x in r.json()}
    semua, untuk_b, untuk_a = await daftar(""), await daftar(b), await daftar(a)
    assert {k["id"], s["id"], z["id"], p["id"]} <= set(semua) and semua[s["id"]]["work_entity_name"] == "Gudang bersama"
    assert {k["id"], s["id"]} <= set(untuk_b) and not {z["id"], p["id"]} & set(untuk_b)
    assert p["id"] in untuk_a and not {k["id"], s["id"], z["id"]} & set(untuk_a)
