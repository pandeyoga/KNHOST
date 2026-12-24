"""Hitungan "pesanan menunggu keputusan" hanya berisi pesanan yang memang bisa diputuskan.

Harga khusus yang sudah ditolak = giliran sales (ajukan harga lain atau lanjut harga normal), jadi tidak ikut antrean manajer.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio


def _so(status, *persetujuan):
    i = f"so_x2_{uuid.uuid4().hex[:8]}"
    return {"id": i, "number": i, "entity_id": "ent_ksc", "status": status, "customer_name": "Toko Uji", "grand_total": 100000,
            "pending_approvals": [{"id": f"{i}_{n}", "type": "special_price", "status": s} for n, s in enumerate(persetujuan)]}


async def _terjaring(db, kueri, so):
    await db.sales_orders.insert_one(dict(so))
    return await db.sales_orders.count_documents({"$and": [{"id": so["id"]}, kueri]}) == 1


async def test_pesanan_yang_harganya_ditolak_tidak_dihitung_menunggu(db):
    from services.approval_backlog_service import QUEUES
    q = next(x[4] for x in QUEUES if x[0] == "sales_order")
    assert not await _terjaring(db, q, _so("waiting_approval", "rejected"))
    assert not await _terjaring(db, q, _so("waiting_approval", "approved", "rejected"))
    assert await _terjaring(db, q, _so("waiting_approval", "rejected", "pending"))
    assert await _terjaring(db, q, _so("waiting_approval", "pending"))
    assert await _terjaring(db, q, _so("reserved", "pending"))
    lama = _so("waiting_approval")   # pesanan lama tanpa daftar persetujuan tetap terhitung
    lama.pop("pending_approvals")
    assert await _terjaring(db, q, lama)
    assert not await _terjaring(db, q, _so("cancelled", "pending"))


async def test_tanya_kn_memakai_antrean_yang_sama():
    import inspect
    from services import ai_tools
    assert "Q_SO_MENUNGGU_ACC" in inspect.getsource(ai_tools)


async def test_alasan_sengketa_kontrabon_terbaca_bukan_kode(db):
    from services import approval_backlog_service as abs_
    kode = f"kode_{uuid.uuid4().hex[:6]}"
    await db.amendment_reasons.insert_one({"id": kode, "code": kode, "label": "Jumlah barang tidak cocok",
                                           "applies_to": ["contra_bon"], "status": "active"})
    i = f"cb_x2_{uuid.uuid4().hex[:8]}"
    await db.contra_bons.insert_one({"id": i, "number": i, "entity_id": "ent_ksc", "status": "disputed", "supplier_name": "PT Uji",
                                     "dispute_reason_code": kode, "created_at": "2020-01-01T00:00:00+00:00", "totals": {}})
    data = await abs_.queue_detail("contra_bon_dispute", "ent_ksc", 50)
    baris = next(r for r in data["rows"] if r["id"] == i)
    assert baris["note"] == "Jumlah barang tidak cocok"
