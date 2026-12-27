"""G1-D (gelombang besar, tinjauan 3) — pesanan ambil sendiri hanya memegang roll di kota tempat ambilnya.

Hitungan tangan (barang baru tiap uji, satuan yard; Bandung = Rancamalang + Soreang):
  · dikirim, pesan 60, stok Bandung 0 → 60 dari Jakarta. Barang 40 lalu datang di Bandung. Jadi ambil sendiri di
    Rancamalang → 60 dari Jakarta dilepas, 40 dari Bandung, 20 menunggu barang.
  · sekaligus jumlah naik 60 → 100: dilepas 60, 40 dari Bandung, 60 menunggu.

    python -m pytest backend/tests_mem/test_GB_G1D_ambil_sendiri.py -n 0 -q
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict

import pytest

from pembantu_ubah import nilai_langsung
from test_GB_G1D_kota import KSC, _roll, gudang_kota  # noqa: F401 — fixture dipakai ulang
from test_GB_G1D_lot import _toko

pytestmark = pytest.mark.anyio
PELAKU = {"id": "u", "name": "Uji", "role": "admin"}
BESOK = (date.today() + timedelta(days=2)).isoformat()


@pytest.fixture(scope="module")
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


async def _barang(db) -> str:
    from pembantu_bsk import harga_pt, produk, uid
    pid = await produk(db, f"Kain Ambil {uid('k')[-5:]}")
    await harga_pt(db, KSC, pid, 30_000)
    return pid


async def _pesan(klien, db, h, pid, qty, aturan="allow_mixed", baris=None, **lain) -> Dict[str, Any]:
    cus = await _toko(db, aturan)
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "allow_backorder": True,
        "fulfillment_city": "bandung", "items": [baris or {"product_id": pid, "quantity": qty, "unit": "yard"}], **lain})
    return r


async def _so(db, sid) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": sid}, {"_id": 0})


async def _per_gudang(db, so_id, pid) -> Dict[str, float]:
    """Panjang yang benar-benar dipegang per gudang, dan harus sama dengan alokasi & baris pesanannya."""
    out: Dict[str, float] = {}
    async for r in db.inventory_rolls.find({"product_id": pid, "$or": [{"reserved_ref.id": so_id}, {"length_reservations.ref.id": so_id}]}):
        n = float(r["length_remaining"]) if (r.get("reserved_ref") or {}).get("id") == so_id else sum(
            float(x["qty"]) for x in r.get("length_reservations") or [] if x["ref"]["id"] == so_id)
        out[r["warehouse_id"]] = round(out.get(r["warehouse_id"], 0) + n, 2)
    so = await _so(db, so_id)
    alok: Dict[str, float] = {}
    for a in so["allocations"]:
        if a["product_id"] == pid:
            alok[a["warehouse_id"]] = round(alok.get(a["warehouse_id"], 0) + a["quantity"], 2)
    it = next(i for i in so["items"] if i["product_id"] == pid)
    kurang = round(sum(b["backorder_qty"] for b in so["backorders"] if b["product_id"] == pid), 2)
    assert alok == out and it["reserved_qty"] == round(sum(out.values()), 2) and it["backorder_qty"] == kurang
    assert round(it["reserved_qty"] + kurang, 2) == it["base_quantity"] and "saga_lock" not in so
    return out


@pytest.fixture
async def dikirim(klien, db, h, gudang_kota):  # noqa: F811
    """Pesanan dikirim 60 dari Jakarta; sesudahnya 40 datang di Rancamalang."""
    g, pid = gudang_kota, await _barang(db)
    await _roll(db, pid, g["w_jkt"], 100)
    r = await _pesan(klien, db, h, pid, 60)
    assert r.status_code == 200, r.text
    assert await _per_gudang(db, r.json()["id"], pid) == {g["w_jkt"]: 60}
    await _roll(db, pid, g["w_rcm"], 40)
    return {"id": r.json()["id"], "pid": pid, "g": g,
            "header": {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"]}}


async def _ubah(klien, h, x, jalan="changes", **isi):
    return await klien.post(f"/api/sales-orders/{x['id']}/{jalan}", headers=h, json={
        "header": x["header"], "note": "toko mau ambil sendiri", **isi})


def _kira(r):
    """Perkiraan roll kota lain di pratinjau "Ubah pesanan", dalam bentuk hasilnya: dilepas, diganti, menunggu."""
    assert r.status_code == 200, r.text
    stok = r.json()["stock"]; baris = {b["product_id"]: b for b in stok["lines"]}
    return [{"product_id": b["product_id"], "message": b["message"], "released_qty": b["quantity"], "waiting_lot": baris[b["product_id"]]["waiting_lot"],
             "replaced_qty": baris[b["product_id"]]["reserved_more"], "waiting_qty": baris[b["product_id"]]["waiting"]}
            for b in (stok["other_city"] or {}).get("lines") or []]


# ── kirim → ambil sendiri ───────────────────────────────────────────────────────────────────────────────────────────
async def test_jadi_ambil_melepas_kota_lain_dan_mencari_gantinya(klien, db, h, dikirim):
    x, g, pid = dikirim, dikirim["g"], dikirim["pid"]
    r = await _ubah(klien, h, x, "change-preview")                      # sebelum disimpan: dampak disebut, tidak ada yang berubah
    (d,) = _kira(r)
    assert (d["product_id"], d["released_qty"], d["replaced_qty"], d["waiting_qty"]) == (pid, 60, 40, 20)
    assert d["message"].endswith("60 yard dari Jakarta akan dilepas, 40 tersedia di Bandung, 20 menunggu barang.")
    assert await _per_gudang(db, x["id"], pid) == {g["w_jkt"]: 60}

    r = await _ubah(klien, h, x)
    assert r.status_code == 200, r.text
    (d,) = r.json()["city_result"]
    assert (d["released_qty"], d["replaced_qty"], d["waiting_qty"]) == (60, 40, 20)
    assert d["message"].endswith("60 yard dari Jakarta dilepas, 40 diganti dari Bandung, 20 menunggu barang.")
    assert await _per_gudang(db, x["id"], pid) == {g["w_rcm"]: 40}
    assert any(c["field"] == "city_release" and "Jakarta" in str(c["from"]) for c in r.json()["changes"])
    bal = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": g["w_jkt"], "owner_entity_id": KSC})
    assert (bal["available_qty"], bal["reserved_qty"]) == (100, 0)


async def test_jadi_ambil_sekaligus_menambah_jumlah(klien, db, h, dikirim):
    x, g, pid = dikirim, dikirim["g"], dikirim["pid"]
    baris = [{"product_id": pid, "quantity": 100}]
    (p,) = _kira(await _ubah(klien, h, x, "change-preview", lines=baris))
    async with nilai_langsung():   # G6-B — rollnya yang diuji, bukan persetujuan perubahannya
        (d,) = (await _ubah(klien, h, x, lines=baris)).json()["city_result"]
    assert [(k["released_qty"], k["replaced_qty"], k["waiting_qty"]) for k in (p, d)] == [(60, 40, 60)] * 2
    assert await _per_gudang(db, x["id"], pid) == {g["w_rcm"]: 40}


async def test_tambah_jumlah_saat_jadi_ambil_memakai_kota_tempat_ambil(klien, db, h, gudang_kota):  # noqa: F811
    """Butir 2b: tidak ada roll yang perlu dilepas, tetapi tambahannya dulu diambil dari Jakarta."""
    g, pid = gudang_kota, await _barang(db)
    await _roll(db, pid, g["w_jkt"], 100)
    await _roll(db, pid, g["w_rcm"], 30)
    sid = (await _pesan(klien, db, h, pid, 30)).json()["id"]
    x = {"id": sid, "header": {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"]}}
    async with nilai_langsung():
        r = await _ubah(klien, h, x, lines=[{"product_id": pid, "quantity": 80}])
    assert r.status_code == 200 and not r.json().get("city_result"), r.text
    assert await _per_gudang(db, sid, pid) == {g["w_rcm"]: 30}


async def test_ganti_dari_kota_ambil_tetap_mengikuti_aturan_lot(klien, db, h, gudang_kota):  # noqa: F811
    """Toko wajib satu lot: 30 lot L1 di Bandung + 30 lot L1 di Jakarta. Di Bandung sisanya hanya lot L2 → menunggu toko."""
    g, pid = gudang_kota, await _barang(db)
    await _roll(db, pid, g["w_rcm"], 30)
    await _roll(db, pid, g["w_jkt"], 30)
    r = await _pesan(klien, db, h, pid, 60, "strict_single")
    assert r.status_code == 200, r.text
    await _roll(db, pid, g["w_srg"], 50, lot="L2")
    x = {"id": r.json()["id"], "header": {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"]}}
    p = _kira(await _ubah(klien, h, x, "change-preview"))[0]
    d = (await _ubah(klien, h, x)).json()["city_result"][0]
    assert [(k["released_qty"], k["replaced_qty"], k["waiting_qty"]) for k in (p, d)] == [(30, 0, 30)] * 2
    assert p["waiting_lot"] is True and d["other_lot_qty"] == 30
    assert "lot berbeda" in p["message"] and "persetujuan toko" in p["message"]
    assert await _per_gudang(db, x["id"], pid) == {g["w_rcm"]: 30}
    tahan = (await _so(db, x["id"]))["backorders"][0]["lot_hold"]           # 30 menunggu toko; lot L2 sendiri ada 50
    assert (tahan["qty"], tahan["lots"]) == (30, [{"lot": "L2", "qty": 50}])


async def test_baris_beli_per_roll_di_kota_lain_ditolak_dengan_jalan_keluar(klien, db, h, gudang_kota):  # noqa: F811
    g, pid = gudang_kota, await _barang(db)
    rid = await _roll(db, pid, g["w_jkt"], 50)
    r = await _pesan(klien, db, h, pid, 50, baris={"product_id": pid, "quantity": 50, "unit": "yard", "purchase_mode": "roll",
                                                   "roll_lines": [{"roll_id": rid, "take_qty": 50}]})
    assert r.status_code == 200, r.text
    x = {"id": r.json()["id"], "header": {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"]}}
    for jalan in ("change-preview", "changes"):
        r = await _ubah(klien, h, x, jalan)
        assert r.status_code == 400 and "Jakarta" in r.text and "Ganti Roll" in r.text, r.text
    assert await _per_gudang(db, x["id"], pid) == {g["w_jkt"]: 50} and (await _so(db, x["id"]))["fulfillment_method"] == "kirim"


async def test_pesanan_terkonfirmasi_tugas_gudangnya_ikut_pindah(klien, db, h, dikirim):
    x, g, pid = dikirim, dikirim["g"], dikirim["pid"]
    from services.fulfillment_status import create_outbound_tasks_for_order
    from services.roll_service import set_order_rolls_status
    from pembantu_prn import larik_tapis                                   # mongomock belum mengenal `array_filters`
    await db.sales_orders.update_one({"id": x["id"]}, {"$set": {"status": "confirmed"}})
    with larik_tapis():
        await set_order_rolls_status(x["id"], "committed")
        await create_outbound_tasks_for_order(x["id"], "Uji")
        r = await _ubah(klien, h, x)
    assert r.status_code == 200, r.text
    assert await _per_gudang(db, x["id"], pid) == {g["w_rcm"]: 40}
    hidup = [(t["warehouse_id"], t["quantity"], t["fulfillment_method"]) async for t in db.wms_tasks.find(
        {"order_id": x["id"], "status": {"$ne": "cancelled"}})]
    assert hidup == [(g["w_rcm"], 40, "ambil")]


# ── roll pilihan orang ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
async def ambil(klien, db, h, gudang_kota):  # noqa: F811
    """Pesanan ambil sendiri di Rancamalang: pesan 80, tersedia 30 di sana; 100 lagi hanya di Jakarta."""
    g, pid = gudang_kota, await _barang(db)
    jkt, rcm = await _roll(db, pid, g["w_jkt"], 100), await _roll(db, pid, g["w_rcm"], 30)
    r = await _pesan(klien, db, h, pid, 80, fulfillment_method="ambil", pickup_date=BESOK, fulfillment_site_id=g["rcm"])
    assert r.status_code == 200, r.text
    return {"id": r.json()["id"], "pid": pid, "g": g, "jkt": jkt, "rcm": rcm}


async def test_ganti_roll_menolak_kota_lain(klien, db, h, ambil):
    x = ambil
    r = await klien.get(f"/api/sales-orders/{x['id']}/items/{x['pid']}/roll-candidates", headers=h)
    calon = {c["id"]: c for c in r.json()["items"]}
    assert calon[x["jkt"]]["eligible"] is False and "Jakarta" in calon[x["jkt"]]["reasons"][0]
    assert calon[x["rcm"]]["eligible"] is True
    r = await klien.post(f"/api/sales-orders/{x['id']}/items/{x['pid']}/reallocate", headers=h, json={
        "roll_lines": [{"roll_id": x["rcm"], "take_qty": 30}, {"roll_id": x["jkt"], "take_qty": 50}]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_OTHER_CITY"
    assert "Jakarta" in r.json()["detail"]["message"] and "Bandung" in r.json()["detail"]["message"]
    assert await _per_gudang(db, x["id"], x["pid"]) == {x["g"]["w_rcm"]: 30}


async def test_beli_per_roll_menolak_kota_lain(klien, db, h, gudang_kota):  # noqa: F811
    g, pid = gudang_kota, await _barang(db)
    rid = await _roll(db, pid, g["w_jkt"], 50)
    baris = {"product_id": pid, "quantity": 50, "unit": "yard", "purchase_mode": "roll", "roll_lines": [{"roll_id": rid, "take_qty": 50}]}
    r = await _pesan(klien, db, h, pid, 50, baris=baris, fulfillment_method="ambil", pickup_date=BESOK, fulfillment_site_id=g["rcm"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_OTHER_CITY", r.text
    assert (await db.inventory_rolls.find_one({"id": rid}))["status"] == "available"
    assert (await _pesan(klien, db, h, pid, 50, baris=baris)).status_code == 200        # dikirim: kota lain boleh


async def test_layar_pemenuhan_dan_isi_kekurangan_memakai_pemeriksaan_yang_sama(db, ambil):
    from fastapi import HTTPException
    from services import alokasi_pesanan as ap
    from services.backorder_service import _fill_order, fulfill_from_stock
    x = ambil
    ctx = await ap.dari_pesanan(await _so(db, x["id"]))
    assert "Jakarta" in await ap.sebab_tidak_layak(ctx, x["pid"], x["jkt"])
    assert set((await ap.gudang_luar(ctx)).values()) >= {"Jakarta"} and x["g"]["w_srg"] not in await ap.gudang_luar(ctx)
    with pytest.raises(HTTPException) as e:
        await fulfill_from_stock(x["id"], x["pid"], 50, "Uji", [x["jkt"]])
    assert e.value.detail["code"] == "ROLL_OTHER_CITY"
    # barang antar-PT yang tiba di kota lain: tidak dicadangkan diam-diam, dan tidak menggagalkan penerimaannya
    r = await _fill_order(await _so(db, x["id"]), x["pid"], KSC, roll_ids=[x["jkt"]], saring_lot=True)
    assert r["got"] == 0 and await _per_gudang(db, x["id"], x["pid"]) == {x["g"]["w_rcm"]: 30}


async def test_tahanan_lot_di_kota_lain_dilepas_saat_jadi_ambil(klien, db, h, gudang_kota):  # noqa: F811
    from services.roll_service import TAHAN_LOT
    g, pid = gudang_kota, await _barang(db)
    await _roll(db, pid, g["w_rcm"], 30)
    sid = (await _pesan(klien, db, h, pid, 50, "strict_single")).json()["id"]
    rid = await _roll(db, pid, g["w_jkt"], 20, lot="L2")
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {"earmarked_for": {"type": "order", "id": sid, "source": TAHAN_LOT}}})
    x = {"id": sid, "header": {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"]}}
    assert (await _ubah(klien, h, x)).status_code == 200
    assert not (await db.inventory_rolls.find_one({"id": rid})).get("earmarked_for")


# ── pembuat pesanan lain ────────────────────────────────────────────────────────────────────────────────────────────
async def test_pengganti_retur_membawa_kota_dan_tempat_ambil(klien, db, h, gudang_kota, monkeypatch):  # noqa: F811
    from routers import sales_orders as rs
    from services import return_replacement_service as rr
    g, pid = gudang_kota, await _barang(db)
    await _roll(db, pid, g["w_srg"], 100)
    r = await _pesan(klien, db, h, pid, 40, fulfillment_method="ambil", pickup_date=BESOK, fulfillment_site_id=g["srg"])
    asal, isi = await _so(db, r.json()["id"]), {}

    class Cukup(Exception):
        pass

    async def tangkap(payload, _request):
        isi.update(payload.model_dump())
        raise Cukup

    async def kewajiban(_ret):
        return [{"product_id": pid, "conversion_error": "", "unit_price_base": 30_000, "sold_grade": "A", "qty_yard": 40}]
    monkeypatch.setattr(rs, "create_order", tangkap)
    monkeypatch.setattr(rr, "obligation", kewajiban)
    with pytest.raises(Cukup):
        await rr.create({"id": "ret_x", "number": "RET-X", "order_id": asal["id"], "customer_id": asal["customer_id"], "entity_id": KSC,
                         "return_type": "penggantian", "status": "credit_settled"}, [{"product_id": pid, "qty_yard": 40}], None, PELAKU)
    assert (isi["fulfillment_method"], isi["fulfillment_city"], isi["fulfillment_site_id"]) == ("ambil", "bandung", g["srg"])


async def test_roll_pilihan_tanpa_tempat_ambil_memakai_lokasi_rollnya(klien, db, h, gudang_kota):  # noqa: F811
    """Jual BS memilih karung dari stok lalu "Diambil": layarnya tidak bertanya tempat ambil. Dulu jatuh ke lokasi bawaan."""
    g, pid = gudang_kota, await _barang(db)
    rid = await _roll(db, pid, g["w_srg"], 50)
    cus = await _toko(db, "allow_mixed")
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "fulfillment_method": "ambil",
        "pickup_date": BESOK, "items": [{"product_id": pid, "quantity": 50, "unit": "yard", "purchase_mode": "roll",
                                         "roll_lines": [{"roll_id": rid, "take_qty": 50}]}]})
    assert r.status_code == 200, r.text
    so = await _so(db, r.json()["id"])
    assert (so["fulfillment_city"], so["fulfillment_site_id"]) == ("bandung", g["srg"])


def test_penjaga_mewajibkan_pemeriksaan_kota_pada_roll_pilihan():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/guardrails"))
    import verify_alokasi_pesanan as v
    asli = (Path(__file__).resolve().parents[1] / "services/alokasi_pesanan.py").read_text(encoding="utf-8")
    assert v.periksa_kota_roll(asli) == []
    assert v.periksa_kota_roll(asli.replace("    await periksa_kota(ctx, product_id, roll_ids)\n", ""))


# ── gabungan G1-D dan G1-I: gagal sesudah roll kota lain dilepas ────────────────────────────────────────────────────
async def test_gagal_di_tengah_memegang_lagi_roll_kota_asal(klien, db, h, dikirim, monkeypatch):
    from fastapi import HTTPException
    from services import so_override_service as svc
    x, g, pid = dikirim, dikirim["g"], dikirim["pid"]
    sebelum, asli = await _so(db, x["id"]), svc._susun_alokasi
    kali = []

    async def gagal(*a, **k):
        kali.append(1)
        if len(kali) == 1:
            raise HTTPException(status_code=503, detail="putus di tengah")
        return await asli(*a, **k)

    monkeypatch.setattr(svc, "_susun_alokasi", gagal)
    r = await _ubah(klien, h, x)
    assert r.status_code == 503, r.text
    assert await _per_gudang(db, x["id"], pid) == {g["w_jkt"]: 60}
    sesudah = await _so(db, x["id"])
    assert sesudah.get("fulfillment_method") == sebelum.get("fulfillment_method") and sesudah["backorders"] == sebelum["backorders"]
    for gudang, tersedia, dipesan in ((g["w_jkt"], 40, 60), (g["w_rcm"], 40, 0)):
        bal = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": gudang, "owner_entity_id": KSC})
        assert (bal["available_qty"], bal["reserved_qty"]) == (tersedia, dipesan)
