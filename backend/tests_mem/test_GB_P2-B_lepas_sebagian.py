"""P2-B butir 12 — melepas sebagian roll pesanan (kiriman diubah jadi ambil di kota lain, jumlah diturunkan, barang kurang saat
diambil): mutasinya ikut walau servernya mati tepat di sebelah perubahan rollnya, dan tidak pernah dua kali."""
import uuid

import pytest

from services import roll_service as rs

pytestmark = pytest.mark.anyio


class Mati(BaseException):
    pass


async def _pesanan(db, *panjang):
    t = uuid.uuid4().hex[:8]
    c = {"so": f"so_{t}", "p": f"prd_{t}", "w": f"wh_{t}", "r": [f"r_{t}_{i}" for i in range(len(panjang))]}
    await db.products.insert_one({"id": c["p"], "sku": t, "base_unit": "meter"})
    for r, p in zip(c["r"], panjang):
        await db.inventory_rolls.insert_one({"id": r, "product_id": c["p"], "warehouse_id": c["w"], "owner_entity_id": "ent_ksc", "unit": "meter",
                                             "status": "committed", "length_remaining": p, "length_initial": p, "updated_at": "2026-01-01",
                                             "reserved_ref": {"type": "sales_order", "id": c["so"]}})
    return c


async def _keadaan(db, c):
    m = await db.inventory_movements.find({"source_document": c["so"]}).to_list(None)
    r = await db.inventory_rolls.find({"product_id": c["p"]}).sort("id", 1).to_list(None)
    return sorted((x["roll_id"], x["quantity"]) for x in m), [(x["status"], float(x.get("length_reserved") or 0)) for x in r]


@pytest.mark.parametrize("putusan", ["", "putusan_1"])
@pytest.mark.parametrize("kapan", ["sebelum", "sesudah"])
@pytest.mark.parametrize("lepas", [50, 30])
async def test_mati_di_sebelah_perubahan_roll(klien, db, monkeypatch, putusan, kapan, lepas):
    c = await _pesanan(db, 50.0, 80.0)
    asli = rs._rs.transition

    async def mati(*a, **k):
        if kapan == "sesudah":
            await asli(*a, **k)
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rs._rs, "transition", mati)
        with pytest.raises(Mati):
            await rs.release_order_rolls_partial(c["so"], c["p"], c["w"], lepas, putusan_id=putusan)
    if kapan == "sebelum":   # rollnya belum lepas: pelanjut melepasnya lagi
        assert await rs.release_order_rolls_partial(c["so"], c["p"], c["w"], lepas, putusan_id=putusan) == lepas
    mutasi, roll = await _keadaan(db, c)
    assert mutasi == [(c["r"][0], lepas)], mutasi
    assert roll == [("available", 50.0 - lepas), ("committed", 0.0)]


async def test_roll_tidak_jadi_lepas_tidak_meninggalkan_mutasi(klien, db, monkeypatch):
    """Gudang lebih dulu memindai rollnya: rollnya tetap dipegang pesanan, jadi mutasi lepasnya ditarik."""
    c = await _pesanan(db, 50.0)
    asli = rs._rs.transition

    async def didahului(rid, *a, **k):
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "picked"}})
        return await asli(rid, *a, **k)
    monkeypatch.setattr(rs._rs, "transition", didahului)
    assert await rs.release_order_rolls_partial(c["so"], c["p"], c["w"], 50) == 0
    assert await _keadaan(db, c) == ([], [("picked", 0.0)])


async def test_dilepas_lalu_dipegang_lalu_dilepas_lagi_dua_mutasi(klien, db):
    c = await _pesanan(db, 50.0)
    await rs.release_order_rolls_partial(c["so"], c["p"], c["w"], 50)
    assert await rs._rs.transition(c["r"][0], "reserved", from_="available", reason="uji", action="uji",
                                   extra_set={"reserved_ref": {"type": "sales_order", "id": c["so"]}})
    await rs.release_order_rolls_partial(c["so"], c["p"], c["w"], 50)
    assert (await _keadaan(db, c))[0] == [(c["r"][0], 50)] * 2


@pytest.mark.parametrize("semua", [False, True])
async def test_roll_tersentuh_di_sela_mati_dan_diteruskan(klien, db, monkeypatch, semua):
    """Rak atau alat memperbarui rollnya sebelum pelanjut datang: tetap satu mutasi (juga untuk pelepasan seluruh pesanan)."""
    c = await _pesanan(db, 50.0)
    await db.inventory_rolls.update_one({"id": c["r"][0]}, {"$set": {"status_history": [rs._rs.history_entry("committed", "reserved", reason="uji")]}})
    lepas = (lambda: rs.release_order_rolls(c["so"])) if semua else (lambda: rs.release_order_rolls_partial(c["so"], c["p"], c["w"], 50))

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rs._rs, "transition", mati)
        with pytest.raises(Mati):
            await lepas()
    await db.inventory_rolls.update_one({"id": c["r"][0]}, {"$set": {"updated_at": "2026-02-02", "bin_id": "B1"}})
    assert await lepas() == 50
    assert await _keadaan(db, c) == ([(c["r"][0], 50)], [("available", 0.0)])
