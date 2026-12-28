"""G6-C putaran 3 — barang tanpa nomor roll dari form retur sampai uangnya selesai (alur lama: uang sesudah QC).

Pesanan 40 yd × 50.000 + PPN 11 % = 2.220.000, dibayar 75 % (1.665.000) → sisa tagihan 555.000; surat jalannya tanpa roll.
Retur 15 yd = 750.000 + PPN 82.500 = 832.500 → potong tagihan 555.000, tunai 277.500. HPP balik = 15 × 30.000 = 450.000.
"""
import base64

import pytest

from pembantu import jurnal_dari
from pembantu_rqc import PNG, _so_terkirim, akun_jurnal, balik, dunia_rqc, larik_bertapis
from pembantu_rqc_klaim import _w
from pembantu_rqc_qc import spk_retur, tugaskan, tutup_spk

FOTO = {"name": "cacat.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    so = await _so_terkirim(db, _w(d), d["sari"], [("N1", 40.0, {})], bayar=0.75)
    await db.shipments.update_one({"id": so["shipment_id"]}, {"$set": {"rolls": []}})      # surat jalan lama: jumlah saja
    await db.inventory_rolls.delete_one({"id": so["rolls"]["N1"]["id"]})
    d["so"]["N"] = so
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def sisa(db, so) -> float:
    o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    return round(o["grand_total"] - sum(p["amount"] for p in o["payments"]), 2)


async def test_G6C3_tanpa_nomor_roll_sampai_uang(klien, h_sales, kepala_admin, db, dunia):
    so = dunia["so"]["N"]
    assert await sisa(db, so) == 555_000
    r = await klien.post("/api/sales-returns-form", headers=h_sales, json={
        "order_id": so["id"], "wish": "nota_kredit", "photos": [FOTO], "return_plan": {"cara": "dikirim_toko"},
        "items": [{"product_id": dunia["produk"], "quantity": 15, "unit": "yard", "reason": "warna_beda"}]})
    assert r.status_code == 200, r.text
    url = f"/api/sales-returns/{r.json()['id']}"
    rid = r.json()["id"]
    assert (await klien.post(f"{url}/approve", headers=kepala_admin, json={"notes": ""})).status_code == 200

    async def selesaikan():
        return await klien.post(f"{url}/settle", headers=kepala_admin, json={
            "outcome": "refund", "refund_account_id": dunia["rekening"], "return_warehouse_id": dunia["gdj"], "decision_note": "uji"})
    r = await selesaikan()
    assert r.status_code == 400 and "QC" in r.text, r.text                                  # uang menunggu QC
    spk = await spk_retur(rid)
    await tugaskan(klien, kepala_admin, spk["id"])
    periksa = {"part": "qc", "defects": [], "grade": "A", "condition": "ok", "actual_qty": 15}
    baris = f"/api/inspections/{spk['id']}/lines/{spk['lines'][0]['id']}/inspect"
    r = await klien.post(baris, headers=kepala_admin, json=periksa)
    assert r.status_code == 400 and "terima" in r.text, r.text                              # QC menunggu barangnya
    for tahap in ("shipped_to_store", "goods_arrived"):
        assert (r := await klien.post(f"{url}/milestone", headers=kepala_admin, json={"milestone": tahap})).status_code == 200, r.text
    assert (r := await klien.post(baris, headers=kepala_admin, json=periksa)).status_code == 200, r.text
    assert (r := await tutup_spk(klien, kepala_admin, spk["id"])).status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": rid}))["status"] == "inspected"
    pratinjau = await klien.post(f"{url}/settle-preview", headers=kepala_admin, json={
        "outcome": "refund", "refund_account_id": dunia["rekening"]})
    assert pratinjau.status_code == 200 and pratinjau.json()["gross_amount"] == 832_500, pratinjau.text
    r = await selesaikan()
    assert r.status_code == 200 and r.json()["status"] == "refund_settled", r.text

    [cn] = await db.credit_notes.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (cn["gross_amount"], cn["ar_applied"], cn["excess_amount"], cn["gl_status"]) == (832_500, 555_000, 277_500, "posted"), cn
    assert await sisa(db, so) == 0
    [kas] = await db.cash_transactions.find({"ref_id": rid, "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert (kas["direction"], kas["amount"], kas["account_id"]) == ("out", 277_500, dunia["rekening"])
    [je] = await jurnal_dari("sales_return", rid)
    akun = akun_jurnal(je)
    assert akun["1-1200"][1] == 555_000 and akun["1-1300"][0] == 450_000, akun
    [roll] = await db.inventory_rolls.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (roll["status"], roll["length_remaining"], roll["unit_cost"], roll["warehouse_id"]) == (
        "quarantine", 15, 30_000, dunia["gdj"]) and roll["roll_no"], roll                 # kini punya nomor roll sendiri

    r = await balik(klien, kepala_admin, rid)
    assert r.status_code == 200, r.text
    assert await sisa(db, so) == 555_000 and not await db.inventory_rolls.count_documents(
        {"id": roll["id"], "status": "quarantine", "length_remaining": {"$gt": 0}})
    assert not await db.cash_transactions.count_documents({"ref_id": rid, "status": {"$ne": "void"}})
