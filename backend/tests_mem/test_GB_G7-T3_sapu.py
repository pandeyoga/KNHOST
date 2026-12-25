"""G7-T3 — penyapu berkala: PO yang tugas penerimaannya belum lahir, kunci tanpa niat yang aman dilepas, dan tutup buku terputus."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, tanpa_rujukan_roll, uid
from pembantu_g6a import dunia_beli, warna_beli
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio


def lalu(menit: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


@pytest.fixture(scope="module")
async def d(db):
    return await dunia_beli(db)


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _po(klien, h, db, d, n=2):
    ps = []
    for _ in range(n):
        p = await warna_beli(db)
        await db.products.update_one({"id": p}, {"$set": {"lifecycle": "produksi", "status": "active"}, "$unset": {"special_order_id": ""}})
        ps.append(p)
    r = await klien.post("/api/purchase-orders", headers=h, json={
        "supplier_id": d["sup"], "warehouse_id": d["wh"], "entity_id": KSC,
        "items": [{"product_id": p, "quantity": 100, "unit": "yard", "price": 9000, "expected_grade": "A"} for p in ps]})
    assert r.status_code == 200, r.text
    i = r.json()["id"]
    if r.json()["status"] == "waiting_approval":
        await klien.post(f"/api/purchase-orders/{i}/approve", headers=h, json={})
    assert (await db.purchase_orders.find_one({"id": i}))["status"] == "pending"
    return i, ps


async def _tugas(db, po):
    return sorted([(t["product_id"], t["status"]) async for t in db.wms_tasks.find({"po_id": po, "flow_type": "inbound"})])


async def test_po_tanpa_tugas_penerimaan_dilengkapi(klien, kepala_admin, db, d):
    """Mati antara PO tersimpan dan tugasnya: dilengkapi sekali, hanya baris yang belum pernah punya tugas."""
    from services import niat
    po, (a, b) = await _po(klien, kepala_admin, db, d)
    semua = await _tugas(db, po)
    assert len(semua) == 2
    await db.wms_tasks.delete_many({"po_id": po, "product_id": b})
    assert (await niat.sapu())["tugas_po_dilengkapi"] == 0   # belum 10 menit: mungkin masih dibuat
    await db.purchase_orders.update_one({"id": po}, {"$set": {"updated_at": lalu(11)}})
    assert (await niat.sapu())["tugas_po_dilengkapi"] == 1
    assert await _tugas(db, po) == semua
    await db.purchase_orders.update_one({"id": po}, {"$set": {"updated_at": lalu(11)}})
    assert (await niat.sapu())["tugas_po_dilengkapi"] == 0 and await _tugas(db, po) == semua
    assert "saga_lock" not in await db.purchase_orders.find_one({"id": po})


async def test_po_yang_tidak_boleh_dilengkapi(klien, kepala_admin, db, d):
    """Tugas yang dibatalkan orang, PO kontrak, dan PO yang belum disetujui tidak dibuatkan tugas."""
    from services import niat
    batal, _ = await _po(klien, kepala_admin, db, d, 1)
    await db.wms_tasks.update_many({"po_id": batal}, {"$set": {"status": "cancelled"}})
    kontrak, _ = await _po(klien, kepala_admin, db, d, 1)
    tunggu, _ = await _po(klien, kepala_admin, db, d, 1)
    await db.wms_tasks.delete_many({"po_id": {"$in": [kontrak, tunggu]}})
    await db.purchase_orders.update_one({"id": kontrak}, {"$set": {"po_type": "blanket"}})
    await db.purchase_orders.update_one({"id": tunggu}, {"$set": {"status": "waiting_approval"}})
    await db.purchase_orders.update_many({"id": {"$in": [batal, kontrak, tunggu]}}, {"$set": {"updated_at": lalu(11)}})
    assert (await niat.sapu())["tugas_po_dilengkapi"] == 0
    assert [len(await _tugas(db, x)) for x in (batal, kontrak, tunggu)] == [1, 0, 0]


async def test_kunci_yang_aman_dilepas_sendiri(db):
    """Hanya aksi di `LEPAS_OTOMATIS`, hanya yang basi dan tidak gagal; kunci lain tetap menunggu orang atau pelanjutnya."""
    from services import niat
    kasus = {"lepas": ("cash_out_request_reject", 11, {}), "baru": ("cash_out_request_reject", 3, {}),
             "gagal": ("cash_out_request_reject", 11, {"failed_at": lalu(11)}), "lain": ("aksi_tidak_dikenal", 11, {})}
    ids = {}
    for nama, (aksi, menit, lagi) in kasus.items():
        ids[nama] = uid("pkk")
        await db.cash_out_requests.insert_one({"id": ids[nama], "entity_id": KSC, "status": "menunggu_persetujuan", "created_at": now_iso(), "saga_lock": {
            "action": aksi, "token": ids[nama], "by": "Uji", "started_at": lalu(menit), **lagi}})
    await niat.sapu()
    tersisa = {n for n, i in ids.items() if "saga_lock" in await db.cash_out_requests.find_one({"id": i})}
    assert tersisa == {"baru", "gagal", "lain"}
    assert (await db.cash_out_requests.find_one({"id": ids["lepas"]}))["status"] == "menunggu_persetujuan"
    await db.cash_out_requests.delete_many({"id": {"$in": list(ids.values())}})


async def test_aksi_dilepas_tidak_punya_pelanjut():
    from services import niat
    assert not set(niat.LEPAS_OTOMATIS) & set(niat.PELANJUT_KUNCI)


async def test_tutup_buku_terputus_dibereskan(db):
    """Catatan "sedang ditutup": tanpa jurnal penutup → dihapus; jurnalnya sudah terbit → tertutup dan perlu tutup ulang."""
    from services import niat
    isi = {"entity_id": KSC, "period_type": "month", "status": "closing", "start_date": "1991-01-01", "end_date": "1991-01-31", "period_label": "Januari 1991"}
    a, b, c = uid("cls"), uid("cls"), uid("cls")
    await db.period_closings.insert_many([{**isi, "id": a, "period_key": "1991-01", "created_at": lalu(11)},
                                          {**isi, "id": b, "period_key": "1991-02", "created_at": lalu(11)}])
    await db.journal_entries.insert_one({"id": uid("je"), "number": uid("JE"), "entity_id": KSC, "source_type": "closing", "source_id": b, "status": "posted",
                                         "date": "1991-02-28", "lines": [], "total_debit": 0, "total_credit": 0, "created_at": now_iso()})
    assert (await niat.sapu())["tutup_buku_dibereskan"] == 1
    assert await db.period_closings.find_one({"id": a}) is None
    kini = await db.period_closings.find_one({"id": b})
    assert kini["status"] == "closed" and kini["stale"]
    await db.period_closings.insert_one({**isi, "id": c, "period_key": "1991-03", "created_at": now_iso()})
    assert (await niat.sapu())["tutup_buku_dibereskan"] == 0   # baru saja mulai: masih berjalan
    await db.period_closings.delete_many({"id": {"$in": [b, c]}})
