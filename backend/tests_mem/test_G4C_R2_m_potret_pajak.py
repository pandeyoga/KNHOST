"""G4-C putaran perbaikan 2 — murah (probe C3-P4): `tax_snapshot` tagihan biaya dinormalkan seperti tagihan ber-PO
(`config_service.compute_order_pricing`): tanpa PPN → potret `ppn_rate 0`, `is_pkp False`; `ppn_mode` potret = mode yang
dipakai (`excluded`, tagihan biaya selalu harga belum termasuk PPN)."""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Jasa", "expense_account_code": "6-4100", "amount": 700000}]


@pytest.fixture(scope="module")
async def vid(klien, kepala_admin):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R2")
    return (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Jasa R2 P4"})).json()["id"]


async def test_G4C_R2_potret_pajak_dinormalkan(klien, kepala_admin, vid):
    from services import config_service as cs
    pembanding = await cs.compute_order_pricing([{"product_id": "x", "quantity": 1, "price": 700000}], KSC, 0,
                                                cfg_section="purchasing", tax_override="non_ppn")
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R2-P4", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "non_ppn"})
    s = r.json()["tax_snapshot"]
    assert (s["ppn_rate"], s["is_pkp"], s["ppn_mode"]) == (0.0, False, "excluded"), s
    assert (s["ppn_rate"], s["is_pkp"], s["ppn_mode"]) == \
        (pembanding["tax_snapshot"]["ppn_rate"], pembanding["tax_snapshot"]["is_pkp"], pembanding["tax_snapshot"]["ppn_mode"])
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R2-P4b", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "ppn", "ppn_amount": 77000})
    s = r.json()["tax_snapshot"]
    assert (s["ppn_rate"], s["is_pkp"], s["ppn_mode"]) == (12.0, True, "excluded"), s
