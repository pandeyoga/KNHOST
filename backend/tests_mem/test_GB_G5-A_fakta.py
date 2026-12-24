"""G5-A — tabel fakta selalu sama dengan pesanannya: hitung langsung dari `sales_orders` = jumlah baris fakta, juga
sesudah pembatalan, koreksi nilai, penanda pengganti retur, penghapusan, dan penulis yang tidak menyetel `updated_at`."""
from __future__ import annotations

import pytest

from pembantu_plg import pelanggan, pesanan

KSC = "ent_ksc"
pytestmark = pytest.mark.anyio   # uji ber-parametrize tetap membawa parameternya (pola BTP4/BTP5)


def _item(total, pid="prd_f1", qty=10):
    return {"product_id": pid, "sku": pid.upper(), "product_name": f"Kain {pid}", "category": "Woven", "line_code": "woven",
            "quantity": qty, "base_quantity": qty, "unit": "yard", "base_unit": "yard", "price": total / qty,
            "line_total": total, "unit_cost": 0}


async def _fakta(db, **extra):
    from services import definisi_penjualan as d
    r = await db.fact_sales_lines.aggregate([{"$match": d.saring_fakta_pesanan(extra)}, {"$group": {
        "_id": "$so_id", "v": {"$sum": d.NILAI_FAKTA_PESANAN}}}]).to_list(None)
    return {"jumlah": len(r), "nilai": round(sum(x["v"] for x in r), 2)}


async def _sama(db):
    from services import definisi_penjualan as d
    langsung = await d.total_pesanan()
    assert await _fakta(db) == langsung
    return langsung


@pytest.fixture(scope="module")
async def uji(db, akun):
    await db.sales_orders.delete_many({})
    await db.fact_sales_lines.delete_many({})
    await db.products.insert_one({"id": "prd_f1", "sku": "PRD_F1", "name": "Kain F1", "color": "Navy", "category": "Woven"})
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    a = await pelanggan(db, nama="Toko A", sales_id=s1["id"], city="Bandung", segment="Distributor")
    b = await pelanggan(db, nama="Toko B", sales_id=s2["id"], city="", segment="", type="Wholesaler")
    so = {"a": await pesanan(db, a, total=1_110_000, ppn_amount=110_000.0, created_at="2026-11-03",
                             items=[_item(600_000), _item(400_000, "prd_f2")]),
          # dibagi dua sales, nilai ganjil: pembagian sen tidak boleh hilang
          "b": await pesanan(db, b, total=1_000_001, created_at="2026-11-04", items=[_item(333_333), _item(666_668, "prd_f2")],
                             attribution=[(s1["id"], 0.5), (s2["id"], 0.5)]),
          "c": await pesanan(db, a, total=250_000, created_at="2026-11-05", items=[_item(250_000)]),
          "kosong": await pesanan(db, a, total=75_000, created_at="2026-11-06", items=[])}
    from services import analytics_facts
    await analytics_facts.rebuild_facts()
    return {"so": so, "s1": s1, "s2": s2, "a": a, "b": b}


async def test_G5A_F1_isi_baris(db, uji):
    assert await _sama(db) == {"jumlah": 4, "nilai": 1_000_000 + 1_000_001 + 250_000 + 75_000}
    r = await db.fact_sales_lines.find_one({"so_id": uji["so"]["a"]["id"], "product_id": "prd_f1"}, {"_id": 0})
    assert (r["color"], r["channel"], r["customer_city"], r["net_alloc"]) == ("Navy", "Distributor", "Bandung", 600_000)
    b = await db.fact_sales_lines.find_one({"so_id": uji["so"]["b"]["id"]}, {"_id": 0})
    assert b["channel"] == "Wholesale"   # golongan lama (`type`) dipetakan
    k = await db.fact_sales_lines.find({"so_id": uji["so"]["kosong"]["id"]}, {"_id": 0}).to_list(None)
    assert [x["net_alloc"] for x in k] == [75_000] and k[0]["tanpa_rincian"] is True


@pytest.mark.parametrize("ubah,jumlah", [
    ({"status": "cancelled"}, 3),                                                    # batal
    ({"grand_total": 1_500_000.0, "ppn_amount": 0.0}, 3),                            # nilai dikoreksi
    ({"replacement_for_return": {"return_id": "r1"}}, 2),                            # menjadi pengganti retur
])
async def test_G5A_F2_penulis_tanpa_updated_at_tetap_tersusul(db, uji, ubah, jumlah):
    from services import analytics_facts
    kunci = "c" if "status" in ubah else "b" if "grand_total" in ubah else "a"
    await db.sales_orders.update_one({"id": uji["so"][kunci]["id"]}, {"$set": ubah})   # sengaja tanpa `updated_at`
    await analytics_facts.sync_facts()
    beda, yatim = await analytics_facts.selisih_fakta()
    assert (beda, yatim) == ([uji["so"][kunci]["id"]], [])     # penyusul biasa tidak melihatnya, pencocokan melihat
    assert await analytics_facts.cocokkan() == {"diperbaiki": 1, "dibuang": 0}
    assert (await _sama(db))["jumlah"] == jumlah
    assert await analytics_facts.selisih_fakta() == ([], [])


async def test_G5A_F3_pesanan_dihapus(db, uji):
    from services import analytics_facts
    sid = uji["so"]["kosong"]["id"]
    await db.sales_orders.delete_one({"id": sid})
    assert await analytics_facts.selisih_fakta() == ([], [sid])
    d = await analytics_facts.job_fact_sync()          # tugas terjadwal 5 menit yang menyembuhkan
    assert d["scanned"] >= 0 and await db.fact_sales_lines.count_documents({"so_id": sid}) == 0
    assert (await _sama(db))["jumlah"] == 1


async def test_G5A_F4_bentuk_lama_ditulis_ulang_oleh_tugas_terjadwal(db, uji):
    """Instalasi lama: baris tanpa isian baru, tanda bentuk belum ada → tugas berikutnya mencocokkan SEMUA pesanan."""
    from services import analytics_facts
    await db.fact_sales_lines.update_many({}, {"$unset": {"skema": "", "color": "", "channel": "", "is_replacement": ""}})
    await db.ai_fact_state.update_one({"id": analytics_facts.STATE_ID}, {"$unset": {"skema": ""}})
    from services import dasbor_penjualan as dp
    assert (await dp.segarkan())["siap"] is False
    await analytics_facts.job_fact_sync()
    assert await db.fact_sales_lines.count_documents({"skema": analytics_facts.SKEMA}) == \
        await db.fact_sales_lines.count_documents({})
    st = await db.ai_fact_state.find_one({"id": analytics_facts.STATE_ID}, {"_id": 0})
    assert st["skema"] == analytics_facts.SKEMA
    await _sama(db)


async def test_G5A_F5_terkirim_sama_dengan_dokumennya(db, uji):
    """Terkirim = kiriman − retur − koreksi; isian baru (warna, kota, saluran) terisi; pembatalan mengeluarkan nilainya."""
    from services import incentive_facts
    so = await pesanan(db, uji["a"], total=2_220_000, ppn_amount=220_000.0, created_at="2026-11-10", status="shipped",
                       items=[_item(2_000_000)])
    await db.shipments.insert_one({"id": "shp_g5a", "shipment_no": "SJ-G5A", "order_id": so["id"], "entity_id": KSC,
                                   "product_id": "prd_f1", "qty": 10, "status": "shipped", "rolls": [],
                                   "created_at": "2026-11-12T03:00:00+00:00", "updated_at": "2026-11-12T03:00:00+00:00"})
    waktu = {"created_at": "2026-11-20T03:00:00+00:00", "updated_at": "2026-11-20T03:00:00+00:00"}
    await db.sales_returns.insert_one({"id": "ret_g5a", "number": "RJ-G5A", "order_id": so["id"], "entity_id": KSC,
                                       "status": "approved", "approved_at": "2026-11-18T03:00:00+00:00", **waktu})
    nota = {"order_id": so["id"], "entity_id": KSC, "status": "posted", "lines": [{"product_id": "prd_f1", "quantity": 2}]}
    await db.credit_notes.insert_many([
        {**nota, **waktu, "id": "cn_r", "number": "NK-R", "return_id": "ret_g5a", "net_amount": 400_000.0,
         "ppn_amount": 44_000.0},
        {**nota, **waktu, "id": "cn_k", "number": "NK-K", "source": "amendment", "gross_amount": 111_000.0,
         "net_amount": 100_000.0, "ppn_amount": 11_000.0},
        {**nota, **waktu, "id": "cn_batal", "number": "NK-B", "return_id": "ret_g5a", "net_amount": 50_000.0,
         "status": "void"}])
    await incentive_facts.rebuild()
    rows = await db.fact_shipment_sales.find({"so_id": so["id"]}, {"_id": 0}).sort("date_wib", 1).to_list(None)
    assert [(r["source_kind"], r["net"], r["date_wib"]) for r in rows] == [
        ("kirim", 2_000_000, "2026-11-12"), ("retur", -400_000, "2026-11-18"), ("koreksi", -100_000, "2026-11-20")]
    assert {(r["color"], r["customer_city"], r["channel"], r["is_sample"]) for r in rows} == {
        ("Navy", "Bandung", "Distributor", False)}
    # retur tidak mengurangi Pesanan (keputusan: retur mengurangi Terkirim)
    from services import analytics_facts, definisi_penjualan as d
    await analytics_facts.cocokkan()
    assert (await _fakta(db, so_id=so["id"]))["nilai"] == 2_000_000 == d.nilai_pesanan(so)


@pytest.mark.parametrize("sisi", ["pesanan", "terkirim"])
async def test_G5A_F6_tanda_angka_sedang_disusul(db, uji, sisi):
    """Penyusul yang mati sambil memegang kunci: angka tertinggal sampai kuncinya habis, dan layar harus mengatakannya."""
    from datetime import datetime, timedelta, timezone

    from services import analytics_facts, incentive_facts
    from services import dasbor_penjualan as dp
    await analytics_facts.rebuild_facts()
    await incentive_facts.rebuild()
    s = await dp.segarkan()
    assert (s["siap"], s["disusul"]) == (True, False)
    kini = datetime.now(timezone.utc)
    sid, kunci = {"pesanan": (analytics_facts.STATE_ID, "sync_lock_until"),
                  "terkirim": (incentive_facts.SHIP, "build_lock_until")}[sisi]

    async def macet(detik):
        await db.ai_fact_state.update_one({"id": sid}, {"$set": {
            "last_sync_at": (kini - timedelta(seconds=detik)).isoformat(), kunci: (kini + timedelta(minutes=2)).isoformat()}})
    await macet(20)
    assert (await dp.segarkan())["disusul"] is False       # penyusulan biasa yang sedang berjalan: belum perlu tanda
    await macet(45)
    s = await dp.segarkan()
    assert (s["siap"], s["disusul"]) == (True, True) and s["per"] < kini.isoformat()
    await db.ai_fact_state.update_one({"id": sid}, {"$unset": {kunci: ""}})
    assert (await dp.segarkan())["disusul"] is False       # kunci lepas → tersusul → tanda hilang


async def test_G5A_F7_pencocokan_terkirim_seluruh_riwayat_bergiliran(db, uji):
    """Tugas malam mencocokkan Terkirim beberapa bulan per malam, dari yang terbaru ke yang terlama lalu mengulang; yang
    berbeda ditulis ulang, baris pesanan yang sudah terhapus dibuang, yang sudah sama tidak disentuh."""
    from services import incentive_facts as f
    for k in ("sales_orders", "shipments", "credit_notes", "sales_returns"):
        await db[k].delete_many({})
    so = {}
    for bln in ("2024-02", "2025-03", "2025-08", "2026-01", "2026-06"):
        t = f"{bln}-10T03:00:00+00:00"
        so[bln] = await pesanan(db, uji["a"], total=1_000_000, created_at=t, updated_at=t, status="shipped", items=[_item(1_000_000)])
        await db.shipments.insert_one({"id": f"shp_{bln}", "shipment_no": f"SJ-{bln}", "order_id": so[bln]["id"],
                                       "entity_id": KSC, "product_id": "prd_f1", "qty": 10, "status": "shipped", "rolls": [],
                                       "created_at": t, "updated_at": t})
    await f.rebuild()
    utuh = {r["_id"]: r async for r in db.fact_shipment_sales.find({})}
    assert len(utuh) == 5 and await f.rebuild_diff() == []
    # rusak tanpa stempel ubah: nilai pesanan lama dikoreksi langsung, satu baris hilang, satu pesanan terhapus
    await db.sales_orders.update_one({"id": so["2024-02"]["id"]}, {"$set": {"grand_total": 900_000.0, "items": [_item(900_000)]}})
    await db.fact_shipment_sales.delete_many({"so_id": so["2025-03"]["id"]})
    await db.sales_orders.delete_one({"id": so["2025-08"]["id"]})
    await f.sync()
    assert await f.rebuild_diff() != []                    # penyusul biasa tidak melihatnya
    malam = []
    while await f.rebuild_diff() and len(malam) < 15:
        malam.append((await f.job_incentive_fact_nightly())["detail"])
    assert 1 < len(malam) < 15, malam                      # bergiliran, bukan sekaligus, dan akhirnya beres
    kini = {r["_id"]: r async for r in db.fact_shipment_sales.find({})}
    assert {r["so_id"]: r["net"] for r in kini.values()} == {
        so["2024-02"]["id"]: 900_000, **{so[b]["id"]: 1_000_000 for b in ("2025-03", "2026-01", "2026-06")}}
    sama = [i for i, r in utuh.items() if r["so_id"] == so["2026-01"]["id"]]
    assert kini[sama[0]]["build_gen"] == utuh[sama[0]]["build_gen"]      # yang sudah benar tidak ditulis ulang
    # satu putaran lagi: tidak ada yang diperbaiki, gilirannya mengulang dari awal
    st = await db.ai_fact_state.find_one({"id": f.SHIP}, {"_id": 0})
    assert "cocok_bulan" in st
    r = await f.cocokkan_bulan("2024-02")
    assert (r["diperbaiki"], r["dibuang"]) == (0, 0)
