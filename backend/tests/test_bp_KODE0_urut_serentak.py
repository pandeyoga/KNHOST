"""KODE Task 0 (Review Focus 1) — di MongoDB ASLI: banyak penyimpan induk baru di PT + kategori + tahun yang sama
bersamaan → nomor urut artikel berbeda, berurutan, tanpa lompat ganda (`kode_produk_service.kode_artikel_baru`,
penghitung `number_sequences` `entity_id`=PT, `doc_type`=`ARTIKEL:{KAT}{YY}`, kunci unik `uq_entity_doctype`).

Database tiruan tidak menguji balapan; butir ini hanya sah di sini (`docs/blueprint/03_LINGKUNGAN_UJI.md` §1). Memanggil
layanan langsung (tanpa backend berjalan). PT, kategori, dan pemasok uji disisipkan dengan kode singkat yang belum dipakai
(acak) lalu dihapus bersama penghitung dan produk ujinya. Tidak untuk database berisi data nyata:

    MONGO_URL=mongodb://kn-dev-mongo-1:27017 DB_NAME=kn_uji_kode0 \\
        python -m pytest backend/tests/test_bp_KODE0_urut_serentak.py -n 0 -q
"""
import asyncio
import os
import random
import string
import sys
import uuid
from pathlib import Path

import pymongo
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
N = 10
TAG = uuid.uuid4().hex[:8]
PT, KAT_ID, SUP = f"ent_uji_kode0_{TAG}", f"cat_uji_kode0_{TAG}", f"sup_uji_kode0_{TAG}"
KAT = f"Kategori Uji K0 {TAG}"
PRODUK = f"prod_uji_kode0_{TAG}"
#: Satu loop untuk seluruh modul: klien motor `db` terikat ke loop pemakaian pertamanya.
LOOP = asyncio.new_event_loop()
KODE: dict = {}


def _kode_bebas(coll: str, field: str, alfabet: str, panjang: int) -> str:
    for _ in range(500):
        k = "".join(random.choice(alfabet) for _ in range(panjang))
        if not DB[coll].find_one({field: k}, {"_id": 1}):
            return k
    raise RuntimeError(f"tidak ada {coll}.{field} bebas")


@pytest.fixture(scope="module", autouse=True)
def master_uji():
    DB.number_sequences.create_index([("entity_id", 1), ("doc_type", 1)], name="uq_entity_doctype", unique=True)
    KODE["pt"] = _kode_bebas("business_entities", "kode_produk", string.ascii_uppercase, 2)
    KODE["kat"] = _kode_bebas("product_categories", "kode2", string.ascii_uppercase, 2)
    KODE["sup"] = _kode_bebas("suppliers", "kode_singkat", string.ascii_uppercase + string.digits, 3)
    DB.business_entities.insert_one({"id": PT, "legal_name": f"PT Uji Kode Nol {TAG}", "short_name": f"Uji K0 {TAG}",
                                     "kode_produk": KODE["pt"], "status": "active", "is_test": True})
    DB.product_categories.insert_one({"id": KAT_ID, "code": f"UJI-K0-{TAG}", "name": KAT, "kode2": KODE["kat"]})
    DB.suppliers.insert_one({"id": SUP, "code": f"SUP-K0-{TAG}", "name": f"Pemasok Uji K0 {TAG}",
                             "kode_singkat": KODE["sup"]})
    yield
    DB.products.delete_many({"id": PRODUK})
    DB.number_sequences.delete_many({"entity_id": PT})
    DB.suppliers.delete_many({"id": SUP})
    DB.product_categories.delete_many({"id": KAT_ID})
    DB.business_entities.delete_many({"id": PT})


def _jalan(n: int, tanggal: str):
    from services import kode_produk_service as kps

    async def semua():
        return await asyncio.gather(*[kps.kode_artikel_baru(entity_id=PT, kategori=KAT, asal="lokal", supplier_id=SUP,
                                                            tanggal=tanggal) for _ in range(n)])
    return LOOP.run_until_complete(semua())


def _harap(yy: str, urut: range):
    return [f"{KODE['pt']}-{KODE['kat']}{yy}{i:06d}-L-{KODE['sup']}" for i in urut]


def test_sepuluh_serentak():
    kode = _jalan(N, "2026-12-22")
    assert len(set(kode)) == N, kode
    assert sorted(kode) == _harap("26", range(1, N + 1))
    seq = list(DB.number_sequences.find({"entity_id": PT, "doc_type": f"ARTIKEL:{KODE['kat']}26"}, {"_id": 0}))
    assert len(seq) == 1 and seq[0]["last_no"] == N, seq


def test_sepuluh_serentak_dengan_benih_kode_yang_ada():
    # Penghitung tahun 27 belum ada; kode format-baru …27000041 sudah ada → semua penyimpan serentak berbagi satu benih.
    DB.products.insert_one({"id": PRODUK, "sku": _harap("27", range(41, 42))[0] + "-001", "name": f"Benih K0 {TAG}"})
    kode = _jalan(N, "2027-01-02")
    assert sorted(kode) == _harap("27", range(42, 42 + N)), kode
    assert DB.number_sequences.count_documents({"entity_id": PT, "doc_type": f"ARTIKEL:{KODE['kat']}27"}) == 1
