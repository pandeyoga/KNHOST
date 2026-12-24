"""G6-C putaran 3 — komisi sales sesudah retur, untuk SETIAP putusan Finance per roll.

Tarif Rp 500/yd tanpa batas margin; satu pesanan 7 roll @ 10 yd dibayar lunas bulan ini, ditambah pesanan dunia uji (200 yd):
komisi awal = 270 × 500 = 135.000. Yang memotong komisi hanya barang yang KEMBALI tanpa ditukar:
  refund, saldo pelanggan   → −5.000 per roll
  tukar, diskon, tolak      → tetap (penggantinya tidak berkomisi lagi; diskon dan tolak: barang tetap di toko)
"""
import pytest

from pembantu_rqc import (KSC, _so_terkirim, balik, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, setujui)
from pembantu_rqc_klaim import _w
from services.book_date import tanggal_buku

PUTUSAN = {"refund": 5_000, "store_credit": 5_000, "exchange": 0, "discount": 0, "reject": 0}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    so = await _so_terkirim(db, _w(d), d["sari"], [(f"K{i}", 10.0, {}) for i in range(7)])
    d["rolls"].update(so["rolls"])
    d["so"]["K"] = so
    await db.products.update_one({"id": d["produk"]}, {"$set": {"category": "G6C3"}})
    await db.sales_orders.update_many({"customer_id": d["sari"]["id"]}, {"$set": {"items.0.category": "G6C3"}})
    await db.incentive_rates.insert_one({"id": "rate_g6c3", "entity_id": KSC, "category": "G6C3", "per_unit_amount": 500.0,
                                         "margin_cap_pct": 0.0, "status": "active"})
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def komisi(dunia) -> float:
    from services import sales_force_service as sf
    return (await sf.compute_commission(dunia["sales"]["id"], tanggal_buku()[:7], KSC))["total_incentive"]


async def retur(klien, h_sales, h, db, dunia, *kode: str) -> str:
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode])
    await db.sales_returns.update_one({"id": r["id"]}, {"$set": {"compensation": {"status": "decided", "lines": [
        {"kind": "discount", "product_id": dunia["produk"], "qty": 10, "amount": 50_000, "evidence_ids": ["a"]}]}}})
    await setujui(klien, h, r["id"])
    return r["id"]


async def test_G6C3_komisi_tiap_putusan(klien, h_sales, kepala_admin, db, dunia):
    kini = await komisi(dunia)
    assert kini == 135_000
    for i, (putus, potong) in enumerate(PUTUSAN.items()):
        rid = await retur(klien, h_sales, kepala_admin, db, dunia, f"K{i}")
        if putus == "reject":   # retur dua tahap menolak roll sebelum disetujui; alur lama menolaknya di penyelesaian
            await db.sales_returns.update_one({"id": rid}, {"$set": {"status": "inspected"}, "$unset": {"flow": ""}})
        r = await proses_uang(klien, kepala_admin, rid, {dunia["rolls"][f"K{i}"]["id"]: putus},
                              refund_account_id=dunia["rekening"], payout="store_credit" if putus == "discount" else "")
        assert r.status_code == 200, (putus, r.text)
        assert await komisi(dunia) == kini - potong, putus
        if putus != "reject":                                     # pembalikan mengembalikan komisinya, lalu diputus lagi
            assert (r := await balik(klien, kepala_admin, rid)).status_code == 200, r.text
            assert await komisi(dunia) == kini, putus
            if potong:                                            # sekali lagi, dan dibiarkan berlaku
                assert (await proses_uang(klien, kepala_admin, rid, {dunia["rolls"][f"K{i}"]["id"]: putus},
                                          refund_account_id=dunia["rekening"])).status_code == 200
                kini -= potong
                assert await komisi(dunia) == kini, putus


async def test_G6C3_komisi_putusan_campuran_satu_retur(klien, h_sales, kepala_admin, db, dunia):
    """Satu retur dua roll, putusannya berbeda dan bertahap: hanya roll yang di-refund yang memotong."""
    awal = await komisi(dunia)
    rid = await retur(klien, h_sales, kepala_admin, db, dunia, "K5", "K6")
    k5, k6 = dunia["rolls"]["K5"]["id"], dunia["rolls"]["K6"]["id"]
    assert (await proses_uang(klien, kepala_admin, rid, {k5: "exchange"})).status_code == 200
    assert await komisi(dunia) == awal
    r = await proses_uang(klien, kepala_admin, rid, {k6: "refund"}, refund_account_id=dunia["rekening"])
    assert r.status_code == 200, r.text
    assert await komisi(dunia) == awal - 5_000
