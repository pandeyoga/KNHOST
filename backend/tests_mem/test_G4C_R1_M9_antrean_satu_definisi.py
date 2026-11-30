"""G4-C putaran perbaikan 1 — M9-1 (+M9-2, M9-3): SATU definisi tagihan biaya (`vendor_kind.Q_TAGIHAN_BIAYA`:
`bill_type="expense"` ATAU `ap_ledger="biaya"`) di antrean Pusat Persetujuan, Meja Keuangan, dan pintu setujui.

Tagihan kampanye ke pemasok non-produk (berpotret Hutang Biaya) yang menunggu ACC masuk antrean `expense_bill` dan
diputus dengan `expense_bill.approve` (izin per jenis hutang, sama dengan ubah/bayar); tagihan kampanye Hutang Usaha
tetap di antrean `vendor_bill`. Baris pengaju sendiri di papan tidak ditawari tombol Setujui (M9-2); meja diurut menurut
waktu diajukan (M9-3).
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update", "approve", "reject"], "approval": ["view"]},
                                  label="Staf Biaya R1 M9")
    ua = await akun(rid)
    h_a = await sesi(ua)
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa R1 M9"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=h_a, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R1-M9", "bill_date": now_iso()[:10],
        "lines": [{"description": "Sewa ruang", "expense_account_code": "6-4100", "amount": 2000000}]})
    eb = r.json()["id"]
    assert (await klien.post(f"/api/expense-bills/{eb}/submit", headers=h_a)).json()["status"] == "pending_approval"
    lama = "2026-01-02T03:00:00+00:00"
    for bid, ledger in (("vb_m9_kamp_biaya", "biaya"), ("vb_m9_kamp_usaha", "usaha")):
        await db.vendor_bills.insert_one({
            "id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "pending_approval",
            "bill_type": "campaign_expense", "ap_ledger": ledger, "supplier_id": vid, "supplier_name": "Sewa R1 M9",
            "grand_total": 500000, "po_id": "", "created_by_id": "usr_lain", "bill_date": now_iso()[:10],
            "submitted_at": lama, "created_at": now_iso()})
    return {"eb": eb, "h_a": h_a}


async def _papan(klien, h, key):
    r = await klien.get(f"/api/approvals/queue-board/{key}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G4C_R1_M9_1_antrean_per_jenis_hutang(klien, kepala_admin, siap):
    r = await klien.get("/api/approvals/backlog", headers=kepala_admin)
    hitung = {x["key"]: x["count"] for x in r.json()["all_items"]}
    assert (hitung["vendor_bill"], hitung["expense_bill"]) == (1, 2), hitung
    assert [x["id"] for x in (await _papan(klien, kepala_admin, "vendor_bill"))["rows"]] == ["vb_m9_kamp_usaha"]
    baris = {x["id"]: x for x in (await _papan(klien, kepala_admin, "expense_bill"))["rows"]}
    assert set(baris) == {siap["eb"], "vb_m9_kamp_biaya"}
    assert baris["vb_m9_kamp_biaya"]["action"]["path"] == "/vendor-bills/vb_m9_kamp_biaya/approve"
    assert baris[siap["eb"]]["action"]["path"] == f"/expense-bills/{siap['eb']}/approve"


async def test_G4C_R1_M9_1_setujui_kampanye_biaya_butuh_izin_tagihan_biaya(klien, akun, sesi, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"vendor_bill": ["view", "approve", "reject"]},
                                                      label="Penyetuju Pemasok R1 M9")))
    r = await klien.post("/api/vendor-bills/vb_m9_kamp_biaya/approve", headers=h)
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text
    r = await klien.post("/api/vendor-bills/vb_m9_kamp_biaya/reject", headers=h, json={"notes": "salah pemasok"})
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text


async def test_G4C_R1_M9_2_pengaju_tidak_ditawari_setujui(klien, siap):
    baris = {x["id"]: x for x in (await _papan(klien, siap["h_a"], "expense_bill"))["rows"]}
    aksi = baris[siap["eb"]]["action"]
    assert aksi["path"] == "" and aksi["blocked_reason"], aksi


async def test_G4C_R1_M9_3_meja_tagihan_biaya_urut_waktu_diajukan(klien, kepala_admin, siap):
    r = await klien.get("/api/finance/desk", headers=kepala_admin)
    q = {x["id"]: x for x in r.json()["queues"]}
    assert [x["ref_id"] for x in q["tagihan_biaya"]["rows"]] == ["vb_m9_kamp_biaya", siap["eb"]]
