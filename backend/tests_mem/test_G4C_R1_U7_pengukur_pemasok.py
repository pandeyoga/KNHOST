"""G4-C putaran perbaikan 1 — U7 brief T2 (rancangan §5.13): pengukur & pengingat pemasok melewati pemasok non-produk,
dan pengingat hutang jatuh tempo per JENIS hutang.

* scorecard (`supplier_service.compute_scorecard`) tidak dihitung untuk pemasok non-produk (tanpa PO/penerimaan);
* pengingat `ap_due` (`alert_service.job_ap_due`): tagihan biaya hanya kepada penerima yang memegang `expense_bill.view`,
  tagihan pemasok produk hanya kepada pemegang `vendor_bill.view` (mode izin) — judul menyebut jenisnya;
* saran pesan ulang (`ai_forecast._first_supplier`) tidak menyarankan pemasok non-produk.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R1 U7"})).json()["id"]
    await db.suppliers.insert_one({"id": "sup_r1_u7", "name": "Pabrik Benang U7", "entity_id": KSC, "status": "active"})
    lama = "2026-01-05T03:00:00+00:00"
    for bid, sid, extra in (("vb_u7_biaya", vid, {"bill_type": "expense", "ap_ledger": "biaya"}),
                            ("vb_u7_usaha", "sup_r1_u7", {})):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": sid, "supplier_name": sid, "grand_total": 100000,
                                          "amount_paid": 0, "payments": [], "po_id": "", "bill_date": lama,
                                          "created_at": now_iso(), **extra})
    u_usaha = await akun(await peran_tanpa_acuan({"vendor_bill": ["view"]}, label="Hutang Usaha U7"))
    u_biaya = await akun(await peran_tanpa_acuan({"expense_bill": ["view"]}, label="Hutang Biaya U7"))
    return {"vid": vid, "u_usaha": u_usaha, "u_biaya": u_biaya}


async def test_G4C_R1_U7_scorecard_lewati_non_produk(siap):
    from services import supplier_service as ss
    assert await ss.compute_scorecard(siap["vid"]) is None
    assert await ss.compute_scorecard("sup_r1_u7") is not None


async def test_G4C_R1_U7_pengingat_jatuh_tempo_per_jenis(klien, kepala_admin, db, siap):
    from services import alert_service
    from services.reminder_policy import KUNCI_PENERIMA
    await resolver.set_value(KUNCI_PENERIMA, [{"reminder": "ap_due", "mode": "izin", "permission": "vendor_bill.view"}],
                             scope_type="global", scope_id="", reason="uji G4-C R1 U7")
    try:
        await alert_service.job_ap_due()
    finally:
        r = await klien.post("/api/config/values/reset", headers=kepala_admin,
                             json={"key": KUNCI_PENERIMA, "scope_type": "global", "reason": "pulihkan"})
        assert r.status_code == 200, r.text

    async def penerima(bid):
        return {n.get("recipient_user") async for n in db.notifications.find({"ref": {"$regex": f"^ap_due:{bid}"}},
                                                                             {"_id": 0, "recipient_user": 1})}
    biaya, usaha = await penerima("vb_u7_biaya"), await penerima("vb_u7_usaha")
    assert siap["u_biaya"]["id"] in biaya and siap["u_usaha"]["id"] not in biaya, biaya
    assert siap["u_usaha"]["id"] in usaha and siap["u_biaya"]["id"] not in usaha, usaha
    n = await db.notifications.find_one({"ref": {"$regex": "^ap_due:vb_u7_biaya"}}, {"_id": 0})
    assert n["title"].startswith("Tagihan biaya"), n["title"]


async def test_G4C_R1_U7_saran_pesan_ulang_tanpa_non_produk(db, siap):
    from services import ai_forecast
    await db.supplier_items.insert_many([
        {"id": "si_u7_a", "product_id": "prd_u7", "supplier_id": siap["vid"], "created_at": "2026-01-01"},
        {"id": "si_u7_b", "product_id": "prd_u7", "supplier_id": "sup_r1_u7", "created_at": "2026-01-02"}])
    await db.products.insert_one({"id": "prd_u7", "sku": "U7", "name": "Kain U7", "base_unit": "meter", "status": "active"})   # PP-07 — pemasoknya dicari dari barangnya
    out = await ai_forecast._first_supplier(["prd_u7"])
    assert out["prd_u7"]["supplier_id"] == "sup_r1_u7", out
