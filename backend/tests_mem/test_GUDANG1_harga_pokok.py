"""GUDANG-1 (T-36, U08) — harga pokok roll yang belum berharga diisi Keuangan, sekaligus untuk satu artikel dan warna.

* U1  satu harga berlaku untuk semua roll kelompoknya; jurnal = nilai sisa; stok = buku; jejak nilai tiap roll.
* U2  selama saldo awal belum dicatat (atau mode adaptasi) tidak ada jurnal di sini: nilainya ikut saldo awal, sekali saja.
* U3  dua orang bersamaan: satu yang mengisi, yang lain diberi tahu; kiriman ulang yang sama = satu isian.
* U4  server mati di tengah banyak roll: diteruskan dari langkah tercatat, jurnalnya satu.
* U5  bulan buku hari ini tertutup → ditolak sebelum ada yang ditulis.
* U6  roll yang sudah terjual sebagian: hanya sisanya yang dinilai, bagian yang keluar disebut.
* U7  pembatalan: harga kembali kosong dengan nilai sisa SEKARANG; roll habis / berubah tetap; batal dua kali = satu.
* U8  izin: Finance dan Admin; MD, Manajer, dan orang gudang tidak; peran kustom lewat migrasi.
* U9  roll yang bukan urusan layar ini (pembelian, BS bernilai 0, PT lain) tidak ikut.
"""
from __future__ import annotations

import asyncio
import itertools
import uuid
from typing import Any, Dict, List

import pytest

from pembantu import pt_uji, tutup_periode
from pembantu_bsk import roll, uid

pytestmark = pytest.mark.anyio
URL = "/api/finance/harga-pokok"
_no = itertools.count(1)


async def _pt(saldo_awal: bool = True) -> str:
    """PT baru. `saldo_awal` = satu roll berharga sudah dicatat sebagai saldo awal persediaan, jadi pengisian berikutnya dijurnal."""
    from db import db
    from services import gl_service as gl
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"HPK{next(_no)}")
    invalidate_status_cache()
    if saldo_awal:
        await roll(db, e, length=50)
        await gl.post_inventory_opening_balance("uji", entity_ids=[e])
    return e


async def _kain(db, *, warna: str = "HITAM", templat: str = "", satuan: str = "yard", **isi) -> str:
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "name": f"Kain {pid} {warna}", "sku": pid.upper(), "base_unit": satuan, "status": "active",
                                  "template_id": templat or f"tpl_{pid}", "template_name": f"Kain {templat or pid}", "color_name": warna,
                                  "color_code": warna[:2], "harga_pokok": 0, **isi})
    return pid


async def _kosong(db, ent: str, pid: str, n: int = 1, *, sisa: float = 50, awal: float = 0, **isi) -> List[str]:
    """`n` roll stok awal tanpa harga pokok."""
    ids = [uid("roll") for _ in range(n)]
    await db.inventory_rolls.insert_many([{
        "id": i, "roll_no": f"R-{uuid.uuid4().hex[:12]}", "product_id": pid, "owner_entity_id": ent, "ownership_type": "internal", "warehouse_id": "wh_uji",
        "status": "available", "length_initial": awal or sisa, "length_remaining": sisa, "unit": "yard", "grade": "A", "unit_cost": None,
        "base_unit_cost": 0, "cost_missing": True, "acquired": {"via": "initial", "ref_id": "manual"}, "created_at": "2026-01-02T00:00:00+00:00",
        **isi} for i in ids])
    return ids


async def _kepala(sesi, ent: str, siapa: Any = "admin@kainnusantara.id") -> Dict[str, str]:
    return await sesi(siapa, entitas=ent)


async def _isi(klien, h, pid: str, harga: Any, *, kunci: str = "", pada: str = ""):
    return await klien.post(URL, headers={**h, "Idempotency-Key": kunci or uid("k")},
                            json={"dilihat_pada": pada, "kelompok": [{"product_ids": [pid], "satuan": "yard", "nama": "Kain uji", "harga": harga}]})


async def _rekon(ent: str) -> Dict[str, Any]:
    from services import gl_service as gl
    return (await gl.inventory_reconciliation([ent]))["rows"][0]


async def _jurnal(db, ent: str, jenis: str = "inventory_opening_cost") -> List[Dict[str, Any]]:
    return await db.journal_entries.find({"entity_id": ent, "source_type": jenis, "status": {"$ne": "void"}}, {"_id": 0}).to_list(None)


async def test_U1_satu_harga_semua_roll(klien, db, sesi):
    ent = await _pt()
    h = await _kepala(sesi, ent)
    pid = await _kain(db)
    ids = await _kosong(db, ent, pid, 230, sisa=40.5)
    d = (await klien.get(URL, headers=h)).json()
    assert (d["total"], d["roll_total"], d["dijurnal"]) == (1, 230, True), d
    b = d["items"][0]
    assert (b["warna"], b["roll"], b["panjang"], b["keluar"]) == ("HITAM", 230, round(230 * 40.5, 2), 0)
    r = await _isi(klien, h, pid, 12500.25)
    assert r.status_code == 200, r.text
    assert r.json()["roll"] == 230 and r.json()["dilewati"] == []
    rolls = await db.inventory_rolls.find({"id": {"$in": ids}}).to_list(None)
    assert {(x["unit_cost"], x["base_unit_cost"], x["cost_missing"]) for x in rolls} == {(12500.25, 12500.25, False)}
    (j,) = await _jurnal(db, ent)
    assert j["total_debit"] == pytest.approx(r.json()["nilai"]) == 116_439_829.90   # 230 × 506.260,13 (nilai per roll dibulatkan ke sen)
    assert {ln["account_code"]: round(ln["debit"] - ln["credit"], 2) for ln in j["lines"]} == {"1-1300": j["total_debit"], "3-2900": -j["total_debit"]}
    rek = await _rekon(ent)
    assert abs(rek["difference"]) < 1, rek
    assert await db.roll_cost_history.count_documents({"roll_id": {"$in": ids}, "reason": "pengisian_harga_pokok"}) == 230
    assert (await klien.get(URL, headers=h)).json()["total"] == 0
    riw = (await klien.get(f"{URL}/riwayat", headers=h)).json()["items"]
    assert [(x["jumlah_roll"], x["status"], x["dijurnal"]) for x in riw] == [(230, "selesai", True)]


async def test_U2_sebelum_saldo_awal_tanpa_jurnal(klien, db, sesi):
    from services import gl_service as gl
    ent = await _pt(saldo_awal=False)
    h, pid = await _kepala(sesi, ent), await _kain(db)
    await _kosong(db, ent, pid, 3, sisa=100)
    assert (await klien.get(URL, headers=h)).json()["dijurnal"] is False
    r = await _isi(klien, h, pid, 10_000)
    assert r.status_code == 200, r.text
    assert await _jurnal(db, ent) == [] and r.json()["dokumen"][0]["dijurnal"] is False
    await gl.post_inventory_opening_balance("uji", entity_ids=[ent])
    assert abs((await _rekon(ent))["difference"]) < 1
    # pembatalan sesudah saldo awal dicatat: nilainya sudah masuk buku, jadi dibalik dengan jurnal
    did = r.json()["dokumen"][0]["id"]
    b = await klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "salah harga"})
    assert b.status_code == 200, b.text
    assert len(await _jurnal(db, ent, "inventory_opening_cost_reversal")) == 1
    assert abs((await _rekon(ent))["difference"]) < 1


async def test_U3_dua_orang_dan_kirim_ulang(klien, db, sesi, akun):
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    h2 = await _kepala(sesi, ent, await akun("finance", entitas=[ent]))
    ids = await _kosong(db, ent, pid, 20)
    a, b = await asyncio.gather(_isi(klien, h, pid, 10_000), _isi(klien, h2, pid, 20_000))
    assert sorted((a.status_code, b.status_code)) == [200, 200], (a.text, b.text)
    menang, kalah = (a.json(), b.json()) if a.json()["roll"] else (b.json(), a.json())
    assert (menang["roll"], kalah["roll"]) == (20, 0) and "sudah diisi" in kalah["dilewati"][0]["sebab"], (menang, kalah)
    assert len({x["unit_cost"] for x in await db.inventory_rolls.find({"id": {"$in": ids}}).to_list(None)}) == 1
    assert len(await _jurnal(db, ent)) == 1 and abs((await _rekon(ent))["difference"]) < 1
    pid2 = await _kain(db)
    await _kosong(db, ent, pid2, 5)
    k = uid("k")
    p, q = await asyncio.gather(*(_isi(klien, h, pid2, 9_000, kunci=k) for _ in range(2)))
    assert 200 in (p.status_code, q.status_code) and {p.status_code, q.status_code} <= {200, 409}, (p.text, q.text)
    r = await _isi(klien, h, pid2, 9_000, kunci=k)
    assert r.status_code == 200 and r.json()["roll"] == 5
    assert len(await _jurnal(db, ent)) == 2 and abs((await _rekon(ent))["difference"]) < 1


@pytest.mark.parametrize("titik", ["roll_sebagian", "jejak", "jurnal", "selesai"])
async def test_U4_mati_di_tengah_diteruskan(klien, db, sesi, monkeypatch, titik):
    from services import gl_service as gl, harga_pokok_roll as hpr, roll_cost_history as rch
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    ids = await _kosong(db, ent, pid, 12, sisa=30)
    monkeypatch.setattr(hpr, "POTONG", 5)

    class Mati(BaseException):
        pass

    async def mati(*a, **k):
        raise Mati()
    if titik == "roll_sebagian":
        asli, ke = hpr.UpdateOne, itertools.count()
        monkeypatch.setattr(hpr, "UpdateOne", lambda *a, **k: asli(*a, **k) if next(ke) < 7 else (_ for _ in ()).throw(Mati()))
    elif titik == "jejak":
        monkeypatch.setattr(rch, "record_banyak", mati)
    elif titik == "jurnal":
        monkeypatch.setattr(gl, "post_durable", mati)
    else:
        simpan = hpr._simpan
        monkeypatch.setattr(hpr, "_simpan", lambda did, **k: mati() if k.get("status") == "selesai" else simpan(did, **k))
    admin = {"id": "u1", "name": "Uji"}
    k = [{"product_ids": [pid], "satuan": "yard", "nama": "Kain uji", "harga": 8_000}]
    with pytest.raises(Mati):
        await hpr.isi(ent, k, dilihat_pada="", kunci="k-mati", actor=admin)
    monkeypatch.undo()
    await db.order_work_locks.delete_many({})   # server mati: kuncinya lepas sendiri sesudah waktunya
    # saldo awal tidak boleh dicatat selagi isiannya belum tuntas
    from services.persediaan_berjalan import pastikan_tuntas
    with pytest.raises(Exception):
        await pastikan_tuntas(ent)
    r = await klien.post(URL, headers={**h, "Idempotency-Key": uid("k")}, json={"kelompok": k})   # orang lain mencoba lagi
    assert r.status_code == 200, r.text
    doc = await db.pengisian_harga_pokok.find_one({"entity_id": ent})
    assert doc["status"] == "selesai" and doc["jumlah_roll"] == 12
    assert {x["unit_cost"] for x in await db.inventory_rolls.find({"id": {"$in": ids}}).to_list(None)} == {8_000}
    assert await db.roll_cost_history.count_documents({"roll_id": {"$in": ids}}) == 12
    assert len(await _jurnal(db, ent)) == 1 and abs((await _rekon(ent))["difference"]) < 1
    await pastikan_tuntas(ent)


async def test_U4b_jurnal_gagal_lalu_diulang(klien, db, sesi, monkeypatch):
    from services import gl_service as gl
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    await _kosong(db, ent, pid, 4)
    asli = gl._insert_entry

    async def gagal(*a, **k):
        if k.get("source_type") == "inventory_opening_cost":
            raise RuntimeError("basis data putus")
        return await asli(*a, **k)
    monkeypatch.setattr(gl, "_insert_entry", gagal)
    r = await _isi(klien, h, pid, 7_000)
    assert r.status_code == 200 and r.json()["dokumen"][0]["galat"], r.text
    did = r.json()["dokumen"][0]["id"]
    d = (await klien.get("/api/finance/posting-failures", headers=h)).json()
    assert any(x.get("doc_id") == did or x.get("id") == did or did in str(x) for x in d["items"]), d
    b = await klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "salah harga"})
    assert b.status_code == 409, b.text
    monkeypatch.undo()
    u = await klien.post(f"/api/finance/posting-failures/pengisian_harga_pokok/{did}/retry", headers=h)
    assert u.status_code == 200, u.text
    assert len(await _jurnal(db, ent)) == 1 and abs((await _rekon(ent))["difference"]) < 1


async def test_U5_bulan_tertutup_tidak_menulis_apa_pun(klien, db, sesi):
    from services.book_date import tanggal_buku
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    ids = await _kosong(db, ent, pid, 3)
    await tutup_periode(ent, tanggal_buku()[:7])
    r = await _isi(klien, h, pid, 10_000)
    assert r.status_code == 409 and "Belum ada yang disimpan" in r.json()["detail"]["message"], r.text
    assert await db.inventory_rolls.count_documents({"id": {"$in": ids}, "unit_cost": None}) == 3
    assert await db.pengisian_harga_pokok.count_documents({"entity_id": ent}) == 0


async def test_U6_terjual_sebagian_hanya_sisanya(klien, db, sesi):
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    await _kosong(db, ent, pid, 2, sisa=20, awal=50)
    b = (await klien.get(URL, headers=h)).json()["items"][0]
    assert (b["panjang"], b["keluar"]) == (40, 60)
    r = await _isi(klien, h, pid, 1_000)
    assert r.json()["nilai"] == 40_000
    (j,) = await _jurnal(db, ent)
    assert j["total_debit"] == 40_000 and abs((await _rekon(ent))["difference"]) < 1


async def test_U7_batal(klien, db, sesi):
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    a, b, c = await _kosong(db, ent, pid, 3, sisa=50)
    did = (await _isi(klien, h, pid, 1_000)).json()["dokumen"][0]["id"]
    from services import gl_service as gl
    # sesudah diisi: roll a terjual separuh (HPP kirimnya dijurnal), roll b habis (keluar), roll c utuh
    for rid, sisa, st, keluar in ((a, 20, "available", 30), (b, 0, "sold", 50)):
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {"length_remaining": sisa, "status": st}})
        await gl._insert_entry(lines=gl._balanced_pair("5-1000", "1-1300", keluar * 1_000.0, "uji"), description="uji", date="", source_type="shipment_cogs",
                               source_id=uid("shp"), entity_id=ent, created_by="uji")
    assert abs((await _rekon(ent))["difference"]) < 1
    pendek = await klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "x"})
    assert pendek.status_code == 400
    r = await asyncio.gather(*(klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "salah ketik"})
                               for _ in range(2)))
    assert [x.status_code for x in r] == [200, 200], [x.text for x in r]
    d = r[0].json()
    assert (d["status"], d["batal"]["jumlah_roll"], d["batal"]["nilai"], d["batal"]["tetap"]) == ("batal", 2, 70_000, 1)
    rolls = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [a, b, c]}})}
    assert [(rolls[i]["unit_cost"], rolls[i]["cost_missing"]) for i in (a, b, c)] == [(None, True), (1_000, False), (None, True)]
    (j,) = await _jurnal(db, ent, "inventory_opening_cost_reversal")
    assert j["total_debit"] == 70_000 and abs((await _rekon(ent))["difference"]) < 1
    assert (await klien.get(URL, headers=h)).json()["roll_total"] == 2   # muncul lagi, dan bisa diisi ulang
    assert (await _isi(klien, h, pid, 2_000)).json()["roll"] == 2
    assert abs((await _rekon(ent))["difference"]) < 1


async def test_U7b_mati_saat_membatalkan(klien, db, sesi, monkeypatch):
    from services import gl_service as gl, harga_pokok_roll as hpr
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    await _kosong(db, ent, pid, 6)
    did = (await _isi(klien, h, pid, 1_000)).json()["dokumen"][0]["id"]

    class Mati(BaseException):
        pass

    async def mati(*a, **k):
        raise Mati()
    monkeypatch.setattr(gl, "post_durable", mati)
    with pytest.raises(Mati):
        await hpr.batalkan(ent, did, alasan="salah harga", actor={"id": "u", "name": "Uji"})
    monkeypatch.undo()
    await db.order_work_locks.delete_many({})
    r = await klien.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uid("k")}, json={"alasan": "salah harga"})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    assert len(await _jurnal(db, ent, "inventory_opening_cost_reversal")) == 1 and abs((await _rekon(ent))["difference"]) < 1


async def test_U8_izin(klien, db, sesi, akun, peran_tanpa_acuan):
    ent = await _pt()
    pid = await _kain(db)
    await _kosong(db, ent, pid, 2)
    lihat = {"admin": 200, "finance": 200, "manager": 200, "md": 403, "warehouse": 403, "warehouse_admin": 403, "sales": 403}
    simpan = {"admin": 200, "finance": 200, "manager": 403, "md": 403, "warehouse": 403, "warehouse_admin": 403, "sales": 403}
    for peran, kode in lihat.items():
        h = await _kepala(sesi, ent, await akun(peran, entitas=[ent]))
        assert (await klien.get(URL, headers=h)).status_code == kode, peran
        r = await _isi(klien, h, pid, 5_000)
        assert r.status_code == simpan[peran], (peran, r.text)
    # "Semua PT" tidak bisa mengisi: harga pokok selalu milik satu PT
    dua = await akun("finance", entitas=[ent, "ent_ksc"])
    r = await klien.get(URL, headers=await sesi(dua, entitas="all"))
    assert r.status_code == 409, r.text


async def test_U8b_migrasi_peran_kustom(klien, db, peran_tanpa_acuan):
    import bootstrap
    uang = await peran_tanpa_acuan({"product": ["view", "create"], "accounting": ["view"], "costing": ["view"], "nominal": ["harga_pokok"]})
    seperti_md = await peran_tanpa_acuan({"product": ["view", "create"], "nominal": ["harga_pokok"]})
    tanpa_lihat = await peran_tanpa_acuan({"product": ["view", "create"], "accounting": ["view"]})
    await db.system_settings.update_one({"scope": "__migrations__"}, {"$unset": {"gudang1_harga_pokok_2": "", "gudang1_harga_pokok_2_rencana": ""}})
    h = await bootstrap.migrate_gudang1_harga_pokok()
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert [("set" in (m[r].get("costing") or [])) for r in (uang, seperti_md, tanpa_lihat)] == [True, False, False], h
    assert len(h["meneruskan"]) >= 1 and len(h["berhenti"]) >= 2
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {f"matrix.{uang}.costing": "set"}})
    assert (await bootstrap.migrate_gudang1_harga_pokok())["meneruskan"] == []   # sekali saja: pencabutan Admin bertahan


async def test_U9_yang_bukan_urusan_layar_ini(klien, db, sesi):
    ent, lain = await _pt(), await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    beli, = await _kosong(db, ent, pid, 1, acquired={"via": "inbound", "ref_id": "t"})
    bs, = await _kosong(db, ent, pid, 1, bs_nilai={"id": "bsn"})
    buang, = await _kosong(db, ent, pid, 1, bs_hapus_id="bsh")
    luar, = await _kosong(db, lain, pid, 1)
    baru, = await _kosong(db, ent, pid, 1, created_at="2999-01-01T00:00:00+00:00")
    ya, = await _kosong(db, ent, pid, 1)
    r = await _isi(klien, h, pid, 5_000, pada="2026-12-28T00:00:00+00:00")
    assert r.json()["roll"] == 1, r.text
    harga = {x["id"]: x["unit_cost"] async for x in db.inventory_rolls.find({"id": {"$in": [beli, bs, buang, luar, baru, ya]}})}
    assert harga == {beli: None, bs: None, buang: None, luar: None, baru: None, ya: 5_000}
    for salah in (0, -5, "abc", None):
        assert (await _isi(klien, h, pid, salah)).status_code == 400, salah
    tanpa_kunci = await klien.post(URL, headers=h, json={"kelompok": [{"product_ids": [pid], "harga": 5}]})
    assert tanpa_kunci.status_code == 400


async def test_U10_usulan_menyebut_asalnya(klien, db, sesi):
    ent = await _pt()
    h, pid = await _kepala(sesi, ent), await _kain(db)
    await _kosong(db, ent, pid, 2)
    assert (await klien.get(URL, headers=h)).json()["items"][0]["usulan"]["harga"] == 0
    await db.purchase_orders.insert_one({
        "id": uid("po"), "po_number": "PO/UJI/7", "entity_id": ent, "status": "approved", "supplier_id": "s", "supplier_name": "S",
        "created_at": "2026-12-01T00:00:00+00:00", "items": [{"line_id": "L1", "product_id": pid, "unit": "yard", "base_unit": "yard", "quantity": 100.0,
                                                               "quantity_base": 100.0, "price": 10_000, "discount_percent": 10, "line_total": 900_000.0}]})
    u = (await klien.get(URL, headers=h)).json()["items"][0]["usulan"]
    assert (u["harga"], u["asal"], u["tanggal"]) == (9_000, "PO/UJI/7", "2026-12-01"), u


async def test_U11_gudang_tidak_mengirim_harga(klien, db, sesi, akun):
    ent = await _pt()
    from services import warehouse_scope_service  # noqa: F401
    wid = uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji", "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True, "zones": []})
    pid = await _kain(db)
    md = await _kepala(sesi, ent, await akun("md", entitas=[ent]))
    badan = {"product_id": pid, "warehouse_id": wid, "quantity": 10, "unit": "yard", "lot": "LOT 1", "grade": "A", "owner_entity_id": ent}
    assert (await klien.post("/api/inventory/initial-stock", headers=md, json={**badan, "unit_cost": 5_000})).status_code == 403
    r = await klien.post("/api/inventory/initial-stock", headers=md, json=badan)
    assert r.status_code == 200, r.text
    h = await _kepala(sesi, ent)
    assert (await klien.get(URL, headers=h)).json()["roll_total"] == 1
