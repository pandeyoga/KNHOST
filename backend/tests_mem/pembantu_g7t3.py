"""Pembantu uji G7-T3: menjalankan skenario `scripts/uji_mati/keuangan.py` dan `pembelian.py` di database tiruan."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "uji_mati"))
import keuangan as ku  # noqa: E402
import pembelian as beli  # noqa: E402


def serempak(db):
    """Database tiruan yang sama, dibaca tanpa `await`."""
    from db import client
    return client._AsyncMongoMockClient__client[db.name]  # noqa: SLF001


async def jalan(klien, h, g):
    try:
        x = next(g)
        while True:
            m, jalur, isi = x
            r = await klien.request(m, "/api" + jalur, headers={**h, "X-Entity-Id": ku.KSC}, json=isi)
            assert r.status_code in (200, 201), (m, jalur, r.status_code, r.text[:500])
            x = g.send(r.json())
    except StopIteration as e:
        return e.value


@pytest.fixture(scope="module")
async def dunia_uang(klien, kepala_admin, db):
    return await jalan(klien, kepala_admin, ku.dunia(serempak(db)))


async def _tuakan_uang(db):
    """Tambahan untuk `_tuakan`: kunci per rekening, kunci tutup buku, dan status antara dokumen yang dilanjutkan penyapu."""
    from datetime import datetime, timedelta, timezone
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    from services.posting_registry import KINDS
    for c in {"purchase_orders", "period_closings", *(s["collection"] for s in KINDS.values())}:
        await db[c].update_many({}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await db.special_orders.update_many({"pricing.locked_at": {"$exists": True}}, {"$set": {"pricing.locked_at": lalu}})
    for c, f in (("petty_float_locks", "mulai"), ("cash_advance_locks", "mulai"), ("period_close_locks", "started_at"), ("cash_count_locks", "mulai")):
        await db[c].update_many({f: {"$exists": True}}, {"$set": {f: lalu}})


async def mati_tiap_titik(nama, klien, h, db, w, mesin, monkeypatch):
    import test_GB_G7T_titik_mati as tm
    asal = tm._tuakan

    async def tuakan(d):
        await asal(d)
        await _tuakan_uang(d)
    monkeypatch.setattr(tm, "_tuakan", tuakan)
    siap, aksi, lihat = {**ku.S, **beli.S}[nama]
    m = serempak(db)

    async def siapkan():
        return await jalan(klien, h, siap(m, w))

    async def baca(c):
        return lihat(m, c)

    def kirim(c):
        jalur, *sisa = aksi(c)
        return ("/api" + jalur, *sisa)
    await tm._tiap_titik(db, klien, {**h, "X-Entity-Id": ku.KSC}, mesin, siapkan, kirim, baca)
