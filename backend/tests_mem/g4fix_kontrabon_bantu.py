"""Perbaikan G4 putaran susulan (NB-1…NB-3) — pembantu uji kontrabon yang dibayar lalu dibatalkan pembayarannya.
Bukan berkas uji. Pola `test_G4fix_U_X1_batal_bayar_kontrabon.py` / probe tinjauan ulang `probe-rr-uang`.

Semua fungsi menerima `klien`, `db`, dan header sesi; data dibuat per pemanggilan (nomor unik), aman dipakai banyak
modul dalam satu sesi pytest (database diulang per modul).
"""
import itertools

from core_utils import now_iso

KSC = "ent_ksc"
REK = "rek_g4nb"
BARIS = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 700000}]
_n = itertools.count(1)


async def siapkan(klien, db, kepala_admin, label: str) -> dict:
    """Sakelar tagihan biaya PT, pemasok non-produk, rekening bayar, taksonomi alasan kontrabon."""
    from services import config_resolver as resolver
    from services import contra_bon_service as cbs
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason=f"uji {label}")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": f"Sewa {label}"})
    assert r.status_code == 200, r.text
    if not await db.bank_accounts.find_one({"id": REK}):
        await db.bank_accounts.insert_one({"id": REK, "name": "Bank G4 NB", "entity_id": KSC, "account_type": "bank",
                                           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await cbs.reasons()   # pasang taksonomi alasan (sengketa / potongan)
    return {"vid": r.json()["id"], "h": {**kepala_admin, "X-Entity-Id": KSC}}


async def bayar(klien, h, cb_id: str, amount: float, kunci: str):
    return await klien.post(f"/api/contra-bons/{cb_id}/pay", headers={**h, "Idempotency-Key": kunci},
                            json={"amount": amount, "paid_at": now_iso()[:10], "bank_account_id": REK,
                                  "method": "transfer"})


async def batal_bayar(klien, h, cb_id: str, pid: str, note: str = "salah rekening bayar"):
    return await klien.post(f"/api/contra-bons/{cb_id}/payments/{pid}/void", headers=h, json={"note": note})


async def kontrabon_biaya_lunas(klien, db, s):
    """Dua tagihan biaya × 700.000 dalam satu kontrabon (disetujui), dibayar 1.400.000 → (cb, [id tagihan], bayar)."""
    ids = []
    for _ in range(2):
        r = await klien.post("/api/expense-bills", headers=s["h"], json={
            "vendor_id": s["vid"], "supplier_invoice_no": f"INV-NB-{next(_n)}", "bill_date": now_iso()[:10],
            "lines": BARIS, "tax_mode": "non_ppn"})
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=s["h"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
        ids.append(r.json()["id"])
    r = await klien.post("/api/contra-bons", headers=s["h"], json={
        "supplier_id": s["vid"], "entity_id": KSC, "bills": [{"bill_id": i} for i in ids]})
    assert r.status_code == 200, r.text
    cb = r.json()
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    r = await bayar(klien, s["h"], cb["id"], 1_400_000, f"nb-{cb['id']}")
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    cb = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    return cb, ids, cb["payments"][0]


async def usaha_lunas_dengan_nota(klien, db, h):
    """Faktur usaha 1.000.000 + nota debit retur beli 100.000 dipotong di kontrabon, dibayar kas 900.000.
    → (cb, supplier_id, bill_id, retur_id)."""
    tag = next(_n)
    sup, bid, rid = f"sup_nb_{tag}", f"vb_nb_{tag}", f"pret_nb_{tag}"
    await db.suppliers.insert_one({"id": sup, "name": f"Pemasok NB {tag}", "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({"id": bid, "bill_number": f"VB-NB-{tag}", "entity_id": KSC, "status": "posted",
                                      "supplier_id": sup, "supplier_name": f"Pemasok NB {tag}", "grand_total": 1_000_000,
                                      "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                      "due_date": now_iso()[:10], "created_at": now_iso()})
    await db.purchase_returns.insert_one({"id": rid, "number": f"PRET-NB-{tag}", "debit_note_number": f"DN-NB-{tag}",
                                          "entity_id": KSC, "status": "approved", "supplier_outcome": "ap_credit",
                                          "ap_basis": "hutang", "supplier_id": sup, "total_amount": 100_000,
                                          "ppn_amount": 0, "grand_total": 100_000, "approved_at": now_iso(),
                                          "created_at": now_iso()})
    r = await klien.post("/api/contra-bons", headers=h, json={"supplier_id": sup, "entity_id": KSC,
                                                             "bills": [{"bill_id": bid}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=h,
                         json={"kind": "purchase_return", "ref_id": rid})
    assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    r = await bayar(klien, h, cb["id"], 900_000, f"nb-{cb['id']}")
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    cb = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    return cb, sup, bid, rid
