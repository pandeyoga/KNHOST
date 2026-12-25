"""G5-D — Meja Keuangan pada data besar: rincian hanya untuk baris yang tampil; jumlah, nilai, dan umurnya tetap dari semua."""
import pytest

from tests_mem.g5d_catat import catat

PT_PESANAN, PT_SJ = "ent_g5d_pesanan", "ent_g5d_sj"


@pytest.fixture(scope="module")
async def dunia(aplikasi, db):
    from services import config_resolver as cr
    for eid, pemicu in ((PT_PESANAN, "pesanan"), (PT_SJ, "surat_jalan")):
        await db.business_entities.insert_one({"id": eid, "name": eid, "code": eid[-3:].upper(), "status": "active"})
        await cr.set_value("tax.pemicu_faktur", pemicu, scope_type="entity", scope_id=eid, reason="uji meja keuangan")
    await db.customers.insert_many([{"id": f"cus_mk_{i}", "name": f"Toko MK {i}", "npwp": f"00.{i:03d}", "entity_id": PT_PESANAN,
                                     "status": "active"} for i in range(230)])
    pesanan = []
    for eid in (PT_PESANAN, PT_SJ):
        for i in range(230):
            pesanan.append({"id": f"so_{eid}_{i}", "number": f"MK-{eid[-2:]}-{i:03d}", "status": "confirmed", "entity_id": eid, "customer_id": f"cus_mk_{i}",
                            "customer_name": f"Toko MK {i}", "is_pkp": True, "ppn_amount": 11000, "dpp": 100000, "grand_total": 111000,
                            "payment_status": "unpaid", "created_at": f"2026-01-01T{i // 60:02d}:{i % 60:02d}:00+00:00", "items": []})
    await db.sales_orders.insert_many(pesanan)
    await db.tax_invoices.insert_one({"id": "fkt_mk", "order_id": f"so_{PT_PESANAN}_0", "status": "normal", "entity_id": PT_PESANAN})


def _antrean(d):
    return next(q for q in d["queues"] if q["id"] == "siap_faktur_pajak")


async def test_rincian_faktur_hanya_untuk_baris_yang_tampil(dunia, db, monkeypatch):
    from services import work_desk_service as wds
    with catat(monkeypatch, db) as c:
        q = _antrean(await wds.finance_desk({"id": "u", "role": "admin"}, {"entity_id": PT_PESANAN}, [PT_PESANAN]))
    assert (q["count"], q["shown"], q["total_value"]) == (229, 200, 229 * 111000.0)
    assert q["rows"][0]["ref_id"] == f"so_{PT_PESANAN}_1" and q["rows"][0]["customer_npwp"] == "00.001"
    assert q["rows"][199]["ref_id"] == f"so_{PT_PESANAN}_200" and q["rows"][199]["dpp"] == 100000.0
    assert q["oldest_age_days"] == max(r["age_days"] for r in q["rows"])
    npwp = [b for b in c.baca("customers") if "npwp" in (b.kolom or ())]
    assert npwp and max(b.dokumen for b in npwp) <= 200
    # pesanan yang dibaca dengan nama toko (rincian baris) hanya yang tampil; sisanya cukup nilai dan tanggalnya
    rinci = [b for b in c.baca("sales_orders") if "customer_name" in (b.kolom or ()) and "ppn_amount" in str(b.kolom)]
    assert rinci and max(b.dokumen for b in rinci) <= 200


async def test_pt_yang_fakturnya_lahir_dari_surat_jalan_tidak_dibaca(dunia, db, monkeypatch):
    from services import work_desk_service as wds
    with catat(monkeypatch, db) as c:
        q = _antrean(await wds.finance_desk({"id": "u", "role": "admin"}, {"entity_id": PT_SJ}, [PT_SJ]))
    assert (q["count"], q["rows"]) == (0, [])
    assert not [b for b in c.baca("sales_orders") if "ppn_amount" in str(b.saring) and b.dokumen > 1]


async def test_gabungan_pt_sama_dengan_pt_yang_memakai_pesanan(dunia):
    from services import work_desk_service as wds
    gabung = _antrean(await wds.finance_desk({"id": "u", "role": "admin"}, {"entity_id": {"$in": [PT_PESANAN, PT_SJ]}}, [PT_PESANAN, PT_SJ]))
    satu = _antrean(await wds.finance_desk({"id": "u", "role": "admin"}, {"entity_id": PT_PESANAN}, [PT_PESANAN]))
    assert gabung == satu


def test_antrean_berat_punya_indeks():
    from indexes import INDEX_SPECS
    ada = [tuple(k for k, _ in s) for s in INDEX_SPECS["sales_orders"]]
    for wajib in (("entity_id", "payment_status", "status"), ("sample_payment_status", "entity_id"), ("entity_id", "ppn_amount")):
        assert wajib in ada, wajib
