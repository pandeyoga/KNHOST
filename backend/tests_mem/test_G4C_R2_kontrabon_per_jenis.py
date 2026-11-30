"""G4-C putaran perbaikan 2 — I8-2 sisa: nominal kontrabon per JENIS hutang di Tanda Terima Kontrabon dan agregat
kontrabon (ringkasan, jadwal tukar faktur, GR belum ditagih) — keputusan lead: agregat ikut disaring per jenis dengan
helper yang sama (`_boleh_nominal` / `vendor_kind.jenis_terlihat`).

Diangkat dari probe peninjau C3-P2 (`probe-c3`). Fixture: kontrabon Hutang Biaya Rp 777.000 (menunggu verifikasi) +
kontrabon Hutang Usaha Rp 300.000 (menunggu verifikasi), pemasok non-produk dengan tagihan biaya siap dikontrabon.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R2")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R2"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R2", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "ppn", "ppn_amount": 77000})
    bid = r.json()["id"]
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)).json()["status"] == "posted"
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={   # tagihan biaya kedua: siap dikontrabon
        "vendor_id": vid, "supplier_invoice_no": "INV-R2-2", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "non_ppn"})
    assert (await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)).json()["status"] \
        == "posted"
    for cid, ledger, sid, nilai in (("cb_r2_biaya", "biaya", vid, 777000), ("cb_r2_usaha", "usaha", "sup_r2", 300000)):
        await db.contra_bons.insert_one({
            "id": cid, "number": cid.upper(), "entity_id": KSC, "status": "submitted", "ap_ledger": ledger,
            "supplier_id": sid, "supplier_name": sid, "deductions": [], "created_at": now_iso(),
            "bills": [{"bill_id": bid if ledger == "biaya" else "vb_r2_x", "applied_amount": nilai, "grand_total": nilai}],
            "totals": {"bills_total": nilai, "net_payable": nilai}})
    h_usaha = await sesi(await akun(await peran_tanpa_acuan({"vendor_bill": ["view"], "contra_bon": ["view"]},
                                                            label="Kontrabon Usaha R2")))
    h_biaya = await sesi(await akun(await peran_tanpa_acuan({"expense_bill": ["view"], "contra_bon": ["view"]},
                                                            label="Kontrabon Biaya R2")))
    return {"vid": vid, "h_usaha": h_usaha, "h_biaya": h_biaya}


async def test_G4C_R2_tanda_terima_kontrabon_per_jenis(klien, siap):
    ru = (await klien.get("/api/contra-bons/cb_r2_biaya/receipt", headers=siap["h_usaha"])).json()["contra_bon"]
    rb = (await klien.get("/api/contra-bons/cb_r2_biaya/receipt", headers=siap["h_biaya"])).json()["contra_bon"]
    assert ru.get("amount_hidden") is True and ru["totals"]["net_payable"] is None      # probe C3-P2
    assert not rb.get("amount_hidden") and rb["totals"]["net_payable"] is not None
    ru = (await klien.get("/api/contra-bons/cb_r2_usaha/receipt", headers=siap["h_usaha"])).json()["contra_bon"]
    assert not ru.get("amount_hidden")


async def test_G4C_R2_ringkasan_kontrabon_per_jenis(klien, siap):
    su = (await klien.get("/api/contra-bons/summary", headers=siap["h_usaha"])).json()
    sb = (await klien.get("/api/contra-bons/summary", headers=siap["h_biaya"])).json()
    assert (su["waiting_count"], su["waiting_value"]) == (1, 300000), su
    assert (sb["waiting_count"], sb["waiting_value"]) == (1, 777000), sb
    assert sb["unbilled_gr_value"] is None                                  # GR belum ditagih = Hutang Usaha


async def test_G4C_R2_jadwal_tukar_faktur_per_jenis(klien, siap):
    def baris(out):
        return {r["supplier_id"]: r for r in out["rows"]}
    su = baris((await klien.get("/api/contra-bons/exchange-schedules", headers=siap["h_usaha"])).json())
    sb = baris((await klien.get("/api/contra-bons/exchange-schedules", headers=siap["h_biaya"])).json())
    assert sb[siap["vid"]]["billable_count"] == 1 and sb[siap["vid"]]["billable_value"] is not None
    assert su[siap["vid"]]["billable_count"] == 0                           # tagihan biaya tidak dihitung jenis usaha
    assert sb[siap["vid"]]["unbilled_gr_value"] is None


async def test_G4C_R2_gr_belum_ditagih_hanya_jenis_usaha(klien, siap):
    ru = (await klien.get("/api/contra-bons/unbilled-receipts", headers=siap["h_usaha"])).json()
    rb = (await klien.get("/api/contra-bons/unbilled-receipts", headers=siap["h_biaya"])).json()
    assert not ru.get("amount_hidden") and rb.get("amount_hidden") is True
