"""G6-B — satu "Permintaan perubahan" pesanan (keputusan pemilik #6, `docs/gelombang-besar/KEPUTUSAN.md`).

Barang, warna, jumlah, alamat, dan tanggal boleh diajukan selama barangnya belum disiapkan; yang mengubah nilai menunggu
persetujuan, yang tidak mengubah nilai langsung berlaku. Uji ini menjalankan tiap jenis perubahan pada empat keadaan pesanan
(belum dibayar, sesudah uang muka, sesudah faktur, uang muka + faktur) lewat API, lalu memeriksa:

  stok      Σ roll yang dipegang pesanan = `reserved_qty` barisnya; roll bebas + dipegang = roll mula-mula (tidak ada yang
            hilang atau dipesan dua kali); barang yang dihapus dilepas
  piutang   nilai pesanan = pratinjau yang disetujui; sisa tagihan = nilai − uang masuk; nilai yang diakui saat kirim = nilai
            pesanan; nota hanya dokumen selisih (tanpa baris bayar, tanpa tagihan tambahan, tanpa jurnal)

Pesanan lahir lewat `POST /api/sales-orders`, lalu verifikasi, setujui, konfirmasi; uang muka lewat `/api/ar-receipts`; faktur
lewat `issue_tax_invoice`; kirim lewat `dispatch_task` (pemindahan roll fisik saat kirim ditiru). Pelanggan, barang, gudang,
dan roll = FIXTURE. PT `ent_ksc` PKP 11 % (DPP nilai lain 11/12 → PPN efektif 11 %).
"""
from __future__ import annotations

import datetime as dt
import itertools
import uuid
from typing import Any, Dict, List, Optional

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
_n = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_g6b_{uuid.uuid4().hex[:8]}"


def besok(hari: int = 5) -> str:
    from services.book_date import tanggal_buku
    return (dt.date.fromisoformat(tanggal_buku()) + dt.timedelta(days=hari)).isoformat()


@pytest.fixture(scope="module")
async def dunia(klien, db, kepala_admin, akun, sesi):
    from tests_mem.pembantu_plg import pelanggan
    sales, sales2, manajer, fin, asm, gudang = [await akun(p) for p in
                                                ("sales", "sales", "manager", "finance", "sales_admin", "warehouse")]
    wid = uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji G6B", "entity_id": KSC, "city": "Bandung",
                                    "is_active": True, "created_at": now_iso()})
    cus = await pelanggan(db, nama="Toko G6B", ent=KSC, sales_id=sales["id"], npwp="82.613.905.4-441.000")
    await db.customers.update_one({"id": cus["id"]}, {"$push": {"addresses": {
        "id": "adr_g6b_2", "label": "Gudang Cimahi", "recipient_name": "Pak Dadang", "phone": "6281200000009",
        "address": "Jl. Cimahi No. 9", "city": "Cimahi"}}})
    rek = uid("rek")
    await db.bank_accounts.insert_one({"id": rek, "name": "BCA KSC G6B", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    return {"wid": wid, "cus": cus["id"], "adr": cus["addresses"][0]["id"], "adr2": "adr_g6b_2", "rek": rek,
            "adm": kepala_admin, "sales": sales, "h_sales": await sesi(sales), "h_sales2": await sesi(sales2),
            "h_man": await sesi(manajer), "man": manajer, "h_fin": await sesi(fin), "h_asm": await sesi(asm),
            "h_gdg": await sesi(gudang)}


async def barang(db, dunia, nama: str, harga: float, *, induk: str = "", warna: str = "", rol=(50, 50, 50, 50)) -> str:
    pid = uid("prd")
    await db.products.insert_one({
        "id": pid, "sku": pid.upper()[-12:], "name": nama, "price": harga, "base_unit": "meter", "status": "active",
        "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "is_active": True, "template_id": induk,
        "color": warna})
    lot = f"L-{next(_n)}"   # satu lot per barang: persetujuan lot campur bukan bahan uji ini
    for m in rol:
        i = next(_n)
        await db.inventory_rolls.insert_one({
            "id": uid("roll"), "roll_no": f"R-G6B-{i}", "product_id": pid, "owner_entity_id": KSC,
            "warehouse_id": dunia["wid"], "status": "available", "active_movement": None, "length_remaining": float(m),
            "length": float(m), "unit": "meter", "lot": lot, "unit_cost": 4000, "created_at": now_iso()})
    return pid


@pytest.fixture
async def kain(db, dunia) -> Dict[str, str]:
    """Empat barang baru per uji: merah & biru satu induk berharga sama, hijau satu induk lebih mahal, linen barang lain."""
    induk = uid("tpl")
    return {"merah": await barang(db, dunia, "Katun Merah", 10000, induk=induk, warna="Merah"),
            "biru": await barang(db, dunia, "Katun Biru", 10000, induk=induk, warna="Biru"),
            "hijau": await barang(db, dunia, "Katun Hijau", 12000, induk=induk, warna="Hijau"),
            "linen": await barang(db, dunia, "Linen Polos", 15000)}


async def so_kini(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def pesan(klien, db, d, kain, *, dp: float = 0, faktur: bool = False, konfirmasi: bool = True,
                items: Optional[List[Dict[str, Any]]] = None, termin: str = "NET30", **kw) -> dict:
    """100 m merah × 10.000 + 50 m linen × 15.000 = 1.750.000 + PPN 11 % 192.500 = 1.942.500."""
    body = {"customer_id": d["cus"], "shipping_address_id": d["adr"], "entity_id": KSC, "payment_term_code": termin,
            "items": items or [{"product_id": kain["merah"], "quantity": 100, "unit": "meter"},
                               {"product_id": kain["linen"], "quantity": 50, "unit": "meter"}], **kw}
    r = await klien.post("/api/sales-orders", headers=d["h_sales"], json=body)
    assert r.status_code == 200, r.text
    so = r.json()
    if konfirmasi:
        for langkah, isi in (("review-release", {"note": "uji", "hold": True}), ("approve", None), ("review-release", {})):
            r = await klien.post(f"/api/sales-orders/{so['id']}/{langkah}", headers=d["adm"], **({"json": isi} if isi is not None else {}))
            assert r.status_code == 200, (langkah, r.text)
    if dp:
        r = await klien.post("/api/ar-receipts", headers=d["adm"], json={
            "customer_id": d["cus"], "amount": dp, "method": "transfer", "entity_id": KSC, "account_id": d["rek"],
            "reference_no": f"TRF-G6B-{next(_n)}", "allocations": [{"order_id": so["id"], "amount": dp}]})
        assert r.status_code == 200, r.text
    if faktur:
        from services.tax_invoice_service import issue_tax_invoice
        await issue_tax_invoice(so["id"], None, None, None, "Uji")
    return await so_kini(db, so["id"])


async def dipegang(db, oid: str, pid: str) -> float:
    from services.so_override_service import _held, _qty
    return _qty(await _held(oid, pid))


async def stok_seimbang(db, so: dict, kain: Dict[str, str], semula: float = 200.0) -> None:
    baris = {i["product_id"]: i for i in so["items"]}
    for nama, pid in kain.items():
        pegang = await dipegang(db, so["id"], pid)
        it = baris.get(pid)
        assert pegang == pytest.approx(float((it or {}).get("reserved_qty") or 0)), (nama, pegang, it)
        if it:
            assert it["reserved_qty"] + it.get("backorder_qty", 0) == pytest.approx(it["base_quantity"]), (nama, it)
        rolls = [r async for r in db.inventory_rolls.find({"product_id": pid}, {"_id": 0})]
        assert sum(r["length_remaining"] for r in rolls) == pytest.approx(semula), nama
    dialok = {}
    for a in so.get("allocations") or []:
        dialok[a["product_id"]] = dialok.get(a["product_id"], 0) + float(a["quantity"])
    assert {p: round(q, 2) for p, q in dialok.items() if q} == {
        p: round(i["reserved_qty"], 2) for p, i in baris.items() if i.get("reserved_qty")}
    if so["status"] == "confirmed":   # tugas gudang ikut alokasi
        tugas = {}
        async for t in db.wms_tasks.find({"order_id": so["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}):
            tugas[t["product_id"]] = tugas.get(t["product_id"], 0) + t["quantity"]
        assert {p: round(q, 2) for p, q in tugas.items()} == {
            p: round(i["reserved_qty"], 2) for p, i in baris.items() if i.get("reserved_qty")}


async def piutang_seimbang(db, so: dict, dp: float) -> None:
    from services import gl_service as gl
    from services.customer_service import _order_grand_total, _order_paid
    assert not so.get("extra_billing_lines"), "nilai baru ada di pesanan, bukan tagihan tambahan"
    assert _order_grand_total(so) == pytest.approx(so["grand_total"])
    assert _order_paid(so) == pytest.approx(dp) and all(p.get("receipt_id") for p in so.get("payments") or [])
    eff = await gl.order_effective_totals(so)
    assert eff["grand"] == pytest.approx(so["grand_total"]) and eff["ppn"] == pytest.approx(so["ppn_amount"])
    assert so["grand_total"] == pytest.approx(so["net_subtotal"] + so["ppn_amount"])
    sisa = round(so["grand_total"] - dp, 2)
    assert so["payment_status"] == ("paid" if sisa <= 0.5 else "partial" if dp else "pending"), (so["payment_status"], sisa)


async def pratinjau(klien, h, oid: str, body: dict):
    return await klien.post(f"/api/sales-orders/{oid}/change-preview", headers=h, json=body)


async def ajukan(klien, h, oid: str, body: dict):
    return await klien.post(f"/api/sales-orders/{oid}/changes", headers=h, json=body)


async def putus(klien, h, amd_id: str, aksi: str = "approve", note: str = "uji"):
    return await klien.post(f"/api/amendments/{amd_id}/decision", headers=h, json={"action": aksi, "note": note})


JENIS = {
    "jumlah_naik": lambda k: {"lines": [{"product_id": k["merah"], "quantity": 150}]},
    "jumlah_turun": lambda k: {"lines": [{"product_id": k["merah"], "quantity": 50}]},
    "tambah_barang": lambda k: {"add_items": [{"product_id": k["biru"], "quantity": 50}]},
    "hapus_barang": lambda k: {"lines": [{"product_id": k["linen"], "remove": True}]},
    "ganti_barang": lambda k: {"lines": [{"product_id": k["merah"], "replace_with": k["linen2"]}]},
    "ganti_warna": lambda k: {"lines": [{"product_id": k["merah"], "replace_with": k["hijau"]}]},
    "harga": lambda k: {"lines": [{"product_id": k["merah"], "price": 9000}]},
    "diskon": lambda k: {"lines": [{"product_id": k["merah"], "discount_percent": 10}]},
}
#: selisih nilai TANPA PPN tiap jenis (hitung tangan)
SELISIH = {"jumlah_naik": 500_000, "jumlah_turun": -500_000, "tambah_barang": 500_000, "hapus_barang": -750_000,
           "ganti_barang": 1_000_000, "ganti_warna": 200_000, "harga": -100_000, "diskon": -100_000}
KEADAAN = {"belum_bayar": (0, False), "sesudah_dp": (500_000, False), "sesudah_faktur": (0, True),
           "dp_dan_faktur": (500_000, True)}


@pytest.fixture
async def diskon_menyala():
    from services import config_resolver as resolver
    await resolver.set_value("sales.allow_item_discount", True, scope_type="entity", scope_id=KSC, reason="uji G6-B", actor="uji")
    yield
    await resolver.clear_layer("sales.allow_item_discount", scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan")


@pytest.mark.parametrize("keadaan", list(KEADAAN))
@pytest.mark.parametrize("jenis", list(JENIS))
async def test_G6B_bernilai_menunggu_lalu_berlaku(klien, db, dunia, kain, diskon_menyala, jenis, keadaan):
    dp, faktur = KEADAAN[keadaan]
    kain["linen2"] = await barang(db, dunia, "Linen Garis", 20000)
    so = await pesan(klien, db, dunia, kain, dp=dp, faktur=faktur)
    assert so["grand_total"] == 1_942_500 and so["status"] == "confirmed"
    body = JENIS[jenis](kain)
    r = await pratinjau(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 200, r.text
    pv = r.json()
    delta = round(SELISIH[jenis] * 1.11, 2)
    assert pv["changes_value"] is True and pv["requires_approval"] is True
    assert pv["impact"]["delta"] == pytest.approx(delta), pv["impact"]
    assert pv["approvers"], "layar menyebut siapa yang menyetujui"
    if faktur:
        assert pv["invoice"]["number"] and pv["invoice"]["note_kind"] == ("debit_note" if delta > 0 else "credit_note")
        assert pv["invoice"]["note_amount"] == pytest.approx(abs(delta))
    else:
        assert pv["invoice"] is None
    assert pv["payment"]["paid"] == dp and pv["payment"]["due_after"] == pytest.approx(so["grand_total"] + delta - dp)

    r = await ajukan(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 200, r.text
    amd = r.json()
    assert amd["status"] == "pending_approval" and amd["changes"], amd
    tetap = await so_kini(db, so["id"])
    assert (tetap["grand_total"], tetap["items"]) == (so["grand_total"], so["items"]), "belum disetujui = belum berubah"
    await stok_seimbang(db, tetap, kain)

    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "applied"
    baru = await so_kini(db, so["id"])
    assert baru["grand_total"] == pytest.approx(pv["after"]["grand_total"]) == pytest.approx(so["grand_total"] + delta)
    await stok_seimbang(db, baru, kain)
    await piutang_seimbang(db, baru, dp)
    assert baru["last_amendment_id"] == amd["id"] and "saga_lock" not in baru
    nota = [n async for n in db.credit_notes.find({"order_id": so["id"]}, {"_id": 0})]
    if not faktur:
        assert nota == []
    else:
        assert len(nota) == 1
        n = nota[0]
        assert (n["kind"], n["source"], n["status"]) == (
            "debit_note" if delta > 0 else "credit_note", "perubahan_pesanan", "posted"), n
        assert n["gross_amount"] == pytest.approx(abs(delta)) and n["amendment_id"] == amd["id"]
        assert n["net_amount"] == pytest.approx(abs(SELISIH[jenis])) and n["gl_status"] == "not_required"
        r = await klien.get(f"/api/amendments/doc/sales_order/{so['id']}", headers=dunia["h_sales"])
        assert [x["id"] for x in r.json()["notes"]] == [n["id"]]


NILAI_TETAP = {
    "alamat": lambda k, d: {"header": {"shipping_address_id": d["adr2"]}},
    "tanggal": lambda k, d: {"header": {"delivery_date": besok()}},
    "cara_kirim": lambda k, d: {"header": {"fulfillment_method": "ambil", "pickup_date": besok()}},
    "ganti_warna_seharga": lambda k, d: {"lines": [{"product_id": k["merah"], "replace_with": k["biru"]}]},
}


@pytest.mark.parametrize("keadaan", list(KEADAAN))
@pytest.mark.parametrize("jenis", list(NILAI_TETAP))
async def test_G6B_tanpa_nilai_langsung_berlaku(klien, db, dunia, kain, jenis, keadaan):
    dp, faktur = KEADAAN[keadaan]
    so = await pesan(klien, db, dunia, kain, dp=dp, faktur=faktur)
    body = NILAI_TETAP[jenis](kain, dunia)
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()
    assert pv["changes_value"] is False and pv["requires_approval"] is False and pv["impact"]["delta"] == 0, pv
    r = await ajukan(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "auto_applied" and r.json()["number"]
    baru = await so_kini(db, so["id"])
    assert baru["grand_total"] == so["grand_total"]
    await stok_seimbang(db, baru, kain)
    await piutang_seimbang(db, baru, dp)
    assert not await db.credit_notes.find_one({"order_id": so["id"]})
    if jenis == "alamat":
        assert baru["shipping_address"]["label"] == "Gudang Cimahi" and baru["shipping_city"] == "Cimahi"
    elif jenis == "ganti_warna_seharga":
        assert {i["product_id"] for i in baru["items"]} == {kain["biru"], kain["linen"]}
        b = next(i for i in baru["items"] if i["product_id"] == kain["biru"])
        assert (b["quantity"], b["price"], b["reserved_qty"]) == (100, 10000, 100)


async def test_G6B_kirim_sesudah_perubahan_membuku_nilai_baru(klien, db, dunia, kain, monkeypatch):
    """Uang muka 500.000 + faktur → jumlah 100 → 150 m disetujui → dikirim penuh: pendapatan, piutang, dan jadwal tagihan =
    nilai pesanan baru; nota debit tidak menambah tagihan kedua kali."""
    from services import gl_service, shipment_service as shs
    from services import payment_plan_service as plans
    so = await pesan(klien, db, dunia, kain, dp=500_000, faktur=True, termin="NET30")
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["jumlah_naik"](kain))).json()
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200

    async def _roll_keluar(order_id, product_id, warehouse_id, jumlah, roll_ids=None, shipment_id=""):
        return {"shipped": float(jumlah), "rolls": [{"roll_id": uid("r"), "length": float(jumlah), "unit_cost": 4000,
                                                     "extended_cost": float(jumlah) * 4000}]}
    monkeypatch.setattr(shs, "ship_order_rolls", _roll_keluar)
    async for t in db.wms_tasks.find({"order_id": so["id"], "status": {"$ne": "cancelled"}}, {"_id": 0}):
        await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"status": "packing", "picked_qty": t["quantity"]}})
        t = await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0})
        _t, shp = await shs.dispatch_task(t, t["quantity"], "Gudang Uji")
        assert shp["gl_status"] == "posted", shp
    o = await so_kini(db, so["id"])
    assert o["status"] == "shipped" and o["grand_total"] == 2_497_500   # (150 × 10.000 + 50 × 15.000) × 1,11
    diakui = await gl_service.order_revenue_recognized(so["id"])
    assert diakui["revenue"] == pytest.approx(2_250_000)
    piutang = 0.0
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "$or": [
            {"ref.order_id": so["id"]}, {"source_id": so["id"]}]}, {"_id": 0, "lines": 1}):
        piutang += sum(float(x.get("debit") or 0) - float(x.get("credit") or 0) for x in je["lines"]
                       if x.get("account_code") == "1-1200")
    assert round(piutang, 2) == 1_997_500   # 2.497.500 − uang muka 500.000
    plan = await plans.get_active("sales_order", so["id"])
    assert sum(x["amount"] for x in plan["lines"]) == pytest.approx(2_497_500)


async def test_G6B_termin_dp_jadwal_ikut_nilai_baru(klien, db, dunia, kain):
    """Uang muka 50 % sudah dibayar lalu pesanan naik: baris uang muka = 50 % nilai baru (sisanya kurang bayar), bukan
    angka lama."""
    from services import payment_plan_service as plans
    so = await pesan(klien, db, dunia, kain, konfirmasi=False, termin="DP50")
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=dunia["adm"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    r = await klien.post("/api/ar-receipts", headers=dunia["adm"], json={
        "customer_id": dunia["cus"], "amount": 971_250, "method": "transfer", "entity_id": KSC, "account_id": dunia["rek"],
        "reference_no": f"TRF-G6B-{next(_n)}", "allocations": [{"order_id": so["id"], "amount": 971_250}]})
    assert r.status_code == 200, r.text
    so = await so_kini(db, so["id"])
    assert so["status"] == "confirmed", so["status"]
    for ke, dp_baru in ((150, 1_248_750), (50, 693_750)):   # 50 % × 2.497.500 · 50 % × 1.387.500
        amd = (await ajukan(klien, dunia["h_sales"], so["id"],
                            {"lines": [{"product_id": kain["merah"], "quantity": ke}]})).json()
        r = await putus(klien, dunia["h_man"], amd["id"])
        assert r.status_code == 200, r.text
        plan = await plans.get_active("sales_order", so["id"])
        dp = [x for x in plan["lines"] if x["kind"] == "dp"]
        assert len(dp) == 1 and dp[0]["amount"] == pytest.approx(dp_baru), (ke, dp)


async def test_G6B_sudah_disiapkan_ditolak_dengan_saran(klien, db, dunia, kain):
    """PP-27 — yang ditolak hanya barang yang sudah diambil (50 dari 100 merah) dan kepala kirimannya; dulu seluruh pesanan."""
    so = await pesan(klien, db, dunia, kain)
    await db.wms_tasks.update_one({"order_id": so["id"], "product_id": kain["merah"]},
                                  {"$set": {"status": "picking", "picked_qty": 50}})
    r = await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=dunia["h_sales"])
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["blocked"] is None and k["mode"] == "semua" and k["prepared"] is True
    assert {i["product_id"]: i["disiapkan"] for i in k["order"]["items"]} == {kain["merah"]: 50, kain["linen"]: 0}
    for body, kata in ((({"lines": [{"product_id": kain["merah"], "quantity": 40}]}), "retur"), ({"lines": [{"product_id": kain["merah"], "remove": True}]}, "retur"),
                       (JENIS["ganti_warna"](kain), "retur"), (NILAI_TETAP["alamat"](kain, dunia), "logistik"), (NILAI_TETAP["tanggal"](kain, dunia), "logistik")):
        for r in (await pratinjau(klien, dunia["h_sales"], so["id"], body), await ajukan(klien, dunia["h_sales"], so["id"], body)):
            assert r.status_code == 409, r.text
            d = r.json()["detail"]
            assert ("sudah disiapkan" if kata == "retur" else "sudah mulai menyiapkan") in d["message"] and kata in d["message"].lower(), d["message"]
    assert (await so_kini(db, so["id"]))["items"] == so["items"]
    assert await db.doc_amendments.count_documents({"doc_id": so["id"]}) == 0


async def test_G6B_disiapkan_sesudah_diajukan_ditutup_dengan_alasan(klien, db, dunia, kain):
    """Barang yang diminta dihapus keburu diambil gudang → persetujuan ditolak, dan usulan yang tidak mungkin berlaku lagi ditutup beserta
    sebabnya (butir 11 tinjauan; dulu dibiarkan menunggu selamanya). PP-27 — pindaiannya sendiri kini ditahan selama menunggu
    (`test_barang_yang_diminta_dikurangi_tidak_diambil_dan_permintaannya_tidak_mati`); di sini tugasnya diubah langsung."""
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "remove": True}]})).json()
    await db.wms_tasks.update_one({"order_id": so["id"], "product_id": kain["merah"]},
                                  {"$set": {"status": "picking", "picked_qty": 50}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "sudah disiapkan" in r.text, r.text
    kini = await db.doc_amendments.find_one({"id": amd["id"]})
    assert kini["status"] == "rejected" and "sudah disiapkan" in str(kini), kini
    assert (await so_kini(db, so["id"]))["items"] == so["items"]
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and (await so_kini(db, so["id"]))["items"] == so["items"], r.text


async def test_G6B_pesanan_berubah_sejak_diajukan(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["jumlah_naik"](kain))).json()
    r = await ajukan(klien, dunia["h_sales"], so["id"], JENIS["hapus_barang"](kain))
    assert r.status_code == 409 and amd["number"] in r.text, "satu permintaan bernilai yang menunggu per pesanan"
    r = await ajukan(klien, dunia["h_sales"], so["id"], NILAI_TETAP["ganti_warna_seharga"](kain, dunia))
    assert r.status_code == 200, r.text   # tanpa nilai: langsung berlaku walau ada yang menunggu
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "sudah berubah" in r.text, r.text
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"


async def test_G6B_siapa_boleh(klien, db, dunia, kain, akun, sesi, peran_tanpa_acuan):
    so = await pesan(klien, db, dunia, kain)
    body = JENIS["jumlah_naik"](kain)
    for h in (dunia["h_sales2"], dunia["h_gdg"]):   # bukan pesanannya; tanpa izin mengajukan
        for r in (await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=h),
                  await pratinjau(klien, h, so["id"], body), await ajukan(klien, h, so["id"], body)):
            assert r.status_code in (403, 404), r.text
    # termin & cara bayar bukan wewenang sales; Admin Sales boleh
    termin = {"header": {"payment_term_code": "CBD"}}
    assert (await ajukan(klien, dunia["h_sales"], so["id"], termin)).status_code == 403
    r = await ajukan(klien, dunia["h_asm"], so["id"], termin)
    assert r.status_code == 200, r.text
    # penyetuju: sales & Admin Sales tidak bisa memutus, pengusul tidak memutus usulannya sendiri
    amd = (await ajukan(klien, dunia["h_man"], so["id"], body)).json()
    for h in (dunia["h_sales"], dunia["h_asm"]):
        assert (await putus(klien, h, amd["id"])).status_code == 403
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 403
    assert (await putus(klien, dunia["adm"], amd["id"])).status_code == 200
    # peran khusus: hanya `order.override`, tanpa `finance_amendment`
    rid = await peran_tanpa_acuan({"order": ["view", "override"], "nominal": ["harga_jual"], "finance_amendment": []})
    h = await sesi(await akun(rid))
    r = await ajukan(klien, h, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100}]})
    assert r.status_code == 200, r.text
    # tanpa izin melihat harga: jumlah boleh, harga tidak
    rid = await peran_tanpa_acuan({"order": ["view", "override"]})
    h = await sesi(await akun(rid))
    r = await pratinjau(klien, h, so["id"], JENIS["harga"](kain))
    assert r.status_code == 403 and "Visibilitas Nominal" in r.text


async def test_G6B_hanya_harga_diputus_pemegang_izin_harga(klien, db, dunia, kain, akun, sesi, peran_tanpa_acuan):
    """Harga saja → izin harga cukup. Harga bersama jumlah → pemutusnya wajib memegang izin koreksi DAN izin harga."""
    semua = {"order": ["view"], "nominal": ["harga_jual"]}
    h_harga, h_koreksi = [await sesi(await akun(await peran_tanpa_acuan(izin))) for izin in (
        {**semua, "order": [*semua["order"], "approve_price_edit"], "finance_amendment": ["propose"]},
        {**semua, "finance_amendment": ["propose", "approve"]})]
    so = await pesan(klien, db, dunia, kain)
    r = await pratinjau(klien, dunia["h_sales"], so["id"], JENIS["harga"](kain))
    assert r.json()["approval_permission"] == "order.approve_price_edit"
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["harga"](kain))).json()
    assert (await putus(klien, h_koreksi, amd["id"])).status_code == 403
    r = await putus(klien, h_harga, amd["id"])
    assert r.status_code == 200, r.text
    campur = {"lines": [{"product_id": kain["merah"], "price": 8500, "quantity": 150}]}
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], campur)).json()
    for h in (h_harga, h_koreksi):
        r = await putus(klien, h, amd["id"])
        assert r.status_code == 403, r.text
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200


async def test_G6B_isian_salah_tidak_mengubah_apa_pun(klien, db, dunia, kain):
    """Pemeriksaan pendahuluan: semua barang diperiksa SEBELUM stok disentuh; satu saja salah = tidak ada yang berubah."""
    nol = await barang(db, dunia, "Kain tanpa harga", 0)
    mati = await barang(db, dunia, "Kain nonaktif", 9000)
    await db.products.update_one({"id": mati}, {"$set": {"status": "inactive"}})
    so = await pesan(klien, db, dunia, kain)
    turun = {"product_id": kain["merah"], "quantity": 50}
    for body, kata in (
            ({"lines": [turun], "add_items": [{"product_id": nol, "quantity": 5}]}, "harga"),
            ({"lines": [turun], "add_items": [{"product_id": mati, "quantity": 5}]}, "nonaktif"),
            ({"lines": [turun], "add_items": [{"product_id": kain["linen"], "quantity": 5}]}, "sudah ada"),
            ({"lines": [turun, {"product_id": kain["linen"], "quantity": 0}]}, "lebih dari nol"),
            ({"lines": [{"product_id": kain["merah"], "remove": True}, {"product_id": kain["linen"], "remove": True}]}, "batal"),
            ({"lines": [{"product_id": kain["merah"], "price": 0}]}, "harga"),
            ({"lines": [{"product_id": "prd_tidak_ada", "quantity": 5}]}, "tidak ada"),
            ({"header": {"delivery_date": "2020-01-01"}}, "masa lalu"),
            ({"header": {"shipping_address_id": "adr_orang_lain"}}, "alamat"),
            ({"lines": [{"product_id": kain["merah"], "quantity": 100}], "header": {}}, "belum ada")):
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert r.status_code in (400, 409, 422) and kata in r.text.lower(), (kata, r.status_code, r.text)
    akhir = await so_kini(db, so["id"])
    assert (akhir["items"], akhir["allocations"], akhir["status"]) == (so["items"], so["allocations"], so["status"])
    assert "saga_lock" not in akhir and await db.doc_amendments.count_documents({"doc_id": so["id"]}) == 0
    await stok_seimbang(db, akhir, kain)


async def test_G6B_nota_gagal_pesanan_tidak_berubah(klien, db, dunia, kain, monkeypatch):
    """Nota otomatis tidak bisa terbit (mis. periode terkunci) → pesanan, stok, dan usulan kembali seperti semula."""
    from services import credit_note_service as cns
    so = await pesan(klien, db, dunia, kain, faktur=True)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["jumlah_turun"](kain))).json()

    async def _gagal(**_kw):
        raise cns.CreditNoteError("Periode buku sudah ditutup.")
    with monkeypatch.context() as m:
        m.setattr(cns, "issue", _gagal)
        r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409, r.text
    o = await so_kini(db, so["id"])
    assert o["grand_total"] == so["grand_total"] and "saga_lock" not in o
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    r = await putus(klien, dunia["h_man"], amd["id"])   # diulang sesudah sebabnya hilang
    assert r.status_code == 200, r.text
    await stok_seimbang(db, await so_kini(db, so["id"]), kain)


async def test_G6B_stok_gagal_di_tengah_semuanya_kembali(klien, db, dunia, kain, monkeypatch):
    """Nota sudah terbit dan sebagian stok sudah dilepas, lalu pencadangan gagal → stok, pesanan, dan usulan kembali seperti
    semula, notanya batal. Diulang sesudah sebabnya hilang → berlaku dengan satu nota."""
    from services import so_override_service as mesin
    so = await pesan(klien, db, dunia, kain, faktur=True)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {
        "lines": [{"product_id": kain["merah"], "quantity": 50}],
        "add_items": [{"product_id": kain["hijau"], "quantity": 50}]})).json()
    asli = mesin._reserve

    async def _gagal(ctx, order, pid, qty):
        if pid == kain["hijau"]:
            raise mesin.OverrideError("Gudang sedang sibuk.")
        return await asli(ctx, order, pid, qty)
    with monkeypatch.context() as m:
        m.setattr(mesin, "_reserve", _gagal)
        r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 400 and "sibuk" in r.text, r.text
    o = await so_kini(db, so["id"])
    assert o["grand_total"] == so["grand_total"] and "saga_lock" not in o
    await stok_seimbang(db, o, kain)
    assert [n["status"] async for n in db.credit_notes.find({"order_id": so["id"]})] == ["void"]
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    await stok_seimbang(db, await so_kini(db, so["id"]), kain)
    assert await db.credit_notes.count_documents({"order_id": so["id"], "status": {"$ne": "void"}}) == 1


async def test_G6B_sesudah_disiapkan_harga_lewat_nota(klien, db, dunia, kain):
    """Barang sudah disiapkan: koreksi harga tetap lewat pintu yang sama, memakai nota yang sudah ada."""
    so = await pesan(klien, db, dunia, kain, faktur=True)
    await db.wms_tasks.update_many({"order_id": so["id"]}, {"$set": {"status": "picking", "picked_qty": 50}})
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], JENIS["harga"](kain))).json()
    assert pv["impact"]["delta"] == -111_000 and pv["invoice"]["note_kind"] == "credit_note", pv
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["harga"](kain))).json()
    assert amd["method"] == "credit_note" and amd["status"] == "pending_approval", amd
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    assert (await so_kini(db, so["id"]))["grand_total"] == so["grand_total"], "koreksi sesudah disiapkan = nota"


async def test_G6B_bukti_diunggah(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {**JENIS["jumlah_naik"](kain), "note": "WA toko"})).json()
    jalur = f"/api/amendments/{amd['id']}/attachments"
    r = await klien.post(jalur, headers=dunia["h_sales"], files={"file": ("chat.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    att = r.json()["attachments"][0]
    assert att["filename"] == "chat.png" and "path" not in att
    r = await klien.get(f"{jalur}/{att['id']}", headers=dunia["h_man"])
    assert r.status_code == 200 and r.content == PNG
    assert (await klien.get(f"{jalur}/{att['id']}", headers=dunia["h_sales2"])).status_code in (403, 404)
    r = await klien.post(jalur, headers=dunia["h_sales"], files={"file": ("jahat.html", b"<script>", "text/html")})
    assert r.status_code == 400, r.text
    assert (await klien.post(jalur, headers=dunia["h_sales2"], files={"file": ("a.png", PNG, "image/png")})).status_code in (403, 404)
    assert (await putus(klien, dunia["h_man"], amd["id"], "reject")).status_code == 200
    r = await klien.post(jalur, headers=dunia["h_sales"], files={"file": ("b.png", PNG, "image/png")})
    assert r.status_code == 409, r.text


async def test_G6B_perpindahan_status_tercatat(klien, db, dunia, kain):
    """Putusan, penerapan, dan nota otomatis meninggalkan kejadian di riwayat status dokumen (pintu G2-B)."""
    so = await pesan(klien, db, dunia, kain, faktur=True)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], JENIS["jumlah_naik"](kain))).json()
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    nota = await db.credit_notes.find_one({"order_id": so["id"]})

    async def jejak(doc_id):
        return [(e["status_dari"], e["status_ke"]) async for e in db.doc_events.find({"doc_id": doc_id, "event": "status"})]
    assert {("pending_approval", "approved"), ("approved", "applied")} <= set(await jejak(amd["id"]))
    assert ("issued", "posted") in await jejak(nota["id"])


async def test_G6B_pintu_lama_ikut_aturan_baru(klien, db, dunia, kain):
    """Pemegang `order.override` (dulu lewat `/override`, ditutup PP-02): perubahan bernilai jadi permintaan menunggu, bukan langsung
    berlaku; catatan langsung berlaku."""
    so = await pesan(klien, db, dunia, kain)
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=dunia["h_asm"], json={
        "lines": [{"product_id": kain["merah"], "quantity": 150}], "note": "toko tambah jumlah"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending_approval"
    assert (await so_kini(db, so["id"]))["grand_total"] == so["grand_total"]
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=dunia["h_asm"], json={
        "header": {"notes": "Kirim pagi"}, "note": "catatan kirim"})
    assert r.status_code == 200 and (await so_kini(db, so["id"]))["notes"] == "Kirim pagi", r.text


async def test_G6B_pengaturan_nilai_kecil_boleh_langsung(klien, db, dunia, kain):
    """Kunci `amendment.perubahan_nilai_wajib_setuju` dimatikan → kembali ke batas rupiah/persen yang sudah ada."""
    from services import config_resolver as resolver
    kunci, batas = "amendment.perubahan_nilai_wajib_setuju", "amendment.approval_threshold_pct"
    so = await pesan(klien, db, dunia, kain)
    kecil = {"lines": [{"product_id": kain["merah"], "quantity": 150}]}   # naik 28 %; roll utuh (basis data tiruan)
    assert (await pratinjau(klien, dunia["h_sales"], so["id"], kecil)).json()["requires_approval"] is True

    async def atur(k, nilai):
        await resolver.set_value(k, nilai, scope_type="global", scope_id="", reason="uji G6-B", actor="uji")
    try:
        await atur(batas, 50)
        assert (await pratinjau(klien, dunia["h_sales"], so["id"], kecil)).json()["requires_approval"] is True
        await atur(kunci, False)
        r = await ajukan(klien, dunia["h_sales"], so["id"], kecil)
        assert r.status_code == 200 and r.json()["status"] == "auto_applied", r.text
        besar = {"lines": [{"product_id": kain["merah"], "quantity": 400}]}
        assert (await pratinjau(klien, dunia["h_sales"], so["id"], besar)).json()["requires_approval"] is True
    finally:
        await atur(kunci, True)
        await atur(batas, 5.0)
    await stok_seimbang(db, await so_kini(db, so["id"]), kain)


# ── dua orang mengubah pesanan yang sama ────────────────────────────────────────────────────────────────────────────
PESAN_BERUBAH = "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi."


async def konteks(klien, h, oid: str) -> dict:
    r = await klien.get(f"/api/sales-orders/{oid}/change-context", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G6B_isi_berbeda_dari_yang_dilihat_ditolak(klien, db, dunia, kain):
    """Dua orang membuka pesanan yang sama; yang kedua mengirim dari isi lama → 409, perubahan pertama tidak hilang."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    a, b = await konteks(klien, dunia["h_sales"], so["id"]), await konteks(klien, dunia["h_asm"], so["id"])
    assert a["version"] and a["version"] == b["version"]
    assert [i["quantity"] for i in a["order"]["items"]] == [100, 50] and a["order"]["shipping_address_id"] == dunia["adr"]
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"shipping_address_id": dunia["adr2"]}, "version": a["version"]})
    assert r.status_code == 200 and r.json()["status"] == "auto_applied", r.text
    sesudah = await so_kini(db, so["id"])
    kedua = {"header": {"notes": "kirim pagi"}, "version": b["version"]}
    for r in (await pratinjau(klien, dunia["h_asm"], so["id"], kedua), await ajukan(klien, dunia["h_asm"], so["id"], kedua)):
        assert r.status_code == 409 and r.json()["detail"] == {"code": "pesanan_berubah", "message": PESAN_BERUBAH}, r.text
    assert await so_kini(db, so["id"]) == sesudah
    baru = await konteks(klien, dunia["h_asm"], so["id"])
    r = await ajukan(klien, dunia["h_asm"], so["id"], {**kedua, "version": baru["version"]})
    kini = await so_kini(db, so["id"])
    assert r.status_code == 200 and (kini["shipping_address_id"], kini["notes"]) == (dunia["adr2"], "kirim pagi"), r.text


async def test_G6B_catatan_lain_tidak_dianggap_berubah(klien, db, dunia, kain):
    """Tulisan yang tidak menyentuh isi pesanan (jejak, waktu) tidak membuat permintaan ditolak."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    versi = (await konteks(klien, dunia["h_sales"], so["id"]))["version"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"updated_at": now_iso()}, "$push": {"timeline": {"event": "uji"}}})
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"notes": "titip satpam"}, "version": versi})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("jenis", ["jumlah_naik", "alamat"])
async def test_G6B_berubah_di_antara_hitungan_dan_klaim(klien, db, dunia, kain, monkeypatch, jenis):
    """Penulis lain menyela tepat sebelum pesanan diklaim, tanpa memajukan `updated_at` → 409. Isi penulis lain utuh, stok
    tidak bergerak, nota tidak terbit, kunci lepas."""
    from services import so_override_service as mesin
    so = await pesan(klien, db, dunia, kain, faktur=True)
    asli, sela = mesin.apply, {"items.1.quantity": 45, "notes": "diubah orang lain"}

    async def disela(*a, **kw):
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": sela})
        return await asli(*a, **kw)
    body = JENIS["jumlah_naik"](kain) if jenis == "jumlah_naik" else {"header": {"shipping_address_id": dunia["adr2"]}}
    pegang = await dipegang(db, so["id"], kain["merah"])
    if jenis == "jumlah_naik":
        amd = (await ajukan(klien, dunia["h_sales"], so["id"], body)).json()
        monkeypatch.setattr(mesin, "apply", disela)
        r = await putus(klien, dunia["h_man"], amd["id"])
        assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    else:
        monkeypatch.setattr(mesin, "apply", disela)
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert not await db.doc_amendments.find_one({"doc_id": so["id"]}), "permintaan yang gagal tidak tertinggal"
    assert r.status_code == 409 and r.json()["detail"]["message"] == PESAN_BERUBAH, r.text
    kini = await so_kini(db, so["id"])
    assert kini["items"][1]["quantity"] == 45 and kini["notes"] == "diubah orang lain" and "saga_lock" not in kini
    assert kini["shipping_address_id"] == so["shipping_address_id"] and kini["grand_total"] == so["grand_total"]
    assert await dipegang(db, so["id"], kain["merah"]) == pegang
    assert not await db.credit_notes.find_one({"order_id": so["id"]})


async def test_G6B_disetujui_belakangan_tidak_menimpa_alamat_baru(klien, db, dunia, kain):
    """Permintaan memuat jumlah + alamat. Alamat keburu diganti orang lain → putusan 409. Isian yang tidak diminta boleh berubah."""
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {**JENIS["jumlah_naik"](kain), "header": {
        "shipping_address_id": dunia["adr2"]}})).json()
    assert amd["status"] == "pending_approval"
    r = await ajukan(klien, dunia["h_asm"], so["id"], {"header": {"delivery_date": besok(9)}})
    assert r.status_code == 200, r.text
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"shipping_address_id": "adr_lain"}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "sudah berubah" in r.text, r.text
    assert (await so_kini(db, so["id"]))["shipping_address_id"] == "adr_lain"
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"shipping_address_id": so["shipping_address_id"]}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    kini = await so_kini(db, so["id"])
    assert r.status_code == 200 and kini["shipping_address_id"] == dunia["adr2"] and kini["delivery_date"][:10] == besok(9), r.text


async def test_G6B_koreksi_harga_belakangan_tidak_menimpa_harga_baru(klien, db, dunia, kain):
    """Barang sudah disiapkan → koreksi harga lama. Harga keburu berubah sebelum disetujui → ditolak, tetap menunggu."""
    so = await pesan(klien, db, dunia, kain)
    await db.wms_tasks.update_one({"order_id": so["id"], "product_id": kain["merah"]}, {"$set": {"status": "picking", "picked_qty": 50}})
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "price": 9000}]})
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    amd = r.json()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.price": 9500}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 400 and "sudah berubah" in r.text, r.text
    assert (await so_kini(db, so["id"]))["items"][0]["price"] == 9500
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"


# ── roll di kota lain ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
async def jakarta(db) -> dict:
    """Lokasi baru di Jakarta, belum berisi barang (diisi `isi_jakarta` sesudah pesanan memegang rollnya di Bandung)."""
    sid, wid = uid("site"), uid("wh")
    await db.warehouse_sites.insert_one({"id": sid, "name": "Gudang Cakung", "city": "Jakarta", "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Cakung A", "entity_id": KSC, "city": "Jakarta", "site_id": sid,
                                    "is_active": True, "created_at": now_iso()})
    return {"sid": sid, "wid": wid}


async def isi_jakarta(db, kain, wid: str) -> None:
    lot = (await db.inventory_rolls.find_one({"product_id": kain["merah"]}))["lot"]
    for _ in range(2):
        await db.inventory_rolls.insert_one({
            "id": uid("roll"), "roll_no": f"R-JKT-{next(_n)}", "product_id": kain["merah"], "owner_entity_id": KSC,
            "warehouse_id": wid, "status": "available", "active_movement": None, "length_remaining": 50.0, "length": 50.0,
            "unit": "meter", "lot": lot, "unit_cost": 4000, "created_at": now_iso()})


async def di_gudang(db, oid: str, pid: str, wid: str) -> float:
    from services.so_override_service import _held, _qty
    return _qty([r for r in await _held(oid, pid) if r["warehouse_id"] == wid])


@pytest.mark.parametrize("pilihan", ["", "pegang"])
async def test_G6B_ambil_sendiri_di_kota_lain(klien, db, dunia, kain, jakarta, pilihan):
    """Bandung 100 m dipegang → ambil sendiri di Jakarta: dilepas dan dicarikan gantinya di Jakarta. Pilihan "pegang" tidak
    berlaku di sini (G1-D: pesanan ambil sendiri tidak boleh memegang roll kota lain)."""
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "meter"}])
    await isi_jakarta(db, kain, jakarta["wid"])
    body = {"header": {"fulfillment_method": "ambil", "fulfillment_site_id": jakarta["sid"], "pickup_date": besok()},
            "other_city_rolls": pilihan}
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()
    kota = pv["stock"]["other_city"]
    assert (kota["city"], kota["can_choose"], kota["choice"]) == ("Jakarta", False, "lepas"), kota
    assert kota["lines"][0]["message"].endswith("100 meter dari Bandung akan dilepas, 100 tersedia di Jakarta."), kota
    (b,) = pv["stock"]["lines"]
    assert (b["held_before"], b["released"], b["reserved_more"], b["waiting"]) == (100, 100, 100, 0) and b["stock_elsewhere"] == [], b
    assert [(b["product_id"], b["quantity"], b["cities"]) for b in kota["lines"]] == [(kain["merah"], 100, ["Bandung"])]
    r = await ajukan(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 200 and r.json()["status"] == "auto_applied", r.text
    assert r.json()["city_result"][0]["message"].endswith("100 meter dari Bandung dilepas, 100 diganti dari Jakarta.")
    kini = await so_kini(db, so["id"])
    assert (kini["fulfillment_method"], kini["fulfillment_site_id"], kini["fulfillment_city"]) == ("ambil", jakarta["sid"], "jakarta")
    assert await di_gudang(db, so["id"], kain["merah"], jakarta["wid"]) == 100
    assert await di_gudang(db, so["id"], kain["merah"], dunia["wid"]) == 0
    await stok_seimbang(db, kini, {"merah": kain["merah"]}, 300.0)


@pytest.mark.parametrize("pilihan,di_jakarta", [("", 0), ("lepas", 100)])
async def test_G6B_alamat_ke_kota_lain(klien, db, dunia, kain, jakarta, pilihan, di_jakarta):
    """Dikirim ke Jakarta: bawaan tetap memakai roll Bandung; pengguna boleh memilih melepasnya."""
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "meter"}])
    await isi_jakarta(db, kain, jakarta["wid"])
    adr = uid("adr")
    await db.customers.update_one({"id": dunia["cus"]}, {"$push": {"addresses": {
        "id": adr, "label": "Toko Tanah Abang", "recipient_name": "Bu Rina", "phone": "6281200000010",
        "address": "Blok A No. 5", "city": "Jakarta Pusat"}}})
    body = {"header": {"shipping_address_id": adr}, "other_city_rolls": pilihan}
    kota = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()["stock"]["other_city"]
    assert (kota["city"], kota["choice"], kota["can_choose"]) == ("Jakarta", pilihan or "pegang", True), kota
    r = await ajukan(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 200, r.text
    assert [d["released_qty"] for d in r.json().get("city_result") or []] == ([100] if di_jakarta else [])
    assert await di_gudang(db, so["id"], kain["merah"], jakarta["wid"]) == di_jakarta
    await stok_seimbang(db, await so_kini(db, so["id"]), {"merah": kain["merah"]}, 300.0)


async def test_G6B_dilepas_tetapi_kota_tujuan_kosong(klien, db, dunia, kain, jakarta):
    """Pesanan dikirim: rollnya dilepas, di Jakarta tidak ada barang → rollnya diambil lagi, dan hasilnya tidak mengaku
    melepas apa pun."""
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "meter"}])
    adr = uid("adr")
    await db.customers.update_one({"id": dunia["cus"]}, {"$push": {"addresses": {
        "id": adr, "label": "Toko Senen", "recipient_name": "Bu Rina", "phone": "6281200000010", "address": "Blok B", "city": "Jakarta Pusat"}}})
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"shipping_address_id": adr}, "other_city_rolls": "lepas"})
    assert r.status_code == 200 and not r.json().get("city_result"), r.text
    assert not any(c["field"] == "city_release" for c in r.json()["changes"])
    assert await di_gudang(db, so["id"], kain["merah"], dunia["wid"]) == 100
    await stok_seimbang(db, await so_kini(db, so["id"]), {"merah": kain["merah"]}, 200.0)


def test_G6B_hasil_ganti_kota_menyebut_yang_terjadi():
    """Dikirim ke Jakarta, 100 dari Bandung dilepas: 40 dapat di Jakarta, 30 kembali diambil di Bandung (gudang lain), 20 dari
    Surabaya, 10 menunggu. Yang benar-benar dilepas dari Bandung hanya 70."""
    from services.pesanan_ganti_kota import hasil
    d = {"product_id": "p", "product_name": "Kain", "unit": "yard", "city": "Jakarta", "from_cities": {"Bandung": 100},
         "released_qty": 100, "needed_qty": 100, "kept_qty": 0, "other_lot_qty": 0, "warehouses": {"b1": 100}, "blocked": False,
         "warehouse_cities": {"b1": "Bandung", "b2": "Bandung", "s1": "Surabaya"}}
    alokasi = [{"product_id": "p", "warehouse_id": w, "quantity": q} for w, q in (("j1", 40), ("b2", 30), ("s1", 20))]
    (h,) = hasil([d], [{"product_id": "p", "reserved_qty": 90}], alokasi)
    assert (h["released_qty"], h["replaced_qty"], h["elsewhere_qty"], h["waiting_qty"]) == (70, 40, 20, 10)
    assert h["message"] == ("Kain: 70 yard dari Bandung dilepas, 40 diganti dari Jakarta, 20 diambil dari kota lain, "
                            "10 menunggu barang.")


async def test_G6B_konteks_varian_dan_harga_tersamar(klien, db, dunia, kain, akun, sesi, peran_tanpa_acuan):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    ctx = await konteks(klien, dunia["h_sales"], so["id"])
    assert {v["id"] for v in ctx["variants"][kain["merah"]]} == {kain["biru"], kain["hijau"]}
    assert ctx["variants"].get(kain["linen"], []) == []
    h = await sesi(await akun(await peran_tanpa_acuan({"order": ["view", "override"]})))   # tanpa izin melihat harga jual
    r = await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=h)
    assert r.status_code == 200 and r.json()["can"]["price"] is False, r.text
    assert "10000" not in r.text and "15000" not in r.text and r.json()["version"] != ctx["version"]
    r = await pratinjau(klien, h, so["id"], {**JENIS["jumlah_naik"](kain), "version": r.json()["version"]})
    assert r.status_code == 200 and not any(x in r.text for x in ("10000", "15000", "1942500", "555000")), r.text


# ── Harga akhir Rp0 (aturan G1-I) ───────────────────────────────────────────────────────────────────────────────────
HARGA_NOL = {   # isian → nama barang yang disebut
    "baris": (lambda k: {"lines": [{"product_id": k["merah"], "discount_percent": 100}]}, "Katun Merah"),
    "hampir_penuh": (lambda k: {"lines": [{"product_id": k["merah"], "discount_percent": 99.99999}]}, "Katun Merah"),
    "pesanan": (lambda k: {"order_discount_percent": 100}, "Katun Merah, Linen Polos"),
    "gabungan": (lambda k: {"lines": [{"product_id": k["merah"], "discount_percent": 99.9}], "order_discount_percent": 99.99},
                 "Katun Merah"),
    "tambah": (lambda k: {"add_items": [{"product_id": k["biru"], "quantity": 5, "discount_percent": 100}]}, "Katun Biru"),
    "tambah_gabungan": (lambda k: {"add_items": [{"product_id": k["biru"], "quantity": 5, "discount_percent": 99.9}],
                                   "order_discount_percent": 99.99}, "Katun Biru"),
    "ganti": (lambda k: {"lines": [{"product_id": k["merah"], "replace_with": k["biru"], "discount_percent": 100}]},
              "Katun Biru"),
    "ganti_dan_diskon_pesanan": (lambda k: {"lines": [{"product_id": k["merah"], "replace_with": k["biru"]},
                                                      {"product_id": k["linen"], "remove": True}],
                                            "order_discount_percent": 100}, "Katun Biru"),
}


@pytest.fixture
async def kedua_diskon():
    from services import config_resolver as resolver
    kunci = ("sales.allow_item_discount", "sales.allow_order_discount")
    for k in kunci:
        await resolver.set_value(k, True, scope_type="entity", scope_id=KSC, reason="uji G6-B", actor="uji")
    yield
    for k in kunci:
        await resolver.clear_layer(k, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan")


async def _belum_berubah(db, so: dict, kain: Dict[str, str], usulan: int = 0) -> None:
    kini = await so_kini(db, so["id"])
    assert (kini["items"], kini["allocations"], kini["grand_total"], kini["status"]) == (
        so["items"], so["allocations"], so["grand_total"], so["status"])
    assert "saga_lock" not in kini and await db.credit_notes.count_documents({"order_id": so["id"]}) == 0
    assert await db.doc_amendments.count_documents({"doc_id": so["id"]}) == usulan
    await stok_seimbang(db, kini, kain)


async def _ditolak_harga_akhir(klien, d, oid: str, body: dict, nama: str) -> None:
    kalimat = f"Harga akhir {nama} menjadi Rp0. Barang tidak bisa dijual Rp0: kurangi diskonnya."
    for r in (await pratinjau(klien, d["h_sales"], oid, body), await ajukan(klien, d["h_sales"], oid, body)):
        assert r.status_code == 400 and r.json()["detail"] == kalimat, r.text


@pytest.mark.parametrize("jenis", list(HARGA_NOL))
async def test_G6B_harga_akhir_nol_ditolak_sakelar_mati(klien, db, dunia, kain, jenis):
    """Sebab yang disebut tetap harga akhir Rp0, bukan sakelar diskonnya."""
    so = await pesan(klien, db, dunia, kain)
    isi, nama = HARGA_NOL[jenis]
    await _ditolak_harga_akhir(klien, dunia, so["id"], isi(kain), nama)
    await _belum_berubah(db, so, kain)


@pytest.mark.parametrize("jenis", list(HARGA_NOL))
async def test_G6B_harga_akhir_nol_ditolak_sakelar_menyala(klien, db, dunia, kain, kedua_diskon, jenis):
    so = await pesan(klien, db, dunia, kain)
    isi, nama = HARGA_NOL[jenis]
    await _ditolak_harga_akhir(klien, dunia, so["id"], isi(kain), nama)
    await _belum_berubah(db, so, kain)


@pytest.mark.parametrize("jenis", ["baris", "pesanan", "gabungan"])
async def test_G6B_harga_akhir_nol_ditolak_sesudah_disiapkan(klien, db, dunia, kain, kedua_diskon, jenis):
    """Barang sudah disiapkan: hanya harga yang bisa dikoreksi, aturannya sama."""
    so = await pesan(klien, db, dunia, kain)
    await db.wms_tasks.update_one({"order_id": so["id"], "product_id": kain["merah"]}, {"$set": {"status": "picking"}})
    isi, nama = HARGA_NOL[jenis]
    await _ditolak_harga_akhir(klien, dunia, so["id"], isi(kain), nama)
    await _belum_berubah(db, so, kain)


@pytest.mark.parametrize("jenis", ["baris", "pesanan", "tambah", "ganti"])
async def test_G6B_harga_akhir_nol_ditolak_saat_disetujui(klien, db, dunia, kain, kedua_diskon, jenis):
    """Permintaan yang tersimpan sebelum aturan ini tidak lolos lewat persetujuan: tetap menunggu, tidak ada yang berubah."""
    so = await pesan(klien, db, dunia, kain, faktur=True)
    wajar = {"baris": {"lines": [{"product_id": kain["merah"], "discount_percent": 10}]},
             "pesanan": {"order_discount_percent": 10},
             "tambah": {"add_items": [{"product_id": kain["biru"], "quantity": 5, "discount_percent": 10}]},
             "ganti": {"lines": [{"product_id": kain["merah"], "replace_with": kain["biru"], "discount_percent": 10}]}}[jenis]
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], wajar)).json()
    assert amd["status"] == "pending_approval", amd
    tempat = {"baris": "payload.permintaan.lines.0.discount_percent", "pesanan": "payload.permintaan.order_discount_percent",
              "tambah": "payload.permintaan.add_items.0.beku.discount_percent",
              "ganti": "payload.permintaan.add_items.0.beku.discount_percent"}[jenis]
    await db.doc_amendments.update_one({"id": amd["id"]}, {"$set": {tempat: 100}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 400 and r.json()["detail"].startswith(f"Harga akhir {HARGA_NOL[jenis][1]} menjadi Rp0."), r.text
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    await _belum_berubah(db, so, kain, usulan=1)
    assert (await putus(klien, dunia["h_man"], amd["id"], "reject")).status_code == 200


@pytest.mark.parametrize("sebab", ["harga", "diskon"])
async def test_G6B_baris_yang_memang_nol_tidak_menahan(klien, db, dunia, kain, kedua_diskon, sebab):
    """Baris yang sejak awal Rp0 (mis. pengganti retur) tidak menghalangi koreksi barang lain, juga saat disetujui."""
    so = await pesan(klien, db, dunia, kain)
    letak = next(n for n, i in enumerate(so["items"]) if i["product_id"] == kain["linen"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {
        f"items.{letak}.price": 0} if sebab == "harga" else {f"items.{letak}.discount_percent": 100}})
    for body in ({"lines": [{"product_id": kain["merah"], "quantity": 50}]},
                 {"lines": [{"product_id": kain["merah"], "discount_percent": 10}], "order_discount_percent": 5},
                 {"add_items": [{"product_id": kain["biru"], "quantity": 50}]}):
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert r.status_code == 200, r.text
        r = await putus(klien, dunia["h_man"], r.json()["id"])
        assert r.status_code == 200, r.text
    akhir = {i["product_id"]: i for i in (await so_kini(db, so["id"]))["items"]}
    assert akhir[kain["merah"]]["quantity"] == 50 and akhir[kain["merah"]]["discount_percent"] == 10 and kain["biru"] in akhir
    # barang penggantinya barang baru: tidak ikut boleh Rp0
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{
        "product_id": kain["linen"], "replace_with": kain["hijau"], "discount_percent": 100}]})
    assert r.status_code == 400 and "Harga akhir Katun Hijau menjadi Rp0" in r.text, r.text


async def test_G6B_baris_diganti_tidak_dihitung_lagi(klien, db, dunia, kain, kedua_diskon):
    """Baris yang dihapus atau diganti tidak ikut dinilai: permintaan yang diterima saat diajukan juga bisa disetujui."""
    so = await pesan(klien, db, dunia, kain)
    letak = next(n for n, i in enumerate(so["items"]) if i["product_id"] == kain["merah"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {f"items.{letak}.discount_percent": 99.9}})
    r = await ajukan(klien, dunia["h_sales"], so["id"], {
        "lines": [{"product_id": kain["merah"], "remove": True}], "order_discount_percent": 99.99})
    assert r.status_code == 200, r.text
    r = await putus(klien, dunia["h_man"], r.json()["id"])
    assert r.status_code == 200, r.text


async def test_G6B_harga_nol_dan_barang_tanpa_harga(klien, db, dunia, kain):
    """Harga ≤ 0 yang diketik ditolak di kedua rute; barang tanpa harga jual ikut sakelar PT "boleh menjual harga nol"."""
    from services import config_resolver as resolver
    kosong = await barang(db, dunia, "Kain Belum Berharga", 0)
    so = await pesan(klien, db, dunia, kain)
    tambah = {"add_items": [{"product_id": kosong, "quantity": 5}]}
    for body, kata in (({"lines": [{"product_id": kain["merah"], "price": 0}]}, "Harga Katun Merah harus lebih dari nol"),
                       ({"lines": [{"product_id": kain["merah"], "replace_with": kain["biru"], "price": 0}]},
                        "Harga Katun Biru harus lebih dari nol"),
                       ({"add_items": [{"product_id": kain["biru"], "quantity": 5, "price": 0}]},
                        "Harga Katun Biru harus lebih dari nol"),
                       (tambah, "Harga Kain Belum Berharga belum ditetapkan"),
                       ({"lines": [{"product_id": kain["merah"], "replace_with": kosong}]},
                        "Harga Kain Belum Berharga belum ditetapkan")):
        for r in (await pratinjau(klien, dunia["h_sales"], so["id"], body),
                  await ajukan(klien, dunia["h_sales"], so["id"], body)):
            assert r.status_code == 400 and kata in r.text, (body, r.text)
    for harga in (0, -5000):
        r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=dunia["adm"], json={
            "note": "uji harga nol", "lines": [{"product_id": kain["merah"], "price": harga}]})
        assert r.status_code in (400, 422), r.text
    await _belum_berubah(db, so, kain)
    await resolver.set_value("sales.boleh_harga_nol", True, scope_type="entity", scope_id=KSC, reason="uji G6-B", actor="uji")
    try:
        assert (await pratinjau(klien, dunia["h_sales"], so["id"], tambah)).status_code == 200
        r = await pratinjau(klien, dunia["h_sales"], so["id"], HARGA_NOL["baris"][0](kain))
        assert r.status_code == 400 and "menjadi Rp0" in r.text, r.text   # sakelar itu untuk barang tanpa harga, bukan diskon
    finally:
        await resolver.clear_layer("sales.boleh_harga_nol", scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan")


async def test_G6B_sample_berbayar_tidak_bisa_jadi_nol(klien, db, dunia, kain):
    """Pesanan sample tidak diubah lewat pintu ini, jadi sample berbayar tidak bisa dinolkan di sini."""
    r = await klien.post("/api/sales-orders", headers=dunia["adm"], json={
        "customer_id": dunia["cus"], "shipping_address_id": dunia["adr"], "entity_id": KSC, "order_type": "sample",
        "sample_billing": "paid", "items": [{"product_id": kain["merah"], "quantity": 2, "unit": "yard", "sample_price": 7000}]})
    assert r.status_code == 200, r.text
    so = await so_kini(db, r.json()["id"])
    for ubah in ({"price": 0}, {"discount_percent": 100}):
        body = {"note": "uji sample", "lines": [{"product_id": kain["merah"], **ubah}]}
        for r in (await pratinjau(klien, dunia["adm"], so["id"], body), await ajukan(klien, dunia["adm"], so["id"], body),
                  await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=dunia["adm"], json=body)):
            assert r.status_code in (400, 409) and "Order Sample" in r.text, r.text
    kini = await so_kini(db, so["id"])
    assert kini["items"] == so["items"] and kini["grand_total"] == so["grand_total"] > 0
    assert await db.doc_amendments.count_documents({"doc_id": so["id"]}) == 0
