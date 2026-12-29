"""GUDANG-1 (T-41) — menu Gudang & Logistik menurut GUDANG, bukan PT.

Tiga PT, dua lokasi. `petugas` bekerja di lokasi 1 untuk semua PT (aturan 21). Admin, Manajer, dan peran lain yang membuka menu
yang sama (kepala `X-Lingkup-Kerja: gudang`) melihat isi yang sama untuk gudang yang sama, apa pun PT yang dipilih di layar
lain, tetapi hanya PT penugasannya. PT pemilik menjadi saringan (`gudang:<id PT>`).

* U1  gudang yang sama = isi yang sama untuk petugas, Admin (PT mana pun), dan Manajer.
* U2  saringan PT pemilik; PT di luar penugasan ditolak.
* U3  hak lihat tidak melebar: peran satu PT dan peran kustom tetap satu PT, juga dengan kepala itu di alamat lain.
* U4  tanpa kepala itu semuanya seperti semula (layar Penjualan, Pembelian, Keuangan tetap per PT).
* U5  unduhan = layar.
* U6  mencatat barang baru wajib menyebut PT pemilik yang boleh dipakai orangnya.
* U7  angka per PT di Keuangan tidak berubah oleh pilihan gudang.
* U8  Kotak Kerja dan pilihan lokasi tidak ikut PT yang dipilih.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, KANDA, CST = PTS = ("ent_ksc", "ent_kanda", "ent_uji_gd1t")
WH, LUAR = "wh_gd1_a", "wh_gd1_b"
SITE, SITE2 = "site_gd1", "site_gd1_dua"
KAIN = "prod_gd1"
HARGA = 10_000


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


@pytest.fixture(scope="module")
async def uji(klien, db, akun, sesi, peran_tanpa_acuan):
    from services import location_scope
    from services.config_resolver import set_value
    from services.roll_service import rebuild_balance
    await pt_uji("GD1T")
    for wid, site in ((WH, SITE), (LUAR, SITE2)):
        await db.warehouse_sites.insert_one({"id": site, "name": f"Lokasi {site[-3:]}", "code": site[-3:].upper()})
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-1].upper()}", "code": wid.upper(), "site_id": site, "active": True, "is_active": True,
                                        "sharing_mode": "shared", "entity_ids": [], "city": "Bandung", "zones": []})
    await db.products.insert_one({"id": KAIN, "sku": "GD1-1", "name": "Kain Bersama", "base_unit": "meter", "unit": "meter", "status": "active",
                                  "active": True, "is_active": True, "price": 20_000, "harga_pokok": HARGA})
    n = {KSC: 3, KANDA: 2, CST: 4}
    for e in PTS:
        for i in range(n[e]):
            await db.inventory_rolls.insert_one({
                "id": f"gd1_{e}_{i}", "roll_no": f"GD1-{e[-4:]}-{i}", "product_id": KAIN, "lot": "LOT-1", "owner_entity_id": e, "warehouse_id": WH, "status": "available",
                "length_initial": 40.0, "length_remaining": 40.0, "unit": "meter", "grade": "A", "unit_cost": HARGA, "base_unit_cost": HARGA,
                "acquired": {"via": "initial"}, "created_at": now_iso(), "updated_at": now_iso()})
        await db.inventory_rolls.insert_one({
            "id": f"gd1_luar_{e}", "roll_no": f"GD1L-{e[-8:]}", "product_id": KAIN, "lot": "LOT-1", "owner_entity_id": e, "warehouse_id": LUAR, "status": "available",
            "length_initial": 7.0, "length_remaining": 7.0, "unit": "meter", "grade": "A", "unit_cost": HARGA, "base_unit_cost": HARGA,
            "acquired": {"via": "initial"}, "created_at": now_iso(), "updated_at": now_iso()})
        for k, w in (("a", WH), ("b", LUAR)):
            await db.warehouse_transfers.insert_one({"id": f"trf_gd1_{e}_{k}", "number": f"TRF-{e}-{k}", "transfer_number": f"TRF-{e}-{k}", "entity_id": e, "code": f"TRF-{e}-{k}",
                                                     "source_entity_id": e, "dest_entity_id": e, "source_warehouse_id": w, "dest_warehouse_id": w, "status": "draft", "items": [], "created_at": now_iso()})
            await rebuild_balance(KAIN, w, e)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji menu gudang")
    location_scope.invalidate()
    kustom = await peran_tanpa_acuan({"inventory": ["view", "update"], "warehouse": ["view"], "wms": ["view"], "data_export": ["view", "export"], "product": ["view"]})

    async def orang(peran, ents, **isi):
        a = await akun(peran, entitas=ents)
        if isi:
            await db.users.update_one({"id": a["id"]}, {"$set": isi})
        return await sesi(a)
    return {"petugas": await orang("warehouse", (KSC,), location_site_ids=[SITE], location_warehouse_ids=[]), "admin": await orang("admin", PTS),
            "manager": await orang("manager", PTS), "dua": await orang("md", (KSC, KANDA)), "sales": await orang("sales", (KSC,)),
            "kustom": await orang(kustom, (KANDA,))}


def _h(uji, siapa, pt=KSC, *, menu=True, saring="", lokasi=f"wh:{WH}"):
    """Kepala permintaan seperti yang dikirim layar: PT terpilih, menu gudang (+ saringan PT pemilik), dan gudang di bilah atas."""
    h = {**uji[siapa], "X-Entity-Id": pt, "X-Location-Scope": lokasi}
    return {**h, "X-Lingkup-Kerja": f"gudang:{saring}" if saring else "gudang"} if menu else h


async def _rolls(klien, h):
    d = _ok(await klien.get("/api/inventory/rolls", headers=h, params={"page": 1, "page_size": 100, "location_view": 1}))
    return sorted(x["id"] for x in d["items"] if x["id"].startswith("gd1_"))


async def _saldo(klien, h):
    d = _ok(await klien.get("/api/inventory/balances", headers=h, params={"location_view": 1}))
    return sorted((b["owner_entity_id"], b["warehouse_id"], b["on_hand_qty"]) for b in (d if isinstance(d, list) else d["items"]) if b["product_id"] == KAIN)


async def _pindah(klien, h):
    d = _ok(await klien.get("/api/transfers", headers=h, params={"location_view": 1}))
    return sorted(x["id"] for x in (d if isinstance(d, list) else d["items"]) if x["id"].startswith("trf_gd1"))


async def _papan(klien, h):
    d = _ok(await klien.get("/api/inventory/status-board", headers=h, params={"segar": "true"}))
    b = next(x for x in (d if isinstance(d, list) else d["items"]) if x["product_id"] == KAIN)
    return b["total_on_hand"]


async def test_U1_gudang_sama_isi_sama(klien, uji):
    acuan = [await f(klien, _h(uji, "petugas", lokasi="")) for f in (_rolls, _saldo, _pindah, _papan)]
    assert len(acuan[0]) == 9 and {b[0] for b in acuan[1]} == set(PTS) and len(acuan[2]) == 3 and acuan[3] == 360
    for siapa in ("admin", "manager"):
        for pt in (*PTS, "all"):
            assert [await f(klien, _h(uji, siapa, pt)) for f in (_rolls, _saldo, _pindah, _papan)] == acuan, (siapa, pt)


async def test_U2_pt_pemilik_menjadi_saringan(klien, uji):
    h = _h(uji, "admin", "all", saring=KANDA)
    assert await _rolls(klien, h) == [f"gd1_{KANDA}_{i}" for i in range(2)]
    assert {b[0] for b in await _saldo(klien, h)} == {KANDA} and await _pindah(klien, h) == [f"trf_gd1_{KANDA}_a"] and await _papan(klien, h) == 80
    assert await _rolls(klien, _h(uji, "petugas", saring=CST, lokasi="")) == [f"gd1_{CST}_{i}" for i in range(4)]
    r = await klien.get("/api/inventory/rolls", headers=_h(uji, "dua", "all", saring=CST), params={"page": 1})
    assert r.status_code == 403, r.text


async def test_U3_hak_lihat_tidak_melebar(klien, uji):
    assert {x.rsplit("_", 1)[0] for x in await _rolls(klien, _h(uji, "dua", "all"))} == {f"gd1_{KSC}", f"gd1_{KANDA}"}
    assert {x.rsplit("_", 1)[0] for x in await _rolls(klien, _h(uji, "kustom", KANDA))} == {f"gd1_{KANDA}"}
    assert {x.rsplit("_", 1)[0] for x in await _rolls(klien, _h(uji, "sales", KSC))} == {f"gd1_{KSC}"}
    for pt in (KSC, CST):   # PT di luar penugasan tetap tertutup walau dari menu gudang
        assert (await klien.get("/api/inventory/rolls", headers=_h(uji, "kustom", pt), params={"page": 1})).status_code == 403
    # kepala yang sama di alamat yang bukan pekerjaan gudang tidak berpengaruh apa pun
    for alamat in ("/api/gl/inventory-reconciliation", "/api/sales-orders"):
        a = _ok(await klien.get(alamat, headers=_h(uji, "admin", KANDA)))
        b = _ok(await klien.get(alamat, headers=_h(uji, "admin", KANDA, menu=False)))
        assert {k: v for k, v in a.items() if k != "as_of"} == {k: v for k, v in b.items() if k != "as_of"} if isinstance(a, dict) else a == b, alamat


async def test_U4_tanpa_kepala_tetap_per_pt(klien, uji):
    for pt, n in ((KSC, 3), (KANDA, 2), (CST, 4)):
        assert await _rolls(klien, _h(uji, "admin", pt, menu=False)) == [f"gd1_{pt}_{i}" for i in range(n)]
    assert len(await _rolls(klien, _h(uji, "petugas", menu=False, lokasi=""))) == 9   # aturan 21 tetap


async def test_U5_unduhan_sama_dengan_layar(klien, uji):
    # pratinjau memakai rencana yang sama dengan berkasnya; berkas sungguhan: tests/test_bp_GUDANG1_mongo.py
    nomor = {f"GD1-{e[-4:]}-{i}": f"gd1_{e}_{i}" for e in PTS for i in range(5)}
    for siapa, saring in (("admin", ""), ("admin", KANDA), ("petugas", ""), ("dua", "")):
        h = _h(uji, siapa, KSC, saring=saring, lokasi="" if siapa == "petugas" else f"wh:{WH}")
        d = _ok(await klien.post("/api/export-center/preview", headers=h, json={"dataset": "inventory_rolls", "columns": ["roll_no"], "limit": 50}))
        no = [r["roll_no"] for r in d["rows"]]
        assert sorted(nomor[x] for x in no if x in nomor) == await _rolls(klien, h) and not [x for x in no if x.startswith("GD1L-")], (siapa, saring)
    # harga pokok tidak ikut berkas yang diunduh dari menu gudang (U08)
    badan = {"dataset": "inventory_rolls", "limit": 5}
    kolom = {m: [c["key"] for c in _ok(await klien.post("/api/export-center/preview", headers=_h(uji, "admin", menu=m), json=badan))["columns"]] for m in (True, False)}
    assert "unit_cost" not in kolom[True] and "unit_cost" in kolom[False]


async def test_U6_barang_baru_wajib_menyebut_pemilik(klien, db, uji):
    badan = {"product_id": KAIN, "warehouse_id": WH, "quantity": 5, "unit": "meter", "lot": "L", "grade": "A"}
    r = await klien.post("/api/inventory/initial-stock", headers=_h(uji, "admin", "all"), json=badan)
    assert r.status_code in (400, 409) and "PT" in r.text, r.text
    r = _ok(await klien.post("/api/inventory/initial-stock", headers=_h(uji, "admin", KANDA), json={**badan, "owner_entity_id": KANDA}))
    x = await db.inventory_rolls.find_one({"acquired.ref_id": "manual", "product_id": KAIN})
    assert x["owner_entity_id"] == KANDA
    await db.inventory_rolls.delete_one({"id": x["id"]})


async def test_U7_nilai_per_pt_di_keuangan_tidak_ikut_gudang(klien, uji):
    for pt, n in ((KSC, 3), (KANDA, 2), (CST, 4)):
        nilai = {str(_ok(await klien.get("/api/gl/inventory-reconciliation", headers=_h(uji, "admin", pt, menu=m, lokasi=lok)))["rows"])
                 for m in (True, False) for lok in ("", f"wh:{WH}", f"wh:{LUAR}")}
        assert len(nilai) == 1, pt


async def test_U8_kotak_kerja_dan_pilihan_lokasi(klien, uji):
    lokasi = {pt: [o.get("value") for o in _ok(await klien.get("/api/location-scope", headers=_h(uji, "admin", pt)))["options"]] for pt in (*PTS, "all")}
    assert len({str(v) for v in lokasi.values()}) == 1 and f"site:{SITE}" in lokasi[KSC], lokasi
    kotak = {pt: _ok(await klien.get("/api/warehouse-admin/desk", headers=_h(uji, "admin", pt))) for pt in PTS}
    hitung = {pt: [(q["id"], q["count"]) for q in d["queues"]] for pt, d in kotak.items()}
    assert len({str(v) for v in hitung.values()}) == 1, hitung


async def test_U9_tanya_kn_menyebut_gudang(klien, db, uji):
    """Pertanyaan yang menyebut gudang dijawab menurut gudang itu; tanpa menyebut gudang tetap PT yang dibuka."""
    from entity_scope import EntityContext
    from services import ai_tools

    async def roll(peran, boleh, gudang, wh=None):
        u = {"id": "u_gd1", "role": peran, "permissions": {}, "name": "Uji"}
        ctx = EntityContext(user=u, active_entity_id=boleh[0], allowed_entity_ids=list(boleh), view_all=False, warehouse_ids=wh)
        d = await ai_tools.list_records({"record_type": "stock_rolls", "limit": 50, "filters": [{"dimension": "warehouse", "op": "in", "values": [gudang]}] if gudang else [
            {"dimension": "product", "op": "in", "values": [KAIN]}]}, u, ctx)
        return sorted(r["roll_no"] for r in d["rows"]), {r.get("pt") for r in d["rows"]}
    nomor, pt = await roll("admin", PTS, WH)
    assert len(nomor) == 9 and len(pt) == 3 and "" not in pt
    assert len((await roll("md", (KSC, KANDA), WH))[0]) == 5
    assert len((await roll("md", (KSC,), WH))[0]) == 3
    assert len((await roll("admin", PTS, ""))[0]) == 4                       # tanpa gudang: PT yang dibuka (KSC), semua gudangnya
    assert (await roll("warehouse", (KSC,), WH, [WH]))[0] == nomor             # petugas di gudangnya: sama dengan Admin
    assert len((await roll("warehouse", (KSC,), LUAR, [WH]))[0]) == 1          # gudang lain: tidak melebar


async def test_U10_keadaan_stok_satu_aturan(klien, db, uji):
    """Barang yang ada tetapi tidak bisa diambil bukan "Habis", dan katanya sama di Saldo Stok dan Stok Tersedia."""
    from services import stock_figures as sf
    from services.roll_service import rebuild_balance
    assert [sf.keadaan_stok(*x, 100) for x in ((0, 0, 0), (0, 1800, 0), (0, 1800, 1800), (0, 1800, 900), (40, 40, 0), (500, 900, 400))] == [
        "habis", "tertahan", "dipesan", "tertahan", "rendah", "ada"]
    h = _h(uji, "admin", "all")
    for pid, st in (("prod_gd1_tahan", "quarantine"), ("prod_gd1_pesan", "reserved"), ("prod_gd1_kosong", "sold")):
        await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid[9:]}", "base_unit": "meter", "status": "active", "active": True, "is_active": True})
        await db.inventory_rolls.insert_one({
            "id": f"r_{pid}", "roll_no": f"R-{pid}", "product_id": pid, "lot": "L", "owner_entity_id": KANDA, "warehouse_id": WH, "status": st, "length_initial": 300.0,
            "length_remaining": 0.0 if st == "sold" else 300.0, "unit": "meter", "grade": "A", "acquired": {"via": "initial"}, "created_at": now_iso()})
        await rebuild_balance(pid, WH, KANDA)
    harap = {"prod_gd1_tahan": "tertahan", "prod_gd1_pesan": "dipesan", "prod_gd1_kosong": "habis"}
    saldo = {b["product_id"]: b["state"] for b in _ok(await klien.get("/api/inventory/balances", headers=h, params={"location_view": 1, "ringkas": 1}))}
    assert {k: saldo.get(k) for k in harap} == harap and saldo[KAIN] == "ada"

    async def papan(tab):
        d = _ok(await klien.get("/api/inventory/status-board", headers=h, params={"page": 1, "page_size": 100, "tab": tab}))
        return {x["product_id"]: x["state"] for x in d["items"]}
    angka = _ok(await klien.get("/api/inventory/status-board", headers=h, params={"ringkas": "true", "segar": "true"}))["tab"]
    ada, semua, kosong = await papan("ada"), await papan(""), await papan("kosong")
    assert ada == {KAIN: "ada", "prod_gd1_tahan": "tertahan", "prod_gd1_pesan": "dipesan"}   # bawaan: yang ada di gudang ini
    assert "prod_gd1_kosong" in kosong and set(ada) | set(kosong) == set(semua) and (angka["ada"], angka["tertahan"]) == (3, 1)
    assert set(await papan("tertahan")) == {"prod_gd1_tahan"}
