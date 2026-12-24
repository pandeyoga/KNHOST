"""G1-I (temuan X1-10) — barang retur beli yang ditolak pemasok lalu kembali tidak menambah Laporan Mutasi.

Selama barang di pemasok, roll-nya tetap milik PT dan tetap dihitung stok gudang (status karantina); tidak ada mutasi
keluar yang ditulis saat dikirim. Dulu "Barang Kembali" menulis mutasi MASUK, sehingga laporan kelebihan sebesar barang
yang kembali dan selisihnya menetap.

Hitungan: dua roll 50 + 30 yard masuk (saldo 80).
* dikirim → ditolak → kembali ke gudang yang sama: saldo buku 80 = roll 80 (dulu 160 vs 80, selisih +80).
* kembali ke gudang lain: gudang asal 80 − 80 = 0, gudang tujuan 0 + 80 = 80; produk tetap 80.
"""
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _gudang(db) -> str:
    wid = f"wh_g1i{uuid.uuid4().hex[:8]}"
    await db.warehouses.insert_one({"id": wid, "code": wid[-6:].upper(), "name": f"Gudang {wid[-6:]}", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True})
    return wid


async def _siap(db, panjang=(50.0, 30.0)):
    from services.roll_service import create_inbound_roll
    t = uuid.uuid4().hex[:8]
    pid, wid, sup = f"prod_g1i{t}", await _gudang(db), f"sup_g1i{t}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {t}", "base_unit": "yard", "grade": "A",
                                  "price": 20000, "harga_pokok": 10000, "status": "active"})
    await db.suppliers.insert_one({"id": sup, "name": f"Pabrik {t}", "entity_id": KSC, "status": "active"})
    rolls = [await create_inbound_roll(pid, wid, KSC, p) for p in panjang]
    return pid, wid, sup, [r["id"] for r in rolls]


async def _laporan(klien, h, pid):
    hari = now_iso()[:10]
    r = await klien.get("/api/inventory/movement-report/summary", headers=h, params={
        "dari": "2026-01-01", "sampai": "2027-12-31", "per": "gudang", "product_id": pid, "entity_id": KSC})
    assert r.status_code == 200, (r.text, hari)
    return {x["warehouse_id"]: (x["saldo_buku"], x["saldo_roll"], x["selisih_buku"]) for x in r.json()["rows"]}


async def _retur_dikirim(klien, h, sup, pid, wid, rolls):
    r = await klien.post("/api/purchase-returns", headers=h, json={
        "supplier_id": sup, "warehouse_id": wid, "entity_id": KSC, "supplier_flow": True, "reason": "cacat tenun",
        "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "price": 10000, "roll_ids": rolls,
                   "reason": "cacat tenun"}]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    for aksi in ("submit", "approve", "ship-to-supplier"):
        r = await klien.post(f"/api/purchase-returns/{rid}/{aksi}", headers=h, json={})
        assert r.status_code == 200, (aksi, r.text)
    return rid


async def test_U1_kembali_ke_gudang_yang_sama_saldo_tetap(klien, kepala_admin, db):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    pid, wid, sup, rolls = await _siap(db)
    assert await _laporan(klien, h, pid) == {wid: (80.0, 80.0, 0.0)}
    rid = await _retur_dikirim(klien, h, sup, pid, wid, rolls)
    assert await _laporan(klien, h, pid) == {wid: (80.0, 80.0, 0.0)}          # di pemasok: masih stok PT
    for aksi in ("supplier-reject", "goods-back"):
        r = await klien.post(f"/api/purchase-returns/{rid}/{aksi}", headers=h, json={"reason": "di luar masa klaim"})
        assert r.status_code == 200, (aksi, r.text)
    assert await _laporan(klien, h, pid) == {wid: (80.0, 80.0, 0.0)}
    # peristiwanya tetap ada di riwayat, sebagai catatan yang tidak mengubah jumlah
    assert await db.inventory_movements.count_documents({"movement_type": "goods_back", "ref_id": rid}) == 2


async def test_U2_kembali_ke_gudang_lain_pindah_saldo(klien, kepala_admin, db):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    pid, wid, sup, rolls = await _siap(db)
    lain = await _gudang(db)
    rid = await _retur_dikirim(klien, h, sup, pid, wid, rolls)
    for aksi, isi in (("supplier-reject", {"reason": "di luar masa klaim"}), ("goods-back", {"warehouse_id": lain})):
        r = await klien.post(f"/api/purchase-returns/{rid}/{aksi}", headers=h, json=isi)
        assert r.status_code == 200, (aksi, r.text)
    lap = await _laporan(klien, h, pid)
    assert lap[lain] == (80.0, 80.0, 0.0) and lap[wid] == (0.0, 0.0, 0.0), lap


async def test_U3_ditolak_sebagian_lalu_kembali(klien, kepala_admin, db):
    """Pemasok menerima roll 50 dan menolak roll 30: 80 − 50 (retur keluar) = 30, roll 30 kembali tidak menambah lagi."""
    h = {**kepala_admin, "X-Entity-Id": KSC}
    pid, wid, sup, rolls = await _siap(db)
    rid = await _retur_dikirim(klien, h, sup, pid, wid, rolls)
    r = await klien.post(f"/api/purchase-returns/{rid}/supplier-accept", headers=h, json={
        "outcome": "ap_credit", "rejected_rolls": [{"roll_id": rolls[1], "reason": "bukan cacat pabrik"}]})
    assert r.status_code == 200, r.text
    assert await _laporan(klien, h, pid) == {wid: (30.0, 30.0, 0.0)}
    r = await klien.post(f"/api/purchase-returns/{rid}/supplier-rejected-goods-back", headers=h, json={})
    assert r.status_code == 200, r.text
    assert await _laporan(klien, h, pid) == {wid: (30.0, 30.0, 0.0)}
