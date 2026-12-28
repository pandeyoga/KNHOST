"""VP-1 — di MongoDB ASLI: dua orang (atau delapan) membuat varian pemasok di artikel yang sama serentak
(`varian_pemasok_service.pastikan`, `product_template_service.generate_variants`).

Database tiruan tidak menguji balapan dan indeks unik parsial; butir ini hanya sah di sini (`docs/blueprint/03_LINGKUNGAN_UJI.md` §1).
Memanggil layanan langsung. HANYA untuk database uji BUANGAN bernama `kn_uji_*` (dihapus utuh di akhir modul):

    DB_NAME=kn_uji_vp1 python -m pytest backend/tests/test_bp_VP1_varian_pemasok_serentak.py -n 0 -q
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
LOOP = asyncio.new_event_loop()   # klien motor `db` terikat ke loop pemakaian pertamanya
PT, N = "ent_uji_vp1", 8
AKTOR = {"id": "user_uji_vp1", "name": "Uji VP1", "role": "admin"}
PEMASOK = {f"sup_uji_{k}": k.upper() for k in ("gst", "srt", "gzf")}


@pytest.fixture(scope="module", autouse=True)
def database_uji():
    from services import product_variant_service as pvs
    KLIEN.drop_database(NAMA)
    LOOP.run_until_complete(pvs.ensure_indexes())
    DB.business_entities.insert_one({"id": PT, "legal_name": "PT Uji VP1", "short_name": "UJIVP", "kode_produk": "UV", "status": "active"})
    DB.product_categories.insert_one({"id": "cat_uji", "name": "Uji VP1", "kode2": "VU"})
    DB.suppliers.insert_many([{"id": i, "name": f"Pemasok {k}", "kode_singkat": k, "origin_type": "local", "status": "active"} for i, k in PEMASOK.items()])
    DB.system_settings.insert_one({"scope": PT, "katalog": {"pemasok_kedua": True}})
    yield
    KLIEN.drop_database(NAMA)


async def _artikel(warna):
    from services import product_template_service as pts
    return await pts.create_template({
        "name": f"CERUTY {uuid.uuid4().hex[:4]}", "category": "Uji VP1", "fabric_type": "woven", "stage": "finished", "base_unit": "meter",
        "gramasi": 120, "lebar": 1.5, "base_price": 50000, "pt_pendaftar": PT,
        "axes": [{"key": "color", "label": "Warna", "options": [{"label": w} for w in warna]},
                 {"key": "grade", "label": "Grade", "options": [{"label": "A", "code": "A"}]}]}, "uji")


def _serentak(*kerja):
    async def semua():
        return await asyncio.gather(*kerja, return_exceptions=True)
    hasil = LOOP.run_until_complete(semua())
    galat = [h for h in hasil if isinstance(h, BaseException)]
    assert not galat, galat
    return hasil


def _bersih(tid):
    from services import varian_pemasok_service as vps
    assert LOOP.run_until_complete(vps.periksa_data()) == []
    assert not (DB.product_templates.find_one({"id": tid}) or {}).get("saga_lock"), "kunci artikel dilepas"


def test_varian_yang_sama_hanya_lahir_sekali():
    from services import varian_pemasok_service as vps
    t = LOOP.run_until_complete(_artikel(["HITAM"]))
    hasil = _serentak(*[vps.pastikan(t["id"], "HITAM", "A", "sup_uji_gst", actor=AKTOR, entity_id=PT) for _ in range(N)])
    assert len({h["produk"]["id"] for h in hasil}) == 1 and sum(h["dibuat"] for h in hasil) == 1
    assert DB.products.count_documents({"template_id": t["id"]}) == 1
    _bersih(t["id"])


def test_tiga_pemasok_serentak_satu_warna_dan_warna_berbeda():
    from services import varian_pemasok_service as vps
    t = LOOP.run_until_complete(_artikel(["HITAM", "MAUVE"]))
    hasil = _serentak(*[vps.pastikan(t["id"], w, m, s, actor=AKTOR, entity_id=PT) for s in PEMASOK for w, m in (("HITAM", "A"), ("MAUVE", "A"), ("HITAM", "B"))])
    assert len({h["produk"]["sku"] for h in hasil}) == 9
    art = DB.product_templates.find_one({"id": t["id"]})
    assert sorted(e["nomor"] for e in art["pemasok"]) == [1, 2, 3], "tiap pemasok satu nomor versi"
    assert {(p["variant_options"]["color"], p["nomor_warna"]) for p in DB.products.find({"template_id": t["id"]})} in (
        {("HITAM", 1), ("MAUVE", 2)}, {("HITAM", 2), ("MAUVE", 1)}), "satu nomor = satu warna untuk semua pemasok"
    _bersih(t["id"])


def test_warna_baru_bernama_sama_serentak_hanya_satu_yang_menang():
    from fastapi import HTTPException
    from services import varian_pemasok_service as vps
    t = LOOP.run_until_complete(_artikel(["HITAM"]))

    async def dua():
        return await asyncio.gather(*[vps.pastikan(t["id"], {"label": "43"}, "A", s, actor=AKTOR, entity_id=PT) for s in ("sup_uji_gst", "sup_uji_srt")],
                                    return_exceptions=True)
    hasil = LOOP.run_until_complete(dua())
    berhasil = [h for h in hasil if not isinstance(h, BaseException)]
    assert len(berhasil) == 1 and all(isinstance(h, HTTPException) for h in hasil if h not in berhasil), hasil
    warna = DB.product_templates.find_one({"id": t["id"]})["axes"][0]["options"]
    assert sum(o["label"] == "43" for o in warna) == 1
    _bersih(t["id"])


def test_satu_kode_artikel_pendek_satu_artikel():
    t = LOOP.run_until_complete(_artikel(["HITAM"]))
    with pytest.raises(pymongo.errors.DuplicateKeyError):
        DB.product_templates.insert_one({"id": "tpl_kembar", "sku_prefix": t["sku_prefix"], "kode_baru": True, "pemasok": []})
    DB.product_templates.insert_one({"id": "tpl_lama_1", "sku_prefix": "KNLAMA01"})   # kode lama tanpa tanda: tidak diatur indeks ini
    DB.product_templates.insert_one({"id": "tpl_lama_2", "sku_prefix": "KNLAMA01"})
