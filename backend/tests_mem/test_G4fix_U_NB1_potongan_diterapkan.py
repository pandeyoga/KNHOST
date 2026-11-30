"""Perbaikan G4 putaran susulan NB-1 (Critical) — sesudah batal bayar kontrabon, potongan yang sudah diterapkan tidak
boleh terbuka lagi.

Pintu `void_payment` (X-1) membuat `paid_total` kembali 0; penjaga lama memakai `paid_total` sebagai tanda "belum pernah
dibayar", jadi kontrabon yang potongannya SUDAH diterapkan bisa disengketakan, dibatalkan, dan ditambah potongan:
  * RR2 — nota debit (retur beli 100.000) yang sudah melunasi faktur kembali "tersedia" dan dipotong lagi di kontrabon
    baru → faktur dilunasi nota yang sama dua kali (buku besar ≠ buku pembantu).
  * RR3 — potongan baru ditambah sesudah batal bayar tidak pernah diterapkan (`_plan_contra_bon` menganggap pembayaran
    "pertama" hanya bila daftar `payments` kosong) → kontrabon lunas, faktur bersisa.

Ruling pemimpin: penanda eksplisit `potongan_diterapkan` (+ waktu) di kontrabon, ditulis pembayaran pertama (dan
pembatalan bayar untuk data lama); selama menyala sengketa, batal kontrabon, tambah/hapus potongan → 409; bayar ulang hanya
membayar sisa bersih (potongan tidak diterapkan lagi); `_plan_contra_bon` membaca penanda. Kontrabon lama tanpa penanda:
diturunkan dari jejak (potongan ber-`applied_at`, daftar pembayaran termasuk yang batal, status lunas) — ragu = sudah
diterapkan (gagal-tertutup).
"""
import pytest

from g4fix_kontrabon_bantu import KSC, bayar, batal_bayar, kontrabon_biaya_lunas, siapkan, usaha_lunas_dengan_nota

SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "NB1"))
    return SIMPAN


async def test_G4fix_NB1_penanda_ditulis_pembayaran_pertama(klien, db, siap):
    cb, _ids, _bayar = await kontrabon_biaya_lunas(klien, db, siap)
    assert cb["potongan_diterapkan"] is True and cb["potongan_diterapkan_at"]


async def test_G4fix_NB1_RR2_nota_debit_tidak_bisa_dipakai_dua_kali(klien, db, siap):
    from services import contra_bon_service as cbs
    h = siap["h"]
    cb, sup, bid, _rid = await usaha_lunas_dengan_nota(klien, db, h)
    r = await batal_bayar(klien, h, cb["id"], cb["payments"][0]["id"])
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    r = await klien.post(f"/api/contra-bons/{cb['id']}/dispute", headers=h,
                         json={"reason_code": "cb_other_agreed", "note": "nilai salah"})
    assert r.status_code == 409 and "potongannya sudah diterapkan" in r.json()["detail"], r.text
    r = await klien.post(f"/api/contra-bons/{cb['id']}/cancel", headers=h, json={"note": "kontrabon salah"})
    assert r.status_code == 409 and "potongannya sudah diterapkan" in r.json()["detail"], r.text
    assert (await cbs.available_credits(sup, KSC))["purchase_returns"] == []   # nota tetap terpakai
    # Bayar ulang = sisa bersih 900.000; nota TIDAK diterapkan lagi.
    r = await bayar(klien, h, cb["id"], 900_000, f"nb1-ulang-{cb['id']}")
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    nota = [p["amount"] for p in b["payments"] if p.get("method") == "kontrabon:deduction" and not p.get("voided")]
    assert nota == [100_000] and (b["status"], b["amount_paid"]) == ("paid", 1_000_000), (nota, b["amount_paid"])


async def test_G4fix_NB1_RR3_potongan_tidak_bisa_ditambah_sesudah_batal_bayar(klien, db, siap):
    h = siap["h"]
    cb, ids, pay = await kontrabon_biaya_lunas(klien, db, siap)
    r = await batal_bayar(klien, h, cb["id"], pay["id"], "lupa potongan denda")
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/contra-bons/{cb['id']}/dispute", headers=h,
                         json={"reason_code": "cb_other_agreed", "note": "lupa potongan"})
    assert r.status_code == 409, r.text
    # Jalan lain menuju status yang menerima potongan (mis. data lama `disputed`) tetap tertutup selama penanda menyala.
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "disputed"}})
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=h,
                         json={"kind": "supplier_penalty", "amount": 200_000, "reason_code": "cb_supplier_late"})
    assert r.status_code == 409 and "sudah diterapkan" in r.json()["detail"], r.text
    r = await klien.post(f"/api/contra-bons/{cb['id']}/cancel", headers=h, json={"note": "kontrabon salah"})
    assert r.status_code == 409, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    assert not (await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})).get("deductions")
    r = await bayar(klien, h, cb["id"], 1_400_000, f"nb1-rr3-{cb['id']}")
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    for i in ids:
        b = await db.vendor_bills.find_one({"id": i}, {"_id": 0})
        assert (b["status"], b["amount_paid"]) == ("paid", 700_000)


async def test_G4fix_NB1_data_lama_tanpa_penanda_gagal_tertutup(klien, db, siap):
    """Kontrabon lama (tanpa `potongan_diterapkan`) yang pernah dibayar lalu dibatalkan: jejak daftar pembayaran (termasuk
    yang batal) = sudah diterapkan → sengketa 409 dan `_plan_contra_bon` tidak menerapkan potongan lagi."""
    from services import ap_payment_service as aps
    from services import contra_bon_service as cbs
    h = siap["h"]
    cb, _sup, _bid, _rid = await usaha_lunas_dengan_nota(klien, db, h)
    r = await batal_bayar(klien, h, cb["id"], cb["payments"][0]["id"])
    assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$unset": {"potongan_diterapkan": "",
                                                                   "potongan_diterapkan_at": ""}})
    lama = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert cbs.potongan_sudah_diterapkan(lama) is True
    r = await klien.post(f"/api/contra-bons/{cb['id']}/dispute", headers=h,
                         json={"reason_code": "cb_other_agreed", "note": "nilai salah"})
    assert r.status_code == 409, r.text
    plan = await aps._plan_contra_bon(dict(lama), 900_000, "", "rek_g4nb", "transfer", "apn_uji_nb1",
                                      {"id": "uji", "name": "uji"})
    assert plan["deductions"] == [] and plan["deduction_total"] == 0
    assert {a["source"] for a in plan["allocations"]} == {"cash"}
    # Kontrabon yang BELUM pernah dibayar tetap bebas disengketakan (tanpa penanda, tanpa jejak).
    baru = {"status": "approved", "payments": [], "deductions": [{"amount": 1, "applied_at": ""}]}
    assert cbs.potongan_sudah_diterapkan(baru) is False
