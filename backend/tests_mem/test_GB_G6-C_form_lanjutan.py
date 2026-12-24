"""G6-C putaran 2 — form retur: lewat batas dalam satu langkah, barang tanpa nomor roll, permintaan "perbaikan" ditutup, kiriman
ulang yang kalah bentrok, dan peringatan roll yang sudah punya retur.

Dunia uji `pembantu_rqc.dunia_rqc` + pesanan pemasok D: W1–W3 @ 20 yd dikirim 60 hari lalu (batas retur 21 hari).
"""
import base64
from datetime import date, timedelta
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_rqc import KSC, PNG, dunia_rqc, larik_bertapis, proses_uang, uid
from pembantu_rqc_klaim import so_pemasok
from services.book_date import tanggal_buku

FORM = "/api/sales-returns-form"
FOTO = {"name": "cacat.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}
ALASAN = "Toko langganan, cacat baru ketahuan saat dipotong"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    d["so"]["D"] = await so_pemasok(db, d, [("W1", 20.0), ("W2", 20.0), ("W3", 20.0)])
    lama = f"{(date.fromisoformat(tanggal_buku()) - timedelta(days=60)).isoformat()}T03:00:00+00:00"
    await db.shipments.update_many({"order_id": d["so"]["D"]["id"]}, {"$set": {"created_at": lama}})
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


def badan(dunia, items, so: str = "D", **kw) -> Dict[str, Any]:
    return {"order_id": dunia["so"][so]["id"], "items": items, "wish": "nota_kredit", "photos": [FOTO],
            "return_plan": {"cara": "dikirim_toko"}, "notes": "", **kw}


def roll(dunia, kode: str, qty: float, **kw) -> Dict[str, Any]:
    return {"roll_id": dunia["rolls"][kode]["id"], "quantity": qty, "unit": "yard", "reason": "warna_beda", **kw}


async def minta(klien, h, isi) -> str:
    r = await klien.post(FORM, headers=h, json=isi)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def galat(r):
    d = r.json().get("detail")
    return (d.get("code"), d.get("message")) if isinstance(d, dict) else ("", str(d))


# ═══ "Perbaikan" belum punya jalur ══════════════════════════════════════════════════════════════════════════════════════
async def test_G6C2_perbaikan_tidak_ditawarkan(klien, h_sales, dunia):
    j = (await klien.get(f"{FORM}/pesanan/{dunia['so']['B']['id']}", headers=h_sales)).json()
    assert [w["value"] for w in j["wishes"]] == ["ganti_barang", "nota_kredit"]
    r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [roll(dunia, "B1", 10)], so="B", wish="perbaikan"))
    assert r.status_code == 400 and "perbaikan" not in galat(r)[1].lower(), r.text


# ═══ Lewat batas: disetujui sekaligus dengan pengecualiannya ════════════════════════════════════════════════════════════
async def test_G6C2_lewat_batas_satu_langkah(klien, h_sales, kepala_admin, akun, sesi, db, dunia):
    j = (await klien.get(f"{FORM}/pesanan/{dunia['so']['D']['id']}", headers=h_sales)).json()
    assert j["window"]["within"] is False and j["photo_min"] >= 1
    rid = await minta(klien, h_sales, badan(dunia, [roll(dunia, "W1", 20)]))
    url = f"/api/sales-returns/{rid}/approve"
    x = (await klien.get(f"/api/sales-returns/{rid}", headers=kepala_admin)).json()["window_exception"]
    assert x["needed"] and x["allowed"] and x["deadline"], x
    for alasan in ("", "pendek"):
        r = await klien.post(url, headers=kepala_admin, json={"notes": "", "window_reason": alasan})
        assert r.status_code == 400 and galat(r)[0] == "ALASAN_LEWAT_BATAS", r.text
    # Yang boleh menyetujui retur tetapi tidak boleh memberi pengecualian diberi tahu siapa yang bisa.
    from services import approval_policy_service as aps
    await db.approval_policies.insert_one({**aps._row("sales_return_exception", KSC, 1, ["admin"], setara=False),
                                           "id": "apr_g6c2", "version": 1})
    try:
        h_mgr = await sesi(await akun("manager", entitas=(KSC,)))
        x = (await klien.get(f"/api/sales-returns/{rid}", headers=h_mgr)).json()["window_exception"]
        assert x["needed"] and not x["allowed"] and aps.role_label("admin") in x["who"], x
        r = await klien.post(url, headers=h_mgr, json={"notes": "", "window_reason": ALASAN})
        assert r.status_code == 403 and aps.role_label("admin") in galat(r)[1], r.text
    finally:
        await db.approval_policies.delete_one({"id": "apr_g6c2"})
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert doc["status"] == "pending_approval" and not doc.get("exceptions")          # belum ada yang tersimpan
    r = await klien.post(url, headers=kepala_admin, json={"notes": "", "window_reason": ALASAN})
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    [e] = doc["exceptions"]
    assert (e["kind"], e["status"], e["reason"], e["requested_by_id"]) == ("window", "approved", ALASAN, dunia["sales"]["id"]), e
    assert e["attachment_ids"] == [doc["attachments"][0]["id"]] and e["decided_by_id"] and e["decided_by_id"] != e["requested_by_id"]
    assert (await klien.get(f"/api/sales-returns/{rid}", headers=kepala_admin)).json()["window_exception"]["needed"] is False
    r = await proses_uang(klien, kepala_admin, rid, {dunia["rolls"]["W1"]["id"]: "store_credit"})
    assert r.status_code == 200, r.text                                               # uangnya tidak tertahan lagi


async def test_G6C2_pengecualian_yang_sudah_diajukan_dipakai(klien, h_sales, kepala_admin, db, dunia):
    rid = await minta(klien, h_sales, badan(dunia, [roll(dunia, "W2", 20)]))
    foto = (await db.sales_returns.find_one({"id": rid}))["attachments"][0]["id"]
    e = {"id": "rex_g6c2", "kind": "window", "status": "pending", "reason": "diajukan lebih dulu oleh sales", "attachment_ids": [foto],
         "requested_by": "Sales", "requested_by_id": dunia["sales"]["id"], "requested_at": now_iso()}
    await db.sales_returns.update_one({"id": rid}, {"$set": {"exceptions": [e]}})
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=kepala_admin, json={"window_reason": ALASAN})
    assert r.status_code == 200, r.text
    [e] = (await db.sales_returns.find_one({"id": rid}))["exceptions"]
    assert (e["id"], e["status"], e["reason"], e["decision_note"]) == (
        "rex_g6c2", "approved", "diajukan lebih dulu oleh sales", ALASAN), e


async def test_G6C2_menolak_semua_roll_tidak_butuh_pengecualian(klien, h_sales, kepala_admin, db, dunia):
    rid = await minta(klien, h_sales, badan(dunia, [roll(dunia, "W3", 20)]))
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=kepala_admin, json={
        "roll_decisions": [{"roll_id": dunia["rolls"]["W3"]["id"], "decision": "reject", "reason": "bukan cacat pabrik"}]})
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    # Dalam batas: tidak ada yang ditanya.
    rid = await minta(klien, h_sales, badan(dunia, [roll(dunia, "B2", 10)], so="B"))
    assert (await klien.get(f"/api/sales-returns/{rid}", headers=kepala_admin)).json()["window_exception"]["needed"] is False
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=kepala_admin, json={"notes": ""})
    assert r.status_code == 200 and not r.json().get("exceptions"), r.text


# ═══ Barang lama tanpa nomor roll: isi jumlah, uang sesudah QC ══════════════════════════════════════════════════════════
async def test_G6C2_tanpa_nomor_roll(klien, h_sales, kepala_admin, db, dunia):
    so = dunia["so"]["B"]
    p2 = uid("prd")
    await db.products.insert_one({"id": p2, "sku": "LAMA-1", "name": "Kain Lama", "base_unit": "yard", "price": 40_000,
                                  "status": "active", "category": "Kain", "created_at": now_iso()})
    await db.sales_orders.update_one({"id": so["id"]}, {"$push": {"items": {
        "product_id": p2, "product_name": "Kain Lama", "sku": "LAMA-1", "quantity": 60, "base_quantity": 60, "unit": "yard",
        "price": 40_000, "line_total": 2_400_000}}})
    await db.shipments.insert_one({"id": uid("shp"), "shipment_no": "SJ/LAMA/1", "entity_id": KSC, "order_id": so["id"],
                                   "order_number": so["number"], "product_id": p2, "qty": 60, "unit": "yard", "rolls": [],
                                   "status": "dispatched", "created_at": now_iso()})
    j = (await klien.get(f"{FORM}/pesanan/{so['id']}", headers=h_sales)).json()
    [t] = j["unnumbered"]
    assert (t["product_id"], t["product_name"], t["remaining"], t["unit"]) == (p2, "Kain Lama", 60, "yard"), t
    barang = {"product_id": p2, "quantity": 15, "unit": "yard", "reason": "warna_beda"}
    for isi, kata in ((dict(barang, quantity=61), "60"), (dict(barang, quantity=0), "Kain Lama"),
                      (dict(barang, product_id=dunia["produk"]), "roll"), ({"quantity": 5, "reason": "warna_beda"}, "barang")):
        r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [isi], so="B"))
        assert r.status_code == 400 and kata.lower() in galat(r)[1].lower(), (isi, r.text)
    rid = await minta(klien, h_sales, badan(dunia, [barang], so="B"))
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert not doc.get("flow") and doc["status"] == "pending_approval"                # alur lama: uang sesudah QC
    [it] = doc["items"]
    assert (it["product_id"], it["quantity_returned"], it.get("roll_ids") or [], it["reason"]) == (p2, 15, [], "Warna tidak sesuai")
    assert doc["return_plan"]["cara"] == "dikirim_toko" and len(doc["attachments"]) == 1
    j = (await klien.get(f"{FORM}/pesanan/{so['id']}", headers=h_sales)).json()
    assert j["unnumbered"][0]["remaining"] == 45
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=kepala_admin, json={"notes": ""})
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {"x": "refund"})
    assert r.status_code >= 400, r.text                                               # uang belum bisa sebelum QC
    r = await klien.get("/api/sales-returns/eligible-orders", headers=h_sales, params={"q": so["number"]})
    [baris] = r.json()["items"]
    assert baris["returnable_qty"] == 20 + 60 - 10 - 15, baris                        # B1 + B2 (10 sudah diretur) + kain lama


# ═══ Dua kiriman berbarengan: yang kalah boleh mencoba lagi dengan kunci yang sama ══════════════════════════════════════
async def test_G6C2_kalah_bentrok_tidak_jadi_jawaban_tetap(klien, h_sales, db, dunia):
    so = dunia["so"]["A"]["id"]
    await db.return_create_locks.insert_one({"_id": so, "at": now_iso()})             # kiriman lain sedang disimpan
    h, isi = {**h_sales, "Idempotency-Key": "g6c2-bentrok"}, badan(dunia, [roll(dunia, "R1", 30)], so="A")
    r = await klien.post(FORM, headers=h, json=isi)
    assert r.status_code == 409 and galat(r)[0] == "SAGA_IN_PROGRESS", r.text         # antrean HP mencoba lagi sendiri
    assert r.headers.get("x-idempotency-retry") == "true"
    await db.return_create_locks.delete_one({"_id": so})
    r = await klien.post(FORM, headers=h, json=isi)
    assert r.status_code == 200 and "x-idempotent-replay" not in r.headers, r.text


# ═══ Potongan roll yang jumlahnya sama: diperingatkan, tetap boleh ══════════════════════════════════════════════════════
async def test_G6C2_peringatan_roll_sudah_punya_retur(klien, h_sales, db, dunia):
    r1 = dunia["rolls"]["R1"]["id"]
    ada = await db.sales_returns.find_one({"order_id": dunia["so"]["A"]["id"]})
    j = (await klien.get(f"{FORM}/pesanan/{dunia['so']['A']['id']}", headers=h_sales)).json()
    x = next(x for x in j["rolls"] if x["roll_id"] == r1)
    assert x["returns"] == [{"number": ada["number"], "quantity": 30}] and x["remaining"] == 70, x
    assert next(x for x in j["rolls"] if x["roll_id"] == dunia["rolls"]["R2"]["id"])["returns"] == []
    await minta(klien, h_sales, badan(dunia, [roll(dunia, "R1", 30)], so="A"))


# ═══ Alasan per roll dan tanda label tetap terbaca penyetuju ════════════════════════════════════════════════════════════
async def test_G6C2_alasan_dan_label_per_roll(klien, h_sales, kepala_admin, db, dunia):
    rid = await minta(klien, h_sales, badan(dunia, [roll(dunia, "R1", 40), roll(dunia, "R2", 80, reason="salah_pesan", label_missing=True)], so="A"))
    [it] = (await klien.get(f"/api/sales-returns/{rid}", headers=kepala_admin)).json()["items"]
    d1, d2 = (it["roll_details"][dunia["rolls"][k]["id"]] for k in ("R1", "R2"))
    assert (d1["reason_code"], d2["reason_code"]) == ("warna_beda", "salah_pesan")
    assert (d1["hangtag_missing"], d1["label_missing"], d2["hangtag_missing"], d2["label_missing"]) == (False, False, True, True)
    r = await klien.post(f"/api/sales-returns/{rid}/approve", headers=kepala_admin, json={"notes": ""})
    assert r.status_code == 400 and galat(r)[0] == "TANDA_BELUM_DIPERIKSA" and dunia["rolls"]["R2"]["roll_no"] in galat(r)[1], r.text
