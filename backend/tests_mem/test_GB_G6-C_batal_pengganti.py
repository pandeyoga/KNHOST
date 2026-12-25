"""G6-C putaran 3 — pesanan pengganti (tukar barang) yang dibayar saldo retur lalu dibatalkan atau kedaluwarsa.

Saldo retur harus kembali menjadi SALDO (bukan titipan), returnya lepas dari pesanan batal, dan pengganti baru bisa dibuat.
Uang lain yang dibayar toko ke pesanan pengganti tetap menjadi titipan. Semua lewat permintaan HTTP seperti dari layar.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_rqc import KSC, _so_terkirim, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, setujui, uid
from pembantu_rqc_klaim import _w


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    asal = await db.inventory_rolls.find_one({"id": d["rolls"]["RX"]["id"]}, {"_id": 0})
    for i in range(12):
        await db.inventory_rolls.insert_one({**asal, "id": uid("roll"), "roll_no": f"RL-G6C3-STOK{i}", "status": "available",
                                             "length": 100.0, "length_initial": 100.0, "length_remaining": 100.0,
                                             "warehouse_id": d["gdj"]})
    from services.roll_service import rebuild_balance
    await rebuild_balance(d["produk"], d["gdj"], KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def keadaan(db, dunia) -> Dict[str, float]:
    akun: Dict[str, float] = {}
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            akun[ln["account_code"]] = akun.get(ln["account_code"], 0) + float(ln.get("credit") or 0) - float(ln.get("debit") or 0)
    from services import store_credit_service as sc
    c = await db.customers.find_one({"id": dunia["sari"]["id"]}, {"_id": 0, "deposit_balance": 1})
    return {"saldo": await sc.balance(dunia["sari"]["id"], KSC), "titipan": round(float(c.get("deposit_balance") or 0), 2),
            "akun_saldo": round(akun.get("2-1450", 0), 2), "akun_titipan": round(akun.get("2-1400", 0), 2),
            "piutang": round(-akun.get("1-1200", 0), 2)}


async def tukar(klien, h_sales, h, db, dunia) -> Dict[str, Any]:
    """Pesanan lunas 1 roll 30 yd, Finance memutus Tukar → saldo 1.665.000 menunggu pengganti."""
    k = uid("T")[-6:].upper()
    so = await _so_terkirim(db, _w(dunia), dunia["sari"], [(k, 30.0, {})])
    dunia["rolls"].update(so["rolls"])
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k}])
    await setujui(klien, h, r["id"])
    u = await proses_uang(klien, h, r["id"], {so["rolls"][k]["id"]: "exchange"})
    assert u.status_code == 200, u.text
    return {"retur": r["id"], "roll": so["rolls"][k]["id"]}


async def pengganti(klien, h, db, dunia, x, yard: float = 30) -> Dict[str, Any]:
    r = await klien.post(f"/api/sales-returns/{x['retur']}/replacement-order", headers=h,
                         json={"items": [{"product_id": dunia["produk"], "qty_yard": yard}]})
    assert r.status_code == 200, r.text
    return await db.sales_orders.find_one({"id": r.json()["order"]["id"]}, {"_id": 0})


async def batal(klien, h, so_id: str):
    return await klien.post(f"/api/sales-orders/{so_id}/cancel", headers=h, json={"reason": "toko tidak jadi menukar"})


async def bebas(db, x, so_id: str) -> None:
    """Retur tidak lagi tertaut ke pesanan mati dan rollnya kembali menunggu pengganti."""
    d = await db.sales_returns.find_one({"id": x["retur"]}, {"_id": 0})
    assert (d["exchange_pending"], d["replacement_order_id"], d["replaced_roll_ids"]) == (True, "", []), d
    assert d["exchange_credit_open"] == 1_665_000 and d["replacement_history"][-1]["order_id"] == so_id, d
    red = await db.store_credit_redemptions.find({"allocations.order_id": so_id}, {"_id": 0, "status": 1}).to_list(5)
    assert red and {r["status"] for r in red} == {"void"}, red


async def test_G6C3_batal_pengganti_mengembalikan_saldo(klien, h_sales, kepala_admin, db, dunia):
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    awal = await keadaan(db, dunia)
    for _ in range(2):                                            # dibatalkan, dibuat lagi, dibatalkan lagi
        so = await pengganti(klien, kepala_admin, db, dunia, x)
        assert so["payments"] and (await keadaan(db, dunia))["saldo"] < awal["saldo"]
        r = await batal(klien, kepala_admin, so["id"])
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "cancelled" and not r.json().get("advance_to_deposit"), r.json()
        assert await keadaan(db, dunia) == awal
        await bebas(db, x, so["id"])
        assert not await db.inventory_rolls.count_documents({"reserved_ref": so["id"]})
    assert (await batal(klien, kepala_admin, so["id"])).status_code == 409                  # sudah batal
    assert await keadaan(db, dunia) == awal


async def test_G6C3_uang_lain_di_pengganti_menjadi_titipan(klien, h_sales, kepala_admin, db, dunia):
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    awal = await keadaan(db, dunia)
    so = await pengganti(klien, kepala_admin, db, dunia, x, yard=45)                          # lebih besar dari nilai tukar
    r = await klien.post("/api/ar-receipts", headers=kepala_admin, json={
        "customer_id": dunia["sari"]["id"], "amount": 200_000, "method": "transfer", "entity_id": KSC,
        "account_id": dunia["rekening"], "reference_no": uid("TRF"), "allocations": [{"order_id": so["id"], "amount": 200_000}]})
    assert r.status_code == 200, r.text
    r = await batal(klien, kepala_admin, so["id"])
    assert r.status_code == 200 and r.json()["advance_to_deposit"] == 200_000, r.text
    akhir = await keadaan(db, dunia)
    assert (akhir["saldo"], akhir["titipan"]) == (awal["saldo"], awal["titipan"] + 200_000), (awal, akhir)
    assert (akhir["akun_saldo"], akhir["akun_titipan"]) == (awal["akun_saldo"], awal["akun_titipan"] + 200_000)
    await bebas(db, x, so["id"])


async def test_G6C3_saldo_gagal_kembali_pesanan_tidak_jadi_batal(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    from services import store_credit_service as sc
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    awal = await keadaan(db, dunia)
    so = await pengganti(klien, kepala_admin, db, dunia, x)
    pakai = await keadaan(db, dunia)
    roll = await db.inventory_rolls.count_documents({"reserved_ref": so["id"]})

    async def gagal(*a, **k):
        raise RuntimeError("basis data putus")
    with monkeypatch.context() as m:
        m.setattr(sc, "reverse_redemption", gagal)
        r = await batal(klien, kepala_admin, so["id"])
    assert r.status_code == 409 and "belum dibatalkan" in r.json()["detail"] and "basis data" not in r.text, r.text
    kini = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert kini["status"] == so["status"] and not kini.get("saga_lock")
    assert await db.inventory_rolls.count_documents({"reserved_ref": so["id"]}) == roll
    assert await keadaan(db, dunia) == pakai
    r = await batal(klien, kepala_admin, so["id"])                                           # diulang: tuntas
    assert r.status_code == 200, r.text
    assert await keadaan(db, dunia) == awal
    await bebas(db, x, so["id"])


async def test_G6C3_pengganti_kedaluwarsa_mengembalikan_saldo(klien, h_sales, kepala_admin, db, dunia):
    from services import inventory_service as inv
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    awal = await keadaan(db, dunia)
    so = await pengganti(klien, kepala_admin, db, dunia, x)
    lewat = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "reserved", "reservation_expires_at": lewat,
                                                                 "updated_at": now_iso()}})
    assert await inv.expire_old_reservations() >= 1
    assert (await db.sales_orders.find_one({"id": so["id"]}))["status"] == "expired"
    assert await keadaan(db, dunia) == awal
    await bebas(db, x, so["id"])
