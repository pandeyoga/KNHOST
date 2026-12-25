"""G6-C putaran 4 — nilai retur dan harga pesanan pengganti membaca harga berlaku yang sama (`services/harga_berlaku.py`).

Barang yang sama tidak pernah menimbulkan tagihan: harga yang sudah dikoreksi, harga yang turun atau naik sesudah nilai
returnya terbit, pembulatan, harga termasuk PPN, dan pesanan tanpa PPN.
"""
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_g6c import pesanan
from pembantu_rqc import KSC, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, setujui, uid


pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    asal = await db.inventory_rolls.find_one({"id": d["rolls"]["RX"]["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**asal, "id": uid("roll"), "roll_no": uid("STOK"), "status": "available", "length": p,
                                           "length_initial": p, "length_remaining": p, "warehouse_id": d["gdj"]}
                                          for p in (40.0,) * 12 + (33.33,) * 4])
    from services.roll_service import rebuild_balance
    await rebuild_balance(d["produk"], d["gdj"], KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def koreksi(db, so_id: str, ke: float, jenis: str = "credit_note") -> None:
    """Koreksi harga yang notanya sudah terbit (hanya dokumennya; uangnya bukan urusan uji ini)."""
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    await db.doc_amendments.insert_one({
        "id": uid("amd"), "doc_type": "sales_order", "doc_id": so_id, "entity_id": KSC, "method": jenis, "status": "applied",
        "changes": [{"product_id": so["items"][0]["product_id"], "field": "price", "from": 50_000, "to": ke}], "created_at": now_iso()})


async def tukar(klien, h_sales, h, db, dunia, *, sebelum=None, panjang: float = 40.0) -> Dict[str, Any]:
    so = await pesanan(db, dunia, bayar=1, panjang=(panjang,))
    if sebelum:
        await sebelum(so["id"])
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
    await setujui(klien, h, r["id"])
    u = await proses_uang(klien, h, r["id"], {so["roll"][0]: "exchange"})
    assert u.status_code == 200, u.text
    return {"id": r["id"], "so": so["id"], "dikreditkan": u.json()["credit_note_amount"]}


async def ganti(klien, h, db, x) -> Dict[str, Any]:
    p = await klien.get(f"/api/sales-returns/{x['id']}/replacement", headers=h)
    r = await klien.post(f"/api/sales-returns/{x['id']}/replacement-order", headers=h, json={
        "items": [{"product_id": o["product_id"], "qty_yard": o["qty_yard"]} for o in p.json()["obligation"]]})
    assert r.status_code == 200, r.text
    return {**r.json()["summary"], "so": await db.sales_orders.find_one({"id": r.json()["order"]["id"]}, {"_id": 0})}


async def test_G6C4_harga_sudah_dikoreksi_pengganti_tidak_ditagih(klien, h_sales, kepala_admin, db, dunia):
    x = await tukar(klien, h_sales, kepala_admin, db, dunia, sebelum=lambda oid: koreksi(db, oid, 45_000))
    assert x["dikreditkan"] == 1_998_000
    g = await ganti(klien, kepala_admin, db, x)
    assert (g["replacement_total"], g["to_bill"], g["remaining_credit"]) == (x["dikreditkan"], 0, 0), g
    assert g["so"]["payment_status"] == "paid" and g["so"]["items"][0]["price"] == 45_000


async def test_G6C4_harga_berubah_sesudah_nilai_retur_terbit(klien, h_sales, kepala_admin, db, dunia):
    """Naik → tetap nilai yang dikreditkan; turun → harga sekarang, selisihnya tetap saldo pelanggan."""
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    await koreksi(db, x["so"], 60_000, "debit_note")
    g = await ganti(klien, kepala_admin, db, x)
    assert (g["so"]["items"][0]["price"], g["to_bill"], g["remaining_credit"]) == (50_000, 0, 0), g
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    await koreksi(db, x["so"], 40_000)
    g = await ganti(klien, kepala_admin, db, x)
    assert (g["so"]["items"][0]["price"], g["to_bill"], g["remaining_credit"]) == (40_000, 0, 444_000), g


async def test_G6C4_pembulatan_tidak_menimbulkan_tagihan(klien, h_sales, kepala_admin, db, dunia):
    x = await tukar(klien, h_sales, kepala_admin, db, dunia, sebelum=lambda oid: koreksi(db, oid, 47_123.45), panjang=33.33)
    g = await ganti(klien, kepala_admin, db, x)
    assert g["to_bill"] == 0 and 0 <= g["remaining_credit"] < 1 and g["so"]["payment_status"] == "paid", g


@pytest.mark.parametrize("ubah,nilai", [
    ({"ppn_mode": "included"}, 2_000_000),                                    # harga sudah termasuk PPN
    ({"tax_override": "non_ppn", "ppn_amount": 0, "ppn_rate": 0}, 2_000_000)])
async def test_G6C4_pajak_pengganti_sama_dengan_pesanan_asal(klien, h_sales, kepala_admin, db, dunia, ubah, nilai):
    from services import config_service
    x = await tukar(klien, h_sales, kepala_admin, db, dunia)
    so = await db.sales_orders.find_one({"id": x["so"]}, {"_id": 0})
    pr = await config_service.compute_order_pricing(so["items"], entity_id=KSC, tax_override=ubah.get("tax_override"),
                                                    ppn_mode_override=ubah.get("ppn_mode"))
    baru = {**{k: pr[k] for k in ("items", "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "ppn_amount", "grand_total", "tax_snapshot")}, **ubah}
    assert baru["grand_total"] == nilai
    await db.sales_orders.update_one({"id": x["so"]}, {"$set": baru})
    from services.return_service import nilai_retur
    ret = await db.sales_returns.find_one({"id": x["id"]}, {"_id": 0})
    await db.credit_notes.update_many({"return_id": x["id"]}, {"$set": {"status": "void"}})   # hitung nilainya dari pesanan yang sudah berubah
    n = await nilai_retur(ret)
    assert abs(n - nilai) <= 1, n
    from services import return_replacement_service as rr
    [obl] = await rr.obligation(ret)
    harga = await rr._harga_pengganti(ret, {**so, **baru}, {obl["product_id"]: obl})
    ulang = await config_service.compute_order_pricing([{**so["items"][0], "price": harga[obl["product_id"]]}], entity_id=KSC,
                                                       tax_override=ubah.get("tax_override"), snapshot=baru["tax_snapshot"])
    assert abs(ulang["grand_total"] - nilai) <= 1, (harga, ulang["grand_total"])
    g = await ganti(klien, kepala_admin, db, x)
    assert (g["so"]["ppn_mode"], g["so"]["ppn_rate"]) == (baru["ppn_mode"], baru["ppn_rate"]), g["so"]
    assert abs(g["replacement_total"] - nilai) <= 1, g


async def test_G6C4_perkiraan_nilai_di_daftar_memakai_harga_berlaku(klien, h_sales, kepala_admin, db, dunia):
    """Daftar Retur Jual, kartunya, cutloss, dan meja kerja: angka yang sama dengan nota yang akan terbit."""
    from services import return_compensation_service as comp
    from services import work_desk_service as meja
    so = await pesanan(db, dunia, bayar=1, panjang=(40.0,))
    await koreksi(db, so["id"], 45_000)
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
    d = await db.sales_returns.find_one({"id": r["id"]}, {"_id": 0})
    kartu = (await klien.get(f"/api/sales-returns/{r['id']}", headers=kepala_admin)).json()
    [baris] = await comp.sisipkan_perkiraan_nilai([dict(d)])
    assert baris["estimated_value"] == 1_800_000, baris
    assert (await meja.return_claim_values([d]))[r["id"]] == 1_800_000
    assert kartu["estimated_value"] == 1_800_000 and kartu["items"][0]["unit_price_est"] == 45_000, kartu


async def test_G6C4_retur_berpengganti_tidak_bisa_dibalik(klien, h_sales, kepala_admin, db, dunia):
    """Nota Tukar Barang habis memotong tagihan (tidak ada saldo yang "terpakai"): dulu returnya tetap bisa dibalik, sehingga
    toko memegang roll lama sekaligus dikirimi penggantinya."""
    from pembantu_rqc import balik
    so = await pesanan(db, dunia, bayar=0, panjang=(40.0,))
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
    await setujui(klien, kepala_admin, r["id"])
    assert (await proses_uang(klien, kepala_admin, r["id"], {so["roll"][0]: "exchange"})).status_code == 200
    g = await ganti(klien, kepala_admin, db, {"id": r["id"]})
    assert g["to_bill"] == 2_220_000, g                              # nilainya sudah mengurangi tagihan pesanan asal
    b = await balik(klien, kepala_admin, r["id"])
    assert b.status_code == 400 and g["so"]["number"] in b.json()["detail"], b.text
    c = await klien.post(f"/api/sales-orders/{g['so']['id']}/cancel", headers=kepala_admin, json={"reason": "salah pilih tukar"})
    assert c.status_code == 200, c.text
    assert (await balik(klien, kepala_admin, r["id"])).status_code == 200
