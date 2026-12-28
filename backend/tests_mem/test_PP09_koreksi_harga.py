"""PP-09 — Koreksi Harga berhenti menimpa pesanan: harga pesanan hanya berubah lewat Ubah pesanan; Profitabilitas memotong nota seperti buku besar."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_bsk import uid
from pembantu_plg import pelanggan, pesanan
from services import pricelist_service as pls

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _barang(db, harga=40_000.0):
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": "Kain Koreksi", "price": harga, "base_unit": "yard", "status": "active", "created_at": now_iso()})
    return pid


async def test_ganti_harga_tidak_menyentuh_pesanan_berjalan(klien, db, kepala_admin):
    pid, cus = await _barang(db), await pelanggan(db, nama="Toko Berjalan")
    baris = {"product_id": pid, "product_name": "Kain Koreksi", "quantity": 100, "unit": "yard", "price": 35_000.0, "special_price": True}
    so = await pesanan(db, cus, status="confirmed", total=3_500_000, items=[baris], grand_total=3_885_000, ppn_amount=385_000)
    await pesanan(db, cus, status="cancelled", items=[baris])
    sebelum = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    r = await klien.post("/api/pricelist", headers=kepala_admin, json={"product_id": pid, "sell_price": 50_000, "entity_id": KSC, "semua_pt": True})
    assert r.status_code == 200, r.text
    assert await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}) == sebelum, "harga yang disepakati di pesanan tetap"
    r = (await klien.get("/api/pricelist/tiap-pt", headers=kepala_admin, params={"product_id": pid})).json()
    assert r["pesanan_berjalan"]["total"] == 1 and r["pesanan_berjalan"]["items"][0]["price"] == 35_000, "tampil sebagai pengingat, yang batal tidak"
    for jalan in ("impact-apply", "impact-preview"):
        r = await klien.post(f"/api/config/{jalan}", headers=kepala_admin, json={"product_id": pid, "new_price": 60_000, "doc_ids": [so["id"]], "reason": "uji"})
        assert r.status_code == 410 and "Harga per PT" in r.text, "pintu lama yang menimpa pesanan sudah ditutup"


async def test_daftar_pesanan_berjalan_hanya_pt_yang_boleh(klien, db, akun, sesi):
    pid, cus = await _barang(db), await pelanggan(db, nama="Toko PT Lain", ent="ent_kanda")
    await pesanan(db, cus, status="confirmed", items=[{"product_id": pid, "quantity": 1, "unit": "yard", "price": 1_000.0}])
    h = await sesi((await akun("md", entitas=(KSC,)))["email"], entitas=KSC)
    r = await klien.get("/api/pricelist/tiap-pt", headers=h, params={"product_id": pid})
    assert r.status_code == 200 and r.json()["pesanan_berjalan"]["total"] == 0 and [x["entity_id"] for x in r.json()["pt"]] == [KSC], r.text


async def test_profitabilitas_memotong_nota_seperti_buku_besar(db):
    """360 yard, terkirim 121,58, harga turun Rp1.000 per yard: yang dipotong Rp121.580; sisanya ikut kiriman berikutnya."""
    from services import incentive_facts as ifacts, profitability_service as ps
    pid, cus = await _barang(db, 10_000), await pelanggan(db, nama="Toko Nota")
    so = await pesanan(db, cus, status="partially_shipped", total=3_600_000, items=[
        {"product_id": pid, "product_name": "Kain Koreksi", "quantity": 360, "base_quantity": 360, "unit": "yard", "base_unit": "yard", "price": 10_000, "subtotal": 3_600_000,
         "line_total": 3_600_000, "unit_cost": 1}], created_at="2026-10-05")
    await db.shipments.insert_one({"id": uid("shp"), "order_id": so["id"], "product_id": pid, "qty": 121.58, "status": "shipped", "created_at": "2026-10-10T03:00:00+00:00"})
    nota = {"id": uid("cn"), "number": "NK-1", "order_id": so["id"], "entity_id": KSC, "customer_id": cus["id"], "source": "amendment", "kind": "credit_note", "status": "posted",
            "gross_amount": 360_000, "net_amount": 360_000, "ppn_amount": 0, "deferred_net": 238_420, "amendment_id": "a", "created_at": "2026-10-12T03:00:00+00:00",
            "rincian": [{"product_id": pid, "sekarang": -121_580, "nanti": -238_420, "belum": 238.42}], "lines": [{"product_id": pid, "line_total": 360_000}]}
    await db.credit_notes.insert_one(dict(nota))
    kirim = await db.shipments.find({"order_id": so["id"]}, {"_id": 0}).to_list(None)
    assert ifacts.nota_menurut_buku(so, nota, kirim) == [("2026-10-12", {pid: 121_580})]
    await db.shipments.insert_one({"id": uid("shp"), "order_id": so["id"], "product_id": pid, "qty": 238.42, "status": "shipped", "created_at": "2026-11-03T03:00:00+00:00"})
    kirim = await db.shipments.find({"order_id": so["id"]}, {"_id": 0}).to_list(None)
    assert ifacts.nota_menurut_buku({**so, "status": "shipped"}, nota, kirim) == [("2026-10-12", {pid: 121_580}), ("2026-11-03", {pid: 238_420})]
    okt = await ps.profitability("2026-10-01", "2026-10-31", {"entity_id": KSC}, KSC)
    nov = await ps.profitability("2026-11-01", "2026-11-30", {"entity_id": KSC}, KSC)
    assert (okt["totals"]["credit_notes"], nov["totals"]["credit_notes"]) == (121_580, 238_420), "nota terbit Oktober, sisanya jatuh November"


async def test_pencocokan_menyebut_angka_capaian(db):
    from services import incentive_facts as ifacts
    dasar = {"entity_id": KSC, "period": "2031-01", "so_id": "so_cap", "so_number": "SO-CAP", "sales_id": "s", "source_kind": "koreksi"}
    await db.fact_shipment_sales.insert_many([
        {**dasar, "_id": "a", "source_kind": "kirim", "net": 1_215_800},
        {**dasar, "_id": "b", "untuk": ifacts.INSENTIF, "net": -360_000}, {**dasar, "_id": "c", "untuk": ifacts.DASBOR, "net": -121_580}])
    r = await ifacts.reconcile_revenue(KSC, "2031-01")
    assert (r["capaian"], r["fakta"], r["selisih_capaian"]) == (855_800, 1_094_220, -238_420), r


@pytest.mark.parametrize("peran,boleh", [("md", True), ("finance", True), ("manager", True), ("sales", False)])
async def test_menu_mengikuti_izin_menerapkan(klien, db, akun, sesi, peran, boleh):
    pid = await _barang(db)
    h = await sesi((await akun(peran, entitas=(KSC,)))["email"], entitas=KSC)
    r = await klien.post("/api/pricelist", headers=h, json={"product_id": pid, "sell_price": 41_000, "entity_id": KSC})
    assert (r.status_code == 200) is boleh, r.text
    import access_modules as am
    modul = {m["id"]: m["nav"] for m in am.MODULE_CATALOG}
    assert "price-corrections" in modul["pricing"] and "price-corrections" not in modul["product"], "PG-753"
