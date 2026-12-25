"""G2-C putaran 3 (INV-PUTUS-01) — pintu status menolak tulisan status yang tidak menyebut status asalnya, saat tulisannya terjadi.

Penjaga kode membaca teks program, jadi status lewat variabel, `dict(...)`, atau pembantu penulis lolos darinya. Pintu ini melihat
tulisan yang sebenarnya: galat saat uji, peringatan di log (sekali per tempat) saat produksi."""
import logging

import pytest

from core_utils import now_iso
from services import pintu_status as ps

pytestmark = pytest.mark.anyio


async def _retur(db, i, **k):
    await db.sales_returns.insert_one({"id": i, "number": i, "entity_id": "ent_ksc", "status": "draft", "created_at": now_iso(), **k})
    return i


def _tanpa(ubah):
    return pytest.raises(ps.StatusTanpaSyarat, match="tanpa status asal")


@pytest.fixture
def bersih():
    yield
    ps.TANPA_SYARAT.clear()   # pelanggaran di uji ini disengaja


async def test_tulisan_tanpa_status_asal_ditolak_saat_uji(db, aplikasi, bersih):
    i, jadi = await _retur(db, "rt_tanpa"), "approved"
    isi = dict(status=jadi)   # bentuk yang tidak terbaca penjaga kode
    with _tanpa(isi):
        await ps.tulis("sales_returns", {"id": i}, {"$set": isi})
    with _tanpa(isi):
        await ps.ambil("sales_returns", {"id": i}, {"$set": isi})
    with _tanpa(isi):
        await ps.ganti("sales_returns", {"id": i}, {"id": i, **isi})
    with _tanpa(isi):
        await ps.tulis_banyak("sales_returns", {"entity_id": "ent_ksc", "id": i}, {"$set": isi})
    with _tanpa(isi):
        await ps.tulis("sales_returns", {"id": i}, {"$set": isi}, upsert=True)
    with _tanpa(isi):
        await ps.tulis("rfqs", {"id": i}, {"$set": isi})   # koleksi tanpa linimasa juga
    assert (await db.sales_returns.find_one({"id": i}))["status"] == "draft"
    assert len(ps.TANPA_SYARAT) == 6 and all("test_GB_G2C_status_bersyarat.py" in t for t in ps.TANPA_SYARAT)


async def test_tulisan_bersyarat_atau_beralasan_diterima(db, aplikasi):
    i = await _retur(db, "rt_syarat", updated_at="lama")
    sah = [({"status": "draft"}, {}), ({"status": {"$in": ["draft", "approved"]}}, {}), ({"$and": [{"status": {"$ne": "cancelled"}}]}, {}),
           ({"$or": [{"status": "approved"}, {"status": None}]}, {}), ({"$expr": {"$eq": ["$status", "approved"]}}, {}),
           ({}, {"hanya_dari": "approved"}), ({}, {"hanya_dari": {"reversed": {"$ne": True}}}),
           ({}, {"tanpa_syarat": "status turunan dihitung ulang dari isi terkini"})]
    for saring, k in sah:
        r = await ps.tulis("sales_returns", {"id": i, **saring}, {"$set": {"status": "approved"}}, **k)
        assert r.matched_count == 1, (saring, k)
    r = await ps.tulis("sales_returns", {"id": i, "updated_at": "lama"}, {"$set": {"status": "approved"}})   # pegangan: isi yang dibaca
    assert r.matched_count == 1
    await ps.tulis("sales_returns", {"id": i}, {"$set": {"notes": "bukan status"}})
    assert not ps.TANPA_SYARAT


@pytest.mark.parametrize("saring", [{"$or": [{"status": "draft"}, {"number": "x"}]}, {"status": {"$exists": True}}, {"saga_lock": {"$exists": False}}])
async def test_syarat_semu_tidak_dihitung(db, aplikasi, bersih, saring):
    i = await _retur(db, f"rt_semu_{len(str(saring))}")
    with _tanpa(saring):
        await ps.tulis("sales_returns", {"id": i, **saring}, {"$set": {"status": "approved"}})
    with _tanpa(saring):
        await ps.tulis("sales_returns", {"id": i}, {"$set": {"status": "approved"}}, tanpa_syarat="pokoknya")


async def test_produksi_hanya_memperingatkan(db, aplikasi, monkeypatch, caplog):
    monkeypatch.delenv("KN_PINTU_KETAT")
    monkeypatch.setattr(ps, "_SUDAH_DICATAT", set())
    i = await _retur(db, "rt_produksi")
    with caplog.at_level(logging.WARNING, logger="pintu_status"):
        for s in ("approved", "draft"):
            assert (await ps.tulis("sales_returns", {"id": i}, {"$set": {"status": s}})).modified_count == 1, "pekerjaannya tetap jalan"
    catatan = [r for r in caplog.records if "tanpa syarat status asal" in r.getMessage()]
    assert len(catatan) == 1 and "test_produksi_hanya_memperingatkan" in catatan[0].getMessage(), "sekali per tempat, dan menyebut tempatnya"
    assert not ps.TANPA_SYARAT
