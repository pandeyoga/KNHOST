"""G5 perbaikan akhir — butir 5 (T5 M2, ruling pemimpin): konfirmasi bayar menyebut potongan uang muka yang AKAN
diterapkan (nominal + nomor UMP), memakai pratinjau server yang sama (`GET /supplier-prepayments/tersedia` →
`ap_payment_service.usulan_potongan`).

Hitung tangan: pemasok S5 di PT KSC, UMP Rp 1.000.000 dibayar; tagihan TG Rp 1.500.000.
  * Pratinjau kas 500.000 → ruang 1.000.000, usulan min(1.000.000, 1.000.000) = 1.000.000, rincian = [UMP 1.000.000].
  * Kartu Asisten `vendor_bill_pay` kas 500.000: baris "Sisa hutang" 1.500.000 → 0 (1.500.000 − 500.000 − 1.000.000),
    baris "Dipotong uang muka" Rp 1.000.000 (nomor UMP), ringkasan menyebutnya, argumen membawa potongan 1.000.000.
  * Disetujui → tagihan lunas: kas 500.000 + pelunasan uang muka 1.000.000; satu pemakaian 1.000.000.
  * Kartu kedua disiapkan saat uang muka tersedia; uang muka berubah (dipakai bayar lain) sebelum disetujui → basi
    (sidik jari pratinjau), tanpa kas.

    python -m pytest backend/tests_mem/test_G5F_5_konfirmasi_potongan.py -n 0 -q -p no:cacheprovider
"""
import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
JT = 1_000_000
REK = "rek_g5f5"
TOOL = "/api/ai/tools/prepare_action"
IZIN_FIN = {"ai": ["view"], "ai_finance": ["view", "pay", "approve"], "vendor_bill": ["view", "pay"],
            "contra_bon": ["view", "pay"], "cash": ["view", "create"]}


async def _atur(klien, h, key, value, *, scope_type="entity", scope_id=KSC):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id, "reason": "uji G5F5"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi, peran_tanpa_acuan):
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G5F5", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 50 * JT})
    for sid in ("sup_g5f5", "sup_g5f5b"):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0})

    async def ump(pihak, amount):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "alasan": "DP benang uji G5F5"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": REK, "txn_date": HARI_INI})
        assert r.status_code == 200, r.text
        return r.json()

    rid = await peran_tanpa_acuan(IZIN_FIN, label="G5F5 fin")
    fin = await akun(rid, entitas=(KSC,))
    r = await klien.patch(f"/api/users/{fin['id']}", headers=kepala_admin,
                          json={"data": {"ai_finance": {"enabled": True, "classes": ["B", "C"]}}})
    assert r.status_code == 200, r.text
    await _atur(klien, kepala_admin, "ai.tindakan_uang_keluar", True)
    await _atur(klien, kepala_admin, "ai.enabled", True, scope_type="global", scope_id="")
    return {"ump": ump, "h_fin": await sesi(fin)}


async def _tagihan(db, bid, sup, total):
    from services import gl_service as gl
    b = {"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "supplier_id": sup, "supplier_name": f"Pemasok {sup}",
         "status": "posted", "grand_total": float(total), "subtotal": float(total), "amount_paid": 0.0, "payments": [],
         "timeline": [], "po_id": None, "bill_date": HARI_INI, "bill_type": "", "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(b))
    assert await gl.post_vendor_bill(b)
    return b


async def _kartu(klien, h, bid, amount, **isi):
    r = await klien.post(TOOL, headers=h, json={"action": "vendor_bill_pay", "user_request": "uji G5F5", "session_id": "",
                                                "args": {"bill_id": bid, "amount": amount, "bank_account_id": REK, **isi}})
    assert r.status_code == 200, r.text
    return r.json()["card"]


async def test_G5F_5_U1_pratinjau_menyebut_rincian_ump(klien, kepala_admin, db, siap):
    u = await siap["ump"]("sup_g5f5", JT)
    await _tagihan(db, "vb_g5f5", "sup_g5f5", 1_500_000)
    r = await klien.get("/api/supplier-prepayments/tersedia", headers=kepala_admin,
                        params={"bill_id": "vb_g5f5", "amount": 500_000})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["usulan"], [(x["nomor"], x["nominal"]) for x in j["rincian"]]) == (JT, [(u["number"], JT)]), j
    siap["nomor"] = u["number"]


async def test_G5F_5_U2_kartu_asisten_menyebut_potongan_dan_mengirimnya(klien, db, siap):
    k = await _kartu(klien, siap["h_fin"], "vb_g5f5", 500_000)
    rows = {x["label"]: x for x in k["plan"]["rows"]}
    assert (rows["Sisa hutang VB_G5F5"]["before"], rows["Sisa hutang VB_G5F5"]["after"]) == (1_500_000, 0), rows
    assert siap["nomor"] in rows["Dipotong uang muka"]["after"] and "1.000.000" in rows["Dipotong uang muka"]["after"]
    assert "Dipotong uang muka" in k["plan"]["summary"] and siap["nomor"] in k["plan"]["summary"]
    r = await klien.post(f"/api/ai/actions/{k['id']}/confirm", headers=siap["h_fin"],
                         json={"reason": "pemasok minta dilunasi hari ini", "retype": "500000"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    bill = await db.vendor_bills.find_one({"id": "vb_g5f5"}, {"_id": 0})
    assert bill["status"] == "paid" and sorted(p["amount"] for p in bill["payments"]) == [500_000, JT], bill["payments"]
    pakai = [p async for p in db.uang_muka_pemakaian.find({"dokumen_id": "vb_g5f5"}, {"_id": 0})]
    assert [(p["nominal"], p["status"]) for p in pakai] == [(JT, "diterapkan")]


async def test_G5F_5_U3_uang_muka_berubah_kartu_basi(klien, kepala_admin, db, siap):
    await siap["ump"]("sup_g5f5b", JT)
    await _tagihan(db, "vb_g5f5b1", "sup_g5f5b", 800_000)
    await _tagihan(db, "vb_g5f5b2", "sup_g5f5b", 700_000)
    k = await _kartu(klien, siap["h_fin"], "vb_g5f5b1", 300_000, alasan_potongan="sebagian tunai")   # PP-13: usulan 800.000, dipotong 500.000
    assert {x["label"]: x for x in k["plan"]["rows"]}["Dipotong uang muka"]["after"].startswith("Rp")
    r = await klien.post("/api/vendor-bills/vb_g5f5b2/pay", headers={**kepala_admin, "Idempotency-Key": "g5f5-b2"},
                         json={"amount": 0, "paid_at": HARI_INI, "bank_account_id": REK})   # memakai 700.000
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/ai/actions/{k['id']}/confirm", headers=siap["h_fin"],
                         json={"reason": "pemasok minta dilunasi hari ini", "retype": "300000"})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["error_code"]) == ("failed", "stale"), r.text
    assert await db.cash_transactions.count_documents({"ref_type": "vendor_bill", "ref_id": "vb_g5f5b1"}) == 0
