"""G1-F (KB-02, KB-03) — antar-PT: satu barang diretur sekali, dan satu transaksi hanya punya satu nasib.

Hitung tangan: transaksi 100 m × Rp 50.000 = 5.000.000. Dua draf retur masing-masing 100 m → yang pertama disetujui
(retur 5.000.000), yang kedua 409 (sisa 0); dulu keduanya disetujui dan retur 10.000.000 dari transaksi 5.000.000.
Balapan sungguhan (20 permintaan serentak) dibuktikan di MongoDB asli: `docs/gelombang-besar/hasil/G1-F.md`.
"""
from __future__ import annotations

import asyncio

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI

pytestmark = pytest.mark.anyio

JT = 1_000_000
KSC, KANDA = "ent_ksc", "ent_kanda"


def _barang(qty):
    return [{"product_id": "prd_g1f", "sku": "KAIN-G1F", "product_name": "Kain G1F", "unit": "meter", "quantity": qty,
             "unit_price": 50_000, "line_subtotal": qty * 50_000}]


def _pasangan(pid, status="received", qty=100):
    total = qty * 50_000
    base = {"pair_id": pid, "seller_entity_id": KSC, "buyer_entity_id": KANDA, "seller_entity_name": "PT Penjual",
            "buyer_entity_name": "PT Pembeli", "subtotal": total, "tax_amount": 0.0, "grand_total": total,
            "settled_amount": 0.0, "returned_amount": 0.0, "status": status, "items": _barang(qty), "timeline": [],
            "created_at": now_iso(), "created_by": "Orang Lain"}
    return [{**base, "id": f"{pid}_s", "number": f"S/{pid}", "role": "seller", "entity_id": KSC,
             "counterpart_id": f"{pid}_b", "counterpart_number": f"B/{pid}"},
            {**base, "id": f"{pid}_b", "number": f"B/{pid}", "role": "buyer", "entity_id": KANDA,
             "counterpart_id": f"{pid}_s", "counterpart_number": f"S/{pid}"}]


def _retur(rp, asal, qty=100):
    base = {"return_pair_id": rp, "origin_pair_id": asal, "origin_number": f"S/{asal}", "seller_entity_id": KSC,
            "buyer_entity_id": KANDA, "subtotal": qty * 50_000, "tax_amount": 0.0, "grand_total": qty * 50_000,
            "status": "draft", "items": _barang(qty), "timeline": [], "created_by": "Orang Lain", "created_at": now_iso()}
    return [{**base, "id": f"{rp}_ret", "role": "returner", "entity_id": KANDA, "number": f"RB/{rp}"},
            {**base, "id": f"{rp}_rcv", "role": "receiver", "entity_id": KSC, "number": f"RK/{rp}"}]


async def roll_pembeli(db, qty, nama):
    """P1-A (IC1) — menyetujui retur sekarang menahan rollnya, jadi barangnya harus sungguh ada di PT pembeli."""
    await db.inventory_rolls.insert_one({
        "id": f"rol_{nama}", "roll_no": f"R-{nama}", "product_id": "prd_g1f", "owner_entity_id": KANDA, "warehouse_id": "wh_g1f", "status": "available",
        "length_initial": qty, "length_remaining": qty, "length_reserved": 0, "unit": "meter", "lot": "L1", "unit_cost": 50_000, "grade": "A",
        "stage": "finished", "reserved_ref": None, "created_at": now_iso()})


@pytest.fixture(scope="module")
async def rekening(db):
    await db.bank_accounts.insert_many([
        {"id": "rek_g1f_ksc", "name": "Bank KSC", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar",
         "is_active": True},
        {"id": "rek_g1f_kanda", "name": "Bank Kanda", "entity_id": KANDA, "account_type": "bank",
         "cash_type": "kas_besar", "is_active": True}])
    return True


async def _asal(db, pid):
    return await db.interco_transactions.find_one({"id": f"{pid}_s"}, {"_id": 0})


async def _hidup(db, pid):
    """Jurnal hidup transaksi itu yang belum dibalik (kedua PT)."""
    return await db.journal_entries.count_documents({"source_type": "interco_transaction", "status": {"$ne": "void"},
                                                     "source_id": {"$regex": f"^{pid}:"}, "is_reversal": {"$ne": True},
                                                     "reversed_by_id": {"$in": [None, ""]}})


async def test_KB02_draf_kedua_untuk_barang_yang_sama_ditolak(aplikasi, db, klien, kepala_admin):
    await db.interco_transactions.insert_many(_pasangan("kb2a"))
    await roll_pembeli(db, 100, "kb2a")
    for rp in ("kb2a_1", "kb2a_2"):
        await db.interco_returns.insert_many(_retur(rp, "kb2a"))
    a = await klien.post("/api/interco/returns/kb2a_1_ret/approve", headers=kepala_admin, json={"note": ""})
    b = await klien.post("/api/interco/returns/kb2a_2_ret/approve", headers=kepala_admin, json={"note": ""})
    assert a.status_code == 200, a.text
    assert b.status_code == 409 and "tinggal 0" in b.text, b.text
    o = await _asal(db, "kb2a")
    assert o["returned_amount"] == 5 * JT and o["status"] == "returned" and "saga_lock" not in o
    dua = await db.interco_returns.find_one({"id": "kb2a_2_ret"})
    assert dua["status"] == "draft" and "saga_lock" not in dua   # masih bisa dibatalkan
    r = await klien.post("/api/interco/returns/kb2a_2_ret/cancel", headers=kepala_admin, json={"reason": "dobel draf"})
    assert r.status_code == 200, r.text


async def test_KB02_dua_draf_sebagian_yang_masih_muat_tetap_boleh(aplikasi, db):
    from services import interco_return_service as icret
    await db.interco_transactions.insert_many(_pasangan("kb2b"))
    await roll_pembeli(db, 80, "kb2b")
    for rp in ("kb2b_1", "kb2b_2"):
        await db.interco_returns.insert_many(_retur(rp, "kb2b", qty=40))
        await icret.approve(f"{rp}_ret", AKTOR_UJI)
    o = await _asal(db, "kb2b")
    assert o["returned_amount"] == 4 * JT and o["returned_qty"] == 80 and o["status"] == "received"


async def test_KB02_dua_draf_disetujui_bersamaan_satu_yang_lolos(aplikasi, db, monkeypatch):
    from services import interco_return_service as icret
    await db.interco_transactions.insert_many(_pasangan("kb2c"))
    await roll_pembeli(db, 300, "kb2c")
    for rp in ("kb2c_1", "kb2c_2", "kb2c_3"):
        await db.interco_returns.insert_many(_retur(rp, "kb2c"))
    asli = icret.repost_gl

    async def pelan(*a, **k):
        for _ in range(20):
            await asyncio.sleep(0)
        return await asli(*a, **k)
    monkeypatch.setattr(icret, "repost_gl", pelan)
    hasil = await asyncio.gather(*[icret.approve(f"kb2c_{i}_ret", AKTOR_UJI) for i in (1, 2, 3)], return_exceptions=True)
    assert len([h for h in hasil if not isinstance(h, Exception)]) == 1, hasil
    assert (await _asal(db, "kb2c"))["returned_amount"] == 5 * JT


async def test_KB03_batal_saat_konfirmasi_berjalan_ditolak(aplikasi, db, monkeypatch):
    """Batal yang membaca "draf" lalu menulis sesudah konfirmasi: dulu dokumen `cancelled` dengan dua jurnal hidup."""
    from services import interco_service as ics
    await db.interco_transactions.insert_many(_pasangan("kb3a", status="draft"))
    asli = ics.repost_gl

    async def pelan(*a, **k):
        for _ in range(30):
            await asyncio.sleep(0)
        return await asli(*a, **k)
    monkeypatch.setattr(ics, "repost_gl", pelan)
    k, b = await asyncio.gather(ics.confirm("kb3a_s", AKTOR_UJI), ics.cancel("kb3a_s", "Finance", "salah pilih PT"),
                                return_exceptions=True)
    assert isinstance(k, Exception) != isinstance(b, Exception), (k, b)
    dok = await db.interco_transactions.find({"pair_id": "kb3a"}).to_list(2)
    status = {d["status"] for d in dok}
    assert len(status) == 1 and not any("saga_lock" in d for d in dok)
    assert await _hidup(db, "kb3a") == (0 if status == {"cancelled"} else 2)


@pytest.mark.parametrize("jeda", [0, 3, 6, 10, 15])
async def test_KB03_lunas_dan_batal_bersamaan_satu_yang_lolos(aplikasi, db, rekening, monkeypatch, jeda):
    from services import interco_service as ics
    pid = f"kb3b{jeda}"
    await db.interco_transactions.insert_many(_pasangan(pid, status="draft"))
    await ics.confirm(f"{pid}_s", AKTOR_UJI)
    asli = ics._set_pair_status

    async def pelan(*a, **k):
        for _ in range(10):
            await asyncio.sleep(0)
        return await asli(*a, **k)
    monkeypatch.setattr(ics, "_set_pair_status", pelan)

    async def lunas():
        for _ in range(jeda):
            await asyncio.sleep(0)
        return await ics.create_settlement({"payer_entity_id": KANDA, "payee_entity_id": KSC, "method": "transfer",
                                            "transactions": [{"interco_id": f"{pid}_s"}]}, "Finance")
    a, b = await asyncio.gather(lunas(), ics.cancel(f"{pid}_s", "Manajer", "salah pilih PT"), return_exceptions=True)
    dok = await db.interco_transactions.find({"pair_id": pid}).to_list(2)
    kas = await db.cash_transactions.count_documents({"ref_type": "interco_settlement", "status": {"$ne": "void"},
                                                      "ref_id": (a or {}).get("id") if isinstance(a, dict) else "-"})
    assert not any("saga_lock" in d for d in dok)
    if isinstance(b, Exception):
        assert {d["status"] for d in dok} == {"settled"} and kas == 2, (a, b)
        assert await _hidup(db, pid) == 2
    else:
        assert isinstance(a, Exception), (a, b)
        assert {(d["status"], d["settled_amount"]) for d in dok} == {("cancelled", 0)}


async def test_KB03_yang_sudah_dilunasi_sebagian_tidak_bisa_dibatalkan(aplikasi, db):
    from services import interco_service as ics
    await db.interco_transactions.insert_many(
        [{**d, "settled_amount": 1 * JT} for d in _pasangan("kb3c", status="confirmed")])
    with pytest.raises(ics.IntercoError) as g:
        await ics.cancel("kb3c_s", "Manajer", "salah pilih PT")
    assert "sudah dilunasi" in str(g.value)


async def test_KB03_batal_saat_gudang_memproses_tugasnya_ditolak(aplikasi, db):
    from services import interco_service as ics
    await db.interco_transactions.insert_many(_pasangan("kb3d", status="confirmed"))
    await db.warehouse_transfers.insert_one({"id": "trn_kb3d", "code": "TRF-KB3D", "interco_pair_id": "kb3d",
                                             "status": "waiting_approval", "saga_lock": {"action": "transfer_approve",
                                                                                         "token": "x"}})
    with pytest.raises(ics.IntercoConflict):
        await ics.cancel("kb3d_s", "Manajer", "salah pilih PT")
    dok = await db.interco_transactions.find({"pair_id": "kb3d"}).to_list(2)
    assert {d["status"] for d in dok} == {"confirmed"} and not any("saga_lock" in d for d in dok)
