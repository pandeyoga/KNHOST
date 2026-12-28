"""C5 — server mati di tiap tulisan antara izin yang diberikan dan tugas gudang yang turun: penyapu menuntaskan, tepat satu tugas baru.
Cara `mati` dan `beku` (`test_GB_G7T_titik_mati`). Versi `kill -9` di MongoDB asli: `scripts/uji_mati/syarat_kirim.py`.

    cd backend && python -m pytest tests_mem/test_C5_mati.py -q -n 0 -k "biasa or khusus or sisa"
"""
from __future__ import annotations

import importlib

import pytest

from core_utils import now_iso
from pembantu_c5 import JUTA, KSC, _barang, _biasa, _id, _lepas, _menunggak, _pesanan_khusus, _sebagian, _so, _toko, _tugas, siap  # noqa: F401

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin = _g7t.mesin
pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("jalur", ["biasa", "khusus", "sisa"])
async def test_mati_di_tengah_sesudah_diizinkan(klien, db, siap, mesin, jalur):
    """Izin diputus, lalu servernya mati di tiap tulisan sampai tugasnya turun: penyapu menuntaskan, tepat satu tugas baru."""
    from services import niat, pegangan
    from services import special_order_phase2 as od2
    from services import syarat_kirim
    from services.backorder_service import auto_fulfill_backorders

    async def siapkan():
        if jalur == "khusus":
            cus = await _toko(db)
            od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
            await _menunggak(db, cus)
            await _barang(db, 100, prd=prd)
            await od2.on_goods_received(od)
        elif jalur == "sisa":
            cus, prd, oid = await _sebagian(klien, db, siap)
            await _menunggak(db, cus)
            await _barang(db, 40, prd=prd)
            await auto_fulfill_backorders(prd, KSC)
        else:
            cus, _, oid = await _biasa(klien, db, siap)
            await _menunggak(db, cus)
            await _lepas(klien, siap, oid, 409)
        await db.credit_overrides.insert_one({"id": _id("cro"), "customer_id": cus, "entity_id": KSC, "scope": "pesanan", "order_id": oid, "amount": 1 * JUTA,
                                              "remaining_amount": 1 * JUTA, "status": "approved", "valid_until": "", "used_by": [], "created_at": now_iso()})
        return cus, oid

    async def lihat(c):
        so = await _so(db, c[1])
        return ("saga_lock" in so, so["status"], bool(so.get("credit_hold")), bool(so.get("tugas_tertahan")), bool(so.get("lepas_lanjut")),
                sorted(t["quantity"] for t in await _tugas(db, c[1])), so["fulfillment"]["total_qty"] if so.get("fulfillment") else None,
                [(len(o.get("outbound_task_ids") or []), bool(o.get("shipping_error"))) async for o in db.special_orders.find({"linked_sales_order_id": c[1]})])

    async def lepaskan(c, k=0):
        from services import credit_gate as cg
        mesin.update(aktif=True, n=0, k=k)
        try:
            with pegangan.lingkup():
                await cg.recheck_holds(c[0], KSC, siap["finance"], "Izin kredit disetujui")
        except BaseException:  # noqa: BLE001 — proses mati
            pass
        finally:
            mesin.update(aktif=False)
    c = await siapkan()
    await lepaskan(c)
    utuh, banyak, rusak = await lihat(c), mesin["n"], []
    assert utuh[:5] == (False, "confirmed", False, False, False) and utuh[5] == ([40, 60] if jalur == "sisa" else [100]) and banyak >= 10, (banyak, utuh)
    for k in range(1, banyak + 1):
        c = await siapkan()
        beku = await _g7t.sampai_titik(mesin, lepaskan(c, k))
        await _g7t._tuakan(db)
        await db.sales_orders.update_many({"lepas_lanjut": {"$ne": None}}, {"$set": {"lepas_lanjut.sejak": "2020-01-01T00:00:00+00:00"}})
        await niat.sapu()
        await syarat_kirim.sapu()
        if beku:
            await _g7t.bangunkan(mesin, beku)
        hasil = await lihat(c)
        if hasil != utuh:
            rusak.append((k, hasil))
    assert not rusak, f"{jalur} {len(rusak)}/{banyak} utuh={utuh}\n" + "\n".join(map(str, rusak))
