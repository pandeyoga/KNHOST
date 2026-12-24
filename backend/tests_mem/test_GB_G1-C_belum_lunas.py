"""G1-C — "Belum lunas" pelanggan = sisa piutang resmi: pesanan batal/kedaluwarsa/ditolak/draf tidak ikut, pesanan tunai
dipisah (bukan piutang), dan tiap baris riwayat membawa sisa yang dihitung server (`credit_note_service.outstanding`)."""
import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T = "2026-12-20T03:00:00+00:00"


async def test_riwayat_pesanan_membawa_sisa_resmi(klien, kepala_admin, db):
    await db.customers.insert_one({"id": "g1c_bl", "name": "Toko Belum Lunas", "entity_id": KSC, "status": "active"})
    so = {"entity_id": KSC, "customer_id": "g1c_bl", "customer_name": "Toko Belum Lunas", "order_type": "regular",
          "created_at": T, "items": [], "payment_term_code": "net_30", "payment_status": "unpaid"}
    await db.sales_orders.insert_many([
        {**so, "id": "g1c_bl_batal", "number": "BL-1", "status": "cancelled", "grand_total": 13388820.0},
        {**so, "id": "g1c_bl_tolak", "number": "BL-2", "status": "rejected", "grand_total": 500.0},
        {**so, "id": "g1c_bl_hidup", "number": "BL-3", "status": "approved", "grand_total": 7000000.0,
         "payment_status": "partial", "payments": [{"amount": 305590.0, "method": "transfer"}]},
        {**so, "id": "g1c_bl_tunai", "number": "BL-4", "status": "approved", "grand_total": 900.0, "payment_term_code": "cash"},
        {**so, "id": "g1c_bl_lunas", "number": "BL-5", "status": "delivered", "grand_total": 100.0, "payment_status": "paid",
         "payments": [{"amount": 100.0, "method": "transfer"}]}])
    r = await klien.get("/api/customers/g1c_bl/360", headers={**kepala_admin, "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    j = r.json()
    h = {o["number"]: o for o in j["order_history"]}
    assert {k: (o["outstanding"], o["is_open"], o["is_receivable"]) for k, o in h.items()} == {
        "BL-1": (0, False, False), "BL-2": (0, False, False), "BL-3": (6694410, True, True),
        "BL-4": (900, True, False), "BL-5": (0, False, True)}
    assert all(o["entity_id"] == KSC for o in h.values())
    # jumlah baris piutang terbuka = angka piutang resmi pelanggan
    assert sum(o["outstanding"] for o in h.values() if o["is_open"] and o["is_receivable"]) == j["credit"]["ar_outstanding"]
    # daftar Pesanan di kartu pelanggan (komputer) memakai aturan yang sama
    k = await klien.get("/api/customers/g1c_bl/card/orders", headers={**kepala_admin, "X-Entity-Id": KSC},
                        params={"page": 1, "page_size": 20})
    assert k.status_code == 200, k.text
    kartu = {o["number"]: o["outstanding"] for o in k.json()["items"]}
    assert kartu and all(kartu[n] == h[n]["outstanding"] for n in kartu)
    assert kartu.get("BL-1", 0) == 0
