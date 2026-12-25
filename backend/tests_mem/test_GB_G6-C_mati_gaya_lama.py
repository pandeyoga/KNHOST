"""G6-C putaran 3 — server mati di tengah "Selesaikan" gaya lama dan pembalikannya, di setiap tulisan."""
import pytest

from core_utils import now_iso
from pembantu_g6c import KSC, pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_g6c_mati import Mati, disapu, jalankan, tiap_titik
from pembantu_rqc import uid

pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


# ═══ Retur gaya lama ═════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.fixture
def gaya_lama(klien, kepala_admin, db, dunia):
    """Dua baris: satu bernomor roll, satu barang tanpa nomor roll."""
    async def siapkan():
        so, sr = await pesanan(db, dunia), uid("sr")
        roll = so["roll"][0]
        baris = {"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard", "condition": "ok",
                 "reason": "salah warna"}
        await db.sales_returns.insert_one({
            "id": sr, "number": f"RJ/G6C3/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
            "order_number": so["number"], "customer_id": dunia["sari"]["id"], "customer_name": "Toko Sari",
            "attachments": [{"id": "att_g6c3", "name": "foto.jpg"}], "created_at": now_iso(),
            "goods_arrived_at": now_iso(),
            "roll_locations": {roll: {"stage": "received", "warehouse_id": dunia["gdj"]}},
            "items": [{**baris, "roll_ids": [roll], "roll_qtys": {roll: 40}, "inspection": {
                "grade": "A", "roll_results": {roll: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}},
                      {**baris, "inspection": {"grade": "A"}}]})
        return {"id": sr, "so": so["id"], "roll": so["roll"]}

    async def aksi(c, hasil="refund"):
        return await klien.post(f"/api/sales-returns/{c['id']}/settle", headers=kepala_admin, json={
            "outcome": hasil, "refund_account_id": dunia["rekening"], "decision_note": "uji"})
    return siapkan, aksi


async def test_G6C3_mati_selesaikan_gaya_lama(db, mesin, gaya_lama):
    await tiap_titik(db, mesin, *gaya_lama, disapu)


async def test_G6C3_mati_pembalikan_gaya_lama(klien, kepala_admin, db, mesin, gaya_lama):
    buat, bayar = gaya_lama

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        return c
    await tiap_titik(db, mesin, siapkan, lambda c: klien.post(
        f"/api/sales-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}), disapu, tiap=2)


async def test_G6C3_gaya_lama_terputus_tidak_bisa_ditolak_atau_ganti_pilihan(klien, kepala_admin, db, mesin, gaya_lama, monkeypatch):
    from services import return_service as rs
    siapkan, aksi = gaya_lama
    c = await siapkan()

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rs, "_create_credit_note_and_post_gl", mati)                 # barangnya sudah masuk, notanya belum
        assert (await jalankan(mesin, lambda: aksi(c)))[0] == 0
    await db.order_work_locks.delete_many({})
    r = await klien.post(f"/api/sales-returns/{c['id']}/reject", headers=kepala_admin, json={"notes": "tolak"})
    assert r.status_code == 409 and "terhenti" in str(r.json()["detail"]), r.text
    r = await aksi(c, "store_credit")
    assert r.status_code == 409 and "terputus" in r.json()["detail"] and "Refund" in r.json()["detail"], r.text
    assert (await aksi(c)).status_code == 200                                 # pilihan yang sama: tuntas, tidak kembar
    assert await db.inventory_rolls.count_documents({"return_id": c["id"], "origin_type": "return"}) == 2
