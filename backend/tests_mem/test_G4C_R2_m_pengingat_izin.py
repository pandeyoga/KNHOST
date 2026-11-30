"""G4-C putaran perbaikan 2 — murah: pengingat `ap_due` tagihan biaya menghormati IZIN penerima yang diatur pemilik di
`notif.reminder_recipients` (mode izin): padanan per jenis hutang — `vendor_bill.<aksi>` → `expense_bill.<aksi>` (mis.
`vendor_bill.pay` → `expense_bill.pay`); izin modul lain dipakai apa adanya. Dulu tagihan biaya selalu ke pemegang
`expense_bill.view` (lebih luas dari pengaturan)."""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R2")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R2 Ingat"})).json()["id"]
    await db.vendor_bills.insert_one({"id": "vb_r2_ingat", "bill_number": "VB-R2-INGAT", "entity_id": KSC,
                                      "status": "posted", "bill_type": "expense", "ap_ledger": "biaya",
                                      "supplier_id": vid, "supplier_name": "Kurir R2 Ingat", "grand_total": 100000,
                                      "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": "2026-01-05T03:00:00+00:00", "created_at": now_iso()})
    return {"bayar_biaya": await akun(await peran_tanpa_acuan({"expense_bill": ["view", "pay"]}, label="Bayar Biaya R2")),
            "lihat_biaya": await akun(await peran_tanpa_acuan({"expense_bill": ["view"]}, label="Lihat Biaya R2"))}


async def test_G4C_R2_pengingat_tagihan_biaya_padanan_izin_bayar(klien, kepala_admin, db, siap):
    from services import alert_service
    from services.reminder_policy import KUNCI_PENERIMA
    await resolver.set_value(KUNCI_PENERIMA, [{"reminder": "ap_due", "mode": "izin", "permission": "vendor_bill.pay"}],
                             scope_type="global", scope_id="", reason="uji G4-C R2")
    try:
        await alert_service.job_ap_due()
    finally:
        r = await klien.post("/api/config/values/reset", headers=kepala_admin,
                             json={"key": KUNCI_PENERIMA, "scope_type": "global", "reason": "pulihkan"})
        assert r.status_code == 200, r.text
    penerima = {n.get("recipient_user") async for n in db.notifications.find({"ref": {"$regex": "^ap_due:vb_r2_ingat"}},
                                                                            {"_id": 0, "recipient_user": 1})}
    assert siap["bayar_biaya"]["id"] in penerima and siap["lihat_biaya"]["id"] not in penerima, penerima
