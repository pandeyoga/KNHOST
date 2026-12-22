"""KODE Task 7 (P-13) — di MongoDB ASLI: ganti grade roll serentak = pindah varian grade tanpa varian ganda dan tanpa
roll setengah pindah (`grade_variant_service`, `grade_service.set_roll_grade`).

Database tiruan tidak menguji balapan (coroutine-nya berjalan berurutan); butir ini hanya sah di sini
(`docs/blueprint/03_LINGKUNGAN_UJI.md` §1). Memanggil layanan langsung (tanpa backend berjalan). HANYA untuk database uji
BUANGAN bernama `kn_uji_*` (dihapus utuh di akhir modul):

    MONGO_URL=mongodb://kn-dev-mongo-1:27017 DB_NAME=kn_uji_kode7 \\
        python -m pytest backend/tests/test_bp_KODE7_regrade_serentak.py -n 0 -q
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path

import pymongo
import pytest

NAMA = os.environ.get("DB_NAME", "")
if not NAMA.startswith("kn_uji_"):
    pytest.skip("hanya untuk database uji buangan kn_uji_* (dihapus sesudah uji)", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KLIEN = pymongo.MongoClient(os.environ["MONGO_URL"])
DB = KLIEN[NAMA]
#: Satu loop untuk seluruh modul: klien motor `db` terikat ke loop pemakaian pertamanya.
LOOP = asyncio.new_event_loop()
N = 8
PT, WH = "ent_uji_k7", "wh_uji_k7"
AKTOR = {"id": "user_uji_k7", "name": "Uji K7", "role": "admin"}
ART = "ZK-UJ26000001-L-ZZ7"


def _jalan(coro):
    return LOOP.run_until_complete(coro)


async def _varian(tid: str, warna: str, nomor: int) -> str:
    from services import catalog_rules
    tpl = DB.product_templates.find_one({"id": tid}, {"_id": 0})
    pid = f"prod_uji_k7_{uuid.uuid4().hex[:8]}"
    p = {"id": pid, "sku": f"{tpl['sku_prefix']}-{nomor:03d}",
         "name": f"{tpl['name']} {warna}", "category": "Uji K7", "fabric_type": "woven", "stage": "finished",
         "base_unit": "meter", "grade": "A", "price": 50000, "harga_pokok": 0, "status": "active",
         "lifecycle": "produksi", "template_id": tid, "template_name": tpl["name"], "catalog_version": 2,
         "nomor_warna": nomor, "variant_attrs": {"color": warna}, "variant_options": {}, "supplier_id": "sup_uji_k7",
         "origin": "lokal", "created_at": "2026-12-22T00:00:00+00:00", "updated_at": "2026-12-22T00:00:00+00:00"}
    catalog_rules.combination(tpl, p)
    DB.products.insert_one(dict(p))
    return pid


def _induk(tid: str, prefix: str, warna: str) -> None:
    from services import catalog_rules
    DB.product_templates.insert_one({
        "id": tid, "name": f"Kain Uji K7 {tid[-4:]}", "sku_prefix": prefix, "category": "Uji K7", "fabric_type": "woven",
        "stage": "finished", "base_unit": "meter", "base_price": 50000, "status": "active", "pt_pendaftar": PT,
        "supplier_id": "sup_uji_k7", "origin": "lokal", "nomor_warna_terakhir": 1,
        "axes": catalog_rules.normalize_axes([{"key": "color", "label": "Warna", "options": [{"label": warna}]}])})


@pytest.fixture(scope="module", autouse=True)
def database_uji():
    from services import product_variant_service as pvs
    KLIEN.drop_database(NAMA)
    _jalan(pvs.ensure_indexes())
    DB.inventory_movements.create_index("id", unique=True, name="uq_id")
    DB.warehouses.insert_one({"id": WH, "name": "Gudang Uji K7", "entity_id": PT, "is_active": True})
    DB.business_entities.insert_one({"id": PT, "legal_name": "PT Uji K7", "short_name": "UJIK7", "status": "active"})
    yield
    KLIEN.drop_database(NAMA)


def _rolls(pid: str, panjang):
    from services.roll_service import create_inbound_roll

    async def semua():
        return [await create_inbound_roll(pid, WH, PT, p, lot=f"LOT {i % 2}", dye_lot=f"LOT {i % 2}", unit_cost=1000.0)
                for i, p in enumerate(panjang)]
    return _jalan(semua())


def _efek(pid: str) -> tuple:
    from services.movement_catalog import status_fisik
    from services.movement_report_service import efek_baris
    buku = sum(efek_baris(m) for m in DB.inventory_movements.find({"product_id": pid}, {"_id": 0}))
    fisik = sum(float(r["length_remaining"]) for r in DB.inventory_rolls.find(
        {"product_id": pid, "status": {"$in": list(status_fisik())}}, {"_id": 0}))
    return round(buku, 4), round(fisik, 4)


def _saldo(pid: str) -> float:
    b = DB.inventory_balances.find_one({"product_id": pid, "warehouse_id": WH, "owner_entity_id": PT}) or {}
    return float(b.get("on_hand_qty") or 0)


def test_regrade_serentak_satu_varian_baru():
    """N roll varian `…-001` (induk tanpa sumbu grade) diubah ke B bersamaan → tepat SATU varian `…-001-B`, semua roll
    pindah, sepasang mutasi per roll, saldo & buku mutasi kedua produk cocok dengan roll, tanpa penanda tertinggal."""
    from services import grade_service
    _induk("ptpl_uji_k7", ART, "Merah")
    a = _jalan(_varian("ptpl_uji_k7", "Merah", 1))
    rolls = _rolls(a, [10.0 + i for i in range(N)])
    total = sum(10.0 + i for i in range(N))

    async def semua():
        return await asyncio.gather(*[grade_service.set_roll_grade(r["id"], "B", source="qc_inspection",
                                                                   reason="regrade serentak", actor=AKTOR)
                                      for r in rolls], return_exceptions=True)
    hasil = _jalan(semua())
    galat = [h for h in hasil if isinstance(h, BaseException)]
    assert not galat, galat
    b = list(DB.products.find({"template_id": "ptpl_uji_k7", "grade": "B"}, {"_id": 0}))
    assert len(b) == 1 and b[0]["sku"] == f"{ART}-001-B", b
    assert sum(1 for h in hasil if h["varian"]["varian_dibuat"]) == 1
    rr = list(DB.inventory_rolls.find({"id": {"$in": [r["id"] for r in rolls]}}, {"_id": 0}))
    assert {r["product_id"] for r in rr} == {b[0]["id"]} and not any("ganti_varian_op" in r for r in rr)
    assert all(DB.inventory_lots.find_one({"id": r["lot_id"]})["product_id"] == b[0]["id"] for r in rr)
    # satu lot anak per lot asal (roll dari LOT 0 / LOT 1), sewa lot dilepas
    anak = list(DB.inventory_lots.find({"product_id": b[0]["id"]}, {"_id": 0}))
    assert len(anak) == 2 and sorted(x["roll_count"] for x in anak) == [N // 2, N // 2], anak
    assert DB.inventory_lots.count_documents({"ganti_varian_sewa": {"$exists": True}}) == 0
    assert DB.inventory_movements.count_documents({"movement_type": "ganti_varian_grade"}) == 2 * N
    assert (_saldo(a), _saldo(b[0]["id"])) == (0, round(total, 2))
    assert _efek(a) == (0, 0) and _efek(b[0]["id"]) == (round(total, 4), round(total, 4))
    tpl = DB.product_templates.find_one({"id": "ptpl_uji_k7"})
    assert [o["code"] for o in next(x for x in tpl["axes"] if x["key"] == "grade")["options"]] == ["A", "B"]
    assert DB.audit_logs.count_documents({"action": "roll_varian_grade"}) == N


def test_dua_grade_serentak_satu_roll_tidak_setengah_pindah():
    """Satu roll diubah ke B dan ke BS bersamaan → paling sedikit satu berlaku, yang kalah 409; roll berakhir di varian
    grade-nya, buku mutasi semua produk cocok dengan roll, tanpa penanda tertinggal."""
    from fastapi import HTTPException
    from services import grade_service
    from services import grade_variant_service as gvs
    _induk("ptpl_uji_k7b", "ZK-UJ26000002-L-ZZ7", "Biru")
    a = _jalan(_varian("ptpl_uji_k7b", "Biru", 1))
    for putaran in range(4):
        (roll,) = _rolls(a, [25.0])

        async def dua():
            return await asyncio.gather(*[grade_service.set_roll_grade(roll["id"], g, source="qc_inspection",
                                                                       reason=f"serentak {putaran}", actor=AKTOR)
                                          for g in ("B", "BS")], return_exceptions=True)
        hasil = _jalan(dua())
        ok = [h for h in hasil if not isinstance(h, BaseException)]
        kalah = [h for h in hasil if isinstance(h, BaseException)]
        assert ok, hasil
        assert all(isinstance(e, HTTPException) and e.status_code == 409 for e in kalah), kalah
        r = DB.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
        p = DB.products.find_one({"id": r["product_id"]}, {"_id": 0})
        assert "ganti_varian_op" not in r
        assert gvs.grade_dalam_kode(p) == r["grade"], (p["sku"], r["grade"])
    for p in DB.products.find({"template_id": "ptpl_uji_k7b"}, {"_id": 0}):
        assert _efek(p["id"])[0] == _efek(p["id"])[1], p["sku"]
