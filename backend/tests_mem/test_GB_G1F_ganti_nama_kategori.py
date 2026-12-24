"""G1-F (SSOT-09) — ganti nama kategori: tarif komisi, aturan simpan gudang, kebijakan retur, dan laporan tetap cocok.

Hitung tangan: tarif 3.000/yard × 150 yard = 450.000 sebelum DAN sesudah nama diganti (dulu 0 sesudahnya).
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


def _id(a):
    return f"{a}_g1f_{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def kat(db):
    """Kategori + produk + artikel + tarif + kebijakan retur + gudang yang memakai namanya."""
    nama = f"Batik {uuid.uuid4().hex[:6]}"
    d = {"nama": nama, "id": _id("cat"), "prd": _id("prd"), "tpl": _id("tpl"), "wh": _id("wh"), "tarif": _id("irate")}
    await db.product_categories.insert_one({"id": d["id"], "name": nama, "code": d["id"].upper(), "status": "active"})
    await db.product_templates.insert_one({"id": d["tpl"], "name": "Induk uji", "category": nama})
    await db.products.insert_one({"id": d["prd"], "sku": d["prd"], "name": "Kain uji", "category": nama,
                                  "template_id": d["tpl"], "base_unit": "yard"})
    await db.incentive_rates.insert_one({"id": d["tarif"], "entity_id": "all", "category": nama, "status": "active",
                                         "rate_key": f"kategori:{nama}", "per_unit_amount": 3000})
    await db.sales_return_policies.insert_one({"id": _id("srpol"), "name": f"Retur {nama}", "scope": "category",
                                               "scope_ref": nama, "window_days": 7, "entity_id": "all",
                                               "status": "active", "created_at": now_iso()})
    aturan = {"categories": ["Songket", nama]}
    await db.warehouses.insert_one({"id": d["wh"], "name": "Gudang uji", "entity_id": KSC,
                                    "storage_rules": {"mode": "category", "categories": [nama], "grades": []},
                                    "zones": [{"id": "z", "rules": dict(aturan), "racks": [
                                        {"id": "r", "levels": [{"id": "l", "bins": [{"id": "b", "code": "B1",
                                                                                      "rules": dict(aturan)}]}]}]}]})
    return d


async def _ganti(klien, h, kat, baru):
    return await klien.patch(f"/api/product-categories/{kat['id']}", json={"data": {"name": baru}}, headers=h)


async def _tarif(line, ent=KSC):
    from services import commission_rules as cr
    return ((await cr.aturan_dari_sekarang(line, ent, {}, sumber="uji"))["tarif"] or {}).get("per_unit_amount")


async def test_SSOT09_tarif_komisi_ikut_nama_baru(klien, db, kepala_admin, kat):
    from services import commission_rules as cr
    baru = kat["nama"] + " Tulis"
    r = await _ganti(klien, kepala_admin, kat, baru)
    assert r.status_code == 200, r.text
    p = await db.products.find_one({"id": kat["prd"]}, {"_id": 0})
    it = {"product_id": kat["prd"], "category": p["category"]}
    await cr.potret_pesanan(KSC, [it], {kat["prd"]: p})
    assert (it["commission_rule"]["tarif"] or {}).get("per_unit_amount") == 3000
    # pesanan lama: potret nama lama, tanpa potret tarif
    assert await _tarif({"product_id": kat["prd"], "category": kat["nama"]}) == 3000
    r = await klien.get("/api/incentive-rates/categories", params={"entity_id": KSC}, headers=kepala_admin)
    assert [x["rate"]["per_unit_amount"] for x in r.json()["items"] if x["category"] == baru] == [3000]
    assert not [x for x in r.json()["items"] if x["category"] == kat["nama"]]


async def test_SSOT09_gudang_dan_kebijakan_retur_ikut(klien, db, kepala_admin, kat):
    from services import placement_rules as pr, return_policy_service as rps
    baru = kat["nama"] + " Cap"
    assert (await _ganti(klien, kepala_admin, kat, baru)).status_code == 200
    wh = await db.warehouses.find_one({"id": kat["wh"]}, {"_id": 0})
    lapis = pr.effective(wh, pr.resolve_bin(wh, "B1"))["layers"]
    assert pr._attr_violations(lapis, {"category": baru}, "A") == []
    assert wh["zones"][0]["rules"]["categories"] == ["Songket", baru]
    for nama in (baru, kat["nama"]):   # pesanan baru & pesanan lama
        assert (await rps.resolve_sales_return_policy(categories=[nama], entity_id=KSC)).get("window_days") == 7


async def test_SSOT09_dua_kali_ganti_dan_kembali(klien, db, kepala_admin, kat):
    a, b = kat["nama"], kat["nama"] + " B"
    for nama in (b, a, b + "2"):
        assert (await _ganti(klien, kepala_admin, kat, nama)).status_code == 200
        assert (await db.incentive_rates.find_one({"id": kat["tarif"]}))["rate_key"] == f"kategori:{nama}"
        for lama in (a, b):
            assert await _tarif({"product_id": kat["prd"], "category": lama}) == 3000


async def test_SSOT09_tarif_kedua_nama_ada_ditolak_tanpa_tulisan(klien, db, kepala_admin, kat):
    baru = kat["nama"] + " Print"
    await db.incentive_rates.insert_one({"id": _id("irate"), "entity_id": "all", "category": baru, "status": "active",
                                         "rate_key": f"kategori:{baru}", "per_unit_amount": 999})
    r = await _ganti(klien, kepala_admin, kat, baru)
    assert r.status_code == 409 and "tarif komisi" in r.json()["detail"], r.text
    k = await db.product_categories.find_one({"id": kat["id"]})
    assert k["name"] == kat["nama"] and "saga_lock" not in k
    assert (await db.products.find_one({"id": kat["prd"]}))["category"] == kat["nama"]


async def test_SSOT09_nama_lama_yang_dipakai_kategori_lain_tidak_ditarik(klien, db, kepala_admin, kat):
    """A → B, lalu kategori lain bernama A: baris bernama A milik kategori baru itu, bukan B."""
    from services import kategori_rujukan as kr
    b = kat["nama"] + " B"
    assert (await _ganti(klien, kepala_admin, kat, b)).status_code == 200
    await db.product_categories.insert_one({"id": _id("cat"), "name": kat["nama"], "code": _id("K"), "status": "active"})
    await db.products.insert_one({"id": "prd_lain_g1f", "sku": "x", "name": "x", "category": kat["nama"]})
    assert await kr.nama_kini([kat["nama"], b]) == [kat["nama"], b]
    assert (await _ganti(klien, kepala_admin, kat, b + "2")).status_code == 200
    assert (await db.products.find_one({"id": "prd_lain_g1f"}))["category"] == kat["nama"]


async def test_SSOT09_baris_laporan_tidak_terbelah(klien, db, kepala_admin, kat):
    from services import analytics_facts as af
    so = {"id": _id("so"), "number": "SO-G1F-KAT", "entity_id": KSC, "status": "confirmed", "customer_id": "c",
          "grand_total": 100, "created_at": now_iso(),
          "items": [{"product_id": kat["prd"], "category": kat["nama"], "quantity": 1, "line_total": 100}]}
    await af._write([dict(so, items=[dict(so["items"][0])])], "team_split")
    baru = kat["nama"] + " C"
    assert (await _ganti(klien, kepala_admin, kat, baru)).status_code == 200
    assert await db.fact_sales_lines.distinct("category", {"so_id": so["id"]}) == [baru]
    await af._write([dict(so, items=[dict(so["items"][0])])], "team_split")   # disusun ulang dari pesanan lama
    assert await db.fact_sales_lines.distinct("category", {"so_id": so["id"]}) == [baru]


async def test_SSOT09_kategori_dasbor_terkirim_ikut_berganti(klien, db, kepala_admin, kat):
    """G5-A menyimpan kategori dasbor di kolom sendiri (`product_category`): ganti nama tidak boleh membelahnya."""
    so_id = _id("so")
    await db.fact_shipment_sales.insert_one({"_id": f"kirim:{so_id}", "entity_id": KSC, "so_id": so_id, "category": "",
                                             "product_category": kat["nama"], "net": 100})
    baru = kat["nama"] + " D"
    assert (await _ganti(klien, kepala_admin, kat, baru)).status_code == 200
    baris = await db.fact_shipment_sales.find_one({"so_id": so_id})
    assert baris["product_category"] == baru and baris["category"] == ""
