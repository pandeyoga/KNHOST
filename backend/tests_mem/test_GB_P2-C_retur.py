"""P2-C — uang dan pajak retur jual (tinjauan bebas R3a).

1  saldo pelanggan dari beberapa penyelesaian satu retur diperiksa jumlahnya, bukan satu per satu
2  roll dari barang yang ada di dua baris pesanan dikreditkan dengan harga barisnya sendiri
3  harga khusus dipasang di baris yang memintanya
4  draf dokumen pajak ikut batal bersama notanya, dan draf dokumen yang sudah batal tidak bisa diterbitkan
5  ongkir pelanggan dihitung ulang dari biaya kiriman terkini sesudah potongannya dibalik
6  roll yang ditandai hilang lalu ketemu bisa diterima lagi

Dua orang bersamaan dan server mati di tengah di MongoDB asli: `scripts/uji_mati/retur.py` (balik, hilang)."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_g6c import NILAI, akun, pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_rqc import KIRIMAN, KSC, balik, buat_kiriman, buat_qc2, proses_uang, setujui, uid

pytestmark = pytest.mark.anyio


async def _retur(klien, h_sales, h, dunia, so, kode=None):  # noqa: F811
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode or so["kode"]])
    await setujui(klien, h, r["id"])
    return r["id"]


async def _uang(klien, h, dunia, ret, putusan):  # noqa: F811
    r = await proses_uang(klien, h, ret, putusan, refund_account_id=dunia["rekening"])
    assert r.status_code == 200, r.text
    return r.json()


async def _saldo(dunia):  # noqa: F811
    from services import store_credit_service as sc
    return await sc.balance(dunia["sari"]["id"], KSC)


# ═══ 1. Saldo pelanggan ══════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("dipakai", [0.0, 1.0, NILAI])
async def test_1_saldo_bertahap_dibalik_hanya_bila_semuanya_masih_ada(klien, kepala_admin, h_sales, db, dunia, dipakai):  # noqa: F811
    await db.store_credit_ledger.delete_many({"customer_id": dunia["sari"]["id"]})   # sisa kasus sebelumnya
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    for roll in so["roll"]:   # dua kali proses uang, dua baris saldo
        await _uang(klien, kepala_admin, dunia, ret, {roll: "store_credit"})
    assert await _saldo(dunia) == 2 * NILAI
    if dipakai:
        lain = await pesanan(db, dunia, bayar=0.0)
        r = await klien.post("/api/store-credit/redeem", headers=kepala_admin, json={
            "customer_id": dunia["sari"]["id"], "entity_id": KSC, "amount": dipakai,
            "allocations": [{"order_id": lain["id"], "amount": dipakai}]})
        assert r.status_code == 200, r.text
    belum = await akun(db)
    r = await balik(klien, kepala_admin, ret)
    if not dipakai:
        assert r.status_code == 200 and await _saldo(dunia) == 0, r.text
        return
    assert r.status_code in (400, 409) and "sudah dipakai" in r.text, (r.status_code, r.text[:300])
    assert await _saldo(dunia) == 2 * NILAI - dipakai and await akun(db) == belum
    d = await db.sales_returns.find_one({"id": ret})
    assert len(d["settlements"]) == 2 and "saga_lock" not in d


# ═══ 4. Dokumen pajak nota yang batal ════════════════════════════════════════════════════════════════════════════════
async def _pajak(klien, db, h, dunia, so):  # noqa: F811
    """Pembeli berdata pajak dan faktur pesanannya terbit: nota retur sesudah ini lahir dengan draf dokumen pajaknya."""
    await db.customers.update_one({"id": dunia["sari"]["id"]}, {"$set": {"npwp": "0012345678901000", "tax_profile": {"tax_address": "Jl. Kain 1, Bandung"}}})
    r = await klien.post(f"/api/sales-orders/{so['id']}/tax-invoice", headers={**h, "X-Entity-Id": KSC}, json={})
    assert r.status_code == 200, r.text


async def _dok(db, so, **q):
    return await db.tax_invoices.find({"order_id": so["id"], "doc_kind": "retur", **q}, {"_id": 0}).sort("created_at", 1).to_list(20)


async def _retur_lama(klien, db, h, dunia, so):  # noqa: F811
    """Retur gaya lama satu roll, diselesaikan utuh jadi saldo pelanggan."""
    roll, sr = so["roll"][0], uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/P2C/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"], "order_number": so["number"],
        "customer_id": dunia["sari"]["id"], "customer_name": "Toko Sari", "attachments": [{"id": "att_p2c", "name": "foto.jpg"}],
        "created_at": now_iso(), "goods_arrived_at": now_iso(), "roll_locations": {roll: {"stage": "received", "warehouse_id": dunia["gdj"]}},
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard", "condition": "ok",
                   "reason": "salah warna", "roll_ids": [roll], "roll_qtys": {roll: 40}, "inspection": {
                       "grade": "A", "roll_results": {roll: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}}]})
    r = await klien.post(f"/api/sales-returns/{sr}/settle", headers=h, json={"outcome": "store_credit", "decision_note": "uji"})
    assert r.status_code == 200, r.text
    return sr


async def _terbitkan(klien, h, f):
    return await klien.post(f"/api/tax-invoices/{f['id']}/issue", headers={**h, "X-Entity-Id": KSC}, json={})


@pytest.mark.parametrize("cara", ["per_roll", "utuh"])
async def test_4_draf_pajak_batal_bersama_notanya(klien, kepala_admin, h_sales, db, dunia, cara):  # noqa: F811
    from services import faktur_koreksi as fk
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    if cara == "utuh":
        ret = await _retur_lama(klien, db, kepala_admin, dunia, so)
    else:
        ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
        await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    r = await balik(klien, kepala_admin, ret)
    assert r.status_code == 200, r.text
    [f] = await _dok(db, so)
    assert f["status"] == "batal" and "sudah" not in f["discard_reason"] and "active_key" not in f, f
    assert (await fk.periksa())["salah"] == []
    if cara == "per_roll":   # diproses ulang: hanya nota yang berlaku yang punya draf, dan draf itu bisa terbit
        await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
        [baru] = await _dok(db, so, status="draf")
        assert (await _terbitkan(klien, kepala_admin, baru)).status_code == 200


async def test_4_draf_dokumen_batal_tidak_terbit(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    """Draf yang tertinggal (data lama): penerbitannya ditolak, job harian membuangnya."""
    from services import faktur_koreksi as fk, tax_invoice_service as tis
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    await db.credit_notes.update_one({"id": f["credit_note_id"]}, {"$set": {"status": "void"}})
    r = await _terbitkan(klien, kepala_admin, f)
    assert r.status_code == 409 and "sudah dibatalkan" in r.text, r.text
    assert len((await fk.periksa())["salah"]) == 1
    await tis.job_tax_draft_backfill()
    assert [x["status"] for x in await _dok(db, so)] == ["batal"] and (await fk.periksa())["salah"] == []
    sj = {"order_id": so["id"], "shipment_no": so["shipment_no"], "trigger": "surat_jalan"}
    assert await tis.sumber_batal(sj) == ""
    await db.shipments.update_one({"id": so["shipment_id"]}, {"$set": {"status": "cancelled"}})
    assert so["shipment_no"] in await tis.sumber_batal(sj)


async def test_4_dokumen_yang_sudah_terbit_ditandai_perlu_dibatalkan(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    assert (await _terbitkan(klien, kepala_admin, f)).status_code == 200
    assert (await balik(klien, kepala_admin, ret)).status_code == 200
    [f] = await _dok(db, so)
    assert f["status"] == "normal" and f["perlu_diganti"]["batal"].startswith("Nota kredit") and f["perlu_diganti"]["selisih_ppn"] == -f["ppn_amount"]
    r = await klien.post(f"/api/tax-invoices/{f['id']}/cancel", headers={**kepala_admin, "X-Entity-Id": KSC}, json={"reason": "nota retur dibatalkan"})
    assert r.status_code == 200, r.text
    [f] = await _dok(db, so)
    assert f["status"] == "batal" and "perlu_diganti" not in f


# ═══ 5. Ongkir pelanggan ═════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("kini", [60_000, 150_000, None])
async def test_5_ongkir_mengikuti_biaya_kiriman_terkini(klien, kepala_admin, h_sales, db, dunia, kini):  # noqa: F811
    """Dipotong 100.000, biayanya diubah (None = pelanggan tidak jadi menanggung), returnya dibalik lalu diproses lagi."""
    h, so = kepala_admin, await pesanan(db, dunia, bayar=1.0)
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]], complaint_code="salah_pesan")
    ret = r["id"]
    await setujui(klien, h, ret)
    m = await buat_kiriman(klien, h, dunia, so["kode"], asal="toko")
    assert (await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=h, json={})).status_code == 200

    async def biaya(n):
        x = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=h, json={"amount": n, "vat_amount": 0, "pay_account_code": ""})
        assert x.status_code == 200, x.text

    async def entri():
        return [(e["status"], e["amount"]) for e in (await db.sales_returns.find_one({"id": ret}))["ongkir_pelanggan"]]
    await biaya(100_000)
    putusan = {roll: "refund" for roll in so["roll"]}
    await _uang(klien, h, dunia, ret, putusan)
    assert await entri() == [("dipotong", 100_000)]
    await biaya(kini or 60_000)
    if kini is None:
        await db.sales_returns.update_one({"id": ret}, {"$set": {"ongkir_bearer": "kn"}})
    assert (await balik(klien, h, ret)).status_code == 200
    harap = kini or 0
    assert await entri() == ([("terbuka", harap)] if harap else [])
    assert (await db.return_manifests.find_one({"id": m["id"]}))["allocations"][0]["kelebihan"] == 0
    awal = await akun(db)
    await _uang(klien, h, dunia, ret, putusan)
    assert await entri() == ([("dipotong", harap)] if harap else [])
    assert round(awal["kas"] - (await akun(db))["kas"], 2) == 2 * NILAI - harap
