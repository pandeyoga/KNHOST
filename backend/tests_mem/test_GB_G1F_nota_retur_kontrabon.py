"""G1-F (KB-01, KB-14) — satu nota retur beli dipotong di SATU kontrabon, dan nota yang sudah dipotong tidak bisa
dibatalkan diam-diam.

Hitung tangan: faktur 1.000.000 di tiga kontrabon, satu nota retur 155.400. Tiga permintaan bersamaan → satu kontrabon
membayar 844.600, dua lainnya tetap 1.000.000 (dulu tiga-tiganya 844.600: pemasok kurang dibayar 310.800).
"""
from __future__ import annotations

import asyncio
import itertools

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
AKTOR = {"id": "user_admin_01", "name": "Budi Santoso"}
_n = itertools.count(1)


async def _bahan(db, n_kontrabon: int):
    from services import contra_bon_service as cbs
    await cbs.reasons()
    t = next(_n)
    sup, rid = f"sup_g1fkb_{t}", f"pret_g1fkb_{t}"
    await db.suppliers.insert_one({"id": sup, "name": f"Pemasok G1F {t}", "entity_id": KSC, "status": "active"})
    await db.purchase_returns.insert_one({
        "id": rid, "number": f"PRET-G1F-{t}", "debit_note_number": f"DN-G1F-{t}", "entity_id": KSC, "status": "approved",
        "supplier_outcome": "ap_credit", "ap_basis": "hutang", "supplier_id": sup, "total_amount": 140_000,
        "ppn_amount": 15_400, "grand_total": 155_400, "approved_at": now_iso(), "created_at": now_iso()})
    ids = []
    for i in range(n_kontrabon):
        bid = f"vb_g1fkb_{t}_{i}"
        await db.vendor_bills.insert_one({
            "id": bid, "bill_number": f"VB-G1F-{t}-{i}", "entity_id": KSC, "status": "posted", "supplier_id": sup,
            "supplier_name": f"Pemasok G1F {t}", "grand_total": 1_000_000, "subtotal": 1_000_000, "amount_paid": 0,
            "payments": [], "po_id": "", "bill_date": now_iso()[:10], "due_date": now_iso()[:10],
            "created_at": now_iso()})
        cb = await cbs.create({"supplier_id": sup, "entity_id": KSC, "bills": [{"bill_id": bid}]}, AKTOR, [KSC])
        ids.append(cb["id"])
    return rid, ids


def _lebar(monkeypatch):
    from services import nota_debit_service as nds   # PP-13 — pembaca "sudah dipakai" pindah ke pintu nota debit
    asli = nds.pakaian

    async def pelan(*a, **k):
        v = await asli(*a, **k)
        for _ in range(20):
            await asyncio.sleep(0)
        return v
    monkeypatch.setattr(nds, "pakaian", pelan)


async def test_KB01_tiga_kontrabon_bersamaan_nota_dipotong_sekali(aplikasi, db, monkeypatch):
    from services import contra_bon_service as cbs
    rid, ids = await _bahan(db, 3)
    _lebar(monkeypatch)
    isi = {"kind": "purchase_return", "ref_id": rid}
    hasil = await asyncio.gather(*[cbs.add_deduction(i, dict(isi), AKTOR, [KSC]) for i in ids], return_exceptions=True)
    assert len([h for h in hasil if not isinstance(h, Exception)]) == 1, hasil
    bersih = sorted([(await db.contra_bons.find_one({"id": i}))["totals"]["net_payable"] for i in ids])
    assert bersih == [844_600, 1_000_000, 1_000_000]
    assert not (await db.purchase_returns.find_one({"id": rid})).get("saga_lock")


async def test_KB01_berurutan_tetap_ditolak_dengan_nomor_kontrabon_dan_kunci_lepas(aplikasi, db):
    from services import contra_bon_service as cbs
    rid, (a, b) = await _bahan(db, 2)
    isi = {"kind": "purchase_return", "ref_id": rid}
    satu = await cbs.add_deduction(a, dict(isi), AKTOR, [KSC])
    with pytest.raises(cbs.ContraBonError) as g:
        await cbs.add_deduction(b, dict(isi), AKTOR, [KSC])
    assert satu["number"] in str(g.value)
    assert not (await db.purchase_returns.find_one({"id": rid})).get("saga_lock")


async def test_KB14_nota_yang_sudah_dipotong_tidak_bisa_dibatalkan(aplikasi, db):
    """Dulu pembatalannya berhasil: hutang di buku besar naik lagi sebesar nota tanpa tagihan."""
    from fastapi import HTTPException
    from services import contra_bon_service as cbs, purchase_return_service as prs
    rid, (a,) = await _bahan(db, 1)
    await db.purchase_returns.update_one({"id": rid}, {"$set": {"stock_adjusted": True, "supplier_status": "accepted_supplier"}})
    await db.inventory_rolls.insert_one({"id": f"roll_{rid}", "product_id": "p_x", "status": "returned_supplier",
                                         "owner_entity_id": KSC, "warehouse_id": "wh_x", "length_remaining": 10,
                                         "length_initial": 10})
    await db.inventory_movements.insert_one({"id": f"mov_{rid}", "ref_type": "purchase_return", "ref_id": rid,
                                             "type": "return_out", "roll_id": f"roll_{rid}", "quantity": 10})
    cb = await cbs.add_deduction(a, {"kind": "purchase_return", "ref_id": rid}, AKTOR, [KSC])
    with pytest.raises(HTTPException) as g:
        await prs.reverse_settlement(rid, "Budi Santoso", "uji")
    assert g.value.status_code == 409 and cb["number"] in g.value.detail
    ret = await db.purchase_returns.find_one({"id": rid})
    assert ret["status"] == "approved" and not ret.get("saga_lock")
    # potongannya dilepas → pembatalan kembali terbuka
    await cbs.remove_deduction(a, cb["deductions"][-1]["id"], AKTOR, [KSC])
    from services.nota_debit_service import tolak_bila_terpotong
    assert await tolak_bila_terpotong(await db.purchase_returns.find_one({"id": rid})) == ""
