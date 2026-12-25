"""P1-A (KM1) — Pencocokan angka insentif: jurnal pembalik ikut dihitung, untuk SEMUA jenis jurnal pembentuk omzet.

Temuan X2B KM1: retur jual yang dibalik membuat buku terbaca 0 padahal jurnalnya +X −X +X; layar menulis "Jurnal pendapatan ada
di bulan lain". Uji ini berjalan per isi `REVENUE_SOURCES`: jenis baru yang pembaliknya terlewat langsung merah.
"""
import pytest
from pembantu import pt_uji

from core_utils import new_id
from services import gl_service as gl
from services import incentive_facts as inf

pytestmark = pytest.mark.anyio


async def _jurnal(db, eid, jenis, pesanan, nilai, tgl="2026-11-05"):
    """Satu jurnal pendapatan jenis itu, bertaut ke pesanannya dengan cara yang sama seperti dokumen aslinya."""
    sid, ref = new_id("dok"), {"order_id": pesanan}
    if jenis == "sales_order":
        sid = pesanan
    if jenis == "sales_return":
        await db.sales_returns.insert_one({"id": sid, "order_id": pesanan, "entity_id": eid})
        ref = {"return_id": sid}
    d, k = (0, nilai) if nilai > 0 else (-nilai, 0)
    return await gl._insert_entry(
        lines=[{"account_code": "4-1000", "debit": d, "credit": k}, {"account_code": "1-1100", "debit": k, "credit": d}],
        description="uji", date=tgl, source_type=jenis, source_id=sid, entity_id=eid, created_by="uji", ref=ref)


async def _balik(je, tgl="2026-11-06", jenis=""):
    return await gl._reverse_once(je, source_type=jenis or gl.jenis_pembalik(je["source_type"]), source_id=je["source_id"] if not jenis else je["id"],
                                  date=tgl, description="balik", reason="uji", created_by="uji", source_label="")


@pytest.mark.parametrize("jenis", inf.REVENUE_SOURCES)
@pytest.mark.parametrize("cara", ["dokumen", "manual"])
async def test_pembalik_tiap_jenis_dihitung(db, jenis, cara):
    eid, so = await pt_uji("KM1"), new_id("so")
    asal = await _jurnal(db, eid, jenis, so, 700_000)
    assert (await inf.book_revenue_by_order(eid, "2026-11"))[so] == 700_000
    await _balik(asal, jenis="reversal" if cara == "manual" else "")
    buku = await inf.book_revenue_by_order(eid, "2026-11")
    assert buku.get(so) == 0 and not [k for k in buku if k != so and asal["source_id"] in k]


async def test_kejadian_x2b_kirim_retur_dibalik(db):
    """Kirim 2.090.760, diretur habis, returnya dibalik → fakta 2.090.760 = buku 2.090.760, tanpa sebab palsu."""
    eid, so = await pt_uji("KM1B"), new_id("so")
    await db.sales_orders.insert_one({"id": so, "number": "UJI/SO-1", "entity_id": eid})
    await _jurnal(db, eid, "shipment_revenue", so, 2_090_760)
    await _balik(await _jurnal(db, eid, "sales_return", so, -2_090_760))
    await db.fact_shipment_sales.insert_one({"entity_id": eid, "period": "2026-11", "so_id": so, "so_number": "UJI/SO-1", "net": 2_090_760})
    r = await inf.reconcile_revenue(eid, "2026-11")
    assert (r["fakta"], r["buku"], r["selisih"], r["penyebab"]) == (2_090_760, 2_090_760, 0, [])


async def test_sebab_tidak_menyebut_bulan_lain_bila_jurnalnya_di_bulan_ini(db):
    eid, so = await pt_uji("KM1C"), new_id("so")
    await _balik(await _jurnal(db, eid, "shipment_revenue", so, 500_000))
    await db.fact_shipment_sales.insert_one({"entity_id": eid, "period": "2026-11", "so_id": so, "so_number": "", "net": 500_000})
    r = await inf.reconcile_revenue(eid, "2026-11")
    assert r["selisih"] == 500_000 and r["penyebab"][0]["sebab"] == "Nilai fakta berbeda dengan jurnal pendapatan."


async def test_pembalik_jurnal_lain_tidak_ikut(db):
    """Pembalikan manual jurnal yang bukan penjualan tidak masuk omzet penjualan."""
    eid = await pt_uji("KM1D")
    asal = await _jurnal(db, eid, "uji", new_id("so"), 90_000)
    await _balik(asal, jenis="reversal")
    assert await inf.book_revenue_by_order(eid, "2026-11") == {}
