"""G1-I putaran 3 butir 3 — terima hasil perbaikan / celup ulang dua kali bersamaan tidak mencatat susut dua kali.

Dulu susut ditulis sebelum roll diperiksa milik siapa, dan dokumennya tidak diklaim: penerima yang kalah tetap
meninggalkan mutasi susut (Laporan Mutasi selisih sebesar susutnya). Balapan dibuat pasti: penerimaan kedua dijalankan
tepat saat penerimaan pertama menulis mutasi pertamanya.

    python -m pytest backend/tests_mem/test_GB_G1-I_terima_ganda.py -n 0 -q
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Dict, Tuple

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI

_SPEK = importlib.util.spec_from_file_location("g1i_lot_mutasi", Path(__file__).with_name("test_GB_G1-I_lot_mutasi.py"))
lot = importlib.util.module_from_spec(_SPEK)
_SPEK.loader.exec_module(lot)

pytestmark = pytest.mark.anyio
KSC = lot.KSC


async def _terkirim(db, kind: str) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """(dokumen berstatus Dikirim, roll 30 yd, isi penerimaan: hasil 28, susut 2, biaya 50.000)."""
    from services import repair_order_service as rep
    pid = await lot._produk(db)
    r = await lot._roll(db, pid, 30)
    isi: Dict[str, Any] = {"kind": kind, "partner_type": "internal", "roll_ids": [r["id"]],
                           "cost": {"basis": "lumpsum", "rate": 50_000}}
    if kind == "celup_ulang":
        isi["target_product_id"] = await lot._produk(db)
    ro = await rep.create(isi, AKTOR_UJI, KSC)
    await rep.send(ro["id"], AKTOR_UJI)
    return ro, r, {"lines": [{"roll_id": r["id"], "qty_out": 28}]}


async def _jejak(db, ro: Dict[str, Any]) -> Tuple[list, int]:
    susut = await db.inventory_movements.find(
        {"source_document": ro["id"], "movement_type": "repair_loss"}, {"_id": 0, "quantity": 1}).to_list(None)
    return [x["quantity"] for x in susut], await db.journal_entries.count_documents(
        {"source_type": "repair_order", "source_id": ro["id"], "status": {"$ne": "void"}})


@pytest.mark.parametrize("kind", ["perbaikan", "celup_ulang"])
async def test_K3_U1_dua_penerimaan_bersamaan_satu_yang_jadi(db, monkeypatch, kind):
    from services import repair_order_service as rep
    ro, r, isi = await _terkirim(db, kind)
    asli, kedua = rep._movement, []

    async def menulis(*a, **kw):
        if not kedua:   # penerimaan kedua dan pembatalan masuk saat yang pertama sedang menulis
            kedua.append(None)
            for langkah in (rep.receive(ro["id"], isi, AKTOR_UJI), rep.cancel(ro["id"], AKTOR_UJI, "salah kirim bengkel")):
                try:
                    kedua.append(await langkah)
                except (HTTPException, rep.RepairError) as exc:
                    kedua.append(exc)
        return await asli(*a, **kw)
    monkeypatch.setattr(rep, "_movement", menulis)
    selesai = await rep.receive(ro["id"], isi, AKTOR_UJI)
    assert selesai["status"] == "done" and "saga_lock" not in selesai
    assert isinstance(kedua[1], HTTPException) and kedua[1].status_code == 409
    assert isinstance(kedua[2], rep.RepairError)
    assert await _jejak(db, ro) == ([2], 1)


async def test_K3_U2_gagal_sebelum_roll_berubah_kunci_lepas(db, monkeypatch):
    from services import repair_order_service as rep, roll_state
    ro, r, isi = await _terkirim(db, "perbaikan")
    asli = roll_state.transition

    async def gagal(*a, **kw):
        return False
    monkeypatch.setattr(roll_state, "transition", gagal)
    with pytest.raises(rep.RepairError):
        await rep.receive(ro["id"], isi, AKTOR_UJI)
    kini = await db.repair_orders.find_one({"id": ro["id"]}, {"_id": 0})
    assert kini["status"] == "sent" and "saga_lock" not in kini
    assert await _jejak(db, ro) == ([], 0)          # dulu susut sudah tercatat walau penerimaannya gagal
    monkeypatch.setattr(roll_state, "transition", asli)
    assert (await rep.receive(ro["id"], isi, AKTOR_UJI))["status"] == "done"
    assert await _jejak(db, ro) == ([2], 1)


async def test_K3_U3_gagal_sesudah_roll_berubah_tampil_di_kunci_saga(klien, kepala_admin, db, monkeypatch):
    from services import gl_service, repair_order_service as rep
    ro, r, isi = await _terkirim(db, "perbaikan")

    async def putus(*a, **kw):
        raise RuntimeError("putus di tengah")
    monkeypatch.setattr(gl_service, "_insert_entry", putus)
    with pytest.raises(RuntimeError):
        await rep.receive(ro["id"], isi, AKTOR_UJI)
    kini = await db.repair_orders.find_one({"id": ro["id"]}, {"_id": 0})
    assert kini["status"] == "sent" and kini["saga_lock"]["error"] == "putus di tengah"
    j = await klien.get("/api/saga-locks", headers=kepala_admin)
    assert j.status_code == 200 and ro["id"] in j.text


async def test_K3_U4_periode_tertutup_ditolak_sebelum_menulis(db, monkeypatch):
    from services import gl_service, repair_order_service as rep
    ro, r, isi = await _terkirim(db, "perbaikan")

    async def tertutup(*a, **kw):
        raise ValueError("Periode buku sudah ditutup.")
    monkeypatch.setattr(gl_service, "preflight_entry", tertutup)
    with pytest.raises(rep.RepairError) as e:
        await rep.receive(ro["id"], isi, AKTOR_UJI)
    assert "Periode buku" in str(e.value)
    roll = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert roll["repair_open"] == ro["id"] and await _jejak(db, ro) == ([], 0)
