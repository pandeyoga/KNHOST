"""G2-B — satu catatan kejadian dokumen: setiap perpindahan status meninggalkan jejak, sekali, tanpa mengganggu aksinya."""
import asyncio

import pytest

import doc_status_registry as kamus
from db import db
from services import doc_events, pintu_status

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _pencatat_sehat():
    """Gangguan yang dibuat satu uji tidak terbawa ke uji berikutnya."""
    doc_events._JEDA["sampai"] = 0.0
    doc_events._TERTUNDA.clear()

AKTOR = {"id": "user_uji", "name": "Rina"}


async def _so(so_id="so_g2b", **isi):
    doc = {"id": so_id, "number": f"SO-{so_id}", "status": "confirmed", "entity_id": "ent_ksc", "customer_id": "cust_1",
           "sales_id": "user_sales_01", "delivery_date": "2026-12-30", "updated_at": "2026-12-24T01:00:00+00:00", **isi}
    await db.sales_orders.delete_many({"id": so_id})
    await db.doc_events.delete_many({"doc_id": so_id})
    await db.sales_orders.insert_one({**doc})
    return doc


async def _jejak(doc_id):
    return await db.doc_events.find({"doc_id": doc_id}, {"_id": 0}).sort("at", 1).to_list(50)


async def test_catat_kejadian_lengkap_dan_idempoten(aplikasi):
    so = await _so()
    for _ in range(3):   # permintaan yang diulang untuk versi dokumen yang sama = satu kejadian
        assert await doc_events.catat_kejadian("sales_order", so, "status", "approved", "confirmed", AKTOR, catatan="uji")
    baris = await _jejak("so_g2b")
    assert len(baris) == 1
    b = baris[0]
    assert (b["doc_type"], b["doc_no"], b["event"], b["status_dari"], b["status_ke"]) == (
        "sales_order", "SO-so_g2b", "status", "approved", "confirmed")
    assert b["entity_id"] == "ent_ksc" and b["customer_id"] == "cust_1" and b["note"] == "uji"
    assert b["actor"] == {"id": "user_uji", "name": "Rina"}
    assert b["pic_id"] == "user_sales_01" and b["due_at"] == "2026-12-30"
    # versi berikutnya = kejadian baru, walau perpindahannya sama
    await doc_events.catat_kejadian("sales_order", {**so, "updated_at": "2026-12-24T02:00:00+00:00"}, "status",
                                    "approved", "confirmed", AKTOR)
    assert len(await _jejak("so_g2b")) == 2


async def test_status_tidak_berubah_tidak_dicatat(aplikasi):
    so = await _so()
    assert await doc_events.catat_kejadian("sales_order", so, "status", "confirmed", "confirmed", AKTOR) is None
    assert await _jejak("so_g2b") == []


async def test_gagal_mencatat_tidak_menggagalkan_aksi_dan_terlihat(aplikasi, monkeypatch, caplog):
    await _so()
    class Rusak:
        async def update_one(self, *a, **k):
            raise RuntimeError("basis data penuh")
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Rusak())
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b"}, {"$set": {"status": "picked"}}, aktor=AKTOR)
    assert r.modified_count == 1
    assert (await db.sales_orders.find_one({"id": "so_g2b"}))["status"] == "picked"
    monkeypatch.undo()
    sehat = await doc_events.kesehatan()
    assert sehat["gagal"] >= 1 and "SO-so_g2b" in str(sehat["contoh"])
    assert any("so_g2b" in r.getMessage() for r in caplog.records)


async def test_pencatat_lambat_dilepas(aplikasi, monkeypatch):
    so = await _so()
    class Lambat:
        async def update_one(self, *a, **k):
            await asyncio.sleep(5)
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Lambat())
    monkeypatch.setattr(doc_events, "BATAS_DETIK", 0.05)
    awal = asyncio.get_running_loop().time()
    assert await doc_events.catat_kejadian("sales_order", so, "status", "a", "b", AKTOR) is None
    assert asyncio.get_running_loop().time() - awal < 1


async def test_pintu_mencatat_status_lama_dan_baru(aplikasi):
    await _so()
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b", "status": "confirmed"},
                                 {"$set": {"status": "picked", "updated_at": "2026-12-24T03:00:00+00:00"}}, aktor=AKTOR)
    assert (r.matched_count, r.modified_count) == (1, 1)
    # saringan yang tidak cocok lagi: tidak menulis, tidak mencatat
    r = await pintu_status.tulis("sales_orders", {"id": "so_g2b", "status": "confirmed"}, {"$set": {"status": "picked"}})
    assert (r.matched_count, r.modified_count) == (0, 0)
    # tulisan tanpa status: tidak ada kejadian
    await pintu_status.tulis("sales_orders", {"id": "so_g2b"}, {"$set": {"note": "x"}})
    baris = await _jejak("so_g2b")
    assert [(b["status_dari"], b["status_ke"]) for b in baris] == [("confirmed", "picked")]
    assert baris[0]["actor"]["name"] == "Rina"


async def test_pintu_ambil_mengembalikan_dokumen_sesudahnya(aplikasi):
    await _so()
    doc = await pintu_status.ambil("sales_orders", {"id": "so_g2b", "status": "confirmed"},
                                   {"$set": {"status": "picked"}}, aktor=AKTOR)
    assert doc["status"] == "picked" and "_id" not in doc
    assert await pintu_status.ambil("sales_orders", {"id": "so_g2b", "status": "confirmed"}, {"$set": {"status": "x"}}) is None
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "picked")]


async def test_pintu_ambil_status_lama_tak_disebut_di_saringan(aplikasi):
    await _so()
    await pintu_status.ambil("sales_orders", {"id": "so_g2b"}, {"$set": {"status": "cancelled"}}, aktor=AKTOR)
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "cancelled")]


async def test_pintu_tulis_banyak(aplikasi):
    for i in ("so_b1", "so_b2"):
        await _so(i, grup="g2b", status="reserved")
    await _so("so_b3", grup="g2b", status="cancelled")
    r = await pintu_status.tulis_banyak("sales_orders", {"grup": "g2b", "status": "reserved"},
                                        {"$set": {"status": "cancelled"}}, aktor=AKTOR)
    assert r.modified_count == 2
    assert [len(await _jejak(i)) for i in ("so_b1", "so_b2", "so_b3")] == [1, 1, 0]


async def test_tugas_gudang_dimiliki_gudang(aplikasi):
    await db.wms_tasks.delete_many({"id": "wms_g2b"})
    await db.wms_tasks.insert_one({"id": "wms_g2b", "flow_type": "outbound", "order_number": "SO-9", "status": "created",
                                   "entity_id": "ent_ksc", "warehouse_id": "wh_jakarta", "created_by": "Rina"})
    await pintu_status.tulis("wms_tasks", {"id": "wms_g2b"}, {"$set": {"status": "picking"}}, aktor={"name": "Budi"})
    b = (await _jejak("wms_g2b"))[0]
    assert b["doc_type"] == "picking_task" and b["warehouse_id"] == "wh_jakarta" and b["pic_id"] == ""
    assert kamus.pemegang("picking_task", {"warehouse_id": "wh_jakarta"})["pemilik"] == "gudang"


async def test_kemajuan_gudang_mengganti_status_pesanan_dengan_jejak(aplikasi):
    """Cacat asal: status pesanan dari kemajuan gudang berganti tanpa catatan siapa dan kapan."""
    from services.fulfillment_status import recompute_so_status
    await _so()
    await db.wms_tasks.delete_many({"order_id": "so_g2b"})
    await db.wms_tasks.insert_one({"id": "wms_g2b2", "flow_type": "outbound", "order_id": "so_g2b", "quantity": 10,
                                   "picked_qty": 10, "status": "packing"})
    assert await recompute_so_status("so_g2b") == "picked"
    assert await recompute_so_status("so_g2b") == "picked"   # hitung ulang tanpa perubahan: tidak menambah jejak
    assert [(b["status_dari"], b["status_ke"]) for b in await _jejak("so_g2b")] == [("confirmed", "picked")]


async def test_gangguan_panjang_hanya_menahan_satu_aksi(aplikasi, monkeypatch):
    """Penyimpanan kejadian macet: aksi pertama menunggu sampai batas, aksi berikutnya tidak ikut menunggu; semua disusulkan."""
    panggil = []

    class Macet:
        async def update_one(self, *a, **k):
            panggil.append(1)
            await asyncio.sleep(5)
    asli = doc_events._koleksi
    monkeypatch.setattr(doc_events, "BATAS_DETIK", 0.05)
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Macet())
    doc_events._TERTUNDA.clear()
    doc_events._JEDA["sampai"] = 0.0
    for i in range(20):
        await doc_events.catat_kejadian("sales_order", {"id": f"so_macet{i}", "updated_at": "1"}, "status", "a", "b")
    assert len(panggil) == 1 and len(doc_events._TERTUNDA) == 20
    monkeypatch.setattr(doc_events, "_koleksi", asli)
    assert await doc_events.susulkan() == 20
    assert await doc_events.catat_kejadian("sales_order", {"id": "so_pulih", "updated_at": "1"}, "status", "a", "b")
