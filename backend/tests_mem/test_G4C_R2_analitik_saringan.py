"""G4-C putaran perbaikan 2 — Important: saringan dimensi analitik (pemasok/PT) TIDAK boleh hilang bagi pemegang satu izin
lihat jenis hutang. Dulu `{**fq, **jenis_q}` (`analytics_engine._src_ap`): keduanya berkunci `$and`, yang kedua menimpa
yang pertama. Diangkat dari probe peninjau C3-P1 (`probe-c3`).

Fixture: tagihan pemasok produk `sup_r2a_a` Rp 300.000 + `sup_r2a_b` Rp 200.000 + tagihan biaya Rp 777.000.
Hitungan tangan, saringan pemasok `sup_r2a_a`: pemegang `vendor_bill.view` saja = 300.000 (dulu 500.000), pemegang dua
izin = 300.000; tanpa saringan: usaha saja = 500.000, dua izin = 1.277.000.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R2")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R2 A"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R2A", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "ppn", "ppn_amount": 77000})
    assert (await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)).json()["status"] \
        == "posted"
    for i, (sid, amt) in enumerate((("sup_r2a_a", 300000), ("sup_r2a_b", 200000))):
        await db.vendor_bills.insert_one({"id": f"vb_r2a_{i}", "bill_number": f"VB-R2A-{i}", "entity_id": KSC,
                                          "status": "posted", "supplier_id": sid, "supplier_name": sid,
                                          "grand_total": amt, "amount_paid": 0, "payments": [], "po_id": "",
                                          "bill_date": now_iso()[:10], "created_at": now_iso()})
    return {"vid": vid,
            "u_usaha": await akun(await peran_tanpa_acuan({"vendor_bill": ["view"], "ai": ["view"]}, label="Usaha R2A")),
            "u_biaya": await akun(await peran_tanpa_acuan({"expense_bill": ["view"], "ai": ["view"]}, label="Biaya R2A")),
            "u_dua": await akun(await peran_tanpa_acuan({"vendor_bill": ["view"], "expense_bill": ["view"], "ai": ["view"]},
                                                        label="Dua R2A"))}


async def _total(u, filters):
    from entity_scope import EntityContext
    from services import analytics_engine as engine
    from services.analytics_time import period_from_args
    sc = await engine.build_scope(u, EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=[KSC]))
    res = await engine._src_ap(["ap_outstanding"], [], None, period_from_args({}), filters, sc, [], None)
    return round(sum(r["ap_outstanding"] for r in res.values()), 2)


async def test_G4C_R2_analitik_saringan_pemasok_tetap_berlaku_per_jenis(siap):
    f_a = [{"dimension": "supplier", "values": ["sup_r2a_a"]}]
    assert await _total(siap["u_usaha"], f_a) == 300000                    # probe C3-P1 (dulu 500.000)
    assert await _total(siap["u_dua"], f_a) == 300000
    assert await _total(siap["u_biaya"], f_a) == 0                         # pemasok produk: bukan jenisnya
    f_v = [{"dimension": "supplier", "values": [siap["vid"]]}]
    assert await _total(siap["u_biaya"], f_v) == 777000
    assert await _total(siap["u_usaha"], f_v) == 0
    assert (await _total(siap["u_usaha"], []), await _total(siap["u_dua"], [])) == (500000, 1277000)
