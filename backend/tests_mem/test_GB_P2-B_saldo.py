"""P2-B butir 7 — satu baris saldo per barang × gudang × PT. Dua proses yang menghitung barang baru di gudang yang sama dulu
masing-masing melahirkan baris, lalu semua layar yang menjumlahkan saldo menampilkan stok dua kali. Kini baris lahir dengan `_id`
tetap (tabrakannya diulang), dan baris dobel yang sudah ada disatukan saat dihitung ulang dan saat aplikasi menyala.
Bersamaan sungguhan (dua proses) diuji di MongoDB asli: `scripts/uji_mati/saldo_dobel.py`."""
import uuid

import pytest
from pymongo.errors import DuplicateKeyError

from services import baris_saldo, roll_service as rs


pytestmark = pytest.mark.anyio


async def _segmen(db, *, panjang=(50.0,)):
    t = uuid.uuid4().hex[:8]
    seg = (f"prd_{t}", f"wh_{t}", "ent_ksc")
    await db.products.insert_one({"id": seg[0], "sku": t, "base_unit": "meter"})
    for i, p in enumerate(panjang):
        await db.inventory_rolls.insert_one({"id": f"r_{t}_{i}", "product_id": seg[0], "warehouse_id": seg[1], "owner_entity_id": seg[2],
                                             "status": "available", "length_remaining": p, "unit": "meter"})
    return seg


async def _baris(db, seg):
    return [(b["on_hand_qty"], b["available_qty"]) for b in await db.inventory_balances.find({"product_id": seg[0]}).to_list(None)]


async def _dobel(db, seg, *angka):
    for i, q in enumerate(angka):
        await db.inventory_balances.insert_one({"id": f"bal_{uuid.uuid4().hex[:10]}", "product_id": seg[0], "warehouse_id": seg[1],
                                                "owner_entity_id": seg[2], "on_hand_qty": q, "available_qty": q,
                                                "rebuild_ticket": 3 + 4 * i, "rebuild_applied": 3 + 4 * i})


async def test_baris_saldo_lahir_dengan_id_tetap(klien, db):
    seg = await _segmen(db)
    await rs.rebuild_balance(*seg)
    a = await db.inventory_balances.find_one({"product_id": seg[0]})
    await db.inventory_balances.delete_many({"product_id": seg[0]})
    await rs.rebuild_balance(*seg)
    b = await db.inventory_balances.find_one({"product_id": seg[0]})
    assert a["_id"] == b["_id"] and a["id"] == b["id"], (a, b)
    assert await _baris(db, seg) == [(50.0, 50.0)]


async def test_kalah_melahirkan_baris_lalu_memakai_baris_pemenang(klien, db, monkeypatch):
    """Proses lain melahirkan baris yang sama tepat di antara pencarian dan penulisan kita: server menjawab kunci kembar."""
    seg = await _segmen(db)
    asli, kali = type(db.inventory_balances).find_one_and_update, []

    async def kalah_sekali(self, saring, *a, **k):
        if self.name == "inventory_balances" and saring.get("product_id") == seg[0] and not kali:
            kali.append(1)
            await asli(self, saring, *a, **k)
            raise DuplicateKeyError("E11000")
        return await asli(self, saring, *a, **k)
    monkeypatch.setattr(type(db.inventory_balances), "find_one_and_update", kalah_sekali)
    await rs.rebuild_balance(*seg)
    assert kali and await _baris(db, seg) == [(50.0, 50.0)]


@pytest.mark.parametrize("sesudah", ["ada", "habis"])
async def test_baris_dobel_lama_disatukan_saat_dihitung_ulang(klien, db, sesudah):
    seg = await _segmen(db)
    await _dobel(db, seg, 50.0, 50.0)
    if sesudah == "habis":
        await db.inventory_rolls.update_many({"product_id": seg[0]}, {"$set": {"status": "consumed", "length_remaining": 0.0}})
    await rs.rebuild_balance(*seg)
    assert await _baris(db, seg) == ([(50.0, 50.0)] if sesudah == "ada" else [(0.0, 0.0)])


async def test_menyala_menyatukan_yang_dobel_dan_tidak_membuang_saldo_tanpa_roll(klien, db):
    beroll, tanpa, kosong, tunggal = [await _segmen(db, panjang=p) for p in ((30.0, 20.0), (), (), ())]
    await _dobel(db, beroll, 50.0, 40.0)
    await _dobel(db, tanpa, 80.0, 0.0)       # saldo lama yang tidak pernah punya roll: angkanya tetap ada
    await _dobel(db, kosong, 0.0, 0.0)
    await _dobel(db, tunggal, 70.0)          # tidak dobel: tidak disentuh
    await baris_saldo.satukan_saldo_dobel()
    assert await _baris(db, beroll) == [(50.0, 50.0)]
    assert await _baris(db, tanpa) == [(80.0, 80.0)]
    assert await _baris(db, kosong) == [(0.0, 0.0)]
    assert await _baris(db, tunggal) == [(70.0, 70.0)]
    beda = await _segmen(db, panjang=())
    await _dobel(db, beda, 80.0, 60.0)       # dua angka berbeda tanpa roll: tidak ditebak, dibiarkan dan dicatat
    assert await baris_saldo.satukan_saldo_dobel() == 0
    assert sorted(await _baris(db, beda)) == [(60.0, 60.0), (80.0, 80.0)]


async def test_aplikasi_menyala_memanggilnya(klien, db):
    import inspect

    import bootstrap
    assert "satukan_saldo_dobel" in inspect.getsource(bootstrap.run_bootstrap)
