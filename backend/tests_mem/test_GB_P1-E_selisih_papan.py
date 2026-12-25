"""P1-E (M-1) — kartu Selisih pembayaran di Persetujuan menyebut jumlah selisihnya dan arahnya, bukan nilai kwitansi."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("arah,delta,teks", [("under", -12_500.0, "Kurang bayar"), ("over", 40_000.0, "Lebih bayar")])
async def test_papan_selisih_menyebut_jumlahnya(db, arah, delta, teks):
    from core_utils import new_id, now_iso
    from services.approval_backlog_service import queue_detail
    i = new_id("arr")
    await db.ar_receipts.insert_one({"id": i, "number": i.upper(), "entity_id": "ent_ksc", "customer_name": "Toko Uji", "status": "posted",
                                     "method": "transfer", "amount": 1_000_000.0, "created_at": now_iso(),
                                     "variance": {"needs_decision": True, "decision_id": "", "direction": arah, "delta": delta}})
    papan = await queue_detail("payment_variance", limit=200)
    baris = next(r for r in papan["rows"] if r["id"] == i)
    assert baris["amount"] == abs(delta) and baris["note"] == teks, baris
